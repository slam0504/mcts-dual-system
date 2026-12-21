from __future__ import annotations

import concurrent.futures
import gc
import inspect
import math
import threading
import time
from dataclasses import dataclass
from typing import (
    Any,
    Callable,
    Dict,
    List,
    Mapping,
    Optional,
    Sequence,
    Set,
    Tuple,
)

from mcts_engine.adapter import System1Adapter
from mcts_engine.config import (
    MAX_FULL_RUN_SECONDS,
    MAX_PER_ROUND_MS,
    EngineConfig,
)
from mcts_engine.errors import (
    ConfigError,
    ContractViolation,
    System1Unavailable,
)
from mcts_engine.heuristics import (
    FALLBACK_HEURISTIC_RULES,
    FALLBACK_LOCAL_LIGHTWEIGHT,
    HEURISTIC_STEP_CHAR_WINDOW,
    HeuristicRules,
    LocalEvaluatorProtocol,
    _goal_token_counts,
    _normalize_fallback_choice,
    _normalize_fallback_noul,
    _normalize_fallback_score,
    _require_state_snapshot,
    _validate_candidates_and_top_k,
    _validate_thresholds,
    resolve_fallback_evaluator,
)
from mcts_engine.models import (
    Candidate,
    ChoiceResult,
    NoulResult,
    ScoreResult,
    StateSnapshot,
)

_PRE_RELEASED_EVENT = threading.Event()
_PRE_RELEASED_EVENT.set()

_RECOVERABLE_REMOTE_ERRORS = (
    System1Unavailable,
    ContractViolation,
    TimeoutError,
    OSError,
)


@dataclass(frozen=True)
class ChildNodeEvaluation:
    """Immutable per-child evaluation record produced by ParallelEvaluator."""

    action_id: str
    snapshot: StateSnapshot
    noul_result: NoulResult
    score_result: Optional[ScoreResult]
    normalized_value: float
    is_terminal: bool
    terminal_reason: Optional[str]
    degraded: bool


@dataclass(frozen=True)
class RoundEvaluation:
    """Immutable summary of a three-stage MCTS expansion evaluation round."""

    choice_result: ChoiceResult
    retained_evaluations: Tuple[ChildNodeEvaluation, ...]
    pruned_action_ids: Tuple[str, ...]
    timed_out: bool
    degraded: bool
    dispatched_system1_calls: int
    elapsed_ms: float
    reserve_s: float
    eval_deadline: float
    round_deadline: float


class RoundGate:
    """Thread-safe atomic check-and-dispatch fence for a single evaluation round."""

    def __init__(
        self,
        *,
        is_rolled_back: Optional[Callable[[], bool]] = None,
    ) -> None:
        if is_rolled_back is not None and not callable(is_rolled_back):
            raise ContractViolation("is_rolled_back must be callable or None")
        self._lock = threading.Lock()
        self.round_cancelled = threading.Event()
        self._rolled_back = False
        self._externally_cancelled = False
        self._timeout_closed = False
        self._rollback_checks: List[Callable[[], bool]] = []
        if is_rolled_back is not None:
            self._rollback_checks.append(is_rolled_back)
        self._dispatched_count = 0
        self._blocked_count = 0

    def _poll_rollback_locked(self) -> bool:
        if self._rolled_back:
            return True
        for check in self._rollback_checks:
            try:
                rolled = bool(check())
            except Exception:
                rolled = True
            if rolled:
                self._rolled_back = True
                self.round_cancelled.set()
                return True
        return False

    def bind_rollback_check(
        self,
        callback: Optional[Callable[[], bool]],
    ) -> None:
        """Thread-safely bind an external rollback predicate to this gate."""
        if callback is None:
            return
        if not callable(callback):
            raise ContractViolation("callback must be callable or None")
        with self._lock:
            for existing in self._rollback_checks:
                if existing is callback:
                    return
                try:
                    if bool(existing == callback):
                        return
                except Exception:
                    pass
            self._rollback_checks.append(callback)

    @property
    def dispatched_count(self) -> int:
        """Number of remote System 1 calls permitted through this gate."""
        with self._lock:
            return self._dispatched_count

    @property
    def blocked_count(self) -> int:
        """Number of late or rolled-back worker dispatch attempts blocked by this gate."""
        with self._lock:
            return self._blocked_count

    @property
    def is_rolled_back(self) -> bool:
        """Return True if rollback has been triggered directly or via bound callbacks."""
        with self._lock:
            return self._poll_rollback_locked()

    @property
    def is_closed(self) -> bool:
        """Return True if the gate is closed due to cancellation, rollback, or timeout."""
        with self._lock:
            if self._poll_rollback_locked():
                return True
            return (
                self._externally_cancelled
                or self._timeout_closed
                or self.round_cancelled.is_set()
            )

    @property
    def is_aborted(self) -> bool:
        """Return True only when externally cancelled or rolled back (False on timeout closure)."""
        with self._lock:
            if self._poll_rollback_locked():
                return True
            if self._externally_cancelled:
                return True
            if self.round_cancelled.is_set() and not self._timeout_closed:
                return True
            return False

    def cancel(self) -> None:
        """Atomically mark the current round as externally cancelled."""
        with self._lock:
            self._externally_cancelled = True
            self.round_cancelled.set()

    def close_for_timeout(self) -> None:
        """Atomically close further dispatches due to stage timeout or exhausted budget."""
        with self._lock:
            self._timeout_closed = True
            self.round_cancelled.set()

    def trigger_rollback(self) -> None:
        """Atomically mark rollback active and cancel further dispatches in this round."""
        with self._lock:
            self._rolled_back = True
            self.round_cancelled.set()

    def try_acquire(self, *, remaining_budget: Optional[float] = None) -> bool:
        """Atomically check cancellation/rollback/budget state and increment dispatch count if allowed."""
        if remaining_budget is not None:
            if isinstance(remaining_budget, bool) or not isinstance(
                remaining_budget, (int, float)
            ):
                raise ContractViolation(
                    "remaining_budget must be a finite number or None"
                )
            if math.isnan(float(remaining_budget)):
                raise ContractViolation("remaining_budget must not be NaN")

        with self._lock:
            self._poll_rollback_locked()
            if (
                self._rolled_back
                or self._externally_cancelled
                or self._timeout_closed
                or self.round_cancelled.is_set()
            ):
                self._blocked_count += 1
                return False
            if remaining_budget is not None and float(remaining_budget) <= 0.0:
                self._blocked_count += 1
                return False
            self._dispatched_count += 1
            return True


@dataclass(frozen=True)
class _WorkerOutcome:
    """Internal worker completion envelope carrying value and deadline classification."""

    value: Any
    finished_at: float
    overtime: bool


def _finalize_worker_outcome(
    value: Any,
    *,
    finished_at: float,
    eval_deadline: float,
    gate: RoundGate,
) -> _WorkerOutcome:
    if gate.is_closed:
        return _WorkerOutcome(value=None, finished_at=finished_at, overtime=False)
    if finished_at > eval_deadline:
        return _WorkerOutcome(value=None, finished_at=finished_at, overtime=True)
    return _WorkerOutcome(value=value, finished_at=finished_at, overtime=False)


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


def _supports_noul_threshold_kwargs(fn: Any) -> bool:
    try:
        sig = inspect.signature(fn)
    except (ValueError, TypeError):
        return False
    has_var_kw = False
    found: Set[str] = set()
    for param in sig.parameters.values():
        if param.kind == inspect.Parameter.VAR_KEYWORD:
            has_var_kw = True
        elif param.name in (
            "viability_fail_threshold",
            "goal_reached_threshold",
        ) and param.kind in (
            inspect.Parameter.KEYWORD_ONLY,
            inspect.Parameter.POSITIONAL_OR_KEYWORD,
        ):
            found.add(param.name)
    return has_var_kw or len(found) == 2


def _choice_worker(
    adapter: Any,
    takes_timeout: bool,
    snapshot: StateSnapshot,
    candidates: Tuple[Candidate, ...],
    top_k: int,
    gate: RoundGate,
    eval_deadline: float,
    clock: Callable[[], float],
    pre_acquire_hook: Optional[Callable[[str, str], None]],
    stage_released: threading.Event,
    submit_thread: threading.Thread,
) -> _WorkerOutcome:
    """Isolated pure worker for Stage 1 Choice holding zero shared mutable state."""
    if threading.current_thread() is not submit_thread:
        stage_released.wait(timeout=2.0)
    if pre_acquire_hook is not None:
        pre_acquire_hook("choice", snapshot.node_id)
    now_before = float(clock())
    rem = eval_deadline - now_before
    if not gate.try_acquire(remaining_budget=rem):
        return _WorkerOutcome(
            value=None,
            finished_at=now_before,
            overtime=(not gate.is_aborted),
        )
    if takes_timeout:
        res = adapter.choice(snapshot, candidates, top_k, timeout=rem)
    else:
        res = adapter.choice(snapshot, candidates, top_k)
    finished_at = float(clock())
    return _finalize_worker_outcome(
        res,
        finished_at=finished_at,
        eval_deadline=eval_deadline,
        gate=gate,
    )


def _noul_worker(
    adapter: Any,
    takes_timeout: bool,
    takes_thresholds: bool,
    thresholds: Optional[Tuple[float, float]],
    action_id: str,
    snapshot: StateSnapshot,
    gate: RoundGate,
    eval_deadline: float,
    clock: Callable[[], float],
    pre_acquire_hook: Optional[Callable[[str, str], None]],
    stage_released: threading.Event,
    submit_thread: threading.Thread,
) -> _WorkerOutcome:
    """Isolated pure worker for Stage 2 Noul holding zero shared mutable state."""
    if threading.current_thread() is not submit_thread:
        stage_released.wait(timeout=2.0)
    if pre_acquire_hook is not None:
        pre_acquire_hook("noul", action_id)
    now_before = float(clock())
    rem = eval_deadline - now_before
    if not gate.try_acquire(remaining_budget=rem):
        return _WorkerOutcome(
            value=None,
            finished_at=now_before,
            overtime=(not gate.is_aborted),
        )
    if takes_thresholds and thresholds is not None:
        v_fail, g_reach = thresholds
        if takes_timeout:
            res = adapter.noul(
                snapshot,
                viability_fail_threshold=v_fail,
                goal_reached_threshold=g_reach,
                timeout=rem,
            )
        else:
            res = adapter.noul(
                snapshot,
                viability_fail_threshold=v_fail,
                goal_reached_threshold=g_reach,
            )
    elif takes_timeout:
        res = adapter.noul(snapshot, timeout=rem)
    else:
        res = adapter.noul(snapshot)
    finished_at = float(clock())
    return _finalize_worker_outcome(
        res,
        finished_at=finished_at,
        eval_deadline=eval_deadline,
        gate=gate,
    )


def _score_worker(
    adapter: Any,
    takes_timeout: bool,
    action_id: str,
    snapshot: StateSnapshot,
    gate: RoundGate,
    eval_deadline: float,
    clock: Callable[[], float],
    pre_acquire_hook: Optional[Callable[[str, str], None]],
    stage_released: threading.Event,
    submit_thread: threading.Thread,
) -> _WorkerOutcome:
    """Isolated pure worker for Stage 3 Score holding zero shared mutable state."""
    if threading.current_thread() is not submit_thread:
        stage_released.wait(timeout=2.0)
    if pre_acquire_hook is not None:
        pre_acquire_hook("score", action_id)
    now_before = float(clock())
    rem = eval_deadline - now_before
    if not gate.try_acquire(remaining_budget=rem):
        return _WorkerOutcome(
            value=None,
            finished_at=now_before,
            overtime=(not gate.is_aborted),
        )
    if takes_timeout:
        res = adapter.score(snapshot, timeout=rem)
    else:
        res = adapter.score(snapshot)
    finished_at = float(clock())
    return _finalize_worker_outcome(
        res,
        finished_at=finished_at,
        eval_deadline=eval_deadline,
        gate=gate,
    )


def _validate_remote_choice_result(
    result: Any,
    cand_tuple: Tuple[Candidate, ...],
    top_k: int,
) -> ChoiceResult:
    if not isinstance(result, ChoiceResult):
        raise ContractViolation("Adapter choice must return ChoiceResult")
    expected_ids = {c.action_id for c in cand_tuple}
    if (
        not isinstance(result.probabilities, Mapping)
        or set(result.probabilities.keys()) != expected_ids
    ):
        raise ContractViolation("ChoiceResult.probabilities mismatch candidates")
    clean_probs: Dict[str, float] = {}
    for cid, prob in result.probabilities.items():
        if (
            isinstance(prob, bool)
            or not isinstance(prob, (int, float))
            or not math.isfinite(float(prob))
            or float(prob) < 0.0
            or float(prob) > 1.0
        ):
            raise ContractViolation(f"Invalid probability for {cid!r}: {prob!r}")
        clean_probs[cid] = float(prob)
    keep = min(len(cand_tuple), top_k)
    if (
        isinstance(result.ranked_top_k, (str, bytes, bytearray))
        or not isinstance(result.ranked_top_k, Sequence)
        or len(result.ranked_top_k) != keep
    ):
        raise ContractViolation("ChoiceResult.ranked_top_k invalid length")
    seen: Set[str] = set()
    ranked_ids: List[str] = []
    for cid in result.ranked_top_k:
        if not isinstance(cid, str) or cid not in expected_ids or cid in seen:
            raise ContractViolation("ChoiceResult.ranked_top_k contains invalid action_id")
        seen.add(cid)
        ranked_ids.append(cid)
    ranked_tuple = tuple(ranked_ids)
    if not isinstance(result.selected_choice, str) or result.selected_choice != ranked_tuple[0]:
        raise ContractViolation("ChoiceResult.selected_choice must match ranked_top_k[0]")
    index_map = {c.action_id: idx for idx, c in enumerate(cand_tuple)}
    expected_ranked = tuple(
        sorted(
            (c.action_id for c in cand_tuple),
            key=lambda cid: (-clean_probs[cid], index_map[cid]),
        )[:keep]
    )
    if ranked_tuple != expected_ranked:
        raise ContractViolation(
            "ChoiceResult.ranked_top_k violates descending probability or candidate-index tie-breaking"
        )
    return result


def _validate_remote_noul_result(
    result: Any,
    *,
    expected_thresholds: Optional[Tuple[float, float]] = None,
) -> NoulResult:
    if not isinstance(result, NoulResult):
        raise ContractViolation("Adapter noul must return NoulResult")
    if result.outcome not in ("constraint_violated", "goal_reached", "continue"):
        raise ContractViolation(f"Invalid NoulResult.outcome: {result.outcome!r}")
    for val in (result.viability_probability, result.goal_probability):
        if (
            isinstance(val, bool)
            or not isinstance(val, (int, float))
            or not math.isfinite(float(val))
            or float(val) < 0.0
            or float(val) > 1.0
        ):
            raise ContractViolation("NoulResult probability out of [0.0, 1.0]")
    if not isinstance(result.early_stop, bool):
        raise ContractViolation("NoulResult.early_stop must be a bool")
    if not isinstance(result.applied_thresholds, Mapping) or (
        "viability_fail_threshold" not in result.applied_thresholds
        or "goal_reached_threshold" not in result.applied_thresholds
    ):
        raise ContractViolation(
            "NoulResult.applied_thresholds missing required threshold keys"
        )
    v_fail, g_reach = _validate_thresholds(
        result.applied_thresholds["viability_fail_threshold"],
        result.applied_thresholds["goal_reached_threshold"],
    )
    v_prob = float(result.viability_probability)
    g_prob = float(result.goal_probability)
    if v_prob <= v_fail:
        expected_outcome = "constraint_violated"
    elif g_prob >= g_reach:
        expected_outcome = "goal_reached"
    else:
        expected_outcome = "continue"
    expected_early = expected_outcome != "continue"
    if result.outcome != expected_outcome or result.early_stop != expected_early:
        raise ContractViolation(
            "NoulResult outcome or early_stop inconsistent with applied_thresholds"
        )
    if expected_thresholds is not None:
        cfg_v_fail, cfg_g_reach = _validate_thresholds(
            expected_thresholds[0], expected_thresholds[1]
        )
        if v_prob <= cfg_v_fail:
            cfg_outcome = "constraint_violated"
        elif g_prob >= cfg_g_reach:
            cfg_outcome = "goal_reached"
        else:
            cfg_outcome = "continue"
        cfg_early = cfg_outcome != "continue"
        if result.outcome != cfg_outcome or result.early_stop != cfg_early:
            raise ContractViolation(
                "NoulResult outcome or early_stop disagrees with configured engine early_stopping thresholds"
            )
    return result


def _validate_remote_score_result(result: Any) -> ScoreResult:
    if not isinstance(result, ScoreResult):
        raise ContractViolation("Adapter score must return ScoreResult")
    if (
        isinstance(result.score, bool)
        or not isinstance(result.score, (int, float))
        or not math.isfinite(float(result.score))
        or float(result.score) < 1.0
        or float(result.score) > 10.0
    ):
        raise ContractViolation(
            f"ScoreResult.score must be finite within [1.0, 10.0], got {result.score!r}"
        )
    expected_norm = (float(result.score) - 1.0) / 9.0
    if (
        isinstance(result.normalized_value, bool)
        or not isinstance(result.normalized_value, (int, float))
        or not math.isfinite(float(result.normalized_value))
        or abs(float(result.normalized_value) - expected_norm) > 1e-6
    ):
        raise ContractViolation("ScoreResult.normalized_value out of contract")
    return result


def _default_child_snapshot(
    parent_snapshot: StateSnapshot,
    candidate: Candidate,
) -> StateSnapshot:
    step_text = (
        f"{candidate.action_id}: {candidate.description}"
        if candidate.description
        else candidate.action_id
    )
    parent_hist = (
        parent_snapshot.history
        if isinstance(parent_snapshot.history, tuple)
        else tuple(parent_snapshot.history)
    )
    return StateSnapshot(
        goal=parent_snapshot.goal,
        history=parent_hist + (step_text,),
        domain_rules=parent_snapshot.domain_rules,
        constraints=parent_snapshot.constraints,
        retrieved_data=parent_snapshot.retrieved_data,
        node_id=f"{parent_snapshot.node_id}/{candidate.action_id}",
        depth=parent_snapshot.depth + 1,
    )


def _validate_adapter(adapter: Any) -> Optional[System1Adapter]:
    if adapter is None:
        return None
    if not (
        callable(getattr(adapter, "choice", None))
        and callable(getattr(adapter, "noul", None))
        and callable(getattr(adapter, "score", None))
    ):
        raise ContractViolation(
            "adapter must expose callable choice, noul, and score methods or be None"
        )
    return adapter


def _validate_per_round_ms(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ConfigError("per_round_ms must be an integer")
    if value < 1 or value > MAX_PER_ROUND_MS:
        raise ConfigError(
            f"per_round_ms must be in [1, {MAX_PER_ROUND_MS}], got {value}"
        )
    return value


def _validate_full_run_max_seconds(value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ConfigError("full_run_max_seconds must be a finite number")
    fv = float(value)
    if not math.isfinite(fv) or fv <= 0.0 or fv > MAX_FULL_RUN_SECONDS:
        raise ConfigError(
            f"full_run_max_seconds must be in (0, {MAX_FULL_RUN_SECONDS}], got {value!r}"
        )
    return fv


def _validate_max_workers(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ConfigError("max_workers must be an integer >= 1")
    return value


class ParallelEvaluator:
    """Three-stage parallel System 1 evaluator with per-round budget reserve and fallback."""

    def __init__(
        self,
        adapter: Optional[System1Adapter] = None,
        *,
        per_round_ms: int = 2000,
        full_run_max_seconds: float = 60.0,
        fallback_strategy: str = FALLBACK_HEURISTIC_RULES,
        heuristic_rules: Optional[HeuristicRules] = None,
        local_evaluator: Optional[LocalEvaluatorProtocol] = None,
        early_stopping_thresholds: Optional[Tuple[float, float]] = None,
        max_workers: int = 4,
        clock: Callable[[], float] = time.monotonic,
        is_rolled_back: Optional[Callable[[], bool]] = None,
        executor_factory: Optional[Callable[[int], concurrent.futures.Executor]] = None,
        pre_acquire_hook: Optional[Callable[[str, str], None]] = None,
    ) -> None:
        self._adapter = _validate_adapter(adapter)
        self._is_builtin_adapter = type(self._adapter) is System1Adapter
        if self._adapter is not None:
            self._choice_takes_timeout = _supports_timeout_kwarg(self._adapter.choice)
            self._noul_takes_timeout = _supports_timeout_kwarg(self._adapter.noul)
            self._noul_takes_thresholds = (
                self._is_builtin_adapter
                or _supports_noul_threshold_kwargs(self._adapter.noul)
            )
            self._score_takes_timeout = _supports_timeout_kwarg(self._adapter.score)
        else:
            self._choice_takes_timeout = False
            self._noul_takes_timeout = False
            self._noul_takes_thresholds = False
            self._score_takes_timeout = False
        self._per_round_ms = _validate_per_round_ms(per_round_ms)
        self._full_run_max_seconds = _validate_full_run_max_seconds(
            full_run_max_seconds
        )
        self._max_workers = _validate_max_workers(max_workers)

        rules_thresholds: Optional[Tuple[float, float]] = None
        if heuristic_rules is not None:
            if not isinstance(heuristic_rules, HeuristicRules):
                raise ContractViolation(
                    "heuristic_rules must be a HeuristicRules instance or None"
                )
            try:
                raw_rule_v = heuristic_rules.viability_fail_threshold
                raw_rule_g = heuristic_rules.goal_reached_threshold
            except Exception as exc:
                raise ContractViolation(
                    "heuristic_rules must expose valid early_stopping thresholds"
                ) from exc
            rules_thresholds = _validate_thresholds(raw_rule_v, raw_rule_g)

        if early_stopping_thresholds is not None:
            if (
                isinstance(early_stopping_thresholds, (str, bytes, bytearray))
                or not isinstance(early_stopping_thresholds, Sequence)
                or len(early_stopping_thresholds) != 2
            ):
                raise ContractViolation(
                    "early_stopping_thresholds must be a 2-item sequence of thresholds"
                )
            self._early_stopping_thresholds: Optional[Tuple[float, float]] = (
                _validate_thresholds(
                    early_stopping_thresholds[0],
                    early_stopping_thresholds[1],
                )
            )
        elif isinstance(self._adapter, System1Adapter):
            try:
                raw_ad_v = self._adapter._viability_fail_threshold
                raw_ad_g = self._adapter._goal_reached_threshold
            except AttributeError as exc:
                raise ContractViolation(
                    "System1Adapter instance missing initialized early_stopping thresholds"
                ) from exc
            self._early_stopping_thresholds = _validate_thresholds(
                raw_ad_v,
                raw_ad_g,
            )
        elif rules_thresholds is not None:
            self._early_stopping_thresholds = rules_thresholds
        else:
            self._early_stopping_thresholds = None

        if not callable(clock):
            raise ContractViolation("clock must be callable")
        if is_rolled_back is not None and not callable(is_rolled_back):
            raise ContractViolation("is_rolled_back must be callable or None")
        if executor_factory is not None and not callable(executor_factory):
            raise ContractViolation("executor_factory must be callable or None")
        if pre_acquire_hook is not None and not callable(pre_acquire_hook):
            raise ContractViolation("pre_acquire_hook must be callable or None")

        self._clock = clock
        self._is_rolled_back = is_rolled_back
        self._executor_factory = executor_factory
        self._pre_acquire_hook = pre_acquire_hook
        if heuristic_rules is None:
            if self._early_stopping_thresholds is not None:
                self._heuristic_rules = HeuristicRules(
                    viability_fail_threshold=self._early_stopping_thresholds[0],
                    goal_reached_threshold=self._early_stopping_thresholds[1],
                )
            else:
                self._heuristic_rules = HeuristicRules()
        else:
            assert rules_thresholds is not None
            if (
                self._early_stopping_thresholds is not None
                and rules_thresholds != self._early_stopping_thresholds
            ):
                if type(heuristic_rules) is HeuristicRules:
                    self._heuristic_rules = HeuristicRules(
                        viability_fail_threshold=self._early_stopping_thresholds[0],
                        goal_reached_threshold=self._early_stopping_thresholds[1],
                    )
                else:
                    raise ContractViolation(
                        "custom HeuristicRules subclass thresholds must match engine early_stopping_thresholds"
                    )
            else:
                self._heuristic_rules = heuristic_rules
        self._is_builtin_heuristic_rules = (
            type(self._heuristic_rules) is HeuristicRules
        )
        self._fallback_strategy = fallback_strategy
        self._fallback = resolve_fallback_evaluator(
            fallback_strategy,
            local_evaluator=local_evaluator,
            heuristic_rules=self._heuristic_rules,
        )

    @classmethod
    def from_config(
        cls,
        adapter: Optional[System1Adapter],
        config: EngineConfig,
        **kwargs: Any,
    ) -> ParallelEvaluator:
        """Build a ParallelEvaluator configured from a validated EngineConfig."""
        if not isinstance(config, EngineConfig):
            raise ContractViolation("config must be an EngineConfig instance")
        opts = dict(kwargs)
        rules = opts.pop("heuristic_rules", None)
        if rules is None:
            rules = HeuristicRules.from_config(config)
        raw_thresholds = opts.pop("early_stopping_thresholds", None)
        early_stopping_thresholds = (
            (
                config.early_stopping.viability_fail_threshold,
                config.early_stopping.goal_reached_threshold,
            )
            if raw_thresholds is None
            else raw_thresholds
        )
        per_round_ms = opts.pop("per_round_ms", config.latency_budget.per_round_ms)
        full_run_max_seconds = opts.pop(
            "full_run_max_seconds",
            config.latency_budget.full_run_max_seconds,
        )
        fallback_strategy = opts.pop("fallback_strategy", config.fallback.strategy)
        return cls(
            adapter,
            per_round_ms=per_round_ms,
            full_run_max_seconds=full_run_max_seconds,
            fallback_strategy=fallback_strategy,
            heuristic_rules=rules,
            early_stopping_thresholds=early_stopping_thresholds,
            **opts,
        )

    def _sync_rollback_to_gate(self, gate: RoundGate) -> bool:
        return gate.is_rolled_back

    def _invoke_heuristic_choice(
        self,
        valid_state: StateSnapshot,
        cand_tuple: Tuple[Candidate, ...],
        valid_k: int,
    ) -> ChoiceResult:
        if self._is_builtin_heuristic_rules:
            return self._heuristic_rules._choice_fast(
                valid_state, cand_tuple, valid_k
            )
        return _normalize_fallback_choice(
            self._heuristic_rules.choice(valid_state, cand_tuple, valid_k),
            cand_tuple,
            valid_k,
        )

    def _invoke_heuristic_noul(
        self,
        valid_state: StateSnapshot,
    ) -> NoulResult:
        if self._is_builtin_heuristic_rules:
            return self._heuristic_rules._noul_fast(valid_state)
        return _normalize_fallback_noul(
            self._heuristic_rules.noul(valid_state),
            expected_thresholds=self._early_stopping_thresholds,
        )

    def _invoke_heuristic_score(
        self,
        valid_state: StateSnapshot,
    ) -> ScoreResult:
        if self._is_builtin_heuristic_rules:
            return self._heuristic_rules._score_fast(valid_state)
        return _normalize_fallback_score(
            self._heuristic_rules.score(valid_state)
        )

    def _create_executor(self, worker_count: int) -> concurrent.futures.Executor:
        if self._executor_factory is not None:
            return self._executor_factory(worker_count)
        return concurrent.futures.ThreadPoolExecutor(max_workers=worker_count)

    def _wait_futures_bounded(
        self,
        futures: Sequence[concurrent.futures.Future[Any]],
        wait_budget: float,
        *,
        return_when: str = concurrent.futures.ALL_COMPLETED,
    ) -> Tuple[
        Set[concurrent.futures.Future[Any]],
        Set[concurrent.futures.Future[Any]],
    ]:
        if wait_budget <= 0.0:
            return concurrent.futures.wait(
                futures, timeout=0.0, return_when=return_when
            )
        wall_deadline = time.monotonic() + wait_budget
        pending: List[concurrent.futures.Future[Any]] = list(futures)
        done_all: Set[concurrent.futures.Future[Any]] = set()
        while pending:
            rem = wall_deadline - time.monotonic()
            if rem <= 0.0005:
                done_now, not_done_now = concurrent.futures.wait(
                    pending, timeout=0.0, return_when=return_when
                )
                done_all.update(done_now)
                return done_all, not_done_now
            if self._per_round_ms <= 50:
                step = min(rem * 0.4, 0.00045)
            elif rem > 0.004:
                step = min(
                    0.004,
                    (rem - 0.008) if rem > 0.020 else (rem - 0.003),
                )
            else:
                step = min(rem * 0.35, 0.0005)
            done_now, not_done_now = concurrent.futures.wait(
                pending, timeout=step, return_when=return_when
            )
            done_all.update(done_now)
            if not not_done_now or (
                return_when == concurrent.futures.FIRST_COMPLETED and done_all
            ):
                return done_all, not_done_now
            pending = list(not_done_now)
        return done_all, set()

    def _run_bounded_backup(
        self,
        *,
        invoke_fallback: Callable[[], Any],
        invoke_heuristic: Callable[[], Any],
        timed_out: bool,
        eval_deadline: float,
        wait_deadline: float,
        gate: RoundGate,
        on_timeout: Callable[[], None],
    ) -> Tuple[Any, bool]:
        rem_eval = eval_deadline - float(self._clock())
        if rem_eval <= 0.0 and not gate.is_aborted:
            timed_out = True
            on_timeout()
        if (
            self._fallback_strategy != FALLBACK_LOCAL_LIGHTWEIGHT
            or timed_out
            or rem_eval <= 0.0
        ):
            return invoke_heuristic(), timed_out

        local_exec = concurrent.futures.ThreadPoolExecutor(max_workers=1)
        local_shut_down = False
        local_released = threading.Event()
        submit_thread = threading.current_thread()

        def _local_worker() -> Any:
            if threading.current_thread() is not submit_thread:
                local_released.wait(timeout=2.0)
            return invoke_fallback()

        try:
            try:
                loc_fut = local_exec.submit(_local_worker)
                now_loc_sub = float(self._clock())
                rem_after_submit = eval_deadline - now_loc_sub
                wait_loc = max(0.0, wait_deadline - now_loc_sub)
                if rem_after_submit <= 0.0 and not loc_fut.done():
                    if not gate.is_aborted:
                        timed_out = True
                        on_timeout()
                    else:
                        gate.close_for_timeout()
                    local_exec.shutdown(wait=False, cancel_futures=True)
                    local_shut_down = True
                    return invoke_heuristic(), timed_out
            finally:
                local_released.set()

            done_loc, not_done_loc = self._wait_futures_bounded(
                (loc_fut,),
                wait_loc,
            )
            if not_done_loc:
                if not gate.is_aborted:
                    timed_out = True
                    on_timeout()
                local_exec.shutdown(wait=False, cancel_futures=True)
                local_shut_down = True
                return invoke_heuristic(), timed_out

            try:
                loc_res = loc_fut.result()
            except Exception:
                finished_err = float(self._clock())
                if not gate.is_aborted and finished_err > eval_deadline:
                    timed_out = True
                    on_timeout()
                    local_exec.shutdown(wait=False, cancel_futures=True)
                else:
                    local_exec.shutdown(wait=True)
                local_shut_down = True
                return invoke_heuristic(), timed_out

            finished_loc = float(self._clock())
            if gate.is_aborted:
                local_exec.shutdown(wait=True)
                local_shut_down = True
                return invoke_heuristic(), timed_out
            if finished_loc > eval_deadline:
                timed_out = True
                on_timeout()
                local_exec.shutdown(wait=False, cancel_futures=True)
                local_shut_down = True
                return invoke_heuristic(), timed_out

            local_exec.shutdown(wait=True)
            local_shut_down = True
            return loc_res, timed_out
        finally:
            if not local_shut_down:
                local_exec.shutdown(wait=False, cancel_futures=True)

    def evaluate_round(
        self,
        parent_snapshot: StateSnapshot,
        candidates: Sequence[Candidate],
        top_k: int,
        *,
        child_snapshots: Optional[Mapping[str, StateSnapshot]] = None,
        build_child_snapshot: Optional[
            Callable[[StateSnapshot, Candidate], StateSnapshot]
        ] = None,
        run_deadline: Optional[float] = None,
        round_gate: Optional[RoundGate] = None,
    ) -> RoundEvaluation:
        """Execute Choice -> parallel Noul -> surviving parallel Score under per-round budget."""
        executor: Optional[concurrent.futures.Executor] = None
        executor_shut_down = False
        timed_out = False
        gc_paused = False
        if (
            self._per_round_ms <= 100
            and self._clock is time.monotonic
            and gc.isenabled()
        ):
            gc.disable()
            gc_paused = True

        try:
            valid_parent = _require_state_snapshot(parent_snapshot)
            cand_tuple, valid_k = _validate_candidates_and_top_k(candidates, top_k)

            if child_snapshots is not None:
                if not isinstance(child_snapshots, Mapping):
                    raise ContractViolation("child_snapshots must be a Mapping or None")
                for key, snap in child_snapshots.items():
                    if not isinstance(key, str):
                        raise ContractViolation("child_snapshots keys must be strings")
                    _require_state_snapshot(snap)
            if build_child_snapshot is not None and not callable(build_child_snapshot):
                raise ContractViolation("build_child_snapshot must be callable or None")
            if run_deadline is not None:
                if (
                    isinstance(run_deadline, bool)
                    or not isinstance(run_deadline, (int, float))
                    or not math.isfinite(float(run_deadline))
                ):
                    raise ContractViolation("run_deadline must be a finite number or None")
            if round_gate is not None and not isinstance(round_gate, RoundGate):
                raise ContractViolation("round_gate must be a RoundGate instance or None")

            start_s = float(self._clock())
            per_round_s = self._per_round_ms / 1000.0
            eff_run_deadline = (
                start_s + self._full_run_max_seconds
                if run_deadline is None
                else float(run_deadline)
            )
            round_deadline = min(eff_run_deadline, start_s + per_round_s)
            reserve_s = min(0.2, 0.2 * per_round_s)
            eval_deadline = round_deadline - reserve_s
            expected_nodes = min(len(cand_tuple), valid_k)
            cand_chars = 0
            window_chars_int = 0
            cand_by_id: Dict[str, Candidate] = {}
            for c in cand_tuple:
                aid_len = len(c.action_id)
                desc_len = len(c.description)
                cand_chars += aid_len + desc_len
                window_chars_int += aid_len + (
                    desc_len
                    if desc_len <= HEURISTIC_STEP_CHAR_WINDOW
                    else HEURISTIC_STEP_CHAR_WINDOW
                )
                cand_by_id[c.action_id] = c
            parent_hist_chars = sum(len(h) for h in valid_parent.history)
            est_chars = float(cand_chars) + float(expected_nodes * parent_hist_chars)
            window_chars = float(window_chars_int)
            goal_tok_count, goal_cjk_count = _goal_token_counts(valid_parent.goal)
            extra_goal_tokens = max(0, goal_tok_count - 8)
            goal_scan_cost_s = window_chars * (
                8.0e-11 * float(extra_goal_tokens)
                + 1.4e-10 * float(goal_cjk_count)
            )
            sync_cap_ratio = (
                0.84
                if (
                    window_chars >= 100000.0
                    or est_chars >= 200000.0
                    or goal_tok_count > 16
                    or goal_cjk_count > 8
                )
                else 0.75
            )
            base_sync_s = (
                0.0065
                if (per_round_s <= 0.030 and expected_nodes >= 16)
                else 0.0031
            )
            sync_finish_s = min(
                sync_cap_ratio * per_round_s,
                base_sync_s
                + 0.000024 * float(expected_nodes)
                + 3.0e-8 * window_chars
                + 2.2e-8 * est_chars
                + goal_scan_cost_s,
            )
            min_sync_cap_ratio = (
                0.34
                if (per_round_s >= 0.018 and expected_nodes >= 32)
                else 0.80
            )
            min_sync_s = min(
                min_sync_cap_ratio * per_round_s,
                0.0012
                + 0.000014 * float(expected_nodes)
                + 3.5e-9 * est_chars
                + 0.25 * goal_scan_cost_s,
            )
            wait_deadline = min(eval_deadline, round_deadline - sync_finish_s)

            gate = (
                round_gate
                if round_gate is not None
                else RoundGate(is_rolled_back=self._is_rolled_back)
            )
            gate.bind_rollback_check(self._is_rolled_back)
            worker_pool_size = min(
                self._max_workers,
                max(1, expected_nodes),
            )

            round_degraded = False
            pending_s2_on_timeout: Optional[
                Set[concurrent.futures.Future[_WorkerOutcome]]
            ] = None

            def _mark_timed_out() -> None:
                nonlocal timed_out, executor_shut_down
                timed_out = True
                gate.close_for_timeout()
                if executor is not None and not executor_shut_down:
                    executor.shutdown(wait=False, cancel_futures=True)
                    executor_shut_down = True
            # ---------------- Stage 1: Choice (Dynamic Pruning) ----------------
            choice_result: Optional[ChoiceResult] = None
            rolled_stage1 = self._sync_rollback_to_gate(gate)
            if self._adapter is not None and not rolled_stage1 and not gate.is_closed:
                rem_stage1 = eval_deadline - float(self._clock())
                if rem_stage1 <= 0.0:
                    _mark_timed_out()
                else:
                    executor = self._create_executor(worker_pool_size)
                    s1_released = threading.Event()
                    s1_submit_thread = threading.current_thread()
                    try:
                        choice_fut = executor.submit(
                            _choice_worker,
                            self._adapter,
                            self._choice_takes_timeout,
                            valid_parent,
                            cand_tuple,
                            valid_k,
                            gate,
                            eval_deadline,
                            self._clock,
                            self._pre_acquire_hook,
                            s1_released,
                            s1_submit_thread,
                        )
                        now_s1_sub = float(self._clock())
                        rem_s1_after = eval_deadline - now_s1_sub
                        choice_wait_deadline = max(
                            wait_deadline,
                            min(
                                eval_deadline,
                                round_deadline - min_sync_s - 0.0006,
                            ),
                        )
                        wait_s1 = max(0.0, choice_wait_deadline - now_s1_sub)
                        if rem_s1_after <= 0.0 and not choice_fut.done():
                            gate.close_for_timeout()
                    finally:
                        s1_released.set()

                    done_s1, not_done_s1 = self._wait_futures_bounded(
                        (choice_fut,),
                        wait_s1,
                    )
                    self._sync_rollback_to_gate(gate)
                    aborted_s1 = gate.is_aborted
                    if not_done_s1:
                        _mark_timed_out()
                    elif choice_fut in done_s1:
                        try:
                            outcome_s1 = choice_fut.result()
                            self._sync_rollback_to_gate(gate)
                            if aborted_s1 or gate.is_aborted:
                                raw_choice = None
                            else:
                                if outcome_s1.overtime:
                                    _mark_timed_out()
                                raw_choice = outcome_s1.value
                            if raw_choice is not None:
                                choice_result = (
                                    raw_choice
                                    if self._is_builtin_adapter
                                    else _validate_remote_choice_result(
                                        raw_choice, cand_tuple, valid_k
                                    )
                                )
                        except _RECOVERABLE_REMOTE_ERRORS:
                            self._sync_rollback_to_gate(gate)
                            if not gate.is_aborted and (
                                eval_deadline - float(self._clock()) <= 0.0
                            ):
                                _mark_timed_out()
                            choice_result = None

            if choice_result is None:
                rem_c_backup = eval_deadline - float(self._clock())
                if not timed_out and not gate.is_aborted and rem_c_backup <= 0.0:
                    _mark_timed_out()
                if (
                    self._fallback_strategy == FALLBACK_HEURISTIC_RULES
                    or timed_out
                    or rem_c_backup <= 0.0
                ):
                    choice_result = self._invoke_heuristic_choice(
                        valid_parent, cand_tuple, valid_k
                    )
                else:
                    choice_result, timed_out = self._run_bounded_backup(
                        invoke_fallback=lambda: self._fallback.choice(
                            valid_parent, cand_tuple, valid_k
                        ),
                        invoke_heuristic=lambda: self._invoke_heuristic_choice(
                            valid_parent, cand_tuple, valid_k
                        ),
                        timed_out=timed_out,
                        eval_deadline=eval_deadline,
                        wait_deadline=wait_deadline,
                        gate=gate,
                        on_timeout=_mark_timed_out,
                    )
            if choice_result.source == "fallback":
                round_degraded = True

            if self._clock is time.monotonic and choice_result.source == "system1":
                choice_wall_s = max(0.0, float(self._clock()) - start_s)
                baseline_choice_s = 0.0012 + 0.000003 * float(len(cand_tuple))
                if choice_wall_s > baseline_choice_s:
                    load_scale = min(3.4, choice_wall_s / baseline_choice_s)
                    scaled_sync_s = min(
                        0.85 * per_round_s,
                        sync_finish_s * load_scale,
                    )
                    wait_deadline = min(
                        wait_deadline,
                        round_deadline - scaled_sync_s,
                    )

            retained_ids: Tuple[str, ...] = tuple(choice_result.ranked_top_k)
            retained_set: Set[str] = set(retained_ids)
            pruned_action_ids: Tuple[str, ...] = tuple(
                c.action_id for c in cand_tuple if c.action_id not in retained_set
            )

            used_default_child_snapshots = (
                child_snapshots is None and build_child_snapshot is None
            )
            retained_snapshots: List[Tuple[str, StateSnapshot]] = []

            def _build_one_retained(aid: str) -> Tuple[str, StateSnapshot]:
                cand_obj = cand_by_id[aid]
                if child_snapshots is not None and aid in child_snapshots:
                    return aid, child_snapshots[aid]
                if build_child_snapshot is not None:
                    return aid, _require_state_snapshot(
                        build_child_snapshot(valid_parent, cand_obj)
                    )
                return aid, _default_child_snapshot(valid_parent, cand_obj)

            total_retained = len(retained_ids)
            max_inflight_s2 = max(worker_pool_size * 2, 8)
            eager_snap_count = (
                min(total_retained, max_inflight_s2)
                if (
                    used_default_child_snapshots
                    and self._adapter is not None
                    and not timed_out
                )
                else total_retained
            )
            for idx_eager in range(eager_snap_count):
                retained_snapshots.append(
                    _build_one_retained(retained_ids[idx_eager])
                )

            # ---------------- Stage 2: Parallel Noul (Early Stopping) ----------------
            noul_results: List[Optional[NoulResult]] = [
                None for _ in range(total_retained)
            ]
            rolled_stage2 = self._sync_rollback_to_gate(gate)
            if (
                total_retained > 0
                and self._adapter is not None
                and not timed_out
                and not rolled_stage2
                and not gate.is_closed
            ):
                rem_stage2 = eval_deadline - float(self._clock())
                if rem_stage2 <= 0.0:
                    _mark_timed_out()
                else:
                    if executor is None:
                        executor = self._create_executor(worker_pool_size)
                    noul_futs: Dict[concurrent.futures.Future[_WorkerOutcome], int] = {}
                    dispatched_before_s2 = gate.dispatched_count
                    total_s2 = total_retained
                    tight_large_s2 = (
                        self._clock is time.monotonic
                        and self._pre_acquire_hook is None
                        and total_s2 >= 64
                        and (round_deadline - float(self._clock())) <= 0.022
                    )
                    initial_s2 = (
                        min(total_s2, 2)
                        if tight_large_s2
                        else min(total_s2, max_inflight_s2)
                    )
                    s2_released = threading.Event()
                    s2_submit_thread = threading.current_thread()
                    try:
                        for idx in range(initial_s2):
                            aid, child_snap = retained_snapshots[idx]
                            rel_ev_s2 = (
                                _PRE_RELEASED_EVENT
                                if (total_s2 > worker_pool_size and idx == 0)
                                else s2_released
                            )
                            fut = executor.submit(
                                _noul_worker,
                                self._adapter,
                                self._noul_takes_timeout,
                                self._noul_takes_thresholds,
                                self._early_stopping_thresholds,
                                aid,
                                child_snap,
                                gate,
                                eval_deadline,
                                self._clock,
                                self._pre_acquire_hook,
                                rel_ev_s2,
                                s2_submit_thread,
                            )
                            noul_futs[fut] = idx
                        now_s2_sub = float(self._clock())
                        rem_s2_after = eval_deadline - now_s2_sub
                        rem_round_s2 = round_deadline - now_s2_sub
                        wait_s2 = max(0.0, wait_deadline - now_s2_sub)
                        if (
                            wait_s2 < 0.0007
                            and self._clock is time.monotonic
                            and rem_s2_after > 0.0003
                            and rem_round_s2 > 0.0022
                        ):
                            wait_s2 = (
                                0.0009 if rem_round_s2 > 0.006 else 0.0007
                            )
                        if rem_s2_after <= 0.0 and not all(
                            f.done() for f in noul_futs.keys()
                        ):
                            gate.close_for_timeout()
                    finally:
                        s2_released.set()

                    next_s2 = initial_s2
                    submitted_all_s2 = next_s2 == total_s2
                    if submitted_all_s2:
                        done_s2, not_done_s2 = self._wait_futures_bounded(
                            list(noul_futs.keys()),
                            wait_s2,
                        )
                    else:
                        done_s2 = set()
                        in_flight_s2: Set[
                            concurrent.futures.Future[_WorkerOutcome]
                        ] = set(noul_futs.keys())
                        first_wait_s2 = True
                        while in_flight_s2:
                            if next_s2 == total_s2:
                                submitted_all_s2 = True
                                rem_w2 = max(
                                    0.0, wait_deadline - float(self._clock())
                                )
                                d_c2, nd_c2 = self._wait_futures_bounded(
                                    list(in_flight_s2),
                                    rem_w2,
                                )
                                done_s2.update(d_c2)
                                in_flight_s2 = set(nd_c2)
                                break
                            rem_w2 = (
                                wait_s2
                                if first_wait_s2
                                else max(
                                    0.0, wait_deadline - float(self._clock())
                                )
                            )
                            first_wait_s2 = False
                            d_c2, nd_c2 = self._wait_futures_bounded(
                                list(in_flight_s2),
                                rem_w2,
                                return_when=concurrent.futures.FIRST_COMPLETED,
                            )
                            done_s2.update(d_c2)
                            in_flight_s2 = set(nd_c2)
                            self._sync_rollback_to_gate(gate)
                            if (
                                not d_c2
                                or gate.is_closed
                                or float(self._clock()) >= wait_deadline
                            ):
                                break
                            while (
                                len(in_flight_s2) < max_inflight_s2
                                and next_s2 < total_s2
                                and not gate.is_closed
                                and float(self._clock()) < wait_deadline
                            ):
                                while len(retained_snapshots) <= next_s2:
                                    aid_next = retained_ids[
                                        len(retained_snapshots)
                                    ]
                                    retained_snapshots.append(
                                        _build_one_retained(aid_next)
                                    )
                                aid, child_snap = retained_snapshots[next_s2]
                                fut = executor.submit(
                                    _noul_worker,
                                    self._adapter,
                                    self._noul_takes_timeout,
                                    self._noul_takes_thresholds,
                                    self._early_stopping_thresholds,
                                    aid,
                                    child_snap,
                                    gate,
                                    eval_deadline,
                                    self._clock,
                                    self._pre_acquire_hook,
                                    _PRE_RELEASED_EVENT,
                                    s2_submit_thread,
                                )
                                noul_futs[fut] = next_s2
                                in_flight_s2.add(fut)
                                next_s2 += 1
                            submitted_all_s2 = next_s2 == total_s2
                        if in_flight_s2 and not gate.is_closed:
                            rem_tail2 = max(
                                0.0, wait_deadline - float(self._clock())
                            )
                            if rem_tail2 > 0.0:
                                d_t2, nd_t2 = self._wait_futures_bounded(
                                    list(in_flight_s2),
                                    rem_tail2,
                                )
                            else:
                                d_t2, nd_t2 = concurrent.futures.wait(
                                    in_flight_s2, timeout=0.0
                                )
                            done_s2.update(d_t2)
                            in_flight_s2 = set(nd_t2)
                        not_done_s2 = in_flight_s2
                    if (
                        not_done_s2
                        and self._clock is time.monotonic
                        and self._pre_acquire_hook is None
                        and not gate.is_closed
                    ):
                        dispatch_grace_limit = min(
                            eval_deadline - 0.0001,
                            round_deadline - min_sync_s,
                        )
                        while (
                            gate.dispatched_count <= dispatched_before_s2
                            and not gate.is_closed
                            and float(self._clock()) < dispatch_grace_limit
                        ):
                            d_g2, nd_g2 = concurrent.futures.wait(
                                not_done_s2,
                                timeout=0.00015,
                                return_when=concurrent.futures.FIRST_COMPLETED,
                            )
                            if d_g2:
                                done_s2.update(d_g2)
                                not_done_s2 = set(nd_g2)
                                if not not_done_s2:
                                    break
                        rem_post_acq = dispatch_grace_limit - float(
                            self._clock()
                        )
                        if (
                            not_done_s2
                            and gate.dispatched_count > dispatched_before_s2
                            and not gate.is_closed
                            and rem_post_acq > 0.0001
                        ):
                            post_acq_wait = min(
                                0.0012,
                                max(0.00025, 0.14 * rem_post_acq),
                                rem_post_acq,
                            )
                            d_g2, nd_g2 = concurrent.futures.wait(
                                not_done_s2,
                                timeout=post_acq_wait,
                                return_when=concurrent.futures.FIRST_COMPLETED,
                            )
                            if d_g2:
                                done_s2.update(d_g2)
                                not_done_s2 = set(nd_g2)
                    self._sync_rollback_to_gate(gate)
                    aborted_s2 = gate.is_aborted
                    if not_done_s2 and not aborted_s2:
                        pending_s2_on_timeout = set(not_done_s2)
                    if not_done_s2 or (not submitted_all_s2 and not aborted_s2):
                        _mark_timed_out()

                    for fut, idx in noul_futs.items():
                        if fut in done_s2:
                            try:
                                outcome_s2 = fut.result()
                                self._sync_rollback_to_gate(gate)
                                if aborted_s2 or gate.is_aborted:
                                    raw_noul = None
                                else:
                                    if outcome_s2.overtime:
                                        _mark_timed_out()
                                    raw_noul = outcome_s2.value
                                if raw_noul is not None:
                                    noul_results[idx] = _validate_remote_noul_result(
                                        raw_noul,
                                        expected_thresholds=self._early_stopping_thresholds,
                                    )
                            except _RECOVERABLE_REMOTE_ERRORS:
                                self._sync_rollback_to_gate(gate)
                                if not gate.is_aborted and (
                                    eval_deadline - float(self._clock()) <= 0.0
                                ):
                                    _mark_timed_out()
                                noul_results[idx] = None

            if len(retained_snapshots) < total_retained:
                for idx_rest in range(len(retained_snapshots), total_retained):
                    aid_rest = retained_ids[idx_rest]
                    retained_snapshots.append(
                        (
                            aid_rest,
                            _default_child_snapshot(
                                valid_parent,
                                cand_by_id[aid_rest],
                            ),
                        )
                    )

            rem_s2_backup = eval_deadline - float(self._clock())
            if (
                not timed_out
                and not gate.is_aborted
                and rem_s2_backup <= 0.0
                and any(item is None for item in noul_results)
            ):
                _mark_timed_out()
            use_fast_heur_s2 = (
                self._fallback_strategy == FALLBACK_HEURISTIC_RULES
                or timed_out
                or rem_s2_backup <= 0.0
            )
            fuse_noul_and_score = (
                self._is_builtin_heuristic_rules
                and use_fast_heur_s2
                and (
                    self._adapter is None
                    or timed_out
                    or gate.is_closed
                    or rem_s2_backup <= 0.0
                )
            )
            if fuse_noul_and_score and used_default_child_snapshots:
                parent_hist_tuple = (
                    valid_parent.history
                    if isinstance(valid_parent.history, tuple)
                    else tuple(valid_parent.history)
                )
                resolved_nouls, score_by_idx = (
                    self._heuristic_rules._evaluate_default_siblings_fast(
                        valid_parent.goal,
                        parent_hist_tuple,
                        retained_snapshots,
                        noul_results,
                    )
                )
            else:
                score_by_idx = {}
                resolved_nouls = []
                for idx, (_, child_snap) in enumerate(retained_snapshots):
                    nr = noul_results[idx]
                    if nr is None:
                        if fuse_noul_and_score:
                            nr, fused_sr = (
                                self._heuristic_rules._noul_and_score_fast(
                                    child_snap
                                )
                            )
                            if fused_sr is not None:
                                score_by_idx[idx] = fused_sr
                        elif use_fast_heur_s2:
                            nr = self._invoke_heuristic_noul(child_snap)
                        else:
                            snap_s2 = child_snap
                            nr, timed_out = self._run_bounded_backup(
                                invoke_fallback=lambda s=snap_s2: (
                                    self._fallback.noul(s)
                                ),
                                invoke_heuristic=lambda s=snap_s2: (
                                    self._invoke_heuristic_noul(s)
                                ),
                                timed_out=timed_out,
                                eval_deadline=eval_deadline,
                                wait_deadline=wait_deadline,
                                gate=gate,
                                on_timeout=_mark_timed_out,
                            )
                            if timed_out or (
                                eval_deadline - float(self._clock()) <= 0.0
                            ):
                                use_fast_heur_s2 = True
                                fuse_noul_and_score = (
                                    self._is_builtin_heuristic_rules
                                )
                    resolved_nouls.append(nr)

            # ---------------- Stage 3: Parallel Score (Surviving 'continue' only) ----------------
            continue_indices: List[int] = [
                idx
                for idx, nr in enumerate(resolved_nouls)
                if nr.outcome == "continue"
            ]

            if continue_indices:
                rolled_stage3 = self._sync_rollback_to_gate(gate)
                if (
                    self._adapter is not None
                    and not timed_out
                    and not rolled_stage3
                    and not gate.is_closed
                ):
                    rem_stage3 = eval_deadline - float(self._clock())
                    if rem_stage3 <= 0.0:
                        _mark_timed_out()
                    else:
                        if executor is None:
                            executor = self._create_executor(worker_pool_size)
                        score_futs: Dict[
                            concurrent.futures.Future[_WorkerOutcome], int
                        ] = {}
                        total_s3 = len(continue_indices)
                        max_inflight_s3 = max(worker_pool_size * 2, 8)
                        initial_s3 = min(total_s3, max_inflight_s3)
                        s3_released = threading.Event()
                        s3_submit_thread = threading.current_thread()
                        try:
                            for s3_pos in range(initial_s3):
                                idx = continue_indices[s3_pos]
                                aid, child_snap = retained_snapshots[idx]
                                rel_ev_s3 = (
                                    _PRE_RELEASED_EVENT
                                    if (total_s3 > worker_pool_size and s3_pos == 0)
                                    else s3_released
                                )
                                s_fut = executor.submit(
                                    _score_worker,
                                    self._adapter,
                                    self._score_takes_timeout,
                                    aid,
                                    child_snap,
                                    gate,
                                    eval_deadline,
                                    self._clock,
                                    self._pre_acquire_hook,
                                    rel_ev_s3,
                                    s3_submit_thread,
                                )
                                score_futs[s_fut] = idx
                            now_s3_sub = float(self._clock())
                            rem_s3_after = eval_deadline - now_s3_sub
                            wait_s3 = max(0.0, wait_deadline - now_s3_sub)
                            if rem_s3_after <= 0.0 and not all(
                                f.done() for f in score_futs.keys()
                            ):
                                gate.close_for_timeout()
                        finally:
                            s3_released.set()

                        next_s3 = initial_s3
                        submitted_all_s3 = next_s3 == total_s3
                        if submitted_all_s3:
                            done_s3, not_done_s3 = self._wait_futures_bounded(
                                list(score_futs.keys()),
                                wait_s3,
                            )
                        else:
                            done_s3 = set()
                            in_flight_s3: Set[
                                concurrent.futures.Future[_WorkerOutcome]
                            ] = set(score_futs.keys())
                            first_wait_s3 = True
                            while in_flight_s3:
                                if next_s3 == total_s3:
                                    submitted_all_s3 = True
                                    rem_w3 = max(
                                        0.0,
                                        wait_deadline - float(self._clock()),
                                    )
                                    d_c3, nd_c3 = self._wait_futures_bounded(
                                        list(in_flight_s3),
                                        rem_w3,
                                    )
                                    done_s3.update(d_c3)
                                    in_flight_s3 = set(nd_c3)
                                    break
                                rem_w3 = (
                                    wait_s3
                                    if first_wait_s3
                                    else max(
                                        0.0,
                                        wait_deadline - float(self._clock()),
                                    )
                                )
                                first_wait_s3 = False
                                d_c3, nd_c3 = self._wait_futures_bounded(
                                    list(in_flight_s3),
                                    rem_w3,
                                    return_when=concurrent.futures.FIRST_COMPLETED,
                                )
                                done_s3.update(d_c3)
                                in_flight_s3 = set(nd_c3)
                                self._sync_rollback_to_gate(gate)
                                if (
                                    not d_c3
                                    or gate.is_closed
                                    or float(self._clock()) >= wait_deadline
                                ):
                                    break
                                while (
                                    len(in_flight_s3) < max_inflight_s3
                                    and next_s3 < total_s3
                                    and not gate.is_closed
                                    and float(self._clock()) < wait_deadline
                                ):
                                    idx = continue_indices[next_s3]
                                    aid, child_snap = retained_snapshots[idx]
                                    s_fut = executor.submit(
                                        _score_worker,
                                        self._adapter,
                                        self._score_takes_timeout,
                                        aid,
                                        child_snap,
                                        gate,
                                        eval_deadline,
                                        self._clock,
                                        self._pre_acquire_hook,
                                        _PRE_RELEASED_EVENT,
                                        s3_submit_thread,
                                    )
                                    score_futs[s_fut] = idx
                                    in_flight_s3.add(s_fut)
                                    next_s3 += 1
                                submitted_all_s3 = next_s3 == total_s3
                            if in_flight_s3 and not gate.is_closed:
                                rem_tail3 = max(
                                    0.0, wait_deadline - float(self._clock())
                                )
                                if rem_tail3 > 0.0:
                                    d_t3, nd_t3 = self._wait_futures_bounded(
                                        list(in_flight_s3),
                                        rem_tail3,
                                    )
                                else:
                                    d_t3, nd_t3 = concurrent.futures.wait(
                                        in_flight_s3, timeout=0.0
                                    )
                                done_s3.update(d_t3)
                                in_flight_s3 = set(nd_t3)
                            not_done_s3 = in_flight_s3
                        self._sync_rollback_to_gate(gate)
                        aborted_s3 = gate.is_aborted
                        if not_done_s3 or (not submitted_all_s3 and not aborted_s3):
                            _mark_timed_out()

                        for s_fut, idx in score_futs.items():
                            if s_fut in done_s3:
                                try:
                                    outcome_s3 = s_fut.result()
                                    self._sync_rollback_to_gate(gate)
                                    if aborted_s3 or gate.is_aborted:
                                        raw_score = None
                                    else:
                                        if outcome_s3.overtime:
                                            _mark_timed_out()
                                        raw_score = outcome_s3.value
                                    if raw_score is not None:
                                        score_by_idx[idx] = (
                                            _validate_remote_score_result(raw_score)
                                        )
                                except _RECOVERABLE_REMOTE_ERRORS:
                                    self._sync_rollback_to_gate(gate)
                                    if not gate.is_aborted and (
                                        eval_deadline - float(self._clock()) <= 0.0
                                    ):
                                        _mark_timed_out()

                missing_score_indices = [
                    idx for idx in continue_indices if idx not in score_by_idx
                ]
                if missing_score_indices:
                    rem_s3_backup = eval_deadline - float(self._clock())
                    if (
                        not timed_out
                        and not gate.is_aborted
                        and rem_s3_backup <= 0.0
                    ):
                        _mark_timed_out()
                    use_fast_heur_s3 = (
                        self._fallback_strategy == FALLBACK_HEURISTIC_RULES
                        or timed_out
                        or rem_s3_backup <= 0.0
                    )
                    for idx in missing_score_indices:
                        snap_s3 = retained_snapshots[idx][1]
                        if use_fast_heur_s3:
                            score_by_idx[idx] = self._invoke_heuristic_score(
                                snap_s3
                            )
                        else:
                            sr_backup, timed_out = self._run_bounded_backup(
                                invoke_fallback=lambda s=snap_s3: (
                                    self._fallback.score(s)
                                ),
                                invoke_heuristic=lambda s=snap_s3: (
                                    self._invoke_heuristic_score(s)
                                ),
                                timed_out=timed_out,
                                eval_deadline=eval_deadline,
                                wait_deadline=wait_deadline,
                                gate=gate,
                                on_timeout=_mark_timed_out,
                            )
                            score_by_idx[idx] = sr_backup
                            if timed_out or (
                                eval_deadline - float(self._clock()) <= 0.0
                            ):
                                use_fast_heur_s3 = True

            # ---------------- Main-thread Ordered Aggregation ----------------
            retained_evals: List[ChildNodeEvaluation] = []
            for idx, (aid, child_snap) in enumerate(retained_snapshots):
                nr = resolved_nouls[idx]
                if nr.outcome == "constraint_violated":
                    sr: Optional[ScoreResult] = None
                    norm_val = 0.0
                    is_terminal = True
                    terminal_reason: Optional[str] = "constraint_violated"
                    child_degraded = nr.source == "fallback"
                elif nr.outcome == "goal_reached":
                    sr = None
                    norm_val = 1.0
                    is_terminal = True
                    terminal_reason = "goal_reached"
                    child_degraded = nr.source == "fallback"
                else:
                    sr = score_by_idx[idx]
                    norm_val = sr.normalized_value
                    is_terminal = False
                    terminal_reason = None
                    child_degraded = (nr.source == "fallback") or (
                        sr.source == "fallback"
                    )

                if child_degraded:
                    round_degraded = True
                retained_evals.append(
                    ChildNodeEvaluation(
                        action_id=aid,
                        snapshot=child_snap,
                        noul_result=nr,
                        score_result=sr,
                        normalized_value=norm_val,
                        is_terminal=is_terminal,
                        terminal_reason=terminal_reason,
                        degraded=child_degraded,
                    )
                )

            if (
                pending_s2_on_timeout
                and self._clock is time.monotonic
                and self._pre_acquire_hook is None
                and not gate.is_aborted
            ):
                rem_post = round_deadline - float(self._clock())
                if rem_post > 0.0080:
                    concurrent.futures.wait(
                        pending_s2_on_timeout,
                        timeout=min(0.0004, rem_post - 0.0075),
                        return_when=concurrent.futures.FIRST_COMPLETED,
                    )

            now_end = float(self._clock())
            if not gate.is_aborted and now_end > round_deadline:
                _mark_timed_out()
            elapsed_ms = max(0.0, round((now_end - start_s) * 1000.0, 3))
            return RoundEvaluation(
                choice_result=choice_result,
                retained_evaluations=tuple(retained_evals),
                pruned_action_ids=pruned_action_ids,
                timed_out=timed_out,
                degraded=round_degraded,
                dispatched_system1_calls=gate.dispatched_count,
                elapsed_ms=elapsed_ms,
                reserve_s=reserve_s,
                eval_deadline=eval_deadline,
                round_deadline=round_deadline,
            )
        finally:
            try:
                if executor is not None and not executor_shut_down:
                    if timed_out:
                        gate.close_for_timeout()
                        executor.shutdown(wait=False, cancel_futures=True)
                    else:
                        executor.shutdown(wait=True)
            finally:
                if gc_paused:
                    gc.enable()
