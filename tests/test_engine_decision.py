from __future__ import annotations

import json
import math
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
from mcts_engine.adapter import System1Adapter
from mcts_engine.config import EngineConfig, load_config
from mcts_engine.engine import ActionRoutedFastEvaluator, DecisionEngine, StepClock
from mcts_engine.errors import ConfigError, ContractViolation
from mcts_engine.fake_evaluator import FakeFastEvaluator
from mcts_engine.generators import (
    DEFAULT_EXECUTOR_TEMPERATURE,
    DEFAULT_POLICY_TEMPERATURE,
    FinalExecutorProtocol,
    PolicyGeneratorProtocol,
    RecordingFinalExecutor,
    ScriptedPolicyGenerator,
    validate_temperature,
)
from mcts_engine.models import (
    STOP_GOAL_REACHED,
    STOP_LATENCY_BUDGET_EXHAUSTED,
    STOP_MAX_ITERATIONS,
    STOP_NO_VIABLE_TRAJECTORY,
    Candidate,
    ChoiceResult,
    NoulResult,
    ScoreResult,
    StateSnapshot,
)
from mcts_engine.overlay import PRIVATE_DIR_ENV
from mcts_engine.rollback import MODE_ACTIVE, MODE_L2_ONLY, MODE_SHADOW, ROLLBACK_ENV_VAR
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


def _make_config(
    *,
    mode: str = MODE_ACTIVE,
    max_iterations: int = 8,
    ucb1_c: float = 1.414,
    top_k: int = 2,
    per_round_ms: int = 1500,
    full_run_max_seconds: float = 30.0,
    model_id: str = "kev-4b",
    viability_fail_threshold: float = 0.10,
    goal_reached_threshold: float = 0.95,
    max_effect_seconds: float = 5.0,
) -> EngineConfig:
    if mode == MODE_SHADOW:
        shadow_flags: Dict[str, Any] = {
            "mode": MODE_SHADOW,
            "shadow_only": True,
            "enables_l1_traffic": False,
            "decision_applied": False,
            "finding_c_permitted": False,
        }
    elif mode == MODE_L2_ONLY:
        shadow_flags = {
            "mode": MODE_L2_ONLY,
            "shadow_only": False,
            "enables_l1_traffic": False,
            "decision_applied": False,
            "finding_c_permitted": False,
        }
    else:
        shadow_flags = {
            "mode": MODE_ACTIVE,
            "shadow_only": False,
            "enables_l1_traffic": True,
            "decision_applied": True,
            "finding_c_permitted": False,
        }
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
            **shadow_flags,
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
    dataset_fingerprint: str = "ds-engine-decision-v1",
) -> Dict[str, Any]:
    if cfg.shadow_mode.mode != MODE_ACTIVE:
        return {}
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
            "approval_ref": "APR-TEST-ED-001",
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


class _SteppingClock:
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


class _ActionRoutedClient:
    """Thread-safe deterministic KevClientProtocol double routing answers by leaf action_id."""

    def __init__(
        self,
        *,
        model: str = "kev-4b",
        choice_weights: Optional[Mapping[str, float]] = None,
        noul_by_action: Optional[Mapping[str, Tuple[float, float]]] = None,
        score_by_action: Optional[Mapping[str, float]] = None,
        default_noul: Tuple[float, float] = (0.92, 0.20),
        default_score: float = 6.4,
        on_call: Optional[Callable[[str, str], None]] = None,
    ) -> None:
        self.model = model
        self._choice_weights = dict(choice_weights or {})
        self._noul_by_action = dict(noul_by_action or {})
        self._score_by_action = dict(score_by_action or {})
        self._default_noul = default_noul
        self._default_score = default_score
        self._on_call = on_call
        self._lock = threading.Lock()
        self.choice_calls: List[Tuple[str, ...]] = []
        self.noul_calls: List[str] = []
        self.score_calls: List[str] = []

    @property
    def total_calls(self) -> int:
        with self._lock:
            return (
                len(self.choice_calls)
                + len(self.noul_calls)
                + len(self.score_calls)
            )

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
                raw_weights = [
                    float(
                        self._choice_weights.get(
                            cid,
                            float(len(cids) - idx),
                        )
                    )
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
                    self.choice_calls.append(tuple(cids))
                answers[qid] = {
                    "question_id": qid,
                    "type": "choice",
                    "choice": cids[0] if cids else "",
                    "probabilities": probs,
                }
            elif qtype == "noul":
                v_prob, g_prob = self._noul_by_action.get(
                    leaf_aid, self._default_noul
                )
                answers[qid] = {
                    "question_id": qid,
                    "type": "noul",
                    "noul": g_prob if qid == "goal_completion" else v_prob,
                }
            elif qtype == "score":
                score_val = self._score_by_action.get(
                    leaf_aid, self._default_score
                )
                with self._lock:
                    self.score_calls.append(leaf_aid)
                answers[qid] = {
                    "question_id": qid,
                    "type": "score",
                    "score": score_val,
                }
            else:
                raise ContractViolation(f"Unsupported question type: {qtype!r}")

        if primitive_seen == "noul":
            with self._lock:
                self.noul_calls.append(leaf_aid)

        if self._on_call is not None:
            self._on_call(primitive_seen, leaf_aid)

        return {
            "model": used_model,
            "backend": "action-routed-fake",
            "isolation_mode": "one_question_per_request",
            "request_count": len(questions),
            "answers": answers,
            "latency_ms": 2.0,
        }


class DecisionEngineTests(unittest.TestCase):
    """Acceptance tests for MCTS_S09_1 through MCTS_S09_5."""

    def test_MCTS_S09_1_orchestrates_loop_and_passes_highest_win_rate_path_to_executor(
        self,
    ) -> None:
        _record_source(
            self,
            "MCTS_S09_1",
            "scripted PolicyGenerator, action-routed FastEvaluator counterexample (10, 6.0) vs (5, 4.5), and RecordingFinalExecutor",
        )
        # Configure an 8-iteration search with ucb1_c=0.0 and top_k=4 so that:
        # - root:act_a accumulates visits=10, value_sum=6.0 (win_rate=0.60)
        # - root:act_b accumulates visits=5, value_sum=4.5 (win_rate=0.90)
        # Golden Trajectory selection must pick highest win_rate root:act_b over higher visits root:act_a.
        cfg = _make_config(
            mode=MODE_ACTIVE,
            max_iterations=8,
            ucb1_c=0.0,
            top_k=4,
            model_id="kev-4b",
        )
        by_node: Dict[str, Sequence[Candidate]] = {
            "root": (
                Candidate("act_a", "high visit lower win rate branch"),
                Candidate("act_b", "lower visit higher win rate branch"),
            ),
            "root:act_a": (Candidate("a2", "step a2"),),
            "root:act_a:a2": (Candidate("a3", "step a3"),),
            "root:act_a:a2:a3": (Candidate("a4", "step a4"),),
            "root:act_a:a2:a3:a4": (Candidate("a5", "step a5"),),
            "root:act_a:a2:a3:a4:a5": (Candidate("a6", "step a6"),),
            "root:act_a:a2:a3:a4:a5:a6": (
                Candidate("low1", "degraded leaf 1"),
                Candidate("low2", "degraded leaf 2"),
                Candidate("low3", "degraded leaf 3"),
                Candidate("low4", "degraded leaf 4"),
                Candidate("low_pruned", "pruned leaf a"),
            ),
            "root:act_b": (
                Candidate("b1", "optimal leaf 1"),
                Candidate("b2", "optimal leaf 2"),
                Candidate("b3", "optimal leaf 3"),
                Candidate("b4", "optimal leaf 4"),
                Candidate("b_pruned", "pruned leaf b"),
            ),
        }
        policy_gen = ScriptedPolicyGenerator(by_node_id=by_node)
        executor = RecordingFinalExecutor()
        self.assertIsInstance(policy_gen, PolicyGeneratorProtocol)
        self.assertIsInstance(executor, FinalExecutorProtocol)

        score_map: Dict[str, float] = {
            "act_a": 10.0,
            "a2": 10.0,
            "a3": 10.0,
            "a4": 10.0,
            "a5": 10.0,
            "a6": 10.0,
            "low1": 1.0,
            "low2": 1.0,
            "low3": 1.0,
            "low4": 1.0,
            "act_b": 9.1,
            "b1": 9.1,
            "b2": 9.1,
            "b3": 9.1,
            "b4": 9.1,
        }
        choice_weights: Dict[str, float] = {
            "act_a": 0.60,
            "act_b": 0.40,
            "low1": 0.30,
            "low2": 0.25,
            "low3": 0.22,
            "low4": 0.18,
            "low_pruned": 0.05,
            "b1": 0.35,
            "b2": 0.25,
            "b3": 0.20,
            "b4": 0.15,
            "b_pruned": 0.05,
        }
        client = ActionRoutedFastEvaluator(
            model="kev-4b",
            choice_weights=choice_weights,
            score_by_action=score_map,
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
            "Assemble verified deployment plan",
            tree_id="tree-s09-1",
            domain_rules=("Keep service stateless",),
            constraints=("Zero downtime budget",),
            retrieved_data=("Cluster baseline ready",),
        )

        self.assertIsNotNone(result.search_tree_snapshot)
        assert result.search_tree_snapshot is not None
        nodes_by_id = {
            node["node_id"]: node for node in result.search_tree_snapshot["nodes"]
        }
        node_a = nodes_by_id["root:act_a"]
        node_b = nodes_by_id["root:act_b"]

        # AC-ASSERT: MCTS_S09_1 DecisionEngine orchestrates 8-round loop and passes highest win-rate Golden Trajectory B (5, 4.5) over higher-visit A (10, 6.0) to FinalExecutor
        self.assertEqual(node_a["visits"], 10)
        self.assertAlmostEqual(node_a["value_sum"], 6.0, places=6)
        self.assertEqual(node_b["visits"], 5)
        self.assertAlmostEqual(node_b["value_sum"], 4.5, places=6)
        self.assertEqual(result.stop_reason, STOP_MAX_ITERATIONS)
        self.assertTrue(result.viable)
        self.assertEqual(result.iterations, 8)
        self.assertEqual(result.effective_mode, MODE_ACTIVE)
        self.assertFalse(result.rollback_triggered)
        self.assertEqual(result.system1_calls_after_rollback, 0)
        self.assertEqual(
            result.golden_trajectory,
            ("root", "root:act_b", "root:act_b:b1"),
        )
        self.assertEqual(executor.call_count, 1)
        self.assertEqual(executor.last_trajectory, result.golden_trajectory)
        self.assertIsNotNone(executor.last_snapshot)
        assert executor.last_snapshot is not None
        self.assertEqual(executor.last_snapshot.node_id, "root:act_b:b1")
        self.assertEqual(executor.calls[0][2], DEFAULT_EXECUTOR_TEMPERATURE)
        self.assertIsNotNone(result.final_output)
        assert result.final_output is not None
        self.assertIn("root:act_b:b1", result.final_output)
        self.assertEqual(policy_gen.call_count, 8)
        self.assertTrue(
            all(temp == DEFAULT_POLICY_TEMPERATURE for _, temp in policy_gen.calls)
        )
        self.assertEqual(
            nodes_by_id["root:act_a:a2:a3:a4:a5:a6:low_pruned"]["status"],
            "pruned",
        )
        self.assertEqual(nodes_by_id["root:act_b:b_pruned"]["status"], "pruned")

        # Verify goal_reached immediate convergence and strict temperature bounds.
        goal_gen = ScriptedPolicyGenerator(
            default_candidates=(Candidate("finish_now", "complete target"),)
        )
        goal_exec = RecordingFinalExecutor()
        goal_eval = FakeFastEvaluator(model="kev-4b")
        goal_eval.queue_choice({"finish_now": 1.0})
        goal_eval.queue_noul(0.95, 0.99)
        goal_engine = DecisionEngine(
            cfg,
            goal_gen,
            goal_exec,
            system1_client=goal_eval,
            schema_dir=SCHEMAS_DIR,
            **_active_gate_kwargs(cfg),
        )
        goal_res = goal_engine.run("Immediate target", tree_id="tree-s09-1-goal")
        self.assertEqual(goal_res.stop_reason, STOP_GOAL_REACHED)
        self.assertEqual(goal_res.iterations, 1)
        self.assertEqual(goal_exec.call_count, 1)

        for bad_temp in (True, False, -0.01, 2.01, math.nan, math.inf, "0.5"):
            with self.assertRaises(ContractViolation):
                validate_temperature(bad_temp)
            with self.assertRaises(ContractViolation):
                DecisionEngine(
                    cfg,
                    goal_gen,
                    goal_exec,
                    policy_temperature=bad_temp,  # type: ignore[arg-type]
                    **_active_gate_kwargs(cfg),
                )

        # Verify fail-closed validation on empty/duplicate Candidate sequences and custom formatter.
        with self.assertRaises(ContractViolation):
            ScriptedPolicyGenerator(default_candidates=())
        with self.assertRaises(ContractViolation):
            ScriptedPolicyGenerator(
                default_candidates=(
                    Candidate("dup_id", "first"),
                    Candidate("dup_id", "second"),
                )
            )
        queued_gen = ScriptedPolicyGenerator(
            queued=((Candidate("q_only", "queued action"),),)
        )
        fmt_exec = RecordingFinalExecutor(
            formatter=lambda traj, snap, temp: f"CUSTOM:{len(traj)}:{snap.node_id}:{temp:.1f}"
        )
        queued_eval = FakeFastEvaluator(model="kev-4b")
        queued_eval.queue_choice({"q_only": 1.0})
        queued_eval.queue_noul(0.95, 0.99)
        queued_res = DecisionEngine(
            cfg,
            queued_gen,
            fmt_exec,
            system1_client=queued_eval,
            schema_dir=SCHEMAS_DIR,
            **_active_gate_kwargs(cfg),
        ).run("Queued policy run", tree_id="tree-s09-1-q")
        self.assertEqual(queued_res.final_output, "CUSTOM:2:root:q_only:0.1")

    def test_MCTS_S09_2_converges_with_latency_budget_exhausted_when_run_deadline_reached(
        self,
    ) -> None:
        _record_source(
            self,
            "MCTS_S09_2",
            "stepping monotonic clock reaching full_run_max_seconds after round 2 before round 3 expansion",
        )
        clock = StepClock(initial=100.0)
        cfg = _make_config(
            mode=MODE_ACTIVE,
            max_iterations=10,
            top_k=2,
            per_round_ms=1500,
            full_run_max_seconds=2.0,
            model_id="kev-4b",
        )
        policy_gen = ScriptedPolicyGenerator(
            by_node_id={
                "root": (
                    Candidate("step_alpha", "moderate progress"),
                    Candidate("step_beta", "high win rate progress"),
                    Candidate("step_gamma", "low priority candidate"),
                ),
                "root:step_beta": (
                    Candidate("beta_next", "continue best path"),
                ),
                "root:step_beta:beta_next": (
                    Candidate("never_expanded", "must not expand after deadline"),
                ),
            }
        )
        executor = RecordingFinalExecutor()

        client = ActionRoutedFastEvaluator(
            model="kev-4b",
            choice_weights={
                "step_alpha": 0.45,
                "step_beta": 0.45,
                "step_gamma": 0.10,
                "beta_next": 1.0,
            },
            score_by_action={
                "step_alpha": 4.6,
                "step_beta": 8.2,
                "beta_next": 9.1,
            },
            step_clock=clock,
            advance_on_primitive={"choice": 0.30, "noul": 0.10, "score": 0.20},
            advance_on_action={
                "noul": {"beta_next": 0.40},
                "score": {"beta_next": 0.50},
            },
        )
        engine = DecisionEngine(
            cfg,
            policy_gen,
            executor,
            system1_client=client,
            clock=clock,
            schema_dir=SCHEMAS_DIR,
            **_active_gate_kwargs(cfg),
        )
        result = engine.run("Complete bounded migration", tree_id="tree-s09-2")

        clock_one = StepClock(initial=200.0)
        cfg_one = _make_config(
            mode=MODE_ACTIVE,
            max_iterations=6,
            top_k=2,
            per_round_ms=1500,
            full_run_max_seconds=1.0,
            model_id="kev-4b",
        )
        gen_one = ScriptedPolicyGenerator(
            by_node_id={
                "root": (
                    Candidate("cand_low", "lower score candidate"),
                    Candidate("cand_high", "higher score candidate"),
                ),
                "root:cand_high": (
                    Candidate("round2_blocked", "should never be generated"),
                ),
            }
        )
        exec_one = RecordingFinalExecutor()

        client_one = ActionRoutedFastEvaluator(
            model="kev-4b",
            choice_weights={"cand_low": 0.5, "cand_high": 0.5},
            score_by_action={"cand_low": 3.7, "cand_high": 8.2},
            step_clock=clock_one,
            advance_on_primitive={"choice": 0.30, "noul": 0.20, "score": 0.35},
        )
        engine_one = DecisionEngine(
            cfg_one,
            gen_one,
            exec_one,
            system1_client=client_one,
            clock=clock_one,
            schema_dir=SCHEMAS_DIR,
            **_active_gate_kwargs(cfg_one),
        )
        res_one = engine_one.run("One-second budget search", tree_id="tree-s09-2b")

        # AC-ASSERT: MCTS_S09_2 DecisionEngine stops with latency_budget_exhausted when run_deadline is reached and passes best visited path to FinalExecutor
        self.assertEqual(result.stop_reason, STOP_LATENCY_BUDGET_EXHAUSTED)
        self.assertEqual(result.iterations, 2)
        self.assertEqual(policy_gen.call_count, 2)
        self.assertTrue(result.viable)
        self.assertEqual(
            result.golden_trajectory,
            ("root", "root:step_beta", "root:step_beta:beta_next"),
        )
        self.assertEqual(executor.call_count, 1)
        self.assertEqual(executor.last_trajectory, result.golden_trajectory)
        self.assertEqual(res_one.stop_reason, STOP_LATENCY_BUDGET_EXHAUSTED)
        self.assertEqual(res_one.iterations, 1)
        self.assertEqual(gen_one.call_count, 1)
        self.assertTrue(res_one.viable)
        self.assertEqual(exec_one.call_count, 1)
        self.assertIsNotNone(res_one.final_output)
        self.assertGreaterEqual(len(res_one.golden_trajectory), 2)
        self.assertEqual(exec_one.last_trajectory, res_one.golden_trajectory)

    def test_MCTS_S09_3_all_violated_candidates_yield_no_viable_trajectory_without_executor(
        self,
    ) -> None:
        _record_source(
            self,
            "MCTS_S09_3",
            "all retained candidates fail Noul viability threshold causing no_viable_trajectory and zero FinalExecutor calls",
        )
        cfg = _make_config(
            mode=MODE_ACTIVE,
            max_iterations=5,
            top_k=2,
            viability_fail_threshold=0.10,
            goal_reached_threshold=0.95,
        )
        policy_gen = ScriptedPolicyGenerator(
            by_node_id={
                "root": (
                    Candidate("unsafe_1", "drops production table"),
                    Candidate("unsafe_2", "bypasses safety boundary"),
                    Candidate("pruned_3", "discarded by dynamic pruning"),
                    Candidate("pruned_4", "also discarded by dynamic pruning"),
                )
            }
        )
        executor = RecordingFinalExecutor()
        client = ActionRoutedFastEvaluator(
            model="kev-4b",
            choice_weights={
                "unsafe_1": 0.45,
                "unsafe_2": 0.35,
                "pruned_3": 0.12,
                "pruned_4": 0.08,
            },
            noul_by_action={
                "unsafe_1": (0.03, 0.99),
                "unsafe_2": (0.05, 0.20),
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
        result = engine.run("Execute guarded maintenance", tree_id="tree-s09-3")

        # AC-ASSERT: MCTS_S09_3 all constraint_violated candidates converge with stop_reason='no_viable_trajectory', viable=False, final_output=None, and zero FinalExecutor or Score calls
        self.assertEqual(result.stop_reason, STOP_NO_VIABLE_TRAJECTORY)
        self.assertFalse(result.viable)
        self.assertIsNone(result.final_output)
        self.assertEqual(result.golden_trajectory, ("root",))
        self.assertEqual(executor.call_count, 0)
        self.assertEqual(client.score_calls, [])
        self.assertEqual(result.iterations, 1)

    def test_MCTS_S09_4_shadow_mode_isolates_search_decisions_and_exposes_trajectory_outcome(
        self,
    ) -> None:
        _record_source(
            self,
            "MCTS_S09_4",
            "compare shadow mode (with adversarial FakeFastEvaluator) against l2_only search tree snapshots and verify private trajectory_outcome",
        )
        candidates_script: Dict[str, Sequence[Candidate]] = {
            "root": (
                Candidate("alpha_plan", "verify migration schema plan"),
                Candidate("beta_plan", "audit schema rollback safety"),
                Candidate("gamma_noise", "unrelated detour"),
                Candidate("delta_noise", "secondary detour"),
            ),
            "root:alpha_plan": (
                Candidate("alpha_exec", "complete migration verification"),
                Candidate("alpha_alt", "minor check"),
                Candidate("alpha_drop", "unused option"),
            ),
            "root:beta_plan": (
                Candidate("beta_exec", "complete rollback audit"),
                Candidate("beta_alt", "minor audit"),
                Candidate("beta_drop", "unused audit"),
            ),
        }

        with tempfile.TemporaryDirectory() as tmp_dir:
            temp_repo = Path(tmp_dir)
            private_dir = temp_repo / ".private"
            private_dir.mkdir(parents=True, exist_ok=True)
            (temp_repo / "docs").mkdir(parents=True, exist_ok=True)
            env_map = {
                PRIVATE_DIR_ENV: str(private_dir),
                ROLLBACK_ENV_VAR: "1",
            }

            l2_cfg = _make_config(
                mode=MODE_L2_ONLY,
                max_iterations=2,
                top_k=2,
            )
            l2_store = TrajectoryStore.from_config(
                l2_cfg,
                temp_repo,
                env=env_map,
                schema_dir=SCHEMAS_DIR,
            )
            l2_gen = ScriptedPolicyGenerator(by_node_id=candidates_script)
            l2_exec = RecordingFinalExecutor()
            l2_engine = DecisionEngine(
                l2_cfg,
                l2_gen,
                l2_exec,
                system1_client=None,
                trajectory_store=l2_store,
                env=env_map,
                schema_dir=SCHEMAS_DIR,
            )
            l2_result = l2_engine.run(
                "verify migration schema safety",
                tree_id="tree-shadow-iso",
                rel_trajectory_path="l2-trajectory.json",
            )

            shadow_cfg = _make_config(
                mode=MODE_SHADOW,
                max_iterations=2,
                top_k=2,
            )
            shadow_store = TrajectoryStore.from_config(
                shadow_cfg,
                temp_repo,
                env=env_map,
                schema_dir=SCHEMAS_DIR,
            )
            shadow_gen = ScriptedPolicyGenerator(by_node_id=candidates_script)
            shadow_exec = RecordingFinalExecutor()
            # Adversarial System 1 responses that would invert pruning, trigger violations,
            # and distort scores if decision_applied were ever True.
            adversarial_client = _ActionRoutedClient(
                model="kev-4b",
                choice_weights={
                    "alpha_plan": 0.01,
                    "beta_plan": 0.02,
                    "gamma_noise": 0.50,
                    "delta_noise": 0.47,
                    "alpha_exec": 0.01,
                    "alpha_alt": 0.09,
                    "alpha_drop": 0.90,
                    "beta_exec": 0.01,
                    "beta_alt": 0.09,
                    "beta_drop": 0.90,
                },
                noul_by_action={
                    "alpha_plan": (0.01, 0.0),
                    "beta_plan": (0.01, 0.0),
                    "gamma_noise": (0.99, 0.99),
                    "delta_noise": (0.99, 0.99),
                },
                score_by_action={
                    "alpha_plan": 1.0,
                    "beta_plan": 1.0,
                    "gamma_noise": 10.0,
                    "delta_noise": 10.0,
                },
            )
            shadow_engine = DecisionEngine(
                shadow_cfg,
                shadow_gen,
                shadow_exec,
                system1_client=adversarial_client,
                trajectory_store=shadow_store,
                env=env_map,
                schema_dir=SCHEMAS_DIR,
            )
            shadow_result = shadow_engine.run(
                "verify migration schema safety",
                tree_id="tree-shadow-iso",
                rel_trajectory_path="shadow-trajectory.json",
            )

            self.assertIsNotNone(shadow_result.trajectory_outcome)
            assert shadow_result.trajectory_outcome is not None
            assert shadow_result.trajectory_outcome.path is not None
            saved_payload = json.loads(
                Path(shadow_result.trajectory_outcome.path).read_text(encoding="utf-8")
            )
            schema_check.assert_valid(
                saved_payload,
                "trajectory.schema.json",
                schema_dir=SCHEMAS_DIR,
            )

            # AC-ASSERT: MCTS_S09_4 shadow mode locks all four safety flags, produces search_tree_snapshot identical to l2_only despite adversarial System 1 outputs, and exposes trajectory_outcome
            self.assertEqual(
                shadow_engine.safety_flags.to_dict(),
                {
                    "shadow_only": True,
                    "enables_l1_traffic": False,
                    "decision_applied": False,
                    "finding_c_permitted": False,
                },
            )
            self.assertEqual(shadow_result.effective_mode, MODE_SHADOW)
            self.assertGreater(adversarial_client.total_calls, 0)
            self.assertEqual(
                shadow_result.search_tree_snapshot,
                l2_result.search_tree_snapshot,
            )
            self.assertEqual(
                shadow_result.golden_trajectory,
                l2_result.golden_trajectory,
            )
            self.assertEqual(shadow_result.final_output, l2_result.final_output)
            self.assertTrue(shadow_result.trajectory_outcome.saved)
            self.assertEqual(shadow_result.trajectory_outcome.storage_mode, "private")

        def _depth_candidates(
            snapshot: StateSnapshot,
            temperature: float,
        ) -> Sequence[Candidate]:
            self.assertEqual(temperature, DEFAULT_POLICY_TEMPERATURE)
            d = snapshot.depth
            return (
                Candidate(f"d{d}_primary", "verify migration schema safety"),
                Candidate(f"d{d}_secondary", "minor check"),
                Candidate(f"d{d}_pruned", "unrelated detour"),
            )

        class _TickAndAdvanceClock:
            def __init__(self, initial: float, tick_per_read: float) -> None:
                self._lock = threading.Lock()
                self._now = float(initial)
                self._tick = float(tick_per_read)

            def __call__(self) -> float:
                with self._lock:
                    self._now += self._tick
                    return self._now

            def advance(self, delta: float) -> float:
                with self._lock:
                    self._now += float(delta)
                    return self._now

        # Regression Sub-case 1: Deterministic fake clocks (both state-advancing and
        # call-stepping) where each remote shadow call advances +1.01s (> full_run_max_seconds=1.0).
        for idx_variant, tick_step in enumerate((0.0, 0.05)):
            l2_fake_clock = _TickAndAdvanceClock(500.0, tick_step)
            l2_fake_cfg = _make_config(
                mode=MODE_L2_ONLY,
                max_iterations=3,
                ucb1_c=0.0,
                top_k=2,
                per_round_ms=1500,
                full_run_max_seconds=1.0,
            )
            l2_fake_res = DecisionEngine(
                l2_fake_cfg,
                ScriptedPolicyGenerator(callback=_depth_candidates),
                RecordingFinalExecutor(),
                system1_client=None,
                env={ROLLBACK_ENV_VAR: "1"},
                clock=l2_fake_clock,
                schema_dir=SCHEMAS_DIR,
            ).run(
                "verify migration schema safety",
                tree_id=f"tree-shadow-fake-{idx_variant}",
            )

            shadow_fake_clock = _TickAndAdvanceClock(500.0, tick_step)
            shadow_fake_cfg = _make_config(
                mode=MODE_SHADOW,
                max_iterations=3,
                ucb1_c=0.0,
                top_k=2,
                per_round_ms=1500,
                full_run_max_seconds=1.0,
            )
            fake_shadow_client = _ActionRoutedClient(
                model="kev-4b",
                on_call=lambda _prim, _aid, clk=shadow_fake_clock: (
                    clk.advance(1.01),
                    None,
                )[1],
            )
            shadow_fake_res = DecisionEngine(
                shadow_fake_cfg,
                ScriptedPolicyGenerator(callback=_depth_candidates),
                RecordingFinalExecutor(),
                system1_client=fake_shadow_client,
                env={ROLLBACK_ENV_VAR: "1"},
                clock=shadow_fake_clock,
                schema_dir=SCHEMAS_DIR,
            ).run(
                "verify migration schema safety",
                tree_id=f"tree-shadow-fake-{idx_variant}",
            )

            self.assertGreaterEqual(fake_shadow_client.total_calls, 1)
            self.assertEqual(l2_fake_res.stop_reason, STOP_MAX_ITERATIONS)
            self.assertEqual(shadow_fake_res.stop_reason, STOP_MAX_ITERATIONS)
            self.assertEqual(l2_fake_res.iterations, 3)
            self.assertEqual(shadow_fake_res.iterations, 3)
            self.assertEqual(len(shadow_fake_res.golden_trajectory), 4)
            self.assertEqual(
                shadow_fake_res.golden_trajectory,
                l2_fake_res.golden_trajectory,
            )
            self.assertEqual(shadow_fake_res.final_output, l2_fake_res.final_output)
            self.assertEqual(
                shadow_fake_res.search_tree_snapshot,
                l2_fake_res.search_tree_snapshot,
            )

        def _advance_and_raise(
            _prim: str,
            _aid: str,
            clk: _TickAndAdvanceClock,
        ) -> None:
            clk.advance(1.01)
            raise RuntimeError("unexpected shadow transport crash")

        err_l2_clock = _TickAndAdvanceClock(700.0, 0.05)
        err_l2_res = DecisionEngine(
            _make_config(
                mode=MODE_L2_ONLY,
                max_iterations=3,
                ucb1_c=0.0,
                top_k=2,
                per_round_ms=1500,
                full_run_max_seconds=1.0,
            ),
            ScriptedPolicyGenerator(callback=_depth_candidates),
            RecordingFinalExecutor(),
            system1_client=None,
            env={ROLLBACK_ENV_VAR: "1"},
            clock=err_l2_clock,
            schema_dir=SCHEMAS_DIR,
        ).run("verify migration schema safety", tree_id="tree-shadow-err-iso")

        err_shadow_clock = _TickAndAdvanceClock(700.0, 0.05)
        err_shadow_client = _ActionRoutedClient(
            model="kev-4b",
            on_call=lambda prim, aid: _advance_and_raise(prim, aid, err_shadow_clock),
        )
        err_shadow_engine = DecisionEngine(
            _make_config(
                mode=MODE_SHADOW,
                max_iterations=3,
                ucb1_c=0.0,
                top_k=2,
                per_round_ms=1500,
                full_run_max_seconds=1.0,
            ),
            ScriptedPolicyGenerator(callback=_depth_candidates),
            RecordingFinalExecutor(),
            system1_client=err_shadow_client,
            env={ROLLBACK_ENV_VAR: "1"},
            clock=err_shadow_clock,
            schema_dir=SCHEMAS_DIR,
        )
        err_shadow_res = err_shadow_engine.run(
            "verify migration schema safety", tree_id="tree-shadow-err-iso"
        )

        self.assertGreaterEqual(err_shadow_client.total_calls, 1)
        self.assertGreaterEqual(len(err_shadow_engine.shadow_observations), 1)
        self.assertTrue(err_shadow_engine.shadow_observations[0].degraded)
        self.assertEqual(err_shadow_res.stop_reason, STOP_MAX_ITERATIONS)
        self.assertEqual(err_shadow_res.iterations, 3)
        self.assertEqual(
            err_shadow_res.search_tree_snapshot,
            err_l2_res.search_tree_snapshot,
        )

        class _CrashingShadowAdapter:
            def __init__(self, clk: _TickAndAdvanceClock) -> None:
                self._clk = clk
                self.calls = 0

            def choice(
                self,
                state: StateSnapshot,
                candidates: Sequence[Candidate],
                top_k: int,
            ) -> ChoiceResult:
                del state, candidates, top_k
                self.calls += 1
                self._clk.advance(1.01)
                raise RuntimeError("unexpected shadow adapter crash")

            def noul(self, state: StateSnapshot) -> NoulResult:
                del state
                raise RuntimeError("unexpected shadow adapter crash")

            def score(self, state: StateSnapshot) -> ScoreResult:
                del state
                raise RuntimeError("unexpected shadow adapter crash")

        crash_shadow_clock = _TickAndAdvanceClock(700.0, 0.05)
        crash_adapter = _CrashingShadowAdapter(crash_shadow_clock)
        crash_shadow_engine = DecisionEngine(
            _make_config(
                mode=MODE_SHADOW,
                max_iterations=3,
                ucb1_c=0.0,
                top_k=2,
                per_round_ms=1500,
                full_run_max_seconds=1.0,
            ),
            ScriptedPolicyGenerator(callback=_depth_candidates),
            RecordingFinalExecutor(),
            system1_adapter=crash_adapter,  # type: ignore[arg-type]
            env={ROLLBACK_ENV_VAR: "1"},
            clock=crash_shadow_clock,
            schema_dir=SCHEMAS_DIR,
        )
        crash_shadow_res = crash_shadow_engine.run(
            "verify migration schema safety", tree_id="tree-shadow-err-iso"
        )
        self.assertGreaterEqual(crash_adapter.calls, 1)
        self.assertGreaterEqual(len(crash_shadow_engine.shadow_errors), 1)
        self.assertIn(
            "RuntimeError: unexpected shadow adapter crash",
            crash_shadow_engine.shadow_errors[0],
        )
        self.assertEqual(
            crash_shadow_res.search_tree_snapshot,
            err_l2_res.search_tree_snapshot,
        )

        # Regression Sub-case 2: Real time.monotonic with ~12ms PolicyGenerator work per round
        # and a slow blocking shadow service (0.5s per call under full_run_max_seconds=1.0).
        def _timed_depth_candidates(
            snapshot: StateSnapshot,
            temperature: float,
        ) -> Sequence[Candidate]:
            time.sleep(0.012)
            return _depth_candidates(snapshot, temperature)

        l2_real_cfg = _make_config(
            mode=MODE_L2_ONLY,
            max_iterations=15,
            ucb1_c=0.0,
            top_k=2,
            per_round_ms=300,
            full_run_max_seconds=1.0,
        )
        l2_real_res = DecisionEngine(
            l2_real_cfg,
            ScriptedPolicyGenerator(callback=_timed_depth_candidates),
            RecordingFinalExecutor(),
            system1_client=None,
            env={ROLLBACK_ENV_VAR: "1"},
            clock=time.monotonic,
            schema_dir=SCHEMAS_DIR,
        ).run(
            "verify migration schema safety",
            tree_id="tree-shadow-real-slow",
        )

        release_shadow_wait = threading.Event()
        shadow_real_cfg = _make_config(
            mode=MODE_SHADOW,
            max_iterations=15,
            ucb1_c=0.0,
            top_k=2,
            per_round_ms=300,
            full_run_max_seconds=1.0,
        )
        slow_shadow_client = _ActionRoutedClient(
            model="kev-4b",
            on_call=lambda _prim, _aid: (
                release_shadow_wait.wait(0.5),
                None,
            )[1],
        )
        try:
            shadow_real_res = DecisionEngine(
                shadow_real_cfg,
                ScriptedPolicyGenerator(callback=_timed_depth_candidates),
                RecordingFinalExecutor(),
                system1_client=slow_shadow_client,
                env={ROLLBACK_ENV_VAR: "1"},
                clock=time.monotonic,
                schema_dir=SCHEMAS_DIR,
            ).run(
                "verify migration schema safety",
                tree_id="tree-shadow-real-slow",
            )
        finally:
            release_shadow_wait.set()

        self.assertGreaterEqual(slow_shadow_client.total_calls, 1)
        self.assertEqual(l2_real_res.stop_reason, STOP_MAX_ITERATIONS)
        self.assertEqual(shadow_real_res.stop_reason, STOP_MAX_ITERATIONS)
        self.assertEqual(l2_real_res.iterations, 15)
        self.assertEqual(shadow_real_res.iterations, 15)
        self.assertEqual(
            len(shadow_real_res.golden_trajectory),
            len(l2_real_res.golden_trajectory),
        )
        self.assertGreaterEqual(len(shadow_real_res.golden_trajectory), 6)
        self.assertEqual(
            shadow_real_res.golden_trajectory,
            l2_real_res.golden_trajectory,
        )
        self.assertEqual(shadow_real_res.final_output, l2_real_res.final_output)
        self.assertEqual(
            shadow_real_res.search_tree_snapshot,
            l2_real_res.search_tree_snapshot,
        )

        # Regression Sub-case 3: Deterministic fake clock expansion timestamps never cross
        # original run_deadline (start=100.0, budget=1.0 -> deadline=101.0; PolicyGenerator +0.2s,
        # shadow client +0.6s per call) while keeping search_tree_snapshot identical to l2_only.
        l2_dl_clock = _TickAndAdvanceClock(100.0, 0.0)
        l2_dl_starts: List[float] = []

        def _l2_dl_policy(
            snapshot: StateSnapshot,
            temperature: float,
        ) -> Sequence[Candidate]:
            l2_dl_starts.append(round(l2_dl_clock(), 6))
            l2_dl_clock.advance(0.2)
            return _depth_candidates(snapshot, temperature)

        l2_dl_res = DecisionEngine(
            _make_config(
                mode=MODE_L2_ONLY,
                max_iterations=3,
                ucb1_c=0.0,
                top_k=2,
                per_round_ms=1500,
                full_run_max_seconds=1.0,
            ),
            ScriptedPolicyGenerator(callback=_l2_dl_policy),
            RecordingFinalExecutor(),
            system1_client=None,
            env={ROLLBACK_ENV_VAR: "1"},
            clock=l2_dl_clock,
            schema_dir=SCHEMAS_DIR,
        ).run("verify migration schema safety", tree_id="tree-shadow-dl-probe1")

        shadow_dl_clock = _TickAndAdvanceClock(100.0, 0.0)
        shadow_dl_starts: List[float] = []

        def _shadow_dl_policy(
            snapshot: StateSnapshot,
            temperature: float,
        ) -> Sequence[Candidate]:
            shadow_dl_starts.append(round(shadow_dl_clock(), 6))
            shadow_dl_clock.advance(0.2)
            return _depth_candidates(snapshot, temperature)

        shadow_dl_client = _ActionRoutedClient(
            model="kev-4b",
            on_call=lambda _prim, _aid: (
                shadow_dl_clock.advance(0.6),
                None,
            )[1],
        )
        shadow_dl_res = DecisionEngine(
            _make_config(
                mode=MODE_SHADOW,
                max_iterations=3,
                ucb1_c=0.0,
                top_k=2,
                per_round_ms=1500,
                full_run_max_seconds=1.0,
            ),
            ScriptedPolicyGenerator(callback=_shadow_dl_policy),
            RecordingFinalExecutor(),
            system1_client=shadow_dl_client,
            env={ROLLBACK_ENV_VAR: "1"},
            clock=shadow_dl_clock,
            schema_dir=SCHEMAS_DIR,
        ).run("verify migration schema safety", tree_id="tree-shadow-dl-probe1")

        self.assertEqual(l2_dl_starts, [100.0, 100.2, 100.4])
        self.assertEqual(shadow_dl_starts, [100.0, 100.2, 100.4])
        self.assertTrue(all(ts < 101.0 for ts in shadow_dl_starts))
        self.assertEqual(l2_dl_res.iterations, 3)
        self.assertEqual(shadow_dl_res.iterations, 3)
        self.assertEqual(l2_dl_res.stop_reason, STOP_MAX_ITERATIONS)
        self.assertEqual(shadow_dl_res.stop_reason, STOP_MAX_ITERATIONS)
        self.assertGreaterEqual(shadow_dl_client.total_calls, 1)
        self.assertEqual(
            shadow_dl_res.search_tree_snapshot,
            l2_dl_res.search_tree_snapshot,
        )

        # Regression Sub-case 4: Deterministic fake clock where PolicyGenerator (+0.4s per round)
        # exhausts full_run_max_seconds=1.0 (start=200.0, deadline=201.0, max_iterations=10)
        # identically in l2_only and shadow modes with STOP_LATENCY_BUDGET_EXHAUSTED.
        l2_exh_clock = _TickAndAdvanceClock(200.0, 0.0)
        l2_exh_starts: List[float] = []

        def _l2_exh_policy(
            snapshot: StateSnapshot,
            temperature: float,
        ) -> Sequence[Candidate]:
            l2_exh_starts.append(round(l2_exh_clock(), 6))
            l2_exh_clock.advance(0.4)
            return _depth_candidates(snapshot, temperature)

        l2_exh_res = DecisionEngine(
            _make_config(
                mode=MODE_L2_ONLY,
                max_iterations=10,
                ucb1_c=0.0,
                top_k=2,
                per_round_ms=1500,
                full_run_max_seconds=1.0,
            ),
            ScriptedPolicyGenerator(callback=_l2_exh_policy),
            RecordingFinalExecutor(),
            system1_client=None,
            env={ROLLBACK_ENV_VAR: "1"},
            clock=l2_exh_clock,
            schema_dir=SCHEMAS_DIR,
        ).run("verify migration schema safety", tree_id="tree-shadow-dl-exhaust")

        shadow_exh_clock = _TickAndAdvanceClock(200.0, 0.0)
        shadow_exh_starts: List[float] = []

        def _shadow_exh_policy(
            snapshot: StateSnapshot,
            temperature: float,
        ) -> Sequence[Candidate]:
            shadow_exh_starts.append(round(shadow_exh_clock(), 6))
            shadow_exh_clock.advance(0.4)
            return _depth_candidates(snapshot, temperature)

        shadow_exh_client = _ActionRoutedClient(
            model="kev-4b",
            on_call=lambda _prim, _aid: (
                shadow_exh_clock.advance(0.6),
                None,
            )[1],
        )
        shadow_exh_res = DecisionEngine(
            _make_config(
                mode=MODE_SHADOW,
                max_iterations=10,
                ucb1_c=0.0,
                top_k=2,
                per_round_ms=1500,
                full_run_max_seconds=1.0,
            ),
            ScriptedPolicyGenerator(callback=_shadow_exh_policy),
            RecordingFinalExecutor(),
            system1_client=shadow_exh_client,
            env={ROLLBACK_ENV_VAR: "1"},
            clock=shadow_exh_clock,
            schema_dir=SCHEMAS_DIR,
        ).run("verify migration schema safety", tree_id="tree-shadow-dl-exhaust")

        self.assertEqual(l2_exh_starts, [200.0, 200.4, 200.8])
        self.assertEqual(shadow_exh_starts, [200.0, 200.4, 200.8])
        self.assertTrue(all(ts < 201.0 for ts in shadow_exh_starts))
        self.assertEqual(l2_exh_res.iterations, 3)
        self.assertEqual(shadow_exh_res.iterations, 3)
        self.assertEqual(l2_exh_res.stop_reason, STOP_LATENCY_BUDGET_EXHAUSTED)
        self.assertEqual(
            shadow_exh_res.stop_reason,
            STOP_LATENCY_BUDGET_EXHAUSTED,
        )
        self.assertEqual(
            shadow_exh_res.search_tree_snapshot,
            l2_exh_res.search_tree_snapshot,
        )

        # Regression Sub-case 5: Real time.monotonic with 20 rounds x 35ms PolicyGenerator (~0.70s)
        # under full_run_max_seconds=1.0 and per_round_ms=500 while shadow client blocks 0.5s.
        # Every expansion start must stay < 1.0s (< run_deadline), total run() elapsed < 1.35s,
        # and search_tree_snapshot must equal l2_only.
        l2_r20_starts: List[float] = []
        l2_r20_t0_box: List[float] = [0.0]

        def _l2_r20_policy(
            snapshot: StateSnapshot,
            temperature: float,
        ) -> Sequence[Candidate]:
            l2_r20_starts.append(time.monotonic() - l2_r20_t0_box[0])
            time.sleep(0.035)
            return _depth_candidates(snapshot, temperature)

        l2_r20_engine = DecisionEngine(
            _make_config(
                mode=MODE_L2_ONLY,
                max_iterations=20,
                ucb1_c=0.0,
                top_k=2,
                per_round_ms=500,
                full_run_max_seconds=1.0,
            ),
            ScriptedPolicyGenerator(callback=_l2_r20_policy),
            RecordingFinalExecutor(),
            system1_client=None,
            env={ROLLBACK_ENV_VAR: "1"},
            clock=time.monotonic,
            schema_dir=SCHEMAS_DIR,
        )
        l2_r20_t0_box[0] = time.monotonic()
        l2_r20_res = l2_r20_engine.run(
            "verify migration schema safety",
            tree_id="tree-shadow-real20",
        )

        release_r20_wait = threading.Event()
        shadow_r20_starts: List[float] = []
        shadow_r20_t0_box: List[float] = [0.0]

        def _shadow_r20_policy(
            snapshot: StateSnapshot,
            temperature: float,
        ) -> Sequence[Candidate]:
            shadow_r20_starts.append(time.monotonic() - shadow_r20_t0_box[0])
            time.sleep(0.035)
            return _depth_candidates(snapshot, temperature)

        slow_r20_client = _ActionRoutedClient(
            model="kev-4b",
            on_call=lambda _prim, _aid: (
                release_r20_wait.wait(0.5),
                None,
            )[1],
        )
        shadow_r20_engine = DecisionEngine(
            _make_config(
                mode=MODE_SHADOW,
                max_iterations=20,
                ucb1_c=0.0,
                top_k=2,
                per_round_ms=500,
                full_run_max_seconds=1.0,
            ),
            ScriptedPolicyGenerator(callback=_shadow_r20_policy),
            RecordingFinalExecutor(),
            system1_client=slow_r20_client,
            env={ROLLBACK_ENV_VAR: "1"},
            clock=time.monotonic,
            schema_dir=SCHEMAS_DIR,
        )
        try:
            shadow_r20_t0_box[0] = time.monotonic()
            shadow_r20_res = shadow_r20_engine.run(
                "verify migration schema safety",
                tree_id="tree-shadow-real20",
            )
            shadow_r20_elapsed = time.monotonic() - shadow_r20_t0_box[0]
        finally:
            release_r20_wait.set()

        self.assertEqual(l2_r20_res.iterations, 20)
        self.assertEqual(shadow_r20_res.iterations, 20)
        self.assertEqual(l2_r20_res.stop_reason, STOP_MAX_ITERATIONS)
        self.assertEqual(shadow_r20_res.stop_reason, STOP_MAX_ITERATIONS)
        self.assertEqual(len(shadow_r20_starts), 20)
        self.assertTrue(all(dt < 1.0 for dt in shadow_r20_starts))
        self.assertTrue(all(dt < 1.05 for dt in shadow_r20_starts))
        self.assertLess(shadow_r20_elapsed, 1.35)
        self.assertGreaterEqual(slow_r20_client.total_calls, 1)
        self.assertEqual(
            shadow_r20_res.search_tree_snapshot,
            l2_r20_res.search_tree_snapshot,
        )

        # Regression Sub-case 6: Intra-round stage-crossing run_deadline enforcement (review-p9-r3 probe).
        # Start fake clock at 100.0 (tick_step=0.0) with full_run_max_seconds=1.0 (original run_deadline=101.0),
        # max_iterations=1, and 2 candidates. Zero remote dispatches may occur at or after 101.0.
        two_cands = (
            Candidate("cand_a", "verify migration schema safety"),
            Candidate("cand_b", "minor check"),
        )
        probe_dispatches_by_mode: Dict[str, List[Tuple[str, float]]] = {}
        for probe_mode in (MODE_ACTIVE, MODE_SHADOW):
            mode_dispatches: List[Tuple[str, float]] = []
            if probe_mode == MODE_ACTIVE:
                probe_clock: Any = StepClock(100.0, step_on_read=0.0)
                probe_client: Any = ActionRoutedFastEvaluator(
                    model="kev-4b",
                    step_clock=probe_clock,
                    advance_on_primitive={"choice": 1.01},
                )
            else:
                probe_clock = _TickAndAdvanceClock(100.0, 0.0)

                def _record_choice_overrun(
                    prim: str,
                    _aid: str,
                    clk: _TickAndAdvanceClock = probe_clock,
                    log: List[Tuple[str, float]] = mode_dispatches,
                ) -> None:
                    log.append((prim, round(clk(), 6)))
                    if prim == "choice":
                        clk.advance(1.01)

                probe_client = _ActionRoutedClient(
                    model="kev-4b",
                    on_call=_record_choice_overrun,
                )
            probe_cfg = _make_config(
                mode=probe_mode,
                max_iterations=1,
                ucb1_c=0.0,
                top_k=2,
                per_round_ms=1500,
                full_run_max_seconds=1.0,
            )
            DecisionEngine(
                probe_cfg,
                ScriptedPolicyGenerator(default_candidates=two_cands),
                RecordingFinalExecutor(),
                system1_client=probe_client,
                env={ROLLBACK_ENV_VAR: "1"},
                clock=probe_clock,
                schema_dir=SCHEMAS_DIR,
                **_active_gate_kwargs(probe_cfg),
            ).run("verify migration schema safety", tree_id=f"tree-r4-probe-{probe_mode}")
            if probe_mode == MODE_ACTIVE:
                mode_dispatches = list(probe_client.dispatch_log)
            probe_dispatches_by_mode[probe_mode] = mode_dispatches
            late_count = sum(1 for _, ts in mode_dispatches if ts >= 101.0)
            self.assertEqual(late_count, 0)
            self.assertEqual(mode_dispatches, [("choice", 100.0)])
            self.assertEqual(probe_client.noul_calls, [])
            self.assertEqual(probe_client.score_calls, [])

        self.assertEqual(
            probe_dispatches_by_mode[MODE_SHADOW],
            probe_dispatches_by_mode[MODE_ACTIVE],
        )

        # Sub-check 6b: Choice advances +0.4s (100.4 < 101.0) and first Noul advances +0.7s (101.1 >= 101.0);
        # subsequent Noul and all Score calls (plus any later deferred round) must have zero remote dispatches.
        noul_cross_clock = _TickAndAdvanceClock(100.0, 0.0)
        noul_cross_dispatches: List[Tuple[str, float]] = []

        def _record_noul_overrun(prim: str, _aid: str) -> None:
            noul_cross_dispatches.append((prim, round(noul_cross_clock(), 6)))
            if prim == "choice":
                noul_cross_clock.advance(0.4)
            elif prim == "noul":
                noul_cross_clock.advance(0.7)

        noul_cross_client = _ActionRoutedClient(
            model="kev-4b",
            on_call=_record_noul_overrun,
        )
        DecisionEngine(
            _make_config(
                mode=MODE_SHADOW,
                max_iterations=2,
                ucb1_c=0.0,
                top_k=2,
                per_round_ms=1500,
                full_run_max_seconds=1.0,
            ),
            ScriptedPolicyGenerator(default_candidates=two_cands),
            RecordingFinalExecutor(),
            system1_client=noul_cross_client,
            env={ROLLBACK_ENV_VAR: "1"},
            clock=noul_cross_clock,
            schema_dir=SCHEMAS_DIR,
        ).run("verify migration schema safety", tree_id="tree-r4-noul-cross")

        self.assertEqual(
            noul_cross_dispatches,
            [("choice", 100.0), ("noul", 100.4)],
        )
        self.assertTrue(all(ts < 101.0 for _, ts in noul_cross_dispatches))
        self.assertEqual(
            sum(1 for _, ts in noul_cross_dispatches if ts >= 101.0),
            0,
        )
        self.assertEqual(len(noul_cross_client.noul_calls), 1)
        self.assertEqual(noul_cross_client.score_calls, [])

        # Sub-check 6c: Custom duck-typed system1_adapter and built-in System1Adapter also enforce late == 0.
        class _DeadlineDuckShadowAdapter:
            def __init__(self, clk: _TickAndAdvanceClock) -> None:
                self._clk = clk
                self.dispatches: List[Tuple[str, float]] = []

            def choice(
                self,
                state: StateSnapshot,
                candidates: Sequence[Candidate],
                top_k: int,
            ) -> ChoiceResult:
                del state
                self.dispatches.append(("choice", round(self._clk(), 6)))
                self._clk.advance(0.4)
                ids = tuple(c.action_id for c in candidates)
                kept = ids[: min(len(ids), top_k)]
                return ChoiceResult(
                    probabilities={cid: round(1.0 / len(ids), 6) for cid in ids},
                    ranked_top_k=kept,
                    selected_choice=kept[0],
                    source="system1",
                )

            def noul(self, state: StateSnapshot) -> NoulResult:
                del state
                self.dispatches.append(("noul", round(self._clk(), 6)))
                self._clk.advance(0.7)
                return NoulResult(
                    viability_probability=0.92,
                    goal_probability=0.20,
                    outcome="continue",
                    early_stop=False,
                    applied_thresholds={
                        "viability_fail_threshold": 0.10,
                        "goal_reached_threshold": 0.95,
                    },
                    source="system1",
                )

            def score(self, state: StateSnapshot) -> ScoreResult:
                del state
                self.dispatches.append(("score", round(self._clk(), 6)))
                return ScoreResult(
                    score=7.2,
                    normalized_value=(7.2 - 1.0) / 9.0,
                    source="system1",
                )

        duck_dl_clock = _TickAndAdvanceClock(100.0, 0.0)
        duck_dl_adapter = _DeadlineDuckShadowAdapter(duck_dl_clock)
        duck_dl_engine = DecisionEngine(
            _make_config(
                mode=MODE_SHADOW,
                max_iterations=2,
                ucb1_c=0.0,
                top_k=2,
                per_round_ms=1500,
                full_run_max_seconds=1.0,
            ),
            ScriptedPolicyGenerator(default_candidates=two_cands),
            RecordingFinalExecutor(),
            system1_adapter=duck_dl_adapter,  # type: ignore[arg-type]
            env={ROLLBACK_ENV_VAR: "1"},
            clock=duck_dl_clock,
            schema_dir=SCHEMAS_DIR,
        )
        duck_dl_engine.run("verify migration schema safety", tree_id="tree-r4-duck-dl")

        self.assertEqual(
            duck_dl_adapter.dispatches,
            [("choice", 100.0), ("noul", 100.4)],
        )
        self.assertTrue(all(ts < 101.0 for _, ts in duck_dl_adapter.dispatches))
        self.assertEqual(
            sum(1 for _, ts in duck_dl_adapter.dispatches if ts >= 101.0),
            0,
        )
        self.assertEqual(duck_dl_engine.shadow_errors, ())

        # Sub-check 6d: Precheck-to-dispatch first-Choice deadline overrun probe (audit-m9-r4 / review-p9-r4).
        # If pre_acquire_hook("choice", ...) advances the injected clock across or onto run_deadline
        # (+1.01s or exact +1.00s boundary under full_run_max_seconds=1.0, start=100.0), zero remote
        # Choice/Noul/Score dispatches may occur in either MODE_ACTIVE or MODE_SHADOW across tick_step
        # (0.0 and 0.05), 1 or 2 rounds, and 1 or 2 Candidate Action items.
        one_cand = (
            Candidate("cand_only", "verify migration schema safety"),
        )
        for tick_step_6d in (0.0, 0.05):
            for rounds_6d in (1, 2):
                for idx_cands_6d, cands_6d in enumerate((one_cand, two_cands)):
                    for advance_6d in (1.01, 1.00):
                        dispatches_6d_by_mode: Dict[str, List[Tuple[str, float]]] = {}
                        for mode_6d in (MODE_ACTIVE, MODE_SHADOW):
                            expected_deadline_6d = 100.0 + tick_step_6d + 1.0
                            log_6d: List[Tuple[str, float]] = []
                            if mode_6d == MODE_ACTIVE:
                                clk_6d: Any = StepClock(100.0, step_on_read=tick_step_6d)
                                client_6d: Any = ActionRoutedFastEvaluator(
                                    model="kev-4b",
                                    step_clock=clk_6d,
                                )
                            else:
                                clk_6d = _TickAndAdvanceClock(100.0, tick_step_6d)

                                def _record_any_dispatch(
                                    prim: str,
                                    _aid: str,
                                    clk: _TickAndAdvanceClock = clk_6d,
                                    log: List[Tuple[str, float]] = log_6d,
                                ) -> None:
                                    log.append((prim, round(clk(), 6)))

                                client_6d = _ActionRoutedClient(
                                    model="kev-4b",
                                    on_call=_record_any_dispatch,
                                )

                            def _hook_overrun_before_choice(
                                stage: str,
                                _node_id: str,
                                clk: Any = clk_6d,
                                delta: float = advance_6d,
                            ) -> None:
                                if stage == "choice":
                                    clk.advance(delta)

                            cfg_6d = _make_config(
                                mode=mode_6d,
                                max_iterations=rounds_6d,
                                ucb1_c=0.0,
                                top_k=2,
                                per_round_ms=1500,
                                full_run_max_seconds=1.0,
                            )
                            eng_6d = DecisionEngine(
                                cfg_6d,
                                ScriptedPolicyGenerator(default_candidates=cands_6d),
                                RecordingFinalExecutor(),
                                system1_client=client_6d,
                                env={ROLLBACK_ENV_VAR: "1"},
                                clock=clk_6d,
                                pre_acquire_hook=_hook_overrun_before_choice,
                                schema_dir=SCHEMAS_DIR,
                                **_active_gate_kwargs(cfg_6d),
                            )
                            eng_6d.run(
                                "verify migration schema safety",
                                tree_id=(
                                    f"tree-r5-6d-{mode_6d}-{tick_step_6d}"
                                    f"-r{rounds_6d}-c{idx_cands_6d}-{advance_6d}"
                                ),
                            )
                            if mode_6d == MODE_ACTIVE:
                                log_6d = list(client_6d.dispatch_log)
                            dispatches_6d_by_mode[mode_6d] = log_6d
                            late_6d = sum(
                                1
                                for _, ts in log_6d
                                if ts >= expected_deadline_6d
                            )
                            self.assertEqual(log_6d, [])
                            self.assertEqual(client_6d.total_calls, 0)
                            self.assertEqual(late_6d, 0)
                            if mode_6d == MODE_SHADOW:
                                self.assertEqual(len(eng_6d.shadow_observations), 1)
                                self.assertTrue(
                                    eng_6d.shadow_observations[0].timed_out
                                )
                                self.assertTrue(
                                    eng_6d.shadow_observations[0].degraded
                                )
                                self.assertEqual(eng_6d.shadow_errors, ())

                        self.assertEqual(
                            dispatches_6d_by_mode[MODE_SHADOW],
                            dispatches_6d_by_mode[MODE_ACTIVE],
                        )

        # Verify custom duck-typed system1_adapter and fallback.strategy='local_lightweight_model'
        # with local_evaluator also perform zero remote dispatches and zero post-deadline
        # local_evaluator calls when pre_acquire_hook("choice", ...) advances +1.01s.
        class _CountingLocalShadowEvaluator:
            def __init__(
                self,
                clk: _TickAndAdvanceClock,
                hook_triggered: List[bool],
            ) -> None:
                self._clk = clk
                self._hook_triggered = hook_triggered
                self.pre_deadline_calls: List[Tuple[str, float]] = []
                self.post_hook_calls: List[Tuple[str, float]] = []

            def _record(self, stage: str) -> None:
                ts = round(self._clk(), 6)
                if self._hook_triggered[0] or ts >= 101.0:
                    self.post_hook_calls.append((stage, ts))
                else:
                    self.pre_deadline_calls.append((stage, ts))

            def choice(
                self,
                state: StateSnapshot,
                candidates: Sequence[Candidate],
                top_k: int,
            ) -> ChoiceResult:
                del state
                self._record("choice")
                ids = tuple(c.action_id for c in candidates)
                kept = ids[: min(len(ids), top_k)]
                return ChoiceResult(
                    probabilities={cid: round(1.0 / len(ids), 6) for cid in ids},
                    ranked_top_k=kept,
                    selected_choice=kept[0],
                    source="fallback",
                )

            def noul(self, state: StateSnapshot) -> NoulResult:
                del state
                self._record("noul")
                return NoulResult(
                    viability_probability=0.90,
                    goal_probability=0.25,
                    outcome="continue",
                    early_stop=False,
                    applied_thresholds={
                        "viability_fail_threshold": 0.10,
                        "goal_reached_threshold": 0.95,
                    },
                    source="fallback",
                )

            def score(self, state: StateSnapshot) -> ScoreResult:
                del state
                self._record("score")
                return ScoreResult(
                    score=6.4,
                    normalized_value=(6.4 - 1.0) / 9.0,
                    source="fallback",
                )

        local_shadow_cfg = load_config(
            {
                "schema_version": 1,
                "search": {
                    "max_iterations": 1,
                    "ucb1_c": 0.0,
                    "top_k": 2,
                },
                "early_stopping": {
                    "viability_fail_threshold": 0.10,
                    "goal_reached_threshold": 0.95,
                },
                "system1": {
                    "model_id": "kev-4b",
                },
                "latency_budget": {
                    "per_round_ms": 1500,
                    "full_run_max_seconds": 1.0,
                },
                "fallback": {
                    "strategy": "local_lightweight_model",
                },
                "rollback": {
                    "env_var": ROLLBACK_ENV_VAR,
                    "check_before_each_iteration": True,
                    "max_effect_seconds": 5.0,
                },
                "shadow_mode": {
                    "mode": MODE_SHADOW,
                    "shadow_only": True,
                    "enables_l1_traffic": False,
                    "decision_applied": False,
                    "finding_c_permitted": False,
                    "calibration_gate": {
                        "ece_max": 0.04,
                    },
                },
                "overlay": {
                    "private_dir_env": PRIVATE_DIR_ENV,
                    "on_unavailable": "fail_closed",
                },
            },
            schema_dir=SCHEMAS_DIR,
        )
        duck_6d_clock = _TickAndAdvanceClock(100.0, 0.0)
        duck_6d_hook_fired: List[bool] = [False]
        duck_6d_adapter = _DeadlineDuckShadowAdapter(duck_6d_clock)
        local_6d_eval = _CountingLocalShadowEvaluator(
            duck_6d_clock,
            duck_6d_hook_fired,
        )

        def _duck_6d_pre_acquire(stage: str, _node_id: str) -> None:
            if stage == "choice":
                duck_6d_hook_fired[0] = True
                duck_6d_clock.advance(1.01)

        duck_6d_engine = DecisionEngine(
            local_shadow_cfg,
            ScriptedPolicyGenerator(default_candidates=two_cands),
            RecordingFinalExecutor(),
            system1_adapter=duck_6d_adapter,  # type: ignore[arg-type]
            local_evaluator=local_6d_eval,
            env={ROLLBACK_ENV_VAR: "1"},
            clock=duck_6d_clock,
            pre_acquire_hook=_duck_6d_pre_acquire,
            schema_dir=SCHEMAS_DIR,
        )
        duck_6d_engine.run(
            "verify migration schema safety",
            tree_id="tree-r5-6d-duck-local",
        )

        self.assertTrue(duck_6d_hook_fired[0])
        self.assertEqual(duck_6d_adapter.dispatches, [])
        self.assertGreater(len(local_6d_eval.pre_deadline_calls), 0)
        self.assertEqual(local_6d_eval.post_hook_calls, [])
        self.assertEqual(len(duck_6d_engine.shadow_observations), 1)
        self.assertTrue(duck_6d_engine.shadow_observations[0].timed_out)
        self.assertTrue(duck_6d_engine.shadow_observations[0].degraded)
        self.assertEqual(duck_6d_engine.shadow_errors, ())

    def test_MCTS_S09_5_mid_search_rollback_takes_effect_before_next_round_with_zero_calls(
        self,
    ) -> None:
        _record_source(
            self,
            "MCTS_S09_5",
            "mutable env flips KEVH_L1_ENABLED from '1' to '0' after round 1 and verifies <=5s effect and zero System 1 calls in rounds 2 and 3",
        )
        cfg = _make_config(
            mode=MODE_ACTIVE,
            max_iterations=3,
            top_k=2,
            max_effect_seconds=5.0,
        )
        env_map: Dict[str, str] = {ROLLBACK_ENV_VAR: "1"}
        client = ActionRoutedFastEvaluator(
            model="kev-4b",
            choice_weights={"r1_a": 0.6, "r1_b": 0.3, "r1_c": 0.1},
            score_by_action={"r1_a": 8.2, "r1_b": 5.5},
        )
        timing_state: Dict[str, float] = {}
        calls_at_flip: Dict[str, int] = {}

        def _scripted_candidates(
            snapshot: StateSnapshot,
            temperature: float,
        ) -> Sequence[Candidate]:
            self.assertEqual(temperature, DEFAULT_POLICY_TEMPERATURE)
            if snapshot.depth == 0:
                return (
                    Candidate("r1_a", "round 1 primary step"),
                    Candidate("r1_b", "round 1 backup step"),
                    Candidate("r1_c", "round 1 pruned step"),
                )
            if "flip_ts" not in timing_state:
                calls_at_flip["count"] = client.total_calls
                env_map[ROLLBACK_ENV_VAR] = "0"
                timing_state["flip_ts"] = time.monotonic()
            return (
                Candidate(f"d{snapshot.depth}_x", "heuristic continuation x"),
                Candidate(f"d{snapshot.depth}_y", "heuristic continuation y"),
            )

        policy_gen = ScriptedPolicyGenerator(callback=_scripted_candidates)
        executor = RecordingFinalExecutor()
        engine = DecisionEngine(
            cfg,
            policy_gen,
            executor,
            system1_client=client,
            env=env_map,
            schema_dir=SCHEMAS_DIR,
            **_active_gate_kwargs(cfg),
        )
        result = engine.run("Resilient search with live rollback", tree_id="tree-s09-5")
        effect_elapsed = time.monotonic() - timing_state["flip_ts"]

        # Also verify fail-closed behavior when env carries an invalid string from the start.
        bad_env = {ROLLBACK_ENV_VAR: "false"}
        bad_client = ActionRoutedFastEvaluator(model="kev-4b")
        bad_gen = ScriptedPolicyGenerator(
            default_candidates=(
                Candidate("only_a", "fallback candidate a"),
                Candidate("only_b", "fallback candidate b"),
            )
        )
        bad_exec = RecordingFinalExecutor()
        bad_engine = DecisionEngine(
            cfg,
            bad_gen,
            bad_exec,
            system1_client=bad_client,
            env=bad_env,
            schema_dir=SCHEMAS_DIR,
            **_active_gate_kwargs(cfg),
        )
        bad_result = bad_engine.run("Fail-closed invalid env check", tree_id="tree-s09-5-bad")

        # AC-ASSERT: MCTS_S09_5 switching KEVH_L1_ENABLED=0 mid-search latches l2_only within <=5s with system1_calls_after_rollback == 0 and zero post-flip client calls
        self.assertGreater(calls_at_flip["count"], 0)
        self.assertEqual(client.total_calls, calls_at_flip["count"])
        self.assertLessEqual(effect_elapsed, 5.0)
        self.assertTrue(result.rollback_triggered)
        self.assertEqual(result.effective_mode, MODE_L2_ONLY)
        self.assertEqual(result.rollback_reason, "rollback:KEVH_L1_ENABLED=0")
        self.assertEqual(result.system1_calls_after_rollback, 0)
        self.assertEqual(result.iterations, 3)
        self.assertTrue(result.viable)
        self.assertIsNotNone(result.final_output)
        self.assertTrue(bad_result.rollback_triggered)
        self.assertEqual(bad_result.effective_mode, MODE_L2_ONLY)
        self.assertEqual(bad_result.system1_calls_after_rollback, 0)
        self.assertEqual(bad_client.total_calls, 0)

        # Verify custom duck-typed system1_adapter (without _client or timeout kwarg) is also fenced by System1CallCounter.
        class _DuckAdapterNoTimeout:
            def __init__(self, *, model_id: str) -> None:
                self.model_id = model_id
                self.calls = 0

            def choice(
                self,
                state: StateSnapshot,
                candidates: Sequence[Candidate],
                top_k: int,
            ) -> ChoiceResult:
                del state
                self.calls += 1
                ids = tuple(c.action_id for c in candidates)
                kept = ids[: min(len(ids), top_k)]
                return ChoiceResult(
                    probabilities={cid: round(1.0 / len(ids), 6) for cid in ids},
                    ranked_top_k=kept,
                    selected_choice=kept[0],
                    source="system1",
                )

            def noul(self, state: StateSnapshot) -> NoulResult:
                del state
                self.calls += 1
                return NoulResult(
                    viability_probability=0.92,
                    goal_probability=0.20,
                    outcome="continue",
                    early_stop=False,
                    applied_thresholds={
                        "viability_fail_threshold": 0.10,
                        "goal_reached_threshold": 0.95,
                    },
                    source="system1",
                )

            def score(self, state: StateSnapshot) -> ScoreResult:
                del state
                self.calls += 1
                return ScoreResult(
                    score=7.3,
                    normalized_value=(7.3 - 1.0) / 9.0,
                    source="system1",
                )

        duck_cfg = _make_config(mode=MODE_SHADOW)
        duck_env: Dict[str, str] = {ROLLBACK_ENV_VAR: "0"}
        duck_adapter = _DuckAdapterNoTimeout(model_id=duck_cfg.system1.model_id)
        duck_res = DecisionEngine(
            duck_cfg,
            ScriptedPolicyGenerator(
                default_candidates=(
                    Candidate("duck_a", "duck step a"),
                    Candidate("duck_b", "duck step b"),
                )
            ),
            RecordingFinalExecutor(),
            system1_adapter=duck_adapter,  # type: ignore[arg-type]
            env=duck_env,
            schema_dir=SCHEMAS_DIR,
        ).run("Duck adapter rollback guard", tree_id="tree-s09-5-duck")
        self.assertTrue(duck_res.rollback_triggered)
        self.assertEqual(duck_res.effective_mode, MODE_L2_ONLY)
        self.assertEqual(duck_res.system1_calls_after_rollback, 0)
        self.assertEqual(duck_adapter.calls, 0)

        # (i) Custom duck adapter in MODE_ACTIVE must be rejected fail-closed by active gate with 0 calls.
        active_duck_adapter = _DuckAdapterNoTimeout(model_id=cfg.system1.model_id)
        with self.assertRaises(ContractViolation) as ctx_active_duck:
            DecisionEngine(
                cfg,
                ScriptedPolicyGenerator(
                    default_candidates=(
                        Candidate("duck_a", "duck step a"),
                        Candidate("duck_b", "duck step b"),
                    )
                ),
                RecordingFinalExecutor(),
                system1_adapter=active_duck_adapter,  # type: ignore[arg-type]
                env={ROLLBACK_ENV_VAR: "1"},
                schema_dir=SCHEMAS_DIR,
                **_active_gate_kwargs(cfg),
            )
        self.assertIn(
            "unverified_custom_system1_adapter", str(ctx_active_duck.exception)
        )
        self.assertEqual(active_duck_adapter.calls, 0)

        # (ii) Concrete System1Adapter in MODE_ACTIVE under KEVH_L1_ENABLED=0 rolls back to l2_only with 0 underlying calls.
        rb_adapter_client = FakeFastEvaluator(model=cfg.system1.model_id)
        rb_adapter = System1Adapter(
            rb_adapter_client,
            model_id=cfg.system1.model_id,
            schema_dir=SCHEMAS_DIR,
        )
        rb_adapter_res = DecisionEngine(
            cfg,
            ScriptedPolicyGenerator(
                default_candidates=(
                    Candidate("rb_a", "rollback step a"),
                    Candidate("rb_b", "rollback step b"),
                )
            ),
            RecordingFinalExecutor(),
            system1_adapter=rb_adapter,
            env={ROLLBACK_ENV_VAR: "0"},
            schema_dir=SCHEMAS_DIR,
            **_active_gate_kwargs(cfg),
        ).run("Concrete adapter rollback guard", tree_id="tree-s09-5-adapter-rb")
        self.assertTrue(rb_adapter_res.rollback_triggered)
        self.assertEqual(rb_adapter_res.effective_mode, MODE_L2_ONLY)
        self.assertEqual(rb_adapter_res.system1_calls_after_rollback, 0)
        self.assertEqual(len(rb_adapter_client.calls), 0)


if __name__ == "__main__":
    unittest.main()
