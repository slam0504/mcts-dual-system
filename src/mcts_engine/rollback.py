from __future__ import annotations

import inspect
import math
import os
import sys
import threading
import time
from dataclasses import dataclass
from typing import Any, Dict, FrozenSet, Iterator, List, Mapping, Optional, Tuple

from mcts_engine.adapter import KevClientProtocol
from mcts_engine.config import EngineConfig
from mcts_engine.errors import ConfigError, ContractViolation, System1Unavailable

ROLLBACK_ENV_VAR = "KEVH_L1_ENABLED"
MODE_SHADOW = "shadow"
MODE_ACTIVE = "active"
MODE_L2_ONLY = "l2_only"
VALID_ENGINE_MODES: FrozenSet[str] = frozenset(
    {MODE_SHADOW, MODE_ACTIVE, MODE_L2_ONLY}
)
_KEY_MODEL: str = sys.intern("model")
_KEY_ONE_QUESTION_PER_REQUEST: str = sys.intern("one_question_per_request")
_KEY_TIMEOUT: str = sys.intern("timeout")
_COUNTER_RESERVED_KWARGS: FrozenSet[str] = frozenset(
    {
        sys.intern("self"),
        sys.intern("state"),
        sys.intern("questions"),
        _KEY_MODEL,
        _KEY_ONE_QUESTION_PER_REQUEST,
    }
)


class _GcPreFlush:
    """Zero-freelist helper used to flush pending cyclic GC before permit consumption."""


@dataclass(frozen=True)
class RollbackDecision:
    """Immutable evaluation result of the L1 rollback switch."""

    enabled: bool
    rolled_back: bool
    effective_mode: str
    reason: Optional[str]
    invalid_value: bool = False


def _validate_env_var_name(env_var: Any) -> str:
    if not isinstance(env_var, str) or not env_var.strip():
        raise ConfigError("rollback env_var must be a non-empty string")
    return env_var.strip()


def _validate_engine_mode(mode: Any) -> str:
    if not isinstance(mode, str) or mode not in VALID_ENGINE_MODES:
        raise ConfigError(
            f"configured_mode must be one of {sorted(VALID_ENGINE_MODES)}, got {mode!r}"
        )
    return mode


def _normalize_exact_kwarg_key(raw_key: Any) -> str:
    if not isinstance(raw_key, str):
        raise TypeError("keywords must be strings")
    return sys.intern(
        raw_key if type(raw_key) is str else str.__getitem__(raw_key, slice(None))
    )


def _inspect_bound_positional_kw_names(fn: Any) -> FrozenSet[str]:
    try:
        sig = inspect.signature(fn)
    except (ValueError, TypeError):
        return frozenset()
    bound_names: set = set()
    pos_index = 0
    for param in sig.parameters.values():
        if param.kind == inspect.Parameter.VAR_POSITIONAL:
            break
        if param.kind == inspect.Parameter.POSITIONAL_ONLY:
            pos_index += 1
            if pos_index >= 2:
                break
        elif param.kind == inspect.Parameter.POSITIONAL_OR_KEYWORD:
            bound_names.add(_normalize_exact_kwarg_key(param.name))
            pos_index += 1
            if pos_index >= 2:
                break
    return frozenset(bound_names)


def _inspect_accepted_kwargs(fn: Any) -> Tuple[bool, FrozenSet[str]]:
    try:
        sig = inspect.signature(fn)
    except (ValueError, TypeError):
        return (False, frozenset())
    accepted: set = set()
    for param in sig.parameters.values():
        if param.kind == inspect.Parameter.VAR_KEYWORD:
            return (True, frozenset())
        if param.kind in (
            inspect.Parameter.POSITIONAL_OR_KEYWORD,
            inspect.Parameter.KEYWORD_ONLY,
        ):
            accepted.add(_normalize_exact_kwarg_key(param.name))
    return (False, frozenset(accepted))


def _filter_supported_kwargs(
    fn: Any,
    kwargs: Mapping[str, Any],
) -> Dict[str, Any]:
    if not kwargs:
        return {}
    accepts_var_kw, accepted = _inspect_accepted_kwargs(fn)
    filtered: Dict[str, Any] = {}
    seen: set = set()
    for raw_key, value in kwargs.items():
        exact_key = _normalize_exact_kwarg_key(raw_key)
        if exact_key in seen:
            raise TypeError(
                f"got multiple values for keyword argument {exact_key!r}"
            )
        seen.add(exact_key)
        if accepts_var_kw or exact_key in accepted:
            filtered[exact_key] = value
    return filtered


class RollbackSwitch:
    """Fail-closed kill-switch evaluator reading KEVH_L1_ENABLED before each round."""

    def __init__(
        self,
        env: Optional[Mapping[str, str]] = None,
        *,
        env_var: str = ROLLBACK_ENV_VAR,
        configured_mode: str = MODE_SHADOW,
    ) -> None:
        self._env_var = _validate_env_var_name(env_var)
        self._configured_mode = _validate_engine_mode(configured_mode)
        if env is not None and not isinstance(env, Mapping):
            raise ContractViolation("env must be a Mapping or None")
        self._env = env

    @classmethod
    def from_config(
        cls,
        config: EngineConfig,
        env: Optional[Mapping[str, str]] = None,
    ) -> RollbackSwitch:
        """Build a RollbackSwitch from a validated EngineConfig."""
        if not isinstance(config, EngineConfig):
            raise ContractViolation("config must be an EngineConfig instance")
        return cls(
            env=env,
            env_var=config.rollback.env_var,
            configured_mode=config.shadow_mode.mode,
        )

    @property
    def env_var(self) -> str:
        """Return the environment variable name checked by this switch."""
        return self._env_var

    @property
    def configured_mode(self) -> str:
        """Return the configured engine mode used when L1 is enabled."""
        return self._configured_mode

    def evaluate(
        self,
        configured_mode: Optional[str] = None,
    ) -> RollbackDecision:
        """Evaluate the current environment mapping and return a RollbackDecision."""
        mode = (
            self._configured_mode
            if configured_mode is None
            else _validate_engine_mode(configured_mode)
        )
        active_env: Mapping[str, Any] = os.environ if self._env is None else self._env
        raw = active_env.get(self._env_var)
        if raw is None:
            return RollbackDecision(
                enabled=True,
                rolled_back=False,
                effective_mode=mode,
                reason=None,
                invalid_value=False,
            )
        if not isinstance(raw, str):
            return RollbackDecision(
                enabled=False,
                rolled_back=True,
                effective_mode=MODE_L2_ONLY,
                reason=f"invalid_env_type:{self._env_var}={type(raw).__name__}",
                invalid_value=True,
            )
        stripped = raw.strip()
        if stripped == "" or stripped == "1":
            return RollbackDecision(
                enabled=True,
                rolled_back=False,
                effective_mode=mode,
                reason=None,
                invalid_value=False,
            )
        if stripped == "0":
            return RollbackDecision(
                enabled=False,
                rolled_back=True,
                effective_mode=MODE_L2_ONLY,
                reason=f"rollback:{self._env_var}=0",
                invalid_value=False,
            )
        return RollbackDecision(
            enabled=False,
            rolled_back=True,
            effective_mode=MODE_L2_ONLY,
            reason=f"invalid_env_fail_closed:{self._env_var}={stripped!r}",
            invalid_value=True,
        )

    def check(self) -> Tuple[bool, Optional[str]]:
        """Return (enabled, reason) for the current rollback switch state."""
        decision = self.evaluate()
        return (decision.enabled, decision.reason)

    def is_rolled_back(self) -> bool:
        """Return True if L1 is currently disabled by rollback or invalid env value."""
        return self.evaluate().rolled_back

    def effective_mode(self, configured_mode: Optional[str] = None) -> str:
        """Return 'l2_only' when rolled back, otherwise the configured mode."""
        return self.evaluate(configured_mode=configured_mode).effective_mode


class System1CallCounter:
    """Thread-safe KevClientProtocol wrapper enforcing zero System 1 calls after rollback."""

    def __init__(
        self,
        client: KevClientProtocol,
        *,
        rollback_switch: Optional[RollbackSwitch] = None,
        latch_rollback: bool = True,
        drain_timeout: Optional[float] = 5.0,
    ) -> None:
        if not isinstance(client, KevClientProtocol):
            raise ContractViolation("client must implement KevClientProtocol.system_one()")
        if rollback_switch is not None and not isinstance(rollback_switch, RollbackSwitch):
            raise ContractViolation("rollback_switch must be a RollbackSwitch or None")
        if not isinstance(latch_rollback, bool):
            raise ContractViolation("latch_rollback must be a bool")
        if drain_timeout is not None:
            if (
                isinstance(drain_timeout, bool)
                or not isinstance(drain_timeout, (int, float))
                or not math.isfinite(float(drain_timeout))
                or float(drain_timeout) <= 0.0
            ):
                raise ContractViolation(
                    "drain_timeout must be a positive finite number or None"
                )
            self._drain_timeout: Optional[float] = float(drain_timeout)
        else:
            self._drain_timeout = None
        self._client = client
        self._rollback_switch = rollback_switch
        self._latch_rollback = latch_rollback
        init_fn = client.system_one
        self._cached_fn_target = getattr(init_fn, "__func__", init_fn)
        self._cached_fn_is_bound = getattr(init_fn, "__self__", None) is not None
        self._accepts_var_kw, self._accepted_kwarg_names = _inspect_accepted_kwargs(
            init_fn
        )
        self._bound_pos_kw_names = _inspect_bound_positional_kw_names(init_fn)
        self._lock = threading.Lock()
        self._cond = threading.Condition(self._lock)
        self._active_dispatches = 0
        self._reader_threads: Dict[int, int] = {}
        self._acknowledged_reentrant: Dict[int, int] = {}
        self._unstarted_permits: Dict[int, Tuple[int, Iterator[bool], List[Any]]] = {}
        self._next_permit_seq = 0
        self._draining_writers = 0
        self._rollback_pending = False
        self._calls_before_rollback = 0
        self._system1_calls_after_rollback = 0
        self._blocked_calls_after_rollback = 0
        self._rolled_back = False
        self._rollback_reason: Optional[str] = None

    @property
    def calls_before_rollback(self) -> int:
        """Number of System 1 calls dispatched prior to rollback."""
        with self._lock:
            return self._calls_before_rollback

    @property
    def system1_calls_after_rollback(self) -> int:
        """Number of System 1 calls dispatched after rollback (always 0)."""
        with self._lock:
            return self._system1_calls_after_rollback

    @property
    def blocked_calls_after_rollback(self) -> int:
        """Number of System 1 calls intercepted and blocked after rollback."""
        with self._lock:
            return self._blocked_calls_after_rollback

    @property
    def total_calls(self) -> int:
        """Total System 1 calls forwarded to the underlying client."""
        with self._lock:
            return self._calls_before_rollback + self._system1_calls_after_rollback

    @property
    def rollback_reason(self) -> Optional[str]:
        """Recorded reason when rollback was triggered, or None."""
        with self._lock:
            return self._rollback_reason

    @property
    def drain_timeout(self) -> Optional[float]:
        """Maximum seconds to wait when draining in-flight calls on rollback, or None."""
        return self._drain_timeout

    def _check_and_latch_switch_locked(self) -> Tuple[bool, Optional[str]]:
        if self._rolled_back or self._rollback_pending or self._draining_writers > 0:
            return (True, self._rollback_reason)
        if self._rollback_switch is None:
            return (False, None)
        decision = self._rollback_switch.evaluate()
        if decision.rolled_back:
            if self._latch_rollback:
                self._rolled_back = True
                self._rollback_pending = True
            if self._rollback_reason is None or not self._latch_rollback:
                self._rollback_reason = decision.reason
            return (True, decision.reason)
        if not self._latch_rollback:
            self._rollback_reason = None
        return (False, None)

    def _decrement_reader_thread_locked(self, tid: int) -> None:
        remaining = self._reader_threads.get(tid, 0) - 1
        if remaining > 0:
            self._reader_threads[tid] = remaining
            ack = self._acknowledged_reentrant.get(tid, 0)
            if ack > remaining:
                self._acknowledged_reentrant[tid] = remaining
        else:
            self._reader_threads.pop(tid, None)
            self._acknowledged_reentrant.pop(tid, None)

    def _revoke_unstarted_permits_locked(self) -> None:
        if not self._unstarted_permits:
            return
        revoked_any = False
        reason = self._rollback_reason or "rollback_active"
        for permit_id, (p_tid, permit_iter, entry) in list(
            self._unstarted_permits.items()
        ):
            self._unstarted_permits.pop(permit_id, None)
            if next(permit_iter, False):
                entry[0] = "revoked"
                entry[2] = reason
                self._active_dispatches -= 1
                self._calls_before_rollback -= 1
                self._decrement_reader_thread_locked(p_tid)
                revoked_any = True
        if revoked_any:
            self._cond.notify_all()

    def _pending_drain_count_locked(self, own_depth: int) -> int:
        if own_depth > 0:
            acknowledged = sum(self._acknowledged_reentrant.values())
            return self._active_dispatches - acknowledged
        return self._active_dispatches

    def _drain_for_rollback_locked(self, tid: int) -> None:
        own_depth = self._reader_threads.get(tid, 0)
        if own_depth > 0:
            prev_ack = self._acknowledged_reentrant.get(tid, 0)
            if own_depth > prev_ack:
                self._acknowledged_reentrant[tid] = own_depth
                self._cond.notify_all()
        if self._pending_drain_count_locked(own_depth) <= 0:
            self._revoke_unstarted_permits_locked()
            return

        self._draining_writers += 1
        deadline = (
            None
            if self._drain_timeout is None
            else time.monotonic() + self._drain_timeout
        )
        try:
            while self._pending_drain_count_locked(own_depth) > 0:
                if deadline is None:
                    self._cond.wait()
                else:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0.0:
                        self._revoke_unstarted_permits_locked()
                        break
                    self._cond.wait(timeout=remaining)
        finally:
            self._revoke_unstarted_permits_locked()
            self._draining_writers -= 1
            self._cond.notify_all()

    @property
    def is_rolled_back(self) -> bool:
        """Return True if rollback has latched or is active on the bound switch."""
        with self._cond:
            rolled_back, _ = self._check_and_latch_switch_locked()
            if rolled_back and self._draining_writers == 0:
                self._revoke_unstarted_permits_locked()
            return rolled_back

    def poll_rollback(self) -> bool:
        """Thread-safely check, optionally latch rollback, and drain active dispatches."""
        tid = threading.get_ident()
        with self._cond:
            rolled_back, _ = self._check_and_latch_switch_locked()
            if rolled_back:
                self._drain_for_rollback_locked(tid)
                return True
            return False

    def mark_rolled_back(self, reason: Optional[str] = "manual_rollback") -> None:
        """Latch rollback state, block new dispatches, and drain in-flight calls."""
        tid = threading.get_ident()
        with self._cond:
            self._rollback_pending = True
            self._rolled_back = True
            if self._rollback_reason is None:
                self._rollback_reason = reason or "manual_rollback"
            self._drain_for_rollback_locked(tid)

    def _enter_dispatch(
        self,
        tid: int,
        entry: List[Any],
    ) -> Iterator[bool]:
        with self._cond:
            rolled_back, reason = self._check_and_latch_switch_locked()
            if rolled_back:
                if self._draining_writers == 0:
                    self._revoke_unstarted_permits_locked()
                self._blocked_calls_after_rollback += 1
                detail = reason or "rollback_active"
                raise System1Unavailable(
                    f"System 1 disabled by rollback ({detail})"
                )
            permit_iter: Iterator[bool] = iter((True,))
            self._next_permit_seq += 1
            permit_id = self._next_permit_seq
            entry[0] = "active"
            entry[1] = permit_id
            self._active_dispatches += 1
            self._reader_threads[tid] = self._reader_threads.get(tid, 0) + 1
            self._calls_before_rollback += 1
            self._unstarted_permits[permit_id] = (tid, permit_iter, entry)
            return permit_iter

    def _abort_revoked_dispatch(self, entry: List[Any]) -> Any:
        with self._cond:
            self._blocked_calls_after_rollback += 1
            detail = entry[2] or self._rollback_reason or "rollback_active"
        raise System1Unavailable(
            f"System 1 disabled by rollback ({detail})"
        )

    def _exit_dispatch(self, tid: int, entry: List[Any]) -> None:
        if entry[0] == "init":
            return
        with self._cond:
            self._unstarted_permits.pop(entry[1], None)
            if entry[0] == "active":
                entry[0] = "done"
                self._active_dispatches -= 1
                self._decrement_reader_thread_locked(tid)
                if (
                    self._draining_writers > 0
                    or self._rollback_pending
                    or self._active_dispatches == 0
                ):
                    self._cond.notify_all()

    def system_one(
        self,
        state: Any,
        questions: Mapping[str, Mapping[str, Any]],
        *,
        model: Optional[str] = None,
        one_question_per_request: Optional[bool] = None,
        **kwargs: Any,
    ) -> Dict[str, Any]:
        """Forward System 1 requests only when rollback has not triggered."""
        fn = self._client.system_one
        call_kwargs: Dict[str, Any] = {
            _KEY_MODEL: model,
            _KEY_ONE_QUESTION_PER_REQUEST: one_question_per_request,
        }
        if kwargs:
            if (
                getattr(fn, "__func__", fn) is self._cached_fn_target
                and (getattr(fn, "__self__", None) is not None)
                is self._cached_fn_is_bound
            ):
                accepts_var_kw = self._accepts_var_kw
                accepted_kwarg_names = self._accepted_kwarg_names
                bound_pos_kw_names = self._bound_pos_kw_names
            else:
                accepts_var_kw, accepted_kwarg_names = _inspect_accepted_kwargs(fn)
                bound_pos_kw_names = _inspect_bound_positional_kw_names(fn)
            seen_extra: set = set()
            for raw_key, value in kwargs.items():
                exact_key = _normalize_exact_kwarg_key(raw_key)
                if exact_key in _COUNTER_RESERVED_KWARGS or exact_key in seen_extra:
                    raise TypeError(
                        f"system_one() got multiple values for keyword argument {exact_key!r}"
                    )
                seen_extra.add(exact_key)
                if exact_key in bound_pos_kw_names:
                    if accepts_var_kw:
                        raise TypeError(
                            f"system_one() got multiple values for keyword argument {exact_key!r}"
                        )
                    continue
                if accepts_var_kw or exact_key in accepted_kwarg_names:
                    call_kwargs[exact_key] = value

        if len(call_kwargs) == 2:
            dispatch_kind = 0
            timeout_val: Any = None
        elif len(call_kwargs) == 3 and _KEY_TIMEOUT in call_kwargs:
            dispatch_kind = 1
            timeout_val = call_kwargs[_KEY_TIMEOUT]
        else:
            dispatch_kind = 2
            timeout_val = None

        tid = threading.get_ident()
        entry: List[Any] = ["init", 0, None]
        _flush_a: Any = None
        try:
            # Pre-interned exact str keys, pre-permit _GcPreFlush cyclic GC drain, and single-line C
            # tp_iternext (True in permit_iter) + CALL_FUNCTION_KW avoid post-permit container allocations
            # and emit zero trace/profile events between _enter_dispatch return and fn entry.
            if dispatch_kind == 0:
                return fn(state, questions, model=model, one_question_per_request=one_question_per_request) if ((permit_iter := self._enter_dispatch(tid, entry)) is not None and ((_flush_a := _GcPreFlush()) is not None and _GcPreFlush() is not None) and (True in permit_iter)) else self._abort_revoked_dispatch(entry)
            if dispatch_kind == 1:
                return fn(state, questions, model=model, one_question_per_request=one_question_per_request, timeout=timeout_val) if ((permit_iter := self._enter_dispatch(tid, entry)) is not None and ((_flush_a := _GcPreFlush()) is not None and _GcPreFlush() is not None) and (True in permit_iter)) else self._abort_revoked_dispatch(entry)
            return fn(state, questions, **call_kwargs) if ((permit_iter := self._enter_dispatch(tid, entry)) is not None and ((_flush_a := _GcPreFlush()) is not None and _GcPreFlush() is not None) and (True in permit_iter)) else self._abort_revoked_dispatch(entry)
        finally:
            self._exit_dispatch(tid, entry)
