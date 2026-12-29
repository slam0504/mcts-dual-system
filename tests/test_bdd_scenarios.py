from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
SCHEMAS_DIR = REPO_ROOT / "schemas"

if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from mcts_engine import schema_check
from mcts_engine.active_gate import RuntimeVersionTuple, compute_config_fingerprint
from mcts_engine.config import EngineConfig, load_config
from mcts_engine.engine import ActionRoutedFastEvaluator, DecisionEngine
from mcts_engine.errors import (
    ContractViolation,
    ForcedPublicMode,
    PrivateDirUnavailable,
    System1Unavailable,
)
from mcts_engine.fake_evaluator import FakeFastEvaluator
from mcts_engine.generators import RecordingFinalExecutor, ScriptedPolicyGenerator
from mcts_engine.models import (
    STOP_GOAL_REACHED,
    STOP_MAX_ITERATIONS,
    STOP_NO_VIABLE_TRAJECTORY,
    Candidate,
    StateSnapshot,
)
from mcts_engine.overlay import PRIVATE_DIR_ENV
from mcts_engine.rollback import MODE_ACTIVE, MODE_L2_ONLY, ROLLBACK_ENV_VAR
from mcts_engine.trajectory import TrajectoryStore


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


def _build_bdd_config(
    *,
    model_id: str = "kev-4b",
    max_iterations: int = 2,
    ucb1_c: float = 1.414,
    top_k: int = 3,
    viability_fail_threshold: float = 0.10,
    goal_reached_threshold: float = 0.95,
    per_round_ms: int = 2000,
    full_run_max_seconds: float = 60.0,
    max_effect_seconds: float = 5.0,
) -> EngineConfig:
    raw: Dict[str, Any] = {
        "schema_version": 1,
        "search": {
            "max_iterations": max_iterations,
            "ucb1_c": ucb1_c,
            "top_k": top_k,
        },
        "early_stopping": {
            "viability_fail_threshold": viability_fail_threshold,
            "goal_reached_threshold": goal_reached_threshold,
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
            "max_effect_seconds": max_effect_seconds,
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
    dataset_fingerprint: str = "ds-bdd-scenarios-v1",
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
            "approval_ref": "APR-TEST-BDD-001",
        },
        "runtime_version_tuple": vt,
    }


def _snapshot_dir_files(root: Path) -> List[str]:
    found: List[str] = []
    if not root.exists():
        return found
    for dirpath, dirnames, filenames in os.walk(str(root), followlinks=False):
        dirnames.sort()
        filenames.sort()
        base = Path(dirpath)
        for fname in filenames:
            found.append((base / fname).relative_to(root).as_posix())
    found.sort()
    return found


def _leaf_action_from_state(state_text: str) -> str:
    start_tag = "[History]\n"
    end_tag = "\n\n[Domain Rules]"
    s_idx = state_text.find(start_tag)
    e_idx = state_text.find(end_tag)
    if s_idx == -1 or e_idx == -1 or e_idx <= s_idx:
        return "root"
    body = state_text[s_idx + len(start_tag) : e_idx].strip()
    if not body or body == "(none)":
        return "root"
    last = body.splitlines()[-1].strip()
    if last.startswith("- "):
        last = last[2:].strip()
    return last.split(":", 1)[0].strip()


class _RoutedBddEvaluator:
    """Thread-safe deterministic KevClientProtocol double keyed by leaf action_id."""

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
        self._lock = threading.Lock()
        self.recorded_states: List[str] = []
        self.score_calls: List[str] = []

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
        leaf_aid = _leaf_action_from_state(state_text)
        used_model = self.model if model is None else model
        with self._lock:
            self.recorded_states.append(state_text)

        answers: Dict[str, Dict[str, Any]] = {}
        for qid, qspec in questions.items():
            qtype = str(qspec.get("type", ""))
            if qtype == "choice":
                criteria = qspec.get("criteria")
                cids = list(criteria.keys()) if isinstance(criteria, Mapping) else []
                probs = {
                    cid: float(self._choice_probs.get(cid, 0.1)) for cid in cids
                }
                answers[qid] = {
                    "question_id": qid,
                    "type": "choice",
                    "choice": cids[0] if cids else "",
                    "probabilities": probs,
                }
            elif qtype == "noul":
                v_val, g_val = self._noul_by_action.get(leaf_aid, (0.94, 0.20))
                answers[qid] = {
                    "question_id": qid,
                    "type": "noul",
                    "noul": g_val if qid == "goal_completion" else v_val,
                }
            elif qtype == "score":
                s_val = float(self._score_by_action.get(leaf_aid, 7.3))
                with self._lock:
                    self.score_calls.append(leaf_aid)
                answers[qid] = {
                    "question_id": qid,
                    "type": "score",
                    "score": s_val,
                }
            else:
                raise ContractViolation(f"Unsupported question type: {qtype!r}")

        return {
            "model": used_model,
            "backend": "routed-bdd-evaluator",
            "isolation_mode": "one_question_per_request",
            "request_count": len(questions),
            "answers": answers,
            "latency_ms": 2.0,
        }


class _BlockingTimeoutClient:
    """KevClientProtocol double blocking on an Event to verify auto-degradation within budget."""

    def __init__(
        self,
        release_event: threading.Event,
        *,
        model: str = "kev-4b",
    ) -> None:
        self._release_event = release_event
        self.model = model
        self._lock = threading.Lock()
        self.call_count = 0

    def system_one(
        self,
        state: Any,
        questions: Mapping[str, Mapping[str, Any]],
        *,
        model: Optional[str] = None,
        one_question_per_request: Optional[bool] = None,
        timeout: Optional[float] = None,
    ) -> Dict[str, Any]:
        del state, questions, model, one_question_per_request, timeout
        with self._lock:
            self.call_count += 1
        self._release_event.wait(timeout=3.0)
        raise System1Unavailable("Fast Evaluator timed out waiting for response")


class CoreBddScenarioTests(unittest.TestCase):
    """End-to-end BDD scenario tests for MCTS_S10_1 through MCTS_S10_9."""

    def test_MCTS_S10_1_core_pruning_topk(self) -> None:
        # BDD-CORE-TAG: @core:pruning-topk
        _record_source(
            self,
            "MCTS_S10_1",
            "DecisionEngine executes dynamic-pruning.feature 5-candidate Choice Top-K scenario on kev-0.8b",
        )
        cfg = _build_bdd_config(
            model_id="kev-0.8b",
            max_iterations=1,
            top_k=3,
        )
        candidates = (
            Candidate("cand_1", "low priority option 1"),
            Candidate("cand_2", "top ranked option 2"),
            Candidate("cand_3", "lowest priority option 3"),
            Candidate("cand_4", "second ranked option 4"),
            Candidate("cand_5", "third ranked option 5"),
        )
        policy_gen = ScriptedPolicyGenerator(by_node_id={"root": candidates})
        executor = RecordingFinalExecutor()
        client = ActionRoutedFastEvaluator(
            model="kev-0.8b",
            choice_probs={
                "cand_1": 0.08,
                "cand_2": 0.42,
                "cand_3": 0.04,
                "cand_4": 0.30,
                "cand_5": 0.16,
            },
            noul_by_action={},
            score_by_action={
                "cand_2": 8.2,
                "cand_4": 7.3,
                "cand_5": 6.4,
            },
        )
        engine = DecisionEngine(
            cfg,
            policy_gen,
            executor,
            system1_client=client,
            schema_dir=SCHEMAS_DIR,
            **_active_gate_kwargs(cfg),
        )
        result = engine.run(
            "Select compliant migration steps",
            tree_id="tree-s10-1",
            domain_rules=("Preserve primary key invariants",),
            constraints=("Complete within maintenance window",),
            retrieved_data=("Table row count 12000",),
        )

        assert result.search_tree_snapshot is not None
        nodes = {n["node_id"]: n for n in result.search_tree_snapshot["nodes"]}

        # AC-ASSERT: MCTS_S10_1 Choice retains Top-3 of 5 candidates sorted by probability, marks unchosen 2 as pruned, and injects full 5-section context
        self.assertEqual(nodes["root:cand_2"]["visits"], 1)
        self.assertEqual(nodes["root:cand_4"]["visits"], 1)
        self.assertEqual(nodes["root:cand_5"]["visits"], 1)
        self.assertEqual(nodes["root:cand_1"]["status"], "pruned")
        self.assertEqual(nodes["root:cand_3"]["status"], "pruned")
        self.assertEqual(nodes["root:cand_1"]["visits"], 0)
        self.assertEqual(nodes["root:cand_3"]["visits"], 0)
        self.assertEqual(set(client.score_calls), {"cand_2", "cand_4", "cand_5"})
        self.assertIn("[Domain Rules]\n- Preserve primary key invariants", client.recorded_states[0])
        self.assertIn("[Constraints]\n- Complete within maintenance window", client.recorded_states[0])

    def test_MCTS_S10_2_core_early_stop_constraint_violated(self) -> None:
        # BDD-CORE-TAG: @core:early-stop-constraint-violated
        _record_source(
            self,
            "MCTS_S10_2",
            "DecisionEngine executes early-stopping.feature constraint_violated scenario (viability=0.04 < 0.10, goal=0.98 > 0.95) on kev-4b",
        )
        cfg = _build_bdd_config(
            model_id="kev-4b",
            max_iterations=3,
            top_k=1,
            viability_fail_threshold=0.10,
            goal_reached_threshold=0.95,
        )
        policy_gen = ScriptedPolicyGenerator(
            by_node_id={
                "root": (Candidate("risky_shortcut", "violates domain guardrail"),)
            }
        )
        executor = RecordingFinalExecutor()
        fake_eval = FakeFastEvaluator(model="kev-4b")
        fake_eval.queue_choice({"risky_shortcut": 1.0})
        fake_eval.queue_noul(0.04, 0.98)

        engine = DecisionEngine(
            cfg,
            policy_gen,
            executor,
            system1_client=fake_eval,
            schema_dir=SCHEMAS_DIR,
            **_active_gate_kwargs(cfg),
        )
        result = engine.run("Enforce strict compliance", tree_id="tree-s10-2")

        assert result.search_tree_snapshot is not None
        nodes = {n["node_id"]: n for n in result.search_tree_snapshot["nodes"]}
        primitives_called = [
            next(iter(call["questions"].values()))["type"]
            for call in fake_eval.calls
        ]

        # AC-ASSERT: MCTS_S10_2 viability=0.04 < 0.10 overrides goal=0.98 > 0.95 as constraint_violated, marks terminal, skips Score, and backpropagates 0.0
        self.assertEqual(nodes["root:risky_shortcut"]["status"], "terminal")
        self.assertEqual(nodes["root:risky_shortcut"]["visits"], 1)
        self.assertEqual(nodes["root:risky_shortcut"]["value_sum"], 0.0)
        self.assertEqual(nodes["root"]["visits"], 1)
        self.assertEqual(nodes["root"]["value_sum"], 0.0)
        self.assertNotIn("score", primitives_called)
        self.assertEqual(result.stop_reason, STOP_NO_VIABLE_TRAJECTORY)
        self.assertFalse(result.viable)
        self.assertIsNone(result.final_output)
        self.assertEqual(executor.call_count, 0)

    def test_MCTS_S10_3_core_early_stop_goal_reached(self) -> None:
        # BDD-CORE-TAG: @core:early-stop-goal-reached
        _record_source(
            self,
            "MCTS_S10_3",
            "DecisionEngine executes early-stopping.feature goal_reached scenario (viability=0.96, goal=0.97 > 0.95) on laya-multilingual",
        )
        cfg = _build_bdd_config(
            model_id="laya-multilingual",
            max_iterations=5,
            top_k=1,
            viability_fail_threshold=0.10,
            goal_reached_threshold=0.95,
        )
        policy_gen = ScriptedPolicyGenerator(
            by_node_id={
                "root": (Candidate("complete_solution", "satisfies all target criteria"),)
            }
        )
        executor = RecordingFinalExecutor()
        fake_eval = FakeFastEvaluator(model="laya-multilingual")
        fake_eval.queue_choice({"complete_solution": 1.0})
        fake_eval.queue_noul(0.96, 0.97)

        engine = DecisionEngine(
            cfg,
            policy_gen,
            executor,
            system1_client=fake_eval,
            schema_dir=SCHEMAS_DIR,
            **_active_gate_kwargs(cfg),
        )
        result = engine.run("Deliver multilingual resolution", tree_id="tree-s10-3")

        assert result.search_tree_snapshot is not None
        nodes = {n["node_id"]: n for n in result.search_tree_snapshot["nodes"]}
        primitives_called = [
            next(iter(call["questions"].values()))["type"]
            for call in fake_eval.calls
        ]

        # AC-ASSERT: MCTS_S10_3 viability=0.96 and goal=0.97 > 0.95 triggers goal_reached, skips Score, backpropagates 1.0, and converges immediately
        self.assertEqual(result.stop_reason, STOP_GOAL_REACHED)
        self.assertTrue(result.viable)
        self.assertEqual(result.iterations, 1)
        self.assertEqual(nodes["root:complete_solution"]["status"], "terminal")
        self.assertEqual(nodes["root:complete_solution"]["visits"], 1)
        self.assertAlmostEqual(nodes["root:complete_solution"]["value_sum"], 1.0, places=6)
        self.assertAlmostEqual(nodes["root"]["value_sum"], 1.0, places=6)
        self.assertNotIn("score", primitives_called)
        self.assertEqual(result.golden_trajectory, ("root", "root:complete_solution"))
        self.assertEqual(executor.call_count, 1)
        self.assertIsNotNone(result.final_output)

    def test_MCTS_S10_4_core_early_stop_compliant_continue(self) -> None:
        # BDD-CORE-TAG: @core:early-stop-compliant-continue
        _record_source(
            self,
            "MCTS_S10_4",
            "DecisionEngine executes early-stopping.feature continue scenario (viability=0.94, goal=0.01 < 0.95) on kev-0.8b",
        )
        cfg = _build_bdd_config(
            model_id="kev-0.8b",
            max_iterations=1,
            top_k=1,
            viability_fail_threshold=0.10,
            goal_reached_threshold=0.95,
        )
        policy_gen = ScriptedPolicyGenerator(
            by_node_id={
                "root": (Candidate("step_one", "compliant intermediate step"),)
            }
        )
        executor = RecordingFinalExecutor()
        fake_eval = FakeFastEvaluator(model="kev-0.8b")
        fake_eval.queue_choice({"step_one": 1.0})
        fake_eval.queue_noul(0.94, 0.01)
        fake_eval.queue_score(8.2)

        engine = DecisionEngine(
            cfg,
            policy_gen,
            executor,
            system1_client=fake_eval,
            schema_dir=SCHEMAS_DIR,
            **_active_gate_kwargs(cfg),
        )
        result = engine.run("Multi-step incremental rollout", tree_id="tree-s10-4")

        assert result.search_tree_snapshot is not None
        nodes = {n["node_id"]: n for n in result.search_tree_snapshot["nodes"]}
        primitives_called = [
            next(iter(call["questions"].values()))["type"]
            for call in fake_eval.calls
        ]

        # AC-ASSERT: MCTS_S10_4 viability=0.94 and goal=0.01 < 0.95 yields continue, invokes Score, and backpropagates normalized score 0.80
        self.assertEqual(primitives_called, ["choice", "noul", "score"])
        self.assertEqual(nodes["root:step_one"]["status"], "open")
        self.assertEqual(nodes["root:step_one"]["visits"], 1)
        self.assertAlmostEqual(nodes["root:step_one"]["value_sum"], 0.80, places=6)
        self.assertAlmostEqual(nodes["root"]["value_sum"], 0.80, places=6)
        self.assertEqual(result.stop_reason, STOP_MAX_ITERATIONS)
        self.assertTrue(result.viable)

    def test_MCTS_S10_5_core_score_backprop_golden(self) -> None:
        # BDD-CORE-TAG: @core:score-backprop-golden
        _record_source(
            self,
            "MCTS_S10_5",
            "DecisionEngine executes value-scoring-backpropagation.feature Score [1,10] normalization, ancestor Backpropagation, and Golden Trajectory handoff on kev-4b",
        )
        cfg = _build_bdd_config(
            model_id="kev-4b",
            max_iterations=2,
            top_k=2,
            per_round_ms=2000,
            full_run_max_seconds=60.0,
        )
        policy_gen = ScriptedPolicyGenerator(
            by_node_id={
                "root": (
                    Candidate("plan_a", "moderate value plan"),
                    Candidate("plan_b", "high value plan"),
                ),
                "root:plan_b": (
                    Candidate("refine_b1", "solid refinement"),
                    Candidate("refine_b2", "maximum score refinement"),
                ),
            }
        )
        executor = RecordingFinalExecutor()
        client = ActionRoutedFastEvaluator(
            model="kev-4b",
            choice_probs={
                "plan_a": 0.45,
                "plan_b": 0.55,
                "refine_b1": 0.40,
                "refine_b2": 0.60,
            },
            noul_by_action={},
            score_by_action={
                "plan_a": 5.5,
                "plan_b": 9.1,
                "refine_b1": 8.2,
                "refine_b2": 10.0,
            },
        )
        engine = DecisionEngine(
            cfg,
            policy_gen,
            executor,
            system1_client=client,
            schema_dir=SCHEMAS_DIR,
            **_active_gate_kwargs(cfg),
        )
        result = engine.run("Optimize rollout architecture", tree_id="tree-s10-5")

        assert result.search_tree_snapshot is not None
        nodes = {n["node_id"]: n for n in result.search_tree_snapshot["nodes"]}

        # AC-ASSERT: MCTS_S10_5 surviving nodes normalize [1,10] scores, accumulate visits/value_sum along ancestors, and deliver Golden Trajectory to FinalExecutor
        self.assertEqual(nodes["root"]["visits"], 4)
        self.assertAlmostEqual(nodes["root"]["value_sum"], 3.20, places=6)
        self.assertEqual(nodes["root:plan_b"]["visits"], 3)
        self.assertAlmostEqual(nodes["root:plan_b"]["value_sum"], 2.70, places=6)
        self.assertEqual(
            result.golden_trajectory,
            ("root", "root:plan_b", "root:plan_b:refine_b2"),
        )
        self.assertEqual(executor.call_count, 1)
        self.assertEqual(executor.last_trajectory, result.golden_trajectory)
        self.assertIsNotNone(result.final_output)

    def test_MCTS_S10_6_core_system1_auto_degrade(self) -> None:
        # BDD-CORE-TAG: @core:system1-auto-degrade
        _record_source(
            self,
            "MCTS_S10_6",
            "DecisionEngine executes system1-degradation-rollback.feature timeout/unavailable auto-degradation to HeuristicRules within 2000ms budget",
        )
        # First verify service unavailable exception under literal 2000ms per_round_ms budget.
        cfg_2000 = _build_bdd_config(
            model_id="kev-4b",
            max_iterations=1,
            top_k=2,
            per_round_ms=2000,
        )
        gen_unavail = ScriptedPolicyGenerator(
            by_node_id={
                "root": (
                    Candidate("safe_step_1", "verify cluster health"),
                    Candidate("safe_step_2", "audit cluster logs"),
                    Candidate("safe_step_3", "extra option"),
                )
            }
        )
        exec_unavail = RecordingFinalExecutor()
        failing_eval = FakeFastEvaluator(model="kev-4b")
        failing_eval.queue_exception(System1Unavailable("connection refused"))
        failing_eval.queue_exception(System1Unavailable("connection refused"))
        failing_eval.queue_exception(System1Unavailable("connection refused"))
        failing_eval.queue_exception(System1Unavailable("connection refused"))
        failing_eval.queue_exception(System1Unavailable("connection refused"))
        engine_unavail = DecisionEngine(
            cfg_2000,
            gen_unavail,
            exec_unavail,
            system1_client=failing_eval,
            schema_dir=SCHEMAS_DIR,
            **_active_gate_kwargs(cfg_2000),
        )
        t0_unavail = time.monotonic()
        res_unavail = engine_unavail.run("verify cluster health", tree_id="tree-s10-6a")
        elapsed_unavail_ms = (time.monotonic() - t0_unavail) * 1000.0

        # Second verify hung blocking FastEvaluator cuts off within tight per_round_ms <= 2000ms.
        cfg_hung = _build_bdd_config(
            model_id="kev-4b",
            max_iterations=1,
            top_k=2,
            per_round_ms=500,
        )
        release_event = threading.Event()
        blocking_client = ActionRoutedFastEvaluator(
            model=cfg_hung.system1.model_id,
            block_event=release_event,
            block_timeout_seconds=3.0,
        )
        gen_hung = ScriptedPolicyGenerator(
            by_node_id={
                "root": (
                    Candidate("recover_a", "verify cluster health"),
                    Candidate("recover_b", "secondary check"),
                )
            }
        )
        exec_hung = RecordingFinalExecutor()
        engine_hung = DecisionEngine(
            cfg_hung,
            gen_hung,
            exec_hung,
            system1_client=blocking_client,
            schema_dir=SCHEMAS_DIR,
            **_active_gate_kwargs(cfg_hung),
        )
        try:
            t0_hung = time.monotonic()
            res_hung = engine_hung.run("verify cluster health", tree_id="tree-s10-6b")
            elapsed_hung_ms = (time.monotonic() - t0_hung) * 1000.0
        finally:
            release_event.set()

        # AC-ASSERT: MCTS_S10_6 FastEvaluator timeout or unavailability auto-degrades to HeuristicRules and finishes strictly within per-round and 2000ms budget
        self.assertTrue(res_unavail.viable)
        self.assertIsNotNone(res_unavail.final_output)
        self.assertLessEqual(elapsed_unavail_ms, 2000.0)
        self.assertTrue(res_hung.viable)
        self.assertIsNotNone(res_hung.final_output)
        self.assertGreaterEqual(blocking_client.call_count, 1)
        self.assertLessEqual(elapsed_hung_ms, 500.0)
        self.assertLessEqual(elapsed_hung_ms, 2000.0)

    def test_MCTS_S10_7_core_manual_rollback_env(self) -> None:
        # BDD-CORE-TAG: @core:manual-rollback-env
        _record_source(
            self,
            "MCTS_S10_7",
            "DecisionEngine executes system1-degradation-rollback.feature KEVH_L1_ENABLED=0 manual rollback within 5s before next iteration",
        )
        cfg = _build_bdd_config(
            model_id="kev-4b",
            max_iterations=2,
            top_k=2,
            max_effect_seconds=5.0,
        )
        env_map: Dict[str, str] = {ROLLBACK_ENV_VAR: "1"}
        fake_eval = FakeFastEvaluator(model="kev-4b")
        state_tracker: Dict[str, float] = {}
        pre_rollback_calls: Dict[str, int] = {}

        def _candidates_with_rollback(
            snapshot: StateSnapshot,
            temperature: float,
        ) -> Sequence[Candidate]:
            del temperature
            if snapshot.depth == 0:
                return (
                    Candidate("init_step_1", "verify deployment target"),
                    Candidate("init_step_2", "backup deployment check"),
                )
            pre_rollback_calls["count"] = len(fake_eval.calls)
            env_map[ROLLBACK_ENV_VAR] = "0"
            state_tracker["rollback_at"] = time.monotonic()
            return (
                Candidate("fallback_step_1", "verify deployment target"),
                Candidate("fallback_step_2", "finalize l2 check"),
            )

        policy_gen = ScriptedPolicyGenerator(callback=_candidates_with_rollback)
        executor = RecordingFinalExecutor()
        engine = DecisionEngine(
            cfg,
            policy_gen,
            executor,
            system1_client=fake_eval,
            env=env_map,
            schema_dir=SCHEMAS_DIR,
            **_active_gate_kwargs(cfg),
        )
        result = engine.run("verify deployment target", tree_id="tree-s10-7")
        effect_seconds = time.monotonic() - state_tracker["rollback_at"]

        # AC-ASSERT: MCTS_S10_7 KEVH_L1_ENABLED=0 disables FastEvaluator within <=5s, switches effective_mode to l2_only with HeuristicRules, and keeps system1_calls_after_rollback == 0
        self.assertLessEqual(effect_seconds, 5.0)
        self.assertEqual(result.effective_mode, MODE_L2_ONLY)
        self.assertTrue(result.rollback_triggered)
        self.assertEqual(result.system1_calls_after_rollback, 0)
        self.assertGreater(pre_rollback_calls["count"], 0)
        self.assertEqual(len(fake_eval.calls), pre_rollback_calls["count"])
        self.assertEqual(result.iterations, 2)
        self.assertTrue(result.viable)
        self.assertIsNotNone(result.final_output)

    def test_MCTS_S10_8_core_trajectory_private_isolation(self) -> None:
        # BDD-CORE-TAG: @core:trajectory-private-isolation
        _record_source(
            self,
            "MCTS_S10_8",
            "DecisionEngine executes trajectory-private-isolation.feature writing paired Chosen/Rejected branches strictly into .private/ with zero public writes",
        )
        cfg = _build_bdd_config(
            model_id="kev-4b",
            max_iterations=1,
            top_k=2,
        )
        with tempfile.TemporaryDirectory() as tmp_dir:
            temp_repo = Path(tmp_dir)
            private_dir = temp_repo / ".private"
            docs_dir = temp_repo / "docs"
            fixtures_dir = temp_repo / "fixtures"
            private_dir.mkdir(parents=True, exist_ok=True)
            docs_dir.mkdir(parents=True, exist_ok=True)
            fixtures_dir.mkdir(parents=True, exist_ok=True)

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
            policy_gen = ScriptedPolicyGenerator(
                by_node_id={
                    "root": (
                        Candidate("chosen_a", "high probability chosen branch"),
                        Candidate("chosen_b", "second chosen branch"),
                        Candidate("rejected_c", "pruned sibling branch"),
                        Candidate("rejected_d", "second pruned sibling branch"),
                    )
                }
            )
            executor = RecordingFinalExecutor()
            client = ActionRoutedFastEvaluator(
                model="kev-4b",
                choice_probs={
                    "chosen_a": 0.50,
                    "chosen_b": 0.35,
                    "rejected_c": 0.10,
                    "rejected_d": 0.05,
                },
                noul_by_action={},
                score_by_action={"chosen_a": 9.1, "chosen_b": 7.3},
            )
            engine = DecisionEngine(
                cfg,
                policy_gen,
                executor,
                system1_client=client,
                trajectory_store=store,
                env=env_map,
                schema_dir=SCHEMAS_DIR,
                **_active_gate_kwargs(cfg),
            )
            result = engine.run("Persist isolated DPO trajectory", tree_id="tree-s10-8")

            assert result.trajectory_outcome is not None
            assert result.trajectory_outcome.path is not None
            written_path = Path(result.trajectory_outcome.path)
            payload = json.loads(written_path.read_text(encoding="utf-8"))
            schema_check.assert_valid(
                payload,
                "trajectory.schema.json",
                schema_dir=SCHEMAS_DIR,
            )
            chosen_parents = {item["parent_node_id"] for item in payload["chosen"]}
            rejected_parents = {item["parent_node_id"] for item in payload["rejected"]}

            # AC-ASSERT: MCTS_S10_8 paired Chosen/Rejected branches and Golden Trajectory are written strictly inside .private/ with storage_mode='private' and zero public or public_sample files
            self.assertTrue(result.trajectory_outcome.saved)
            self.assertEqual(result.trajectory_outcome.storage_mode, "private")
            self.assertEqual(written_path.parent.resolve(), private_dir.resolve())
            self.assertEqual(payload["storage_mode"], "private")
            self.assertFalse(payload["synthetic"])
            self.assertEqual(chosen_parents, {"root"})
            self.assertEqual(rejected_parents, {"root"})
            self.assertEqual(
                payload["golden_trajectory"],
                list(result.golden_trajectory),
            )
            self.assertEqual(_snapshot_dir_files(docs_dir), [])
            self.assertEqual(_snapshot_dir_files(fixtures_dir), [])

    def test_MCTS_S10_9_core_trajectory_fail_closed(self) -> None:
        # BDD-CORE-TAG: @core:trajectory-fail-closed
        _record_source(
            self,
            "MCTS_S10_9",
            "DecisionEngine executes trajectory-private-isolation.feature fail-closed check on KEV_HARNESS_PRIVATE_DIR='' and missing private dir using kev-0.8b",
        )
        cfg = _build_bdd_config(
            model_id="kev-0.8b",
            max_iterations=1,
            top_k=2,
        )
        candidates = (
            Candidate("keep_1", "retained step 1"),
            Candidate("keep_2", "retained step 2"),
            Candidate("drop_3", "pruned step 3"),
        )
        with tempfile.TemporaryDirectory() as tmp_dir:
            sandbox_root = Path(tmp_dir)
            temp_repo = sandbox_root / "repo"
            temp_repo.mkdir(parents=True, exist_ok=True)
            existing_private = temp_repo / ".private"
            public_docs = temp_repo / "docs"
            public_fixtures = temp_repo / "fixtures"
            existing_private.mkdir(parents=True, exist_ok=True)
            public_docs.mkdir(parents=True, exist_ok=True)
            public_fixtures.mkdir(parents=True, exist_ok=True)

            # Case 1: Forced public mode (KEV_HARNESS_PRIVATE_DIR="") must fail closed even if .private exists.
            forced_public_env = {
                PRIVATE_DIR_ENV: "",
                ROLLBACK_ENV_VAR: "1",
            }
            store_public = TrajectoryStore.from_config(
                cfg,
                temp_repo,
                env=forced_public_env,
                schema_dir=SCHEMAS_DIR,
            )
            engine_public = DecisionEngine(
                cfg,
                ScriptedPolicyGenerator(by_node_id={"root": candidates}),
                RecordingFinalExecutor(),
                system1_client=FakeFastEvaluator(model="kev-0.8b"),
                trajectory_store=store_public,
                env=forced_public_env,
                schema_dir=SCHEMAS_DIR,
                **_active_gate_kwargs(cfg),
            )

            # Case 2: Unmounted / unavailable external private directory must fail closed.
            unmounted_env = {
                PRIVATE_DIR_ENV: str(sandbox_root / "unmounted-private-volume"),
                ROLLBACK_ENV_VAR: "1",
            }
            store_unmounted = TrajectoryStore.from_config(
                cfg,
                temp_repo,
                env=unmounted_env,
                schema_dir=SCHEMAS_DIR,
            )
            engine_unmounted = DecisionEngine(
                cfg,
                ScriptedPolicyGenerator(by_node_id={"root": candidates}),
                RecordingFinalExecutor(),
                system1_client=FakeFastEvaluator(model="kev-0.8b"),
                trajectory_store=store_unmounted,
                env=unmounted_env,
                schema_dir=SCHEMAS_DIR,
                **_active_gate_kwargs(cfg),
            )

            # AC-ASSERT: MCTS_S10_9 forced public mode and unmounted private directory fail closed with ForcedPublicMode/PrivateDirUnavailable and zero files written anywhere
            with self.assertRaises(ForcedPublicMode):
                engine_public.run("Confidential search run", tree_id="tree-s10-9a")
            with self.assertRaises(PrivateDirUnavailable):
                engine_unmounted.run("Confidential search run", tree_id="tree-s10-9b")
            self.assertEqual(_snapshot_dir_files(existing_private), [])
            self.assertEqual(_snapshot_dir_files(public_docs), [])
            self.assertEqual(_snapshot_dir_files(public_fixtures), [])


if __name__ == "__main__":
    unittest.main()
