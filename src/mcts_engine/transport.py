from __future__ import annotations

import concurrent.futures
import http.client
import inspect
import json
import math
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable, Dict, List, Mapping, Optional, Tuple

from mcts_engine.adapter import KevClientProtocol
from mcts_engine.errors import ContractViolation, EngineError, System1Unavailable
from mcts_engine.models import StateSnapshot


def _reject_nonfinite(literal: str) -> Any:
    raise ValueError(f"Non-standard JSON constant {literal!r} is not allowed")


def _require_nonempty_str(value: Any, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ContractViolation(
            f"Field {field_name!r} must be a non-empty string"
        )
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


def _require_one_question_per_request(value: Any) -> bool:
    if not isinstance(value, bool) or value is not True:
        raise ContractViolation(
            "one_question_per_request must be True to enforce single-question isolation"
        )
    return True


def _validate_loopback_endpoint(base_url: Any) -> str:
    url_str = _require_nonempty_str(base_url, "base_url")
    parsed = urllib.parse.urlsplit(url_str)
    if parsed.scheme != "http":
        raise ContractViolation(
            f"HttpSystemOneTransport requires 'http' scheme, got {parsed.scheme!r}"
        )
    if parsed.hostname != "127.0.0.1":
        raise ContractViolation(
            f"HttpSystemOneTransport only allows loopback host '127.0.0.1', got {parsed.hostname!r}"
        )
    if parsed.username is not None or parsed.password is not None:
        raise ContractViolation(
            "HttpSystemOneTransport base_url must not contain credentials"
        )
    if parsed.query or parsed.fragment:
        raise ContractViolation(
            "HttpSystemOneTransport base_url must not contain query or fragment"
        )
    try:
        port = parsed.port
    except ValueError as exc:
        raise ContractViolation(f"Invalid port in base_url: {url_str!r}") from exc
    if port is None or port < 1 or port > 65535:
        raise ContractViolation(
            f"HttpSystemOneTransport requires explicit port in [1, 65535], got {port!r}"
        )
    if parsed.path not in ("", "/", "/v1/systemone"):
        raise ContractViolation(
            f"HttpSystemOneTransport unexpected base_url path {parsed.path!r}"
        )
    return f"http://127.0.0.1:{port}/v1/systemone"


def _resolve_state_text(state: Any) -> str:
    if isinstance(state, StateSnapshot):
        text = state.to_text()
    elif isinstance(state, str):
        text = state
    else:
        raise ContractViolation(
            f"state must be StateSnapshot or str, got {type(state).__name__}"
        )
    if not text.strip():
        raise ContractViolation("state must not be empty or whitespace-only")
    return text


def _supports_timeout_kwarg(fn: Any) -> bool:
    try:
        sig = inspect.signature(fn)
    except (ValueError, TypeError):
        return False
    for param in sig.parameters.values():
        if param.kind == inspect.Parameter.VAR_KEYWORD:
            return True
        if param.name == "timeout" and param.kind in (
            inspect.Parameter.KEYWORD_ONLY,
            inspect.Parameter.POSITIONAL_OR_KEYWORD,
        ):
            return True
    return False


def _translate_bridge_error(exc: BaseException) -> EngineError:
    if isinstance(exc, EngineError):
        return exc
    mro_names = [cls.__name__ for cls in type(exc).__mro__]
    if any(
        "ResponseError" in name or name == "JSONDecodeError"
        for name in mro_names
    ) or isinstance(exc, ValueError):
        return ContractViolation(f"System 1 bridge response contract failure: {exc}")
    return System1Unavailable(f"System 1 bridge call failed: {exc}")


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


class HttpSystemOneTransport:
    """Standard-library HTTP transport implementing KevClientProtocol over /v1/systemone."""

    def __init__(
        self,
        base_url: str = "http://127.0.0.1:8008",
        *,
        model: str = "kev-4b",
        timeout: float = 2.0,
        one_question_per_request: bool = True,
    ) -> None:
        self._endpoint = _validate_loopback_endpoint(base_url)
        self.base_url = self._endpoint[: -len("/v1/systemone")]
        self.model = _require_nonempty_str(model, "model")
        self.timeout = _require_positive_finite_float(timeout, "timeout")
        self.one_question_per_request = _require_one_question_per_request(
            one_question_per_request
        )
        self._opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}),
            _NoRedirectHandler(),
        )

    def _send_single_question(
        self,
        state_text: str,
        used_model: str,
        qid: str,
        qspec: Dict[str, Any],
        req_timeout: float,
    ) -> Tuple[str, Dict[str, Any]]:
        if req_timeout <= 0.0:
            raise System1Unavailable(
                "System 1 HTTP request budget exhausted before dispatch"
            )
        payload: Dict[str, Any] = {
            "state": state_text,
            "model": used_model,
            "questions": {qid: qspec},
        }
        try:
            body_bytes = json.dumps(
                payload, ensure_ascii=False, allow_nan=False
            ).encode("utf-8")
        except (TypeError, ValueError) as exc:
            raise ContractViolation(
                f"Failed to serialize System 1 request for {qid!r}: {exc}"
            ) from exc

        req = urllib.request.Request(
            self._endpoint,
            data=body_bytes,
            method="POST",
            headers={
                "Content-Type": "application/json; charset=utf-8",
                "Accept": "application/json",
            },
        )
        try:
            with self._opener.open(req, timeout=req_timeout) as resp:
                status = getattr(resp, "status", None)
                if status is None:
                    status = resp.getcode()
                if status != 200:
                    raise System1Unavailable(
                        f"System 1 HTTP endpoint returned unexpected status {status}"
                    )
                raw_bytes = resp.read()
        except urllib.error.HTTPError as exc:
            err_desc = str(exc)
            try:
                exc.close()
            except Exception:
                pass
            raise System1Unavailable(
                f"System 1 HTTP request failed for {qid!r}: {err_desc}"
            ) from exc
        except (
            urllib.error.URLError,
            TimeoutError,
            socket.timeout,
            http.client.HTTPException,
            ConnectionError,
            OSError,
        ) as exc:
            raise System1Unavailable(
                f"System 1 HTTP request failed for {qid!r}: {exc}"
            ) from exc

        try:
            raw_text = raw_bytes.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ContractViolation(
                f"System 1 HTTP response for {qid!r} is not valid UTF-8: {exc}"
            ) from exc

        try:
            parsed = json.loads(raw_text, parse_constant=_reject_nonfinite)
        except (json.JSONDecodeError, ValueError, RecursionError) as exc:
            raise ContractViolation(
                f"System 1 HTTP response for {qid!r} is not valid finite JSON: {exc}"
            ) from exc

        if not isinstance(parsed, dict):
            raise ContractViolation(
                f"System 1 HTTP response for {qid!r} must be a JSON object, got {type(parsed).__name__}"
            )

        if "ok" in parsed:
            ok_val = parsed["ok"]
            if not isinstance(ok_val, bool):
                raise ContractViolation(
                    f"System 1 HTTP response 'ok' must be bool, got {type(ok_val).__name__}"
                )
            if ok_val is False:
                raise ContractViolation("System 1 HTTP response reported ok=False")

        if "model" in parsed:
            raw_model = parsed["model"]
            if not isinstance(raw_model, str) or not raw_model.strip():
                raise ContractViolation(
                    f"System 1 HTTP response 'model' must be a non-empty string, got {raw_model!r}"
                )
            resp_model = raw_model
        else:
            resp_model = used_model

        answers = parsed.get("answers")
        if not isinstance(answers, Mapping):
            raise ContractViolation(
                f"System 1 HTTP response for {qid!r} missing 'answers' mapping"
            )
        if qid not in answers:
            raise ContractViolation(
                f"System 1 HTTP response missing answer for question {qid!r}"
            )
        ans_entry = answers[qid]
        if not isinstance(ans_entry, Mapping):
            raise ContractViolation(
                f"System 1 HTTP response answer for {qid!r} must be a mapping"
            )
        return resp_model, dict(ans_entry)

    def system_one(
        self,
        state: Any,
        questions: Mapping[str, Mapping[str, Any]],
        *,
        model: Optional[str] = None,
        one_question_per_request: Optional[bool] = None,
        timeout: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Dispatch single-question POST /v1/systemone requests in parallel."""
        if one_question_per_request is not None:
            _require_one_question_per_request(one_question_per_request)

        state_text = _resolve_state_text(state)
        if not isinstance(questions, Mapping) or not questions:
            raise ContractViolation("questions must be a non-empty mapping")

        items: List[Tuple[str, Dict[str, Any]]] = []
        for qid, qspec in questions.items():
            _require_nonempty_str(qid, "question_id")
            if not isinstance(qspec, Mapping):
                raise ContractViolation(
                    f"question spec for {qid!r} must be a mapping"
                )
            items.append((qid, dict(qspec)))

        used_model = self.model if model is None else _require_nonempty_str(model, "model")
        eff_timeout = (
            self.timeout
            if timeout is None
            else _require_positive_finite_float(timeout, "timeout")
        )

        t0 = time.perf_counter()
        deadline = time.monotonic() + eff_timeout

        if len(items) == 1:
            qid, qspec = items[0]
            resp_model, ans = self._send_single_question(
                state_text, used_model, qid, qspec, eff_timeout
            )
            merged_answers: Dict[str, Dict[str, Any]] = {qid: ans}
        else:
            executor = ThreadPoolExecutor(
                max_workers=len(items), thread_name_prefix="sys1-http"
            )
            timed_out = False
            try:
                future_to_qid: Dict[
                    concurrent.futures.Future[Tuple[str, Dict[str, Any]]], str
                ] = {}
                for qid, qspec in items:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0.0:
                        timed_out = True
                        raise System1Unavailable(
                            "System 1 parallel HTTP budget exhausted before dispatch"
                        )
                    fut = executor.submit(
                        self._send_single_question,
                        state_text,
                        used_model,
                        qid,
                        qspec,
                        remaining,
                    )
                    future_to_qid[fut] = qid

                remaining_wait = max(0.0, deadline - time.monotonic())
                done, not_done = concurrent.futures.wait(
                    list(future_to_qid.keys()),
                    timeout=remaining_wait,
                )
                if not_done:
                    timed_out = True
                    for fut in not_done:
                        fut.cancel()
                    raise System1Unavailable(
                        f"System 1 parallel HTTP requests timed out after {eff_timeout:.3f}s"
                    )

                results_by_qid: Dict[str, Tuple[str, Dict[str, Any]]] = {}
                for fut, qid in future_to_qid.items():
                    results_by_qid[qid] = fut.result()

                resp_models: List[str] = []
                merged_answers = {}
                for qid, _ in items:
                    rm, ans = results_by_qid[qid]
                    resp_models.append(rm)
                    merged_answers[qid] = ans

                if len(set(resp_models)) > 1:
                    raise ContractViolation(
                        f"Inconsistent model values across isolated System 1 responses: {resp_models!r}"
                    )
                resp_model = resp_models[0]
            except concurrent.futures.TimeoutError as exc:
                timed_out = True
                raise System1Unavailable(
                    f"System 1 parallel HTTP requests timed out: {exc}"
                ) from exc
            except System1Unavailable:
                timed_out = True
                raise
            finally:
                if timed_out:
                    executor.shutdown(wait=False, cancel_futures=True)
                else:
                    executor.shutdown(wait=True)

        wall_ms = max(0.0, round((time.perf_counter() - t0) * 1000.0, 3))
        return {
            "model": resp_model,
            "backend": "http-systemone",
            "isolation_mode": "one_question_per_request",
            "request_count": len(items),
            "answers": merged_answers,
            "latency_ms": wall_ms,
        }


class KevClientBridge:
    """Thread-safe bridge wrapping an external KevClientProtocol without mutating timeout."""

    def __init__(
        self,
        client: Optional[KevClientProtocol] = None,
        *,
        client_factory: Optional[Callable[[], KevClientProtocol]] = None,
        default_model: Optional[str] = None,
    ) -> None:
        if client is not None and client_factory is not None:
            raise ContractViolation(
                "Provide either client or client_factory, not both"
            )
        if client is not None and callable(client) and not hasattr(client, "system_one"):
            client_factory = client  # type: ignore[assignment]
            client = None

        if client is None and client_factory is None:
            raise ContractViolation(
                "Either client or client_factory must be provided"
            )

        if client is not None:
            if not isinstance(client, KevClientProtocol):
                raise ContractViolation(
                    "client must implement KevClientProtocol.system_one()"
                )
            self._client: Optional[KevClientProtocol] = client
            self._client_factory: Optional[Callable[[], KevClientProtocol]] = None
        else:
            if not callable(client_factory):
                raise ContractViolation("client_factory must be callable")
            self._client = None
            self._client_factory = client_factory
            self._local = threading.local()

        if default_model is not None:
            _require_nonempty_str(default_model, "default_model")
        self._default_model = default_model

    def _get_target_client(self) -> KevClientProtocol:
        if self._client_factory is not None:
            target = getattr(self._local, "client", None)
            if target is None:
                try:
                    target = self._client_factory()
                except Exception as exc:
                    raise _translate_bridge_error(exc) from exc
                if not isinstance(target, KevClientProtocol):
                    raise ContractViolation(
                        "client_factory must return an instance implementing KevClientProtocol"
                    )
                self._local.client = target
            return target
        assert self._client is not None
        return self._client

    def system_one(
        self,
        state: Any,
        questions: Mapping[str, Mapping[str, Any]],
        *,
        model: Optional[str] = None,
        one_question_per_request: Optional[bool] = None,
        timeout: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Forward a single-question request without mutating any client timeout attribute."""
        if one_question_per_request is not None:
            _require_one_question_per_request(one_question_per_request)

        eff_timeout = (
            None
            if timeout is None
            else _require_positive_finite_float(timeout, "timeout")
        )
        if model is not None:
            _require_nonempty_str(model, "model")
        used_model = self._default_model if model is None else model

        target = self._get_target_client()
        call_kwargs: Dict[str, Any] = {
            "model": used_model,
            "one_question_per_request": True,
        }
        if eff_timeout is not None and _supports_timeout_kwarg(target.system_one):
            call_kwargs["timeout"] = eff_timeout

        try:
            raw_resp = target.system_one(state, questions, **call_kwargs)
        except Exception as exc:
            raise _translate_bridge_error(exc) from exc

        if not isinstance(raw_resp, Mapping):
            raise ContractViolation(
                f"Bridged client response must be a mapping, got {type(raw_resp).__name__}"
            )
        return dict(raw_resp)
