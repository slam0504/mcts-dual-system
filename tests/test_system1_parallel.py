from __future__ import annotations

import concurrent.futures
import json
import os
import sys
import threading
import time
import unittest
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional, Set, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
SCHEMAS_DIR = REPO_ROOT / "schemas"
FIXTURES_DIR = REPO_ROOT / "fixtures"

if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from mcts_engine.adapter import System1Adapter
from mcts_engine.config import load_config
from mcts_engine.fake_evaluator import FakeFastEvaluator
from mcts_engine.models import Candidate, StateSnapshot
from mcts_engine.parallel import ParallelEvaluator, RoundEvaluation, RoundGate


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


class _SteppingClock:
    """Thread-safe deterministic fake monotonic clock for budget tests."""

    def __init__(self, initial: float = 100.0) -> None:
        self._lock = threading.Lock()
        self._now = float(initial)

    def __call__(self) -> float:
        with self._lock:
            return self._now

    def advance(self, delta: float) -> float:
        with self._lock:
            self._now += float(delta)
            return self._now


class _SpyExecutor(concurrent.futures.Executor):
    """Spy wrapper around ThreadPoolExecutor tracking submit and shutdown calls."""

    def __init__(
        self,
        max_workers: int,
        submit_records: List[str],
        shutdown_records: List[Tuple[bool, bool]],
    ) -> None:
        self._inner = concurrent.futures.ThreadPoolExecutor(max_workers=max_workers)
        self._submit_records = submit_records
        self._shutdown_records = shutdown_records
        self._lock = threading.Lock()

    def submit(self, fn: Callable[..., Any], /, *args: Any, **kwargs: Any) -> concurrent.futures.Future[Any]:
        with self._lock:
            self._submit_records.append(getattr(fn, "__name__", "callable"))
        return self._inner.submit(fn, *args, **kwargs)

    def shutdown(self, wait: bool = True, *, cancel_futures: bool = False) -> None:
        with self._lock:
            self._shutdown_records.append((bool(wait), bool(cancel_futures)))
        self._inner.shutdown(wait=wait, cancel_futures=cancel_futures)


class _StateRoutedClient:
    """Thread-safe fake KevClientProtocol routing responses and delays by child action_id."""

    def __init__(
        self,
        *,
        model: str = "kev-4b",
        choice_probs: Mapping[str, float],
        noul_by_action: Mapping[str, Tuple[float, float, float]],
        score_by_action: Mapping[str, Tuple[float, float]],
        on_choice: Optional[Callable[[], None]] = None,
    ) -> None:
        self.model = model
        self._choice_probs = dict(choice_probs)
        self._noul_by_action = dict(noul_by_action)
        self._score_by_action = dict(score_by_action)
        self._on_choice = on_choice
        self._lock = threading.Lock()
        self.choice_calls: int = 0
        self.noul_calls: List[str] = []
        self.score_calls: List[str] = []

    @property
    def total_calls(self) -> int:
        with self._lock:
            return self.choice_calls + len(self.noul_calls) + len(self.score_calls)

    def _match_action_id(self, state_text: str) -> str:
        known_ids = list(self._noul_by_action.keys()) + list(
            self._score_by_action.keys()
        )
        for aid in known_ids:
            if f"[ACTION:{aid}]" in state_text or f"- {aid}:" in state_text or state_text.endswith(f"- {aid}"):
                return aid
        raise AssertionError(f"Unable to route action_id from state_text: {state_text!r}")

    def system_one(
        self,
        state: Any,
        questions: Mapping[str, Mapping[str, Any]],
        *,
        model: Optional[str] = None,
        one_question_per_request: Optional[bool] = None,
        timeout: Optional[float] = None,
    ) -> Dict[str, Any]:
        used_model = self.model if model is None else model
        state_text = str(state)

        if "choice" in questions:
            if self._on_choice is not None:
                self._on_choice()
            with self._lock:
                self.choice_calls += 1
            top_key = next(iter(self._choice_probs), "")
            return {
                "model": used_model,
                "isolation_mode": "one_question_per_request",
                "request_count": 1,
                "answers": {
                    "choice": {
                        "question_id": "choice",
                        "type": "choice",
                        "choice": top_key,
                        "probabilities": dict(self._choice_probs),
                    }
                },
                "latency_ms": 4.0,
            }

        if "viability" in questions and "goal_completion" in questions:
            aid = self._match_action_id(state_text)
            v_prob, g_prob, delay_s = self._noul_by_action[aid]
            if delay_s > 0.0:
                time.sleep(delay_s)
            with self._lock:
                self.noul_calls.append(aid)
            return {
                "model": used_model,
                "isolation_mode": "one_question_per_request",
                "request_count": 2,
                "answers": {
                    "viability": {
                        "question_id": "viability",
                        "type": "noul",
                        "noul": v_prob,
                    },
                    "goal_completion": {
                        "question_id": "goal_completion",
                        "type": "noul",
                        "noul": g_prob,
                    },
                },
                "latency_ms": 6.0,
            }

        if "score" in questions:
            aid = self._match_action_id(state_text)
            score_val, delay_s = self._score_by_action[aid]
            if delay_s > 0.0:
                time.sleep(delay_s)
            with self._lock:
                self.score_calls.append(aid)
            return {
                "model": used_model,
                "isolation_mode": "one_question_per_request",
                "request_count": 1,
                "answers": {
                    "score": {
                        "question_id": "score",
                        "type": "score",
                        "score": score_val,
                    }
                },
                "latency_ms": 5.0,
            }

        raise AssertionError(f"Unexpected questions mapping: {questions!r}")


class _BlockingNoulClient:
    """Fake KevClientProtocol whose Noul calls block on an Event to simulate hung remote I/O."""

    def __init__(
        self,
        release_event: threading.Event,
        choice_probs: Mapping[str, float],
    ) -> None:
        self._release_event = release_event
        self._choice_probs = dict(choice_probs)
        self._lock = threading.Lock()
        self.worker_threads: List[threading.Thread] = []
        self.entered_noul = threading.Event()

    def system_one(
        self,
        state: Any,
        questions: Mapping[str, Mapping[str, Any]],
        *,
        model: Optional[str] = None,
        one_question_per_request: Optional[bool] = None,
        timeout: Optional[float] = None,
    ) -> Dict[str, Any]:
        used_model = model or "kev-4b"
        if "choice" in questions:
            top_key = next(iter(self._choice_probs), "")
            return {
                "model": used_model,
                "isolation_mode": "one_question_per_request",
                "request_count": 1,
                "answers": {
                    "choice": {
                        "question_id": "choice",
                        "type": "choice",
                        "choice": top_key,
                        "probabilities": dict(self._choice_probs),
                    }
                },
                "latency_ms": 2.0,
            }

        with self._lock:
            self.worker_threads.append(threading.current_thread())
        self.entered_noul.set()
        self._release_event.wait(timeout=3.0)
        return {
            "model": used_model,
            "isolation_mode": "one_question_per_request",
            "request_count": 2,
            "answers": {
                "viability": {
                    "question_id": "viability",
                    "type": "noul",
                    "noul": 0.90,
                },
                "goal_completion": {
                    "question_id": "goal_completion",
                    "type": "noul",
                    "noul": 0.30,
                },
            },
            "latency_ms": 2500.0,
        }


class ParallelEvaluatorTests(unittest.TestCase):
    """Acceptance tests for MCTS_S06_1, MCTS_S06_2, MCTS_S06_3, MCTS_S06_4, and MCTS_S06_7."""

    def test_MCTS_S06_1_parallel_stages_skip_terminal_score_and_preserve_order(
        self,
    ) -> None:
        _record_source(
            self,
            "MCTS_S06_1",
            "Out-of-order delayed StateRoutedClient verifying Choice -> parallel Noul -> continue-only Score and Top-K ordering",
        )
        root_snapshot = StateSnapshot(
            goal="Verify three-stage parallel evaluation order and terminal Score skipping",
            history=("init",),
            domain_rules=("never violate domain rule",),
            constraints=("stay within budget",),
            retrieved_data=("doc-alpha",),
        )
        candidates = (
            Candidate("c0", "[ACTION:c0] Violating branch"),
            Candidate("c1", "[ACTION:c1] Fast high-value surviving branch"),
            Candidate("c2", "[ACTION:c2] Goal completing branch"),
            Candidate("c3", "[ACTION:c3] Slow surviving branch ranked first"),
            Candidate("c4", "[ACTION:c4] Low-probability pruned branch"),
        )
        client = _StateRoutedClient(
            model="kev-4b",
            choice_probs={
                "c0": 0.25,
                "c1": 0.15,
                "c2": 0.20,
                "c3": 0.35,
                "c4": 0.05,
            },
            noul_by_action={
                "c3": (0.92, 0.30, 0.055),
                "c0": (0.04, 0.98, 0.010),
                "c2": (0.95, 0.96, 0.005),
                "c1": (0.89, 0.40, 0.005),
            },
            score_by_action={
                "c3": (6.4, 0.050),
                "c1": (9.1, 0.005),
            },
        )
        adapter = System1Adapter(
            client,
            model_id="kev-4b",
            viability_fail_threshold=0.10,
            goal_reached_threshold=0.90,
            schema_dir=SCHEMAS_DIR,
        )
        evaluator = ParallelEvaluator(
            adapter,
            per_round_ms=2000,
            full_run_max_seconds=60.0,
            max_workers=4,
        )

        round_eval = evaluator.evaluate_round(root_snapshot, candidates, top_k=4)

        # AC-ASSERT: MCTS_S06_1 constraint_violated and goal_reached skip Score while surviving nodes run Score and preserve Top-K index order
        self.assertFalse(round_eval.timed_out)
        self.assertFalse(round_eval.degraded)
        self.assertEqual(round_eval.choice_result.ranked_top_k, ("c3", "c0", "c2", "c1"))
        self.assertEqual(round_eval.pruned_action_ids, ("c4",))
        self.assertEqual(
            [item.action_id for item in round_eval.retained_evaluations],
            ["c3", "c0", "c2", "c1"],
        )
        self.assertEqual(set(client.noul_calls), {"c3", "c0", "c2", "c1"})
        self.assertEqual(len(client.noul_calls), 4)
        self.assertEqual(set(client.score_calls), {"c3", "c1"})
        self.assertEqual(len(client.score_calls), 2)
        self.assertEqual(round_eval.dispatched_system1_calls, 7)

        eval_c3, eval_c0, eval_c2, eval_c1 = round_eval.retained_evaluations
        self.assertFalse(eval_c3.is_terminal)
        self.assertIsNone(eval_c3.terminal_reason)
        self.assertIsNotNone(eval_c3.score_result)
        assert eval_c3.score_result is not None
        self.assertAlmostEqual(eval_c3.score_result.score, 6.4)
        self.assertAlmostEqual(eval_c3.normalized_value, (6.4 - 1.0) / 9.0)
        self.assertEqual(eval_c3.score_result.source, "system1")

        self.assertTrue(eval_c0.is_terminal)
        self.assertEqual(eval_c0.terminal_reason, "constraint_violated")
        self.assertIsNone(eval_c0.score_result)
        self.assertAlmostEqual(eval_c0.normalized_value, 0.0)

        self.assertTrue(eval_c2.is_terminal)
        self.assertEqual(eval_c2.terminal_reason, "goal_reached")
        self.assertIsNone(eval_c2.score_result)
        self.assertAlmostEqual(eval_c2.normalized_value, 1.0)

        self.assertFalse(eval_c1.is_terminal)
        self.assertIsNone(eval_c1.terminal_reason)
        self.assertIsNotNone(eval_c1.score_result)
        assert eval_c1.score_result is not None
        self.assertAlmostEqual(eval_c1.score_result.score, 9.1)
        self.assertAlmostEqual(eval_c1.normalized_value, (9.1 - 1.0) / 9.0)

        noul_barrier = threading.Barrier(2, timeout=2.0)
        score_barrier = threading.Barrier(2, timeout=2.0)
        self.addCleanup(noul_barrier.abort)
        self.addCleanup(score_barrier.abort)
        flight_lock = threading.Lock()
        noul_in_flight = [0]
        noul_peak = [0]
        score_in_flight = [0]
        score_peak = [0]

        class _BarrierParallelClient:
            def __init__(self) -> None:
                self.model = "kev-4b"

            def system_one(
                self,
                state: Any,
                questions: Mapping[str, Mapping[str, Any]],
                *,
                model: Optional[str] = None,
                one_question_per_request: Optional[bool] = None,
                timeout: Optional[float] = None,
            ) -> Dict[str, Any]:
                used_model = model or self.model
                state_text = str(state)
                if "choice" in questions:
                    return {
                        "model": used_model,
                        "isolation_mode": "one_question_per_request",
                        "request_count": 1,
                        "answers": {
                            "choice": {
                                "question_id": "choice",
                                "type": "choice",
                                "choice": "p0",
                                "probabilities": {"p0": 0.60, "p1": 0.40},
                            }
                        },
                        "latency_ms": 2.0,
                    }
                if "viability" in questions and "goal_completion" in questions:
                    with flight_lock:
                        noul_in_flight[0] += 1
                        if noul_in_flight[0] > noul_peak[0]:
                            noul_peak[0] = noul_in_flight[0]
                    try:
                        noul_barrier.wait()
                    finally:
                        with flight_lock:
                            noul_in_flight[0] -= 1
                    return {
                        "model": used_model,
                        "isolation_mode": "one_question_per_request",
                        "request_count": 2,
                        "answers": {
                            "viability": {
                                "question_id": "viability",
                                "type": "noul",
                                "noul": 0.93,
                            },
                            "goal_completion": {
                                "question_id": "goal_completion",
                                "type": "noul",
                                "noul": 0.30,
                            },
                        },
                        "latency_ms": 3.0,
                    }
                if "score" in questions:
                    with flight_lock:
                        score_in_flight[0] += 1
                        if score_in_flight[0] > score_peak[0]:
                            score_peak[0] = score_in_flight[0]
                    try:
                        score_barrier.wait()
                    finally:
                        with flight_lock:
                            score_in_flight[0] -= 1
                    sc_val = 8.4 if "[ACTION:p0]" in state_text else 7.6
                    return {
                        "model": used_model,
                        "isolation_mode": "one_question_per_request",
                        "request_count": 1,
                        "answers": {
                            "score": {
                                "question_id": "score",
                                "type": "score",
                                "score": sc_val,
                            }
                        },
                        "latency_ms": 3.0,
                    }
                raise AssertionError(f"Unexpected questions: {questions!r}")

        barrier_adapter = System1Adapter(
            _BarrierParallelClient(),
            model_id="kev-4b",
            schema_dir=SCHEMAS_DIR,
        )
        barrier_evaluator = ParallelEvaluator(
            barrier_adapter,
            per_round_ms=2000,
            full_run_max_seconds=60.0,
            max_workers=2,
        )
        barrier_candidates = (
            Candidate("p0", "[ACTION:p0] First concurrent surviving child"),
            Candidate("p1", "[ACTION:p1] Second concurrent surviving child"),
        )
        barrier_round = barrier_evaluator.evaluate_round(
            root_snapshot,
            barrier_candidates,
            top_k=2,
        )
        self.assertFalse(barrier_round.timed_out)
        self.assertFalse(barrier_round.degraded)
        self.assertGreaterEqual(noul_peak[0], 2)
        self.assertGreaterEqual(score_peak[0], 2)
        self.assertEqual(
            [item.action_id for item in barrier_round.retained_evaluations],
            ["p0", "p1"],
        )

        window_cands = tuple(
            Candidate(f"sw_{idx}", f"[ACTION:sw_{idx}] Sliding window child {idx}")
            for idx in range(20)
        )
        window_client = _StateRoutedClient(
            model="kev-4b",
            choice_probs={
                f"sw_{idx}": float(20 - idx) / 210.0 for idx in range(20)
            },
            noul_by_action={
                f"sw_{idx}": (0.92, (0.97 if idx == 5 else 0.30), 0.0005)
                for idx in range(20)
            },
            score_by_action={
                f"sw_{idx}": (7.0 + 0.1 * float(idx), 0.0005)
                for idx in range(20)
                if idx != 5
            },
        )
        window_adapter = System1Adapter(
            window_client, model_id="kev-4b", schema_dir=SCHEMAS_DIR
        )
        window_eval = ParallelEvaluator(
            window_adapter,
            per_round_ms=2000,
            full_run_max_seconds=60.0,
            max_workers=4,
        ).evaluate_round(root_snapshot, window_cands, top_k=20)
        self.assertFalse(window_eval.timed_out)
        self.assertFalse(window_eval.degraded)
        self.assertEqual(
            [ev.action_id for ev in window_eval.retained_evaluations],
            [f"sw_{idx}" for idx in range(20)],
        )
        self.assertTrue(window_eval.retained_evaluations[5].is_terminal)
        self.assertIsNone(window_eval.retained_evaluations[5].score_result)
        self.assertEqual(len(window_client.noul_calls), 20)
        self.assertEqual(len(window_client.score_calls), 19)

        shadow_cfg = load_config(
            FIXTURES_DIR / "engine-config" / "valid-shadow.json",
            schema_dir=SCHEMAS_DIR,
        )
        for adapter_mode in ("from_config", "default_init"):
            with self.subTest(adapter_mode=adapter_mode):
                th_client = _StateRoutedClient(
                    model=shadow_cfg.system1.model_id,
                    choice_probs={"x": 1.0},
                    noul_by_action={"x": (0.94, 0.92, 0.0)},
                    score_by_action={"x": (6.4, 0.0)},
                )
                if adapter_mode == "from_config":
                    th_adapter = System1Adapter.from_config(
                        th_client,
                        shadow_cfg,
                        schema_dir=SCHEMAS_DIR,
                    )
                else:
                    th_adapter = System1Adapter(
                        th_client,
                        model_id=shadow_cfg.system1.model_id,
                        schema_dir=SCHEMAS_DIR,
                    )
                th_evaluator = ParallelEvaluator.from_config(
                    th_adapter,
                    shadow_cfg,
                )
                th_round = th_evaluator.evaluate_round(
                    root_snapshot,
                    (Candidate("x", "[ACTION:x] Near-threshold continue child"),),
                    top_k=1,
                )
                self.assertFalse(th_round.timed_out)
                self.assertFalse(th_round.degraded)
                self.assertEqual(th_client.noul_calls, ["x"])
                self.assertEqual(th_client.score_calls, ["x"])
                ev_th = th_round.retained_evaluations[0]
                self.assertEqual(ev_th.noul_result.source, "system1")
                self.assertEqual(ev_th.noul_result.outcome, "continue")
                self.assertFalse(ev_th.noul_result.early_stop)
                self.assertEqual(
                    ev_th.noul_result.applied_thresholds,
                    {
                        "viability_fail_threshold": 0.10,
                        "goal_reached_threshold": 0.95,
                    },
                )
                self.assertFalse(ev_th.is_terminal)
                self.assertIsNone(ev_th.terminal_reason)
                self.assertIsNotNone(ev_th.score_result)
                assert ev_th.score_result is not None
                self.assertEqual(ev_th.score_result.source, "system1")
                self.assertAlmostEqual(ev_th.normalized_value, 0.6, places=6)

    def test_MCTS_S06_2_skips_executor_submission_when_eval_deadline_exhausted(
        self,
    ) -> None:
        _record_source(
            self,
            "MCTS_S06_2",
            "Stepping fake clock and spy executor_factory verifying zero executor submissions once eval_deadline is exhausted",
        )
        root_snapshot = StateSnapshot(
            goal="Complete compliant plan within strict deadline",
            history=("step-0",),
        )
        candidates = (
            Candidate("act_continue", "Complete compliant plan step"),
            Candidate("act_goal", "[GOAL_REACHED] Finish compliant plan"),
            Candidate("act_other", "Auxiliary branch"),
        )

        clock_a = _SteppingClock(100.0)
        fake_eval_a = FakeFastEvaluator(model="kev-4b")
        adapter_a = System1Adapter(
            fake_eval_a, model_id="kev-4b", schema_dir=SCHEMAS_DIR
        )
        factory_calls_a: List[int] = []
        submits_a: List[str] = []
        shutdowns_a: List[Tuple[bool, bool]] = []

        def _factory_a(workers: int) -> concurrent.futures.Executor:
            factory_calls_a.append(workers)
            return _SpyExecutor(workers, submits_a, shutdowns_a)

        evaluator_a = ParallelEvaluator(
            adapter_a,
            per_round_ms=1000,
            full_run_max_seconds=60.0,
            clock=clock_a,
            executor_factory=_factory_a,
        )
        round_a = evaluator_a.evaluate_round(
            root_snapshot,
            candidates,
            top_k=2,
            run_deadline=100.15,
        )

        clock_b = _SteppingClock(200.0)
        submits_b: List[str] = []
        shutdowns_b: List[Tuple[bool, bool]] = []

        def _factory_b(workers: int) -> concurrent.futures.Executor:
            return _SpyExecutor(workers, submits_b, shutdowns_b)

        client_b = _StateRoutedClient(
            model="kev-4b",
            choice_probs={
                "act_continue": 0.55,
                "act_goal": 0.35,
                "act_other": 0.10,
            },
            noul_by_action={
                "act_continue": (0.90, 0.20, 0.0),
                "act_goal": (0.95, 0.96, 0.0),
            },
            score_by_action={
                "act_continue": (8.0, 0.0),
            },
            on_choice=lambda: clock_b.advance(0.85),
        )
        adapter_b = System1Adapter(
            client_b, model_id="kev-4b", schema_dir=SCHEMAS_DIR
        )
        evaluator_b = ParallelEvaluator(
            adapter_b,
            per_round_ms=1000,
            full_run_max_seconds=60.0,
            clock=clock_b,
            executor_factory=_factory_b,
        )
        round_b = evaluator_b.evaluate_round(root_snapshot, candidates, top_k=2)

        # AC-ASSERT: MCTS_S06_2 exhausted eval_deadline submits zero tasks to executor and returns synchronous HeuristicRules fallback
        self.assertEqual(factory_calls_a, [])
        self.assertEqual(submits_a, [])
        self.assertEqual(len(fake_eval_a.calls), 0)
        self.assertEqual(round_a.dispatched_system1_calls, 0)
        self.assertTrue(round_a.timed_out)
        self.assertTrue(round_a.degraded)
        self.assertAlmostEqual(round_a.reserve_s, 0.2)
        self.assertAlmostEqual(round_a.round_deadline, 100.15)
        self.assertAlmostEqual(round_a.eval_deadline, 99.95)
        self.assertEqual(round_a.choice_result.source, "fallback")
        for child_eval in round_a.retained_evaluations:
            self.assertEqual(child_eval.noul_result.source, "fallback")
            if not child_eval.is_terminal:
                self.assertIsNotNone(child_eval.score_result)
                assert child_eval.score_result is not None
                self.assertEqual(child_eval.score_result.source, "fallback")

        self.assertEqual(len(submits_b), 1)
        self.assertEqual(client_b.choice_calls, 1)
        self.assertEqual(client_b.noul_calls, [])
        self.assertEqual(client_b.score_calls, [])
        self.assertEqual(round_b.dispatched_system1_calls, 1)
        self.assertTrue(round_b.timed_out)
        self.assertTrue(round_b.degraded)
        self.assertEqual(round_b.choice_result.source, "fallback")
        self.assertEqual(shutdowns_b, [(False, True)])
        self.assertEqual(
            [item.action_id for item in round_b.retained_evaluations],
            ["act_continue", "act_goal"],
        )
        self.assertEqual(round_b.retained_evaluations[0].noul_result.source, "fallback")
        assert round_b.retained_evaluations[0].score_result is not None
        self.assertEqual(round_b.retained_evaluations[0].score_result.source, "fallback")
        self.assertTrue(round_b.retained_evaluations[1].is_terminal)
        self.assertEqual(round_b.retained_evaluations[1].terminal_reason, "goal_reached")
        self.assertIsNone(round_b.retained_evaluations[1].score_result)

        with self.subTest(boundary="choice_at_exact_eval_deadline"):
            clock_b_exact = _SteppingClock(200.0)
            submits_b_exact: List[str] = []
            shutdowns_b_exact: List[Tuple[bool, bool]] = []
            client_b_exact = _StateRoutedClient(
                model="kev-4b",
                choice_probs={
                    "act_continue": 0.55,
                    "act_goal": 0.35,
                    "act_other": 0.10,
                },
                noul_by_action={
                    "act_continue": (0.90, 0.20, 0.0),
                    "act_goal": (0.95, 0.96, 0.0),
                },
                score_by_action={
                    "act_continue": (8.0, 0.0),
                },
                on_choice=lambda: clock_b_exact.advance(0.80),
            )
            adapter_b_exact = System1Adapter(
                client_b_exact, model_id="kev-4b", schema_dir=SCHEMAS_DIR
            )
            evaluator_b_exact = ParallelEvaluator(
                adapter_b_exact,
                per_round_ms=1000,
                full_run_max_seconds=60.0,
                clock=clock_b_exact,
                executor_factory=lambda w: _SpyExecutor(
                    w, submits_b_exact, shutdowns_b_exact
                ),
            )
            round_b_exact = evaluator_b_exact.evaluate_round(
                root_snapshot, candidates, top_k=2
            )
            self.assertEqual(len(submits_b_exact), 1)
            self.assertEqual(client_b_exact.choice_calls, 1)
            self.assertEqual(client_b_exact.noul_calls, [])
            self.assertEqual(client_b_exact.score_calls, [])
            self.assertTrue(round_b_exact.timed_out)
            self.assertTrue(round_b_exact.degraded)
            self.assertEqual(round_b_exact.choice_result.source, "system1")
            self.assertEqual(shutdowns_b_exact, [(False, True)])

        from mcts_engine.heuristics import FALLBACK_LOCAL_LIGHTWEIGHT, HeuristicRules
        from mcts_engine.models import ChoiceResult, NoulResult, ScoreResult

        local_calls: List[str] = []
        ref_rules = HeuristicRules()

        class _SlowLocalEvaluator:
            def choice(
                self,
                state: StateSnapshot,
                cands: Any,
                k: int,
            ) -> ChoiceResult:
                local_calls.append("choice")
                time.sleep(0.03)
                return ref_rules.choice(state, cands, k)

            def noul(self, state: StateSnapshot) -> NoulResult:
                local_calls.append("noul")
                time.sleep(0.03)
                return ref_rules.noul(state)

            def score(self, state: StateSnapshot) -> ScoreResult:
                local_calls.append("score")
                time.sleep(0.03)
                return ref_rules.score(state)

        fake_eval_c = FakeFastEvaluator(model="kev-4b")
        adapter_c = System1Adapter(
            fake_eval_c, model_id="kev-4b", schema_dir=SCHEMAS_DIR
        )
        submits_c: List[str] = []
        shutdowns_c: List[Tuple[bool, bool]] = []
        evaluator_c = ParallelEvaluator(
            adapter_c,
            per_round_ms=50,
            full_run_max_seconds=60.0,
            fallback_strategy=FALLBACK_LOCAL_LIGHTWEIGHT,
            local_evaluator=_SlowLocalEvaluator(),
            clock=time.monotonic,
            executor_factory=lambda w: _SpyExecutor(w, submits_c, shutdowns_c),
        )
        t0_c = time.monotonic()
        round_c = evaluator_c.evaluate_round(
            root_snapshot,
            candidates,
            top_k=2,
            run_deadline=t0_c + 0.005,
        )
        elapsed_c = time.monotonic() - t0_c

        self.assertEqual(local_calls, [])
        self.assertEqual(submits_c, [])
        self.assertEqual(round_c.dispatched_system1_calls, 0)
        self.assertTrue(round_c.timed_out)
        self.assertTrue(round_c.degraded)
        self.assertLess(elapsed_c, 0.05)
        self.assertEqual(
            round_c.choice_result,
            ref_rules.choice(root_snapshot, candidates, 2),
        )
        for child_c in round_c.retained_evaluations:
            self.assertEqual(child_c.noul_result.source, "fallback")
            if not child_c.is_terminal:
                self.assertIsNotNone(child_c.score_result)
                assert child_c.score_result is not None
                self.assertEqual(child_c.score_result.source, "fallback")

        deadline_cand = (
            Candidate("dl_only", "[ACTION:dl_only] Single deadline verification child"),
        )

        def _run_stepping_overtime_stage(
            target_stage: str,
            advance_seconds: float,
        ) -> Tuple[List[str], RoundEvaluation]:
            step_clock = _SteppingClock(100.0)
            called_primitives: List[str] = []

            class _SteppingStageClient:
                def __init__(self) -> None:
                    self.model = "kev-4b"

                def system_one(
                    self,
                    state: Any,
                    questions: Mapping[str, Mapping[str, Any]],
                    *,
                    model: Optional[str] = None,
                    one_question_per_request: Optional[bool] = None,
                    timeout: Optional[float] = None,
                ) -> Dict[str, Any]:
                    used_model = model or self.model
                    if "choice" in questions:
                        called_primitives.append("choice")
                        if target_stage == "choice":
                            step_clock.advance(advance_seconds)
                        return {
                            "model": used_model,
                            "isolation_mode": "one_question_per_request",
                            "request_count": 1,
                            "answers": {
                                "choice": {
                                    "question_id": "choice",
                                    "type": "choice",
                                    "choice": "dl_only",
                                    "probabilities": {"dl_only": 1.0},
                                }
                            },
                            "latency_ms": 2.0,
                        }
                    if "viability" in questions and "goal_completion" in questions:
                        called_primitives.append("noul")
                        if target_stage == "noul":
                            step_clock.advance(advance_seconds)
                            g_prob = 0.99
                        else:
                            g_prob = 0.25
                        return {
                            "model": used_model,
                            "isolation_mode": "one_question_per_request",
                            "request_count": 2,
                            "answers": {
                                "viability": {
                                    "question_id": "viability",
                                    "type": "noul",
                                    "noul": 0.96,
                                },
                                "goal_completion": {
                                    "question_id": "goal_completion",
                                    "type": "noul",
                                    "noul": g_prob,
                                },
                            },
                            "latency_ms": 2.0,
                        }
                    if "score" in questions:
                        called_primitives.append("score")
                        if target_stage == "score":
                            step_clock.advance(advance_seconds)
                        return {
                            "model": used_model,
                            "isolation_mode": "one_question_per_request",
                            "request_count": 1,
                            "answers": {
                                "score": {
                                    "question_id": "score",
                                    "type": "score",
                                    "score": 10.0,
                                }
                            },
                            "latency_ms": 2.0,
                        }
                    raise AssertionError(f"Unexpected questions: {questions!r}")

            dl_adapter = System1Adapter(
                _SteppingStageClient(), model_id="kev-4b", schema_dir=SCHEMAS_DIR
            )
            dl_evaluator = ParallelEvaluator(
                dl_adapter,
                per_round_ms=1000,
                full_run_max_seconds=60.0,
                clock=step_clock,
            )
            return called_primitives, dl_evaluator.evaluate_round(
                root_snapshot, deadline_cand, top_k=1
            )

        calls_s3_late, round_s3_late = _run_stepping_overtime_stage("score", 1.2)
        self.assertEqual(calls_s3_late, ["choice", "noul", "score"])
        self.assertTrue(round_s3_late.timed_out)
        self.assertTrue(round_s3_late.degraded)
        ev_s3_late = round_s3_late.retained_evaluations[0]
        self.assertEqual(ev_s3_late.noul_result.source, "system1")
        assert ev_s3_late.score_result is not None
        self.assertEqual(ev_s3_late.score_result.source, "fallback")
        self.assertLess(ev_s3_late.score_result.score, 10.0)

        calls_s2_late, round_s2_late = _run_stepping_overtime_stage("noul", 1.2)
        self.assertEqual(calls_s2_late, ["choice", "noul"])
        self.assertTrue(round_s2_late.timed_out)
        self.assertTrue(round_s2_late.degraded)
        ev_s2_late = round_s2_late.retained_evaluations[0]
        self.assertEqual(ev_s2_late.noul_result.source, "fallback")
        self.assertFalse(ev_s2_late.is_terminal)
        assert ev_s2_late.score_result is not None
        self.assertEqual(ev_s2_late.score_result.source, "fallback")

        calls_s1_late, round_s1_late = _run_stepping_overtime_stage("choice", 1.2)
        self.assertEqual(calls_s1_late, ["choice"])
        self.assertTrue(round_s1_late.timed_out)
        self.assertTrue(round_s1_late.degraded)
        self.assertEqual(round_s1_late.choice_result.source, "fallback")

        calls_s3_buf, round_s3_buf = _run_stepping_overtime_stage("score", 0.85)
        self.assertEqual(calls_s3_buf, ["choice", "noul", "score"])
        self.assertTrue(round_s3_buf.timed_out)
        self.assertTrue(round_s3_buf.degraded)
        ev_s3_buf = round_s3_buf.retained_evaluations[0]
        assert ev_s3_buf.score_result is not None
        self.assertEqual(ev_s3_buf.score_result.source, "fallback")
        self.assertAlmostEqual(ev_s3_buf.score_result.score, 6.8333, places=4)

        audit_root = StateSnapshot(goal="alpha beta", history=())
        audit_cand = (Candidate("dl_only", "[ACTION:dl_only] neutral branch"),)

        def _run_audit_deadline_case(
            target_stage: str,
            advance_seconds: float,
        ) -> Tuple[List[str], List[Tuple[bool, bool]], RoundEvaluation]:
            audit_clock = _SteppingClock(100.0)
            audit_submits: List[str] = []
            audit_shutdowns: List[Tuple[bool, bool]] = []
            audit_calls: List[str] = []

            class _AuditDeadlineClient:
                def __init__(self) -> None:
                    self.model = "kev-4b"

                def system_one(
                    self,
                    state: Any,
                    questions: Mapping[str, Mapping[str, Any]],
                    *,
                    model: Optional[str] = None,
                    one_question_per_request: Optional[bool] = None,
                    timeout: Optional[float] = None,
                ) -> Dict[str, Any]:
                    used_model = model or self.model
                    if "choice" in questions:
                        audit_calls.append("choice")
                        return {
                            "model": used_model,
                            "isolation_mode": "one_question_per_request",
                            "request_count": 1,
                            "answers": {
                                "choice": {
                                    "question_id": "choice",
                                    "type": "choice",
                                    "choice": "dl_only",
                                    "probabilities": {"dl_only": 1.0},
                                }
                            },
                            "latency_ms": 1.0,
                        }
                    if "viability" in questions and "goal_completion" in questions:
                        audit_calls.append("noul")
                        if target_stage == "noul":
                            audit_clock.advance(advance_seconds)
                            g_val = 0.99
                        else:
                            g_val = 0.25
                        return {
                            "model": used_model,
                            "isolation_mode": "one_question_per_request",
                            "request_count": 2,
                            "answers": {
                                "viability": {
                                    "question_id": "viability",
                                    "type": "noul",
                                    "noul": 0.96,
                                },
                                "goal_completion": {
                                    "question_id": "goal_completion",
                                    "type": "noul",
                                    "noul": g_val,
                                },
                            },
                            "latency_ms": 1.0,
                        }
                    if "score" in questions:
                        audit_calls.append("score")
                        if target_stage == "local_score":
                            raise OSError("trigger local score backup")
                        if target_stage == "score":
                            audit_clock.advance(advance_seconds)
                        return {
                            "model": used_model,
                            "isolation_mode": "one_question_per_request",
                            "request_count": 1,
                            "answers": {
                                "score": {
                                    "question_id": "score",
                                    "type": "score",
                                    "score": 10.0,
                                }
                            },
                            "latency_ms": 1.0,
                        }
                    raise AssertionError(f"Unexpected questions: {questions!r}")

            class _SteppingLocalEvaluator:
                def choice(
                    self,
                    state: StateSnapshot,
                    cands: Any,
                    k: int,
                ) -> ChoiceResult:
                    return ref_rules.choice(state, cands, k)

                def noul(self, state: StateSnapshot) -> NoulResult:
                    return ref_rules.noul(state)

                def score(self, state: StateSnapshot) -> ScoreResult:
                    if target_stage == "local_score":
                        audit_clock.advance(advance_seconds)
                    return ScoreResult(
                        score=9.1,
                        normalized_value=(9.1 - 1.0) / 9.0,
                        source="fallback",
                        latency_ms=1.0,
                        request_id="local-step-score",
                    )

            strategy = (
                FALLBACK_LOCAL_LIGHTWEIGHT
                if target_stage == "local_score"
                else "heuristic_rules"
            )
            loc_inst = (
                _SteppingLocalEvaluator() if target_stage == "local_score" else None
            )
            ad_inst = System1Adapter(
                _AuditDeadlineClient(), model_id="kev-4b", schema_dir=SCHEMAS_DIR
            )
            ev_inst = ParallelEvaluator(
                ad_inst,
                per_round_ms=1000,
                full_run_max_seconds=60.0,
                fallback_strategy=strategy,
                local_evaluator=loc_inst,
                clock=audit_clock,
                executor_factory=lambda w: _SpyExecutor(
                    w, audit_submits, audit_shutdowns
                ),
            )
            return (
                audit_calls,
                audit_shutdowns,
                ev_inst.evaluate_round(audit_root, audit_cand, top_k=1),
            )

        with self.subTest(stage="noul", finish=100.79):
            _, sh_n79, rd_n79 = _run_audit_deadline_case("noul", 0.79)
            self.assertFalse(rd_n79.timed_out)
            self.assertEqual(sh_n79, [(True, False)])
            ch_n79 = rd_n79.retained_evaluations[0]
            self.assertEqual(ch_n79.noul_result.source, "system1")
            self.assertEqual(ch_n79.noul_result.outcome, "goal_reached")
            self.assertTrue(ch_n79.is_terminal)
            self.assertIsNone(ch_n79.score_result)

        for adv_n in (0.85, 1.20):
            with self.subTest(stage="noul", finish=round(100.0 + adv_n, 2)):
                calls_no, sh_no, rd_no = _run_audit_deadline_case("noul", adv_n)
                self.assertEqual(calls_no, ["choice", "noul"])
                self.assertTrue(rd_no.timed_out)
                self.assertTrue(rd_no.degraded)
                self.assertEqual(sh_no, [(False, True)])
                ch_no = rd_no.retained_evaluations[0]
                self.assertEqual(ch_no.noul_result.source, "fallback")
                self.assertEqual(ch_no.noul_result.outcome, "continue")
                self.assertFalse(ch_no.is_terminal)
                assert ch_no.score_result is not None
                self.assertEqual(ch_no.score_result.source, "fallback")
                self.assertAlmostEqual(ch_no.score_result.score, 6.0, places=6)

        with self.subTest(stage="score", finish=100.79):
            _, sh_s79, rd_s79 = _run_audit_deadline_case("score", 0.79)
            self.assertFalse(rd_s79.timed_out)
            self.assertFalse(rd_s79.degraded)
            self.assertEqual(sh_s79, [(True, False)])
            ch_s79 = rd_s79.retained_evaluations[0]
            assert ch_s79.score_result is not None
            self.assertEqual(ch_s79.score_result.source, "system1")
            self.assertAlmostEqual(ch_s79.score_result.score, 10.0, places=6)

        for adv_s in (0.85, 1.20):
            with self.subTest(stage="score", finish=round(100.0 + adv_s, 2)):
                _, sh_so, rd_so = _run_audit_deadline_case("score", adv_s)
                self.assertTrue(rd_so.timed_out)
                self.assertTrue(rd_so.degraded)
                self.assertEqual(sh_so, [(False, True)])
                ch_so = rd_so.retained_evaluations[0]
                self.assertEqual(ch_so.noul_result.source, "system1")
                assert ch_so.score_result is not None
                self.assertEqual(ch_so.score_result.source, "fallback")
                self.assertAlmostEqual(ch_so.score_result.score, 6.0, places=6)

        with self.subTest(stage="local_score", finish=100.79):
            _, sh_l79, rd_l79 = _run_audit_deadline_case("local_score", 0.79)
            self.assertFalse(rd_l79.timed_out)
            self.assertTrue(rd_l79.degraded)
            self.assertEqual(sh_l79, [(True, False)])
            ch_l79 = rd_l79.retained_evaluations[0]
            assert ch_l79.score_result is not None
            self.assertEqual(ch_l79.score_result.source, "fallback")
            self.assertAlmostEqual(ch_l79.score_result.score, 9.1, places=6)

        for adv_l in (0.85, 1.20):
            with self.subTest(stage="local_score", finish=round(100.0 + adv_l, 2)):
                _, sh_lo, rd_lo = _run_audit_deadline_case("local_score", adv_l)
                self.assertTrue(rd_lo.timed_out)
                self.assertTrue(rd_lo.degraded)
                self.assertEqual(sh_lo, [(False, True)])
                ch_lo = rd_lo.retained_evaluations[0]
                assert ch_lo.score_result is not None
                self.assertEqual(ch_lo.score_result.source, "fallback")
                self.assertAlmostEqual(ch_lo.score_result.score, 6.0, places=6)

    def test_MCTS_S06_3_real_monotonic_timeout_finishes_within_per_round_budget(
        self,
    ) -> None:
        _record_source(
            self,
            "MCTS_S06_3",
            "Real time.monotonic measurement with threading.Event blocking Noul workers under per_round_ms=500 budget",
        )
        release_event = threading.Event()
        blocking_client = _BlockingNoulClient(
            release_event=release_event,
            choice_probs={"b0": 0.60, "b1": 0.40},
        )

        def _cleanup_blocked_workers() -> None:
            release_event.set()
            for worker in list(blocking_client.worker_threads):
                worker.join(timeout=2.0)

        self.addCleanup(_cleanup_blocked_workers)

        adapter = System1Adapter(
            blocking_client, model_id="kev-4b", schema_dir=SCHEMAS_DIR
        )
        shutdown_records: List[Tuple[bool, bool]] = []
        submit_records: List[str] = []

        def _spy_factory(workers: int) -> concurrent.futures.Executor:
            return _SpyExecutor(workers, submit_records, shutdown_records)

        evaluator = ParallelEvaluator(
            adapter,
            per_round_ms=500,
            full_run_max_seconds=60.0,
            clock=time.monotonic,
            executor_factory=_spy_factory,
        )
        root_snapshot = StateSnapshot(
            goal="Keep per-round latency within 500ms even when remote System 1 hangs",
            history=("root-step",),
        )
        candidates = (
            Candidate("b0", "First candidate branch"),
            Candidate("b1", "Second candidate branch"),
        )

        t0 = time.monotonic()
        round_eval = evaluator.evaluate_round(root_snapshot, candidates, top_k=2)
        elapsed_s = time.monotonic() - t0

        # AC-ASSERT: MCTS_S06_3 hung remote evaluation cuts off at eval_deadline with shutdown(wait=False, cancel_futures=True) within per_round_ms
        self.assertTrue(blocking_client.entered_noul.is_set())
        self.assertLessEqual(elapsed_s, 0.5)
        self.assertTrue(round_eval.timed_out)
        self.assertTrue(round_eval.degraded)
        self.assertAlmostEqual(round_eval.reserve_s, 0.1)
        self.assertIn((False, True), shutdown_records)
        self.assertEqual(len(round_eval.retained_evaluations), 2)
        for child_eval in round_eval.retained_evaluations:
            self.assertTrue(child_eval.degraded)
            self.assertEqual(child_eval.noul_result.source, "fallback")
            self.assertIsNotNone(child_eval.score_result)
            assert child_eval.score_result is not None
            self.assertEqual(child_eval.score_result.source, "fallback")

        wrapped_release_event = threading.Event()
        wrapped_blocking_client = _BlockingNoulClient(
            release_event=wrapped_release_event,
            choice_probs={"b0": 0.60, "b1": 0.40},
        )

        def _cleanup_wrapped_blocked_workers() -> None:
            wrapped_release_event.set()
            for worker in list(wrapped_blocking_client.worker_threads):
                worker.join(timeout=2.0)

        self.addCleanup(_cleanup_wrapped_blocked_workers)

        delayed_submit_triggered = [False]
        wrapped_shutdowns: List[Tuple[bool, bool]] = []

        class _DelayedSubmitExecutor(concurrent.futures.Executor):
            def __init__(self, max_workers: int) -> None:
                self._inner = concurrent.futures.ThreadPoolExecutor(
                    max_workers=max_workers
                )
                self._lock = threading.Lock()

            def submit(
                self, fn: Callable[..., Any], /, *args: Any, **kwargs: Any
            ) -> concurrent.futures.Future[Any]:
                should_delay = False
                if getattr(fn, "__name__", "") == "_noul_worker":
                    with self._lock:
                        if not delayed_submit_triggered[0]:
                            delayed_submit_triggered[0] = True
                            should_delay = True
                if should_delay:
                    time.sleep(0.25)
                return self._inner.submit(fn, *args, **kwargs)

            def shutdown(
                self, wait: bool = True, *, cancel_futures: bool = False
            ) -> None:
                with self._lock:
                    wrapped_shutdowns.append((bool(wait), bool(cancel_futures)))
                self._inner.shutdown(wait=wait, cancel_futures=cancel_futures)

        wrapped_adapter = System1Adapter(
            wrapped_blocking_client, model_id="kev-4b", schema_dir=SCHEMAS_DIR
        )
        wrapped_evaluator = ParallelEvaluator(
            wrapped_adapter,
            per_round_ms=500,
            full_run_max_seconds=60.0,
            clock=lambda: time.monotonic(),
            executor_factory=lambda w: _DelayedSubmitExecutor(w),
        )
        t0_wrapped = time.monotonic()
        wrapped_round_eval = wrapped_evaluator.evaluate_round(
            root_snapshot, candidates, top_k=2
        )
        wrapped_elapsed_s = time.monotonic() - t0_wrapped

        self.assertTrue(delayed_submit_triggered[0])
        self.assertTrue(wrapped_blocking_client.entered_noul.is_set())
        self.assertLessEqual(wrapped_elapsed_s, 0.5)
        self.assertTrue(wrapped_round_eval.timed_out)
        self.assertTrue(wrapped_round_eval.degraded)
        self.assertIn((False, True), wrapped_shutdowns)

        from mcts_engine.heuristics import FALLBACK_LOCAL_LIGHTWEIGHT, HeuristicRules
        from mcts_engine.models import ChoiceResult, NoulResult, ScoreResult

        ref_heur = HeuristicRules()
        local_budget_cands = (
            Candidate("loc_a", "[ACTION:loc_a] Healthy remote score child"),
            Candidate("loc_b", "[ACTION:loc_b] Failing remote score child"),
        )

        def _verify_bounded_slow_local_model(fail_mode: str) -> None:
            local_release = threading.Event()
            local_entered = threading.Event()
            local_threads: List[threading.Thread] = []
            lt_lock = threading.Lock()

            def _cleanup_slow_local() -> None:
                local_release.set()
                for th in list(local_threads):
                    th.join(timeout=2.0)

            self.addCleanup(_cleanup_slow_local)

            class _FastFailRemoteClient:
                def __init__(self) -> None:
                    self.model = "kev-4b"

                def system_one(
                    self,
                    state: Any,
                    questions: Mapping[str, Mapping[str, Any]],
                    *,
                    model: Optional[str] = None,
                    one_question_per_request: Optional[bool] = None,
                    timeout: Optional[float] = None,
                ) -> Dict[str, Any]:
                    used_model = model or self.model
                    state_text = str(state)
                    if "choice" in questions:
                        return {
                            "model": used_model,
                            "isolation_mode": "one_question_per_request",
                            "request_count": 1,
                            "answers": {
                                "choice": {
                                    "question_id": "choice",
                                    "type": "choice",
                                    "choice": "loc_a",
                                    "probabilities": {"loc_a": 0.6, "loc_b": 0.4},
                                }
                            },
                            "latency_ms": 1.0,
                        }
                    if "viability" in questions and "goal_completion" in questions:
                        return {
                            "model": used_model,
                            "isolation_mode": "one_question_per_request",
                            "request_count": 2,
                            "answers": {
                                "viability": {
                                    "question_id": "viability",
                                    "type": "noul",
                                    "noul": 0.94,
                                },
                                "goal_completion": {
                                    "question_id": "goal_completion",
                                    "type": "noul",
                                    "noul": 0.25,
                                },
                            },
                            "latency_ms": 1.0,
                        }
                    if "score" in questions:
                        if "[ACTION:loc_b]" in state_text:
                            if fail_mode == "conn_error":
                                raise OSError("fast connection reset on loc_b")
                            bad_val = 10.5
                            return {
                                "model": used_model,
                                "isolation_mode": "one_question_per_request",
                                "request_count": 1,
                                "answers": {
                                    "score": {
                                        "question_id": "score",
                                        "type": "score",
                                        "score": bad_val,
                                    }
                                },
                                "latency_ms": 1.0,
                            }
                        return {
                            "model": used_model,
                            "isolation_mode": "one_question_per_request",
                            "request_count": 1,
                            "answers": {
                                "score": {
                                    "question_id": "score",
                                    "type": "score",
                                    "score": 9.5,
                                }
                            },
                            "latency_ms": 1.0,
                        }
                    raise AssertionError(f"Unexpected questions: {questions!r}")

            class _HangingLocalScoreEvaluator:
                def choice(
                    self,
                    state: StateSnapshot,
                    cands: Any,
                    k: int,
                ) -> ChoiceResult:
                    return ref_heur.choice(state, cands, k)

                def noul(self, state: StateSnapshot) -> NoulResult:
                    return ref_heur.noul(state)

                def score(self, state: StateSnapshot) -> ScoreResult:
                    with lt_lock:
                        local_threads.append(threading.current_thread())
                    local_entered.set()
                    local_release.wait(timeout=0.25)
                    return ScoreResult(
                        score=9.1,
                        normalized_value=(9.1 - 1.0) / 9.0,
                        source="fallback",
                        latency_ms=250.0,
                        request_id="slow-local-score",
                    )

            loc_adapter = System1Adapter(
                _FastFailRemoteClient(), model_id="kev-4b", schema_dir=SCHEMAS_DIR
            )
            loc_evaluator = ParallelEvaluator(
                loc_adapter,
                per_round_ms=150,
                full_run_max_seconds=60.0,
                fallback_strategy=FALLBACK_LOCAL_LIGHTWEIGHT,
                local_evaluator=_HangingLocalScoreEvaluator(),
                clock=time.monotonic,
            )
            t0_loc = time.monotonic()
            round_loc = loc_evaluator.evaluate_round(
                root_snapshot, local_budget_cands, top_k=2
            )
            elapsed_loc = time.monotonic() - t0_loc

            self.assertTrue(local_entered.is_set())
            self.assertLessEqual(elapsed_loc, 0.15)
            self.assertTrue(round_loc.timed_out)
            self.assertTrue(round_loc.degraded)
            ev_loc_a, ev_loc_b = round_loc.retained_evaluations
            self.assertEqual(ev_loc_a.action_id, "loc_a")
            self.assertFalse(ev_loc_a.degraded)
            assert ev_loc_a.score_result is not None
            self.assertEqual(ev_loc_a.score_result.source, "system1")
            self.assertAlmostEqual(ev_loc_a.score_result.score, 9.5)

            self.assertEqual(ev_loc_b.action_id, "loc_b")
            self.assertTrue(ev_loc_b.degraded)
            assert ev_loc_b.score_result is not None
            self.assertEqual(ev_loc_b.score_result.source, "fallback")
            self.assertNotAlmostEqual(ev_loc_b.score_result.score, 9.1)
            self.assertAlmostEqual(
                ev_loc_b.score_result.score,
                ref_heur.score(ev_loc_b.snapshot).score,
            )

        _verify_bounded_slow_local_model("conn_error")
        _verify_bounded_slow_local_model("out_of_bounds")

        import gc
        import random

        gc.collect()
        for node_count, budget_ms in ((256, 20), (64, 20), (64, 10)):
            mn_probs = {
                f"mn_{idx}": 1.0 / float(node_count) for idx in range(node_count)
            }
            mn_cands = tuple(
                Candidate(f"mn_{idx}", f"Multi-node branch {idx}")
                for idx in range(node_count)
            )
            repeats_mn = 5 if budget_ms >= 20 else 3
            for run_idx in range(repeats_mn):
                with self.subTest(
                    node_count=node_count,
                    budget_ms=budget_ms,
                    run_idx=run_idx,
                ):
                    mn_before_th = set(threading.enumerate())
                    mn_release = threading.Event()
                    mn_client = _BlockingNoulClient(
                        release_event=mn_release,
                        choice_probs=mn_probs,
                    )

                    def _cleanup_mn(
                        ev_ref: threading.Event = mn_release,
                        cl_ref: _BlockingNoulClient = mn_client,
                        base_th: Set[threading.Thread] = mn_before_th,
                    ) -> None:
                        ev_ref.set()
                        for worker_th in list(cl_ref.worker_threads):
                            worker_th.join(timeout=2.0)
                        for extra_th in list(
                            set(threading.enumerate()) - base_th
                        ):
                            if extra_th.is_alive():
                                extra_th.join(timeout=2.0)

                    self.addCleanup(_cleanup_mn)
                    mn_adapter = System1Adapter(
                        mn_client, model_id="kev-4b", schema_dir=SCHEMAS_DIR
                    )
                    mn_evaluator = ParallelEvaluator(
                        mn_adapter,
                        per_round_ms=budget_ms,
                        full_run_max_seconds=60.0,
                        clock=time.monotonic,
                    )
                    mn_snap = StateSnapshot(
                        goal=f"Enforce {budget_ms}ms budget across {node_count} nodes #{run_idx}",
                        history=("root-step",),
                    )
                    t0_mn = time.monotonic()
                    mn_round = mn_evaluator.evaluate_round(
                        mn_snap, mn_cands, top_k=node_count
                    )
                    dt_mn_ms = (time.monotonic() - t0_mn) * 1000.0
                    _cleanup_mn()

                    self.assertTrue(mn_round.timed_out)
                    self.assertTrue(mn_round.degraded)
                    self.assertEqual(
                        len(mn_round.retained_evaluations), node_count
                    )
                    if budget_ms >= 20:
                        self.assertTrue(mn_client.entered_noul.is_set())
                        self.assertLessEqual(dt_mn_ms, float(budget_ms))
                        self.assertLessEqual(
                            mn_round.elapsed_ms, float(budget_ms)
                        )
                    else:
                        self.assertLessEqual(dt_mn_ms, 80.0)

        from mcts_engine.heuristics import HeuristicRules

        ref_c8_rules = HeuristicRules()
        cjk_goal_128 = "".join(chr(0x4e00 + i) for i in range(128))
        cjk_goal_512 = "".join(chr(0x4e00 + i) for i in range(512))

        # C7 20ms extreme envelope: len(goal) <= 256, total round chars <= 262,144 (e.g. 256x1000 and 64x4050)
        env20_budget_ms = 20
        env20_probs_256 = {
            f"e20_{idx}": 1.0 / 256.0 for idx in range(256)
        }
        env20_probs_64 = {
            f"e20_64_{idx}": 1.0 / 64.0 for idx in range(64)
        }
        env20_batches: Tuple[
            Tuple[str, str, Tuple[Candidate, ...], Dict[str, float]], ...
        ] = (
            (
                "env20_partial_a_256x1009_20ms",
                "Create a report",
                tuple(
                    Candidate(
                        f"e20_{j}",
                        f"b{j:03d} "
                        + ("validate data and record status " * 31)
                        + "end",
                    )
                    for j in range(256)
                ),
                env20_probs_256,
            ),
            (
                "env20_30_short_tokens_256x1009_20ms",
                "a b c d e i o u r s t n "
                + " ".join(f"kw{k}" for k in range(18)),
                tuple(
                    Candidate(
                        f"e20_{j}",
                        f"b{j:03d} "
                        + ("validate data and record status " * 31)
                        + "end",
                    )
                    for j in range(256)
                ),
                env20_probs_256,
            ),
            (
                "env20_nonrep_cjk128_256x1009_20ms",
                cjk_goal_128,
                tuple(
                    Candidate(
                        f"e20_{j}",
                        "".join(
                            random.Random(600 + j).choices(
                                cjk_goal_128, k=1000
                            )
                        ),
                    )
                    for j in range(256)
                ),
                env20_probs_256,
            ),
            (
                "env20_nonrep_cjk128_64x4059_20ms",
                cjk_goal_128,
                tuple(
                    Candidate(
                        f"e20_64_{j}",
                        "".join(
                            chr(0x4e00 + random.Random(725 + j).randrange(2048))
                            for _ in range(4050)
                        ),
                    )
                    for j in range(64)
                ),
                env20_probs_64,
            ),
        )
        gc.collect()
        for e20_name, e20_goal, e20_cands, e20_probs in env20_batches:
            e20_snap = StateSnapshot(goal=e20_goal, history=("root-step",))
            e20_n = len(e20_cands)
            e20_hist_len = sum(len(h) for h in e20_snap.history)
            e20_total_chars = sum(
                len(c.description) for c in e20_cands
            ) + e20_n * e20_hist_len
            self.assertLessEqual(len(e20_goal), 256)
            self.assertLessEqual(e20_total_chars, 262144)
            self.assertLessEqual(
                max(len(c.description) + e20_hist_len for c in e20_cands), 4096
            )
            for run_idx in range(3):
                with self.subTest(scenario=e20_name, run_idx=run_idx):
                    e20_before_th = set(threading.enumerate())
                    e20_release = threading.Event()
                    e20_client = _BlockingNoulClient(
                        release_event=e20_release,
                        choice_probs=e20_probs,
                    )

                    def _cleanup_e20(
                        ev_ref: threading.Event = e20_release,
                        cl_ref: _BlockingNoulClient = e20_client,
                        base_th: Set[threading.Thread] = e20_before_th,
                    ) -> None:
                        ev_ref.set()
                        for worker_th in list(cl_ref.worker_threads):
                            worker_th.join(timeout=2.0)
                        for extra_th in list(
                            set(threading.enumerate()) - base_th
                        ):
                            if extra_th.is_alive():
                                extra_th.join(timeout=2.0)

                    self.addCleanup(_cleanup_e20)
                    e20_adapter = System1Adapter(
                        e20_client, model_id="kev-4b", schema_dir=SCHEMAS_DIR
                    )
                    e20_evaluator = ParallelEvaluator(
                        e20_adapter,
                        per_round_ms=env20_budget_ms,
                        full_run_max_seconds=60.0,
                        clock=time.monotonic,
                    )
                    t0_e20 = time.monotonic()
                    e20_round = e20_evaluator.evaluate_round(
                        e20_snap, e20_cands, top_k=e20_n
                    )
                    dt_e20_ms = (time.monotonic() - t0_e20) * 1000.0
                    _cleanup_e20()

                    self.assertEqual(e20_round.choice_result.source, "system1")
                    self.assertTrue(e20_client.entered_noul.is_set())
                    self.assertTrue(e20_round.timed_out)
                    self.assertTrue(e20_round.degraded)
                    self.assertEqual(
                        len(e20_round.retained_evaluations), e20_n
                    )
                    self.assertLessEqual(dt_e20_ms, float(env20_budget_ms))
                    self.assertLessEqual(
                        e20_round.elapsed_ms, float(env20_budget_ms)
                    )
                    for pos_20 in (0, e20_n - 1):
                        ev_20 = e20_round.retained_evaluations[pos_20]
                        assert ev_20.score_result is not None
                        self.assertAlmostEqual(
                            ev_20.score_result.score,
                            ref_c8_rules.score(ev_20.snapshot).score,
                            places=9,
                        )

        # C7 50ms large-batch envelope: len(goal) <= 512, total round chars <= 1,048,576 (256 x 1428..4065)
        long_node_count = 256
        long_budget_ms = 50
        long_probs = {
            f"mn_long_{idx}": 1.0 / float(long_node_count)
            for idx in range(long_node_count)
        }
        for run_idx in range(3):
            with self.subTest(
                scenario="long_descriptions_256x1428_50ms",
                run_idx=run_idx,
            ):
                long_cands = tuple(
                    Candidate(
                        f"mn_long_{j}",
                        f"Multi-node branch {run_idx} {j} "
                        + ("check input and record outcome " * 45),
                    )
                    for j in range(long_node_count)
                )
                long_before_th = set(threading.enumerate())
                long_release = threading.Event()
                long_client = _BlockingNoulClient(
                    release_event=long_release,
                    choice_probs=long_probs,
                )

                def _cleanup_long(
                    ev_ref: threading.Event = long_release,
                    cl_ref: _BlockingNoulClient = long_client,
                    base_th: Set[threading.Thread] = long_before_th,
                ) -> None:
                    ev_ref.set()
                    for worker_th in list(cl_ref.worker_threads):
                        worker_th.join(timeout=2.0)
                    for extra_th in list(
                        set(threading.enumerate()) - base_th
                    ):
                        if extra_th.is_alive():
                            extra_th.join(timeout=2.0)

                self.addCleanup(_cleanup_long)
                long_adapter = System1Adapter(
                    long_client, model_id="kev-4b", schema_dir=SCHEMAS_DIR
                )
                long_evaluator = ParallelEvaluator(
                    long_adapter,
                    per_round_ms=long_budget_ms,
                    full_run_max_seconds=60.0,
                    clock=time.monotonic,
                )
                long_snap = StateSnapshot(
                    goal=f"Enforce 50ms large-batch budget across 256 long-description nodes #{run_idx}",
                    history=("root-step",),
                )
                long_hist_chars = sum(len(h) for h in long_snap.history)
                max_long_chars = max(
                    len(c.description) + long_hist_chars for c in long_cands
                )
                self.assertEqual(max_long_chars, 1428)
                self.assertLessEqual(max_long_chars, 4096)

                t0_long = time.monotonic()
                long_round = long_evaluator.evaluate_round(
                    long_snap, long_cands, top_k=long_node_count
                )
                dt_long_ms = (time.monotonic() - t0_long) * 1000.0
                _cleanup_long()

                self.assertEqual(long_round.choice_result.source, "system1")
                self.assertTrue(long_client.entered_noul.is_set())
                self.assertTrue(long_round.timed_out)
                self.assertTrue(long_round.degraded)
                self.assertEqual(
                    len(long_round.retained_evaluations), long_node_count
                )
                self.assertLessEqual(dt_long_ms, float(long_budget_ms))
                self.assertLessEqual(long_round.elapsed_ms, float(long_budget_ms))

        partial_scenarios: Tuple[Tuple[str, str, int, int], ...] = (
            (
                "partial_token_a_256x4020_50ms",
                "Create a report",
                4020,
                3,
            ),
            (
                "partial_token_a_256x3093_50ms",
                "Record a data sample",
                3093,
                3,
            ),
            (
                "many_short_tokens_30_256x4020_50ms",
                "a b c d e i o u r s t n "
                + " ".join(f"kw{k}" for k in range(18)),
                4020,
                3,
            ),
        )
        for scen_name, scen_goal, expected_max_chars, repeat_n in partial_scenarios:
            for run_idx in range(repeat_n):
                with self.subTest(scenario=scen_name, run_idx=run_idx):
                    if expected_max_chars == 3093:
                        part_cands = tuple(
                            Candidate(
                                f"mn_long_{j}",
                                f"Multi-node branch {run_idx} {j} "
                                + ("validate data and append metadata " * 90),
                            )
                            for j in range(long_node_count)
                        )
                    else:
                        head_tag = "branch" if run_idx == 0 else f"bran{run_idx}h"
                        part_cands = tuple(
                            Candidate(
                                f"mn_long_{j}",
                                f"{head_tag} {j} "
                                + ("validate data and record status " * 125),
                            )
                            for j in range(long_node_count)
                        )
                    part_snap = StateSnapshot(
                        goal=scen_goal,
                        history=("root-step",),
                    )
                    part_hist_chars = sum(len(h) for h in part_snap.history)
                    max_part_chars = max(
                        len(c.description) + part_hist_chars for c in part_cands
                    )
                    self.assertEqual(max_part_chars, expected_max_chars)
                    self.assertLessEqual(max_part_chars, 4096)

                    part_before_th = set(threading.enumerate())
                    part_release = threading.Event()
                    part_client = _BlockingNoulClient(
                        release_event=part_release,
                        choice_probs=long_probs,
                    )

                    def _cleanup_part(
                        ev_ref: threading.Event = part_release,
                        cl_ref: _BlockingNoulClient = part_client,
                        base_th: Set[threading.Thread] = part_before_th,
                    ) -> None:
                        ev_ref.set()
                        for worker_th in list(cl_ref.worker_threads):
                            worker_th.join(timeout=2.0)
                        for extra_th in list(
                            set(threading.enumerate()) - base_th
                        ):
                            if extra_th.is_alive():
                                extra_th.join(timeout=2.0)

                    self.addCleanup(_cleanup_part)
                    part_adapter = System1Adapter(
                        part_client, model_id="kev-4b", schema_dir=SCHEMAS_DIR
                    )
                    part_evaluator = ParallelEvaluator(
                        part_adapter,
                        per_round_ms=long_budget_ms,
                        full_run_max_seconds=60.0,
                        clock=time.monotonic,
                    )
                    t0_part = time.monotonic()
                    part_round = part_evaluator.evaluate_round(
                        part_snap, part_cands, top_k=long_node_count
                    )
                    dt_part_ms = (time.monotonic() - t0_part) * 1000.0
                    _cleanup_part()

                    self.assertEqual(part_round.choice_result.source, "system1")
                    self.assertTrue(part_client.entered_noul.is_set())
                    self.assertTrue(part_round.timed_out)
                    self.assertTrue(part_round.degraded)
                    self.assertEqual(
                        len(part_round.retained_evaluations), long_node_count
                    )
                    self.assertLessEqual(dt_part_ms, float(long_budget_ms))
                    self.assertLessEqual(part_round.elapsed_ms, float(long_budget_ms))

        cjk_short_probs = {
            f"c{idx}": 1.0 / float(long_node_count)
            for idx in range(long_node_count)
        }
        cjk_scenarios: Tuple[Tuple[str, str, int, int, float], ...] = (
            (
                "cjk_goal_128_256x4065_50ms",
                cjk_goal_128,
                4065,
                3,
                round(6.5 + 2.0 / 64.0, 4),
            ),
            (
                "cjk_goal_128_allmatch_256x4059_50ms",
                cjk_goal_128,
                4059,
                3,
                8.5,
            ),
            (
                "cjk_goal_512_256x4065_50ms",
                cjk_goal_512,
                4065,
                3,
                round(6.5 + 2.0 / 64.0, 4),
            ),
        )
        for (
            cjk_scen_name,
            cjk_scen_goal,
            cjk_expected_chars,
            cjk_repeats,
            cjk_expected_score,
        ) in cjk_scenarios:
            for run_idx in range(cjk_repeats):
                with self.subTest(scenario=cjk_scen_name, run_idx=run_idx):
                    if cjk_expected_chars == 4059:
                        cjk_cands = tuple(
                            Candidate(
                                f"c{j}",
                                f"{run_idx}-{j} "
                                + (cjk_goal_128 * 31)
                                + ("驗" * 76),
                            )
                            for j in range(long_node_count)
                        )
                    else:
                        cjk_cands = tuple(
                            Candidate(
                                f"c{j}",
                                f"{run_idx}-{j} "
                                + ("驗證輸入並記錄結果" * 450),
                            )
                            for j in range(long_node_count)
                        )
                    cjk_snap = StateSnapshot(
                        goal=cjk_scen_goal,
                        history=("root-step",),
                    )
                    cjk_hist_chars = sum(len(h) for h in cjk_snap.history)
                    max_cjk_chars = max(
                        len(c.description) + cjk_hist_chars for c in cjk_cands
                    )
                    total_cjk_chars = sum(
                        len(c.description) for c in cjk_cands
                    ) + long_node_count * cjk_hist_chars
                    self.assertEqual(max_cjk_chars, cjk_expected_chars)
                    self.assertLessEqual(max_cjk_chars, 4096)
                    self.assertLessEqual(total_cjk_chars, 1048576)

                    cjk_before_th = set(threading.enumerate())
                    cjk_release = threading.Event()
                    cjk_client = _BlockingNoulClient(
                        release_event=cjk_release,
                        choice_probs=cjk_short_probs,
                    )

                    def _cleanup_cjk(
                        ev_ref: threading.Event = cjk_release,
                        cl_ref: _BlockingNoulClient = cjk_client,
                        base_th: Set[threading.Thread] = cjk_before_th,
                    ) -> None:
                        ev_ref.set()
                        for worker_th in list(cl_ref.worker_threads):
                            worker_th.join(timeout=2.0)
                        for extra_th in list(
                            set(threading.enumerate()) - base_th
                        ):
                            if extra_th.is_alive():
                                extra_th.join(timeout=2.0)

                    self.addCleanup(_cleanup_cjk)
                    cjk_adapter = System1Adapter(
                        cjk_client, model_id="kev-4b", schema_dir=SCHEMAS_DIR
                    )
                    cjk_evaluator = ParallelEvaluator(
                        cjk_adapter,
                        per_round_ms=long_budget_ms,
                        full_run_max_seconds=60.0,
                        clock=time.monotonic,
                    )
                    t0_cjk = time.monotonic()
                    cjk_round = cjk_evaluator.evaluate_round(
                        cjk_snap, cjk_cands, top_k=long_node_count
                    )
                    dt_cjk_ms = (time.monotonic() - t0_cjk) * 1000.0
                    _cleanup_cjk()

                    self.assertEqual(cjk_round.choice_result.source, "system1")
                    self.assertTrue(cjk_client.entered_noul.is_set())
                    self.assertTrue(cjk_round.timed_out)
                    self.assertTrue(cjk_round.degraded)
                    self.assertEqual(
                        len(cjk_round.retained_evaluations), long_node_count
                    )
                    self.assertLessEqual(dt_cjk_ms, float(long_budget_ms))
                    self.assertLessEqual(
                        cjk_round.elapsed_ms, float(long_budget_ms)
                    )
                    ev_first = cjk_round.retained_evaluations[0]
                    ev_last = cjk_round.retained_evaluations[-1]
                    assert ev_first.score_result is not None
                    assert ev_last.score_result is not None
                    self.assertAlmostEqual(
                        ev_first.score_result.score,
                        cjk_expected_score,
                        places=6,
                    )
                    self.assertAlmostEqual(
                        ev_last.score_result.score,
                        cjk_expected_score,
                        places=6,
                    )

        # Non-repeating random 512-CJK long-description counterexamples (R7 review rng 700+run & R7 audit rng 725 under C7 50ms 1MB envelope)
        rev_cands_by_run: Tuple[Tuple[Candidate, ...], ...] = tuple(
            tuple(
                Candidate(
                    f"c{j}",
                    "".join(
                        random.Random(700 + r_idx).choices(
                            cjk_goal_512, k=4050
                        )
                    ),
                )
                for j in range(long_node_count)
            )
            for r_idx in range(3)
        )
        rng_audit = random.Random(725)
        audit_cands = tuple(
            Candidate(
                f"c{j}",
                "".join(
                    chr(0x4e00 + rng_audit.randrange(2048))
                    for _ in range(4000)
                ),
            )
            for j in range(long_node_count)
        )
        gc.collect()

        def _verify_nonrepeating_cjk_round(
            scen_label: str,
            cands_batch: Tuple[Candidate, ...],
            budget_val_ms: int,
            expected_total_chars: int,
        ) -> None:
            nr_snap = StateSnapshot(
                goal=cjk_goal_512,
                history=("root-step",),
            )
            nr_hist_chars = sum(len(h) for h in nr_snap.history)
            max_nr_chars = max(
                len(c.description) + nr_hist_chars for c in cands_batch
            )
            round_total_chars = sum(
                len(c.description) for c in cands_batch
            ) + len(cands_batch) * nr_hist_chars
            self.assertEqual(max_nr_chars, expected_total_chars)
            self.assertLessEqual(max_nr_chars, 4096)
            self.assertLessEqual(round_total_chars, 1048576)

            nr_before_th = set(threading.enumerate())
            nr_release = threading.Event()
            nr_client = _BlockingNoulClient(
                release_event=nr_release,
                choice_probs=cjk_short_probs,
            )

            def _cleanup_nr(
                ev_ref: threading.Event = nr_release,
                cl_ref: _BlockingNoulClient = nr_client,
                base_th: Set[threading.Thread] = nr_before_th,
            ) -> None:
                ev_ref.set()
                for worker_th in list(cl_ref.worker_threads):
                    worker_th.join(timeout=2.0)
                for extra_th in list(
                    set(threading.enumerate()) - base_th
                ):
                    if extra_th.is_alive():
                        extra_th.join(timeout=2.0)

            self.addCleanup(_cleanup_nr)
            nr_adapter = System1Adapter(
                nr_client, model_id="kev-4b", schema_dir=SCHEMAS_DIR
            )
            nr_evaluator = ParallelEvaluator(
                nr_adapter,
                per_round_ms=budget_val_ms,
                full_run_max_seconds=60.0,
                clock=time.monotonic,
            )
            t0_nr = time.monotonic()
            nr_round = nr_evaluator.evaluate_round(
                nr_snap, cands_batch, top_k=long_node_count
            )
            dt_nr_ms = (time.monotonic() - t0_nr) * 1000.0
            _cleanup_nr()

            self.assertEqual(
                nr_round.choice_result.source, "system1", msg=scen_label
            )
            self.assertTrue(nr_client.entered_noul.is_set(), msg=scen_label)
            self.assertTrue(nr_round.timed_out, msg=scen_label)
            self.assertTrue(nr_round.degraded, msg=scen_label)
            self.assertEqual(
                len(nr_round.retained_evaluations),
                long_node_count,
                msg=scen_label,
            )
            self.assertLessEqual(
                dt_nr_ms, float(budget_val_ms), msg=scen_label
            )
            self.assertLessEqual(
                nr_round.elapsed_ms, float(budget_val_ms), msg=scen_label
            )
            for sample_pos in (0, 3, 127, 255):
                ev_sample = nr_round.retained_evaluations[sample_pos]
                assert ev_sample.score_result is not None
                self.assertAlmostEqual(
                    ev_sample.score_result.score,
                    ref_c8_rules.score(ev_sample.snapshot).score,
                    places=9,
                    msg=scen_label,
                )

        for run_nr in range(3):
            with self.subTest(
                scenario="review_r7_rng700_512cjk_256x4059_50ms",
                run_idx=run_nr,
            ):
                _verify_nonrepeating_cjk_round(
                    f"review_r7_50ms_run{run_nr}",
                    rev_cands_by_run[run_nr],
                    50,
                    4059,
                )

        for run_aud in range(3):
            with self.subTest(
                scenario="audit_r7_rng725_512cjk_256x4009_50ms",
                run_idx=run_aud,
            ):
                _verify_nonrepeating_cjk_round(
                    f"audit_r7_50ms_run{run_aud}",
                    audit_cands,
                    50,
                    4009,
                )

        # R8 audit diversity checks: outer single-seeded RNGs ensuring intra-candidate and cross-candidate diversity
        rng_div20 = random.Random(1725)
        div20_cands = tuple(
            Candidate(
                f"e20_64_{j}",
                "".join(
                    chr(0x4e00 + rng_div20.randrange(2048))
                    for _ in range(4050)
                ),
            )
            for j in range(64)
        )
        self.assertEqual(len({c.description for c in div20_cands}), 64)
        self.assertGreater(len(set(div20_cands[0].description)), 100)
        div20_snap = StateSnapshot(goal=cjk_goal_128, history=("root-step",))
        div20_hist_len = sum(len(h) for h in div20_snap.history)
        div20_total_chars = sum(
            len(c.description) for c in div20_cands
        ) + 64 * div20_hist_len
        self.assertLessEqual(len(div20_snap.goal), 256)
        self.assertLessEqual(div20_total_chars, 262144)
        self.assertLessEqual(
            max(len(c.description) + div20_hist_len for c in div20_cands),
            4096,
        )
        for run_d20 in range(3):
            with self.subTest(
                scenario="audit_r8_diverse_cjk128_64x4059_20ms",
                run_idx=run_d20,
            ):
                d20_before_th = set(threading.enumerate())
                d20_release = threading.Event()
                d20_client = _BlockingNoulClient(
                    release_event=d20_release,
                    choice_probs=env20_probs_64,
                )

                def _cleanup_d20(
                    ev_ref: threading.Event = d20_release,
                    cl_ref: _BlockingNoulClient = d20_client,
                    base_th: Set[threading.Thread] = d20_before_th,
                ) -> None:
                    ev_ref.set()
                    for worker_th in list(cl_ref.worker_threads):
                        worker_th.join(timeout=2.0)
                    for extra_th in list(
                        set(threading.enumerate()) - base_th
                    ):
                        if extra_th.is_alive():
                            extra_th.join(timeout=2.0)

                self.addCleanup(_cleanup_d20)
                d20_adapter = System1Adapter(
                    d20_client, model_id="kev-4b", schema_dir=SCHEMAS_DIR
                )
                d20_evaluator = ParallelEvaluator(
                    d20_adapter,
                    per_round_ms=env20_budget_ms,
                    full_run_max_seconds=60.0,
                    clock=time.monotonic,
                )
                t0_d20 = time.monotonic()
                d20_round = d20_evaluator.evaluate_round(
                    div20_snap, div20_cands, top_k=64
                )
                dt_d20_ms = (time.monotonic() - t0_d20) * 1000.0
                _cleanup_d20()

                self.assertEqual(d20_round.choice_result.source, "system1")
                self.assertTrue(d20_client.entered_noul.is_set())
                self.assertTrue(d20_round.timed_out)
                self.assertTrue(d20_round.degraded)
                self.assertEqual(len(d20_round.retained_evaluations), 64)
                self.assertLessEqual(dt_d20_ms, float(env20_budget_ms))
                self.assertLessEqual(
                    d20_round.elapsed_ms, float(env20_budget_ms)
                )
                for pos_d20 in (0, 31, 63):
                    ev_d20 = d20_round.retained_evaluations[pos_d20]
                    assert ev_d20.score_result is not None
                    self.assertAlmostEqual(
                        ev_d20.score_result.score,
                        ref_c8_rules.score(ev_d20.snapshot).score,
                        places=9,
                    )

        rng_div50 = random.Random(1700)
        div50_cands = tuple(
            Candidate(
                f"c{j}",
                "".join(rng_div50.choices(cjk_goal_512, k=4050)),
            )
            for j in range(long_node_count)
        )
        self.assertEqual(
            len({c.description for c in div50_cands}), long_node_count
        )
        self.assertGreater(len(set(div50_cands[0].description)), 100)
        for run_d50 in range(3):
            with self.subTest(
                scenario="audit_r8_diverse_512cjk_256x4059_50ms",
                run_idx=run_d50,
            ):
                _verify_nonrepeating_cjk_round(
                    f"audit_r8_diverse_50ms_run{run_d50}",
                    div50_cands,
                    50,
                    4059,
                )

    def test_MCTS_S06_4_round_gate_blocks_late_workers_after_cancel_or_rollback(
        self,
    ) -> None:
        _record_source(
            self,
            "MCTS_S06_4",
            "Synchronization barrier pausing workers before RoundGate.try_acquire followed by cancel() and trigger_rollback()",
        )
        root_snapshot = StateSnapshot(
            goal="Ensure cancelled or rolled-back late workers perform zero System 1 calls",
            history=("step-0",),
        )
        candidates = (
            Candidate("g0", "[ACTION:g0] Branch zero"),
            Candidate("g1", "[ACTION:g1] Branch one"),
        )
        shared_state_audit: List[str] = ["clean-initial-marker"]

        def _run_gated_scenario(mode: str) -> Tuple[RoundGate, _StateRoutedClient, RoundEvaluation]:
            parked_lock = threading.Lock()
            parked_count = [0]
            all_parked = threading.Event()
            release_workers = threading.Event()
            self.addCleanup(release_workers.set)

            def _hook(stage: str, target_id: str) -> None:
                if stage == "noul":
                    with parked_lock:
                        parked_count[0] += 1
                        if parked_count[0] >= 2:
                            all_parked.set()
                    release_workers.wait(timeout=2.0)

            client = _StateRoutedClient(
                model="kev-4b",
                choice_probs={"g0": 0.60, "g1": 0.40},
                noul_by_action={
                    "g0": (0.90, 0.25, 0.0),
                    "g1": (0.92, 0.30, 0.0),
                },
                score_by_action={
                    "g0": (7.5, 0.0),
                    "g1": (8.0, 0.0),
                },
            )
            fence_armed = threading.Event()
            audit_lock = threading.Lock()
            orig_system_one = client.system_one

            def _audited_system_one(
                state: Any,
                questions: Mapping[str, Mapping[str, Any]],
                *,
                model: Optional[str] = None,
                one_question_per_request: Optional[bool] = None,
                timeout: Optional[float] = None,
            ) -> Dict[str, Any]:
                if fence_armed.is_set():
                    with audit_lock:
                        shared_state_audit.append(f"leaked_remote_call:{mode}")
                return orig_system_one(
                    state,
                    questions,
                    model=model,
                    one_question_per_request=one_question_per_request,
                    timeout=timeout,
                )

            setattr(client, "system_one", _audited_system_one)
            adapter = System1Adapter(
                client, model_id="kev-4b", schema_dir=SCHEMAS_DIR
            )
            evaluator = ParallelEvaluator(
                adapter,
                per_round_ms=2000,
                full_run_max_seconds=60.0,
                max_workers=2,
                pre_acquire_hook=_hook,
            )
            gate = RoundGate()
            results: List[RoundEvaluation] = []
            errors: List[BaseException] = []

            def _runner() -> None:
                try:
                    results.append(
                        evaluator.evaluate_round(
                            root_snapshot,
                            candidates,
                            top_k=2,
                            round_gate=gate,
                        )
                    )
                except BaseException as exc:
                    errors.append(exc)
                finally:
                    all_parked.set()

            runner_thread = threading.Thread(target=_runner)
            runner_thread.start()
            self.addCleanup(lambda: runner_thread.join(timeout=2.0))

            self.assertTrue(all_parked.wait(timeout=2.0))
            if errors:
                release_workers.set()
                runner_thread.join(timeout=2.0)
                raise errors[0]

            calls_before_fence = client.total_calls
            self.assertEqual(calls_before_fence, 1)
            fence_armed.set()
            if mode == "cancel":
                gate.cancel()
            else:
                gate.trigger_rollback()
            release_workers.set()
            runner_thread.join(timeout=2.0)
            if errors:
                raise errors[0]
            self.assertEqual(len(results), 1)
            for child_ev in results[0].retained_evaluations:
                if child_ev.noul_result.source == "system1" or (
                    child_ev.score_result is not None
                    and child_ev.score_result.source == "system1"
                ):
                    with audit_lock:
                        shared_state_audit.append(f"adopted_cancelled_result:{mode}")
            return gate, client, results[0]

        gate_cancel, client_cancel, eval_cancel = _run_gated_scenario("cancel")
        gate_rb, client_rb, eval_rb = _run_gated_scenario("rollback")

        external_rb_flag = [True]
        ext_gate = RoundGate(is_rolled_back=lambda: external_rb_flag[0])
        ext_acquired = ext_gate.try_acquire()

        # AC-ASSERT: MCTS_S06_4 RoundGate atomically blocks late workers after cancel or rollback with zero new System 1 calls and zero state mutation
        self.assertEqual(client_cancel.total_calls, 1)
        self.assertEqual(client_cancel.noul_calls, [])
        self.assertEqual(client_cancel.score_calls, [])
        self.assertEqual(gate_cancel.dispatched_count, 1)
        self.assertEqual(gate_cancel.blocked_count, 2)
        self.assertTrue(gate_cancel.is_closed)
        self.assertEqual(eval_cancel.dispatched_system1_calls, 1)
        self.assertTrue(eval_cancel.degraded)
        for item in eval_cancel.retained_evaluations:
            self.assertEqual(item.noul_result.source, "fallback")

        self.assertEqual(client_rb.total_calls, 1)
        self.assertEqual(client_rb.noul_calls, [])
        self.assertEqual(client_rb.score_calls, [])
        self.assertEqual(gate_rb.dispatched_count, 1)
        self.assertEqual(gate_rb.blocked_count, 2)
        self.assertTrue(gate_rb.is_closed)
        self.assertEqual(eval_rb.dispatched_system1_calls, 1)
        self.assertTrue(eval_rb.degraded)
        self.assertEqual(shared_state_audit, ["clean-initial-marker"])

        self.assertFalse(ext_acquired)
        self.assertEqual(ext_gate.dispatched_count, 0)
        self.assertEqual(ext_gate.blocked_count, 1)
        self.assertTrue(ext_gate.is_closed)

        inflight_candidates = (
            Candidate("g_inflight", "[ACTION:g_inflight] Neutral surviving branch"),
        )

        def _run_inflight_discard_scenario(
            stage_to_pause: str,
            trigger_mode: str,
        ) -> Tuple[RoundGate, List[str], RoundEvaluation]:
            entered_remote = threading.Event()
            release_remote = threading.Event()
            self.addCleanup(release_remote.set)
            remote_calls: List[str] = []
            call_lock = threading.Lock()
            ext_rolled = [False]

            class _InFlightRemoteClient:
                def __init__(self) -> None:
                    self.model = "kev-4b"

                def system_one(
                    self,
                    state: Any,
                    questions: Mapping[str, Mapping[str, Any]],
                    *,
                    model: Optional[str] = None,
                    one_question_per_request: Optional[bool] = None,
                    timeout: Optional[float] = None,
                ) -> Dict[str, Any]:
                    used_model = model or self.model
                    if "choice" in questions:
                        with call_lock:
                            remote_calls.append("choice")
                        if stage_to_pause == "choice":
                            entered_remote.set()
                            release_remote.wait(timeout=2.0)
                        return {
                            "model": used_model,
                            "isolation_mode": "one_question_per_request",
                            "request_count": 1,
                            "answers": {
                                "choice": {
                                    "question_id": "choice",
                                    "type": "choice",
                                    "choice": "g_inflight",
                                    "probabilities": {"g_inflight": 1.0},
                                }
                            },
                            "latency_ms": 2.0,
                        }
                    if "viability" in questions and "goal_completion" in questions:
                        with call_lock:
                            remote_calls.append("noul")
                        if stage_to_pause == "noul":
                            entered_remote.set()
                            release_remote.wait(timeout=2.0)
                            g_val = 0.97
                        else:
                            g_val = 0.25
                        return {
                            "model": used_model,
                            "isolation_mode": "one_question_per_request",
                            "request_count": 2,
                            "answers": {
                                "viability": {
                                    "question_id": "viability",
                                    "type": "noul",
                                    "noul": 0.96,
                                },
                                "goal_completion": {
                                    "question_id": "goal_completion",
                                    "type": "noul",
                                    "noul": g_val,
                                },
                            },
                            "latency_ms": 4.0,
                        }
                    if "score" in questions:
                        with call_lock:
                            remote_calls.append("score")
                        if stage_to_pause == "score":
                            entered_remote.set()
                            release_remote.wait(timeout=2.0)
                        return {
                            "model": used_model,
                            "isolation_mode": "one_question_per_request",
                            "request_count": 1,
                            "answers": {
                                "score": {
                                    "question_id": "score",
                                    "type": "score",
                                    "score": 10.0,
                                }
                            },
                            "latency_ms": 3.0,
                        }
                    raise AssertionError(f"Unexpected questions: {questions!r}")

            inflight_adapter = System1Adapter(
                _InFlightRemoteClient(),
                model_id="kev-4b",
                schema_dir=SCHEMAS_DIR,
            )
            inflight_evaluator = ParallelEvaluator(
                inflight_adapter,
                per_round_ms=2000,
                full_run_max_seconds=60.0,
                max_workers=1,
                is_rolled_back=(lambda: ext_rolled[0]),
            )
            inflight_gate = RoundGate(is_rolled_back=lambda: ext_rolled[0])
            out_evals: List[RoundEvaluation] = []
            out_errs: List[BaseException] = []

            def _run_eval() -> None:
                try:
                    out_evals.append(
                        inflight_evaluator.evaluate_round(
                            root_snapshot,
                            inflight_candidates,
                            top_k=1,
                            round_gate=inflight_gate,
                        )
                    )
                except BaseException as exc:
                    out_errs.append(exc)
                finally:
                    entered_remote.set()

            worker_t = threading.Thread(target=_run_eval)
            worker_t.start()
            self.addCleanup(lambda: worker_t.join(timeout=2.0))

            self.assertTrue(entered_remote.wait(timeout=2.0))
            if out_errs:
                release_remote.set()
                worker_t.join(timeout=2.0)
                raise out_errs[0]

            if trigger_mode == "cancel":
                inflight_gate.cancel()
            elif trigger_mode == "rollback":
                inflight_gate.trigger_rollback()
            else:
                ext_rolled[0] = True
            release_remote.set()
            worker_t.join(timeout=2.0)
            if out_errs:
                raise out_errs[0]
            self.assertEqual(len(out_evals), 1)
            return inflight_gate, remote_calls, out_evals[0]

        for trig in ("cancel", "rollback", "external_rollback"):
            ig_noul, calls_noul, res_noul = _run_inflight_discard_scenario(
                "noul", trig
            )
            self.assertTrue(ig_noul.is_closed)
            self.assertEqual(calls_noul, ["choice", "noul"])
            self.assertEqual(res_noul.dispatched_system1_calls, 2)
            self.assertTrue(res_noul.degraded)
            ev_noul_item = res_noul.retained_evaluations[0]
            self.assertTrue(ev_noul_item.degraded)
            self.assertEqual(ev_noul_item.noul_result.source, "fallback")
            self.assertEqual(ev_noul_item.noul_result.outcome, "continue")
            self.assertFalse(ev_noul_item.is_terminal)
            self.assertIsNone(ev_noul_item.terminal_reason)
            self.assertIsNotNone(ev_noul_item.score_result)
            assert ev_noul_item.score_result is not None
            self.assertEqual(ev_noul_item.score_result.source, "fallback")
            self.assertLess(ev_noul_item.normalized_value, 1.0)

        for trig_s in ("cancel", "rollback"):
            ig_score, calls_score, res_score = _run_inflight_discard_scenario(
                "score", trig_s
            )
            self.assertTrue(ig_score.is_closed)
            self.assertEqual(calls_score, ["choice", "noul", "score"])
            self.assertTrue(res_score.degraded)
            ev_score_item = res_score.retained_evaluations[0]
            self.assertTrue(ev_score_item.degraded)
            self.assertEqual(ev_score_item.noul_result.source, "system1")
            self.assertIsNotNone(ev_score_item.score_result)
            assert ev_score_item.score_result is not None
            self.assertEqual(ev_score_item.score_result.source, "fallback")
            self.assertLess(ev_score_item.score_result.score, 10.0)

        ig_choice, calls_choice, res_choice = _run_inflight_discard_scenario(
            "choice", "cancel"
        )
        self.assertTrue(ig_choice.is_closed)
        self.assertEqual(calls_choice, ["choice"])
        self.assertEqual(res_choice.dispatched_system1_calls, 1)
        self.assertTrue(res_choice.degraded)
        self.assertEqual(res_choice.choice_result.source, "fallback")
        if res_choice.choice_result.source == "system1":
            shared_state_audit.append("adopted_inflight_choice_cancel")

        rb_event = threading.Event()
        ext_bind_cands = (
            Candidate("a", "[ACTION:a] First child under caller-provided gate"),
            Candidate("b", "[ACTION:b] Second child under caller-provided gate"),
        )
        client_ext_bind = _StateRoutedClient(
            model="kev-4b",
            choice_probs={"a": 0.60, "b": 0.40},
            noul_by_action={
                "a": (0.91, 0.25, 0.0),
                "b": (0.92, 0.30, 0.0),
            },
            score_by_action={
                "a": (8.0, 0.0),
                "b": (8.5, 0.0),
            },
        )
        orig_ext_sys1 = client_ext_bind.system_one

        def _audited_ext_sys1(
            state: Any,
            questions: Mapping[str, Mapping[str, Any]],
            *,
            model: Optional[str] = None,
            one_question_per_request: Optional[bool] = None,
            timeout: Optional[float] = None,
        ) -> Dict[str, Any]:
            if rb_event.is_set():
                shared_state_audit.append("leaked_after_evaluator_rollback")
            return orig_ext_sys1(
                state,
                questions,
                model=model,
                one_question_per_request=one_question_per_request,
                timeout=timeout,
            )

        setattr(client_ext_bind, "system_one", _audited_ext_sys1)

        def _set_rb_on_noul(stage: str, target_id: str) -> None:
            if stage == "noul":
                rb_event.set()

        adapter_ext_bind = System1Adapter(
            client_ext_bind, model_id="kev-4b", schema_dir=SCHEMAS_DIR
        )
        evaluator_ext_bind = ParallelEvaluator(
            adapter_ext_bind,
            per_round_ms=2000,
            full_run_max_seconds=60.0,
            max_workers=1,
            is_rolled_back=rb_event.is_set,
            pre_acquire_hook=_set_rb_on_noul,
        )
        caller_gate = RoundGate()
        round_ext_bind = evaluator_ext_bind.evaluate_round(
            root_snapshot,
            ext_bind_cands,
            top_k=2,
            round_gate=caller_gate,
        )
        self.assertTrue(rb_event.is_set())
        self.assertTrue(caller_gate.is_rolled_back)
        self.assertTrue(caller_gate.is_aborted)
        self.assertTrue(caller_gate.is_closed)
        self.assertEqual(client_ext_bind.choice_calls, 1)
        self.assertEqual(client_ext_bind.noul_calls, [])
        self.assertEqual(client_ext_bind.score_calls, [])
        self.assertEqual(round_ext_bind.dispatched_system1_calls, 1)
        self.assertEqual(caller_gate.dispatched_count, 1)
        self.assertEqual(caller_gate.blocked_count, 2)
        self.assertTrue(round_ext_bind.degraded)
        for ev_ext in round_ext_bind.retained_evaluations:
            self.assertEqual(ev_ext.noul_result.source, "fallback")
            assert ev_ext.score_result is not None
            self.assertEqual(ev_ext.score_result.source, "fallback")
        self.assertEqual(shared_state_audit, ["clean-initial-marker"])

    def test_MCTS_S06_7_clean_completion_leaves_no_stray_worker_threads(self) -> None:
        _record_source(
            self,
            "MCTS_S06_7",
            "Active thread set comparison before and after non-timeout ParallelEvaluator batch plus shutdown(wait=True) spy verification",
        )
        cfg = load_config(
            FIXTURES_DIR / "engine-config" / "valid-shadow.json",
            schema_dir=SCHEMAS_DIR,
        )
        client = _StateRoutedClient(
            model=cfg.system1.model_id,
            choice_probs={"w0": 0.40, "w1": 0.30, "w2": 0.20, "w3": 0.10},
            noul_by_action={
                "w0": (0.94, 0.25, 0.005),
                "w1": (0.96, 0.97, 0.005),
                "w2": (0.91, 0.35, 0.005),
            },
            score_by_action={
                "w0": (7.8, 0.005),
                "w2": (8.4, 0.005),
            },
        )
        adapter = System1Adapter.from_config(client, cfg, schema_dir=SCHEMAS_DIR)
        submit_records: List[str] = []
        shutdown_records: List[Tuple[bool, bool]] = []

        def _spy_factory(workers: int) -> concurrent.futures.Executor:
            return _SpyExecutor(workers, submit_records, shutdown_records)

        evaluator = ParallelEvaluator.from_config(
            adapter,
            cfg,
            max_workers=3,
            executor_factory=_spy_factory,
        )
        root_snapshot = StateSnapshot(
            goal="Verify clean worker thread reclamation on normal round completion",
            history=("init",),
        )
        candidates = (
            Candidate("w0", "[ACTION:w0] Continue branch zero"),
            Candidate("w1", "[ACTION:w1] Goal reached branch one"),
            Candidate("w2", "[ACTION:w2] Continue branch two"),
            Candidate("w3", "[ACTION:w3] Pruned branch three"),
        )

        threads_before: Set[Optional[int]] = {
            t.ident for t in threading.enumerate() if t.is_alive()
        }
        round_eval = evaluator.evaluate_round(
            root_snapshot, candidates, top_k=cfg.search.top_k
        )
        threads_after: Set[Optional[int]] = {
            t.ident for t in threading.enumerate() if t.is_alive()
        }

        # AC-ASSERT: MCTS_S06_7 clean round completion invokes executor.shutdown(wait=True) and leaves zero stray worker threads
        self.assertFalse(round_eval.timed_out)
        self.assertFalse(round_eval.degraded)
        self.assertEqual(shutdown_records, [(True, False)])
        self.assertEqual(threads_after, threads_before)
        self.assertEqual(len(submit_records), 6)


if __name__ == "__main__":
    unittest.main()
