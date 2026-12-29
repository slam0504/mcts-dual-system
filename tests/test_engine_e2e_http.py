from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
SCHEMAS_DIR = REPO_ROOT / "schemas"

if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from mcts_engine import schema_check
from mcts_engine.active_gate import RuntimeVersionTuple, compute_config_fingerprint
from mcts_engine.adapter import System1Adapter
from mcts_engine.config import EngineConfig, load_config
from mcts_engine.engine import DecisionEngine
from mcts_engine.errors import ContractViolation
from mcts_engine.fake_evaluator import FakeFastEvaluator
from mcts_engine.generators import RecordingFinalExecutor, ScriptedPolicyGenerator
from mcts_engine.local_server import LocalSystemOneServer
from mcts_engine.models import STOP_GOAL_REACHED, Candidate, StateSnapshot
from mcts_engine.overlay import PRIVATE_DIR_ENV
from mcts_engine.rollback import MODE_ACTIVE, MODE_L2_ONLY, ROLLBACK_ENV_VAR
from mcts_engine.trajectory import TrajectoryStore
from mcts_engine.transport import HttpSystemOneTransport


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


def _make_http_e2e_config(
    *,
    max_iterations: int = 3,
    top_k: int = 2,
    per_round_ms: int = 1500,
    full_run_max_seconds: float = 30.0,
    model_id: str = "kev-4b",
) -> EngineConfig:
    raw: Dict[str, Any] = {
        "schema_version": 1,
        "search": {
            "max_iterations": max_iterations,
            "ucb1_c": 1.414,
            "top_k": top_k,
        },
        "early_stopping": {
            "viability_fail_threshold": 0.10,
            "goal_reached_threshold": 0.95,
        },
        "system1": {
            "model_id": model_id,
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
    dataset_fingerprint: str = "ds-http-e2e-v1",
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
            "approval_ref": "APR-TEST-HTTP-001",
        },
        "runtime_version_tuple": vt,
    }


def _extract_action_from_http_state(state_text: str) -> str:
    start_marker = "[History]\n"
    end_marker = "\n\n[Domain Rules]"
    s_pos = state_text.find(start_marker)
    e_pos = state_text.find(end_marker)
    if s_pos == -1 or e_pos == -1 or e_pos <= s_pos:
        return "root"
    body = state_text[s_pos + len(start_marker) : e_pos].strip()
    if not body or body == "(none)":
        return "root"
    last_line = body.splitlines()[-1].strip()
    if last_line.startswith("- "):
        last_line = last_line[2:].strip()
    return last_line.split(":", 1)[0].strip()


class _HttpActionBackend:
    """Thread-safe deterministic backend for LocalSystemOneServer routing by leaf action_id."""

    def __init__(
        self,
        *,
        model: str = "kev-4b",
        choice_probs: Mapping[str, float],
        noul_by_action: Mapping[str, Tuple[float, float]],
        score_by_action: Mapping[str, float],
    ) -> None:
        self.model = model
        self._choice_probs = dict(choice_probs)
        self._noul_by_action = dict(noul_by_action)
        self._score_by_action = dict(score_by_action)

    def system_one(
        self,
        state: Any,
        questions: Mapping[str, Mapping[str, Any]],
        *,
        model: Optional[str] = None,
        one_question_per_request: Optional[bool] = None,
    ) -> Dict[str, Any]:
        del one_question_per_request
        state_text = state.to_text() if isinstance(state, StateSnapshot) else str(state)
        leaf_aid = _extract_action_from_http_state(state_text)
        used_model = self.model if model is None else model
        answers: Dict[str, Dict[str, Any]] = {}

        for qid, qspec in questions.items():
            qtype = str(qspec.get("type", ""))
            if qtype == "choice":
                criteria = qspec.get("criteria")
                cids = list(criteria.keys()) if isinstance(criteria, Mapping) else []
                raw_w = [float(self._choice_probs.get(cid, 0.1)) for cid in cids]
                total_w = sum(raw_w)
                probs = {
                    cid: round(w / total_w, 6)
                    for cid, w in zip(cids, raw_w)
                }
                answers[qid] = {
                    "question_id": qid,
                    "type": "choice",
                    "choice": cids[0] if cids else "",
                    "probabilities": probs,
                }
            elif qtype == "noul":
                v_prob, g_prob = self._noul_by_action.get(leaf_aid, (0.93, 0.25))
                answers[qid] = {
                    "question_id": qid,
                    "type": "noul",
                    "noul": g_prob if qid == "goal_completion" else v_prob,
                }
            elif qtype == "score":
                answers[qid] = {
                    "question_id": qid,
                    "type": "score",
                    "score": float(self._score_by_action.get(leaf_aid, 6.4)),
                }
            else:
                raise ContractViolation(f"Unsupported question type: {qtype!r}")

        return {
            "model": used_model,
            "backend": "local-http-action-backend",
            "isolation_mode": "one_question_per_request",
            "request_count": len(questions),
            "answers": answers,
            "latency_ms": 1.5,
        }


class EngineHttpE2ETests(unittest.TestCase):
    """Loopback HTTP end-to-end tests for MCTS_S11_1 and MCTS_S11_2."""

    def test_MCTS_S11_1_full_loopback_http_decision_engine_and_private_trajectory(
        self,
    ) -> None:
        _record_source(
            self,
            "MCTS_S11_1",
            "LocalSystemOneServer on 127.0.0.1 /v1/systemone wired through HttpSystemOneTransport, System1Adapter, DecisionEngine, and TrajectoryStore",
        )
        cfg = _make_http_e2e_config(
            max_iterations=4,
            top_k=2,
            per_round_ms=1500,
            model_id="kev-4b",
        )
        backend = _HttpActionBackend(
            model="kev-4b",
            choice_probs={
                "c_best": 0.55,
                "c_mid": 0.35,
                "c_prune": 0.10,
                "finish_goal": 0.60,
                "keep_going": 0.30,
                "bad_prune": 0.10,
            },
            noul_by_action={
                "c_best": (0.95, 0.30),
                "c_mid": (0.90, 0.15),
                "finish_goal": (0.97, 0.98),
                "keep_going": (0.92, 0.25),
            },
            score_by_action={
                "c_best": 8.2,
                "c_mid": 5.5,
                "keep_going": 6.4,
            },
        )
        policy_gen = ScriptedPolicyGenerator(
            by_node_id={
                "root": (
                    Candidate("c_best", "promising architecture step"),
                    Candidate("c_mid", "backup architecture step"),
                    Candidate("c_prune", "low ranked option"),
                ),
                "root:c_best": (
                    Candidate("finish_goal", "complete verified rollout"),
                    Candidate("keep_going", "partial check"),
                    Candidate("bad_prune", "discarded branch"),
                ),
            }
        )
        executor = RecordingFinalExecutor()

        with tempfile.TemporaryDirectory() as tmp_dir:
            temp_repo = Path(tmp_dir)
            private_dir = temp_repo / ".private"
            private_dir.mkdir(parents=True, exist_ok=True)
            (temp_repo / "docs").mkdir(parents=True, exist_ok=True)
            env_map = {
                PRIVATE_DIR_ENV: str(private_dir),
                ROLLBACK_ENV_VAR: "1",
            }
            store = TrajectoryStore.from_config(
                cfg,
                temp_repo,
                env=env_map,
                schema_dir=SCHEMAS_DIR,
            )

            server = LocalSystemOneServer(evaluator=backend)
            server.start()
            try:
                transport = HttpSystemOneTransport(
                    base_url=server.base_url,
                    model="kev-4b",
                    timeout=1.5,
                    one_question_per_request=True,
                )
                adapter = System1Adapter.from_config(
                    transport,
                    cfg,
                    one_question_per_request=True,
                    schema_dir=SCHEMAS_DIR,
                )
                engine = DecisionEngine(
                    cfg,
                    policy_gen,
                    executor,
                    system1_adapter=adapter,
                    trajectory_store=store,
                    env=env_map,
                    schema_dir=SCHEMAS_DIR,
                    **_active_gate_kwargs(cfg),
                )
                result = engine.run(
                    "Execute end-to-end HTTP decision loop",
                    tree_id="tree-s11-1",
                )
            finally:
                server.stop()

            self.assertIsNotNone(result.trajectory_outcome)
            assert result.trajectory_outcome is not None
            assert result.trajectory_outcome.path is not None
            traj_doc = json.loads(
                Path(result.trajectory_outcome.path).read_text(encoding="utf-8")
            )
            schema_check.assert_valid(
                traj_doc,
                "trajectory.schema.json",
                schema_dir=SCHEMAS_DIR,
            )

            # Round 1: 1 Choice + 2*2 single-question Noul + 2 Score = 7 HTTP requests.
            # Round 2: 1 Choice + 2*2 single-question Noul + 1 Score (finish_goal skips Score) = 6 HTTP requests.
            # Total = 13 single-question HTTP requests.
            # AC-ASSERT: MCTS_S11_1 full 127.0.0.1 HTTP loop enforces single-question requests, skips Score on goal_reached, runs FinalExecutor, and persists valid .private trajectory
            self.assertEqual(result.stop_reason, STOP_GOAL_REACHED)
            self.assertTrue(result.viable)
            self.assertEqual(result.iterations, 2)
            self.assertEqual(
                result.golden_trajectory,
                ("root", "root:c_best", "root:c_best:finish_goal"),
            )
            self.assertEqual(executor.call_count, 1)
            self.assertIsNotNone(result.final_output)
            self.assertEqual(server.request_count, 13)
            self.assertTrue(all(q_len == 1 for q_len in server.question_counts))
            self.assertTrue(result.trajectory_outcome.saved)
            self.assertEqual(traj_doc["storage_mode"], "private")

    def test_MCTS_S11_2_http_timeout_degradation_and_zero_server_requests_after_rollback(
        self,
    ) -> None:
        _record_source(
            self,
            "MCTS_S11_2",
            "LocalSystemOneServer blocking delay verifies real monotonic timeout <= per_round_ms and pre_acquire_hook barrier verifies zero server HTTP requests after KEVH_L1_ENABLED=0 rollback",
        )
        # Part A: Server stalls Choice beyond per_round_ms; engine cuts off within per_round_ms and degrades safely.
        per_round_ms = 600
        cfg_timeout = _make_http_e2e_config(
            max_iterations=1,
            top_k=2,
            per_round_ms=per_round_ms,
            model_id="kev-4b",
        )
        release_stall = threading.Event()
        stall_server = LocalSystemOneServer(
            evaluator=FakeFastEvaluator(model="kev-4b")
        )
        stall_server.queue_delay(3.0, release_stall)
        stall_server.start()
        try:
            stall_transport = HttpSystemOneTransport(
                base_url=stall_server.base_url,
                model="kev-4b",
                timeout=1.5,
                one_question_per_request=True,
            )
            stall_engine = DecisionEngine(
                cfg_timeout,
                ScriptedPolicyGenerator(
                    by_node_id={
                        "root": (
                            Candidate("deg_a", "verify fallback safety"),
                            Candidate("deg_b", "secondary fallback path"),
                            Candidate("deg_c", "pruned fallback path"),
                        )
                    }
                ),
                RecordingFinalExecutor(),
                system1_client=stall_transport,
                schema_dir=SCHEMAS_DIR,
                **_active_gate_kwargs(cfg_timeout),
            )
            t0 = time.monotonic()
            stall_result = stall_engine.run(
                "verify fallback safety",
                tree_id="tree-s11-2a",
            )
            elapsed_ms = (time.monotonic() - t0) * 1000.0
        finally:
            release_stall.set()
            stall_server.stop()

        # Part B: Hold parallel Noul workers at pre_acquire_hook barrier after Stage 1 Choice HTTP request,
        # flip KEVH_L1_ENABLED="0", release barrier, and verify 0 new HTTP requests hit LocalSystemOneServer
        # across both the remainder of Round 1 and all of Round 2.
        cfg_rb = _make_http_e2e_config(
            max_iterations=2,
            top_k=2,
            per_round_ms=1500,
            model_id="kev-4b",
        )
        env_rb: Dict[str, str] = {ROLLBACK_ENV_VAR: "1"}
        arrive_barrier = threading.Barrier(2, timeout=2.0)
        release_barrier = threading.Barrier(2, timeout=2.0)
        rb_snapshot: Dict[str, int] = {}

        rb_server = LocalSystemOneServer(
            evaluator=FakeFastEvaluator(model="kev-4b")
        )
        rb_server.start()
        try:
            def _rollback_at_noul_fence(stage: str, target_id: str) -> None:
                del target_id
                if stage != "noul":
                    return
                leader = arrive_barrier.wait()
                if leader == 0:
                    rb_snapshot["requests_at_rollback"] = rb_server.request_count
                    env_rb[ROLLBACK_ENV_VAR] = "0"
                release_barrier.wait()

            rb_transport = HttpSystemOneTransport(
                base_url=rb_server.base_url,
                model="kev-4b",
                timeout=1.5,
                one_question_per_request=True,
            )
            rb_adapter = System1Adapter.from_config(
                rb_transport,
                cfg_rb,
                one_question_per_request=True,
                schema_dir=SCHEMAS_DIR,
            )
            rb_engine = DecisionEngine(
                cfg_rb,
                ScriptedPolicyGenerator(
                    default_candidates=(
                        Candidate("rb_step_1", "verify rollback isolation"),
                        Candidate("rb_step_2", "secondary rollback step"),
                        Candidate("rb_step_3", "third candidate"),
                    )
                ),
                RecordingFinalExecutor(),
                system1_adapter=rb_adapter,
                env=env_rb,
                pre_acquire_hook=_rollback_at_noul_fence,
                schema_dir=SCHEMAS_DIR,
                **_active_gate_kwargs(cfg_rb),
            )
            rb_result = rb_engine.run(
                "verify rollback isolation",
                tree_id="tree-s11-2b",
            )
            final_server_requests = rb_server.request_count
        finally:
            rb_server.stop()

        requests_before_rb = rb_snapshot.get("requests_at_rollback", -1)
        new_server_requests_after_rb = final_server_requests - requests_before_rb

        # AC-ASSERT: MCTS_S11_2 stalled HTTP request degrades within real monotonic per_round_ms and mid-round rollback yields zero new HTTP requests at LocalSystemOneServer
        self.assertLessEqual(elapsed_ms, float(per_round_ms))
        self.assertTrue(stall_result.viable)
        self.assertIsNotNone(stall_result.final_output)
        self.assertEqual(stall_server.request_count, 1)
        self.assertEqual(requests_before_rb, 1)
        self.assertEqual(new_server_requests_after_rb, 0)
        self.assertTrue(rb_result.rollback_triggered)
        self.assertEqual(rb_result.effective_mode, MODE_L2_ONLY)
        self.assertEqual(rb_result.system1_calls_after_rollback, 0)
        self.assertEqual(rb_result.iterations, 2)
        self.assertTrue(rb_result.viable)


if __name__ == "__main__":
    unittest.main()
