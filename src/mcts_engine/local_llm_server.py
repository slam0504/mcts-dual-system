from __future__ import annotations

import copy
import http.server
import json
import math
import socket
import threading
import time
import urllib.parse
from collections import deque
from typing import Any, Deque, Dict, List, Mapping, Optional, Set, Tuple, Type

from mcts_engine.errors import ContractViolation


class _LoopbackChatHTTPServer(http.server.ThreadingHTTPServer):
    """ThreadingHTTPServer bound exclusively to 127.0.0.1 with tracked daemon workers."""

    daemon_threads = True
    allow_reuse_address = True
    block_on_close = False

    def __init__(
        self,
        server_address: Tuple[str, int],
        RequestHandlerClass: Type[http.server.BaseHTTPRequestHandler],
        owner: LocalChatServer,
    ) -> None:
        self._owner = owner
        super().__init__(server_address, RequestHandlerClass)

    def process_request(self, request: Any, client_address: Any) -> None:
        worker = threading.Thread(
            target=self.process_request_thread,
            args=(request, client_address),
            name=f"LocalChatServer-worker-{self._owner._next_worker_id()}",
        )
        worker.daemon = self.daemon_threads
        self._owner._register_worker(worker, request)
        try:
            worker.start()
        except BaseException:
            self._owner._unregister_worker(worker, request)
            raise

    def process_request_thread(self, request: Any, client_address: Any) -> None:
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._owner._unregister_worker(threading.current_thread(), request)


def _require_non_negative_finite(value: Any, field_name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ContractViolation(
            f"{field_name} must be a non-negative finite number, got {type(value).__name__}"
        )
    try:
        fv = float(value)
    except OverflowError as exc:
        raise ContractViolation(f"{field_name} overflowed float range") from exc
    if not math.isfinite(fv) or fv < 0.0:
        raise ContractViolation(f"{field_name} must be finite and >= 0.0, got {fv!r}")
    return fv


def _validate_http_status(status: Any) -> int:
    if isinstance(status, bool) or not isinstance(status, int) or status < 100 or status > 599:
        raise ContractViolation(f"Invalid HTTP status code: {status!r}")
    return status


class LocalChatServer:
    """Thread-safe offline 127.0.0.1 /v1/chat/completions test server with zero stray threads."""

    def __init__(
        self,
        *,
        host: str = "127.0.0.1",
        port: int = 0,
        default_model: str = "system2-test-model",
    ) -> None:
        if not isinstance(host, str) or host != "127.0.0.1":
            raise ContractViolation(
                f"LocalChatServer only allows host '127.0.0.1', got {host!r}"
            )
        if isinstance(port, bool) or not isinstance(port, int) or port < 0 or port > 65535:
            raise ContractViolation(
                f"LocalChatServer port must be an integer in [0, 65535], got {port!r}"
            )
        if not isinstance(default_model, str) or not default_model.strip():
            raise ContractViolation("default_model must be a non-empty string")

        self._host = host
        self._bound_port = port
        self._default_model = default_model

        self._lifecycle_lock = threading.Lock()
        self._lock = threading.Lock()
        self._in_flight_cond = threading.Condition(self._lock)
        self._shutdown_event = threading.Event()

        self._httpd: Optional[_LoopbackChatHTTPServer] = None
        self._thread: Optional[threading.Thread] = None

        self._request_count = 0
        self._received_payloads: List[Dict[str, Any]] = []
        self._received_headers: List[Dict[str, str]] = []
        self._in_flight = 0
        self._peak_in_flight = 0

        self._delay_queue: Deque[Tuple[float, Optional[threading.Event]]] = deque()
        self._response_queue: Deque[Tuple[int, bytes, str, Dict[str, str]]] = deque()
        self._release_events: List[threading.Event] = []
        self._worker_seq = 0
        self._active_workers: Set[threading.Thread] = set()
        self._active_connections: Set[Any] = set()

    @property
    def port(self) -> int:
        with self._lock:
            return self._bound_port

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    @property
    def request_count(self) -> int:
        with self._lock:
            return self._request_count

    @property
    def received_payloads(self) -> List[Dict[str, Any]]:
        with self._lock:
            return [copy.deepcopy(item) for item in self._received_payloads]

    @property
    def received_headers(self) -> List[Dict[str, str]]:
        with self._lock:
            return [dict(item) for item in self._received_headers]

    @property
    def in_flight(self) -> int:
        with self._lock:
            return self._in_flight

    @property
    def peak_in_flight(self) -> int:
        with self._lock:
            return self._peak_in_flight

    def _next_worker_id(self) -> int:
        with self._lock:
            self._worker_seq += 1
            return self._worker_seq

    def _register_worker(self, worker: threading.Thread, conn: Any) -> None:
        with self._lock:
            self._active_workers.add(worker)
            self._active_connections.add(conn)

    def _unregister_worker(self, worker: threading.Thread, conn: Any) -> None:
        with self._lock:
            self._active_workers.discard(worker)
            self._active_connections.discard(conn)

    def _close_active_connections(self) -> None:
        with self._lock:
            conns = list(self._active_connections)
        for conn in conns:
            try:
                conn.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                conn.close()
            except OSError:
                pass

    def _join_worker_threads(self, timeout: float = 2.0) -> None:
        with self._lock:
            workers = list(self._active_workers)
        deadline = time.monotonic() + timeout
        for worker in workers:
            remaining = deadline - time.monotonic()
            if remaining <= 0.0:
                break
            worker.join(timeout=remaining)

    def queue_chat_content(
        self,
        content: str,
        *,
        model: Optional[str] = None,
    ) -> None:
        """Queue a 200 chat completion response with the given assistant content string."""
        if not isinstance(content, str):
            raise ContractViolation("content must be a string")
        if model is not None and (not isinstance(model, str) or not model.strip()):
            raise ContractViolation("model must be a non-empty string or None")
        used_model = self._default_model if model is None else model
        payload = {
            "id": "chatcmpl-local-test",
            "object": "chat.completion",
            "model": used_model,
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": content},
                    "finish_reason": "stop",
                }
            ],
        }
        self.queue_json_response(payload, status=200)

    def queue_candidates(
        self,
        candidates_data: Any,
        *,
        model: Optional[str] = None,
    ) -> None:
        """Queue a 200 chat completion whose content is JSON-serialized candidates_data."""
        try:
            content = json.dumps(candidates_data, ensure_ascii=False, allow_nan=False)
        except (TypeError, ValueError) as exc:
            raise ContractViolation(
                f"candidates_data must be strict finite JSON-serializable: {exc}"
            ) from exc
        self.queue_chat_content(content, model=model)

    def queue_json_response(
        self,
        payload: Mapping[str, Any],
        *,
        status: int = 200,
    ) -> None:
        """Queue a JSON response object with the specified HTTP status code."""
        if not isinstance(payload, Mapping):
            raise ContractViolation("payload must be a mapping")
        code = _validate_http_status(status)
        try:
            raw_bytes = json.dumps(
                dict(payload), ensure_ascii=False, allow_nan=False
            ).encode("utf-8")
        except (TypeError, ValueError) as exc:
            raise ContractViolation(
                f"payload must be strict finite JSON-serializable: {exc}"
            ) from exc
        with self._lock:
            self._response_queue.append(
                (code, raw_bytes, "application/json; charset=utf-8", {})
            )

    def queue_raw_bytes(
        self,
        raw: bytes,
        *,
        status: int = 200,
        content_type: str = "application/json; charset=utf-8",
    ) -> None:
        """Queue raw HTTP response bytes with explicit status and Content-Type."""
        if not isinstance(raw, bytes):
            raise ContractViolation("raw payload must be bytes")
        code = _validate_http_status(status)
        if not isinstance(content_type, str) or not content_type.strip():
            raise ContractViolation("content_type must be a non-empty string")
        with self._lock:
            self._response_queue.append((code, bytes(raw), content_type, {}))

    def queue_http_error(
        self,
        status: int,
        body: str = '{"error": "injected"}',
    ) -> None:
        """Queue an HTTP error status and UTF-8 body for the next /v1/chat/completions call."""
        code = _validate_http_status(status)
        if not isinstance(body, str):
            raise ContractViolation("HTTP error body must be a string")
        with self._lock:
            self._response_queue.append(
                (code, body.encode("utf-8"), "application/json; charset=utf-8", {})
            )

    def queue_http_redirect(
        self,
        status: int = 302,
        location: str = "http://192.0.2.1:8123/v1/chat/completions",
    ) -> None:
        """Queue an HTTP 3xx redirect response with a Location header."""
        if isinstance(status, bool) or not isinstance(status, int) or status < 300 or status > 399:
            raise ContractViolation(f"Invalid HTTP redirect status code: {status!r}")
        if not isinstance(location, str) or not location.strip():
            raise ContractViolation("Redirect location must be a non-empty string")
        with self._lock:
            self._response_queue.append(
                (status, b"", "text/plain; charset=utf-8", {"Location": location})
            )

    def queue_delay(
        self,
        seconds: float,
        release_event: Optional[threading.Event] = None,
    ) -> None:
        """Queue a wait delay before responding, wakeable by release_event or stop()."""
        delay_s = _require_non_negative_finite(seconds, "seconds")
        with self._lock:
            self._delay_queue.append((delay_s, release_event))
            if release_event is not None:
                self._release_events.append(release_event)

    def start(self) -> LocalChatServer:
        """Start serving /v1/chat/completions on 127.0.0.1 in a daemon background thread."""
        with self._lifecycle_lock:
            if (
                self._httpd is not None
                and self._thread is not None
                and self._thread.is_alive()
            ):
                return self

            self._shutdown_event.clear()
            handler_cls = self._build_handler_class()
            httpd = _LoopbackChatHTTPServer(
                (self._host, self._bound_port), handler_cls, self
            )
            actual_port = int(httpd.server_address[1])
            with self._lock:
                self._bound_port = actual_port

            thread = threading.Thread(
                target=httpd.serve_forever,
                name=f"LocalChatServer-{actual_port}",
                daemon=True,
            )
            self._httpd = httpd
            self._thread = thread
            thread.start()
            return self

    def stop(self) -> None:
        """Idempotently wake blocked handlers, shut down HTTP server, and join all threads."""
        with self._lifecycle_lock:
            self._shutdown_event.set()
            with self._lock:
                events = list(self._release_events)
                self._release_events.clear()

            for ev in events:
                ev.set()

            httpd = self._httpd
            thread = self._thread
            self._httpd = None
            self._thread = None

            if httpd is not None:
                try:
                    httpd.shutdown()
                finally:
                    if thread is not None:
                        thread.join(timeout=5.0)
                    self._close_active_connections()
                    httpd.server_close()
            elif thread is not None:
                thread.join(timeout=5.0)

            self._join_worker_threads(timeout=2.0)

            with self._in_flight_cond:
                drained = self._in_flight_cond.wait_for(
                    lambda: self._in_flight == 0, timeout=2.0
                )
            if not drained:
                raise RuntimeError(
                    "LocalChatServer timed out waiting for in-flight requests to drain"
                )

    def close(self) -> None:
        """Alias for idempotent stop()."""
        self.stop()

    def __enter__(self) -> LocalChatServer:
        return self.start()

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self.stop()

    def _build_handler_class(self) -> Type[http.server.BaseHTTPRequestHandler]:
        server_ref = self

        class _ChatCompletionsHandler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"
            timeout = 1.0

            def setup(self) -> None:
                super().setup()
                self.connection.settimeout(1.0)

            def handle_one_request(self) -> None:
                try:
                    super().handle_one_request()
                except (OSError, ValueError):
                    self.close_connection = True

            def finish(self) -> None:
                try:
                    super().finish()
                except (OSError, ValueError):
                    pass

            def log_message(self, format: str, *args: Any) -> None:
                return

            def _send_bytes(
                self,
                status: int,
                body_bytes: bytes,
                content_type: str,
                extra_headers: Optional[Mapping[str, str]] = None,
            ) -> None:
                try:
                    self.send_response(status)
                    self.send_header("Content-Type", content_type)
                    self.send_header("Content-Length", str(len(body_bytes)))
                    if extra_headers:
                        for header_name, header_val in extra_headers.items():
                            self.send_header(header_name, header_val)
                    self.send_header("Connection", "close")
                    self.end_headers()
                    if self.command != "HEAD" and body_bytes:
                        self.wfile.write(body_bytes)
                except (BrokenPipeError, ConnectionResetError, OSError):
                    return

            def _send_json_error(self, status: int, message: str) -> None:
                payload = json.dumps({"error": message}, ensure_ascii=False).encode(
                    "utf-8"
                )
                self._send_bytes(status, payload, "application/json; charset=utf-8")

            def _handle_non_post(self) -> None:
                path = urllib.parse.urlsplit(self.path).path
                if path != "/v1/chat/completions":
                    self._send_json_error(404, "not found")
                    return
                self._send_json_error(405, "method not allowed")

            def do_GET(self) -> None:
                self._handle_non_post()

            def do_PUT(self) -> None:
                self._handle_non_post()

            def do_DELETE(self) -> None:
                self._handle_non_post()

            def do_PATCH(self) -> None:
                self._handle_non_post()

            def do_HEAD(self) -> None:
                self._handle_non_post()

            def do_OPTIONS(self) -> None:
                self._handle_non_post()

            def do_POST(self) -> None:
                path = urllib.parse.urlsplit(self.path).path
                if path != "/v1/chat/completions":
                    self._send_json_error(404, "not found")
                    return

                with server_ref._in_flight_cond:
                    server_ref._in_flight += 1
                    if server_ref._in_flight > server_ref._peak_in_flight:
                        server_ref._peak_in_flight = server_ref._in_flight
                    server_ref._request_count += 1

                try:
                    raw_len = self.headers.get("Content-Length")
                    if raw_len is None:
                        self._send_json_error(400, "missing Content-Length")
                        return
                    try:
                        content_length = int(raw_len)
                    except ValueError:
                        self._send_json_error(400, "invalid Content-Length")
                        return
                    if content_length < 0:
                        self._send_json_error(400, "negative Content-Length")
                        return

                    try:
                        raw_body = self.rfile.read(content_length)
                    except (TimeoutError, socket.timeout, OSError, ValueError):
                        self.close_connection = True
                        return
                    if server_ref._shutdown_event.is_set():
                        self.close_connection = True
                        return
                    if len(raw_body) != content_length:
                        self.close_connection = True
                        self._send_json_error(400, "truncated request body")
                        return

                    try:
                        payload = json.loads(raw_body.decode("utf-8"))
                    except (UnicodeDecodeError, json.JSONDecodeError, ValueError):
                        self._send_json_error(400, "invalid JSON payload")
                        return

                    if not isinstance(payload, dict):
                        self._send_json_error(400, "payload must be a JSON object")
                        return

                    header_snapshot = {
                        str(k): str(v) for k, v in self.headers.items()
                    }
                    with server_ref._lock:
                        server_ref._received_payloads.append(copy.deepcopy(payload))
                        server_ref._received_headers.append(header_snapshot)
                        delay_entry = (
                            server_ref._delay_queue.popleft()
                            if server_ref._delay_queue
                            else None
                        )
                        queued_resp = (
                            server_ref._response_queue.popleft()
                            if server_ref._response_queue
                            else None
                        )

                    if delay_entry is not None:
                        delay_s, release_event = delay_entry
                        wait_event = (
                            server_ref._shutdown_event
                            if release_event is None
                            else release_event
                        )
                        if delay_s > 0.0:
                            wait_event.wait(timeout=delay_s)
                        if server_ref._shutdown_event.is_set():
                            return

                    if queued_resp is not None:
                        status, resp_bytes, content_type, extra_headers = queued_resp
                        self._send_bytes(
                            status, resp_bytes, content_type, extra_headers
                        )
                        return

                    req_model = payload.get("model")
                    used_model = (
                        req_model
                        if isinstance(req_model, str) and req_model.strip()
                        else server_ref._default_model
                    )
                    default_obj = {
                        "id": "chatcmpl-local-default",
                        "object": "chat.completion",
                        "model": used_model,
                        "choices": [
                            {
                                "index": 0,
                                "message": {"role": "assistant", "content": "OK"},
                                "finish_reason": "stop",
                            }
                        ],
                    }
                    default_bytes = json.dumps(
                        default_obj, ensure_ascii=False, allow_nan=False
                    ).encode("utf-8")
                    self._send_bytes(
                        200, default_bytes, "application/json; charset=utf-8"
                    )
                finally:
                    with server_ref._in_flight_cond:
                        server_ref._in_flight -= 1
                        server_ref._in_flight_cond.notify_all()

        return _ChatCompletionsHandler
