from __future__ import annotations

import concurrent.futures
import dataclasses
import inspect
import math
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Set, Tuple, Union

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
        require_promotion_gate: bool = False,
    ) -> None:
        valid_cfg, shadow_gate = _validate_engine_config(config)
        if not isinstance(require_promotion_gate, bool):
            raise ContractViolation("require_promotion_gate must be a bool")
        if valid_cfg.shadow_mode.mode == MODE_ACTIVE and (
            require_promotion_gate or promotion_report is not None
        ):
            shadow_gate.assert_active_promotion(promotion_report)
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
                    model_id=self._system1_adapter._model_id,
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
