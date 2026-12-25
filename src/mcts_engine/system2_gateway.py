from __future__ import annotations

import errno
import http.client
import json
import math
import os
import socket
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import (
    Any,
    Callable,
    Dict,
    List,
    Mapping,
    NoReturn,
    Optional,
    Sequence,
    Set,
    Tuple,
)

from mcts_engine.errors import ContractViolation
from mcts_engine.generators import (
    DEFAULT_EXECUTOR_TEMPERATURE,
    DEFAULT_POLICY_TEMPERATURE,
    _validate_golden_trajectory,
    _validate_snapshot,
    validate_candidate_sequence,
    validate_temperature,
)
from mcts_engine.models import Candidate, StateSnapshot

_ALLOWED_ENDPOINT_PATHS = ("", "/", "/v1", "/v1/chat/completions")
_ALLOWED_CANDIDATE_KEYS: Set[str] = {"action_id", "description", "probability"}
_MAX_RESPONSE_BYTES = 4 * 1024 * 1024
_READ_CHUNK_SIZE = 65536
_MAX_TRAILER_LINES = 100
_MAX_INFLIGHT_ATTEMPT_WORKERS = 32
_ASCII_HEX_BYTES: Set[int] = set(b"0123456789abcdefABCDEF")
_DEFAULT_POLICY_SYSTEM_PROMPT = (
    "You are a System 2 planning policy generator. "
    "Return strict JSON matching {\"candidates\": [{\"action_id\": string, "
    "\"description\": string, \"probability\": number|null}]}."
)
_DEFAULT_EXECUTOR_SYSTEM_PROMPT = (
    "You are a System 2 final executor. "
    "Synthesize a clear, concise final answer grounded in the golden trajectory and state snapshot."
)


def _reject_nonfinite(literal: str) -> Any:
    raise ValueError(f"Non-standard JSON constant {literal!r} is not allowed")


def _parse_finite_float(num_str: str) -> float:
    val = float(num_str)
    if not math.isfinite(val):
        raise ValueError(f"Non-finite JSON float {num_str!r} is not allowed")
    return val


def _require_nonempty_str(value: Any, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ContractViolation(f"Field {field_name!r} must be a non-empty string")
    return value


def _require_positive_finite_float(value: Any, field_name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ContractViolation(
            f"Field {field_name!r} must be a positive finite number, got {type(value).__name__}"
        )
    try:
        fv = float(value)
    except OverflowError as exc:
        raise ContractViolation(f"Field {field_name!r} overflowed float range") from exc
    if not math.isfinite(fv) or fv <= 0.0:
        raise ContractViolation(
            f"Field {field_name!r} must be finite and > 0.0, got {fv!r}"
        )
    return fv


def _require_nonnegative_finite_float(value: Any, field_name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ContractViolation(
            f"Field {field_name!r} must be a non-negative finite number, got {type(value).__name__}"
        )
    try:
        fv = float(value)
    except OverflowError as exc:
        raise ContractViolation(f"Field {field_name!r} overflowed float range") from exc
    if not math.isfinite(fv) or fv < 0.0:
        raise ContractViolation(
            f"Field {field_name!r} must be finite and >= 0.0, got {fv!r}"
        )
    return 0.0 if fv == 0.0 else fv


def _require_nonnegative_int(value: Any, field_name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ContractViolation(
            f"Field {field_name!r} must be an integer >= 0, got {value!r}"
        )
    return value


def _redact_credential(text: str, cred_val: Optional[str]) -> str:
    if not cred_val:
        return text
    redacted = text.replace(cred_val, "[REDACTED]")
    stripped = cred_val.strip()
    if stripped and stripped != cred_val:
        redacted = redacted.replace(stripped, "[REDACTED]")
    return redacted


class _RetryableResponseViolation(ContractViolation):
    """ContractViolation subclass marking truncated HTTP bodies eligible for bounded retry."""


def _raise_redacted(
    message: str,
    cred_val: Optional[str] = None,
    cause: Optional[BaseException] = None,
    *,
    retryable: bool = False,
) -> NoReturn:
    safe_msg = _redact_credential(message, cred_val)
    exc_cls = _RetryableResponseViolation if retryable else ContractViolation
    if cause is not None and (
        not cred_val
        or (cred_val not in str(cause) and cred_val not in repr(cause))
    ):
        raise exc_cls(safe_msg) from cause
    raise exc_cls(safe_msg) from None


def _validate_and_normalize_url(
    base_url: Any,
    *,
    allow_remote: bool,
) -> Tuple[str, str, bool]:
    url_str = _require_nonempty_str(base_url, "base_url")
    if any(ch.isspace() for ch in url_str):
        raise ContractViolation("base_url must not contain whitespace or control chars")

    parsed = urllib.parse.urlsplit(url_str)
    scheme = parsed.scheme.lower()
    if scheme not in ("http", "https"):
        raise ContractViolation(
            f"HttpChatGateway requires 'http' or 'https' scheme, got {parsed.scheme!r}"
        )
    if parsed.username is not None or parsed.password is not None:
        raise ContractViolation("HttpChatGateway base_url must not contain credentials")
    if parsed.query or parsed.fragment:
        raise ContractViolation(
            "HttpChatGateway base_url must not contain query or fragment"
        )
    try:
        port = parsed.port
    except ValueError as exc:
        raise ContractViolation(f"Invalid port in base_url: {url_str!r}") from exc
    if port is not None and (port < 1 or port > 65535):
        raise ContractViolation(
            f"HttpChatGateway base_url port must be in [1, 65535], got {port!r}"
        )

    hostname = parsed.hostname
    if not hostname or not parsed.netloc:
        raise ContractViolation("HttpChatGateway base_url must include a valid host")
    if parsed.path not in _ALLOWED_ENDPOINT_PATHS:
        raise ContractViolation(
            f"HttpChatGateway unexpected base_url path {parsed.path!r}"
        )

    is_loopback = hostname == "127.0.0.1"
    if not is_loopback:
        if scheme != "https":
            raise ContractViolation(
                f"Non-loopback System 2 endpoint requires 'https' scheme, got {scheme!r}"
            )
        if not allow_remote:
            raise ContractViolation(
                "Non-loopback System 2 endpoint requires explicit allow_remote=True"
            )

    normalized_base = f"{scheme}://{parsed.netloc}"
    normalized_endpoint = f"{normalized_base}/v1/chat/completions"
    return normalized_base, normalized_endpoint, is_loopback


def _validate_messages(messages: Any) -> List[Dict[str, str]]:
    if (
        isinstance(messages, (str, bytes, bytearray))
        or not isinstance(messages, Sequence)
        or len(messages) == 0
    ):
        raise ContractViolation("messages must be a non-empty sequence of role/content dicts")
    normalized: List[Dict[str, str]] = []
    for idx, msg in enumerate(messages):
        if not isinstance(msg, Mapping):
            raise ContractViolation(
                f"messages[{idx}] must be a mapping, got {type(msg).__name__}"
            )
        role = msg.get("role")
        content = msg.get("content")
        if not isinstance(role, str) or not role.strip():
            raise ContractViolation(
                f"messages[{idx}].role must be a non-empty string"
            )
        if not isinstance(content, str) or not content.strip():
            raise ContractViolation(
                f"messages[{idx}].content must be a non-empty string"
            )
        normalized.append({"role": role, "content": content})
    return normalized


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Reject all HTTP 3xx redirects without issuing any follow-up request."""

    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: Any,
        code: int,
        msg: str,
        headers: Any,
        newurl: str,
    ) -> Optional[urllib.request.Request]:
        raise urllib.error.HTTPError(req.full_url, code, msg, headers, fp)

    def http_error_302(
        self,
        req: urllib.request.Request,
        fp: Any,
        code: int,
        msg: str,
        headers: Any,
    ) -> Any:
        raise urllib.error.HTTPError(req.full_url, code, msg, headers, fp)

    http_error_301 = http_error_302
    http_error_303 = http_error_302
    http_error_307 = http_error_302
    http_error_308 = http_error_302


def _abort_single_socket(sock: Any) -> None:
    shutdown_fn = getattr(sock, "shutdown", None)
    if callable(shutdown_fn):
        try:
            shutdown_fn(socket.SHUT_RDWR)
        except Exception:
            pass
    close_fn = getattr(sock, "close", None)
    if callable(close_fn):
        try:
            close_fn()
        except Exception:
            pass


def _extract_response_sockets(resp: Any) -> List[Any]:
    fp = getattr(resp, "fp", None)
    raw = getattr(fp, "raw", None)
    found: List[Any] = []
    seen_ids: Set[int] = set()
    for holder in (resp, fp, raw):
        if holder is None:
            continue
        for attr in ("sock", "_sock"):
            candidate = getattr(holder, attr, None)
            if candidate is not None and id(candidate) not in seen_ids:
                seen_ids.add(id(candidate))
                found.append(candidate)
    return found


class _WatchdogContext:
    """Per-request socket registry and abort trigger for real-clock deadline enforcement."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.tracked_sockets: List[Any] = []
        self._seen_ids: Set[int] = set()
        self.fired = threading.Event()

    def register_sockets(self, sockets: Sequence[Any]) -> bool:
        to_abort: List[Any] = []
        with self.lock:
            already_fired = self.fired.is_set()
            for sock in sockets:
                if sock is None:
                    continue
                sid = id(sock)
                if already_fired:
                    to_abort.append(sock)
                elif sid not in self._seen_ids:
                    self._seen_ids.add(sid)
                    self.tracked_sockets.append(sock)
        if already_fired:
            for sock in to_abort:
                _abort_single_socket(sock)
            return False
        return True

    def fire(self) -> int:
        with self.lock:
            self.fired.set()
            targets = list(self.tracked_sockets)
        for sock in targets:
            _abort_single_socket(sock)
        return len(targets)


_ACTIVE_WATCHDOG = threading.local()


def _is_active_watchdog_fired() -> bool:
    ctx = getattr(_ACTIVE_WATCHDOG, "context", None)
    return isinstance(ctx, _WatchdogContext) and ctx.fired.is_set()


def _register_active_socket(sock: Any) -> bool:
    if sock is None:
        return True
    ctx = getattr(_ACTIVE_WATCHDOG, "context", None)
    if isinstance(ctx, _WatchdogContext):
        return ctx.register_sockets((sock,))
    return True


def _get_header_values(headers: Any, header_name: str) -> List[str]:
    get_all_fn = getattr(headers, "get_all", None)
    if callable(get_all_fn):
        raw_vals = get_all_fn(header_name)
        if not raw_vals:
            return []
        return [str(v) for v in raw_vals]
    target_lower = header_name.lower()
    if isinstance(headers, Mapping):
        matched: List[str] = []
        for key, val in headers.items():
            if isinstance(key, str) and key.lower() == target_lower and val is not None:
                if isinstance(val, (list, tuple)):
                    matched.extend(str(item) for item in val)
                else:
                    matched.append(str(val))
        return matched
    get_fn = getattr(headers, "get", None)
    if callable(get_fn):
        single_val = get_fn(header_name)
        if single_val is not None:
            return [str(single_val)]
    return []


def _validate_response_framing(resp: Any) -> Optional[int]:
    headers = getattr(resp, "headers", None)
    if headers is None:
        info_fn = getattr(resp, "info", None)
        if callable(info_fn):
            headers = info_fn()
    is_chunked = bool(getattr(resp, "chunked", False))
    if headers is None:
        return None

    te_values = _get_header_values(headers, "Transfer-Encoding")
    cl_values = _get_header_values(headers, "Content-Length")
    if te_values and cl_values:
        raise ContractViolation(
            "System 2 HTTP response contains conflicting Transfer-Encoding and Content-Length headers"
        )
    if te_values and not is_chunked:
        raise ContractViolation(
            "System 2 HTTP response contains unsupported Transfer-Encoding header"
        )
    if is_chunked or not cl_values:
        return None

    parsed_lengths: Set[int] = set()
    for raw_cl in cl_values:
        cleaned = raw_cl.strip()
        if not cleaned or not cleaned.isascii() or not cleaned.isdigit():
            raise ContractViolation(
                f"System 2 HTTP response contains invalid Content-Length header {raw_cl!r}"
            )
        parsed_lengths.add(int(cleaned))
    if len(parsed_lengths) > 1:
        raise ContractViolation(
            "System 2 HTTP response contains conflicting multiple Content-Length headers"
        )
    declared_len = next(iter(parsed_lengths))
    if declared_len > _MAX_RESPONSE_BYTES:
        raise ContractViolation(
            "System 2 HTTP response body exceeded maximum size limit"
        )
    return declared_len


class _TrackedHTTPConnection(http.client.HTTPConnection):
    def connect(self) -> None:
        if hasattr(sys, "audit"):
            sys.audit("http.client.connect", self, self.host, self.port)
        if _is_active_watchdog_fired():
            raise TimeoutError("System 2 HTTP connection aborted by deadline")

        addr_infos = socket.getaddrinfo(
            self.host, self.port, 0, socket.SOCK_STREAM
        )
        if _is_active_watchdog_fired():
            raise TimeoutError("System 2 HTTP connection aborted by deadline")
        if not addr_infos:
            raise OSError("getaddrinfo returns an empty list")

        last_err: Optional[OSError] = None
        connected_sock: Optional[socket.socket] = None
        for res in addr_infos:
            if _is_active_watchdog_fired():
                raise TimeoutError("System 2 HTTP connection aborted by deadline")
            af, socktype, proto, _canonname, sa = res
            sock: Optional[socket.socket] = None
            try:
                sock = socket.socket(af, socktype, proto)
                if not _register_active_socket(sock):
                    raise TimeoutError(
                        "System 2 HTTP connection aborted by deadline"
                    )
                if isinstance(self.timeout, (int, float)):
                    sock.settimeout(self.timeout)
                source_addr = getattr(self, "source_address", None)
                if source_addr:
                    sock.bind(source_addr)
                sock.connect(sa)
                connected_sock = sock
                last_err = None
                break
            except OSError as exc:
                last_err = exc
                if sock is not None:
                    try:
                        sock.close()
                    except OSError:
                        pass
                if _is_active_watchdog_fired():
                    raise TimeoutError(
                        "System 2 HTTP connection aborted by deadline"
                    ) from exc

        if connected_sock is None:
            if last_err is not None:
                raise last_err
            raise OSError("Failed to establish System 2 TCP connection")

        self.sock = connected_sock
        try:
            self.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        except OSError as exc:
            if exc.errno != errno.ENOPROTOOPT:
                raise

        if getattr(self, "_tunnel_host", None):
            self._tunnel()


class _TrackedHTTPHandler(urllib.request.HTTPHandler):
    def http_open(self, req: urllib.request.Request) -> Any:
        return self.do_open(_TrackedHTTPConnection, req)


_HAS_HTTPS_SUPPORT = hasattr(http.client, "HTTPSConnection") and hasattr(
    urllib.request, "HTTPSHandler"
)

if _HAS_HTTPS_SUPPORT:

    class _TrackedHTTPSConnection(
        http.client.HTTPSConnection, _TrackedHTTPConnection
    ):
        def connect(self) -> None:
            _TrackedHTTPConnection.connect(self)
            if _is_active_watchdog_fired():
                _abort_single_socket(self.sock)
                self.sock = None
                raise TimeoutError(
                    "System 2 HTTPS connection aborted by deadline"
                )
            tunnel_host = getattr(self, "_tunnel_host", None)
            server_hostname = tunnel_host if tunnel_host else self.host
            raw_sock = self.sock
            try:
                wrapped_sock = self._context.wrap_socket(
                    raw_sock,
                    server_hostname=server_hostname,
                )
            except BaseException:
                _abort_single_socket(raw_sock)
                self.sock = None
                raise
            self.sock = wrapped_sock
            if not _register_active_socket(self.sock):
                raise TimeoutError(
                    "System 2 HTTPS connection aborted by deadline"
                )

    class _TrackedHTTPSHandler(urllib.request.HTTPSHandler):
        def do_open(
            self,
            http_class: Any,
            req: urllib.request.Request,
            **http_conn_args: Any,
        ) -> Any:
            target_cls = (
                _TrackedHTTPSConnection
                if http_class is http.client.HTTPSConnection
                else http_class
            )
            return super().do_open(target_cls, req, **http_conn_args)


def _build_default_opener() -> urllib.request.OpenerDirector:
    handlers: List[urllib.request.BaseHandler] = [
        urllib.request.ProxyHandler({}),
        _NoRedirectHandler(),
        _TrackedHTTPHandler(),
    ]
    if _HAS_HTTPS_SUPPORT:
        handlers.append(_TrackedHTTPSHandler())
    return urllib.request.build_opener(*handlers)


class HttpChatGateway:
    """Standard-library OpenAI-compatible /v1/chat/completions HTTP gateway with strict fail-closed contracts."""

    def __init__(
        self,
        base_url: str,
        *,
        model: str,
        api_key_env: str = "MCTS_SYSTEM2_API_KEY",
        timeout: float = 10.0,
        max_retries: int = 1,
        allow_remote: bool = False,
        clock: Callable[[], float] = time.monotonic,
        opener: Optional[Any] = None,
    ) -> None:
        if not isinstance(allow_remote, bool):
            raise ContractViolation(
                f"allow_remote must be a bool, got {type(allow_remote).__name__}"
            )
        if not callable(clock):
            raise ContractViolation("clock must be callable")
        if opener is not None and not callable(getattr(opener, "open", None)):
            raise ContractViolation("opener must expose a callable 'open' method")

        normalized_base, normalized_endpoint, is_loopback = _validate_and_normalize_url(
            base_url, allow_remote=allow_remote
        )
        valid_model = _require_nonempty_str(model, "model")
        valid_env = _require_nonempty_str(api_key_env, "api_key_env")
        if any(ch in valid_env for ch in ("\r", "\n", "\x00")):
            raise ContractViolation("api_key_env must not contain control characters")
        valid_timeout = _require_positive_finite_float(timeout, "timeout")
        valid_retries = _require_nonnegative_int(max_retries, "max_retries")

        self._base_url = normalized_base
        self._endpoint = normalized_endpoint
        self._is_loopback = is_loopback
        self._model = valid_model
        self._api_key_env = valid_env
        self._timeout = valid_timeout
        self._max_retries = valid_retries
        self._allow_remote = allow_remote
        self._clock = clock
        self._opener: Any = _build_default_opener() if opener is None else opener
        self._worker_slots = threading.BoundedSemaphore(_MAX_INFLIGHT_ATTEMPT_WORKERS)

    @property
    def base_url(self) -> str:
        return self._base_url

    @property
    def endpoint(self) -> str:
        return self._endpoint

    @property
    def model(self) -> str:
        return self._model

    @property
    def api_key_env(self) -> str:
        return self._api_key_env

    @property
    def timeout(self) -> float:
        return self._timeout

    @property
    def max_retries(self) -> int:
        return self._max_retries

    @property
    def allow_remote(self) -> bool:
        return self._allow_remote

    @property
    def is_loopback(self) -> bool:
        return self._is_loopback

    @property
    def clock(self) -> Callable[[], float]:
        return self._clock

    def __repr__(self) -> str:
        return (
            f"HttpChatGateway(base_url={self._base_url!r}, model={self._model!r}, "
            f"api_key_env={self._api_key_env!r}, timeout={self._timeout!r}, "
            f"max_retries={self._max_retries!r}, allow_remote={self._allow_remote!r})"
        )

    def _resolve_credential(self) -> Optional[str]:
        raw_cred = os.environ.get(self._api_key_env)
        has_cred = isinstance(raw_cred, str) and bool(raw_cred.strip())
        if not self._is_loopback and not has_cred:
            raise ContractViolation(
                f"Remote System 2 endpoint requires non-empty environment variable {self._api_key_env!r}"
            )
        if not has_cred:
            return None
        assert raw_cred is not None
        if "\r" in raw_cred or "\n" in raw_cred or "\x00" in raw_cred:
            raise ContractViolation(
                f"Credential in environment variable {self._api_key_env!r} contains forbidden control characters"
            )
        return raw_cred

    def redact_text(self, text: str) -> str:
        """Redact active environment credential if present in text."""
        raw_cred = os.environ.get(self._api_key_env)
        if not isinstance(raw_cred, str) or not raw_cred.strip():
            return text
        return _redact_credential(text, raw_cred)

    def _prepare_socket_read_deadline(
        self,
        *,
        resp: Any,
        resp_sockets: Sequence[Any],
        req_deadline: float,
        watchdog_ctx: _WatchdogContext,
        cred_val: Optional[str],
    ) -> None:
        rem = req_deadline - self._clock()
        if watchdog_ctx.fired.is_set() or rem <= 0.0:
            for sock in resp_sockets:
                _abort_single_socket(sock)
            _raise_redacted(
                "System 2 HTTP request exceeded timeout deadline",
                cred_val,
            )
        if not getattr(resp, "closed", False):
            for sock in resp_sockets:
                if getattr(sock, "_closed", False):
                    continue
                settimeout_fn = getattr(sock, "settimeout", None)
                if callable(settimeout_fn):
                    try:
                        settimeout_fn(rem)
                    except OSError:
                        if watchdog_ctx.fired.is_set() or (
                            req_deadline - self._clock() <= 0.0
                        ):
                            _raise_redacted(
                                "System 2 HTTP request exceeded timeout deadline",
                                cred_val,
                            )

    def _check_post_read_deadline(
        self,
        *,
        resp_sockets: Sequence[Any],
        req_deadline: float,
        watchdog_ctx: _WatchdogContext,
        cred_val: Optional[str],
    ) -> None:
        if watchdog_ctx.fired.is_set() or (req_deadline - self._clock() <= 0.0):
            for sock in resp_sockets:
                _abort_single_socket(sock)
            _raise_redacted(
                "System 2 HTTP request exceeded timeout deadline",
                cred_val,
            )

    def _read_strict_chunked_body(
        self,
        *,
        resp: Any,
        raw_fp: Any,
        resp_sockets: Sequence[Any],
        req_deadline: float,
        watchdog_ctx: _WatchdogContext,
        cred_val: Optional[str],
    ) -> bytes:
        """Read RFC 9112 chunked transfer-coding with strict CRLF and trailer EOF enforcement."""
        max_line = getattr(http.client, "_MAXLINE", 65536)
        fp_read1 = getattr(raw_fp, "read1", None)
        use_fp_read1 = callable(fp_read1)
        chunks: List[bytes] = []
        total_bytes = 0

        while True:
            self._prepare_socket_read_deadline(
                resp=resp,
                resp_sockets=resp_sockets,
                req_deadline=req_deadline,
                watchdog_ctx=watchdog_ctx,
                cred_val=cred_val,
            )
            size_line = raw_fp.readline(max_line + 1)
            self._check_post_read_deadline(
                resp_sockets=resp_sockets,
                req_deadline=req_deadline,
                watchdog_ctx=watchdog_ctx,
                cred_val=cred_val,
            )
            if len(size_line) > max_line:
                raise http.client.LineTooLong("chunk size")
            if not size_line.endswith(b"\r\n"):
                raise http.client.IncompleteRead(b"".join(chunks), 2)

            raw_size_header = size_line[:-2]
            if b"\r" in raw_size_header or b"\x00" in raw_size_header:
                for sock in resp_sockets:
                    _abort_single_socket(sock)
                _raise_redacted(
                    "System 2 chunked HTTP response contains malformed chunk-size line",
                    cred_val,
                    retryable=True,
                )
            size_token = raw_size_header.split(b";", 1)[0].strip(b" \t")
            if not size_token or any(b not in _ASCII_HEX_BYTES for b in size_token):
                for sock in resp_sockets:
                    _abort_single_socket(sock)
                _raise_redacted(
                    "System 2 chunked HTTP response contains invalid hexadecimal chunk size",
                    cred_val,
                    retryable=True,
                )
            chunk_size = int(size_token, 16)

            if chunk_size > 0:
                if total_bytes + chunk_size > _MAX_RESPONSE_BYTES:
                    for sock in resp_sockets:
                        _abort_single_socket(sock)
                    _raise_redacted(
                        "System 2 HTTP response body exceeded maximum size limit",
                        cred_val,
                    )

                rem_chunk = chunk_size
                while rem_chunk > 0:
                    self._prepare_socket_read_deadline(
                        resp=resp,
                        resp_sockets=resp_sockets,
                        req_deadline=req_deadline,
                        watchdog_ctx=watchdog_ctx,
                        cred_val=cred_val,
                    )
                    step = min(_READ_CHUNK_SIZE, rem_chunk)
                    part = fp_read1(step) if use_fp_read1 else raw_fp.read(step)
                    self._check_post_read_deadline(
                        resp_sockets=resp_sockets,
                        req_deadline=req_deadline,
                        watchdog_ctx=watchdog_ctx,
                        cred_val=cred_val,
                    )
                    if not part:
                        raise http.client.IncompleteRead(b"".join(chunks), rem_chunk)
                    chunks.append(part)
                    part_len = len(part)
                    rem_chunk -= part_len
                    total_bytes += part_len

                crlf_parts: List[bytes] = []
                rem_crlf = 2
                while rem_crlf > 0:
                    self._prepare_socket_read_deadline(
                        resp=resp,
                        resp_sockets=resp_sockets,
                        req_deadline=req_deadline,
                        watchdog_ctx=watchdog_ctx,
                        cred_val=cred_val,
                    )
                    piece = (
                        fp_read1(rem_crlf) if use_fp_read1 else raw_fp.read(rem_crlf)
                    )
                    self._check_post_read_deadline(
                        resp_sockets=resp_sockets,
                        req_deadline=req_deadline,
                        watchdog_ctx=watchdog_ctx,
                        cred_val=cred_val,
                    )
                    if not piece:
                        raise http.client.IncompleteRead(b"".join(chunks), rem_crlf)
                    crlf_parts.append(piece)
                    rem_crlf -= len(piece)

                if b"".join(crlf_parts) != b"\r\n":
                    for sock in resp_sockets:
                        _abort_single_socket(sock)
                    _raise_redacted(
                        "System 2 chunked HTTP response missing CRLF after chunk payload",
                        cred_val,
                        retryable=True,
                    )
                continue

            trailer_count = 0
            while True:
                self._prepare_socket_read_deadline(
                    resp=resp,
                    resp_sockets=resp_sockets,
                    req_deadline=req_deadline,
                    watchdog_ctx=watchdog_ctx,
                    cred_val=cred_val,
                )
                tline = raw_fp.readline(max_line + 1)
                self._check_post_read_deadline(
                    resp_sockets=resp_sockets,
                    req_deadline=req_deadline,
                    watchdog_ctx=watchdog_ctx,
                    cred_val=cred_val,
                )
                if len(tline) > max_line:
                    raise http.client.LineTooLong("trailer line")
                if not tline.endswith(b"\r\n"):
                    raise http.client.IncompleteRead(b"".join(chunks), 2)
                if tline == b"\r\n":
                    resp.close()
                    return b"".join(chunks)

                trailer_count += 1
                if trailer_count > _MAX_TRAILER_LINES:
                    for sock in resp_sockets:
                        _abort_single_socket(sock)
                    _raise_redacted(
                        "System 2 chunked HTTP response exceeded maximum trailer header limit",
                        cred_val,
                    )
                raw_trailer_field = tline[:-2]
                colon_idx = raw_trailer_field.find(b":")
                if (
                    colon_idx <= 0
                    or b"\r" in raw_trailer_field
                    or b"\x00" in raw_trailer_field
                    or any(
                        b <= 0x20 or b >= 0x7F
                        for b in raw_trailer_field[:colon_idx]
                    )
                ):
                    for sock in resp_sockets:
                        _abort_single_socket(sock)
                    _raise_redacted(
                        "System 2 chunked HTTP response contains malformed trailer header line",
                        cred_val,
                        retryable=True,
                    )

    def _execute_single_http_attempt(
        self,
        req: urllib.request.Request,
        *,
        req_deadline: float,
        cred_val: Optional[str],
        watchdog_ctx: _WatchdogContext,
        track_sockets: bool,
    ) -> bytes:
        prev_ctx = getattr(_ACTIVE_WATCHDOG, "context", None)
        resp: Optional[Any] = None
        resp_sockets: List[Any] = []
        try:
            if track_sockets:
                _ACTIVE_WATCHDOG.context = watchdog_ctx
            rem_open = req_deadline - self._clock()
            if watchdog_ctx.fired.is_set() or rem_open <= 0.0:
                _raise_redacted(
                    "System 2 HTTP request exceeded timeout deadline",
                    cred_val,
                )

            resp = self._opener.open(req, timeout=rem_open)
            resp_sockets = _extract_response_sockets(resp)
            if track_sockets and not watchdog_ctx.register_sockets(resp_sockets):
                _raise_redacted(
                    "System 2 HTTP request exceeded timeout deadline",
                    cred_val,
                )
            if watchdog_ctx.fired.is_set() or (req_deadline - self._clock() <= 0.0):
                for sock in resp_sockets:
                    _abort_single_socket(sock)
                _raise_redacted(
                    "System 2 HTTP request exceeded timeout deadline",
                    cred_val,
                )

            status = getattr(resp, "status", None)
            if status is None:
                status = resp.getcode()
            if status != 200:
                _raise_redacted(
                    f"System 2 HTTP endpoint returned unexpected status {status}",
                    cred_val,
                )

            try:
                declared_len = _validate_response_framing(resp)
            except ContractViolation as exc:
                for sock in resp_sockets:
                    _abort_single_socket(sock)
                _raise_redacted(str(exc), cred_val, exc)

            if bool(getattr(resp, "chunked", False)):
                raw_fp = getattr(resp, "fp", None)
                if raw_fp is None:
                    _raise_redacted(
                        "System 2 chunked HTTP response terminated before final zero chunk",
                        cred_val,
                        retryable=True,
                    )
                return self._read_strict_chunked_body(
                    resp=resp,
                    raw_fp=raw_fp,
                    resp_sockets=resp_sockets,
                    req_deadline=req_deadline,
                    watchdog_ctx=watchdog_ctx,
                    cred_val=cred_val,
                )

            read1_fn = getattr(resp, "read1", None)
            use_read1 = callable(read1_fn)
            chunks: List[bytes] = []
            total_bytes = 0
            while True:
                self._prepare_socket_read_deadline(
                    resp=resp,
                    resp_sockets=resp_sockets,
                    req_deadline=req_deadline,
                    watchdog_ctx=watchdog_ctx,
                    cred_val=cred_val,
                )

                chunk = (
                    read1_fn(_READ_CHUNK_SIZE)
                    if use_read1
                    else resp.read(_READ_CHUNK_SIZE)
                )
                self._check_post_read_deadline(
                    resp_sockets=resp_sockets,
                    req_deadline=req_deadline,
                    watchdog_ctx=watchdog_ctx,
                    cred_val=cred_val,
                )
                if not chunk:
                    rem_length = getattr(resp, "length", None)
                    if (
                        isinstance(rem_length, int)
                        and not isinstance(rem_length, bool)
                        and rem_length > 0
                    ):
                        _raise_redacted(
                            "System 2 HTTP response body truncated before declared Content-Length",
                            cred_val,
                            retryable=True,
                        )
                    if declared_len is not None and total_bytes != declared_len:
                        _raise_redacted(
                            f"System 2 HTTP response body truncated: expected {declared_len} bytes, got {total_bytes}",
                            cred_val,
                            retryable=True,
                        )
                    break
                total_bytes += len(chunk)
                if total_bytes > _MAX_RESPONSE_BYTES:
                    for sock in resp_sockets:
                        _abort_single_socket(sock)
                    _raise_redacted(
                        "System 2 HTTP response body exceeded maximum size limit",
                        cred_val,
                    )
                chunks.append(chunk)
            return b"".join(chunks)
        except urllib.error.HTTPError as exc:
            status_code = exc.code
            try:
                exc.close()
            except Exception:
                pass
            if watchdog_ctx.fired.is_set() or (req_deadline - self._clock() <= 0.0):
                _raise_redacted(
                    "System 2 HTTP request exceeded timeout deadline",
                    cred_val,
                )
            _raise_redacted(
                f"System 2 HTTP request failed with status {status_code}",
                cred_val,
            )
        except http.client.IncompleteRead as exc:
            if watchdog_ctx.fired.is_set() or (req_deadline - self._clock() <= 0.0):
                _raise_redacted(
                    "System 2 HTTP request exceeded timeout deadline",
                    cred_val,
                    exc,
                )
            _raise_redacted(
                f"System 2 HTTP response body truncated before completion: {exc}",
                cred_val,
                exc,
                retryable=True,
            )
        except (
            urllib.error.URLError,
            TimeoutError,
            socket.timeout,
            http.client.HTTPException,
            ConnectionError,
            OSError,
            ValueError,
        ) as exc:
            if watchdog_ctx.fired.is_set() or (req_deadline - self._clock() <= 0.0):
                _raise_redacted(
                    "System 2 HTTP request exceeded timeout deadline",
                    cred_val,
                    exc,
                )
            _raise_redacted(
                f"System 2 HTTP request failed: {exc}",
                cred_val,
                exc,
            )
        finally:
            if track_sockets:
                _ACTIVE_WATCHDOG.context = prev_ctx
            if resp is not None:
                if watchdog_ctx.fired.is_set():
                    for sock in resp_sockets:
                        _abort_single_socket(sock)
                try:
                    resp.close()
                except Exception:
                    pass

    def chat_completion(
        self,
        messages: Sequence[Mapping[str, str]],
        *,
        temperature: float,
        timeout: Optional[float] = None,
    ) -> str:
        """Send a single /v1/chat/completions POST request and return choices[0].message.content."""
        valid_messages = _validate_messages(messages)
        temp_f = validate_temperature(temperature, "temperature")
        if timeout is None:
            req_timeout = self._timeout
        else:
            req_timeout = _require_nonnegative_finite_float(timeout, "timeout")
            if req_timeout <= 0.0:
                raise ContractViolation(
                    "System 2 HTTP request timeout budget exhausted before dispatch"
                )

        cred_val = self._resolve_credential()

        req_payload: Dict[str, Any] = {
            "model": self._model,
            "temperature": temp_f,
            "messages": valid_messages,
        }
        try:
            body_bytes = json.dumps(
                req_payload, ensure_ascii=False, allow_nan=False
            ).encode("utf-8")
        except (TypeError, ValueError) as exc:
            _raise_redacted(
                f"Failed to serialize System 2 chat request: {exc}",
                cred_val,
                exc,
            )

        headers: Dict[str, str] = {
            "Content-Type": "application/json; charset=utf-8",
            "Accept": "application/json",
        }
        if cred_val is not None:
            headers["Authorization"] = "Bearer " + cred_val

        req = urllib.request.Request(
            self._endpoint,
            data=body_bytes,
            method="POST",
            headers=headers,
        )
        req_deadline = self._clock() + req_timeout
        watchdog_ctx = _WatchdogContext()
        use_async_attempt = self._clock is time.monotonic
        if not use_async_attempt:
            raw_bytes = self._execute_single_http_attempt(
                req,
                req_deadline=req_deadline,
                cred_val=cred_val,
                watchdog_ctx=watchdog_ctx,
                track_sockets=False,
            )
        else:
            if not self._worker_slots.acquire(blocking=False):
                _raise_redacted(
                    "System 2 HTTP gateway concurrent in-flight worker limit exceeded",
                    cred_val,
                )
            done_event = threading.Event()
            result_box: List[Optional[bytes]] = [None]
            error_box: List[Optional[BaseException]] = [None]

            def _attempt_worker() -> None:
                try:
                    result_box[0] = self._execute_single_http_attempt(
                        req,
                        req_deadline=req_deadline,
                        cred_val=cred_val,
                        watchdog_ctx=watchdog_ctx,
                        track_sockets=True,
                    )
                except BaseException as exc:
                    error_box[0] = exc
                finally:
                    self._worker_slots.release()
                    done_event.set()

            worker = threading.Thread(
                target=_attempt_worker,
                name="System2HttpAttemptWorker",
                daemon=True,
            )
            try:
                worker.start()
            except BaseException as exc:
                self._worker_slots.release()
                _raise_redacted(
                    f"System 2 HTTP worker failed to start: {exc}",
                    cred_val,
                    exc,
                )

            rem_wait = max(0.0, req_deadline - self._clock())
            finished = done_event.wait(timeout=rem_wait)
            if (
                not finished
                or watchdog_ctx.fired.is_set()
                or (req_deadline - self._clock() <= 0.0)
            ):
                aborted_sockets = watchdog_ctx.fire()
                join_budget = (
                    0.05
                    if aborted_sockets > 0
                    else min(0.02, max(0.005, req_timeout * 0.25))
                )
                worker.join(timeout=join_budget)
                _raise_redacted(
                    "System 2 HTTP request exceeded timeout deadline",
                    cred_val,
                )

            worker.join(timeout=1.0)
            captured_exc = error_box[0]
            if captured_exc is not None:
                if isinstance(captured_exc, ContractViolation):
                    raise captured_exc
                _raise_redacted(
                    f"System 2 HTTP request failed: {captured_exc}",
                    cred_val,
                    captured_exc,
                )
            assert result_box[0] is not None
            raw_bytes = result_box[0]

        try:
            raw_text = raw_bytes.decode("utf-8")
        except UnicodeDecodeError as exc:
            _raise_redacted(
                f"System 2 HTTP response is not valid UTF-8: {exc}",
                cred_val,
                exc,
            )

        try:
            parsed = json.loads(
                raw_text,
                parse_constant=_reject_nonfinite,
                parse_float=_parse_finite_float,
            )
        except (json.JSONDecodeError, ValueError, RecursionError) as exc:
            _raise_redacted(
                f"System 2 HTTP response is not valid finite JSON: {exc}",
                cred_val,
                exc,
            )

        if not isinstance(parsed, dict):
            _raise_redacted(
                f"System 2 HTTP response must be a JSON object, got {type(parsed).__name__}",
                cred_val,
            )
        choices = parsed.get("choices")
        if not isinstance(choices, list) or not choices:
            _raise_redacted(
                "System 2 HTTP response missing non-empty 'choices' list",
                cred_val,
            )
        first_choice = choices[0]
        if not isinstance(first_choice, dict):
            _raise_redacted(
                "System 2 HTTP response choices[0] must be a JSON object",
                cred_val,
            )
        message = first_choice.get("message")
        if not isinstance(message, dict):
            _raise_redacted(
                "System 2 HTTP response choices[0].message must be a JSON object",
                cred_val,
            )
        content = message.get("content")
        if not isinstance(content, str):
            _raise_redacted(
                "System 2 HTTP response choices[0].message.content must be a string",
                cred_val,
            )
        if watchdog_ctx.fired.is_set() or (req_deadline - self._clock() <= 0.0):
            _raise_redacted(
                "System 2 HTTP request exceeded timeout deadline",
                cred_val,
            )
        return content


def _parse_candidates_content(raw_content: str) -> Tuple[Candidate, ...]:
    try:
        decoded = json.loads(
            raw_content,
            parse_constant=_reject_nonfinite,
            parse_float=_parse_finite_float,
        )
    except (json.JSONDecodeError, ValueError, RecursionError) as exc:
        raise ContractViolation(
            f"PolicyGenerator response content is not valid finite JSON: {type(exc).__name__}"
        ) from None

    if isinstance(decoded, dict):
        keys = set(decoded.keys())
        if keys != {"candidates"}:
            raise ContractViolation(
                "PolicyGenerator JSON object must contain exactly the 'candidates' key"
            )
        raw_items = decoded["candidates"]
    elif isinstance(decoded, list):
        raw_items = decoded
    else:
        raise ContractViolation(
            "PolicyGenerator JSON content must be an object with 'candidates' or a list"
        )

    if not isinstance(raw_items, list) or not raw_items:
        raise ContractViolation("PolicyGenerator candidates list must be non-empty")

    candidates: List[Candidate] = []
    for idx, item in enumerate(raw_items):
        if not isinstance(item, dict):
            raise ContractViolation(
                f"PolicyGenerator candidates[{idx}] must be a JSON object"
            )
        extra_keys = set(item.keys()) - _ALLOWED_CANDIDATE_KEYS
        if extra_keys:
            raise ContractViolation(
                f"PolicyGenerator candidates[{idx}] contains unknown field(s): {sorted(extra_keys)!r}"
            )
        if "action_id" not in item:
            raise ContractViolation(
                f"PolicyGenerator candidates[{idx}] missing required 'action_id'"
            )
        action_id = item["action_id"]
        if not isinstance(action_id, str) or not action_id.strip():
            raise ContractViolation(
                f"PolicyGenerator candidates[{idx}].action_id must be a non-empty string"
            )

        description = item.get("description", "")
        if not isinstance(description, str):
            raise ContractViolation(
                f"PolicyGenerator candidates[{idx}].description must be a string"
            )

        probability = item.get("probability", None)
        if probability is not None:
            if isinstance(probability, bool) or not isinstance(probability, (int, float)):
                raise ContractViolation(
                    f"PolicyGenerator candidates[{idx}].probability must be a finite number or null"
                )
            try:
                prob_f = float(probability)
            except OverflowError:
                raise ContractViolation(
                    f"PolicyGenerator candidates[{idx}].probability overflowed float range"
                ) from None
            if not math.isfinite(prob_f):
                raise ContractViolation(
                    f"PolicyGenerator candidates[{idx}].probability must be finite"
                )
            probability = prob_f

        candidates.append(
            Candidate(
                action_id=action_id,
                description=description,
                probability=probability,
            )
        )

    return validate_candidate_sequence(candidates)


class HttpPolicyGenerator:
    """High-temperature System 2 PolicyGenerator backed by HttpChatGateway with bounded retries."""

    def __init__(
        self,
        gateway: HttpChatGateway,
        *,
        default_temperature: float = DEFAULT_POLICY_TEMPERATURE,
        system_prompt: Optional[str] = None,
    ) -> None:
        if not isinstance(gateway, HttpChatGateway):
            raise ContractViolation(
                f"gateway must be an HttpChatGateway instance, got {type(gateway).__name__}"
            )
        valid_temp = validate_temperature(default_temperature, "default_temperature")
        if system_prompt is not None:
            _require_nonempty_str(system_prompt, "system_prompt")
        self._gateway = gateway
        self._default_temperature = valid_temp
        self._system_prompt = (
            _DEFAULT_POLICY_SYSTEM_PROMPT if system_prompt is None else system_prompt
        )

    @property
    def gateway(self) -> HttpChatGateway:
        return self._gateway

    @property
    def default_temperature(self) -> float:
        return self._default_temperature

    def __repr__(self) -> str:
        return (
            f"HttpPolicyGenerator(gateway={self._gateway!r}, "
            f"default_temperature={self._default_temperature!r})"
        )

    def generate_candidates(
        self,
        snapshot: StateSnapshot,
        *,
        temperature: Optional[float] = None,
        timeout: Optional[float] = None,
    ) -> Tuple[Candidate, ...]:
        """Generate and validate Candidate Action tuple within a single shared call deadline."""
        valid_snap = _validate_snapshot(snapshot, "snapshot")
        eff_temp = (
            self._default_temperature
            if temperature is None
            else validate_temperature(temperature, "temperature")
        )
        if timeout is None:
            eff_timeout = self._gateway.timeout
        else:
            eff_timeout = _require_nonnegative_finite_float(timeout, "timeout")
            if eff_timeout == 0.0:
                raise ContractViolation(
                    "PolicyGenerator call timeout budget exhausted before dispatch"
                )

        messages: List[Dict[str, str]] = [
            {"role": "system", "content": self._system_prompt},
            {
                "role": "user",
                "content": (
                    f"Node: {valid_snap.node_id} (depth={valid_snap.depth})\n\n"
                    f"{valid_snap.to_text()}"
                ),
            },
        ]

        clock = self._gateway.clock
        call_deadline = clock() + eff_timeout
        max_attempts = 1 + self._gateway.max_retries

        for attempt in range(max_attempts):
            remaining = call_deadline - clock()
            if remaining <= 0.0:
                raise ContractViolation(
                    f"PolicyGenerator shared call deadline exhausted before attempt {attempt + 1}/{max_attempts}"
                )

            try:
                raw_content = self._gateway.chat_completion(
                    messages,
                    temperature=eff_temp,
                    timeout=remaining,
                )
            except _RetryableResponseViolation as exc:
                safe_msg = self._gateway.redact_text(str(exc))
                if attempt + 1 >= max_attempts:
                    raise ContractViolation(safe_msg) from None
                if call_deadline - clock() <= 0.0:
                    raise ContractViolation(
                        f"PolicyGenerator shared call deadline exhausted after invalid response: {safe_msg}"
                    ) from None
                continue

            try:
                candidates = _parse_candidates_content(raw_content)
            except ContractViolation as exc:
                safe_msg = self._gateway.redact_text(str(exc))
                if attempt + 1 >= max_attempts:
                    raise ContractViolation(safe_msg) from None
                if call_deadline - clock() <= 0.0:
                    raise ContractViolation(
                        f"PolicyGenerator shared call deadline exhausted after invalid response: {safe_msg}"
                    ) from None
            else:
                if call_deadline - clock() <= 0.0:
                    raise ContractViolation(
                        "PolicyGenerator shared call deadline exhausted before completion"
                    )
                return candidates

        raise ContractViolation("PolicyGenerator exhausted retry attempts")


class HttpFinalExecutor:
    """Low-temperature System 2 FinalExecutor backed by HttpChatGateway."""

    def __init__(
        self,
        gateway: HttpChatGateway,
        *,
        default_temperature: float = DEFAULT_EXECUTOR_TEMPERATURE,
        system_prompt: Optional[str] = None,
    ) -> None:
        if not isinstance(gateway, HttpChatGateway):
            raise ContractViolation(
                f"gateway must be an HttpChatGateway instance, got {type(gateway).__name__}"
            )
        valid_temp = validate_temperature(default_temperature, "default_temperature")
        if system_prompt is not None:
            _require_nonempty_str(system_prompt, "system_prompt")
        self._gateway = gateway
        self._default_temperature = valid_temp
        self._system_prompt = (
            _DEFAULT_EXECUTOR_SYSTEM_PROMPT if system_prompt is None else system_prompt
        )

    @property
    def gateway(self) -> HttpChatGateway:
        return self._gateway

    @property
    def default_temperature(self) -> float:
        return self._default_temperature

    def __repr__(self) -> str:
        return (
            f"HttpFinalExecutor(gateway={self._gateway!r}, "
            f"default_temperature={self._default_temperature!r})"
        )

    def execute(
        self,
        golden_trajectory: Sequence[str],
        final_snapshot: StateSnapshot,
        *,
        temperature: Optional[float] = None,
        timeout: Optional[float] = None,
    ) -> str:
        """Synthesize a non-empty final output from the Golden Trajectory and terminal snapshot."""
        traj_tuple = _validate_golden_trajectory(golden_trajectory)
        valid_snap = _validate_snapshot(final_snapshot, "final_snapshot")
        eff_temp = (
            self._default_temperature
            if temperature is None
            else validate_temperature(temperature, "temperature")
        )
        eff_timeout: Optional[float]
        if timeout is None:
            eff_timeout = None
        else:
            eff_timeout = _require_nonnegative_finite_float(timeout, "timeout")
            if eff_timeout == 0.0:
                raise ContractViolation(
                    "FinalExecutor call timeout budget exhausted before dispatch"
                )

        path_text = " -> ".join(traj_tuple)
        messages: List[Dict[str, str]] = [
            {"role": "system", "content": self._system_prompt},
            {
                "role": "user",
                "content": (
                    f"Golden Trajectory: {path_text}\n"
                    f"Terminal Node: {valid_snap.node_id} (depth={valid_snap.depth})\n\n"
                    f"{valid_snap.to_text()}"
                ),
            },
        ]

        exec_budget = self._gateway.timeout if eff_timeout is None else eff_timeout
        exec_deadline = self._gateway.clock() + exec_budget
        content = self._gateway.chat_completion(
            messages,
            temperature=eff_temp,
            timeout=exec_budget,
        )
        if not isinstance(content, str) or not content.strip():
            raise ContractViolation(
                "FinalExecutor received empty or whitespace-only response content"
            )
        if exec_deadline - self._gateway.clock() <= 0.0:
            raise ContractViolation(
                "FinalExecutor call deadline exhausted before completion"
            )
        return content


PolicyGenerator = HttpPolicyGenerator
FinalExecutor = HttpFinalExecutor
