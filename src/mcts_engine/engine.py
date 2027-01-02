from __future__ import annotations

import concurrent.futures
import copy
import dataclasses
import inspect
import math
import os
import pathlib
import sys
import threading
import time
import urllib.request
from collections import deque
from pathlib import Path
from typing import (
    Any,
    Callable,
    Dict,
    FrozenSet,
    List,
    Mapping,
    Optional,
    Sequence,
    Set,
    Tuple,
    Union,
)

from mcts_engine.active_gate import (
    RuntimeVersionTuple,
    assert_active_gate,
    compute_config_fingerprint,
    extract_version_tuple,
)
from mcts_engine.adapter import KevClientProtocol, System1Adapter
from mcts_engine.config import (
    MAX_ECE_THRESHOLD,
    MAX_FULL_RUN_SECONDS,
    MAX_PER_ROUND_MS,
    MAX_ROLLBACK_EFFECT_SECONDS,
    EngineConfig,
)
from mcts_engine.context import ContextAssembler, StateBuilder
from mcts_engine.errors import ConfigError, ContractViolation, System1Unavailable
from mcts_engine.fake_evaluator import FakeFastEvaluator, _QueuedEntry
from mcts_engine.generators import (
    DEFAULT_EXECUTOR_TEMPERATURE,
    DEFAULT_POLICY_TEMPERATURE,
    FinalExecutorProtocol,
    PolicyGeneratorProtocol,
    validate_candidate_sequence,
    validate_temperature,
)
from mcts_engine.heuristics import (
    HeuristicRules,
    LocalEvaluatorProtocol,
    resolve_fallback_evaluator,
)
from mcts_engine.models import (
    STOP_LATENCY_BUDGET_EXHAUSTED,
    STOP_MAX_ITERATIONS,
    STOP_NO_VIABLE_TRAJECTORY,
    STOP_SEARCH_EXHAUSTED,
    Candidate,
    ChoiceResult,
    EngineResult,
    NoulResult,
    ScoreResult,
    StateSnapshot,
    TrajectoryWriteOutcome,
)
from mcts_engine.parallel import ParallelEvaluator, RoundEvaluation, RoundGate
from mcts_engine.rollback import (
    MODE_ACTIVE,
    MODE_L2_ONLY,
    MODE_SHADOW,
    RollbackSwitch,
    System1CallCounter,
    _filter_supported_kwargs,
)
from mcts_engine.shadow import FIXED_SHADOW_FLAGS, ShadowGate, ShadowSafetyFlags
from mcts_engine.trajectory import TrajectoryStore
from mcts_engine.transport import (
    HttpSystemOneTransport,
    KevClientBridge,
    _NoRedirectHandler,
    _validate_loopback_endpoint,
)
from mcts_engine.tree import StateNode, TreeManager


def _require_non_blank_str(value: Any, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ContractViolation(f"{field_name} must be a non-empty string")
    return value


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


def _validate_engine_config(config: Any) -> Tuple[EngineConfig, ShadowGate]:
    if not isinstance(config, EngineConfig):
        raise ContractViolation("config must be an EngineConfig instance")

    shadow_gate = ShadowGate.from_config(config)
    raw_ece = config.shadow_mode.calibration_gate.ece_max
    if (
        isinstance(raw_ece, bool)
        or not isinstance(raw_ece, (int, float))
        or not math.isfinite(float(raw_ece))
        or float(raw_ece) < 0.0
        or float(raw_ece) > MAX_ECE_THRESHOLD
    ):
        raise ConfigError(
            f"shadow_mode.calibration_gate.ece_max must be in [0.0, {MAX_ECE_THRESHOLD}]"
        )

    sm = config.shadow_mode
    for flag_name in (
        "shadow_only",
        "enables_l1_traffic",
        "decision_applied",
        "finding_c_permitted",
    ):
        if not isinstance(getattr(sm, flag_name), bool):
            raise ConfigError(f"shadow_mode.{flag_name} must be a bool")

    if sm.mode == MODE_SHADOW:
        for flag_name, expected_val in FIXED_SHADOW_FLAGS.items():
            if getattr(sm, flag_name) is not expected_val:
                raise ConfigError(
                    f"shadow_mode.{flag_name} must be {expected_val} when mode is 'shadow'"
                )
    elif sm.mode == MODE_L2_ONLY:
        if sm.enables_l1_traffic is not False or sm.decision_applied is not False:
            raise ConfigError(
                "shadow_mode.enables_l1_traffic and decision_applied must be False in 'l2_only' mode"
            )

    if (
        isinstance(config.search.max_iterations, bool)
        or not isinstance(config.search.max_iterations, int)
        or config.search.max_iterations < 1
    ):
        raise ConfigError("search.max_iterations must be an integer >= 1")
    if (
        isinstance(config.search.top_k, bool)
        or not isinstance(config.search.top_k, int)
        or config.search.top_k < 1
    ):
        raise ConfigError("search.top_k must be an integer >= 1")
    if (
        isinstance(config.search.ucb1_c, bool)
        or not isinstance(config.search.ucb1_c, (int, float))
        or not math.isfinite(float(config.search.ucb1_c))
        or float(config.search.ucb1_c) < 0.0
    ):
        raise ConfigError("search.ucb1_c must be a finite number >= 0.0")

    if (
        isinstance(config.latency_budget.per_round_ms, bool)
        or not isinstance(config.latency_budget.per_round_ms, int)
        or config.latency_budget.per_round_ms < 1
        or config.latency_budget.per_round_ms > MAX_PER_ROUND_MS
    ):
        raise ConfigError(
            f"latency_budget.per_round_ms must be an integer in [1, {MAX_PER_ROUND_MS}]"
        )
    if (
        isinstance(config.latency_budget.full_run_max_seconds, bool)
        or not isinstance(config.latency_budget.full_run_max_seconds, (int, float))
        or not math.isfinite(float(config.latency_budget.full_run_max_seconds))
        or float(config.latency_budget.full_run_max_seconds) < 1.0
        or float(config.latency_budget.full_run_max_seconds) > MAX_FULL_RUN_SECONDS
    ):
        raise ConfigError(
            f"latency_budget.full_run_max_seconds must be in [1.0, {MAX_FULL_RUN_SECONDS}]"
        )

    if not isinstance(config.rollback.check_before_each_iteration, bool):
        raise ConfigError("rollback.check_before_each_iteration must be a bool")
    if (
        isinstance(config.rollback.max_effect_seconds, bool)
        or not isinstance(config.rollback.max_effect_seconds, (int, float))
        or not math.isfinite(float(config.rollback.max_effect_seconds))
        or float(config.rollback.max_effect_seconds) < 0.0
        or float(config.rollback.max_effect_seconds) > MAX_ROLLBACK_EFFECT_SECONDS
    ):
        raise ConfigError(
            f"rollback.max_effect_seconds must be in [0.0, {MAX_ROLLBACK_EFFECT_SECONDS}]"
        )

    return config, shadow_gate


_MISSING_MODEL_ATTR = object()
_MAX_INSPECT_DEPTH = 32
_TUPLE_ITERATOR_TYPE = type(iter((True,)))
_ROLLBACK_SWITCH_ATTR_KEYS: FrozenSet[str] = frozenset(
    {"_configured_mode", "_env", "_env_var"}
)
_COUNTER_ATTR_KEYS: FrozenSet[str] = frozenset(
    {
        "_accepted_kwarg_names",
        "_accepts_var_kw",
        "_acknowledged_reentrant",
        "_active_dispatches",
        "_blocked_calls_after_rollback",
        "_bound_pos_kw_names",
        "_cached_fn_is_bound",
        "_cached_fn_target",
        "_calls_before_rollback",
        "_client",
        "_cond",
        "_drain_timeout",
        "_draining_writers",
        "_latch_rollback",
        "_lock",
        "_next_permit_seq",
        "_reader_threads",
        "_rollback_pending",
        "_rollback_reason",
        "_rollback_switch",
        "_rolled_back",
        "_system1_calls_after_rollback",
        "_unstarted_permits",
    }
)
_HTTP_TRANSPORT_ATTR_KEYS: FrozenSet[str] = frozenset(
    {"_endpoint", "_opener", "base_url", "model", "one_question_per_request", "timeout"}
)
_FAKE_EVALUATOR_ATTR_KEYS: FrozenSet[str] = frozenset(
    {"_calls", "_lock", "_queue", "model", "one_question_per_request"}
)
_QUEUED_ENTRY_ATTR_KEYS: FrozenSet[str] = frozenset(
    {"kind", "payload", "model", "latency_ms"}
)
_BRIDGE_ATTR_KEYS: FrozenSet[str] = frozenset(
    {"_client", "_client_factory", "_default_model"}
)
_ADAPTER_ATTR_KEYS: FrozenSet[str] = frozenset(
    {
        "_client",
        "_goal_reached_threshold",
        "_model_id",
        "_one_question_per_request",
        "_schema_dir",
        "_viability_fail_threshold",
    }
)
_PRIMITIVE_DATA_TYPES: Tuple[type, ...] = (type(None), bool, int, float, str)
_ALLOWED_EXC_MODULES: FrozenSet[str] = frozenset(
    {"builtins", "mcts_engine.errors", "urllib.error"}
)
_MAX_PRIMITIVE_TREE_DEPTH = 16
_EXACT_PATH_TYPES: Tuple[type, ...] = (Path, pathlib.PosixPath, pathlib.WindowsPath)
_baseline_event = threading.Event()
_EVENT_ATTR_KEYS: FrozenSet[str] = frozenset(_baseline_event.__dict__.keys())
_EVENT_COND_ATTR_KEYS: FrozenSet[str] = frozenset(
    _baseline_event._cond.__dict__.keys()
)
del _baseline_event

_baseline_opener = urllib.request.build_opener(
    urllib.request.ProxyHandler({}),
    _NoRedirectHandler(),
)
_BASELINE_OPENER_KEYS: FrozenSet[str] = frozenset(_baseline_opener.__dict__.keys())
_BASELINE_HANDLER_TYPES: Tuple[type, ...] = tuple(
    type(h) for h in _baseline_opener.handlers
)
_BASELINE_HANDLER_ATTR_KEYS: Dict[type, FrozenSet[str]] = {
    type(h): frozenset(h.__dict__.keys()) for h in _baseline_opener.handlers
}
_BASELINE_HANDLE_OPEN_SPEC: Dict[str, Tuple[type, ...]] = {
    k: tuple(type(h) for h in v) for k, v in _baseline_opener.handle_open.items()
}
_BASELINE_PROCESS_REQ_SPEC: Dict[str, Tuple[type, ...]] = {
    k: tuple(type(h) for h in v) for k, v in _baseline_opener.process_request.items()
}
_BASELINE_PROCESS_RESP_SPEC: Dict[str, Tuple[type, ...]] = {
    k: tuple(type(h) for h in v) for k, v in _baseline_opener.process_response.items()
}
_BASELINE_HANDLE_ERR_SPEC: Dict[str, Dict[Any, Tuple[type, ...]]] = {
    k: {ek: tuple(type(h) for h in ev) for ek, ev in v.items()}
    for k, v in _baseline_opener.handle_error.items()
}
_BASELINE_HTTPS_CONTEXT_TYPES: Tuple[type, ...] = tuple(
    dict.fromkeys(
        type(h._context)
        for h in _baseline_opener.handlers
        if type(h) is urllib.request.HTTPSHandler
    )
)
del _baseline_opener


def _require_finite_number(value: Any, field_name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ContractViolation(f"{field_name} must be a finite number")
    fv = float(value)
    if not math.isfinite(fv):
        raise ContractViolation(f"{field_name} must be a finite number")
    return fv


def _require_non_negative_finite(value: Any, field_name: str) -> float:
    fv = _require_finite_number(value, field_name)
    if fv < 0.0:
        raise ContractViolation(f"{field_name} must be >= 0.0")
    return fv


def _copy_float_mapping(
    raw: Optional[Mapping[str, float]],
    field_name: str,
    *,
    non_negative: bool = False,
) -> Dict[str, float]:
    if raw is None:
        return {}
    if not isinstance(raw, Mapping):
        raise ContractViolation(f"{field_name} must be a mapping")
    copied: Dict[str, float] = {}
    for key, val in raw.items():
        _require_non_blank_str(key, f"{field_name} key")
        copied[key] = (
            _require_non_negative_finite(val, f"{field_name}[{key!r}]")
            if non_negative
            else _require_finite_number(val, f"{field_name}[{key!r}]")
        )
    return copied


def _extract_leaf_action_id(state_text: str) -> str:
    marker_start = "[History]\n"
    marker_end = "\n\n[Domain Rules]"
    start_idx = state_text.find(marker_start)
    end_idx = state_text.find(marker_end)
    if start_idx == -1 or end_idx == -1 or end_idx <= start_idx:
        return "root"
    body = state_text[start_idx + len(marker_start) : end_idx].strip()
    if not body or body == "(none)":
        return "root"
    last_line = body.splitlines()[-1].strip()
    if last_line.startswith("- "):
        last_line = last_line[2:].strip()
    return last_line.split(":", 1)[0].strip()


class StepClock:
    """Closed, thread-safe, callback-free monotonic clock for deterministic offline evaluation."""

    __slots__ = ("_now", "_lock", "_step_on_read", "_sequence", "_seq_idx")

    def __init__(
        self,
        initial: float = 0.0,
        *,
        step_on_read: float = 0.0,
        sequence: Optional[Sequence[float]] = None,
    ) -> None:
        self._now = _require_finite_number(initial, "initial")
        self._step_on_read = _require_finite_number(step_on_read, "step_on_read")
        if sequence is not None:
            if isinstance(sequence, (str, bytes)) or not isinstance(sequence, Sequence):
                raise ContractViolation("sequence must be a non-empty sequence of numbers")
            if len(sequence) == 0:
                raise ContractViolation("sequence must not be empty")
            self._sequence: Optional[Tuple[float, ...]] = tuple(
                _require_finite_number(val, f"sequence[{idx}]")
                for idx, val in enumerate(sequence)
            )
            self._now = self._sequence[0]
        else:
            self._sequence = None
        self._seq_idx = 0
        self._lock = threading.Lock()

    def now(self) -> float:
        """Return the current timestamp, advancing if configured with step_on_read or sequence."""
        with self._lock:
            if self._sequence is not None:
                val = self._sequence[self._seq_idx]
                if self._seq_idx + 1 < len(self._sequence):
                    self._seq_idx += 1
                self._now = val
                return val
            if self._step_on_read != 0.0:
                self._now += self._step_on_read
            return self._now

    def peek(self) -> float:
        """Return the current stored timestamp without advancing step_on_read or sequence."""
        with self._lock:
            return self._now

    def __call__(self) -> float:
        return self.now()

    def advance(self, delta: float) -> float:
        """Advance the internal clock value by a finite delta."""
        delta_f = _require_finite_number(delta, "delta")
        with self._lock:
            self._now += delta_f
            return self._now

    def set_now(self, val: float) -> None:
        """Set the internal clock value to an exact finite float."""
        val_f = _require_finite_number(val, "val")
        with self._lock:
            self._now = val_f


class ActionRoutedFastEvaluator:
    """Closed, slotted, callback-free offline Fast Evaluator implementing KevClientProtocol."""

    __slots__ = (
        "_model",
        "_choice_weights",
        "_choice_probs",
        "_noul_by_action",
        "_score_by_action",
        "_default_noul",
        "_default_score",
        "_step_clock",
        "_advance_on_primitive",
        "_advance_once_on_primitive",
        "_advanced_once",
        "_advance_on_action",
        "_sleep_on_primitive",
        "_block_event",
        "_block_timeout_seconds",
        "_lock",
        "_choice_calls",
        "_noul_calls",
        "_score_calls",
        "_recorded_states",
        "_dispatch_log",
        "_primitive_timestamps",
        "_call_count",
    )

    def __init__(
        self,
        *,
        model: str = "kev-4b",
        choice_weights: Optional[Mapping[str, float]] = None,
        choice_probs: Optional[Mapping[str, float]] = None,
        noul_by_action: Optional[Mapping[str, Tuple[float, float]]] = None,
        score_by_action: Optional[Mapping[str, float]] = None,
        default_noul: Tuple[float, float] = (0.92, 0.20),
        default_score: float = 6.4,
        step_clock: Optional[StepClock] = None,
        advance_on_primitive: Optional[Mapping[str, float]] = None,
        advance_once_on_primitive: Optional[Mapping[str, float]] = None,
        advance_on_action: Optional[Mapping[str, Mapping[str, float]]] = None,
        sleep_on_primitive: Optional[Mapping[str, float]] = None,
        block_event: Optional[threading.Event] = None,
        block_timeout_seconds: float = 3.0,
    ) -> None:
        if choice_weights is not None and choice_probs is not None:
            raise ContractViolation(
                "Provide either choice_weights or choice_probs, not both"
            )
        if step_clock is not None and type(step_clock) is not StepClock:
            raise ContractViolation("step_clock must be an exact StepClock instance")
        if block_event is not None and type(block_event) is not threading.Event:
            raise ContractViolation("block_event must be an exact threading.Event instance")

        self._model = _require_non_blank_str(model, "model")
        self._choice_weights = _copy_float_mapping(
            choice_weights, "choice_weights", non_negative=True
        )
        self._choice_probs = _copy_float_mapping(
            choice_probs, "choice_probs", non_negative=True
        )
        self._noul_by_action: Dict[str, Tuple[float, float]] = {}
        if noul_by_action is not None:
            if not isinstance(noul_by_action, Mapping):
                raise ContractViolation("noul_by_action must be a mapping")
            for aid, pair in noul_by_action.items():
                _require_non_blank_str(aid, "noul_by_action key")
                if not isinstance(pair, (tuple, list)) or len(pair) != 2:
                    raise ContractViolation(
                        f"noul_by_action[{aid!r}] must be a (viability, goal) pair"
                    )
                self._noul_by_action[aid] = (
                    _require_finite_number(pair[0], f"noul_by_action[{aid!r}][0]"),
                    _require_finite_number(pair[1], f"noul_by_action[{aid!r}][1]"),
                )
        self._score_by_action = _copy_float_mapping(score_by_action, "score_by_action")
        if not isinstance(default_noul, (tuple, list)) or len(default_noul) != 2:
            raise ContractViolation("default_noul must be a (viability, goal) pair")
        self._default_noul: Tuple[float, float] = (
            _require_finite_number(default_noul[0], "default_noul[0]"),
            _require_finite_number(default_noul[1], "default_noul[1]"),
        )
        self._default_score = _require_finite_number(default_score, "default_score")
        self._step_clock = step_clock
        self._advance_on_primitive = _copy_float_mapping(
            advance_on_primitive, "advance_on_primitive"
        )
        self._advance_once_on_primitive = _copy_float_mapping(
            advance_once_on_primitive, "advance_once_on_primitive"
        )
        self._advanced_once: Set[str] = set()
        self._advance_on_action: Dict[str, Dict[str, float]] = {}
        if advance_on_action is not None:
            if not isinstance(advance_on_action, Mapping):
                raise ContractViolation("advance_on_action must be a mapping")
            for prim, per_action in advance_on_action.items():
                _require_non_blank_str(prim, "advance_on_action key")
                self._advance_on_action[prim] = _copy_float_mapping(
                    per_action, f"advance_on_action[{prim!r}]"
                )
        self._sleep_on_primitive = _copy_float_mapping(
            sleep_on_primitive, "sleep_on_primitive", non_negative=True
        )
        self._block_event = block_event
        self._block_timeout_seconds = _require_non_negative_finite(
            block_timeout_seconds, "block_timeout_seconds"
        )
        self._lock = threading.Lock()
        self._choice_calls: List[Tuple[str, ...]] = []
        self._noul_calls: List[str] = []
        self._score_calls: List[str] = []
        self._recorded_states: List[str] = []
        self._dispatch_log: List[Tuple[str, float]] = []
        self._primitive_timestamps: Dict[str, List[float]] = {}
        self._call_count = 0

    @property
    def model(self) -> str:
        """Return the immutable model identifier bound to this evaluator."""
        return self._model

    @property
    def choice_calls(self) -> List[Tuple[str, ...]]:
        """Return a snapshot of candidate id tuples passed to choice calls."""
        with self._lock:
            return list(self._choice_calls)

    @property
    def noul_calls(self) -> List[str]:
        """Return a snapshot of leaf action ids passed to noul calls."""
        with self._lock:
            return list(self._noul_calls)

    @property
    def score_calls(self) -> List[str]:
        """Return a snapshot of leaf action ids passed to score calls."""
        with self._lock:
            return list(self._score_calls)

    @property
    def recorded_states(self) -> List[str]:
        """Return a snapshot of serialized state strings received by system_one."""
        with self._lock:
            return list(self._recorded_states)

    @property
    def dispatch_log(self) -> List[Tuple[str, float]]:
        """Return a snapshot of (primitive, timestamp) pairs recorded at dispatch entry."""
        with self._lock:
            return list(self._dispatch_log)

    @property
    def total_calls(self) -> int:
        """Return the total number of completed choice, noul, and score dispatches."""
        with self._lock:
            return (
                len(self._choice_calls)
                + len(self._noul_calls)
                + len(self._score_calls)
            )

    @property
    def call_count(self) -> int:
        """Return the total number of system_one entries including blocking calls."""
        with self._lock:
            return self._call_count

    @property
    def primitive_timestamps(self) -> Dict[str, List[float]]:
        """Return a snapshot mapping primitive name to post-sleep monotonic timestamps."""
        with self._lock:
            return {k: list(v) for k, v in self._primitive_timestamps.items()}

    def system_one(
        self,
        state: Any,
        questions: Mapping[str, Mapping[str, Any]],
        *,
        model: Optional[str] = None,
        one_question_per_request: Optional[bool] = None,
        timeout: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Evaluate typed System 1 questions using closed declarative action routing."""
        del one_question_per_request, timeout
        if not isinstance(questions, Mapping) or not questions:
            raise ContractViolation("questions must be a non-empty mapping")
        if model is not None:
            if not isinstance(model, str) or not model.strip() or model != self._model:
                raise ContractViolation(
                    f"ActionRoutedFastEvaluator model mismatch: expected {self._model!r}, got {model!r}"
                )

        if self._block_event is not None:
            with self._lock:
                self._call_count += 1
            self._block_event.wait(timeout=self._block_timeout_seconds)
            raise System1Unavailable("Fast Evaluator timed out waiting for response")

        state_text = state.to_text() if isinstance(state, StateSnapshot) else str(state)
        leaf_aid = _extract_leaf_action_id(state_text)
        answers: Dict[str, Dict[str, Any]] = {}
        primitive_seen = "unknown"
        has_choice_probs = bool(self._choice_probs)

        for qid, qspec in questions.items():
            qtype = str(qspec.get("type", ""))
            primitive_seen = qtype
            if qtype == "choice":
                criteria = qspec.get("criteria")
                cids = list(criteria.keys()) if isinstance(criteria, Mapping) else []
                if has_choice_probs:
                    probs = {
                        cid: float(self._choice_probs.get(cid, 0.1)) for cid in cids
                    }
                else:
                    raw_weights = [
                        float(self._choice_weights.get(cid, float(len(cids) - idx)))
                        for idx, cid in enumerate(cids)
                    ]
                    total_w = sum(raw_weights)
                    if total_w <= 0.0:
                        probs = {cid: round(1.0 / len(cids), 6) for cid in cids}
                    else:
                        probs = {
                            cid: round(w / total_w, 6)
                            for cid, w in zip(cids, raw_weights)
                        }
                with self._lock:
                    self._choice_calls.append(tuple(cids))
                answers[qid] = {
                    "question_id": qid,
                    "type": "choice",
                    "choice": cids[0] if cids else "",
                    "probabilities": probs,
                }
            elif qtype == "noul":
                v_prob, g_prob = self._noul_by_action.get(leaf_aid, self._default_noul)
                answers[qid] = {
                    "question_id": qid,
                    "type": "noul",
                    "noul": g_prob if qid == "goal_completion" else v_prob,
                }
            elif qtype == "score":
                score_val = self._score_by_action.get(leaf_aid, self._default_score)
                with self._lock:
                    self._score_calls.append(leaf_aid)
                answers[qid] = {
                    "question_id": qid,
                    "type": "score",
                    "score": score_val,
                }
            else:
                raise ContractViolation(f"Unsupported question type: {qtype!r}")

        dispatch_ts = (
            self._step_clock.peek()
            if self._step_clock is not None
            else time.monotonic()
        )
        once_delta: Optional[float] = None
        with self._lock:
            self._call_count += 1
            self._recorded_states.append(state_text)
            self._dispatch_log.append((primitive_seen, round(dispatch_ts, 6)))
            if primitive_seen == "noul":
                self._noul_calls.append(leaf_aid)
            if (
                primitive_seen in self._advance_once_on_primitive
                and primitive_seen not in self._advanced_once
            ):
                self._advanced_once.add(primitive_seen)
                once_delta = self._advance_once_on_primitive[primitive_seen]

        if self._step_clock is not None:
            action_delta = self._advance_on_action.get(primitive_seen, {}).get(leaf_aid)
            prim_delta = (
                action_delta
                if action_delta is not None
                else self._advance_on_primitive.get(primitive_seen)
            )
            if prim_delta is not None:
                self._step_clock.advance(prim_delta)
            if once_delta is not None:
                self._step_clock.advance(once_delta)

        sleep_s = self._sleep_on_primitive.get(primitive_seen)
        if sleep_s is not None and sleep_s > 0.0:
            time.sleep(sleep_s)
        post_ts = time.monotonic()
        with self._lock:
            self._primitive_timestamps.setdefault(primitive_seen, []).append(post_ts)

        return {
            "model": self._model,
            "backend": "action-routed-fast-evaluator",
            "isolation_mode": "one_question_per_request",
            "request_count": len(questions),
            "answers": answers,
            "latency_ms": 2.0,
        }


def _runtime_model_mismatch_error() -> ContractViolation:
    return ContractViolation(
        "active mode gate rejected: runtime_system1_model_mismatch"
    )


def _unverified_system1_client_error() -> ContractViolation:
    return ContractViolation(
        "active mode gate rejected: runtime_system1_model_mismatch "
        "(unverified_system1_client)"
    )


def _unverified_custom_adapter_error() -> ContractViolation:
    return ContractViolation(
        "active mode gate rejected: runtime_system1_model_mismatch "
        "(unverified_custom_system1_adapter)"
    )


def _require_exact_attr_keys(
    obj: Any,
    expected_keys: FrozenSet[str],
    err_factory: Callable[[], ContractViolation] = _unverified_system1_client_error,
) -> Dict[str, Any]:
    try:
        inst_dict = object.__getattribute__(obj, "__dict__")
    except AttributeError as exc:
        raise err_factory() from exc
    if type(inst_dict) is not dict or frozenset(inst_dict.keys()) != expected_keys:
        raise err_factory()
    return inst_dict


def _require_expected_model_str(value: Any, expected_model: str) -> None:
    if type(value) is not str or not value.strip() or value != expected_model:
        raise _runtime_model_mismatch_error()


def _verify_opener_dispatch_table(
    table: Any,
    spec: Mapping[Any, Tuple[type, ...]],
    handler_ids: Set[int],
) -> None:
    if type(table) is not dict:
        raise _unverified_system1_client_error()
    expected_typed_keys = {(type(k), k) for k in spec.keys()}
    actual_typed_keys = {(type(k), k) for k in table.keys()}
    if actual_typed_keys != expected_typed_keys:
        raise _unverified_system1_client_error()
    for key, expected_types in spec.items():
        items = table[key]
        if type(items) is not list:
            raise _unverified_system1_client_error()
        if tuple(type(h) for h in items) != expected_types:
            raise _unverified_system1_client_error()
        if any(id(h) not in handler_ids for h in items):
            raise _unverified_system1_client_error()


def _verify_http_opener(opener: Any) -> None:
    if type(opener) is not urllib.request.OpenerDirector:
        raise _unverified_system1_client_error()
    opener_dict = _require_exact_attr_keys(opener, _BASELINE_OPENER_KEYS)

    handlers = opener_dict["handlers"]
    if type(handlers) is not list:
        raise _unverified_system1_client_error()
    if tuple(type(h) for h in handlers) != _BASELINE_HANDLER_TYPES:
        raise _unverified_system1_client_error()
    handler_ids: Set[int] = set()
    for handler in handlers:
        h_type = type(handler)
        expected_h_keys = _BASELINE_HANDLER_ATTR_KEYS.get(h_type)
        if expected_h_keys is None:
            raise _unverified_system1_client_error()
        h_dict = _require_exact_attr_keys(handler, expected_h_keys)
        if h_dict["parent"] is not opener:
            raise _unverified_system1_client_error()
        if h_type is urllib.request.ProxyHandler:
            proxies = h_dict["proxies"]
            if type(proxies) is not dict or proxies != {}:
                raise _unverified_system1_client_error()
        elif h_type in (urllib.request.HTTPHandler, urllib.request.HTTPSHandler):
            if type(h_dict["_debuglevel"]) is not int:
                raise _unverified_system1_client_error()
            if (
                h_type is urllib.request.HTTPSHandler
                and _BASELINE_HTTPS_CONTEXT_TYPES
                and type(h_dict["_context"]) not in _BASELINE_HTTPS_CONTEXT_TYPES
            ):
                raise _unverified_system1_client_error()
        handler_ids.add(id(handler))

    _verify_opener_dispatch_table(
        opener_dict["handle_open"], _BASELINE_HANDLE_OPEN_SPEC, handler_ids
    )
    _verify_opener_dispatch_table(
        opener_dict["process_request"], _BASELINE_PROCESS_REQ_SPEC, handler_ids
    )
    _verify_opener_dispatch_table(
        opener_dict["process_response"], _BASELINE_PROCESS_RESP_SPEC, handler_ids
    )

    handle_error = opener_dict["handle_error"]
    if type(handle_error) is not dict:
        raise _unverified_system1_client_error()
    if {(type(k), k) for k in handle_error.keys()} != {
        (type(k), k) for k in _BASELINE_HANDLE_ERR_SPEC.keys()
    }:
        raise _unverified_system1_client_error()
    for proto, inner_spec in _BASELINE_HANDLE_ERR_SPEC.items():
        _verify_opener_dispatch_table(handle_error[proto], inner_spec, handler_ids)

    addheaders = opener_dict["addheaders"]
    if type(addheaders) is not list:
        raise _unverified_system1_client_error()
    for item in addheaders:
        if (
            type(item) is not tuple
            or len(item) != 2
            or type(item[0]) is not str
            or type(item[1]) is not str
        ):
            raise _unverified_system1_client_error()


def _is_thread_lock(obj: Any, *, allow_rlock: bool = False) -> bool:
    obj_type = type(obj)
    if obj_type.__module__ != "_thread":
        return False
    allowed_names = ("lock", "RLock") if allow_rlock else ("lock",)
    return obj_type.__name__ in allowed_names


def _is_exact_finite_number(value: Any, *, non_negative: bool = False) -> bool:
    if type(value) not in (int, float):
        return False
    try:
        fv = float(value)
    except OverflowError:
        return False
    if not math.isfinite(fv):
        return False
    if non_negative and fv < 0.0:
        return False
    return True


def _verify_exact_float_dict(obj: Any, *, non_negative: bool = False) -> None:
    if type(obj) is not dict:
        raise _unverified_system1_client_error()
    for key, val in obj.items():
        if type(key) is not str or not _is_exact_finite_number(
            val, non_negative=non_negative
        ):
            raise _unverified_system1_client_error()


def _verify_exact_noul_dict(obj: Any) -> None:
    if type(obj) is not dict:
        raise _unverified_system1_client_error()
    for key, val in obj.items():
        if (
            type(key) is not str
            or type(val) is not tuple
            or len(val) != 2
            or not _is_exact_finite_number(val[0])
            or not _is_exact_finite_number(val[1])
        ):
            raise _unverified_system1_client_error()


def _verify_exact_nested_float_dict(obj: Any) -> None:
    if type(obj) is not dict:
        raise _unverified_system1_client_error()
    for key, inner in obj.items():
        if type(key) is not str:
            raise _unverified_system1_client_error()
        _verify_exact_float_dict(inner)


def _verify_exact_step_clock(clock: Any) -> None:
    if type(clock) is not StepClock:
        raise _unverified_system1_client_error()
    lock = object.__getattribute__(clock, "_lock")
    if not _is_thread_lock(lock):
        raise _unverified_system1_client_error()
    with lock:
        now_val = object.__getattribute__(clock, "_now")
        step_on_read = object.__getattribute__(clock, "_step_on_read")
        sequence = object.__getattribute__(clock, "_sequence")
        seq_idx = object.__getattribute__(clock, "_seq_idx")
    if not _is_exact_finite_number(now_val) or not _is_exact_finite_number(
        step_on_read
    ):
        raise _unverified_system1_client_error()
    if sequence is not None:
        if type(sequence) is not tuple or any(
            not _is_exact_finite_number(item) for item in sequence
        ):
            raise _unverified_system1_client_error()
    if type(seq_idx) is not int:
        raise _unverified_system1_client_error()


def _verify_exact_bound_lock_method(method: Any, lock: Any, name: str) -> None:
    expected = getattr(lock, name)
    if (
        type(method) is not type(expected)
        or getattr(method, "__self__", None) is not lock
        or getattr(method, "__name__", None) != name
        or method != expected
    ):
        raise _unverified_system1_client_error()


def _verify_exact_condition(cond: Any, *, expected_lock: Any = None) -> None:
    if type(cond) is not threading.Condition:
        raise _unverified_system1_client_error()
    cond_dict = _require_exact_attr_keys(cond, _EVENT_COND_ATTR_KEYS)
    cond_lock = cond_dict["_lock"]
    if not _is_thread_lock(cond_lock, allow_rlock=True):
        raise _unverified_system1_client_error()
    if expected_lock is not None and cond_lock is not expected_lock:
        raise _unverified_system1_client_error()
    cond_waiters = cond_dict["_waiters"]
    if type(cond_waiters) is not deque:
        raise _unverified_system1_client_error()
    try:
        waiters_snapshot = tuple(cond_waiters)
    except RuntimeError as exc:
        raise _unverified_system1_client_error() from exc
    if any(not _is_thread_lock(waiter) for waiter in waiters_snapshot):
        raise _unverified_system1_client_error()
    _verify_exact_bound_lock_method(cond_dict["acquire"], cond_lock, "acquire")
    _verify_exact_bound_lock_method(cond_dict["release"], cond_lock, "release")
    if "locked" in cond_dict:
        _verify_exact_bound_lock_method(cond_dict["locked"], cond_lock, "locked")


def _verify_exact_event(ev: Any) -> None:
    if type(ev) is not threading.Event:
        raise _unverified_system1_client_error()
    ev_dict = _require_exact_attr_keys(ev, _EVENT_ATTR_KEYS)
    if type(ev_dict["_flag"]) is not bool:
        raise _unverified_system1_client_error()
    _verify_exact_condition(ev_dict["_cond"])


def _verify_exact_env_mapping(
    env_obj: Any,
    err_factory: Callable[[], ContractViolation] = _unverified_system1_client_error,
) -> None:
    if env_obj is None or env_obj is os.environ:
        return
    if type(env_obj) is not dict:
        raise err_factory()
    for key, val in env_obj.items():
        if type(key) is not str or type(val) is not str:
            raise err_factory()


def _verify_exact_rollback_switch(switch: Any) -> None:
    if switch is None:
        return
    if type(switch) is not RollbackSwitch:
        raise _unverified_system1_client_error()
    switch_dict = _require_exact_attr_keys(switch, _ROLLBACK_SWITCH_ATTR_KEYS)
    configured_mode = switch_dict["_configured_mode"]
    env_var = switch_dict["_env_var"]
    if type(configured_mode) is not str or configured_mode not in (
        MODE_SHADOW,
        MODE_ACTIVE,
        MODE_L2_ONLY,
    ):
        raise _unverified_system1_client_error()
    if type(env_var) is not str or not env_var.strip():
        raise _unverified_system1_client_error()
    _verify_exact_env_mapping(switch_dict["_env"])


def _verify_exact_str_frozenset(value: Any) -> None:
    if type(value) is not frozenset or any(type(item) is not str for item in value):
        raise _unverified_system1_client_error()


def _verify_exact_call_counter(
    client: Any,
    expected_model: str,
    seen_ids: Set[int],
    *,
    depth: int,
) -> None:
    counter_dict = _require_exact_attr_keys(client, _COUNTER_ATTR_KEYS)
    inner_client = counter_dict["_client"]
    if inner_client is None or not isinstance(inner_client, KevClientProtocol):
        raise _runtime_model_mismatch_error()
    _assert_verified_active_client(
        inner_client, expected_model, seen_ids, depth=depth + 1
    )
    if (
        counter_dict["_cached_fn_is_bound"] is not True
        or counter_dict["_cached_fn_target"] is not type(inner_client).system_one
    ):
        raise _unverified_system1_client_error()

    lock = counter_dict["_lock"]
    if not _is_thread_lock(lock):
        raise _unverified_system1_client_error()
    _verify_exact_condition(counter_dict["_cond"], expected_lock=lock)
    _verify_exact_rollback_switch(counter_dict["_rollback_switch"])

    _verify_exact_str_frozenset(counter_dict["_accepted_kwarg_names"])
    _verify_exact_str_frozenset(counter_dict["_bound_pos_kw_names"])
    for flag_key in (
        "_accepts_var_kw",
        "_latch_rollback",
        "_rollback_pending",
        "_rolled_back",
    ):
        if type(counter_dict[flag_key]) is not bool:
            raise _unverified_system1_client_error()
    for int_key in (
        "_active_dispatches",
        "_blocked_calls_after_rollback",
        "_calls_before_rollback",
        "_draining_writers",
        "_next_permit_seq",
        "_system1_calls_after_rollback",
    ):
        if type(counter_dict[int_key]) is not int:
            raise _unverified_system1_client_error()

    drain_timeout = counter_dict["_drain_timeout"]
    if drain_timeout is not None and (
        not _is_exact_finite_number(drain_timeout) or float(drain_timeout) <= 0.0
    ):
        raise _unverified_system1_client_error()
    rollback_reason = counter_dict["_rollback_reason"]
    if rollback_reason is not None and type(rollback_reason) is not str:
        raise _unverified_system1_client_error()

    ack_reentrant = counter_dict["_acknowledged_reentrant"]
    reader_threads = counter_dict["_reader_threads"]
    unstarted_permits = counter_dict["_unstarted_permits"]
    if (
        type(ack_reentrant) is not dict
        or type(reader_threads) is not dict
        or type(unstarted_permits) is not dict
    ):
        raise _unverified_system1_client_error()
    with lock:
        ack_snap = tuple(ack_reentrant.items())
        readers_snap = tuple(reader_threads.items())
        permits_snap = tuple(
            (
                pid,
                (
                    val[0],
                    val[1],
                    tuple(val[2]) if type(val[2]) is list else val[2],
                )
                if type(val) is tuple and len(val) == 3
                else val,
            )
            for pid, val in unstarted_permits.items()
        )
    for mapping_snap in (ack_snap, readers_snap):
        if any(type(k) is not int or type(v) is not int for k, v in mapping_snap):
            raise _unverified_system1_client_error()
    for pid, val in permits_snap:
        if (
            type(pid) is not int
            or type(val) is not tuple
            or len(val) != 3
            or type(val[0]) is not int
            or type(val[1]) is not _TUPLE_ITERATOR_TYPE
            or type(val[2]) is not tuple
            or len(val[2]) != 3
            or type(val[2][0]) is not str
            or type(val[2][1]) is not int
            or (val[2][2] is not None and type(val[2][2]) is not str)
        ):
            raise _unverified_system1_client_error()


def _verify_exact_primitive_tree(val: Any, depth: int = 0) -> None:
    if depth > _MAX_PRIMITIVE_TREE_DEPTH:
        raise _unverified_system1_client_error()
    val_type = type(val)
    if val_type in _PRIMITIVE_DATA_TYPES:
        return
    if val_type is dict:
        for key, item in val.items():
            if type(key) is not str:
                raise _unverified_system1_client_error()
            _verify_exact_primitive_tree(item, depth + 1)
        return
    if val_type in (list, tuple):
        for item in val:
            _verify_exact_primitive_tree(item, depth + 1)
        return
    raise _unverified_system1_client_error()


def _verify_exact_queued_exception(exc: Any) -> None:
    if not isinstance(exc, BaseException):
        raise _unverified_system1_client_error()
    exc_type = type(exc)
    exc_module = exc_type.__module__
    if exc_module not in _ALLOWED_EXC_MODULES:
        raise _unverified_system1_client_error()
    mod = sys.modules.get(exc_module)
    if mod is None or getattr(mod, exc_type.__name__, None) is not exc_type:
        raise _unverified_system1_client_error()
    exc_args = exc.args
    if type(exc_args) is not tuple:
        raise _unverified_system1_client_error()
    _verify_exact_primitive_tree(exc_args)


def _verify_action_routed_evaluator(client: Any, expected_model: str) -> None:
    _require_expected_model_str(
        object.__getattribute__(client, "_model"), expected_model
    )
    _verify_exact_float_dict(
        object.__getattribute__(client, "_choice_weights"), non_negative=True
    )
    _verify_exact_float_dict(
        object.__getattribute__(client, "_choice_probs"), non_negative=True
    )
    _verify_exact_noul_dict(object.__getattribute__(client, "_noul_by_action"))
    _verify_exact_float_dict(object.__getattribute__(client, "_score_by_action"))

    default_noul = object.__getattribute__(client, "_default_noul")
    if (
        type(default_noul) is not tuple
        or len(default_noul) != 2
        or not _is_exact_finite_number(default_noul[0])
        or not _is_exact_finite_number(default_noul[1])
    ):
        raise _unverified_system1_client_error()
    if not _is_exact_finite_number(object.__getattribute__(client, "_default_score")):
        raise _unverified_system1_client_error()

    step_clock = object.__getattribute__(client, "_step_clock")
    if step_clock is not None:
        _verify_exact_step_clock(step_clock)

    _verify_exact_float_dict(object.__getattribute__(client, "_advance_on_primitive"))
    _verify_exact_float_dict(
        object.__getattribute__(client, "_advance_once_on_primitive")
    )
    _verify_exact_nested_float_dict(
        object.__getattribute__(client, "_advance_on_action")
    )
    _verify_exact_float_dict(
        object.__getattribute__(client, "_sleep_on_primitive"), non_negative=True
    )

    block_event = object.__getattribute__(client, "_block_event")
    if block_event is not None:
        _verify_exact_event(block_event)
    if not _is_exact_finite_number(
        object.__getattribute__(client, "_block_timeout_seconds"), non_negative=True
    ):
        raise _unverified_system1_client_error()

    lock = object.__getattribute__(client, "_lock")
    if not _is_thread_lock(lock):
        raise _unverified_system1_client_error()

    advanced_once = object.__getattribute__(client, "_advanced_once")
    choice_calls = object.__getattribute__(client, "_choice_calls")
    noul_calls = object.__getattribute__(client, "_noul_calls")
    score_calls = object.__getattribute__(client, "_score_calls")
    recorded_states = object.__getattribute__(client, "_recorded_states")
    dispatch_log = object.__getattribute__(client, "_dispatch_log")
    primitive_timestamps = object.__getattribute__(client, "_primitive_timestamps")
    if (
        type(advanced_once) is not set
        or type(choice_calls) is not list
        or type(noul_calls) is not list
        or type(score_calls) is not list
        or type(recorded_states) is not list
        or type(dispatch_log) is not list
        or type(primitive_timestamps) is not dict
    ):
        raise _unverified_system1_client_error()

    with lock:
        call_count = object.__getattribute__(client, "_call_count")
        advanced_once_snap = tuple(advanced_once)
        choice_calls_snap = tuple(choice_calls)
        noul_calls_snap = tuple(noul_calls)
        score_calls_snap = tuple(score_calls)
        recorded_states_snap = tuple(recorded_states)
        dispatch_log_snap = tuple(dispatch_log)
        prim_ts_snap: List[Tuple[Any, Any]] = []
        for key, val in primitive_timestamps.items():
            prim_ts_snap.append((key, tuple(val) if type(val) is list else val))

    if type(call_count) is not int:
        raise _unverified_system1_client_error()
    if any(type(item) is not str for item in advanced_once_snap):
        raise _unverified_system1_client_error()
    for call_tuple in choice_calls_snap:
        if type(call_tuple) is not tuple or any(
            type(cid) is not str for cid in call_tuple
        ):
            raise _unverified_system1_client_error()
    for str_list in (noul_calls_snap, score_calls_snap, recorded_states_snap):
        if any(type(item) is not str for item in str_list):
            raise _unverified_system1_client_error()
    for entry in dispatch_log_snap:
        if (
            type(entry) is not tuple
            or len(entry) != 2
            or type(entry[0]) is not str
            or not _is_exact_finite_number(entry[1])
        ):
            raise _unverified_system1_client_error()
    for key, ts_items in prim_ts_snap:
        if (
            type(key) is not str
            or type(ts_items) is not tuple
            or any(not _is_exact_finite_number(ts) for ts in ts_items)
        ):
            raise _unverified_system1_client_error()


def _assert_verified_active_adapter(
    adapter: Any,
    expected_model: str,
    seen_ids: Set[int],
) -> None:
    if type(adapter) is not System1Adapter:
        raise _unverified_custom_adapter_error()
    adapter_dict = _require_exact_attr_keys(
        adapter,
        _ADAPTER_ATTR_KEYS,
        err_factory=_unverified_custom_adapter_error,
    )
    _require_expected_model_str(adapter_dict["_model_id"], expected_model)
    if adapter_dict["_one_question_per_request"] is not True:
        raise _unverified_custom_adapter_error()
    if not _is_exact_finite_number(
        adapter_dict["_viability_fail_threshold"]
    ) or not _is_exact_finite_number(adapter_dict["_goal_reached_threshold"]):
        raise _unverified_custom_adapter_error()
    schema_dir = adapter_dict["_schema_dir"]
    if schema_dir is not None:
        if type(schema_dir) not in _EXACT_PATH_TYPES:
            raise _unverified_custom_adapter_error()
        try:
            sd_dict = object.__getattribute__(schema_dir, "__dict__")
        except AttributeError:
            sd_dict = None
        if sd_dict is not None and (type(sd_dict) is not dict or sd_dict):
            raise _unverified_custom_adapter_error()
    inner_client = adapter_dict["_client"]
    if inner_client is None or not isinstance(inner_client, KevClientProtocol):
        raise _unverified_custom_adapter_error()
    _assert_verified_active_client(inner_client, expected_model, seen_ids, depth=1)


def _assert_verified_active_client(
    client: Any,
    expected_model: str,
    seen_ids: Set[int],
    *,
    depth: int = 0,
) -> None:
    if depth > _MAX_INSPECT_DEPTH:
        raise ContractViolation(
            "active mode gate rejected: runtime_system1_model_mismatch "
            "(unverifiable_delegation_depth)"
        )
    cid = id(client)
    if cid in seen_ids:
        return
    seen_ids.add(cid)

    client_type = type(client)
    if client_type is HttpSystemOneTransport:
        client_dict = _require_exact_attr_keys(client, _HTTP_TRANSPORT_ATTR_KEYS)
        _require_expected_model_str(client_dict["model"], expected_model)
        endpoint = client_dict["_endpoint"]
        base_url = client_dict["base_url"]
        timeout = client_dict["timeout"]
        if client_dict["one_question_per_request"] is not True or type(endpoint) is not str:
            raise _unverified_system1_client_error()
        try:
            if _validate_loopback_endpoint(endpoint) != endpoint:
                raise _unverified_system1_client_error()
        except ContractViolation as exc:
            raise _unverified_system1_client_error() from exc
        if type(base_url) is not str or base_url != endpoint[: -len("/v1/systemone")]:
            raise _unverified_system1_client_error()
        if type(timeout) not in (int, float):
            raise _unverified_system1_client_error()
        try:
            timeout_f = float(timeout)
        except OverflowError as exc:
            raise _unverified_system1_client_error() from exc
        if not math.isfinite(timeout_f) or timeout_f <= 0.0:
            raise _unverified_system1_client_error()
        _verify_http_opener(client_dict["_opener"])
        return

    if client_type is FakeFastEvaluator:
        client_dict = _require_exact_attr_keys(client, _FAKE_EVALUATOR_ATTR_KEYS)
        _require_expected_model_str(client_dict["model"], expected_model)
        if type(client_dict["one_question_per_request"]) is not bool:
            raise _unverified_system1_client_error()
        lock = client_dict["_lock"]
        queue = client_dict["_queue"]
        calls = client_dict["_calls"]
        if not _is_thread_lock(lock):
            raise _unverified_system1_client_error()
        if type(queue) is not deque or type(calls) is not list:
            raise _unverified_system1_client_error()
        with lock:
            entries = tuple(queue)
            calls_snapshot = tuple(calls)
        if any(type(item) is not dict for item in calls_snapshot):
            raise _unverified_system1_client_error()
        for entry in entries:
            if type(entry) is not _QueuedEntry:
                raise _unverified_system1_client_error()
            entry_dict = _require_exact_attr_keys(entry, _QUEUED_ENTRY_ATTR_KEYS)
            entry_kind = entry_dict["kind"]
            entry_model = entry_dict["model"]
            entry_payload = entry_dict["payload"]
            if type(entry_kind) is not str or entry_kind not in (
                "choice",
                "noul",
                "score",
                "raw",
                "exc",
            ):
                raise _unverified_system1_client_error()
            if not _is_exact_finite_number(entry_dict["latency_ms"]):
                raise _unverified_system1_client_error()
            if entry_model is not None and (
                type(entry_model) is not str
                or not entry_model.strip()
                or entry_model != expected_model
            ):
                raise _unverified_system1_client_error()
            if entry_kind == "exc":
                _verify_exact_queued_exception(entry_payload)
            else:
                _verify_exact_primitive_tree(entry_payload)
                if (
                    entry_kind == "raw"
                    and type(entry_payload) is dict
                    and "model" in entry_payload
                ):
                    raw_model = entry_payload["model"]
                    if type(raw_model) is not str or raw_model != expected_model:
                        raise _unverified_system1_client_error()
        return

    if client_type is ActionRoutedFastEvaluator:
        _verify_action_routed_evaluator(client, expected_model)
        return

    if client_type is KevClientBridge:
        try:
            factory = object.__getattribute__(client, "_client_factory")
        except AttributeError as exc:
            raise _unverified_system1_client_error() from exc
        if factory is not None:
            raise ContractViolation(
                "active mode gate rejected: runtime_system1_model_mismatch "
                "(unverifiable_client_factory)"
            )
        client_dict = _require_exact_attr_keys(client, _BRIDGE_ATTR_KEYS)
        default_model = client_dict["_default_model"]
        if default_model is not None:
            _require_expected_model_str(default_model, expected_model)
        inner_client = client_dict["_client"]
        if inner_client is None or not isinstance(inner_client, KevClientProtocol):
            raise _runtime_model_mismatch_error()
        _assert_verified_active_client(
            inner_client, expected_model, seen_ids, depth=depth + 1
        )
        return

    if client_type is System1CallCounter:
        _verify_exact_call_counter(client, expected_model, seen_ids, depth=depth)
        return

    raise _unverified_system1_client_error()


class _CustomAdapterCounterClient:
    """Thread-local KevClientProtocol shim routing custom duck-typed adapter calls through System1CallCounter."""

    def __init__(self) -> None:
        self._tls = threading.local()

    def bind_pending(self, thunk: Callable[[], Any]) -> None:
        self._tls.pending_thunk = thunk

    def clear_pending(self) -> None:
        self._tls.pending_thunk = None

    def system_one(
        self,
        state: Any,
        questions: Mapping[str, Mapping[str, Any]],
        *,
        model: Optional[str] = None,
        one_question_per_request: Optional[bool] = None,
    ) -> Dict[str, Any]:
        del state, questions, model, one_question_per_request
        thunk = getattr(self._tls, "pending_thunk", None)
        if not callable(thunk):
            raise ContractViolation("missing pending custom adapter dispatch thunk")
        return {"result": thunk()}


class _ShadowDeadlineClient:
    """Thread-safe KevClientProtocol guard enforcing unmodified run_deadline across Shadow dispatches."""

    def __init__(
        self,
        counter: System1CallCounter,
        read_clock: Callable[[], float],
        run_deadline: float,
        *,
        is_real_monotonic: bool = True,
    ) -> None:
        self._counter = counter
        self._read_clock = read_clock
        self._run_deadline = float(run_deadline)
        self._is_real_monotonic = bool(is_real_monotonic)
        self._lock = threading.Lock()
        self._fake_dispatch_lock = threading.RLock()
        self._deadline_exhausted = False
        self._current_gate: Optional[RoundGate] = None

    @property
    def is_deadline_exhausted(self) -> bool:
        with self._lock:
            return self._deadline_exhausted

    def bind_round_gate(self, gate: RoundGate) -> None:
        with self._lock:
            self._current_gate = gate

    def clear_round_gate(self, gate: Optional[RoundGate] = None) -> None:
        with self._lock:
            if gate is None or self._current_gate is gate:
                self._current_gate = None

    def _check_remaining_inner(self) -> float:
        rem = 0.0
        gate_to_close: Optional[RoundGate] = None
        with self._lock:
            if self._deadline_exhausted:
                gate_to_close = self._current_gate
                exhausted = True
            else:
                rem = self._run_deadline - self._read_clock()
                if rem <= 0.0:
                    self._deadline_exhausted = True
                    gate_to_close = self._current_gate
                    exhausted = True
                else:
                    exhausted = False

        if exhausted:
            if gate_to_close is not None:
                gate_to_close.close_for_timeout()
            raise System1Unavailable("shadow run_deadline exhausted")
        return rem

    def check_remaining(self) -> float:
        if not self._is_real_monotonic:
            with self._fake_dispatch_lock:
                return self._check_remaining_inner()
        return self._check_remaining_inner()

    def ensure_budget_for_backup(self) -> None:
        try:
            self.check_remaining()
        except System1Unavailable as exc:
            raise TimeoutError("shadow run_deadline exhausted") from exc

    def _dispatch_guarded(
        self,
        state: Any,
        questions: Mapping[str, Mapping[str, Any]],
        *,
        model: Optional[str] = None,
        one_question_per_request: Optional[bool] = None,
        **kwargs: Any,
    ) -> Dict[str, Any]:
        if self._counter.is_rolled_back:
            return self._counter.system_one(
                state,
                questions,
                model=model,
                one_question_per_request=one_question_per_request,
                **kwargs,
            )

        rem = self.check_remaining()

        forward_kwargs = dict(kwargs)
        if (
            self._is_real_monotonic
            and "timeout" in forward_kwargs
            and not isinstance(forward_kwargs["timeout"], bool)
            and isinstance(forward_kwargs["timeout"], (int, float))
        ):
            forward_kwargs["timeout"] = min(float(forward_kwargs["timeout"]), rem)

        return self._counter.system_one(
            state,
            questions,
            model=model,
            one_question_per_request=one_question_per_request,
            **forward_kwargs,
        )

    def system_one(
        self,
        state: Any,
        questions: Mapping[str, Mapping[str, Any]],
        *,
        model: Optional[str] = None,
        one_question_per_request: Optional[bool] = None,
        **kwargs: Any,
    ) -> Dict[str, Any]:
        if not self._is_real_monotonic:
            with self._fake_dispatch_lock:
                return self._dispatch_guarded(
                    state,
                    questions,
                    model=model,
                    one_question_per_request=one_question_per_request,
                    **kwargs,
                )
        return self._dispatch_guarded(
            state,
            questions,
            model=model,
            one_question_per_request=one_question_per_request,
            **kwargs,
        )


class _ShadowDeadlineLocalEvaluator:
    """LocalEvaluatorProtocol guard preventing Shadow local fallback calls after run_deadline or rollback."""

    def __init__(
        self,
        delegate: LocalEvaluatorProtocol,
        deadline_client: _ShadowDeadlineClient,
        is_rolled_back: Callable[[], bool],
    ) -> None:
        self._delegate = delegate
        self._deadline_client = deadline_client
        self._is_rolled_back = is_rolled_back

    def _ensure_active_budget(self) -> None:
        if self._is_rolled_back():
            raise TimeoutError("shadow round aborted on rollback")
        self._deadline_client.ensure_budget_for_backup()

    def choice(
        self,
        state: StateSnapshot,
        candidates: Sequence[Candidate],
        top_k: int,
    ) -> ChoiceResult:
        self._ensure_active_budget()
        return self._delegate.choice(state, candidates, top_k)

    def noul(self, state: StateSnapshot) -> NoulResult:
        self._ensure_active_budget()
        return self._delegate.noul(state)

    def score(self, state: StateSnapshot) -> ScoreResult:
        self._ensure_active_budget()
        return self._delegate.score(state)


class _CounterGuardedCustomAdapter:
    """Adapter proxy ensuring custom duck-typed System 1 adapters obey System1CallCounter rollback fencing."""

    def __init__(
        self,
        delegate: Any,
        counter: KevClientProtocol,
        shim: _CustomAdapterCounterClient,
        model_id: str,
    ) -> None:
        self._delegate = delegate
        self._counter = counter
        self._shim = shim
        self._model_id = model_id

    def choice(
        self,
        state: Union[StateSnapshot, str],
        candidates: Sequence[Union[Candidate, str]],
        top_k: int,
        **kwargs: Any,
    ) -> ChoiceResult:
        supported_kw = _filter_supported_kwargs(self._delegate.choice, kwargs)
        self._shim.bind_pending(
            lambda: self._delegate.choice(state, candidates, top_k, **supported_kw)
        )
        try:
            envelope = self._counter.system_one(
                state,
                {"choice": {"type": "choice"}},
                model=self._model_id,
                one_question_per_request=True,
            )
            return envelope["result"]
        finally:
            self._shim.clear_pending()

    def noul(
        self,
        state: Union[StateSnapshot, str],
        **kwargs: Any,
    ) -> NoulResult:
        supported_kw = _filter_supported_kwargs(self._delegate.noul, kwargs)
        self._shim.bind_pending(
            lambda: self._delegate.noul(state, **supported_kw)
        )
        try:
            envelope = self._counter.system_one(
                state,
                {"noul": {"type": "noul"}},
                model=self._model_id,
                one_question_per_request=True,
            )
            return envelope["result"]
        finally:
            self._shim.clear_pending()

    def score(
        self,
        state: Union[StateSnapshot, str],
        **kwargs: Any,
    ) -> ScoreResult:
        supported_kw = _filter_supported_kwargs(self._delegate.score, kwargs)
        self._shim.bind_pending(
            lambda: self._delegate.score(state, **supported_kw)
        )
        try:
            envelope = self._counter.system_one(
                state,
                {"score": {"type": "score"}},
                model=self._model_id,
                one_question_per_request=True,
            )
            return envelope["result"]
        finally:
            self._shim.clear_pending()


class DecisionEngine:
    """Dual-system MCTS DecisionEngine orchestrating L1 through L4 runtime components."""

    def __init__(
        self,
        config: EngineConfig,
        policy_generator: PolicyGeneratorProtocol,
        final_executor: FinalExecutorProtocol,
        *,
        system1_client: Optional[KevClientProtocol] = None,
        system1_adapter: Optional[System1Adapter] = None,
        trajectory_store: Optional[TrajectoryStore] = None,
        env: Optional[Mapping[str, str]] = None,
        clock: Callable[[], float] = time.monotonic,
        heuristic_rules: Optional[HeuristicRules] = None,
        local_evaluator: Optional[LocalEvaluatorProtocol] = None,
        policy_temperature: float = DEFAULT_POLICY_TEMPERATURE,
        executor_temperature: float = DEFAULT_EXECUTOR_TEMPERATURE,
        max_workers: int = 4,
        pre_acquire_hook: Optional[Callable[[str, str], None]] = None,
        schema_dir: Optional[Path] = None,
        promotion_report: Optional[Any] = None,
        approval_record: Optional[Any] = None,
        runtime_version_tuple: Optional[Any] = None,
        dataset_fingerprint: Optional[str] = None,
        require_promotion_gate: bool = False,
    ) -> None:
        valid_cfg, shadow_gate = _validate_engine_config(config)
        if not isinstance(require_promotion_gate, bool):
            raise ContractViolation("require_promotion_gate must be a bool")

        resolved_runtime_tuple: Optional[Any]
        if runtime_version_tuple is not None:
            if dataset_fingerprint is not None:
                if not isinstance(dataset_fingerprint, str) or not dataset_fingerprint.strip():
                    raise ContractViolation(
                        "dataset_fingerprint must be a non-empty string when provided"
                    )
                extracted_vt, vt_errs = extract_version_tuple(
                    runtime_version_tuple, "runtime_version_tuple"
                )
                if vt_errs or extracted_vt is None:
                    raise ContractViolation(
                        "runtime_version_tuple is invalid when paired with dataset_fingerprint"
                    )
                if extracted_vt.dataset_fingerprint != dataset_fingerprint:
                    raise ContractViolation(
                        "runtime_version_tuple.dataset_fingerprint conflicts with dataset_fingerprint"
                    )
            resolved_runtime_tuple = runtime_version_tuple
        elif dataset_fingerprint is not None:
            resolved_runtime_tuple = RuntimeVersionTuple(
                model_version=valid_cfg.system1.model_id,
                config_fingerprint=compute_config_fingerprint(valid_cfg),
                dataset_fingerprint=dataset_fingerprint,
            )
        else:
            resolved_runtime_tuple = None
        if not isinstance(policy_generator, PolicyGeneratorProtocol):
            raise ContractViolation(
                "policy_generator must implement PolicyGeneratorProtocol.generate_candidates()"
            )
        if not isinstance(final_executor, FinalExecutorProtocol):
            raise ContractViolation(
                "final_executor must implement FinalExecutorProtocol.execute()"
            )

        policy_temp_f = validate_temperature(policy_temperature, "policy_temperature")
        executor_temp_f = validate_temperature(
            executor_temperature, "executor_temperature"
        )

        if system1_client is not None and system1_adapter is not None:
            raise ContractViolation(
                "Provide either system1_client or system1_adapter, not both"
            )
        if system1_client is not None and not isinstance(
            system1_client, KevClientProtocol
        ):
            raise ContractViolation(
                "system1_client must implement KevClientProtocol.system_one()"
            )
        if system1_adapter is not None and not (
            callable(getattr(system1_adapter, "choice", None))
            and callable(getattr(system1_adapter, "noul", None))
            and callable(getattr(system1_adapter, "score", None))
        ):
            raise ContractViolation(
                "system1_adapter must expose callable choice, noul, and score methods"
            )

        if trajectory_store is not None and not (
            isinstance(trajectory_store, TrajectoryStore)
            or callable(getattr(trajectory_store, "save_from_tree", None))
        ):
            raise ContractViolation(
                "trajectory_store must be a TrajectoryStore instance or None"
            )
        if env is not None and not isinstance(env, Mapping):
            raise ContractViolation("env must be a Mapping or None")
        if not callable(clock):
            raise ContractViolation("clock must be callable")
        if heuristic_rules is not None and not isinstance(
            heuristic_rules, HeuristicRules
        ):
            raise ContractViolation(
                "heuristic_rules must be a HeuristicRules instance or None"
            )
        if local_evaluator is not None and not isinstance(
            local_evaluator, LocalEvaluatorProtocol
        ):
            raise ContractViolation(
                "local_evaluator must implement LocalEvaluatorProtocol or be None"
            )
        if isinstance(max_workers, bool) or not isinstance(max_workers, int) or max_workers < 1:
            raise ConfigError("max_workers must be an integer >= 1")
        if pre_acquire_hook is not None and not callable(pre_acquire_hook):
            raise ContractViolation("pre_acquire_hook must be callable or None")
        if schema_dir is not None and not isinstance(schema_dir, Path):
            raise ContractViolation("schema_dir must be a Path or None")

        resolved_rules = (
            HeuristicRules.from_config(valid_cfg)
            if heuristic_rules is None
            else heuristic_rules
        )
        resolve_fallback_evaluator(
            valid_cfg.fallback.strategy,
            local_evaluator=local_evaluator,
            heuristic_rules=resolved_rules,
        )

        self._config = valid_cfg
        self._shadow_gate = shadow_gate
        self._promotion_report = promotion_report
        self._approval_record = approval_record
        self._runtime_version_tuple = resolved_runtime_tuple
        self._policy_generator = policy_generator
        self._final_executor = final_executor
        self._system1_client = system1_client
        self._system1_adapter = system1_adapter
        self._trajectory_store = trajectory_store
        self._env = env
        self._clock = clock
        self._heuristic_rules = resolved_rules
        self._local_evaluator = local_evaluator
        self._policy_temperature = policy_temp_f
        self._executor_temperature = executor_temp_f
        self._max_workers = max_workers
        self._pre_acquire_hook = pre_acquire_hook
        self._schema_dir = schema_dir

        self._state_lock = threading.Lock()
        self._last_call_counter: Optional[System1CallCounter] = None
        self._last_shadow_observations: Tuple[RoundEvaluation, ...] = ()
        self._last_shadow_errors: Tuple[str, ...] = ()
        self._last_partial_search_tree_snapshot: Optional[Dict[str, Any]] = None

        if valid_cfg.shadow_mode.mode == MODE_ACTIVE:
            self._assert_active_mode_gate()

    def _assert_runtime_system1_models(
        self,
        expected_model: str,
        bound_adapter: Optional[Any] = None,
    ) -> None:
        seen_ids: Set[int] = set()
        if self._system1_adapter is not None:
            _assert_verified_active_adapter(
                self._system1_adapter, expected_model, seen_ids
            )
        if bound_adapter is not None:
            _assert_verified_active_adapter(bound_adapter, expected_model, seen_ids)
        if self._system1_client is not None:
            _assert_verified_active_client(
                self._system1_client, expected_model, seen_ids
            )

    def _assert_active_mode_gate(
        self,
        bound_adapter: Optional[Any] = None,
    ) -> None:
        decision = assert_active_gate(
            self._promotion_report,
            self._approval_record,
            self._runtime_version_tuple,
            ece_max=self._config.shadow_mode.calibration_gate.ece_max,
        )
        expected_model = self._config.system1.model_id
        expected_cfg_fp = compute_config_fingerprint(self._config)
        if (
            decision.current_tuple is None
            or decision.current_tuple.model_version != expected_model
            or decision.current_tuple.config_fingerprint != expected_cfg_fp
        ):
            raise ContractViolation(
                "active mode gate rejected: runtime_version_tuple_config_mismatch"
            )
        _verify_exact_env_mapping(
            self._env,
            err_factory=lambda: ContractViolation(
                "active mode gate rejected: unverified_env_mapping"
            ),
        )
        self._assert_runtime_system1_models(
            expected_model,
            bound_adapter=bound_adapter,
        )
        if not (
            decision.ece is not None
            and self._shadow_gate.can_promote(decision.ece, human_approved=True)
        ):
            raise ContractViolation(
                "active mode gate rejected: shadow_gate_ece_exceeded"
            )

    @property
    def config(self) -> EngineConfig:
        """Return the validated EngineConfig bound to this DecisionEngine."""
        return self._config

    @property
    def shadow_gate(self) -> ShadowGate:
        """Return the ShadowGate instance enforcing mode safety flags."""
        return self._shadow_gate

    @property
    def safety_flags(self) -> ShadowSafetyFlags:
        """Return immutable ShadowSafetyFlags for the configured mode."""
        return self._shadow_gate.safety_flags()

    @property
    def last_call_counter(self) -> Optional[System1CallCounter]:
        """Return the System1CallCounter from the most recent run(), if any."""
        with self._state_lock:
            return self._last_call_counter

    @property
    def shadow_observations(self) -> Tuple[RoundEvaluation, ...]:
        """Return side-channel shadow observations collected during the most recent run()."""
        with self._state_lock:
            return self._last_shadow_observations

    @property
    def shadow_errors(self) -> Tuple[str, ...]:
        """Return side-channel shadow diagnostic error strings from the most recent run()."""
        with self._state_lock:
            return self._last_shadow_errors

    @property
    def last_partial_search_tree_snapshot(self) -> Optional[Dict[str, Any]]:
        """Return the partial search tree snapshot captured when the most recent run() raised."""
        with self._state_lock:
            if self._last_partial_search_tree_snapshot is None:
                return None
            return copy.deepcopy(self._last_partial_search_tree_snapshot)

    def _read_clock(self) -> float:
        now = float(self._clock())
        if not math.isfinite(now):
            raise ContractViolation("clock() must return a finite float")
        return now

    def _bind_system1_for_run(
        self,
        switch: RollbackSwitch,
        *,
        shadow_run_deadline: Optional[float] = None,
        is_real_monotonic: bool = True,
    ) -> Tuple[
        Optional[System1CallCounter],
        Optional[Any],
        Optional[_ShadowDeadlineClient],
    ]:
        raw_effect = float(self._config.rollback.max_effect_seconds)
        drain_timeout = max(0.05, raw_effect if raw_effect > 0.0 else 5.0)

        def _wrap_client(
            counter: System1CallCounter,
        ) -> Tuple[KevClientProtocol, Optional[_ShadowDeadlineClient]]:
            if shadow_run_deadline is None:
                return counter, None
            shadow_client = _ShadowDeadlineClient(
                counter,
                self._read_clock,
                shadow_run_deadline,
                is_real_monotonic=is_real_monotonic,
            )
            return shadow_client, shadow_client

        if self._system1_client is not None:
            counter = System1CallCounter(
                self._system1_client,
                rollback_switch=switch,
                latch_rollback=True,
                drain_timeout=drain_timeout,
            )
            effective_client, shadow_client = _wrap_client(counter)
            adapter = System1Adapter.from_config(
                effective_client,
                self._config,
                one_question_per_request=True,
                schema_dir=self._schema_dir,
            )
            return counter, adapter, shadow_client

        if self._system1_adapter is not None:
            if type(self._system1_adapter) is System1Adapter and isinstance(
                getattr(self._system1_adapter, "_client", None),
                KevClientProtocol,
            ):
                counter = System1CallCounter(
                    self._system1_adapter._client,
                    rollback_switch=switch,
                    latch_rollback=True,
                    drain_timeout=drain_timeout,
                )
                effective_client, shadow_client = _wrap_client(counter)
                effective_schema_dir = (
                    self._schema_dir
                    if self._schema_dir is not None
                    else self._system1_adapter._schema_dir
                )
                adapter = System1Adapter(
                    effective_client,
                    model_id=getattr(self._system1_adapter, "_model_id", ""),
                    viability_fail_threshold=self._config.early_stopping.viability_fail_threshold,
                    goal_reached_threshold=self._config.early_stopping.goal_reached_threshold,
                    one_question_per_request=self._system1_adapter._one_question_per_request,
                    schema_dir=effective_schema_dir,
                )
                return counter, adapter, shadow_client

            shim = _CustomAdapterCounterClient()
            counter = System1CallCounter(
                shim,
                rollback_switch=switch,
                latch_rollback=True,
                drain_timeout=drain_timeout,
            )
            effective_client, shadow_client = _wrap_client(counter)
            guarded = _CounterGuardedCustomAdapter(
                self._system1_adapter,
                effective_client,
                shim,
                self._config.system1.model_id,
            )
            return counter, guarded, shadow_client

        return None, None, None

    def _build_root_snapshot(
        self,
        goal: Union[str, StateSnapshot],
        *,
        root_id: str,
        domain_rules: Sequence[str],
        constraints: Sequence[str],
        retrieved_data: Sequence[str],
    ) -> Tuple[StateSnapshot, str]:
        clean_root_id = _require_non_blank_str(root_id, "root_id")
        if isinstance(goal, StateSnapshot):
            resolved_root_id = (
                goal.node_id
                if (
                    clean_root_id == "root"
                    and isinstance(goal.node_id, str)
                    and goal.node_id.strip()
                )
                else clean_root_id
            )
            eff_rules = domain_rules if len(domain_rules) > 0 else goal.domain_rules
            eff_constraints = (
                constraints if len(constraints) > 0 else goal.constraints
            )
            eff_retrieved = (
                retrieved_data if len(retrieved_data) > 0 else goal.retrieved_data
            )
            snap = ContextAssembler().build_snapshot(
                goal=goal.goal,
                history=goal.history,
                domain_rules=eff_rules,
                constraints=eff_constraints,
                retrieved_data=eff_retrieved,
                node_id=resolved_root_id,
                depth=0,
            )
            return snap, resolved_root_id

        snap = StateBuilder().build_root(
            goal,
            domain_rules=domain_rules,
            constraints=constraints,
            retrieved_data=retrieved_data,
            root_id=clean_root_id,
        )
        return snap, clean_root_id

    def run(
        self,
        goal: Union[str, StateSnapshot],
        *,
        tree_id: str = "tree-main",
        root_id: str = "root",
        domain_rules: Sequence[str] = (),
        constraints: Sequence[str] = (),
        retrieved_data: Sequence[str] = (),
        rel_trajectory_path: Optional[Union[str, Path]] = None,
    ) -> EngineResult:
        """Execute the bounded MCTS search loop and return an immutable EngineResult."""
        with self._state_lock:
            self._last_partial_search_tree_snapshot = None
        clean_tree_id = _require_non_blank_str(tree_id, "tree_id")
        is_real_monotonic = self._clock is time.monotonic
        start_s = self._read_clock()
        run_deadline = start_s + float(
            self._config.latency_budget.full_run_max_seconds
        )
        policy_supports_timeout = _supports_timeout_kwarg(
            self._policy_generator.generate_candidates
        )
        executor_supports_timeout = _supports_timeout_kwarg(
            self._final_executor.execute
        )

        state_builder = StateBuilder()
        root_snapshot, resolved_root_id = self._build_root_snapshot(
            goal,
            root_id=root_id,
            domain_rules=domain_rules,
            constraints=constraints,
            retrieved_data=retrieved_data,
        )
        tree = TreeManager(
            tree_id=clean_tree_id,
            root_snapshot=root_snapshot,
            max_iterations=self._config.search.max_iterations,
            ucb1_c=float(self._config.search.ucb1_c),
            root_id=resolved_root_id,
        )
        try:
            return self._execute_with_tree(
                tree=tree,
                state_builder=state_builder,
                is_real_monotonic=is_real_monotonic,
                run_deadline=run_deadline,
                policy_supports_timeout=policy_supports_timeout,
                executor_supports_timeout=executor_supports_timeout,
                rel_trajectory_path=rel_trajectory_path,
            )
        except BaseException:
            try:
                partial_snapshot: Optional[Dict[str, Any]] = tree.export_search_tree(
                    schema_dir=self._schema_dir
                )
            except Exception:
                partial_snapshot = None
            with self._state_lock:
                self._last_partial_search_tree_snapshot = partial_snapshot
            raise

    def _execute_with_tree(
        self,
        *,
        tree: TreeManager,
        state_builder: StateBuilder,
        is_real_monotonic: bool,
        run_deadline: float,
        policy_supports_timeout: bool,
        executor_supports_timeout: bool,
        rel_trajectory_path: Optional[Union[str, Path]],
    ) -> EngineResult:

        configured_mode = self._config.shadow_mode.mode
        switch = RollbackSwitch.from_config(self._config, env=self._env)
        call_counter, bound_adapter, shadow_deadline_client = (
            self._bind_system1_for_run(
                switch,
                shadow_run_deadline=(
                    run_deadline if configured_mode == MODE_SHADOW else None
                ),
                is_real_monotonic=is_real_monotonic,
            )
        )
        if configured_mode == MODE_ACTIVE:
            self._assert_active_mode_gate(bound_adapter=bound_adapter)

        effective_mode = configured_mode
        rollback_triggered = False
        rollback_reason: Optional[str] = None
        rollback_lock = threading.Lock()
        rollback_latched = threading.Event()

        shadow_lock = threading.Lock()
        shadow_stop = threading.Event()
        active_shadow_gates: Set[RoundGate] = set()
        shadow_obs_list: List[RoundEvaluation] = []
        shadow_err_list: List[str] = []
        deferred_shadow_rounds: List[
            Tuple[
                StateSnapshot,
                Tuple[Candidate, ...],
                Dict[str, StateSnapshot],
            ]
        ] = []

        def _cancel_shadow_on_rollback() -> None:
            shadow_stop.set()
            with shadow_lock:
                gates_snapshot = tuple(active_shadow_gates)
            for g in gates_snapshot:
                g.trigger_rollback()

        def _refresh_rollback_state() -> None:
            nonlocal effective_mode, rollback_triggered, rollback_reason
            if rollback_latched.is_set():
                return
            decision = switch.evaluate(configured_mode=configured_mode)
            if decision.rolled_back:
                with rollback_lock:
                    if not rollback_triggered:
                        rollback_triggered = True
                        effective_mode = MODE_L2_ONLY
                        rollback_reason = decision.reason or "rollback_active"
                    latched_reason = rollback_reason
                rollback_latched.set()
                _cancel_shadow_on_rollback()
                if call_counter is not None:
                    call_counter.mark_rolled_back(latched_reason)
                return

            counter_rolled = (
                call_counter.poll_rollback()
                if call_counter is not None
                else False
            )
            if counter_rolled:
                c_reason = (
                    call_counter.rollback_reason
                    if call_counter is not None
                    else None
                )
                with rollback_lock:
                    if not rollback_triggered:
                        rollback_triggered = True
                        effective_mode = MODE_L2_ONLY
                        rollback_reason = c_reason or "rollback_active"
                rollback_latched.set()
                _cancel_shadow_on_rollback()

        def _is_rolled_back() -> bool:
            if rollback_latched.is_set():
                return True
            if call_counter is not None:
                return call_counter.is_rolled_back
            return switch.is_rolled_back()

        l2_evaluator = ParallelEvaluator.from_config(
            None,
            self._config,
            heuristic_rules=self._heuristic_rules,
            local_evaluator=self._local_evaluator,
            max_workers=self._max_workers,
            clock=self._clock,
        )
        remote_evaluator: Optional[ParallelEvaluator] = None
        if configured_mode == MODE_ACTIVE:
            self._assert_active_mode_gate(bound_adapter=bound_adapter)
        if bound_adapter is not None and configured_mode == MODE_ACTIVE:
            remote_evaluator = ParallelEvaluator.from_config(
                bound_adapter,
                self._config,
                heuristic_rules=self._heuristic_rules,
                local_evaluator=self._local_evaluator,
                max_workers=self._max_workers,
                clock=self._clock,
                is_rolled_back=_is_rolled_back,
                pre_acquire_hook=self._pre_acquire_hook,
            )

        # Initial pre-search rollback check.
        _refresh_rollback_state()
        stop_reason = STOP_SEARCH_EXHAUSTED

        shadow_local_evaluator: Optional[LocalEvaluatorProtocol] = (
            _ShadowDeadlineLocalEvaluator(
                self._local_evaluator,
                shadow_deadline_client,
                _is_rolled_back,
            )
            if (
                configured_mode == MODE_SHADOW
                and self._local_evaluator is not None
                and shadow_deadline_client is not None
            )
            else self._local_evaluator
        )

        base_shadow_evaluator: Optional[ParallelEvaluator] = None
        shadow_pool: Optional[concurrent.futures.ThreadPoolExecutor] = None
        shadow_pool_closed = False
        shadow_futures: List[concurrent.futures.Future[None]] = []
        if (
            configured_mode == MODE_SHADOW
            and bound_adapter is not None
            and is_real_monotonic
            and not _is_rolled_back()
        ):
            base_shadow_evaluator = ParallelEvaluator.from_config(
                bound_adapter,
                self._config,
                heuristic_rules=self._heuristic_rules,
                local_evaluator=shadow_local_evaluator,
                max_workers=self._max_workers,
                clock=time.monotonic,
                is_rolled_back=_is_rolled_back,
                pre_acquire_hook=self._pre_acquire_hook,
            )
            shadow_pool = concurrent.futures.ThreadPoolExecutor(
                max_workers=1,
                thread_name_prefix="mcts-shadow",
            )

        def _run_shadow_round(
            parent_snap: StateSnapshot,
            round_candidates: Tuple[Candidate, ...],
            round_children: Dict[str, StateSnapshot],
        ) -> None:
            if (
                shadow_stop.is_set()
                or _is_rolled_back()
                or (
                    shadow_deadline_client is not None
                    and shadow_deadline_client.is_deadline_exhausted
                )
            ):
                return
            rem_s = run_deadline - time.monotonic()
            if rem_s <= 0.0:
                return
            gate = RoundGate(is_rolled_back=_is_rolled_back)
            with shadow_lock:
                if shadow_stop.is_set():
                    return
                active_shadow_gates.add(gate)
            if shadow_deadline_client is not None:
                shadow_deadline_client.bind_round_gate(gate)
            try:
                if _is_rolled_back():
                    gate.trigger_rollback()
                    return
                rem_s = run_deadline - time.monotonic()
                if rem_s <= 0.0:
                    gate.close_for_timeout()
                    return
                cfg_per_round_ms = self._config.latency_budget.per_round_ms
                rem_ms = int(rem_s * 1000.0)
                if (
                    rem_ms >= cfg_per_round_ms
                    and base_shadow_evaluator is not None
                ):
                    evaluator = base_shadow_evaluator
                else:
                    bounded_ms = max(1, min(cfg_per_round_ms, rem_ms))
                    evaluator = ParallelEvaluator.from_config(
                        bound_adapter,
                        self._config,
                        per_round_ms=bounded_ms,
                        heuristic_rules=self._heuristic_rules,
                        local_evaluator=shadow_local_evaluator,
                        max_workers=self._max_workers,
                        clock=time.monotonic,
                        is_rolled_back=_is_rolled_back,
                        pre_acquire_hook=self._pre_acquire_hook,
                    )
                obs = evaluator.evaluate_round(
                    parent_snap,
                    round_candidates,
                    self._config.search.top_k,
                    child_snapshots=round_children,
                    run_deadline=run_deadline,
                    round_gate=gate,
                )
                if not shadow_stop.is_set() and not gate.is_aborted:
                    if (
                        shadow_deadline_client is not None
                        and shadow_deadline_client.is_deadline_exhausted
                        and not obs.timed_out
                    ):
                        obs = dataclasses.replace(obs, timed_out=True)
                    with shadow_lock:
                        shadow_obs_list.append(obs)
            except Exception as exc:
                err_msg = f"{type(exc).__name__}: {exc}"
                with shadow_lock:
                    shadow_err_list.append(err_msg)
            finally:
                if shadow_deadline_client is not None:
                    shadow_deadline_client.clear_round_gate(gate)
                with shadow_lock:
                    active_shadow_gates.discard(gate)

        try:
            while True:
                # 1. Pre-iteration rollback check.
                if self._config.rollback.check_before_each_iteration:
                    _refresh_rollback_state()

                # 2. Convergence check (goal_reached -> max_iterations -> search_exhausted).
                converged = tree.check_convergence()
                if converged is not None:
                    stop_reason = converged
                    break

                # 3. Full-run latency budget check against unmodified run_deadline.
                if run_deadline - self._read_clock() <= 0.0:
                    stop_reason = STOP_LATENCY_BUDGET_EXHAUSTED
                    break

                # 4. UCB1 Node Selection.
                selected = tree.select_node()
                if selected is None:
                    stop_reason = STOP_SEARCH_EXHAUSTED
                    break

                # 5. PolicyGenerator Action Expansion and immutable child StateSnapshot assembly.
                if policy_supports_timeout:
                    rem_policy = run_deadline - self._read_clock()
                    if rem_policy <= 0.0:
                        stop_reason = STOP_LATENCY_BUDGET_EXHAUSTED
                        break
                    raw_candidates = self._policy_generator.generate_candidates(
                        selected.snapshot,
                        temperature=self._policy_temperature,
                        timeout=max(0.0, rem_policy),
                    )
                    if run_deadline - self._read_clock() <= 0.0:
                        stop_reason = STOP_LATENCY_BUDGET_EXHAUSTED
                        break
                else:
                    raw_candidates = self._policy_generator.generate_candidates(
                        selected.snapshot,
                        temperature=self._policy_temperature,
                    )
                candidates = validate_candidate_sequence(raw_candidates)

                existing_ids: Set[str] = {
                    node.node_id for node in tree.all_nodes()
                }
                reserved_ids: Set[str] = set()
                child_snapshots: Dict[str, StateSnapshot] = {}
                for idx_cand, cand in enumerate(candidates):
                    step_text = (
                        f"{cand.action_id}: {cand.description}"
                        if cand.description
                        else cand.action_id
                    )
                    child_id = f"{selected.node_id}:{cand.action_id}"
                    if (
                        child_id == tree.root_id
                        or child_id in existing_ids
                        or child_id in reserved_ids
                    ):
                        suffix = len(existing_ids) + idx_cand + 1
                        while True:
                            numbered = (
                                f"{selected.node_id}:{cand.action_id}:{suffix}"
                            )
                            if (
                                numbered != tree.root_id
                                and numbered not in existing_ids
                                and numbered not in reserved_ids
                            ):
                                child_id = numbered
                                break
                            suffix += 1
                    reserved_ids.add(child_id)
                    child_snapshots[cand.action_id] = state_builder.build_child(
                        selected.snapshot,
                        step_text,
                        child_node_id=child_id,
                    )

                if self._config.rollback.check_before_each_iteration:
                    _refresh_rollback_state()

                with rollback_lock:
                    cur_mode = effective_mode

                # 6. Three-stage parallel evaluation isolated by operating mode (C7, C9).
                if cur_mode == MODE_ACTIVE and remote_evaluator is not None:
                    self._assert_active_mode_gate(bound_adapter=bound_adapter)
                    active_gate = RoundGate(is_rolled_back=_is_rolled_back)
                    round_eval = remote_evaluator.evaluate_round(
                        selected.snapshot,
                        candidates,
                        self._config.search.top_k,
                        child_snapshots=child_snapshots,
                        run_deadline=run_deadline,
                        round_gate=active_gate,
                    )
                    if active_gate.is_rolled_back or (
                        call_counter is not None and call_counter.is_rolled_back
                    ):
                        _refresh_rollback_state()
                elif cur_mode == MODE_SHADOW:
                    # Shadow Mode strictly isolates search decisions (decision_applied=False):
                    # TreeManager updates come exclusively from L2 / fallback evaluation while
                    # side-channel observation runs non-blockingly within the original run_deadline.
                    round_eval = l2_evaluator.evaluate_round(
                        selected.snapshot,
                        candidates,
                        self._config.search.top_k,
                        child_snapshots=child_snapshots,
                        run_deadline=run_deadline,
                    )
                    if bound_adapter is not None and not _is_rolled_back():
                        if is_real_monotonic:
                            if (
                                shadow_pool is not None
                                and not shadow_stop.is_set()
                                and (run_deadline - time.monotonic()) > 0.0
                            ):
                                shadow_futures.append(
                                    shadow_pool.submit(
                                        _run_shadow_round,
                                        selected.snapshot,
                                        candidates,
                                        dict(child_snapshots),
                                    )
                                )
                        else:
                            deferred_shadow_rounds.append(
                                (
                                    selected.snapshot,
                                    candidates,
                                    dict(child_snapshots),
                                )
                            )
                else:
                    round_eval = l2_evaluator.evaluate_round(
                        selected.snapshot,
                        candidates,
                        self._config.search.top_k,
                        child_snapshots=child_snapshots,
                        run_deadline=run_deadline,
                    )

                # 7. Update Search Tree and run Backpropagation (C2).
                open_children = tree.expand_node(
                    parent_id=selected.node_id,
                    candidates=candidates,
                    retained_action_ids=round_eval.choice_result.ranked_top_k,
                    child_snapshots=child_snapshots,
                    probabilities=round_eval.choice_result.probabilities,
                )
                open_by_action: Dict[str, StateNode] = {
                    child.action_id: child
                    for child in open_children
                    if child.action_id is not None
                }
                for child_eval in round_eval.retained_evaluations:
                    child_node = open_by_action[child_eval.action_id]
                    if child_eval.is_terminal:
                        if child_eval.terminal_reason is None:
                            raise ContractViolation(
                                f"terminal child {child_node.node_id!r} missing terminal_reason"
                            )
                        tree.backpropagate_terminal(
                            child_node.node_id,
                            child_eval.terminal_reason,
                        )
                    else:
                        if child_eval.score_result is None:
                            raise ContractViolation(
                                f"non-terminal child {child_node.node_id!r} missing score_result"
                            )
                        tree.backpropagate_score(
                            child_node.node_id,
                            child_eval.score_result.score,
                        )
                tree.increment_iteration()

            if shadow_pool is not None:
                if shadow_futures and not _is_rolled_back():
                    rem_wait = max(0.0, run_deadline - time.monotonic())
                    _, not_done_shadow = concurrent.futures.wait(
                        shadow_futures,
                        timeout=rem_wait,
                    )
                else:
                    shadow_stop.set()
                    _, not_done_shadow = concurrent.futures.wait(
                        shadow_futures,
                        timeout=0.0,
                    )
                if not not_done_shadow:
                    shadow_pool.shutdown(wait=True)
                    shadow_pool_closed = True
                else:
                    shadow_stop.set()
                    with shadow_lock:
                        pending_gates = tuple(active_shadow_gates)
                    for g in pending_gates:
                        if _is_rolled_back():
                            g.trigger_rollback()
                        else:
                            g.close_for_timeout()
                    shadow_pool.shutdown(wait=False, cancel_futures=True)
                    shadow_pool_closed = True

            if deferred_shadow_rounds and bound_adapter is not None:
                cfg_per_round_ms = self._config.latency_budget.per_round_ms
                for (
                    parent_snap,
                    round_candidates,
                    round_children,
                ) in deferred_shadow_rounds:
                    if _is_rolled_back():
                        break
                    if (
                        shadow_deadline_client is not None
                        and shadow_deadline_client.is_deadline_exhausted
                    ):
                        break
                    rem_fake = run_deadline - self._read_clock()
                    if rem_fake <= 0.0:
                        break
                    bounded_ms = min(
                        cfg_per_round_ms,
                        max(20, int(rem_fake * 1000.0)),
                    )
                    shadow_gate = RoundGate(is_rolled_back=_is_rolled_back)
                    if shadow_deadline_client is not None:
                        shadow_deadline_client.bind_round_gate(shadow_gate)
                    try:
                        shadow_eval = ParallelEvaluator.from_config(
                            bound_adapter,
                            self._config,
                            per_round_ms=bounded_ms,
                            heuristic_rules=self._heuristic_rules,
                            local_evaluator=shadow_local_evaluator,
                            max_workers=1,
                            clock=time.monotonic,
                            is_rolled_back=_is_rolled_back,
                            pre_acquire_hook=self._pre_acquire_hook,
                        )
                        shadow_obs = shadow_eval.evaluate_round(
                            parent_snap,
                            round_candidates,
                            self._config.search.top_k,
                            child_snapshots=round_children,
                            round_gate=shadow_gate,
                        )
                        if not shadow_gate.is_aborted:
                            if (
                                shadow_deadline_client is not None
                                and shadow_deadline_client.is_deadline_exhausted
                                and not shadow_obs.timed_out
                            ):
                                shadow_obs = dataclasses.replace(
                                    shadow_obs, timed_out=True
                                )
                            with shadow_lock:
                                shadow_obs_list.append(shadow_obs)
                    except Exception as exc:
                        err_msg = f"{type(exc).__name__}: {exc}"
                        with shadow_lock:
                            shadow_err_list.append(err_msg)
                    finally:
                        if shadow_deadline_client is not None:
                            shadow_deadline_client.clear_round_gate(shadow_gate)
                    if shadow_gate.is_rolled_back or (
                        call_counter is not None
                        and call_counter.is_rolled_back
                    ):
                        _refresh_rollback_state()
                        break
        finally:
            if shadow_pool is not None and not shadow_pool_closed:
                shadow_stop.set()
                with shadow_lock:
                    pending_gates = tuple(active_shadow_gates)
                for g in pending_gates:
                    g.cancel()
                shadow_pool.shutdown(wait=False, cancel_futures=True)
                shadow_pool_closed = True

        if call_counter is not None and call_counter.is_rolled_back:
            _refresh_rollback_state()

        with shadow_lock:
            final_shadow_obs = tuple(shadow_obs_list)
            final_shadow_errs = tuple(shadow_err_list)
        with self._state_lock:
            self._last_call_counter = call_counter
            self._last_shadow_observations = final_shadow_obs
            self._last_shadow_errors = final_shadow_errs

        # Post-convergence handling (C10, C11).
        viable = tree.has_viable_trajectory()
        golden_trajectory = tree.extract_golden_trajectory()
        final_output: Optional[str] = None

        if not viable:
            if tree.iteration > 0 or stop_reason in (
                STOP_SEARCH_EXHAUSTED,
                STOP_MAX_ITERATIONS,
            ):
                stop_reason = STOP_NO_VIABLE_TRAJECTORY
            final_output = None
        else:
            final_node = tree.get_node(golden_trajectory[-1])
            if executor_supports_timeout:
                rem_exec = run_deadline - self._read_clock()
                if rem_exec <= 0.0:
                    raise ContractViolation(
                        "full_run_max_seconds budget exhausted before FinalExecutor dispatch"
                    )
                final_output = self._final_executor.execute(
                    golden_trajectory,
                    final_node.snapshot,
                    temperature=self._executor_temperature,
                    timeout=max(0.0, rem_exec),
                )
            else:
                final_output = self._final_executor.execute(
                    golden_trajectory,
                    final_node.snapshot,
                    temperature=self._executor_temperature,
                )
            if not isinstance(final_output, str) or not final_output.strip():
                raise ContractViolation(
                    "FinalExecutor.execute() must return a non-empty string"
                )
            if executor_supports_timeout and run_deadline - self._read_clock() <= 0.0:
                raise ContractViolation(
                    "full_run_max_seconds budget exhausted before FinalExecutor completion"
                )

        trajectory_outcome: Optional[TrajectoryWriteOutcome] = None
        if self._trajectory_store is not None:
            trajectory_outcome = self._trajectory_store.save_from_tree(
                tree,
                golden_trajectory=golden_trajectory,
                rel_path=rel_trajectory_path,
            )

        calls_after_rollback = (
            call_counter.system1_calls_after_rollback
            if call_counter is not None
            else 0
        )
        search_tree_snapshot = tree.export_search_tree(
            schema_dir=self._schema_dir
        )

        with rollback_lock:
            final_effective_mode = effective_mode
            final_rollback_triggered = rollback_triggered
            final_rollback_reason = rollback_reason

        return EngineResult(
            stop_reason=stop_reason,
            viable=viable,
            final_output=final_output,
            golden_trajectory=golden_trajectory,
            iterations=tree.iteration,
            system1_calls_after_rollback=calls_after_rollback,
            trajectory_outcome=trajectory_outcome,
            effective_mode=final_effective_mode,
            rollback_triggered=final_rollback_triggered,
            rollback_reason=final_rollback_reason,
            search_tree_snapshot=search_tree_snapshot,
        )
