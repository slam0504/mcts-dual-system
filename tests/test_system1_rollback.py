from __future__ import annotations

import json
import os
import sys
import threading
import time
import unittest
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
SCHEMAS_DIR = REPO_ROOT / "schemas"
FIXTURES_DIR = REPO_ROOT / "fixtures"

if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from mcts_engine.adapter import KevClientProtocol
from mcts_engine.config import load_config
from mcts_engine.errors import ConfigError, ContractViolation, System1Unavailable
from mcts_engine.rollback import (
    MODE_ACTIVE,
    MODE_L2_ONLY,
    MODE_SHADOW,
    ROLLBACK_ENV_VAR,
    RollbackDecision,
    RollbackSwitch,
    System1CallCounter,
)


def _record_source(test_case: unittest.TestCase, case_id: str, detail: str) -> None:
    run_dir = os.environ.get("AC_RUN_DIR")
    if not run_dir:
        return
    tid = "::".join(test_case.id().rsplit(".", 1))
    row = {"case": case_id, "test": tid, "mode": "fake", "detail": detail}
    with (Path(run_dir) / "data-sources.jsonl").open(
        "a", encoding="utf-8", newline="\n"
    ) as fh:
        fh.write(json.dumps(row, ensure_ascii=False) + "\n")


class _FakeKevClient:
    """Minimal KevClientProtocol double counting invocations without timeout kwarg."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.call_count = 0
        self.calls: List[Dict[str, Any]] = []

    def system_one(
        self,
        state: Any,
        questions: Mapping[str, Mapping[str, Any]],
        *,
        model: Optional[str] = None,
        one_question_per_request: Optional[bool] = None,
    ) -> Dict[str, Any]:
        with self._lock:
            self.call_count += 1
            self.calls.append(
                {
                    "state": state,
                    "questions": dict(questions),
                    "model": model,
                    "one_question_per_request": one_question_per_request,
                }
            )
            idx = self.call_count
        return {
            "model": model or "kev-0.8b",
            "answers": {
                "score": {"question_id": "score", "type": "score", "score": 8.0}
            },
            "latency_ms": float(idx),
        }


class _TimeoutAwareKevClient(_FakeKevClient):
    """KevClientProtocol double that also records optional timeout kwargs."""

    def __init__(self) -> None:
        super().__init__()
        self.received_timeouts: List[Optional[float]] = []

    def system_one(
        self,
        state: Any,
        questions: Mapping[str, Mapping[str, Any]],
        *,
        model: Optional[str] = None,
        one_question_per_request: Optional[bool] = None,
        timeout: Optional[float] = None,
    ) -> Dict[str, Any]:
        with self._lock:
            self.received_timeouts.append(timeout)
        return super().system_one(
            state,
            questions,
            model=model,
            one_question_per_request=one_question_per_request,
        )


class RollbackSwitchTests(unittest.TestCase):
    """Acceptance tests for MCTS_S07_1 through MCTS_S07_3."""

    def test_MCTS_S07_1_rollback_switch_disables_l1_on_zero_and_trimmed_zero(
        self,
    ) -> None:
        _record_source(
            self,
            "MCTS_S07_1",
            "in-memory env mappings with KEVH_L1_ENABLED='0' and ' 0 ' across configured modes",
        )
        self.assertEqual(ROLLBACK_ENV_VAR, "KEVH_L1_ENABLED")

        for raw_val in ("0", " 0 ", "\t0\n"):
            for configured in (MODE_SHADOW, MODE_ACTIVE):
                switch = RollbackSwitch(
                    {ROLLBACK_ENV_VAR: raw_val},
                    configured_mode=configured,
                )
                start = time.monotonic()
                decision = switch.evaluate()
                elapsed = time.monotonic() - start
                enabled, reason = switch.check()

                # AC-ASSERT: MCTS_S07_1 RollbackSwitch disables L1 and sets effective_mode to l2_only on '0' and trimmed ' 0 '
                self.assertIsInstance(decision, RollbackDecision)
                self.assertFalse(decision.enabled)
                self.assertTrue(decision.rolled_back)
                self.assertEqual(decision.effective_mode, MODE_L2_ONLY)
                self.assertFalse(decision.invalid_value)
                self.assertIsInstance(decision.reason, str)
                self.assertTrue(bool(decision.reason))
                self.assertFalse(enabled)
                self.assertEqual(reason, decision.reason)
                self.assertTrue(switch.is_rolled_back())
                self.assertEqual(switch.effective_mode(), MODE_L2_ONLY)
                self.assertLessEqual(elapsed, 5.0)

        active_cfg = load_config(
            FIXTURES_DIR / "engine-config" / "valid-active.json",
            schema_dir=SCHEMAS_DIR,
        )
        mutable_env: Dict[str, str] = {}
        cfg_switch = RollbackSwitch.from_config(active_cfg, env=mutable_env)
        self.assertEqual(cfg_switch.effective_mode(), MODE_ACTIVE)
        self.assertFalse(cfg_switch.is_rolled_back())

        mutable_env[ROLLBACK_ENV_VAR] = " 0 "
        self.assertEqual(cfg_switch.effective_mode(), MODE_L2_ONLY)
        self.assertTrue(cfg_switch.is_rolled_back())
        cfg_enabled, cfg_reason = cfg_switch.check()
        self.assertFalse(cfg_enabled)
        self.assertIsNotNone(cfg_reason)

        with mock.patch.dict(os.environ, {ROLLBACK_ENV_VAR: "0"}, clear=False):
            env_switch = RollbackSwitch(configured_mode=MODE_ACTIVE)
            self.assertEqual(env_switch.effective_mode(), MODE_L2_ONLY)
            self.assertTrue(env_switch.is_rolled_back())

    def test_MCTS_S07_2_rollback_switch_fails_closed_on_invalid_env_values(
        self,
    ) -> None:
        _record_source(
            self,
            "MCTS_S07_2",
            "in-memory env mappings with unset, empty, '1', and invalid strings",
        )
        enabled_cases: List[Dict[str, str]] = [
            {},
            {ROLLBACK_ENV_VAR: ""},
            {ROLLBACK_ENV_VAR: "   "},
            {ROLLBACK_ENV_VAR: "1"},
            {ROLLBACK_ENV_VAR: " 1 "},
        ]
        for env_map in enabled_cases:
            for configured in (MODE_SHADOW, MODE_ACTIVE, MODE_L2_ONLY):
                switch = RollbackSwitch(env_map, configured_mode=configured)
                decision = switch.evaluate()
                enabled, reason = switch.check()
                self.assertTrue(decision.enabled)
                self.assertFalse(decision.rolled_back)
                self.assertFalse(decision.invalid_value)
                self.assertEqual(decision.effective_mode, configured)
                self.assertIsNone(decision.reason)
                self.assertTrue(enabled)
                self.assertIsNone(reason)
                self.assertEqual(switch.effective_mode(), configured)

        invalid_values: List[Any] = [
            "false",
            "False",
            "2",
            "off",
            "no",
            "true",
            "00",
            "-1",
            "yes",
            0,
            False,
        ]
        for bad_val in invalid_values:
            for configured in (MODE_SHADOW, MODE_ACTIVE):
                switch = RollbackSwitch(
                    {ROLLBACK_ENV_VAR: bad_val},
                    configured_mode=configured,
                )
                decision = switch.evaluate()
                enabled, reason = switch.check()

                # AC-ASSERT: MCTS_S07_2 RollbackSwitch fails closed to l2_only with explicit reason on invalid env values
                self.assertFalse(decision.enabled)
                self.assertTrue(decision.rolled_back)
                self.assertTrue(decision.invalid_value)
                self.assertEqual(decision.effective_mode, MODE_L2_ONLY)
                self.assertIsInstance(decision.reason, str)
                self.assertTrue(bool(decision.reason))
                self.assertFalse(enabled)
                self.assertEqual(reason, decision.reason)
                self.assertEqual(switch.effective_mode(), MODE_L2_ONLY)

        with self.assertRaises(ConfigError):
            RollbackSwitch({}, env_var="   ")
        with self.assertRaises(ConfigError):
            RollbackSwitch({}, configured_mode="invalid_mode")
        with self.assertRaises(ContractViolation):
            RollbackSwitch(env="not-a-mapping")  # type: ignore[arg-type]
        with self.assertRaises(ContractViolation):
            RollbackSwitch.from_config("not-a-config")  # type: ignore[arg-type]

    def test_MCTS_S07_3_call_counter_enforces_zero_calls_after_rollback(
        self,
    ) -> None:
        _record_source(
            self,
            "MCTS_S07_3",
            "fake KevClientProtocol doubles wrapped by System1CallCounter across pre/post rollback",
        )
        env: Dict[str, str] = {ROLLBACK_ENV_VAR: "1"}
        switch = RollbackSwitch(env, configured_mode=MODE_ACTIVE)
        client = _FakeKevClient()
        counter = System1CallCounter(client, rollback_switch=switch)
        self.assertIsInstance(counter, KevClientProtocol)

        questions = {"score": {"question_id": "score", "type": "score"}}
        res1 = counter.system_one(
            "state-1",
            questions,
            model="kev-0.8b",
            one_question_per_request=True,
            timeout=1.5,
        )
        res2 = counter.system_one(
            "state-2",
            questions,
            model="kev-0.8b",
            one_question_per_request=True,
        )
        self.assertEqual(res1["latency_ms"], 1.0)
        self.assertEqual(res2["latency_ms"], 2.0)
        self.assertEqual(client.call_count, 2)
        self.assertEqual(counter.calls_before_rollback, 2)
        self.assertEqual(counter.system1_calls_after_rollback, 0)
        self.assertEqual(counter.blocked_calls_after_rollback, 0)
        self.assertEqual(counter.total_calls, 2)
        self.assertFalse(counter.is_rolled_back)

        env[ROLLBACK_ENV_VAR] = "0"
        for attempt in range(3):
            with self.assertRaises(System1Unavailable):
                counter.system_one(
                    f"state-blocked-{attempt}",
                    questions,
                    model="kev-0.8b",
                    one_question_per_request=True,
                )

        # AC-ASSERT: MCTS_S07_3 System1CallCounter enforces system1_calls_after_rollback == 0 while preserving pre-rollback counts
        self.assertEqual(client.call_count, 2)
        self.assertEqual(counter.calls_before_rollback, 2)
        self.assertEqual(counter.system1_calls_after_rollback, 0)
        self.assertEqual(counter.blocked_calls_after_rollback, 3)
        self.assertEqual(counter.total_calls, 2)
        self.assertTrue(counter.is_rolled_back)
        self.assertIsNotNone(counter.rollback_reason)

        # Latch behavior: restoring KEVH_L1_ENABLED='1' does not reopen a latched counter.
        env[ROLLBACK_ENV_VAR] = "1"
        with self.assertRaises(System1Unavailable):
            counter.system_one(
                "state-still-latched",
                questions,
                model="kev-0.8b",
                one_question_per_request=True,
            )
        self.assertEqual(client.call_count, 2)
        self.assertEqual(counter.system1_calls_after_rollback, 0)
        self.assertEqual(counter.blocked_calls_after_rollback, 4)

        # Timeout-aware client forwarding + manual rollback + concurrent blocked calls.
        timeout_client = _TimeoutAwareKevClient()
        manual_counter = System1CallCounter(timeout_client)
        manual_counter.system_one(
            "state-timeout",
            questions,
            model="kev-4b",
            one_question_per_request=True,
            timeout=2.5,
        )
        self.assertEqual(timeout_client.received_timeouts, [2.5])
        manual_counter.mark_rolled_back("manual_emergency")
        self.assertEqual(manual_counter.calls_before_rollback, 1)

        errors: List[Exception] = []
        barrier = threading.Barrier(4)

        def _worker(idx: int) -> None:
            barrier.wait(timeout=2.0)
            try:
                manual_counter.system_one(
                    f"worker-{idx}",
                    questions,
                    model="kev-4b",
                    one_question_per_request=True,
                )
            except System1Unavailable as exc:
                errors.append(exc)

        threads = [threading.Thread(target=_worker, args=(i,)) for i in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=5.0)

        self.assertEqual(len(errors), 4)
        self.assertEqual(timeout_client.call_count, 1)
        self.assertEqual(manual_counter.calls_before_rollback, 1)
        self.assertEqual(manual_counter.system1_calls_after_rollback, 0)
        self.assertEqual(manual_counter.blocked_calls_after_rollback, 4)

        with self.assertRaises(ContractViolation):
            System1CallCounter("not-a-client")  # type: ignore[arg-type]
        with self.assertRaises(ContractViolation):
            System1CallCounter(_FakeKevClient(), rollback_switch="bad")  # type: ignore[arg-type]

        # Test A: pre-lock sys.settrace interleaving guarantees zero client calls after rollback.
        rollback_completed_a = threading.Event()

        class _TraceInterleaveClient(_FakeKevClient):
            def __init__(self) -> None:
                super().__init__()
                self.calls_started_after_rollback = 0

            def system_one(
                self,
                state: Any,
                questions: Mapping[str, Mapping[str, Any]],
                *,
                model: Optional[str] = None,
                one_question_per_request: Optional[bool] = None,
            ) -> Dict[str, Any]:
                if rollback_completed_a.is_set():
                    with self._lock:
                        self.calls_started_after_rollback += 1
                return super().system_one(
                    state,
                    questions,
                    model=model,
                    one_question_per_request=one_question_per_request,
                )

        trace_client = _TraceInterleaveClient()
        trace_counter = System1CallCounter(trace_client)
        paused_before_lock = threading.Event()
        release_worker_a = threading.Event()
        worker_a_errors: List[Exception] = []
        target_code = System1CallCounter.system_one.__code__
        trace_done = False

        def _pre_lock_tracer(frame: Any, event: str, arg: Any) -> Any:
            nonlocal trace_done
            if not trace_done and frame.f_code is target_code:
                if event == "call":
                    return _pre_lock_tracer
                if event == "line":
                    trace_done = True
                    sys.settrace(None)
                    paused_before_lock.set()
                    release_worker_a.wait(timeout=2.0)
                    return None
            return None

        def _traced_worker() -> None:
            sys.settrace(_pre_lock_tracer)
            try:
                trace_counter.system_one(
                    "state-pre-lock-race",
                    questions,
                    model="kev-0.8b",
                    one_question_per_request=True,
                )
            except Exception as exc:
                worker_a_errors.append(exc)
            finally:
                sys.settrace(None)

        traced_thread = threading.Thread(target=_traced_worker)
        traced_thread.start()
        self.assertTrue(paused_before_lock.wait(timeout=2.0))
        trace_counter.mark_rolled_back("pre_lock_race")
        rollback_completed_a.set()
        release_worker_a.set()
        traced_thread.join(timeout=2.0)
        self.assertFalse(traced_thread.is_alive())
        self.assertEqual(len(worker_a_errors), 1)
        self.assertIsInstance(worker_a_errors[0], System1Unavailable)
        self.assertEqual(trace_client.calls_started_after_rollback, 0)
        self.assertEqual(trace_client.call_count, 0)
        self.assertEqual(trace_counter.calls_before_rollback, 0)
        self.assertEqual(trace_counter.system1_calls_after_rollback, 0)
        self.assertGreaterEqual(trace_counter.blocked_calls_after_rollback, 1)

        # Test B: in-flight dispatch drain blocks new callers and finishes active call before mark_rolled_back returns.
        in_flight_started = threading.Event()
        in_flight_release = threading.Event()
        drain_rollback_completed = threading.Event()

        class _InFlightDrainClient(_FakeKevClient):
            def __init__(self) -> None:
                super().__init__()
                self.calls_started_after_rollback = 0

            def system_one(
                self,
                state: Any,
                questions: Mapping[str, Mapping[str, Any]],
                *,
                model: Optional[str] = None,
                one_question_per_request: Optional[bool] = None,
            ) -> Dict[str, Any]:
                if drain_rollback_completed.is_set():
                    with self._lock:
                        self.calls_started_after_rollback += 1
                in_flight_started.set()
                in_flight_release.wait(timeout=2.0)
                return super().system_one(
                    state,
                    questions,
                    model=model,
                    one_question_per_request=one_question_per_request,
                )

        drain_client = _InFlightDrainClient()
        drain_counter = System1CallCounter(drain_client)
        in_flight_results: List[Dict[str, Any]] = []
        in_flight_errors: List[Exception] = []

        def _in_flight_worker() -> None:
            try:
                in_flight_results.append(
                    drain_counter.system_one(
                        "state-in-flight",
                        questions,
                        model="kev-0.8b",
                        one_question_per_request=True,
                    )
                )
            except Exception as exc:
                in_flight_errors.append(exc)

        in_flight_thread = threading.Thread(target=_in_flight_worker)
        in_flight_thread.start()
        self.assertTrue(in_flight_started.wait(timeout=2.0))

        def _run_drain_rollback() -> None:
            drain_counter.mark_rolled_back("in_flight_drain")
            drain_rollback_completed.set()

        drain_rb_thread = threading.Thread(target=_run_drain_rollback)
        drain_rb_thread.start()

        poll_deadline = time.monotonic() + 2.0
        while not drain_counter.is_rolled_back and time.monotonic() < poll_deadline:
            time.sleep(0.001)
        self.assertTrue(drain_counter.is_rolled_back)
        self.assertFalse(drain_rollback_completed.is_set())

        with self.assertRaises(System1Unavailable):
            drain_counter.system_one(
                "state-blocked-during-drain",
                questions,
                model="kev-0.8b",
                one_question_per_request=True,
            )
        self.assertFalse(drain_rollback_completed.is_set())

        in_flight_release.set()
        in_flight_thread.join(timeout=2.0)
        drain_rb_thread.join(timeout=2.0)
        self.assertFalse(in_flight_thread.is_alive())
        self.assertFalse(drain_rb_thread.is_alive())
        self.assertTrue(drain_rollback_completed.is_set())
        self.assertEqual(in_flight_errors, [])
        self.assertEqual(len(in_flight_results), 1)
        self.assertEqual(drain_client.calls_started_after_rollback, 0)
        self.assertEqual(drain_client.call_count, 1)
        self.assertEqual(drain_counter.calls_before_rollback, 1)
        self.assertEqual(drain_counter.system1_calls_after_rollback, 0)
        self.assertEqual(drain_counter.blocked_calls_after_rollback, 1)

        # Test C: concurrent readers execute in parallel without serializing behind a single lock.
        parallel_barrier = threading.Barrier(2, timeout=2.0)

        class _ParallelBarrierClient(_FakeKevClient):
            def system_one(
                self,
                state: Any,
                questions: Mapping[str, Mapping[str, Any]],
                *,
                model: Optional[str] = None,
                one_question_per_request: Optional[bool] = None,
            ) -> Dict[str, Any]:
                parallel_barrier.wait()
                return super().system_one(
                    state,
                    questions,
                    model=model,
                    one_question_per_request=one_question_per_request,
                )

        parallel_client = _ParallelBarrierClient()
        parallel_counter = System1CallCounter(parallel_client)
        parallel_results: List[Dict[str, Any]] = []
        parallel_errors: List[Exception] = []
        parallel_lock = threading.Lock()

        def _parallel_reader(idx: int) -> None:
            try:
                res = parallel_counter.system_one(
                    f"parallel-{idx}",
                    questions,
                    model="kev-4b",
                    one_question_per_request=True,
                )
                with parallel_lock:
                    parallel_results.append(res)
            except Exception as exc:
                with parallel_lock:
                    parallel_errors.append(exc)

        p_threads = [threading.Thread(target=_parallel_reader, args=(i,)) for i in range(2)]
        for pt in p_threads:
            pt.start()
        for pt in p_threads:
            pt.join(timeout=3.0)
            self.assertFalse(pt.is_alive())
        self.assertEqual(parallel_errors, [])
        self.assertEqual(len(parallel_results), 2)
        self.assertEqual(parallel_client.call_count, 2)
        self.assertEqual(parallel_counter.calls_before_rollback, 2)
        self.assertEqual(parallel_counter.system1_calls_after_rollback, 0)

        # Reentrant mark_rolled_back from inside client.system_one must not self-deadlock.
        class _ReentrantRollbackClient(_FakeKevClient):
            def __init__(self) -> None:
                super().__init__()
                self.counter_ref: Optional[System1CallCounter] = None

            def system_one(
                self,
                state: Any,
                questions: Mapping[str, Mapping[str, Any]],
                *,
                model: Optional[str] = None,
                one_question_per_request: Optional[bool] = None,
            ) -> Dict[str, Any]:
                if self.counter_ref is not None:
                    self.counter_ref.mark_rolled_back("reentrant_from_client")
                return super().system_one(
                    state,
                    questions,
                    model=model,
                    one_question_per_request=one_question_per_request,
                )

        reentrant_client = _ReentrantRollbackClient()
        reentrant_counter = System1CallCounter(reentrant_client)
        reentrant_client.counter_ref = reentrant_counter
        reentrant_res = reentrant_counter.system_one(
            "state-reentrant",
            questions,
            model="kev-0.8b",
            one_question_per_request=True,
        )
        self.assertEqual(reentrant_res["latency_ms"], 1.0)
        self.assertTrue(reentrant_counter.is_rolled_back)
        with self.assertRaises(System1Unavailable):
            reentrant_counter.system_one(
                "state-after-reentrant",
                questions,
                model="kev-0.8b",
                one_question_per_request=True,
            )
        self.assertEqual(reentrant_client.call_count, 1)
        self.assertEqual(reentrant_counter.calls_before_rollback, 1)
        self.assertEqual(reentrant_counter.system1_calls_after_rollback, 0)
        self.assertEqual(reentrant_counter.blocked_calls_after_rollback, 1)

        # Regression 1a: sys.settrace pausing on system_one dispatch return line + KEVH_L1_ENABLED='0' + poll_rollback().
        import inspect

        env_1a: Dict[str, str] = {ROLLBACK_ENV_VAR: "1"}
        switch_1a = RollbackSwitch(env_1a, configured_mode=MODE_ACTIVE)
        env_poll_completed_1a = threading.Event()

        class _EnvTraceClient(_FakeKevClient):
            def __init__(self) -> None:
                super().__init__()
                self.calls_started_after_rollback = 0
                self.entries_with_rollback_true: List[bool] = []
                self.counter_ref: Optional[System1CallCounter] = None

            def system_one(
                self,
                state: Any,
                questions: Mapping[str, Mapping[str, Any]],
                *,
                model: Optional[str] = None,
                one_question_per_request: Optional[bool] = None,
            ) -> Dict[str, Any]:
                with self._lock:
                    if env_poll_completed_1a.is_set():
                        self.calls_started_after_rollback += 1
                    if self.counter_ref is not None and self.counter_ref.is_rolled_back:
                        self.entries_with_rollback_true.append(True)
                return super().system_one(
                    state,
                    questions,
                    model=model,
                    one_question_per_request=one_question_per_request,
                )

        client_1a = _EnvTraceClient()
        counter_1a = System1CallCounter(client_1a, rollback_switch=switch_1a)
        client_1a.counter_ref = counter_1a

        src_lines_1a, start_lineno_1a = inspect.getsourcelines(
            System1CallCounter.system_one
        )
        dispatch_lineno_1a = next(
            start_lineno_1a + offset
            for offset, raw_line in enumerate(src_lines_1a)
            if raw_line.strip().startswith("return fn(")
        )
        paused_at_dispatch_1a = threading.Event()
        release_worker_1a = threading.Event()
        worker_errors_1a: List[Exception] = []
        traced_once_1a = False

        def _env_line_tracer(frame: Any, event: str, arg: Any) -> Any:
            nonlocal traced_once_1a
            if not traced_once_1a and frame.f_code is target_code:
                if event == "call":
                    return _env_line_tracer
                if event == "line" and frame.f_lineno == dispatch_lineno_1a:
                    traced_once_1a = True
                    sys.settrace(None)
                    paused_at_dispatch_1a.set()
                    release_worker_1a.wait(timeout=2.0)
                    return None
                return _env_line_tracer
            return None

        def _env_traced_worker() -> None:
            sys.settrace(_env_line_tracer)
            try:
                counter_1a.system_one(
                    "state-env-dispatch-line",
                    questions,
                    model="kev-0.8b",
                    one_question_per_request=True,
                )
            except Exception as exc:
                worker_errors_1a.append(exc)
            finally:
                sys.settrace(None)

        thread_1a = threading.Thread(target=_env_traced_worker)
        thread_1a.start()
        self.assertTrue(paused_at_dispatch_1a.wait(timeout=2.0))
        env_1a[ROLLBACK_ENV_VAR] = "0"
        self.assertTrue(counter_1a.poll_rollback())
        env_poll_completed_1a.set()
        release_worker_1a.set()
        thread_1a.join(timeout=2.0)
        self.assertFalse(thread_1a.is_alive())
        self.assertEqual(len(worker_errors_1a), 1)
        self.assertIsInstance(worker_errors_1a[0], System1Unavailable)
        self.assertEqual(client_1a.calls_started_after_rollback, 0)
        self.assertEqual(client_1a.entries_with_rollback_true, [])
        self.assertEqual(client_1a.call_count, 0)
        self.assertEqual(counter_1a.calls_before_rollback, 0)
        self.assertEqual(counter_1a.system1_calls_after_rollback, 0)
        self.assertEqual(counter_1a.blocked_calls_after_rollback, 1)

        # Regression 1b: sys.settrace pausing at _enter_dispatch 'return' event drains pre-rollback permit before poll_rollback() returns True.
        for latch_mode in (True, False):
            env_1b: Dict[str, str] = {ROLLBACK_ENV_VAR: "1"}
            switch_1b = RollbackSwitch(env_1b, configured_mode=MODE_ACTIVE)
            poll_completed_1b = threading.Event()

            class _EnvDrainPermitClient(_FakeKevClient):
                def __init__(self) -> None:
                    super().__init__()
                    self.calls_started_after_poll_completion = 0

                def system_one(
                    self,
                    state: Any,
                    questions: Mapping[str, Mapping[str, Any]],
                    *,
                    model: Optional[str] = None,
                    one_question_per_request: Optional[bool] = None,
                ) -> Dict[str, Any]:
                    if poll_completed_1b.is_set():
                        with self._lock:
                            self.calls_started_after_poll_completion += 1
                    return super().system_one(
                        state,
                        questions,
                        model=model,
                        one_question_per_request=one_question_per_request,
                    )

            client_1b = _EnvDrainPermitClient()
            counter_1b = System1CallCounter(
                client_1b,
                rollback_switch=switch_1b,
                latch_rollback=latch_mode,
            )
            enter_code_1b = System1CallCounter._enter_dispatch.__code__
            paused_after_permit_1b = threading.Event()
            release_permit_worker_1b = threading.Event()
            worker_results_1b: List[Dict[str, Any]] = []
            worker_errors_1b: List[Exception] = []
            traced_permit_1b = False

            def _permit_return_tracer(frame: Any, event: str, arg: Any) -> Any:
                nonlocal traced_permit_1b
                if not traced_permit_1b and frame.f_code is enter_code_1b:
                    if event == "call":
                        return _permit_return_tracer
                    if event == "return":
                        traced_permit_1b = True
                        sys.settrace(None)
                        paused_after_permit_1b.set()
                        release_permit_worker_1b.wait(timeout=2.0)
                        return None
                    return _permit_return_tracer
                return None

            def _permit_traced_worker() -> None:
                sys.settrace(_permit_return_tracer)
                try:
                    worker_results_1b.append(
                        counter_1b.system_one(
                            "state-after-permit",
                            questions,
                            model="kev-0.8b",
                            one_question_per_request=True,
                        )
                    )
                except Exception as exc:
                    worker_errors_1b.append(exc)
                finally:
                    sys.settrace(None)

            worker_thread_1b = threading.Thread(target=_permit_traced_worker)
            worker_thread_1b.start()
            self.assertTrue(paused_after_permit_1b.wait(timeout=2.0))

            env_1b[ROLLBACK_ENV_VAR] = "0"
            poll_outcomes_1b: List[bool] = []

            def _run_env_poll() -> None:
                poll_outcomes_1b.append(counter_1b.poll_rollback())
                poll_completed_1b.set()

            poll_thread_1b = threading.Thread(target=_run_env_poll)
            poll_thread_1b.start()

            drain_wait_deadline = time.monotonic() + 2.0
            while time.monotonic() < drain_wait_deadline:
                with counter_1b._cond:
                    draining_now = counter_1b._draining_writers > 0
                if draining_now:
                    break
                time.sleep(0.001)
            self.assertTrue(counter_1b.is_rolled_back)
            self.assertFalse(poll_completed_1b.is_set())

            with self.assertRaises(System1Unavailable):
                counter_1b.system_one(
                    "state-blocked-while-env-draining",
                    questions,
                    model="kev-0.8b",
                    one_question_per_request=True,
                )
            self.assertFalse(poll_completed_1b.is_set())

            release_permit_worker_1b.set()
            worker_thread_1b.join(timeout=2.0)
            poll_thread_1b.join(timeout=2.0)
            self.assertFalse(worker_thread_1b.is_alive())
            self.assertFalse(poll_thread_1b.is_alive())
            self.assertTrue(poll_completed_1b.is_set())
            self.assertEqual(poll_outcomes_1b, [True])
            self.assertEqual(worker_errors_1b, [])
            self.assertEqual(len(worker_results_1b), 1)
            self.assertEqual(client_1b.calls_started_after_poll_completion, 0)
            self.assertEqual(client_1b.call_count, 1)
            self.assertEqual(counter_1b.calls_before_rollback, 1)
            self.assertEqual(counter_1b.system1_calls_after_rollback, 0)
            self.assertEqual(counter_1b.blocked_calls_after_rollback, 1)

        # Regression 2a: concurrent reentrant mark_rolled_back() across Barrier(2) before and after rollback does not deadlock.
        entry_barrier_2a = threading.Barrier(2, timeout=2.0)
        exit_barrier_2a = threading.Barrier(2, timeout=2.0)

        class _DualReentrantRollbackClient(_FakeKevClient):
            def __init__(self) -> None:
                super().__init__()
                self.counter_ref: Optional[System1CallCounter] = None

            def system_one(
                self,
                state: Any,
                questions: Mapping[str, Mapping[str, Any]],
                *,
                model: Optional[str] = None,
                one_question_per_request: Optional[bool] = None,
            ) -> Dict[str, Any]:
                entry_barrier_2a.wait()
                assert self.counter_ref is not None
                self.counter_ref.mark_rolled_back("concurrent_reentrant_mark")
                exit_barrier_2a.wait()
                return super().system_one(
                    state,
                    questions,
                    model=model,
                    one_question_per_request=one_question_per_request,
                )

        dual_client_2a = _DualReentrantRollbackClient()
        dual_counter_2a = System1CallCounter(dual_client_2a)
        dual_client_2a.counter_ref = dual_counter_2a
        dual_results_2a: List[Dict[str, Any]] = []
        dual_errors_2a: List[Exception] = []
        dual_lock_2a = threading.Lock()

        def _dual_reentrant_worker(idx: int) -> None:
            try:
                res = dual_counter_2a.system_one(
                    f"dual-reentrant-{idx}",
                    questions,
                    model="kev-4b",
                    one_question_per_request=True,
                )
                with dual_lock_2a:
                    dual_results_2a.append(res)
            except Exception as exc:
                with dual_lock_2a:
                    dual_errors_2a.append(exc)

        t0_2a = time.monotonic()
        dual_threads_2a = [
            threading.Thread(target=_dual_reentrant_worker, args=(i,))
            for i in range(2)
        ]
        for dt in dual_threads_2a:
            dt.start()
        for dt in dual_threads_2a:
            dt.join(timeout=1.0)
            self.assertFalse(dt.is_alive())
        self.assertLess(time.monotonic() - t0_2a, 1.0)
        self.assertEqual(dual_errors_2a, [])
        self.assertEqual(len(dual_results_2a), 2)
        self.assertTrue(dual_counter_2a.is_rolled_back)
        self.assertEqual(dual_client_2a.call_count, 2)
        self.assertEqual(dual_counter_2a.calls_before_rollback, 2)
        self.assertEqual(dual_counter_2a.system1_calls_after_rollback, 0)
        with self.assertRaises(System1Unavailable):
            dual_counter_2a.system_one(
                "dual-reentrant-after",
                questions,
                model="kev-4b",
                one_question_per_request=True,
            )
        self.assertEqual(dual_client_2a.call_count, 2)
        self.assertEqual(dual_counter_2a.system1_calls_after_rollback, 0)
        self.assertEqual(dual_counter_2a.blocked_calls_after_rollback, 1)

        # Regression 2b: concurrent reentrant poll_rollback() with KEVH_L1_ENABLED='0' across Barrier(2) does not deadlock.
        env_2b: Dict[str, str] = {ROLLBACK_ENV_VAR: "1"}
        switch_2b = RollbackSwitch(env_2b, configured_mode=MODE_ACTIVE)
        entry_barrier_2b = threading.Barrier(2, timeout=2.0)
        exit_barrier_2b = threading.Barrier(2, timeout=2.0)
        reentrant_polls_2b: List[bool] = []

        class _DualReentrantPollClient(_FakeKevClient):
            def __init__(self) -> None:
                super().__init__()
                self.counter_ref: Optional[System1CallCounter] = None

            def system_one(
                self,
                state: Any,
                questions: Mapping[str, Mapping[str, Any]],
                *,
                model: Optional[str] = None,
                one_question_per_request: Optional[bool] = None,
            ) -> Dict[str, Any]:
                entry_barrier_2b.wait()
                env_2b[ROLLBACK_ENV_VAR] = "0"
                assert self.counter_ref is not None
                polled = self.counter_ref.poll_rollback()
                with self._lock:
                    reentrant_polls_2b.append(polled)
                exit_barrier_2b.wait()
                return super().system_one(
                    state,
                    questions,
                    model=model,
                    one_question_per_request=one_question_per_request,
                )

        dual_client_2b = _DualReentrantPollClient()
        dual_counter_2b = System1CallCounter(
            dual_client_2b,
            rollback_switch=switch_2b,
        )
        dual_client_2b.counter_ref = dual_counter_2b
        dual_errors_2b: List[Exception] = []

        def _dual_env_reentrant_worker(idx: int) -> None:
            try:
                dual_counter_2b.system_one(
                    f"dual-env-reentrant-{idx}",
                    questions,
                    model="kev-0.8b",
                    one_question_per_request=True,
                )
            except Exception as exc:
                dual_errors_2b.append(exc)

        dual_threads_2b = [
            threading.Thread(target=_dual_env_reentrant_worker, args=(i,))
            for i in range(2)
        ]
        for dt in dual_threads_2b:
            dt.start()
        for dt in dual_threads_2b:
            dt.join(timeout=1.0)
            self.assertFalse(dt.is_alive())
        self.assertEqual(dual_errors_2b, [])
        self.assertEqual(reentrant_polls_2b, [True, True])
        self.assertEqual(dual_counter_2b.calls_before_rollback, 2)
        self.assertEqual(dual_counter_2b.system1_calls_after_rollback, 0)

        # Regression 3: drain_timeout validation and bounded drain wait on stalled client.
        for bad_timeout in (0, 0.0, -0.5, float("nan"), float("inf"), True, "5.0"):
            with self.assertRaises(ContractViolation):
                System1CallCounter(
                    _FakeKevClient(),
                    drain_timeout=bad_timeout,  # type: ignore[arg-type]
                )

        stalled_entered = threading.Event()
        stalled_release = threading.Event()

        class _StalledDrainClient(_FakeKevClient):
            def system_one(
                self,
                state: Any,
                questions: Mapping[str, Mapping[str, Any]],
                *,
                model: Optional[str] = None,
                one_question_per_request: Optional[bool] = None,
            ) -> Dict[str, Any]:
                stalled_entered.set()
                stalled_release.wait(timeout=2.0)
                return super().system_one(
                    state,
                    questions,
                    model=model,
                    one_question_per_request=one_question_per_request,
                )

        stalled_client = _StalledDrainClient()
        bounded_counter = System1CallCounter(stalled_client, drain_timeout=0.05)
        self.assertEqual(bounded_counter.drain_timeout, 0.05)

        def _stalled_worker() -> None:
            bounded_counter.system_one(
                "state-stalled",
                questions,
                model="kev-0.8b",
                one_question_per_request=True,
            )

        stalled_thread = threading.Thread(target=_stalled_worker)
        stalled_thread.start()
        self.assertTrue(stalled_entered.wait(timeout=2.0))
        t_drain_start = time.monotonic()
        bounded_counter.mark_rolled_back("bounded_drain_timeout")
        drain_elapsed = time.monotonic() - t_drain_start
        self.assertLess(drain_elapsed, 0.5)
        with self.assertRaises(System1Unavailable):
            bounded_counter.system_one(
                "state-after-bounded-drain",
                questions,
                model="kev-0.8b",
                one_question_per_request=True,
            )
        stalled_release.set()
        stalled_thread.join(timeout=2.0)
        self.assertFalse(stalled_thread.is_alive())
        self.assertEqual(bounded_counter.system1_calls_after_rollback, 0)
        self.assertEqual(bounded_counter.blocked_calls_after_rollback, 1)
        self.assertEqual(len(bounded_counter._unstarted_permits), 0)
        self.assertEqual(len(counter._unstarted_permits), 0)

        # Regression 4a: unstarted permit paused at _enter_dispatch 'return' until AFTER rollback returns is atomically revoked.
        enter_code_4 = System1CallCounter._enter_dispatch.__code__

        def _verify_post_return_revocation(
            mode_kind: str,
            configured_timeout: Optional[float],
            latch_flag: bool,
        ) -> None:
            env_4a: Dict[str, str] = {ROLLBACK_ENV_VAR: "1"}
            switch_4a = RollbackSwitch(env_4a, configured_mode=MODE_ACTIVE)
            rb_returned_4a = threading.Event()

            class _PostReturnAuditClient(_FakeKevClient):
                def __init__(self) -> None:
                    super().__init__()
                    self.starts_after_return = 0

                def system_one(
                    self,
                    state: Any,
                    questions: Mapping[str, Mapping[str, Any]],
                    *,
                    model: Optional[str] = None,
                    one_question_per_request: Optional[bool] = None,
                ) -> Dict[str, Any]:
                    if rb_returned_4a.is_set():
                        with self._lock:
                            self.starts_after_return += 1
                    return super().system_one(
                        state,
                        questions,
                        model=model,
                        one_question_per_request=one_question_per_request,
                    )

            client_4a = _PostReturnAuditClient()
            if configured_timeout is None:
                counter_4a = System1CallCounter(
                    client_4a,
                    rollback_switch=switch_4a,
                    latch_rollback=latch_flag,
                )
                self.assertEqual(counter_4a.drain_timeout, 5.0)
            else:
                counter_4a = System1CallCounter(
                    client_4a,
                    rollback_switch=switch_4a,
                    latch_rollback=latch_flag,
                    drain_timeout=configured_timeout,
                )

            paused_4a = threading.Event()
            release_4a = threading.Event()
            worker_results_4a: List[Dict[str, Any]] = []
            worker_errors_4a: List[Exception] = []
            traced_4a = False

            def _return_tracer_4a(frame: Any, event: str, arg: Any) -> Any:
                nonlocal traced_4a
                if not traced_4a and frame.f_code is enter_code_4:
                    if event == "call":
                        return _return_tracer_4a
                    if event == "return":
                        traced_4a = True
                        sys.settrace(None)
                        paused_4a.set()
                        release_4a.wait(timeout=10.0)
                        return None
                    return _return_tracer_4a
                return None

            def _paused_worker_4a() -> None:
                sys.settrace(_return_tracer_4a)
                try:
                    worker_results_4a.append(
                        counter_4a.system_one(
                            f"state-revoked-{mode_kind}",
                            questions,
                            model="kev-0.8b",
                            one_question_per_request=True,
                        )
                    )
                except Exception as exc:
                    worker_errors_4a.append(exc)
                finally:
                    sys.settrace(None)

            worker_4a = threading.Thread(target=_paused_worker_4a)
            worker_4a.start()
            self.assertTrue(paused_4a.wait(timeout=2.0))
            self.assertEqual(client_4a.call_count, 0)

            if mode_kind == "poll":
                env_4a[ROLLBACK_ENV_VAR] = "0"
                self.assertTrue(counter_4a.poll_rollback())
            else:
                counter_4a.mark_rolled_back("timeout_revoke_manual")
            rb_returned_4a.set()

            release_4a.set()
            worker_4a.join(timeout=2.0)
            self.assertFalse(worker_4a.is_alive())
            self.assertEqual(worker_results_4a, [])
            self.assertEqual(len(worker_errors_4a), 1)
            self.assertIsInstance(worker_errors_4a[0], System1Unavailable)
            self.assertEqual(client_4a.starts_after_return, 0)
            self.assertEqual(client_4a.call_count, 0)
            self.assertEqual(counter_4a.calls_before_rollback, 0)
            self.assertEqual(counter_4a.system1_calls_after_rollback, 0)
            self.assertEqual(counter_4a.blocked_calls_after_rollback, 1)
            self.assertEqual(len(counter_4a._unstarted_permits), 0)

        _verify_post_return_revocation("poll", 0.05, True)
        _verify_post_return_revocation("poll", 0.05, False)
        _verify_post_return_revocation("mark", 0.05, True)
        _verify_post_return_revocation("poll", None, True)

        # Regression 4b: composite stalled in-flight Worker A + unstarted paused Worker B under drain_timeout=0.05.
        env_4b: Dict[str, str] = {ROLLBACK_ENV_VAR: "1"}
        switch_4b = RollbackSwitch(env_4b, configured_mode=MODE_ACTIVE)
        worker_a_entered_4b = threading.Event()
        release_worker_a_4b = threading.Event()
        worker_b_paused_4b = threading.Event()
        release_worker_b_4b = threading.Event()
        poll_returned_4b = threading.Event()

        class _CompositeDrainClient(_FakeKevClient):
            def __init__(self) -> None:
                super().__init__()
                self.starts_after_return = 0
                self.entered_states: List[Any] = []

            def system_one(
                self,
                state: Any,
                questions: Mapping[str, Mapping[str, Any]],
                *,
                model: Optional[str] = None,
                one_question_per_request: Optional[bool] = None,
            ) -> Dict[str, Any]:
                with self._lock:
                    self.entered_states.append(state)
                    if poll_returned_4b.is_set():
                        self.starts_after_return += 1
                if state == "worker-a-stalled":
                    worker_a_entered_4b.set()
                    release_worker_a_4b.wait(timeout=2.0)
                return super().system_one(
                    state,
                    questions,
                    model=model,
                    one_question_per_request=one_question_per_request,
                )

        client_4b = _CompositeDrainClient()
        counter_4b = System1CallCounter(
            client_4b,
            rollback_switch=switch_4b,
            drain_timeout=0.05,
        )
        worker_a_results_4b: List[Dict[str, Any]] = []
        worker_a_errors_4b: List[Exception] = []
        worker_b_results_4b: List[Dict[str, Any]] = []
        worker_b_errors_4b: List[Exception] = []
        traced_b_4b = False

        def _worker_a_fn() -> None:
            try:
                worker_a_results_4b.append(
                    counter_4b.system_one(
                        "worker-a-stalled",
                        questions,
                        model="kev-0.8b",
                        one_question_per_request=True,
                    )
                )
            except Exception as exc:
                worker_a_errors_4b.append(exc)

        def _return_tracer_4b(frame: Any, event: str, arg: Any) -> Any:
            nonlocal traced_b_4b
            if not traced_b_4b and frame.f_code is enter_code_4:
                if event == "call":
                    return _return_tracer_4b
                if event == "return":
                    traced_b_4b = True
                    sys.settrace(None)
                    worker_b_paused_4b.set()
                    release_worker_b_4b.wait(timeout=2.0)
                    return None
                return _return_tracer_4b
            return None

        def _worker_b_fn() -> None:
            sys.settrace(_return_tracer_4b)
            try:
                worker_b_results_4b.append(
                    counter_4b.system_one(
                        "worker-b-unstarted",
                        questions,
                        model="kev-0.8b",
                        one_question_per_request=True,
                    )
                )
            except Exception as exc:
                worker_b_errors_4b.append(exc)
            finally:
                sys.settrace(None)

        thread_a_4b = threading.Thread(target=_worker_a_fn)
        thread_b_4b = threading.Thread(target=_worker_b_fn)
        thread_a_4b.start()
        self.assertTrue(worker_a_entered_4b.wait(timeout=2.0))
        thread_b_4b.start()
        self.assertTrue(worker_b_paused_4b.wait(timeout=2.0))
        self.assertEqual(client_4b.entered_states, ["worker-a-stalled"])

        env_4b[ROLLBACK_ENV_VAR] = "0"
        t_comp_start = time.monotonic()
        self.assertTrue(counter_4b.poll_rollback())
        self.assertLess(time.monotonic() - t_comp_start, 0.5)
        poll_returned_4b.set()

        release_worker_b_4b.set()
        release_worker_a_4b.set()
        thread_b_4b.join(timeout=2.0)
        thread_a_4b.join(timeout=2.0)
        self.assertFalse(thread_b_4b.is_alive())
        self.assertFalse(thread_a_4b.is_alive())

        self.assertEqual(worker_a_errors_4b, [])
        self.assertEqual(len(worker_a_results_4b), 1)
        self.assertEqual(worker_b_results_4b, [])
        self.assertEqual(len(worker_b_errors_4b), 1)
        self.assertIsInstance(worker_b_errors_4b[0], System1Unavailable)
        self.assertEqual(client_4b.starts_after_return, 0)
        self.assertEqual(client_4b.entered_states, ["worker-a-stalled"])
        self.assertEqual(client_4b.call_count, 1)
        self.assertEqual(counter_4b.calls_before_rollback, 1)
        self.assertEqual(counter_4b.system1_calls_after_rollback, 0)
        self.assertEqual(counter_4b.blocked_calls_after_rollback, 1)
        self.assertEqual(len(counter_4b._unstarted_permits), 0)

        # Regression 5a: sys.setprofile audit proves zero c_call/c_return events in system_one between _enter_dispatch return and client entry.
        s1_code_5 = System1CallCounter.system_one.__code__
        abort_code_5 = System1CallCounter._abort_revoked_dispatch.__code__
        exit_code_5 = System1CallCounter._exit_dispatch.__code__
        probe_client_5 = _FakeKevClient()
        probe_counter_5 = System1CallCounter(probe_client_5)
        probe_client_code_5 = _FakeKevClient.system_one.__code__
        probe_pre_client_events_5: List[Any] = []
        probe_post_enter_s1_events_5: List[Any] = []
        probe_enter_returned_5 = False
        probe_client_entered_5 = False

        def _probe_profiler_5(frame: Any, event: str, arg: Any) -> None:
            nonlocal probe_enter_returned_5, probe_client_entered_5
            if probe_client_entered_5:
                return
            if frame.f_code is probe_client_code_5 and event == "call":
                probe_client_entered_5 = True
                return
            arg_name = (
                getattr(arg, "__name__", repr(arg))
                if event.startswith("c_")
                else None
            )
            caller_code = frame.f_back.f_code if frame.f_back is not None else None
            probe_pre_client_events_5.append(
                (frame.f_code, caller_code, event, arg_name)
            )
            if probe_enter_returned_5 and frame.f_code is s1_code_5:
                probe_post_enter_s1_events_5.append((event, arg_name))
            if frame.f_code is enter_code_4 and event == "return":
                probe_enter_returned_5 = True

        def _run_probe_5() -> None:
            sys.setprofile(_probe_profiler_5)
            try:
                probe_counter_5.system_one(
                    "state-profile-probe",
                    questions,
                    model="kev-0.8b",
                    one_question_per_request=True,
                )
            finally:
                sys.setprofile(None)

        probe_thread_5 = threading.Thread(target=_run_probe_5)
        probe_thread_5.start()
        probe_thread_5.join(timeout=2.0)
        self.assertFalse(probe_thread_5.is_alive())
        self.assertTrue(probe_enter_returned_5)
        self.assertTrue(probe_client_entered_5)
        self.assertEqual(probe_client_5.call_count, 1)
        self.assertGreater(len(probe_pre_client_events_5), 0)
        self.assertEqual(
            probe_pre_client_events_5[-1],
            (enter_code_4, s1_code_5, "return", None),
        )
        self.assertEqual(probe_post_enter_s1_events_5, [])
        probe_c_returns_5 = [
            ev for ev in probe_pre_client_events_5 if ev[2] == "c_return"
        ]
        self.assertGreater(len(probe_c_returns_5), 0)
        (
            last_c_ret_code_5,
            last_c_ret_caller_5,
            _,
            last_c_ret_name_5,
        ) = probe_c_returns_5[-1]
        self.assertIs(last_c_ret_caller_5, enter_code_4)

        # Regression 5b: sys.setprofile pausing at final pre-client profile events (_enter_dispatch 'return' and final 'c_return') revokes permit before rollback returns.
        def _verify_profile_post_return_revocation_5(
            hook_kind: str,
            mode_kind: str,
            configured_timeout: Optional[float],
        ) -> None:
            env_5: Dict[str, str] = {ROLLBACK_ENV_VAR: "1"}
            switch_5 = RollbackSwitch(env_5, configured_mode=MODE_ACTIVE)
            rb_returned_5 = threading.Event()

            class _ProfileAuditClient(_FakeKevClient):
                def __init__(self) -> None:
                    super().__init__()
                    self.starts_after_return = 0

                def system_one(
                    self,
                    state: Any,
                    questions: Mapping[str, Mapping[str, Any]],
                    *,
                    model: Optional[str] = None,
                    one_question_per_request: Optional[bool] = None,
                ) -> Dict[str, Any]:
                    if rb_returned_5.is_set():
                        with self._lock:
                            self.starts_after_return += 1
                    return super().system_one(
                        state,
                        questions,
                        model=model,
                        one_question_per_request=one_question_per_request,
                    )

            client_5 = _ProfileAuditClient()
            client_code_5 = _ProfileAuditClient.system_one.__code__
            if configured_timeout is None:
                counter_5 = System1CallCounter(
                    client_5,
                    rollback_switch=switch_5,
                )
                self.assertEqual(counter_5.drain_timeout, 5.0)
            else:
                counter_5 = System1CallCounter(
                    client_5,
                    rollback_switch=switch_5,
                    drain_timeout=configured_timeout,
                )

            paused_5 = threading.Event()
            release_5 = threading.Event()
            worker_results_5: List[Dict[str, Any]] = []
            worker_errors_5: List[Exception] = []
            post_enter_s1_c_events_5: List[Any] = []
            hooked_5 = False
            enter_returned_5 = False
            outcome_entered_5 = False

            def _adversarial_profiler_5(
                frame: Any, event: str, arg: Any
            ) -> None:
                nonlocal hooked_5, enter_returned_5, outcome_entered_5
                if frame.f_code in (
                    client_code_5,
                    abort_code_5,
                    exit_code_5,
                ) and event == "call":
                    outcome_entered_5 = True
                if (
                    enter_returned_5
                    and not outcome_entered_5
                    and frame.f_code is s1_code_5
                    and event in ("c_call", "c_return")
                ):
                    post_enter_s1_c_events_5.append(
                        (event, getattr(arg, "__name__", repr(arg)))
                    )
                if frame.f_code is enter_code_4 and event == "return":
                    enter_returned_5 = True
                if hooked_5:
                    return
                should_pause = False
                if (
                    hook_kind == "enter_return"
                    and frame.f_code is enter_code_4
                    and event == "return"
                ):
                    should_pause = True
                elif (
                    hook_kind == "final_c_return"
                    and event == "c_return"
                    and frame.f_code is last_c_ret_code_5
                    and frame.f_back is not None
                    and frame.f_back.f_code is last_c_ret_caller_5
                    and getattr(arg, "__name__", None) == last_c_ret_name_5
                ):
                    should_pause = True
                if should_pause:
                    hooked_5 = True
                    paused_5.set()
                    release_5.wait(timeout=10.0)

            def _profiled_worker_5() -> None:
                sys.setprofile(_adversarial_profiler_5)
                try:
                    worker_results_5.append(
                        counter_5.system_one(
                            f"state-profile-{hook_kind}-{mode_kind}",
                            questions,
                            model="kev-0.8b",
                            one_question_per_request=True,
                        )
                    )
                except Exception as exc:
                    worker_errors_5.append(exc)
                finally:
                    sys.setprofile(None)

            worker_5 = threading.Thread(target=_profiled_worker_5)
            worker_5.start()
            self.assertTrue(paused_5.wait(timeout=2.0))
            self.assertEqual(client_5.call_count, 0)

            if mode_kind == "poll":
                env_5[ROLLBACK_ENV_VAR] = "0"
                self.assertTrue(counter_5.poll_rollback())
            else:
                counter_5.mark_rolled_back("profile_timeout_revoke_manual")
            rb_returned_5.set()

            release_5.set()
            worker_5.join(timeout=2.0)
            self.assertFalse(worker_5.is_alive())
            self.assertTrue(enter_returned_5)
            self.assertEqual(post_enter_s1_c_events_5, [])
            self.assertEqual(worker_results_5, [])
            self.assertEqual(len(worker_errors_5), 1)
            self.assertIsInstance(worker_errors_5[0], System1Unavailable)
            self.assertEqual(client_5.starts_after_return, 0)
            self.assertEqual(client_5.call_count, 0)
            self.assertEqual(counter_5.calls_before_rollback, 0)
            self.assertEqual(counter_5.system1_calls_after_rollback, 0)
            self.assertEqual(counter_5.blocked_calls_after_rollback, 1)
            self.assertEqual(len(counter_5._unstarted_permits), 0)

        for hook_target_5 in ("enter_return", "final_c_return"):
            _verify_profile_post_return_revocation_5(hook_target_5, "poll", 0.05)
            _verify_profile_post_return_revocation_5(hook_target_5, "mark", 0.05)
            _verify_profile_post_return_revocation_5(hook_target_5, "poll", None)

        # Regression 6a: str-subclass keyword normalization eliminates post-_enter_dispatch __eq__/__hash__ profile window.
        import mcts_engine.rollback as rollback_mod

        class _ProfiledKeyword(str):
            __hash__ = str.__hash__

            def __new__(cls, value: str) -> _ProfiledKeyword:
                obj = super().__new__(cls, value)
                obj.all_eq_calls: List[Any] = []
                obj.in_counter_eq_calls: List[Any] = []
                obj.post_enter_eq_calls: List[Any] = []
                obj.in_counter = False
                obj.after_enter = False
                return obj

            def __eq__(self, other: object) -> bool:
                self.all_eq_calls.append(other)
                if self.in_counter:
                    self.in_counter_eq_calls.append(other)
                if self.after_enter:
                    self.post_enter_eq_calls.append(other)
                return str.__eq__(self, other)

        class _HostileKeyword(str):
            def __new__(
                cls,
                value: str,
                *,
                armed: bool = True,
            ) -> _HostileKeyword:
                obj = super().__new__(cls, value)
                obj.armed = armed
                return obj

            def __str__(self) -> str:
                raise AssertionError("unexpected _HostileKeyword.__str__")

            def __getitem__(self, item: Any) -> str:
                raise AssertionError("unexpected _HostileKeyword.__getitem__")

            def __hash__(self) -> int:
                if self.armed:
                    raise AssertionError("unexpected _HostileKeyword.__hash__")
                return str.__hash__(self)

            def __eq__(self, other: object) -> bool:
                if self.armed:
                    raise AssertionError("unexpected _HostileKeyword.__eq__")
                return str.__eq__(self, other)

        class _RawSinglePairMapping(Mapping[str, Any]):
            def __init__(self, raw_key: str, value: Any) -> None:
                self._raw_key = raw_key
                self._value = value

            def __getitem__(self, key: str) -> Any:
                if key is self._raw_key:
                    return self._value
                raise KeyError(key)

            def __iter__(self) -> Any:
                yield self._raw_key

            def __len__(self) -> int:
                return 1

            def items(self) -> Any:
                return ((self._raw_key, self._value),)

        direct_hostile_6 = _HostileKeyword("timeout", armed=True)
        norm_direct_6 = rollback_mod._normalize_exact_kwarg_key(direct_hostile_6)
        self.assertIs(type(norm_direct_6), str)
        self.assertEqual(norm_direct_6, "timeout")
        filtered_direct_6 = rollback_mod._filter_supported_kwargs(
            _TimeoutAwareKevClient().system_one,
            _RawSinglePairMapping(direct_hostile_6, 3.5),
        )
        self.assertEqual(filtered_direct_6, {"timeout": 3.5})
        for fk_6 in filtered_direct_6.keys():
            self.assertIs(type(fk_6), str)

        class _VarKwProfileClient(_FakeKevClient):
            def __init__(self) -> None:
                super().__init__()
                self.received_extra_kwargs: List[Dict[str, Any]] = []
                self.starts_after_return = 0
                self.rb_returned_event: Optional[threading.Event] = None

            def system_one(
                self,
                state: Any,
                questions: Mapping[str, Mapping[str, Any]],
                *,
                model: Optional[str] = None,
                one_question_per_request: Optional[bool] = None,
                **extra_kwargs: Any,
            ) -> Dict[str, Any]:
                with self._lock:
                    if (
                        self.rb_returned_event is not None
                        and self.rb_returned_event.is_set()
                    ):
                        self.starts_after_return += 1
                    self.received_extra_kwargs.append(dict(extra_kwargs))
                return super().system_one(
                    state,
                    questions,
                    model=model,
                    one_question_per_request=one_question_per_request,
                )

        # (a) Named timeout client profile audit with _ProfiledKeyword("timeout")
        named_audit_client_6 = _TimeoutAwareKevClient()
        named_audit_counter_6 = System1CallCounter(named_audit_client_6)
        named_client_code_6 = _TimeoutAwareKevClient.system_one.__code__
        kw_named_6 = _ProfiledKeyword("timeout")
        between_named_6: List[Any] = []
        named_flags_6 = [False, False]

        def _audit_named_profiler_6(frame: Any, event: str, arg: Any) -> None:
            if frame.f_code is s1_code_5 and event == "call":
                kw_named_6.in_counter = True
            if named_flags_6[1]:
                return
            if frame.f_code is named_client_code_6 and event == "call":
                named_flags_6[1] = True
                return
            if named_flags_6[0]:
                arg_desc = (
                    getattr(arg, "__name__", repr(arg))
                    if event.startswith("c_")
                    else None
                )
                between_named_6.append((frame.f_code.co_name, event, arg_desc))
            if frame.f_code is enter_code_4 and event == "return":
                named_flags_6[0] = True
                kw_named_6.after_enter = True

        sys.setprofile(_audit_named_profiler_6)
        try:
            named_audit_counter_6.system_one(
                "kw-audit",
                questions,
                model="kev-0.8b",
                one_question_per_request=True,
                **{kw_named_6: 1.25},
            )
        finally:
            sys.setprofile(None)

        self.assertEqual(named_flags_6, [True, True])
        self.assertEqual(between_named_6, [])
        self.assertEqual(len(kw_named_6.in_counter_eq_calls), 0)
        self.assertEqual(len(kw_named_6.post_enter_eq_calls), 0)
        self.assertEqual(named_audit_client_6.received_timeouts, [1.25])

        # (b) **extra_kwargs client profile audit with _ProfiledKeyword("timeout") and _HostileKeyword("custom")
        varkw_audit_client_6 = _VarKwProfileClient()
        varkw_audit_counter_6 = System1CallCounter(varkw_audit_client_6)
        varkw_client_code_6 = _VarKwProfileClient.system_one.__code__
        kw_var_6 = _ProfiledKeyword("timeout")
        hostile_var_6 = _HostileKeyword("custom", armed=False)
        between_varkw_6: List[Any] = []
        varkw_flags_6 = [False, False]

        def _audit_varkw_profiler_6(frame: Any, event: str, arg: Any) -> None:
            if frame.f_code is s1_code_5 and event == "call":
                kw_var_6.in_counter = True
                hostile_var_6.armed = True
            if varkw_flags_6[1]:
                return
            if frame.f_code is varkw_client_code_6 and event == "call":
                varkw_flags_6[1] = True
                return
            if varkw_flags_6[0]:
                arg_desc = (
                    getattr(arg, "__name__", repr(arg))
                    if event.startswith("c_")
                    else None
                )
                between_varkw_6.append((frame.f_code.co_name, event, arg_desc))
            if frame.f_code is enter_code_4 and event == "return":
                varkw_flags_6[0] = True
                kw_var_6.after_enter = True

        sys.setprofile(_audit_varkw_profiler_6)
        try:
            varkw_audit_counter_6.system_one(
                "kw-audit-var",
                questions,
                model="kev-0.8b",
                one_question_per_request=True,
                **{kw_var_6: 1.25, hostile_var_6: "custom-payload"},
            )
        finally:
            sys.setprofile(None)

        self.assertEqual(varkw_flags_6, [True, True])
        self.assertEqual(between_varkw_6, [])
        self.assertTrue(hostile_var_6.armed)
        self.assertEqual(len(kw_var_6.in_counter_eq_calls), 0)
        self.assertEqual(len(kw_var_6.post_enter_eq_calls), 0)
        self.assertEqual(
            varkw_audit_client_6.received_extra_kwargs,
            [{"timeout": 1.25, "custom": "custom-payload"}],
        )
        for recv_k_6 in varkw_audit_client_6.received_extra_kwargs[0].keys():
            self.assertIs(type(recv_k_6), str)

        # Duplicate / reserved keyword smuggling via lying str subclass is rejected with TypeError before _enter_dispatch.
        class _LyingDupKeyword(str):
            __hash__ = str.__hash__

            def __eq__(self, other: object) -> bool:
                return False

        dup_client_6 = _VarKwProfileClient()
        dup_counter_6 = System1CallCounter(dup_client_6)
        with self.assertRaises(TypeError):
            dup_counter_6.system_one(
                "kw-dup-extra",
                questions,
                **{"timeout": 1.0, _LyingDupKeyword("timeout"): 2.0},
            )
        with self.assertRaises(TypeError):
            dup_counter_6.system_one(
                "kw-dup-reserved",
                questions,
                model="kev-0.8b",
                **{_LyingDupKeyword("model"): "kev-4b"},
            )
        with self.assertRaises(TypeError):
            dup_counter_6.system_one(
                "kw-dup-pos",
                questions,
                **{_LyingDupKeyword("state"): "hijack"},
            )
        self.assertEqual(dup_client_6.call_count, 0)
        self.assertEqual(dup_counter_6.calls_before_rollback, 0)

        # Dynamic replacement of client.system_one re-inspects signature and preserves zero post-_enter_dispatch profile events.
        dyn_client_6 = _FakeKevClient()
        dyn_counter_6 = System1CallCounter(dyn_client_6)
        dyn_received_6: List[Optional[float]] = []

        def _dyn_replacement_6(
            state: Any,
            q_map: Mapping[str, Mapping[str, Any]],
            *,
            model: Optional[str] = None,
            one_question_per_request: Optional[bool] = None,
            timeout: Optional[float] = None,
        ) -> Dict[str, Any]:
            dyn_received_6.append(timeout)
            return _FakeKevClient.system_one(
                dyn_client_6,
                state,
                q_map,
                model=model,
                one_question_per_request=one_question_per_request,
            )

        dyn_client_6.system_one = _dyn_replacement_6  # type: ignore[method-assign]
        dyn_kw_6 = _ProfiledKeyword("timeout")
        dyn_between_6: List[Any] = []
        dyn_flags_6 = [False, False]
        dyn_code_6 = _dyn_replacement_6.__code__

        def _dyn_profiler_6(frame: Any, event: str, arg: Any) -> None:
            if dyn_flags_6[1]:
                return
            if frame.f_code is dyn_code_6 and event == "call":
                dyn_flags_6[1] = True
                return
            if dyn_flags_6[0]:
                dyn_between_6.append((frame.f_code.co_name, event))
            if frame.f_code is enter_code_4 and event == "return":
                dyn_flags_6[0] = True
                dyn_kw_6.after_enter = True

        sys.setprofile(_dyn_profiler_6)
        try:
            dyn_counter_6.system_one(
                "kw-dyn",
                questions,
                **{dyn_kw_6: 2.75},
            )
        finally:
            sys.setprofile(None)

        self.assertEqual(dyn_flags_6, [True, True])
        self.assertEqual(dyn_between_6, [])
        self.assertEqual(len(dyn_kw_6.post_enter_eq_calls), 0)
        self.assertEqual(dyn_received_6, [2.75])

        # Regression 6b: concurrent rollback probe with _ProfiledKeyword("timeout") across named-timeout and **kwargs clients.
        eq_code_6 = _ProfiledKeyword.__eq__.__code__

        class _NamedTimeoutRollbackProbeClient(_TimeoutAwareKevClient):
            def __init__(self) -> None:
                super().__init__()
                self.starts_after_return = 0
                self.rb_returned_event: Optional[threading.Event] = None

            def system_one(
                self,
                state: Any,
                questions: Mapping[str, Mapping[str, Any]],
                *,
                model: Optional[str] = None,
                one_question_per_request: Optional[bool] = None,
                timeout: Optional[float] = None,
            ) -> Dict[str, Any]:
                if (
                    self.rb_returned_event is not None
                    and self.rb_returned_event.is_set()
                ):
                    with self._lock:
                        self.starts_after_return += 1
                return super().system_one(
                    state,
                    questions,
                    model=model,
                    one_question_per_request=one_question_per_request,
                    timeout=timeout,
                )

        def _verify_kw_subclass_rollback_probe_6(
            client_kind: str,
            mode_kind: str,
            configured_timeout: Optional[float],
        ) -> None:
            env_6: Dict[str, str] = {ROLLBACK_ENV_VAR: "1"}
            switch_6 = RollbackSwitch(env_6, configured_mode=MODE_ACTIVE)
            rb_returned_6 = threading.Event()
            if client_kind == "named_timeout":
                probe_client_6: Any = _NamedTimeoutRollbackProbeClient()
                probe_client_code_6 = (
                    _NamedTimeoutRollbackProbeClient.system_one.__code__
                )
            else:
                probe_client_6 = _VarKwProfileClient()
                probe_client_code_6 = _VarKwProfileClient.system_one.__code__
            probe_client_6.rb_returned_event = rb_returned_6

            if configured_timeout is None:
                probe_counter_6 = System1CallCounter(
                    probe_client_6,
                    rollback_switch=switch_6,
                )
                self.assertEqual(probe_counter_6.drain_timeout, 5.0)
            else:
                probe_counter_6 = System1CallCounter(
                    probe_client_6,
                    rollback_switch=switch_6,
                    drain_timeout=configured_timeout,
                )

            kw_probe_6 = _ProfiledKeyword("timeout")
            paused_6 = threading.Event()
            release_6 = threading.Event()
            worker_results_6: List[Dict[str, Any]] = []
            worker_errors_6: List[Exception] = []
            post_enter_eq_profile_events_6: List[str] = []
            enter_returned_6 = False
            outcome_entered_6 = False
            hooked_6 = False

            def _kw_rollback_profiler_6(
                frame: Any,
                event: str,
                arg: Any,
            ) -> None:
                nonlocal enter_returned_6, outcome_entered_6, hooked_6
                if frame.f_code in (
                    probe_client_code_6,
                    abort_code_5,
                    exit_code_5,
                ) and event == "call":
                    outcome_entered_6 = True
                if (
                    enter_returned_6
                    and not outcome_entered_6
                    and frame.f_code is eq_code_6
                    and event == "call"
                ):
                    post_enter_eq_profile_events_6.append("__eq__")
                    if not hooked_6:
                        hooked_6 = True
                        paused_6.set()
                        release_6.wait(timeout=10.0)
                if frame.f_code is enter_code_4 and event == "return":
                    enter_returned_6 = True
                    kw_probe_6.after_enter = True
                    if not hooked_6:
                        hooked_6 = True
                        paused_6.set()
                        release_6.wait(timeout=10.0)

            def _kw_profiled_worker_6() -> None:
                sys.setprofile(_kw_rollback_profiler_6)
                try:
                    worker_results_6.append(
                        probe_counter_6.system_one(
                            f"state-kw-probe-{client_kind}-{mode_kind}",
                            questions,
                            model="kev-0.8b",
                            one_question_per_request=True,
                            **{kw_probe_6: 1.0},
                        )
                    )
                except Exception as exc:
                    worker_errors_6.append(exc)
                finally:
                    sys.setprofile(None)

            worker_6 = threading.Thread(target=_kw_profiled_worker_6)
            worker_6.start()
            self.assertTrue(paused_6.wait(timeout=2.0))
            self.assertEqual(probe_client_6.call_count, 0)

            if mode_kind == "poll":
                env_6[ROLLBACK_ENV_VAR] = "0"
                self.assertTrue(probe_counter_6.poll_rollback())
            else:
                probe_counter_6.mark_rolled_back("kw_subclass_manual_rollback")
            rb_returned_6.set()

            release_6.set()
            worker_6.join(timeout=2.0)
            self.assertFalse(worker_6.is_alive())
            self.assertTrue(enter_returned_6)
            self.assertEqual(post_enter_eq_profile_events_6, [])
            self.assertEqual(kw_probe_6.post_enter_eq_calls, [])
            self.assertEqual(worker_results_6, [])
            self.assertEqual(len(worker_errors_6), 1)
            self.assertIsInstance(worker_errors_6[0], System1Unavailable)
            self.assertEqual(probe_client_6.starts_after_return, 0)
            self.assertEqual(probe_client_6.call_count, 0)
            self.assertEqual(probe_counter_6.calls_before_rollback, 0)
            self.assertEqual(probe_counter_6.system1_calls_after_rollback, 0)
            self.assertEqual(probe_counter_6.blocked_calls_after_rollback, 1)
            self.assertEqual(len(probe_counter_6._unstarted_permits), 0)

        for client_kind_6 in ("named_timeout", "var_kwargs"):
            _verify_kw_subclass_rollback_probe_6(client_kind_6, "poll", 0.05)
            _verify_kw_subclass_rollback_probe_6(client_kind_6, "mark", 0.05)
            _verify_kw_subclass_rollback_probe_6(client_kind_6, "poll", None)

        # Regression 7: cyclic GC threshold(1, 1, 1) + gc.callbacks probe across standard and named-timeout clients.
        import gc
        import operator

        class _StandardGcRollbackProbeClient(_FakeKevClient):
            def __init__(self) -> None:
                super().__init__()
                self.starts_after_return = 0
                self.rb_returned_event: Optional[threading.Event] = None

            def system_one(
                self,
                state: Any,
                questions: Mapping[str, Mapping[str, Any]],
                *,
                model: Optional[str] = None,
                one_question_per_request: Optional[bool] = None,
            ) -> Dict[str, Any]:
                if (
                    self.rb_returned_event is not None
                    and self.rb_returned_event.is_set()
                ):
                    with self._lock:
                        self.starts_after_return += 1
                return super().system_one(
                    state,
                    questions,
                    model=model,
                    one_question_per_request=one_question_per_request,
                )

        def _verify_gc_pressure_zero_post_permit_window_7(
            client_kind: str,
            threshold_timing: str,
        ) -> None:
            # 7a: full-path non-paused audit confirms zero gc.callbacks invocations after permit consumption.
            audit_client_7: Any = (
                _StandardGcRollbackProbeClient()
                if client_kind == "standard"
                else _NamedTimeoutRollbackProbeClient()
            )
            audit_client_code_7 = (
                _StandardGcRollbackProbeClient.system_one.__code__
                if client_kind == "standard"
                else _NamedTimeoutRollbackProbeClient.system_one.__code__
            )
            audit_counter_7 = System1CallCounter(audit_client_7)
            audit_post_consume_gc_7: List[int] = []
            audit_flags_7 = [False, False]
            audit_tid_7 = threading.get_ident()

            def _gc_audit_noop_7(phase: str, info: Any) -> None:
                pass

            gc_audit_cb_code_7 = _gc_audit_noop_7.__code__

            def _gc_audit_profiler_7(frame: Any, event: str, arg: Any) -> None:
                if threading.get_ident() != audit_tid_7 or audit_flags_7[1]:
                    return
                if frame.f_code is audit_client_code_7 and event == "call":
                    audit_flags_7[1] = True
                    return
                if (
                    audit_flags_7[0]
                    and frame.f_code is gc_audit_cb_code_7
                    and event == "call"
                ):
                    for p_tid, p_iter, p_entry in list(
                        audit_counter_7._unstarted_permits.values()
                    ):
                        if p_tid == audit_tid_7 and p_entry[0] == "active":
                            rem_audit = operator.length_hint(p_iter, 0)
                            if rem_audit <= 0:
                                audit_post_consume_gc_7.append(rem_audit)
                if frame.f_code is enter_code_4 and event == "return":
                    audit_flags_7[0] = True
                    if threshold_timing == "on_enter_return":
                        gc.set_threshold(1, 1, 1)

            old_th_audit_7 = gc.get_threshold()
            _audit_seed_7 = [{idx: idx} for idx in range(8)]
            gc.callbacks.append(_gc_audit_noop_7)
            if threshold_timing == "before_call":
                gc.set_threshold(1, 1, 1)
            sys.setprofile(_gc_audit_profiler_7)
            try:
                if client_kind == "standard":
                    audit_counter_7.system_one(
                        f"gc-audit-{client_kind}-{threshold_timing}",
                        questions,
                        model="kev-0.8b",
                        one_question_per_request=True,
                    )
                else:
                    audit_counter_7.system_one(
                        f"gc-audit-{client_kind}-{threshold_timing}",
                        questions,
                        model="kev-0.8b",
                        one_question_per_request=True,
                        timeout=1.25,
                    )
            finally:
                sys.setprofile(None)
                gc.set_threshold(*old_th_audit_7)
                if _gc_audit_noop_7 in gc.callbacks:
                    gc.callbacks.remove(_gc_audit_noop_7)
                del _audit_seed_7

            self.assertEqual(audit_flags_7, [True, True])
            self.assertEqual(audit_post_consume_gc_7, [])
            self.assertEqual(audit_client_7.call_count, 1)

            # 7b: concurrent rollback probe pausing on gc.callbacks 'call' profile event before client entry.
            failures_7: List[int] = []
            for mode_kind_7, dt_7 in (
                ("poll", 0.05),
                ("mark", 0.05),
                ("poll", 0.2),
            ):
                env_7: Dict[str, str] = {ROLLBACK_ENV_VAR: "1"}
                switch_7 = RollbackSwitch(env_7, configured_mode=MODE_ACTIVE)
                rb_returned_7 = threading.Event()
                gc_client_7: Any = (
                    _StandardGcRollbackProbeClient()
                    if client_kind == "standard"
                    else _NamedTimeoutRollbackProbeClient()
                )
                gc_client_code_7 = (
                    _StandardGcRollbackProbeClient.system_one.__code__
                    if client_kind == "standard"
                    else _NamedTimeoutRollbackProbeClient.system_one.__code__
                )
                gc_client_7.rb_returned_event = rb_returned_7
                gc_counter_7 = System1CallCounter(
                    gc_client_7,
                    rollback_switch=switch_7,
                    drain_timeout=dt_7,
                )

                ready_7 = threading.Event()
                release_7 = threading.Event()
                worker_results_7: List[Dict[str, Any]] = []
                worker_errors_7: List[Exception] = []
                post_consume_gc_hits_7: List[int] = []
                pre_consume_gc_pauses_7: List[int] = []
                state_flags_7 = [False, False, False]
                worker_tid_box_7 = [0]

                def _gc_noop_cb_7(phase: str, info: Any) -> None:
                    pass

                gc_cb_code_7 = _gc_noop_cb_7.__code__

                def _gc_rollback_profiler_7(
                    frame: Any,
                    event: str,
                    arg: Any,
                ) -> None:
                    if threading.get_ident() != worker_tid_box_7[0]:
                        return
                    if (
                        frame.f_code
                        in (gc_client_code_7, abort_code_5, exit_code_5)
                        and event == "call"
                    ):
                        state_flags_7[1] = True
                    if (
                        state_flags_7[0]
                        and not state_flags_7[1]
                        and frame.f_code is gc_cb_code_7
                        and event == "call"
                    ):
                        p_state = "missing"
                        rem = 0
                        for p_tid, p_iter, p_entry in list(
                            gc_counter_7._unstarted_permits.values()
                        ):
                            if p_tid == worker_tid_box_7[0]:
                                p_state = str(p_entry[0])
                                rem = operator.length_hint(p_iter, 0)
                        if p_state == "active" and rem <= 0:
                            post_consume_gc_hits_7.append(rem)
                        if not state_flags_7[2]:
                            if rem > 0:
                                pre_consume_gc_pauses_7.append(rem)
                            state_flags_7[2] = True
                            ready_7.set()
                            release_7.wait(timeout=5.0)
                    if frame.f_code is enter_code_4 and event == "return":
                        state_flags_7[0] = True
                        if threshold_timing == "on_enter_return":
                            gc.set_threshold(1, 1, 1)

                old_th_7 = gc.get_threshold()

                def _gc_profiled_worker_7() -> None:
                    worker_tid_box_7[0] = threading.get_ident()
                    _seed_7 = [{idx: idx} for idx in range(8)]
                    gc.callbacks.append(_gc_noop_cb_7)
                    if threshold_timing == "before_call":
                        gc.set_threshold(1, 1, 1)
                    sys.setprofile(_gc_rollback_profiler_7)
                    try:
                        if client_kind == "standard":
                            worker_results_7.append(
                                gc_counter_7.system_one(
                                    f"state-gc-probe-{client_kind}-{threshold_timing}-{mode_kind_7}",
                                    questions,
                                    model="kev-0.8b",
                                    one_question_per_request=True,
                                )
                            )
                        else:
                            worker_results_7.append(
                                gc_counter_7.system_one(
                                    f"state-gc-probe-{client_kind}-{threshold_timing}-{mode_kind_7}",
                                    questions,
                                    model="kev-0.8b",
                                    one_question_per_request=True,
                                    timeout=1.25,
                                )
                            )
                    except Exception as exc:
                        worker_errors_7.append(exc)
                    finally:
                        sys.setprofile(None)
                        gc.set_threshold(*old_th_7)
                        if _gc_noop_cb_7 in gc.callbacks:
                            gc.callbacks.remove(_gc_noop_cb_7)
                        ready_7.set()
                        del _seed_7

                worker_7 = threading.Thread(target=_gc_profiled_worker_7)
                worker_7.start()
                self.assertTrue(ready_7.wait(timeout=2.0))

                if mode_kind_7 == "poll":
                    env_7[ROLLBACK_ENV_VAR] = "0"
                    self.assertTrue(gc_counter_7.poll_rollback())
                else:
                    gc_counter_7.mark_rolled_back("gc_pressure_manual_rollback")
                rb_returned_7.set()

                release_7.set()
                worker_7.join(timeout=2.0)
                self.assertFalse(worker_7.is_alive())
                self.assertTrue(state_flags_7[0])
                self.assertEqual(post_consume_gc_hits_7, [])
                self.assertEqual(gc_counter_7.system1_calls_after_rollback, 0)
                self.assertEqual(len(gc_counter_7._unstarted_permits), 0)
                if state_flags_7[2]:
                    self.assertEqual(pre_consume_gc_pauses_7, [1])
                    self.assertEqual(worker_results_7, [])
                    self.assertEqual(len(worker_errors_7), 1)
                    self.assertIsInstance(worker_errors_7[0], System1Unavailable)
                    self.assertEqual(gc_client_7.call_count, 0)
                    self.assertEqual(gc_counter_7.calls_before_rollback, 0)
                    self.assertEqual(gc_counter_7.blocked_calls_after_rollback, 1)
                if threshold_timing == "on_enter_return":
                    self.assertTrue(state_flags_7[2])
                failures_7.append(gc_client_7.starts_after_return)

            self.assertEqual(failures_7, [0, 0, 0])

        for gc_client_kind_7 in ("standard", "named_timeout"):
            for gc_timing_7 in ("on_enter_return", "before_call"):
                _verify_gc_pressure_zero_post_permit_window_7(
                    gc_client_kind_7,
                    gc_timing_7,
                )
