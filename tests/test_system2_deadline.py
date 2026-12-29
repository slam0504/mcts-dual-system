from __future__ import annotations

import json
import os
import socket
import sys
import threading
import time
import unittest
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
SCHEMAS_DIR = REPO_ROOT / "schemas"

if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from mcts_engine.active_gate import RuntimeVersionTuple, compute_config_fingerprint
from mcts_engine.config import EngineConfig, load_config
from mcts_engine.engine import ActionRoutedFastEvaluator, DecisionEngine, StepClock
from mcts_engine.errors import ContractViolation
from mcts_engine.generators import (
    DeadlineRecordingFinalExecutor,
    DeadlineScriptedPolicyGenerator,
    RecordingFinalExecutor,
    ScriptedPolicyGenerator,
)
from mcts_engine.models import (
    STOP_LATENCY_BUDGET_EXHAUSTED,
    STOP_MAX_ITERATIONS,
    Candidate,
    StateSnapshot,
)
from mcts_engine.overlay import PRIVATE_DIR_ENV
from mcts_engine.rollback import MODE_ACTIVE, ROLLBACK_ENV_VAR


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


def _make_config(
    *,
    max_iterations: int = 4,
    ucb1_c: float = 1.414,
    top_k: int = 2,
    per_round_ms: int = 1500,
    full_run_max_seconds: float = 2.0,
) -> EngineConfig:
    raw: Dict[str, Any] = {
        "schema_version": 1,
        "search": {
            "max_iterations": max_iterations,
            "ucb1_c": ucb1_c,
            "top_k": top_k,
        },
        "early_stopping": {
            "viability_fail_threshold": 0.10,
            "goal_reached_threshold": 0.95,
        },
        "system1": {
            "model_id": "kev-4b",
        },
        "latency_budget": {
            "per_round_ms": per_round_ms,
            "full_run_max_seconds": full_run_max_seconds,
        },
        "fallback": {
            "strategy": "heuristic_rules",
        },
        "rollback": {
            "env_var": ROLLBACK_ENV_VAR,
            "check_before_each_iteration": True,
            "max_effect_seconds": 5.0,
        },
        "shadow_mode": {
            "mode": MODE_ACTIVE,
            "shadow_only": False,
            "enables_l1_traffic": True,
            "decision_applied": True,
            "finding_c_permitted": False,
            "calibration_gate": {
                "ece_max": 0.04,
            },
        },
        "overlay": {
            "private_dir_env": PRIVATE_DIR_ENV,
            "on_unavailable": "fail_closed",
        },
    }
    return load_config(raw, schema_dir=SCHEMAS_DIR)


def _active_gate_kwargs(
    cfg: EngineConfig,
    *,
    dataset_fingerprint: str = "ds-sys2-deadline-v1",
) -> Dict[str, Any]:
    vt = RuntimeVersionTuple(
        model_version=cfg.system1.model_id,
        config_fingerprint=compute_config_fingerprint(cfg),
        dataset_fingerprint=dataset_fingerprint,
    )
    return {
        "promotion_report": {
            "schema_version": 1,
            "model_version": vt.model_version,
            "config_fingerprint": vt.config_fingerprint,
            "dataset_fingerprint": vt.dataset_fingerprint,
            "sample_count": 20,
            "ece": 0.02,
            "abstain_rate": 0.10,
            "abstain_count": 2,
            "abstain_denominator": 20,
            "post_fallback_calls": 0,
            "human_approved": True,
            "can_promote": True,
            "recommendation": "promote",
        },
        "approval_record": {
            "model_version": vt.model_version,
            "config_fingerprint": vt.config_fingerprint,
            "dataset_fingerprint": vt.dataset_fingerprint,
            "approved": True,
            "approved_by": "test-reviewer",
            "approval_ref": "APR-TEST-DL-001",
        },
        "runtime_version_tuple": vt,
    }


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


class _FakeClock:
    """Thread-safe deterministic monotonic clock test double."""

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


class _SequenceClock:
    """Thread-safe clock returning scripted timestamps before holding final value."""

    def __init__(self, values: Sequence[float]) -> None:
        self._lock = threading.Lock()
        self._values = list(values)
        self._index = 0

    def __call__(self) -> float:
        with self._lock:
            val = self._values[self._index]
            if self._index + 1 < len(self._values):
                self._index += 1
            return val


class _TickAndAdvanceClock:
    """Legacy stepping clock advancing a fixed delta on every clock read."""

    def __init__(self, initial: float = 500.0, tick_per_read: float = 0.05) -> None:
        self._lock = threading.Lock()
        self._now = float(initial)
        self._tick = float(tick_per_read)

    def __call__(self) -> float:
        with self._lock:
            self._now += self._tick
            return self._now


class _FakeSystem1Client:
    """Deterministic KevClientProtocol double with optional per-call hook."""

    def __init__(
        self,
        *,
        model: str = "kev-4b",
        on_call: Optional[Callable[[str, str], None]] = None,
    ) -> None:
        self.model = model
        self._on_call = on_call
        self._lock = threading.Lock()
        self.total_calls = 0

    def system_one(
        self,
        state: Any,
        questions: Mapping[str, Mapping[str, Any]],
        *,
        model: Optional[str] = None,
        one_question_per_request: Optional[bool] = None,
        timeout: Optional[float] = None,
    ) -> Dict[str, Any]:
        del one_question_per_request, timeout
        state_text = state.to_text() if isinstance(state, StateSnapshot) else str(state)
        leaf_aid = _extract_leaf_action_id(state_text)
        used_model = self.model if model is None else model
        answers: Dict[str, Dict[str, Any]] = {}
        primitive_seen = "unknown"

        for qid, qspec in questions.items():
            qtype = str(qspec.get("type", ""))
            primitive_seen = qtype
            if qtype == "choice":
                criteria = qspec.get("criteria")
                cids = list(criteria.keys()) if isinstance(criteria, Mapping) else []
                probs = (
                    {cid: round(1.0 / len(cids), 6) for cid in cids} if cids else {}
                )
                answers[qid] = {
                    "question_id": qid,
                    "type": "choice",
                    "choice": cids[0] if cids else "",
                    "probabilities": probs,
                }
            elif qtype == "noul":
                answers[qid] = {
                    "question_id": qid,
                    "type": "noul",
                    "noul": 0.25 if qid == "goal_completion" else 0.92,
                }
            elif qtype == "score":
                answers[qid] = {
                    "question_id": qid,
                    "type": "score",
                    "score": 8.0,
                }
            else:
                raise ContractViolation(f"Unsupported question type: {qtype!r}")

        with self._lock:
            self.total_calls += 1
        if self._on_call is not None:
            self._on_call(primitive_seen, leaf_aid)

        return {
            "model": used_model,
            "backend": "deadline-fake-system1",
            "isolation_mode": "one_question_per_request",
            "request_count": len(questions),
            "answers": answers,
            "latency_ms": 1.0,
        }


class System2DeadlineTests(unittest.TestCase):
    """Acceptance and sandbox tests for MCTSP3_S08_1 and MCTSP3_S08_2."""

    def _assert_policy_fake_clock_and_legacy_contracts(self) -> None:
        # (a) Pre-call deadline depletion immediately before PolicyGenerator dispatch.
        pre_clock = StepClock(sequence=(100.0, 100.5, 101.2))
        pre_gen = DeadlineScriptedPolicyGenerator(
            default_candidates=(Candidate("step_a", "never dispatched"),)
        )
        pre_exec = DeadlineRecordingFinalExecutor()
        pre_client = ActionRoutedFastEvaluator(
            model="kev-4b",
            default_noul=(0.92, 0.25),
            default_score=8.0,
        )
        pre_cfg = _make_config(max_iterations=3, full_run_max_seconds=1.0)
        pre_res = DecisionEngine(
            pre_cfg,
            pre_gen,
            pre_exec,
            system1_client=pre_client,
            clock=pre_clock,
            schema_dir=SCHEMAS_DIR,
            **_active_gate_kwargs(pre_cfg),
        ).run("Pre-call deadline exhaustion", tree_id="tree-s08-pre-policy")
        self.assertEqual(pre_res.stop_reason, STOP_LATENCY_BUDGET_EXHAUSTED)
        self.assertEqual(pre_gen.call_count, 0)
        self.assertEqual(pre_client.total_calls, 0)
        self.assertFalse(pre_res.viable)
        self.assertEqual(pre_exec.call_count, 0)

        # (b) Exact deducted timeout passed across rounds: round 1 gets 2.0s; after +0.6s round 2 gets 1.4s.
        deduct_clock = StepClock(initial=100.0)
        deduct_gen = DeadlineScriptedPolicyGenerator(
            by_node_id={
                "root": (Candidate("r1_act", "round 1 step"),),
                "root:r1_act": (Candidate("r2_act", "round 2 step"),),
            }
        )
        deduct_exec = DeadlineRecordingFinalExecutor()
        deduct_client = ActionRoutedFastEvaluator(
            model="kev-4b",
            default_noul=(0.92, 0.25),
            default_score=8.0,
            step_clock=deduct_clock,
            advance_once_on_primitive={"score": 0.6},
        )
        deduct_cfg = _make_config(max_iterations=2, full_run_max_seconds=2.0)
        deduct_res = DecisionEngine(
            deduct_cfg,
            deduct_gen,
            deduct_exec,
            system1_client=deduct_client,
            clock=deduct_clock,
            schema_dir=SCHEMAS_DIR,
            **_active_gate_kwargs(deduct_cfg),
        ).run("Exact deadline deduction", tree_id="tree-s08-deduct")
        self.assertEqual(deduct_res.stop_reason, STOP_MAX_ITERATIONS)
        self.assertEqual(deduct_gen.call_count, 2)
        self.assertIsNotNone(deduct_gen.recorded_timeouts[0])
        self.assertIsNotNone(deduct_gen.recorded_timeouts[1])
        self.assertAlmostEqual(deduct_gen.recorded_timeouts[0], 2.0, places=6)
        self.assertAlmostEqual(deduct_gen.recorded_timeouts[1], 1.4, places=6)
        self.assertEqual(deduct_exec.call_count, 1)
        self.assertIsNotNone(deduct_exec.recorded_timeouts[0])
        self.assertAlmostEqual(deduct_exec.recorded_timeouts[0], 1.4, places=6)

        # (c) Post-call overrun during PolicyGenerator aborts expansion and System 1 calls.
        post_clock = StepClock(initial=200.0)

        def _overrun_in_policy(
            _snap: StateSnapshot,
            _temp: float,
            _timeout: Optional[float],
        ) -> Sequence[Candidate]:
            post_clock.advance(2.5)
            return (Candidate("late_act", "must not be expanded"),)

        post_gen = DeadlineScriptedPolicyGenerator(callback=_overrun_in_policy)
        post_exec = DeadlineRecordingFinalExecutor()
        post_client = ActionRoutedFastEvaluator(
            model="kev-4b",
            default_noul=(0.92, 0.25),
            default_score=8.0,
        )
        post_cfg = _make_config(max_iterations=3, full_run_max_seconds=2.0)
        post_res = DecisionEngine(
            post_cfg,
            post_gen,
            post_exec,
            system1_client=post_client,
            clock=post_clock,
            schema_dir=SCHEMAS_DIR,
            **_active_gate_kwargs(post_cfg),
        ).run("Post-call policy overrun", tree_id="tree-s08-post-policy")
        self.assertEqual(post_res.stop_reason, STOP_LATENCY_BUDGET_EXHAUSTED)
        self.assertEqual(post_gen.call_count, 1)
        self.assertIsNotNone(post_gen.recorded_timeouts[0])
        self.assertAlmostEqual(post_gen.recorded_timeouts[0], 2.0, places=6)
        self.assertEqual(post_client.total_calls, 0)
        self.assertEqual(post_res.iterations, 0)
        self.assertFalse(post_res.viable)
        self.assertEqual(post_exec.call_count, 0)

        # (e) Legacy test doubles without timeout kwarg remain 100% compatible.
        legacy_clock = StepClock(initial=500.0, step_on_read=0.05)
        legacy_gen = ScriptedPolicyGenerator(
            by_node_id={
                "root": (Candidate("leg_1", "legacy step 1"),),
                "root:leg_1": (Candidate("leg_2", "legacy step 2"),),
            }
        )
        legacy_exec = RecordingFinalExecutor()
        legacy_client = ActionRoutedFastEvaluator(
            model="kev-4b",
            default_noul=(0.92, 0.25),
            default_score=8.0,
        )
        legacy_cfg = _make_config(max_iterations=2, full_run_max_seconds=1.0)
        legacy_res = DecisionEngine(
            legacy_cfg,
            legacy_gen,
            legacy_exec,
            system1_client=legacy_client,
            clock=legacy_clock,
            schema_dir=SCHEMAS_DIR,
            **_active_gate_kwargs(legacy_cfg),
        ).run("Legacy compatibility", tree_id="tree-s08-legacy")
        self.assertEqual(legacy_res.stop_reason, STOP_MAX_ITERATIONS)
        self.assertTrue(legacy_res.viable)
        self.assertEqual(legacy_gen.call_count, 2)
        self.assertEqual(legacy_exec.call_count, 1)
        self.assertIsNotNone(legacy_res.final_output)

    def _assert_executor_fake_clock_contracts(self) -> None:
        # (a) Viable search completes iterations, then clock is past run_deadline before FinalExecutor.
        pre_exec_clock = StepClock(initial=100.0)
        pre_exec_gen = DeadlineScriptedPolicyGenerator(
            by_node_id={"root": (Candidate("step_done", "converges round 1"),)}
        )
        pre_exec = DeadlineRecordingFinalExecutor()
        pre_exec_client = ActionRoutedFastEvaluator(
            model="kev-4b",
            default_noul=(0.92, 0.25),
            default_score=8.0,
            step_clock=pre_exec_clock,
            advance_on_primitive={"score": 1.2},
        )
        pre_exec_cfg = _make_config(max_iterations=1, full_run_max_seconds=1.0)
        pre_exec_engine = DecisionEngine(
            pre_exec_cfg,
            pre_exec_gen,
            pre_exec,
            system1_client=pre_exec_client,
            clock=pre_exec_clock,
            schema_dir=SCHEMAS_DIR,
            **_active_gate_kwargs(pre_exec_cfg),
        )
        with self.assertRaises(ContractViolation):
            pre_exec_engine.run("Pre-executor deadline exhausted", tree_id="tree-s08-pre-exec")
        self.assertEqual(pre_exec.call_count, 0)

        # (c) FinalExecutor has remaining budget (0.3s), advances past run_deadline inside formatter,
        # and returns non-empty text -> DecisionEngine must reject post-call overrun.
        post_exec_clock = StepClock(initial=100.0)
        observed_exec_timeouts: List[Optional[float]] = []

        def _slow_formatter(
            traj: Tuple[str, ...],
            snap: StateSnapshot,
            _temp: float,
            timeout: Optional[float],
        ) -> str:
            observed_exec_timeouts.append(timeout)
            post_exec_clock.advance(0.5)
            return f"Overtime answer for {traj[-1]} ({snap.node_id})"

        post_exec_gen = DeadlineScriptedPolicyGenerator(
            by_node_id={"root": (Candidate("step_post", "converges before slow executor"),)}
        )
        post_exec = DeadlineRecordingFinalExecutor(formatter=_slow_formatter)
        post_exec_client = ActionRoutedFastEvaluator(
            model="kev-4b",
            default_noul=(0.92, 0.25),
            default_score=8.0,
            step_clock=post_exec_clock,
            advance_on_primitive={"score": 0.7},
        )
        post_exec_cfg = _make_config(max_iterations=1, full_run_max_seconds=1.0)
        post_exec_engine = DecisionEngine(
            post_exec_cfg,
            post_exec_gen,
            post_exec,
            system1_client=post_exec_client,
            clock=post_exec_clock,
            schema_dir=SCHEMAS_DIR,
            **_active_gate_kwargs(post_exec_cfg),
        )
        with self.assertRaises(ContractViolation):
            post_exec_engine.run("Post-executor overrun", tree_id="tree-s08-post-exec")
        self.assertEqual(post_exec.call_count, 1)
        self.assertEqual(len(observed_exec_timeouts), 1)
        self.assertIsNotNone(observed_exec_timeouts[0])
        self.assertAlmostEqual(observed_exec_timeouts[0], 0.3, places=6)

    def test_MCTSP3_S08_1_engine_deducts_policy_deadline_converges_on_overrun_and_keeps_legacy_compat(
        self,
    ) -> None:
        _record_source(
            self,
            "MCTSP3_S08_1",
            "Fake clocks, DeadlineScriptedPolicyGenerator, legacy doubles, and LocalChatServer with HttpPolicyGenerator",
        )
        from mcts_engine.local_llm_server import LocalChatServer
        from mcts_engine.system2_gateway import HttpChatGateway, HttpPolicyGenerator

        self._assert_policy_fake_clock_and_legacy_contracts()

        # (d) Real LocalChatServer + HttpChatGateway(timeout=5.0) compressed by full_run_max_seconds=1.0.
        with LocalChatServer() as server:
            server.queue_delay(2.2)
            server.queue_candidates(
                [{"action_id": "too_late", "description": "delayed beyond run deadline"}]
            )
            gateway = HttpChatGateway(
                server.base_url,
                model="sys2-planner-v1",
                timeout=5.0,
                max_retries=0,
            )
            policy_gen = HttpPolicyGenerator(gateway)
            executor = DeadlineRecordingFinalExecutor()
            client = ActionRoutedFastEvaluator(
                model="kev-4b",
                default_noul=(0.92, 0.25),
                default_score=8.0,
            )
            engine_cfg = _make_config(max_iterations=1, full_run_max_seconds=1.0)
            engine = DecisionEngine(
                engine_cfg,
                policy_gen,
                executor,
                system1_client=client,
                schema_dir=SCHEMAS_DIR,
                **_active_gate_kwargs(engine_cfg),
            )

            t0 = time.monotonic()
            # AC-ASSERT: MCTSP3_S08_1 DecisionEngine passes remaining run_deadline to timeout-capable PolicyGenerator, stops on pre/post overrun, and stays compatible with legacy doubles
            with self.assertRaises(ContractViolation):
                engine.run("Compress HttpPolicyGenerator wait to run_deadline", tree_id="tree-s08-http-pol")
            elapsed = time.monotonic() - t0
            self.assertLess(elapsed, 1.50)
            self.assertEqual(client.total_calls, 0)
            self.assertEqual(executor.call_count, 0)

    def test_MCTSP3_S08_2_engine_enforces_run_deadline_before_during_and_after_final_executor(
        self,
    ) -> None:
        _record_source(
            self,
            "MCTSP3_S08_2",
            "Fake clocks, DeadlineRecordingFinalExecutor, and LocalChatServer with HttpFinalExecutor",
        )
        from mcts_engine.local_llm_server import LocalChatServer
        from mcts_engine.system2_gateway import (
            HttpChatGateway,
            HttpFinalExecutor,
            HttpPolicyGenerator,
        )

        self._assert_executor_fake_clock_contracts()

        # (a-http) Pre-executor deadline exhausted -> HttpFinalExecutor receives 0 HTTP requests.
        pre_http_clock = StepClock(initial=300.0)

        with LocalChatServer() as zero_req_server:
            zero_gateway = HttpChatGateway(
                zero_req_server.base_url,
                model="sys2-executor-v1",
                timeout=5.0,
                max_retries=0,
                clock=pre_http_clock,
            )
            zero_exec = HttpFinalExecutor(zero_gateway)
            zero_gen = DeadlineScriptedPolicyGenerator(
                by_node_id={"root": (Candidate("done_step", "viable path"),)}
            )
            zero_client = ActionRoutedFastEvaluator(
                model="kev-4b",
                default_noul=(0.92, 0.25),
                default_score=8.0,
                step_clock=pre_http_clock,
                advance_on_primitive={"score": 1.5},
            )
            zero_cfg = _make_config(max_iterations=1, full_run_max_seconds=1.0)
            zero_engine = DecisionEngine(
                zero_cfg,
                zero_gen,
                zero_exec,
                system1_client=zero_client,
                clock=pre_http_clock,
                schema_dir=SCHEMAS_DIR,
                **_active_gate_kwargs(zero_cfg),
            )
            with self.assertRaises(ContractViolation):
                zero_engine.run("Zero HTTP requests when budget exhausted", tree_id="tree-s08-http-zero")
            self.assertEqual(zero_req_server.request_count, 0)

        # (b) LocalChatServer fast PolicyGenerator response, System 1 consumes ~0.75s,
        # then delayed FinalExecutor response (1.5s) is cut off by remaining ~0.25s of
        # full_run_max_seconds=1.0 (far less than 1.5s delay and gateway timeout=5.0).
        with LocalChatServer() as exec_delay_server:
            exec_delay_server.queue_delay(0.0)
            exec_delay_server.queue_candidates(
                [{"action_id": "fast_step", "description": "fast policy response"}]
            )
            exec_delay_server.queue_delay(1.5)
            exec_delay_server.queue_chat_content("Delayed final answer past budget")

            gateway = HttpChatGateway(
                exec_delay_server.base_url,
                model="sys2-dual-v1",
                timeout=5.0,
                max_retries=0,
            )
            policy_gen = HttpPolicyGenerator(gateway)
            final_exec = HttpFinalExecutor(gateway)
            client = ActionRoutedFastEvaluator(
                model="kev-4b",
                default_noul=(0.92, 0.25),
                default_score=8.0,
                sleep_on_primitive={"score": 0.75},
            )
            engine_cfg = _make_config(max_iterations=1, full_run_max_seconds=1.0)
            engine = DecisionEngine(
                engine_cfg,
                policy_gen,
                final_exec,
                system1_client=client,
                schema_dir=SCHEMAS_DIR,
                **_active_gate_kwargs(engine_cfg),
            )

            t0 = time.monotonic()
            # AC-ASSERT: MCTSP3_S08_2 DecisionEngine blocks FinalExecutor dispatch at 0 requests when budget is exhausted, deducts timeout during execution, and rejects post-call overruns
            with self.assertRaises(ContractViolation):
                engine.run("Enforce run_deadline on FinalExecutor", tree_id="tree-s08-http-exec")
            score_ts = client.primitive_timestamps.get("score", [])
            self.assertTrue(score_ts)
            exec_t0 = score_ts[-1]
            self.assertGreater(exec_t0, 0.0)
            total_elapsed = time.monotonic() - t0
            exec_elapsed = time.monotonic() - exec_t0
            self.assertLess(exec_elapsed, 0.70)
            self.assertLess(total_elapsed, 1.45)
            self.assertEqual(exec_delay_server.request_count, 2)

    def test_deadline_deduction_fake_clock_and_socketpair_in_sandbox(self) -> None:
        """Sandbox-safe verification using fake clocks and socketpair without TCP bind()."""
        from mcts_engine.system2_gateway import (
            HttpChatGateway,
            HttpFinalExecutor,
            HttpPolicyGenerator,
        )
        from tests.test_system2_retry import _SocketPairOpener

        baseline_thread_ids = {
            t.ident
            for t in threading.enumerate()
            if t.is_alive() and t.ident is not None
        }

        self._assert_policy_fake_clock_and_legacy_contracts()
        self._assert_executor_fake_clock_contracts()

        stop_pol = threading.Event()

        def _slow_policy_responder(server_sock: socket.socket) -> None:
            if stop_pol.wait(2.2):
                return
            body = b'{"choices":[{"message":{"content":"{\\"candidates\\":[{\\"action_id\\":\\"a1\\"}]}"}}]}'
            header = (
                "HTTP/1.1 200 OK\r\n"
                "Content-Type: application/json\r\n"
                f"Content-Length: {len(body)}\r\n\r\n"
            ).encode("ascii")
            server_sock.sendall(header + body)

        opener_pol = _SocketPairOpener(_slow_policy_responder)
        try:
            gw_pol = HttpChatGateway(
                "http://127.0.0.1:9/v1",
                model="sys2-sandbox-pol",
                timeout=5.0,
                max_retries=0,
                opener=opener_pol,
            )
            pol_cfg = _make_config(max_iterations=1, full_run_max_seconds=1.0)
            pol_engine = DecisionEngine(
                pol_cfg,
                HttpPolicyGenerator(gw_pol),
                DeadlineRecordingFinalExecutor(),
                system1_client=ActionRoutedFastEvaluator(
                    model="kev-4b",
                    default_noul=(0.92, 0.25),
                    default_score=8.0,
                ),
                schema_dir=SCHEMAS_DIR,
                **_active_gate_kwargs(pol_cfg),
            )
            t0_pol = time.monotonic()
            with self.assertRaises(ContractViolation):
                pol_engine.run("Sandbox socketpair policy deadline", tree_id="tree-s08-sp-pol")
            self.assertLess(time.monotonic() - t0_pol, 1.50)
            self.assertEqual(opener_pol.request_count, 1)
        finally:
            stop_pol.set()
            opener_pol.cleanup()

        stop_exec = threading.Event()

        def _slow_exec_responder(server_sock: socket.socket) -> None:
            if stop_exec.wait(1.5):
                return
            body = b'{"choices":[{"message":{"content":"Late socketpair answer"}}]}'
            header = (
                "HTTP/1.1 200 OK\r\n"
                "Content-Type: application/json\r\n"
                f"Content-Length: {len(body)}\r\n\r\n"
            ).encode("ascii")
            server_sock.sendall(header + body)

        opener_exec = _SocketPairOpener(_slow_exec_responder)
        try:
            gw_exec = HttpChatGateway(
                "http://127.0.0.1:9/v1",
                model="sys2-sandbox-exec",
                timeout=5.0,
                max_retries=0,
                opener=opener_exec,
            )
            exec_client = ActionRoutedFastEvaluator(
                model="kev-4b",
                default_noul=(0.92, 0.25),
                default_score=8.0,
                sleep_on_primitive={"score": 0.75},
            )
            exec_cfg = _make_config(max_iterations=1, full_run_max_seconds=1.0)
            exec_engine = DecisionEngine(
                exec_cfg,
                DeadlineScriptedPolicyGenerator(
                    by_node_id={"root": (Candidate("sp_step", "converge to slow executor"),)}
                ),
                HttpFinalExecutor(gw_exec),
                system1_client=exec_client,
                schema_dir=SCHEMAS_DIR,
                **_active_gate_kwargs(exec_cfg),
            )
            t0_exec = time.monotonic()
            with self.assertRaises(ContractViolation):
                exec_engine.run("Sandbox socketpair executor deadline", tree_id="tree-s08-sp-exec")
            sp_score_ts = exec_client.primitive_timestamps.get("score", [])
            self.assertTrue(sp_score_ts)
            sp_exec_t0 = sp_score_ts[-1]
            self.assertGreater(sp_exec_t0, 0.0)
            self.assertLess(time.monotonic() - sp_exec_t0, 0.70)
            self.assertLess(time.monotonic() - t0_exec, 1.45)
            self.assertEqual(opener_exec.request_count, 1)
        finally:
            stop_exec.set()
            opener_exec.cleanup()

        leaked = [
            t
            for t in threading.enumerate()
            if t.is_alive() and t.ident not in baseline_thread_ids
        ]
        self.assertEqual(leaked, [])


if __name__ == "__main__":
    unittest.main()
