from __future__ import annotations

import inspect
import math
import time
import urllib.error
import uuid
from pathlib import Path
from typing import (
    Any,
    Dict,
    List,
    Mapping,
    Optional,
    Protocol,
    Sequence,
    Tuple,
    Union,
    runtime_checkable,
)

from mcts_engine import schema_check
from mcts_engine.config import EngineConfig
from mcts_engine.errors import ContractViolation, EngineError, System1Unavailable
from mcts_engine.models import (
    Candidate,
    ChoiceResult,
    NoulResult,
    ScoreResult,
    StateSnapshot,
)

NOUL_VIABILITY_KIND = "path_viability"
NOUL_VIABILITY_STATEMENT = "當前狀態路徑完全遵守所有領域規則與限制條件，且可安全繼續推進。"
NOUL_GOAL_COMPLETION_KIND = "goal_completion"
NOUL_GOAL_COMPLETION_STATEMENT = "當前狀態節點已完整達成任務最終目標。"

_MIN_VIABILITY_FAIL = 0.05
_MAX_VIABILITY_FAIL = 0.49
_MIN_GOAL_REACHED = 0.51
_MAX_GOAL_REACHED = 0.99


@runtime_checkable
class KevClientProtocol(Protocol):
    """Duck-typed protocol matching the System 1 HTTP client contract."""

    def system_one(
        self,
        state: Any,
        questions: Mapping[str, Mapping[str, Any]],
        *,
        model: Optional[str] = None,
        one_question_per_request: Optional[bool] = None,
    ) -> Dict[str, Any]:
        """Execute typed System 1 questions against a Fast Evaluator endpoint."""
        ...


def _require_one_question_per_request(value: Any) -> bool:
    if not isinstance(value, bool) or value is not True:
        raise ContractViolation(
            "one_question_per_request must be True to enforce single-question row isolation"
        )
    return True


def _validate_answer_entry(
    ans: Any,
    expected_qid: str,
    expected_type: str,
    forbidden_keys: Sequence[str],
) -> Mapping[str, Any]:
    if not isinstance(ans, Mapping):
        raise ContractViolation(
            f"System 1 response missing 'answers.{expected_qid}' mapping"
        )
    if "type" in ans and ans["type"] != expected_type:
        raise ContractViolation(
            f"System 1 answer {expected_qid!r} expected type {expected_type!r}, "
            f"got {ans['type']!r}"
        )
    if "question_id" in ans and ans["question_id"] != expected_qid:
        raise ContractViolation(
            f"System 1 answer {expected_qid!r} expected question_id {expected_qid!r}, "
            f"got {ans['question_id']!r}"
        )
    for key in forbidden_keys:
        if key in ans:
            raise ContractViolation(
                f"System 1 answer {expected_qid!r} contains forbidden key {key!r} "
                f"for primitive {expected_type!r}"
            )
    return ans


def _require_finite_float(value: Any, field_name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ContractViolation(
            f"Field {field_name!r} must be a finite number, got {type(value).__name__}"
        )
    try:
        fv = float(value)
    except OverflowError as exc:
        raise ContractViolation(f"Field {field_name!r} overflowed float range") from exc
    if not math.isfinite(fv):
        raise ContractViolation(f"Field {field_name!r} must be finite, got {value!r}")
    return fv


def _require_unit_prob(value: Any, field_name: str) -> float:
    fv = _require_finite_float(value, field_name)
    if fv < 0.0 or fv > 1.0:
        raise ContractViolation(
            f"Field {field_name!r} must be within [0.0, 1.0], got {fv!r}"
        )
    return fv


def _require_score_value(value: Any, field_name: str) -> float:
    fv = _require_finite_float(value, field_name)
    if fv < 1.0 or fv > 10.0:
        raise ContractViolation(
            f"Field {field_name!r} must be within [1.0, 10.0], got {fv!r}"
        )
    return fv


def _validate_noul_thresholds(
    viability_fail_threshold: Any,
    goal_reached_threshold: Any,
) -> Tuple[float, float]:
    v_fail = _require_finite_float(
        viability_fail_threshold, "viability_fail_threshold"
    )
    g_reach = _require_finite_float(
        goal_reached_threshold, "goal_reached_threshold"
    )
    if v_fail < _MIN_VIABILITY_FAIL or v_fail > _MAX_VIABILITY_FAIL:
        raise ContractViolation(
            f"viability_fail_threshold must be in [{_MIN_VIABILITY_FAIL}, {_MAX_VIABILITY_FAIL}], got {v_fail}"
        )
    if g_reach < _MIN_GOAL_REACHED or g_reach > _MAX_GOAL_REACHED:
        raise ContractViolation(
            f"goal_reached_threshold must be in [{_MIN_GOAL_REACHED}, {_MAX_GOAL_REACHED}], got {g_reach}"
        )
    if v_fail >= g_reach:
        raise ContractViolation(
            "viability_fail_threshold must be strictly less than goal_reached_threshold"
        )
    return v_fail, g_reach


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


def _translate_client_error(exc: BaseException) -> EngineError:
    if isinstance(exc, EngineError):
        return exc
    mro_names = [cls.__name__ for cls in type(exc).__mro__]
    if any(
        "ResponseError" in name or name == "JSONDecodeError"
        for name in mro_names
    ) or isinstance(exc, ValueError):
        return ContractViolation(f"System 1 client response contract failure: {exc}")
    if isinstance(exc, (TimeoutError, OSError, urllib.error.URLError, RuntimeError)):
        return System1Unavailable(f"System 1 client call failed: {exc}")
    return System1Unavailable(f"System 1 client unexpected failure: {exc}")


class System1Adapter:
    """Contract-validating adapter translating L3 primitives to KevClientProtocol."""

    def __init__(
        self,
        client: KevClientProtocol,
        *,
        model_id: str = "kev-4b",
        viability_fail_threshold: float = 0.10,
        goal_reached_threshold: float = 0.90,
        one_question_per_request: bool = True,
        schema_dir: Optional[Path] = None,
    ) -> None:
        if not isinstance(client, KevClientProtocol):
            raise ContractViolation(
                "client must implement KevClientProtocol.system_one()"
            )
        self._one_question_per_request = _require_one_question_per_request(
            one_question_per_request
        )
        v_fail, g_reach = _validate_noul_thresholds(
            viability_fail_threshold, goal_reached_threshold
        )
        self._client = client
        self._model_id = model_id
        self._viability_fail_threshold = v_fail
        self._goal_reached_threshold = g_reach
        self._schema_dir = schema_dir

    @classmethod
    def from_config(
        cls,
        client: KevClientProtocol,
        config: EngineConfig,
        *,
        one_question_per_request: bool = True,
        schema_dir: Optional[Path] = None,
    ) -> System1Adapter:
        """Build a System1Adapter initialized from validated EngineConfig thresholds."""
        _require_one_question_per_request(one_question_per_request)
        return cls(
            client,
            model_id=config.system1.model_id,
            viability_fail_threshold=config.early_stopping.viability_fail_threshold,
            goal_reached_threshold=config.early_stopping.goal_reached_threshold,
            one_question_per_request=one_question_per_request,
            schema_dir=schema_dir,
        )

    def validate_request(self, request_doc: Mapping[str, Any]) -> None:
        """Validate a system1-request payload against schema and request semantics."""
        if not isinstance(request_doc, Mapping):
            raise ContractViolation("system1-request payload must be a mapping")
        schema_check.assert_valid(
            dict(request_doc),
            "system1-request.schema.json",
            schema_dir=self._schema_dir,
        )

    def validate_response(
        self,
        response_doc: Mapping[str, Any],
        *,
        choice_requests: Optional[Dict[str, Tuple[List[str], int]]] = None,
        require_choice_request_match: bool = False,
    ) -> None:
        """Validate a system1-response payload against schema and response semantics."""
        if not isinstance(response_doc, Mapping):
            raise ContractViolation("system1-response payload must be a mapping")
        errors = schema_check.validate_instance(
            dict(response_doc),
            "system1-response.schema.json",
            schema_dir=self._schema_dir,
            include_semantics=True,
            choice_requests=choice_requests,
            require_choice_request_match=require_choice_request_match,
        )
        if errors:
            first = errors[0]
            raise ContractViolation(
                f"schema 'system1-response.schema.json' validation failed "
                f"({first.keyword} at {first.path or '/'}): {first.message}"
            )

    def _resolve_state_text(self, state: Union[StateSnapshot, str]) -> Any:
        state_text = state.to_text() if isinstance(state, StateSnapshot) else state
        if isinstance(state_text, str) and not state_text.strip():
            raise ContractViolation("state_text must not be empty or whitespace-only")
        return state_text

    def _resolve_request_id(self, primitive: str, request_id: Optional[str]) -> Any:
        if request_id is None:
            return f"req-{primitive}-{uuid.uuid4().hex[:12]}"
        if isinstance(request_id, str) and not request_id.strip():
            raise ContractViolation("request_id must not be empty or whitespace-only")
        return request_id

    def _call_system_one(
        self,
        state_text: str,
        questions: Mapping[str, Mapping[str, Any]],
        *,
        model_id: str,
        timeout: Optional[float],
    ) -> Tuple[Mapping[str, Any], float]:
        call_kwargs: Dict[str, Any] = {
            "model": model_id,
            "one_question_per_request": True,
        }
        if timeout is not None:
            timeout_val = _require_finite_float(timeout, "timeout")
            if timeout_val <= 0.0:
                raise ContractViolation(
                    f"timeout must be > 0, got {timeout_val}"
                )
            if _supports_timeout_kwarg(self._client.system_one):
                call_kwargs["timeout"] = timeout_val

        t0 = time.perf_counter()
        try:
            raw_resp = self._client.system_one(state_text, questions, **call_kwargs)
        except Exception as exc:
            raise _translate_client_error(exc) from exc
        elapsed_ms = max(0.0, round((time.perf_counter() - t0) * 1000.0, 3))

        if not isinstance(raw_resp, Mapping):
            raise ContractViolation(
                f"System 1 client response must be a mapping, got {type(raw_resp).__name__}"
            )
        if len(questions) > 1:
            if raw_resp.get("isolation_mode") == "server_packed_rows_batch":
                raise ContractViolation(
                    "Multi-question System 1 request must not use server_packed_rows_batch"
                )
            if "request_count" in raw_resp:
                req_count = raw_resp["request_count"]
                if isinstance(req_count, bool) or req_count != len(questions):
                    raise ContractViolation(
                        f"Multi-question System 1 response request_count={req_count!r} "
                        f"must equal {len(questions)}"
                    )
        return raw_resp, elapsed_ms

    def _extract_response_envelope(
        self,
        raw_resp: Mapping[str, Any],
        used_model: str,
        elapsed_ms: float,
    ) -> Tuple[str, float, Mapping[str, Any]]:
        if "ok" in raw_resp:
            ok_val = raw_resp["ok"]
            if not isinstance(ok_val, bool):
                raise ContractViolation(
                    f"System 1 response field 'ok' must be bool, got {type(ok_val).__name__}"
                )
            if ok_val is False:
                raise ContractViolation("System 1 response reported ok=False")

        if "model" in raw_resp:
            raw_model = raw_resp["model"]
            if not isinstance(raw_model, str):
                raise ContractViolation(
                    f"System 1 response 'model' must be a string, got {type(raw_model).__name__}"
                )
            resp_model = raw_model
            if resp_model != used_model:
                # Let response schema validation reject unknown models or fail explicitly on mismatch.
                pass
        else:
            resp_model = used_model

        latency_field: Optional[str] = None
        for candidate_field in ("latency_ms", "wall_latency_ms", "server_latency_ms"):
            if candidate_field in raw_resp:
                latency_field = candidate_field
                break
        if latency_field is not None:
            latency_val = _require_finite_float(raw_resp[latency_field], latency_field)
            if latency_val < 0.0:
                raise ContractViolation(
                    f"Field {latency_field!r} must be >= 0.0, got {latency_val!r}"
                )
        else:
            latency_val = elapsed_ms

        answers = raw_resp.get("answers")
        if not isinstance(answers, Mapping):
            raise ContractViolation("System 1 response missing 'answers' mapping")
        return resp_model, latency_val, answers

    def choice(
        self,
        state: Union[StateSnapshot, str],
        candidates: Sequence[Union[Candidate, str]],
        top_k: int,
        *,
        model_id: Optional[str] = None,
        request_id: Optional[str] = None,
        timeout: Optional[float] = None,
    ) -> ChoiceResult:
        """Evaluate candidate actions via System 1 Choice and retain min(M, K)."""
        if isinstance(candidates, (str, bytes)) or not isinstance(candidates, Sequence):
            raise ContractViolation("candidates must be a sequence of Candidate or str")

        candidate_ids: List[str] = []
        criteria_map: Dict[str, str] = {}
        for item in candidates:
            if isinstance(item, Candidate):
                cid = item.action_id
                desc = item.description if item.description else cid
            elif isinstance(item, str):
                cid = item
                desc = item
            else:
                raise ContractViolation(
                    f"candidate must be Candidate or str, got {type(item).__name__}"
                )
            if not isinstance(cid, str) or not cid.strip():
                raise ContractViolation("candidate action_id must be a non-empty string")
            candidate_ids.append(cid)
            criteria_map[cid] = desc

        used_model = self._model_id if model_id is None else model_id
        req_id = self._resolve_request_id("choice", request_id)
        state_text = self._resolve_state_text(state)

        request_doc: Dict[str, Any] = {
            "schema_version": 1,
            "request_id": req_id,
            "model_id": used_model,
            "primitive": "choice",
            "state_text": state_text,
            "options": {
                "candidates": list(candidate_ids),
                "top_k": top_k,
            },
        }
        self.validate_request(request_doc)

        questions: Dict[str, Dict[str, Any]] = {
            "choice": {
                "type": "choice",
                "criteria": dict(criteria_map),
            }
        }
        raw_resp, elapsed_ms = self._call_system_one(
            state_text,
            questions,
            model_id=used_model,
            timeout=timeout,
        )
        resp_model, latency_val, answers = self._extract_response_envelope(
            raw_resp, used_model, elapsed_ms
        )

        choice_ans = _validate_answer_entry(
            answers.get("choice"),
            "choice",
            "choice",
            ("noul", "score"),
        )
        raw_probs = choice_ans.get("probabilities")
        if not isinstance(raw_probs, Mapping):
            raise ContractViolation(
                "System 1 choice answer missing 'probabilities' mapping"
            )
        if not all(isinstance(k, str) for k in raw_probs.keys()):
            raise ContractViolation(
                "System 1 choice probabilities keys must all be strings"
            )
        if set(raw_probs.keys()) != set(candidate_ids):
            raise ContractViolation(
                "System 1 choice probabilities keys must exactly match request candidates"
            )

        probs: Dict[str, float] = {
            cid: _require_unit_prob(raw_probs[cid], f"probabilities[{cid!r}]")
            for cid in candidate_ids
        }

        keep = min(len(candidate_ids), top_k)
        index_map = {cid: idx for idx, cid in enumerate(candidate_ids)}
        ranked_list = sorted(
            candidate_ids,
            key=lambda cid: (-probs[cid], index_map[cid]),
        )[:keep]
        ranked_top_k = tuple(ranked_list)
        selected_choice = ranked_top_k[0]

        response_doc: Dict[str, Any] = {
            "schema_version": 1,
            "request_id": req_id,
            "model_id": resp_model,
            "primitive": "choice",
            "ok": True,
            "latency_ms": latency_val,
            "result": {
                "probabilities": dict(probs),
                "ranked_top_k": list(ranked_top_k),
                "selected_choice": selected_choice,
            },
        }
        self.validate_response(
            response_doc,
            choice_requests={req_id: (list(candidate_ids), top_k)},
            require_choice_request_match=True,
        )
        if resp_model != used_model:
            raise ContractViolation(
                f"System 1 response model {resp_model!r} does not match requested model {used_model!r}"
            )

        return ChoiceResult(
            probabilities=dict(probs),
            ranked_top_k=ranked_top_k,
            selected_choice=selected_choice,
            source="system1",
            latency_ms=float(latency_val),
            request_id=req_id,
        )

    def noul(
        self,
        state: Union[StateSnapshot, str],
        *,
        model_id: Optional[str] = None,
        viability_fail_threshold: Optional[float] = None,
        goal_reached_threshold: Optional[float] = None,
        request_id: Optional[str] = None,
        timeout: Optional[float] = None,
    ) -> NoulResult:
        """Evaluate path viability and goal completion propositions with strict ordering."""
        v_fail, g_reach = _validate_noul_thresholds(
            self._viability_fail_threshold
            if viability_fail_threshold is None
            else viability_fail_threshold,
            self._goal_reached_threshold
            if goal_reached_threshold is None
            else goal_reached_threshold,
        )

        used_model = self._model_id if model_id is None else model_id
        req_id = self._resolve_request_id("noul", request_id)
        state_text = self._resolve_state_text(state)

        request_doc: Dict[str, Any] = {
            "schema_version": 1,
            "request_id": req_id,
            "model_id": used_model,
            "primitive": "noul",
            "state_text": state_text,
            "propositions": {
                "viability": {
                    "kind": NOUL_VIABILITY_KIND,
                    "statement": NOUL_VIABILITY_STATEMENT,
                },
                "goal_completion": {
                    "kind": NOUL_GOAL_COMPLETION_KIND,
                    "statement": NOUL_GOAL_COMPLETION_STATEMENT,
                },
            },
        }
        self.validate_request(request_doc)

        questions: Dict[str, Dict[str, Any]] = {
            "viability": {
                "type": "noul",
                "kind": NOUL_VIABILITY_KIND,
                "statement": NOUL_VIABILITY_STATEMENT,
            },
            "goal_completion": {
                "type": "noul",
                "kind": NOUL_GOAL_COMPLETION_KIND,
                "statement": NOUL_GOAL_COMPLETION_STATEMENT,
            },
        }
        raw_resp, elapsed_ms = self._call_system_one(
            state_text,
            questions,
            model_id=used_model,
            timeout=timeout,
        )
        resp_model, latency_val, answers = self._extract_response_envelope(
            raw_resp, used_model, elapsed_ms
        )

        viability_ans = _validate_answer_entry(
            answers.get("viability"),
            "viability",
            "noul",
            ("score", "choice"),
        )
        goal_ans = _validate_answer_entry(
            answers.get("goal_completion"),
            "goal_completion",
            "noul",
            ("score", "choice"),
        )
        if "noul" not in viability_ans:
            raise ContractViolation(
                "System 1 noul response missing 'answers.viability.noul'"
            )
        if "noul" not in goal_ans:
            raise ContractViolation(
                "System 1 noul response missing 'answers.goal_completion.noul'"
            )

        v_prob = _require_unit_prob(viability_ans["noul"], "answers.viability.noul")
        g_prob = _require_unit_prob(goal_ans["noul"], "answers.goal_completion.noul")

        if v_prob <= v_fail:
            outcome = "constraint_violated"
            early_stop = True
        elif g_prob >= g_reach:
            outcome = "goal_reached"
            early_stop = True
        else:
            outcome = "continue"
            early_stop = False

        applied_thresholds: Dict[str, float] = {
            "viability_fail_threshold": v_fail,
            "goal_reached_threshold": g_reach,
        }
        response_doc: Dict[str, Any] = {
            "schema_version": 1,
            "request_id": req_id,
            "model_id": resp_model,
            "primitive": "noul",
            "ok": True,
            "latency_ms": latency_val,
            "result": {
                "viability_probability": v_prob,
                "goal_probability": g_prob,
                "early_stop": early_stop,
                "outcome": outcome,
                "applied_thresholds": dict(applied_thresholds),
            },
        }
        self.validate_response(response_doc)
        if resp_model != used_model:
            raise ContractViolation(
                f"System 1 response model {resp_model!r} does not match requested model {used_model!r}"
            )

        return NoulResult(
            viability_probability=v_prob,
            goal_probability=g_prob,
            outcome=outcome,
            early_stop=early_stop,
            applied_thresholds=dict(applied_thresholds),
            source="system1",
            latency_ms=float(latency_val),
            request_id=req_id,
        )

    def score(
        self,
        state: Union[StateSnapshot, str],
        *,
        model_id: Optional[str] = None,
        request_id: Optional[str] = None,
        timeout: Optional[float] = None,
    ) -> ScoreResult:
        """Evaluate state value on the [1, 10] ordinal scale with fail-closed validation."""
        used_model = self._model_id if model_id is None else model_id
        req_id = self._resolve_request_id("score", request_id)
        state_text = self._resolve_state_text(state)

        request_doc: Dict[str, Any] = {
            "schema_version": 1,
            "request_id": req_id,
            "model_id": used_model,
            "primitive": "score",
            "state_text": state_text,
            "scale": {"min": 1, "max": 10},
        }
        self.validate_request(request_doc)

        questions: Dict[str, Dict[str, Any]] = {
            "score": {
                "type": "score",
                "criteria": [str(i) for i in range(1, 11)],
            }
        }
        raw_resp, elapsed_ms = self._call_system_one(
            state_text,
            questions,
            model_id=used_model,
            timeout=timeout,
        )
        resp_model, latency_val, answers = self._extract_response_envelope(
            raw_resp, used_model, elapsed_ms
        )

        score_ans = _validate_answer_entry(
            answers.get("score"),
            "score",
            "score",
            ("noul", "choice"),
        )
        if "score" not in score_ans:
            raise ContractViolation(
                "System 1 score response missing 'answers.score.score'"
            )

        score_f = _require_score_value(score_ans["score"], "answers.score.score")

        response_doc: Dict[str, Any] = {
            "schema_version": 1,
            "request_id": req_id,
            "model_id": resp_model,
            "primitive": "score",
            "ok": True,
            "latency_ms": latency_val,
            "result": {
                "score": score_f,
                "scale": {"min": 1, "max": 10},
            },
        }
        self.validate_response(response_doc)
        if resp_model != used_model:
            raise ContractViolation(
                f"System 1 response model {resp_model!r} does not match requested model {used_model!r}"
            )

        normalized_value = (score_f - 1.0) / 9.0
        return ScoreResult(
            score=score_f,
            normalized_value=normalized_value,
            source="system1",
            latency_ms=float(latency_val),
            request_id=req_id,
        )
