from __future__ import annotations

import json
import os
import sys
import threading
import unittest
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
SCHEMAS_DIR = REPO_ROOT / "schemas"
FIXTURES_DIR = REPO_ROOT / "fixtures"

if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from mcts_engine.adapter import System1Adapter
from mcts_engine.config import load_config
from mcts_engine.errors import ConfigError, ContractViolation, System1Unavailable
from mcts_engine.heuristics import (
    FALLBACK_HEURISTIC_RULES,
    FALLBACK_LOCAL_LIGHTWEIGHT,
    HeuristicRules,
    LocalEvaluatorProtocol,
    resolve_fallback_evaluator,
)
from mcts_engine.models import (
    Candidate,
    ChoiceResult,
    NoulResult,
    ScoreResult,
    StateSnapshot,
)
from mcts_engine.parallel import ParallelEvaluator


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


class _MixedBatchFailureClient:
    """Thread-safe fake KevClientProtocol injecting localized node failures in Noul or Score."""

    def __init__(
        self,
        *,
        model: str = "kev-4b",
        choice_probs: Mapping[str, float],
        noul_behaviors: Mapping[str, Any],
        score_behaviors: Mapping[str, Any],
    ) -> None:
        self.model = model
        self._choice_probs = dict(choice_probs)
        self._noul_behaviors = dict(noul_behaviors)
        self._score_behaviors = dict(score_behaviors)
        self._lock = threading.Lock()
        self.recorded_calls: List[Tuple[str, str]] = []

    def _match_action_id(self, state_text: str) -> str:
        for aid in list(self._noul_behaviors.keys()) + list(
            self._score_behaviors.keys()
        ):
            if f"[ACTION:{aid}]" in state_text:
                return aid
        raise AssertionError(f"Could not match action_id in state_text: {state_text!r}")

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
            with self._lock:
                self.recorded_calls.append(("choice", "root"))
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
                "latency_ms": 3.0,
            }

        if "viability" in questions and "goal_completion" in questions:
            aid = self._match_action_id(state_text)
            with self._lock:
                self.recorded_calls.append(("noul", aid))
            spec = self._noul_behaviors[aid]
            if isinstance(spec, BaseException):
                raise spec
            v_prob, g_prob = spec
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
                "latency_ms": 4.0,
            }

        if "score" in questions:
            aid = self._match_action_id(state_text)
            with self._lock:
                self.recorded_calls.append(("score", aid))
            spec = self._score_behaviors[aid]
            if isinstance(spec, BaseException):
                raise spec
            return {
                "model": used_model,
                "isolation_mode": "one_question_per_request",
                "request_count": 1,
                "answers": {
                    "score": {
                        "question_id": "score",
                        "type": "score",
                        "score": spec,
                    }
                },
                "latency_ms": 4.0,
            }

        raise AssertionError(f"Unexpected questions payload: {questions!r}")


class _StubLocalEvaluator:
    """Custom LocalEvaluatorProtocol test double verifying strategy='local_lightweight_model'."""

    def __init__(self, *, score_value: float = 9.1, fail_score: bool = False) -> None:
        self._score_value = score_value
        self._fail_score = fail_score
        self.calls: List[str] = []

    def choice(
        self,
        state: StateSnapshot,
        candidates: Sequence[Candidate],
        top_k: int,
    ) -> ChoiceResult:
        self.calls.append("choice")
        ordered = list(reversed(list(candidates)))
        keep = min(len(ordered), top_k)
        weight_total = float(len(ordered))
        probs = {c.action_id: 1.0 / weight_total for c in ordered}
        denom = float(len(ordered) * (len(ordered) + 1) // 2)
        probs = {
            c.action_id: float(len(ordered) - idx) / denom
            for idx, c in enumerate(ordered)
        }
        ranked = tuple(c.action_id for c in ordered[:keep])
        return ChoiceResult(
            probabilities=probs,
            ranked_top_k=ranked,
            selected_choice=ranked[0],
            source="custom_local_stub",
            latency_ms=0.5,
            request_id="local-choice",
        )

    def noul(self, state: StateSnapshot) -> NoulResult:
        self.calls.append("noul")
        return NoulResult(
            viability_probability=0.88,
            goal_probability=0.42,
            outcome="continue",
            early_stop=False,
            applied_thresholds={
                "viability_fail_threshold": 0.10,
                "goal_reached_threshold": 0.90,
            },
            source="custom_local_stub",
            latency_ms=0.5,
            request_id="local-noul",
        )

    def score(self, state: StateSnapshot) -> ScoreResult:
        self.calls.append("score")
        if self._fail_score:
            raise RuntimeError("simulated local lightweight model failure")
        norm = (self._score_value - 1.0) / 9.0
        return ScoreResult(
            score=self._score_value,
            normalized_value=norm,
            source="custom_local_stub",
            latency_ms=0.5,
            request_id="local-score",
        )


class FallbackRulesTests(unittest.TestCase):
    """Acceptance tests for MCTS_S06_5 and MCTS_S06_6."""

    def test_MCTS_S06_5_partial_node_failure_degrades_locally_without_aborting_batch(
        self,
    ) -> None:
        _record_source(
            self,
            "MCTS_S06_5",
            "Mixed batch client injecting single-node System1Unavailable and out-of-range Score 10.5 alongside healthy sibling nodes",
        )
        root_snapshot = StateSnapshot(
            goal="Maintain batch continuity when individual child nodes fail remotely",
            history=("step-0",),
        )
        candidates_score_mix = (
            Candidate("node_net_fail", "[ACTION:node_net_fail] Connection failure child"),
            Candidate("node_bad_score", "[ACTION:node_bad_score] Out-of-bounds score child"),
            Candidate("node_healthy", "[ACTION:node_healthy] Healthy remote child"),
        )
        client_score_mix = _MixedBatchFailureClient(
            model="kev-4b",
            choice_probs={
                "node_net_fail": 0.45,
                "node_bad_score": 0.35,
                "node_healthy": 0.20,
            },
            noul_behaviors={
                "node_net_fail": (0.91, 0.25),
                "node_bad_score": (0.93, 0.30),
                "node_healthy": (0.95, 0.35),
            },
            score_behaviors={
                "node_net_fail": OSError("connection reset by peer"),
                "node_bad_score": 10.5,
                "node_healthy": 8.2,
            },
        )
        adapter_score_mix = System1Adapter(
            client_score_mix, model_id="kev-4b", schema_dir=SCHEMAS_DIR
        )
        evaluator_score_mix = ParallelEvaluator(
            adapter_score_mix,
            per_round_ms=2000,
            full_run_max_seconds=60.0,
            max_workers=3,
        )
        round_score_mix = evaluator_score_mix.evaluate_round(
            root_snapshot, candidates_score_mix, top_k=3
        )

        candidates_noul_mix = (
            Candidate("node_noul_err", "[ACTION:node_noul_err] Noul connection failure"),
            Candidate("node_noul_ok", "[ACTION:node_noul_ok] Noul and Score healthy"),
        )
        client_noul_mix = _MixedBatchFailureClient(
            model="kev-4b",
            choice_probs={"node_noul_err": 0.60, "node_noul_ok": 0.40},
            noul_behaviors={
                "node_noul_err": System1Unavailable("noul endpoint unavailable"),
                "node_noul_ok": (0.92, 0.28),
            },
            score_behaviors={
                "node_noul_err": 7.9,
                "node_noul_ok": 8.5,
            },
        )
        adapter_noul_mix = System1Adapter(
            client_noul_mix, model_id="kev-4b", schema_dir=SCHEMAS_DIR
        )
        evaluator_noul_mix = ParallelEvaluator(
            adapter_noul_mix,
            per_round_ms=2000,
            full_run_max_seconds=60.0,
            max_workers=2,
        )
        round_noul_mix = evaluator_noul_mix.evaluate_round(
            root_snapshot, candidates_noul_mix, top_k=2
        )

        # AC-ASSERT: MCTS_S06_5 single-node network errors or ContractViolation out-of-range scores degrade only the failing node to fallback while healthy siblings keep system1 results
        self.assertFalse(round_score_mix.timed_out)
        self.assertTrue(round_score_mix.degraded)
        self.assertEqual(round_score_mix.choice_result.source, "system1")
        ev_net, ev_bad, ev_ok = round_score_mix.retained_evaluations

        self.assertEqual(ev_net.action_id, "node_net_fail")
        self.assertTrue(ev_net.degraded)
        self.assertEqual(ev_net.noul_result.source, "system1")
        assert ev_net.score_result is not None
        self.assertEqual(ev_net.score_result.source, "fallback")
        self.assertGreaterEqual(ev_net.score_result.score, 1.0)
        self.assertLessEqual(ev_net.score_result.score, 10.0)

        self.assertEqual(ev_bad.action_id, "node_bad_score")
        self.assertTrue(ev_bad.degraded)
        self.assertEqual(ev_bad.noul_result.source, "system1")
        assert ev_bad.score_result is not None
        self.assertEqual(ev_bad.score_result.source, "fallback")
        self.assertGreaterEqual(ev_bad.score_result.score, 1.0)
        self.assertLessEqual(ev_bad.score_result.score, 10.0)

        self.assertEqual(ev_ok.action_id, "node_healthy")
        self.assertFalse(ev_ok.degraded)
        self.assertEqual(ev_ok.noul_result.source, "system1")
        assert ev_ok.score_result is not None
        self.assertEqual(ev_ok.score_result.source, "system1")
        self.assertAlmostEqual(ev_ok.score_result.score, 8.2)
        self.assertAlmostEqual(ev_ok.normalized_value, (8.2 - 1.0) / 9.0)

        self.assertFalse(round_noul_mix.timed_out)
        self.assertTrue(round_noul_mix.degraded)
        ev_noul_err, ev_noul_ok = round_noul_mix.retained_evaluations
        self.assertTrue(ev_noul_err.degraded)
        self.assertEqual(ev_noul_err.noul_result.source, "fallback")
        assert ev_noul_err.score_result is not None
        self.assertEqual(ev_noul_err.score_result.source, "system1")
        self.assertAlmostEqual(ev_noul_err.score_result.score, 7.9)

        self.assertFalse(ev_noul_ok.degraded)
        self.assertEqual(ev_noul_ok.noul_result.source, "system1")
        assert ev_noul_ok.score_result is not None
        self.assertEqual(ev_noul_ok.score_result.source, "system1")
        self.assertAlmostEqual(ev_noul_ok.score_result.score, 8.5)

        sibling_cands = (
            Candidate("sib_a", "[ACTION:sib_a] Fast healthy sibling"),
            Candidate("sib_b", "[ACTION:sib_b] Hanging slow sibling"),
        )

        def _run_mixed_sibling_timeout(hang_stage: str) -> Any:
            hang_release = threading.Event()
            hang_threads: List[threading.Thread] = []
            hang_lock = threading.Lock()

            def _cleanup_hung_sibling() -> None:
                hang_release.set()
                for th in list(hang_threads):
                    th.join(timeout=2.0)

            self.addCleanup(_cleanup_hung_sibling)

            class _MixedTimeoutSiblingClient:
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
                                    "choice": "sib_a",
                                    "probabilities": {"sib_a": 0.60, "sib_b": 0.40},
                                }
                            },
                            "latency_ms": 1.0,
                        }
                    if "viability" in questions and "goal_completion" in questions:
                        if hang_stage == "noul" and "[ACTION:sib_b]" in state_text:
                            with hang_lock:
                                hang_threads.append(threading.current_thread())
                            hang_release.wait(timeout=0.35)
                            return {
                                "model": used_model,
                                "isolation_mode": "one_question_per_request",
                                "request_count": 2,
                                "answers": {
                                    "viability": {
                                        "question_id": "viability",
                                        "type": "noul",
                                        "noul": 0.91,
                                    },
                                    "goal_completion": {
                                        "question_id": "goal_completion",
                                        "type": "noul",
                                        "noul": 0.30,
                                    },
                                },
                                "latency_ms": 350.0,
                            }
                        if hang_stage == "noul" and "[ACTION:sib_a]" in state_text:
                            v_val, g_val = 0.95, 0.99
                        else:
                            v_val, g_val = 0.94, 0.25
                        return {
                            "model": used_model,
                            "isolation_mode": "one_question_per_request",
                            "request_count": 2,
                            "answers": {
                                "viability": {
                                    "question_id": "viability",
                                    "type": "noul",
                                    "noul": v_val,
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
                        if hang_stage == "score" and "[ACTION:sib_b]" in state_text:
                            with hang_lock:
                                hang_threads.append(threading.current_thread())
                            hang_release.wait(timeout=0.35)
                            sc_val = 8.8
                        else:
                            sc_val = 9.5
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
                            "latency_ms": 1.0,
                        }
                    raise AssertionError(f"Unexpected questions: {questions!r}")

            mix_adapter = System1Adapter(
                _MixedTimeoutSiblingClient(), model_id="kev-4b", schema_dir=SCHEMAS_DIR
            )
            mix_evaluator = ParallelEvaluator(
                mix_adapter,
                per_round_ms=200,
                full_run_max_seconds=60.0,
                max_workers=2,
            )
            return mix_evaluator.evaluate_round(
                root_snapshot, sibling_cands, top_k=2
            )

        round_hang_noul = _run_mixed_sibling_timeout("noul")
        self.assertTrue(round_hang_noul.timed_out)
        self.assertTrue(round_hang_noul.degraded)
        ev_hn_a, ev_hn_b = round_hang_noul.retained_evaluations
        self.assertEqual(ev_hn_a.action_id, "sib_a")
        self.assertEqual(ev_hn_a.noul_result.source, "system1")
        self.assertEqual(ev_hn_a.noul_result.outcome, "goal_reached")
        self.assertTrue(ev_hn_a.is_terminal)
        self.assertEqual(ev_hn_a.terminal_reason, "goal_reached")
        self.assertIsNone(ev_hn_a.score_result)
        self.assertAlmostEqual(ev_hn_a.normalized_value, 1.0)
        self.assertFalse(ev_hn_a.degraded)

        self.assertEqual(ev_hn_b.action_id, "sib_b")
        self.assertEqual(ev_hn_b.noul_result.source, "fallback")
        self.assertTrue(ev_hn_b.degraded)
        assert ev_hn_b.score_result is not None
        self.assertEqual(ev_hn_b.score_result.source, "fallback")

        round_hang_score = _run_mixed_sibling_timeout("score")
        self.assertTrue(round_hang_score.timed_out)
        self.assertTrue(round_hang_score.degraded)
        ev_hs_a, ev_hs_b = round_hang_score.retained_evaluations
        self.assertEqual(ev_hs_a.action_id, "sib_a")
        self.assertEqual(ev_hs_a.noul_result.source, "system1")
        self.assertFalse(ev_hs_a.degraded)
        assert ev_hs_a.score_result is not None
        self.assertEqual(ev_hs_a.score_result.source, "system1")
        self.assertAlmostEqual(ev_hs_a.score_result.score, 9.5)

        self.assertEqual(ev_hs_b.action_id, "sib_b")
        self.assertEqual(ev_hs_b.noul_result.source, "system1")
        self.assertTrue(ev_hs_b.degraded)
        assert ev_hs_b.score_result is not None
        self.assertEqual(ev_hs_b.score_result.source, "fallback")
        self.assertNotAlmostEqual(ev_hs_b.score_result.score, 9.5)
        self.assertNotAlmostEqual(ev_hs_b.score_result.score, 8.8)

    def test_MCTS_S06_6_deterministic_heuristics_and_injectable_local_evaluator(
        self,
    ) -> None:
        _record_source(
            self,
            "MCTS_S06_6",
            "HeuristicRules determinism across Choice/Noul/Score plus fallback.strategy switch to injected LocalEvaluatorProtocol",
        )
        cfg_heuristic = load_config(
            FIXTURES_DIR / "engine-config" / "valid-shadow.json",
            schema_dir=SCHEMAS_DIR,
        )
        self.assertEqual(cfg_heuristic.fallback.strategy, FALLBACK_HEURISTIC_RULES)
        rules = HeuristicRules.from_config(cfg_heuristic)
        self.assertIsInstance(rules, LocalEvaluatorProtocol)

        tie_snapshot = StateSnapshot(
            goal="validate deterministic tie breaking and scoring",
            history=("step-a",),
        )
        tie_candidates = (
            Candidate("z_act", "identical neutral description"),
            Candidate("a_act", "identical neutral description"),
            Candidate("m_act", "identical neutral description"),
        )
        choice_1 = rules.choice(tie_snapshot, tie_candidates, top_k=2)
        choice_2 = rules.choice(tie_snapshot, tie_candidates, top_k=2)

        goal_match_candidates = (
            Candidate("unrelated", "inspect peripheral log"),
            Candidate("matched", "validate deterministic scoring"),
        )
        choice_matched = rules.choice(tie_snapshot, goal_match_candidates, top_k=1)

        snap_continue = StateSnapshot(goal="reach target", history=("step-1",))
        snap_goal = StateSnapshot(
            goal="reach target", history=("step-1", "[GOAL_REACHED] finished")
        )
        snap_violated = StateSnapshot(
            goal="reach target", history=("step-1", "[VIOLATION] broke constraint")
        )
        snap_conflict = StateSnapshot(
            goal="reach target",
            history=("[GOAL_REACHED] finished", "[VIOLATION] broke constraint"),
        )

        noul_cont_1 = rules.noul(snap_continue)
        noul_cont_2 = rules.noul(snap_continue)
        noul_goal = rules.noul(snap_goal)
        noul_violated = rules.noul(snap_violated)
        noul_conflict = rules.noul(snap_conflict)

        score_1 = rules.score(tie_snapshot)
        score_2 = rules.score(tie_snapshot)

        cfg_local_dict = cfg_heuristic.to_dict()
        cfg_local_dict["fallback"]["strategy"] = FALLBACK_LOCAL_LIGHTWEIGHT
        cfg_local = load_config(cfg_local_dict, schema_dir=SCHEMAS_DIR)

        stub_local = _StubLocalEvaluator(score_value=9.1)
        self.assertIsInstance(stub_local, LocalEvaluatorProtocol)
        resolved_local = resolve_fallback_evaluator(
            cfg_local.fallback.strategy,
            local_evaluator=stub_local,
            heuristic_rules=rules,
        )
        local_eval_runner = ParallelEvaluator.from_config(
            None,
            cfg_local,
            local_evaluator=stub_local,
        )
        local_round = local_eval_runner.evaluate_round(
            snap_continue,
            (Candidate("first_c", "alpha"), Candidate("second_c", "beta")),
            top_k=1,
        )

        failing_local = _StubLocalEvaluator(score_value=9.1, fail_score=True)
        safe_wrapped = resolve_fallback_evaluator(
            FALLBACK_LOCAL_LIGHTWEIGHT,
            local_evaluator=failing_local,
            heuristic_rules=rules,
        )
        recovered_score = safe_wrapped.score(snap_continue)

        out_of_range_local = _StubLocalEvaluator(score_value=14.0)
        safe_bounds_wrapped = resolve_fallback_evaluator(
            FALLBACK_LOCAL_LIGHTWEIGHT,
            local_evaluator=out_of_range_local,
            heuristic_rules=rules,
        )
        recovered_bounds_score = safe_bounds_wrapped.score(snap_continue)

        # AC-ASSERT: MCTS_S06_6 HeuristicRules produces deterministic compliant fallback outputs and fallback.strategy switches cleanly to injected LocalEvaluatorProtocol
        self.assertEqual(choice_1, choice_2)
        self.assertEqual(choice_1.source, "fallback")
        self.assertEqual(choice_1.ranked_top_k, ("z_act", "a_act"))
        self.assertEqual(choice_1.selected_choice, "z_act")
        self.assertAlmostEqual(sum(choice_1.probabilities.values()), 1.0)
        self.assertEqual(choice_matched.selected_choice, "matched")

        self.assertEqual(noul_cont_1, noul_cont_2)
        self.assertEqual(noul_cont_1.outcome, "continue")
        self.assertFalse(noul_cont_1.early_stop)
        self.assertEqual(noul_cont_1.source, "fallback")
        self.assertEqual(noul_goal.outcome, "goal_reached")
        self.assertTrue(noul_goal.early_stop)
        self.assertEqual(noul_violated.outcome, "constraint_violated")
        self.assertTrue(noul_violated.early_stop)
        self.assertEqual(noul_conflict.outcome, "constraint_violated")
        self.assertTrue(noul_conflict.early_stop)

        self.assertEqual(score_1, score_2)
        self.assertEqual(score_1.source, "fallback")
        self.assertGreaterEqual(score_1.score, 1.0)
        self.assertLessEqual(score_1.score, 10.0)
        self.assertAlmostEqual(score_1.normalized_value, (score_1.score - 1.0) / 9.0)

        self.assertIsNotNone(resolved_local)
        self.assertEqual(stub_local.calls, ["choice", "noul", "score"])
        self.assertEqual(local_round.choice_result.source, "fallback")
        self.assertEqual(local_round.choice_result.selected_choice, "second_c")
        self.assertEqual(len(local_round.retained_evaluations), 1)
        self.assertEqual(
            local_round.retained_evaluations[0].noul_result.source, "fallback"
        )
        assert local_round.retained_evaluations[0].score_result is not None
        self.assertEqual(
            local_round.retained_evaluations[0].score_result.source, "fallback"
        )
        self.assertAlmostEqual(
            local_round.retained_evaluations[0].score_result.score, 9.1
        )

        self.assertEqual(recovered_score.source, "fallback")
        self.assertAlmostEqual(recovered_score.score, rules.score(snap_continue).score)
        self.assertEqual(recovered_bounds_score.source, "fallback")
        self.assertGreaterEqual(recovered_bounds_score.score, 1.0)
        self.assertLessEqual(recovered_bounds_score.score, 10.0)

        with self.assertRaises(ConfigError):
            resolve_fallback_evaluator(FALLBACK_LOCAL_LIGHTWEIGHT, local_evaluator=None)
        with self.assertRaises(ConfigError):
            resolve_fallback_evaluator("unsupported_strategy")
        with self.assertRaises(ContractViolation):
            HeuristicRules(viability_fail_threshold=0.01, goal_reached_threshold=0.90)

        # Exact hand-calculated numeric assertions across all HeuristicRules.score branches
        self.assertAlmostEqual(score_1.score, 6.0, places=6)
        self.assertAlmostEqual(score_1.normalized_value, 5.0 / 9.0, places=6)
        self.assertAlmostEqual(recovered_score.score, 6.0, places=6)
        self.assertAlmostEqual(recovered_score.normalized_value, 5.0 / 9.0, places=6)
        self.assertAlmostEqual(recovered_bounds_score.score, 6.0, places=6)
        self.assertAlmostEqual(
            recovered_bounds_score.normalized_value, 5.0 / 9.0, places=6
        )

        exact_score_cases: Tuple[Tuple[StateSnapshot, float, float], ...] = (
            (
                StateSnapshot(goal="alpha beta", history=()),
                5.5,
                0.5,
            ),
            (
                StateSnapshot(goal="alpha beta", history=("step1",)),
                6.0,
                5.0 / 9.0,
            ),
            (
                StateSnapshot(goal="alpha beta", history=("alpha", "gamma")),
                7.5,
                6.5 / 9.0,
            ),
            (
                StateSnapshot(
                    goal="alpha beta",
                    history=("alpha", "beta", "gamma", "delta"),
                ),
                9.5,
                8.5 / 9.0,
            ),
            (
                StateSnapshot(
                    goal="alpha beta",
                    history=("alpha", "beta", "gamma", "delta", "epsilon"),
                ),
                9.5,
                8.5 / 9.0,
            ),
            (snap_violated, 1.0, 0.0),
            (snap_conflict, 1.0, 0.0),
            (snap_goal, 10.0, 1.0),
        )
        for snap_case, expected_sc, expected_nv in exact_score_cases:
            with self.subTest(history=snap_case.history, expected_sc=expected_sc):
                res_exact = rules.score(snap_case)
                self.assertEqual(res_exact.source, "fallback")
                self.assertAlmostEqual(res_exact.score, expected_sc, places=6)
                self.assertAlmostEqual(
                    res_exact.normalized_value, expected_nv, places=6
                )

        overlap_snap = StateSnapshot(goal="alpha beta", history=("alpha", "gamma"))
        recovered_overlap = safe_wrapped.score(overlap_snap)
        self.assertAlmostEqual(recovered_overlap.score, 7.5, places=6)
        self.assertAlmostEqual(recovered_overlap.normalized_value, 6.5 / 9.0, places=6)

        # Contradictory Noul local evaluator (viability<=threshold yet claiming goal_reached)
        class _ConflictNoulLocalEvaluator(_StubLocalEvaluator):
            def noul(self, state: StateSnapshot) -> NoulResult:
                base_noul = super().noul(state)
                return NoulResult(
                    viability_probability=0.01,
                    goal_probability=0.99,
                    outcome="goal_reached",
                    early_stop=True,
                    applied_thresholds=dict(base_noul.applied_thresholds),
                    source=base_noul.source,
                    latency_ms=base_noul.latency_ms,
                    request_id=base_noul.request_id,
                )

        conflict_runner = ParallelEvaluator.from_config(
            None,
            cfg_local,
            local_evaluator=_ConflictNoulLocalEvaluator(),
        )
        conflict_neutral_round = conflict_runner.evaluate_round(
            snap_continue,
            (Candidate("neutral_c", "safe incremental step"),),
            top_k=1,
        )
        ev_conf_neutral = conflict_neutral_round.retained_evaluations[0]
        self.assertNotEqual(ev_conf_neutral.terminal_reason, "goal_reached")
        self.assertFalse(ev_conf_neutral.is_terminal)
        self.assertEqual(ev_conf_neutral.noul_result.outcome, "continue")
        self.assertEqual(ev_conf_neutral.noul_result.request_id, "fallback-noul")
        self.assertLess(ev_conf_neutral.normalized_value, 1.0)

        conflict_viol_round = conflict_runner.evaluate_round(
            snap_continue,
            (Candidate("viol_c", "[VIOLATION] unsafe policy step"),),
            top_k=1,
        )
        ev_conf_viol = conflict_viol_round.retained_evaluations[0]
        self.assertTrue(ev_conf_viol.is_terminal)
        self.assertEqual(ev_conf_viol.terminal_reason, "constraint_violated")
        self.assertEqual(ev_conf_viol.noul_result.outcome, "constraint_violated")
        self.assertAlmostEqual(ev_conf_viol.normalized_value, 0.0, places=6)

        # Threshold-bypassing Noul local evaluator (lowering viability threshold below config)
        class _BypassThresholdNoulEvaluator(_StubLocalEvaluator):
            def noul(self, state: StateSnapshot) -> NoulResult:
                return NoulResult(
                    viability_probability=0.08,
                    goal_probability=0.96,
                    outcome="goal_reached",
                    early_stop=True,
                    applied_thresholds={
                        "viability_fail_threshold": 0.05,
                        "goal_reached_threshold": 0.95,
                    },
                    source="custom_local_stub",
                    latency_ms=0.5,
                    request_id="bypass-noul",
                )

        bypass_runner = ParallelEvaluator.from_config(
            None,
            cfg_local,
            local_evaluator=_BypassThresholdNoulEvaluator(),
        )
        bypass_round = bypass_runner.evaluate_round(
            snap_continue,
            (Candidate("byp_c", "safe step"),),
            top_k=1,
        )
        self.assertNotEqual(
            bypass_round.retained_evaluations[0].terminal_reason, "goal_reached"
        )
        self.assertEqual(
            bypass_round.retained_evaluations[0].noul_result.request_id,
            "fallback-noul",
        )

        # Inverted-probability Choice local evaluator rejected and degraded to HeuristicRules
        class _InvertedChoiceLocalEvaluator(_StubLocalEvaluator):
            def choice(
                self,
                state: StateSnapshot,
                candidates: Sequence[Candidate],
                top_k: int,
            ) -> ChoiceResult:
                c0, c1 = candidates[0].action_id, candidates[1].action_id
                ranked = (c1,) if top_k == 1 else (c1, c0)
                return ChoiceResult(
                    probabilities={c0: 0.85, c1: 0.15},
                    ranked_top_k=ranked,
                    selected_choice=c1,
                    source="custom_local_stub",
                    latency_ms=0.5,
                    request_id="inverted-local-choice",
                )

        inv_choice_wrapped = resolve_fallback_evaluator(
            FALLBACK_LOCAL_LIGHTWEIGHT,
            local_evaluator=_InvertedChoiceLocalEvaluator(),
            heuristic_rules=rules,
        )
        inv_cands = (
            Candidate("high_prob", "reach target"),
            Candidate("low_prob", "unrelated note"),
        )
        inv_res_k1 = inv_choice_wrapped.choice(snap_continue, inv_cands, top_k=1)
        self.assertEqual(inv_res_k1.request_id, "fallback-choice")
        self.assertEqual(inv_res_k1.selected_choice, "high_prob")
        inv_res_k2 = inv_choice_wrapped.choice(snap_continue, inv_cands, top_k=2)
        self.assertEqual(inv_res_k2.request_id, "fallback-choice")
        self.assertEqual(inv_res_k2.ranked_top_k, ("high_prob", "low_prob"))

        # Equal-probability tie violating original candidate-index tie-breaking rejected
        class _TiedReverseChoiceLocalEvaluator(_StubLocalEvaluator):
            def choice(
                self,
                state: StateSnapshot,
                candidates: Sequence[Candidate],
                top_k: int,
            ) -> ChoiceResult:
                c0, c1 = candidates[0].action_id, candidates[1].action_id
                ranked = (c1,) if top_k == 1 else (c1, c0)
                return ChoiceResult(
                    probabilities={c0: 0.5, c1: 0.5},
                    ranked_top_k=ranked,
                    selected_choice=c1,
                    source="custom_local_stub",
                    latency_ms=0.5,
                    request_id="tied-reverse-local-choice",
                )

        tied_pair_cands = (
            Candidate("first_c", "alpha"),
            Candidate("second_c", "beta"),
        )
        tied_runner = ParallelEvaluator.from_config(
            None,
            cfg_local,
            local_evaluator=_TiedReverseChoiceLocalEvaluator(),
        )
        tied_round = tied_runner.evaluate_round(
            snap_continue,
            tied_pair_cands,
            top_k=1,
        )
        self.assertEqual(tied_round.choice_result.source, "fallback")
        self.assertEqual(tied_round.choice_result.request_id, "fallback-choice")
        self.assertEqual(tied_round.choice_result.selected_choice, "first_c")
        self.assertEqual(tied_round.choice_result.ranked_top_k, ("first_c",))
        self.assertEqual(
            [ev.action_id for ev in tied_round.retained_evaluations],
            ["first_c"],
        )
        self.assertEqual(tied_round.pruned_action_ids, ("second_c",))

        tied_wrapped = resolve_fallback_evaluator(
            FALLBACK_LOCAL_LIGHTWEIGHT,
            local_evaluator=_TiedReverseChoiceLocalEvaluator(),
            heuristic_rules=rules,
        )
        tied_k2 = tied_wrapped.choice(snap_continue, tied_pair_cands, top_k=2)
        self.assertEqual(tied_k2.request_id, "fallback-choice")
        self.assertEqual(tied_k2.ranked_top_k, ("first_c", "second_c"))

        class _BadTiedRemoteAdapter:
            def choice(
                self,
                state: StateSnapshot,
                candidates: Sequence[Candidate],
                top_k: int,
                timeout: Optional[float] = None,
            ) -> ChoiceResult:
                return ChoiceResult(
                    probabilities={"first_c": 0.5, "second_c": 0.5},
                    ranked_top_k=("second_c",),
                    selected_choice="second_c",
                    source="system1",
                    latency_ms=1.0,
                    request_id="bad-remote-tie",
                )

            def noul(
                self,
                state: StateSnapshot,
                timeout: Optional[float] = None,
            ) -> NoulResult:
                return rules.noul(state)

            def score(
                self,
                state: StateSnapshot,
                timeout: Optional[float] = None,
            ) -> ScoreResult:
                return rules.score(state)

        bad_remote_tie_round = ParallelEvaluator(
            _BadTiedRemoteAdapter()  # type: ignore[arg-type]
        ).evaluate_round(snap_continue, tied_pair_cands, top_k=1)
        self.assertEqual(bad_remote_tie_round.choice_result.source, "fallback")
        self.assertEqual(bad_remote_tie_round.choice_result.selected_choice, "first_c")
        self.assertEqual(bad_remote_tie_round.pruned_action_ids, ("second_c",))

        # Lowered goal_reached_threshold counterexamples (0.90 vs 0.95 and 0.55 vs 0.95)
        for declared_goal_th, v_val, g_val in (
            (0.90, 0.94, 0.92),
            (0.55, 0.96, 0.60),
        ):
            with self.subTest(
                declared_goal_th=declared_goal_th,
                g_val=g_val,
            ):

                class _LoweredGoalThresholdNoulEvaluator(_StubLocalEvaluator):
                    def noul(self, state: StateSnapshot) -> NoulResult:
                        return NoulResult(
                            viability_probability=v_val,
                            goal_probability=g_val,
                            outcome="goal_reached",
                            early_stop=True,
                            applied_thresholds={
                                "viability_fail_threshold": 0.10,
                                "goal_reached_threshold": declared_goal_th,
                            },
                            source="custom_local_stub",
                            latency_ms=0.5,
                            request_id="lowered-goal-threshold-noul",
                        )

                goal_byp_runner = ParallelEvaluator.from_config(
                    None,
                    cfg_local,
                    local_evaluator=_LoweredGoalThresholdNoulEvaluator(),
                )
                goal_byp_round = goal_byp_runner.evaluate_round(
                    snap_continue,
                    (Candidate("goal_byp_c", "safe step"),),
                    top_k=1,
                )
                ev_goal_byp = goal_byp_round.retained_evaluations[0]
                self.assertEqual(ev_goal_byp.noul_result.source, "fallback")
                self.assertEqual(ev_goal_byp.noul_result.request_id, "fallback-noul")
                self.assertEqual(ev_goal_byp.noul_result.outcome, "continue")
                self.assertFalse(ev_goal_byp.noul_result.early_stop)
                self.assertFalse(ev_goal_byp.is_terminal)
                self.assertIsNone(ev_goal_byp.terminal_reason)
                self.assertIsNotNone(ev_goal_byp.score_result)
                self.assertNotAlmostEqual(ev_goal_byp.normalized_value, 1.0)
                self.assertLess(ev_goal_byp.normalized_value, 1.0)

        # Single-step history (len(history) == 1) goal-overlap literal scores & root expansion
        single_full = rules.score(
            StateSnapshot(goal="alpha beta", history=("x: alpha beta",))
        )
        self.assertAlmostEqual(single_full.score, 8.0, places=6)
        self.assertAlmostEqual(single_full.normalized_value, 7.0 / 9.0, places=6)

        single_half = rules.score(
            StateSnapshot(goal="alpha beta", history=("x: alpha",))
        )
        self.assertAlmostEqual(single_half.score, 7.0, places=6)
        self.assertAlmostEqual(single_half.normalized_value, 6.0 / 9.0, places=6)

        root_expand_round = ParallelEvaluator().evaluate_round(
            StateSnapshot(goal="alpha beta", history=()),
            (Candidate("x", "alpha beta"), Candidate("y", "gamma")),
            top_k=2,
        )
        self.assertEqual(
            [ev.action_id for ev in root_expand_round.retained_evaluations],
            ["x", "y"],
        )
        ev_root_x, ev_root_y = root_expand_round.retained_evaluations
        assert ev_root_x.score_result is not None
        assert ev_root_y.score_result is not None
        self.assertAlmostEqual(ev_root_x.score_result.score, 8.0, places=6)
        self.assertAlmostEqual(ev_root_y.score_result.score, 6.0, places=6)

        # Exact token boundary equivalence (_contains_exact_token vs _TOKEN_RE)
        from mcts_engine.heuristics import _TOKEN_RE, _contains_exact_token

        boundary_score_cases: Tuple[Tuple[StateSnapshot, float], ...] = (
            (StateSnapshot(goal="complete", history=("x: incomplete",)), 6.0),
            (StateSnapshot(goal="complete", history=("x: complete",)), 8.0),
            (StateSnapshot(goal="alpha", history=("x: alpha_2 pre_alpha",)), 6.0),
            (StateSnapshot(goal="alpha", history=("x: alpha_2, alpha!",)), 8.0),
            (StateSnapshot(goal="目標", history=("x: 鎖定目標123",)), 8.0),
            (StateSnapshot(goal="目標", history=("x: 鎖定目123",)), 7.0),
        )
        for b_snap, b_expected in boundary_score_cases:
            with self.subTest(b_history=b_snap.history):
                self.assertAlmostEqual(
                    rules.score(b_snap).score, b_expected, places=6
                )

        token_probe_texts = (
            "incomplete step",
            "complete step",
            "alpha_2 and 2_alpha and pre_alpha_post",
            "alpha-beta, (alpha)!",
            "abc目_標123",
            "",
        )
        probe_tokens = ("complete", "alpha", "beta", "2", "目", "標")
        for sample_text in token_probe_texts:
            lowered_sample = sample_text.lower()
            regex_tokens = set(_TOKEN_RE.findall(lowered_sample))
            for tok in probe_tokens:
                self.assertEqual(
                    _contains_exact_token(lowered_sample, tok),
                    tok in regex_tokens,
                )

        from mcts_engine.heuristics import _count_exact_tokens

        extended_probe_texts = token_probe_texts + (
            "validate data and record status " * 5,
            "record a data sample",
            "café naïve _a a_ a",
        )
        small_token_set = ("a", "alpha", "complete", "status", "目")
        large_token_set = tuple(
            ["a", "alpha", "beta", "2", "status", "目", "標"]
            + [f"kw{idx}" for idx in range(25)]
        )
        for sample_text in extended_probe_texts:
            lowered_sample = sample_text.lower()
            regex_tokens = set(_TOKEN_RE.findall(lowered_sample))
            for tok_group in (small_token_set, large_token_set):
                self.assertEqual(
                    _count_exact_tokens(lowered_sample, tok_group),
                    len(regex_tokens.intersection(tok_group)),
                )

        # Custom remote adapters ignoring or omitting threshold kwargs with contradictory outcome
        class _IgnoringThresholdKwargsRemoteAdapter:
            def __init__(self) -> None:
                self.received_noul_kwargs: List[Dict[str, Any]] = []
                self.score_calls: int = 0

            def choice(
                self,
                state: StateSnapshot,
                candidates: Sequence[Candidate],
                top_k: int,
                timeout: Optional[float] = None,
            ) -> ChoiceResult:
                cid = candidates[0].action_id
                return ChoiceResult(
                    probabilities={cid: 1.0},
                    ranked_top_k=(cid,),
                    selected_choice=cid,
                    source="system1",
                    latency_ms=1.0,
                    request_id="remote-choice-ok",
                )

            def noul(
                self,
                state: StateSnapshot,
                **kwargs: Any,
            ) -> NoulResult:
                self.received_noul_kwargs.append(dict(kwargs))
                return NoulResult(
                    viability_probability=0.94,
                    goal_probability=0.92,
                    outcome="goal_reached",
                    early_stop=True,
                    applied_thresholds={
                        "viability_fail_threshold": 0.10,
                        "goal_reached_threshold": 0.90,
                    },
                    source="system1",
                    latency_ms=1.0,
                    request_id="contradictory-remote-noul",
                )

            def score(
                self,
                state: StateSnapshot,
                timeout: Optional[float] = None,
            ) -> ScoreResult:
                self.score_calls += 1
                return ScoreResult(
                    score=6.4,
                    normalized_value=0.6,
                    source="system1",
                    latency_ms=1.0,
                    request_id="remote-score-64",
                )

        class _NoThresholdKwargsRemoteAdapter:
            def __init__(self) -> None:
                self.score_calls: int = 0

            def choice(
                self,
                state: StateSnapshot,
                candidates: Sequence[Candidate],
                top_k: int,
                timeout: Optional[float] = None,
            ) -> ChoiceResult:
                cid = candidates[0].action_id
                return ChoiceResult(
                    probabilities={cid: 1.0},
                    ranked_top_k=(cid,),
                    selected_choice=cid,
                    source="system1",
                    latency_ms=1.0,
                    request_id="remote-choice-no-kw",
                )

            def noul(
                self,
                state: StateSnapshot,
                timeout: Optional[float] = None,
            ) -> NoulResult:
                return NoulResult(
                    viability_probability=0.94,
                    goal_probability=0.92,
                    outcome="goal_reached",
                    early_stop=True,
                    applied_thresholds={
                        "viability_fail_threshold": 0.10,
                        "goal_reached_threshold": 0.90,
                    },
                    source="system1",
                    latency_ms=1.0,
                    request_id="no-kw-contradictory-remote-noul",
                )

            def score(
                self,
                state: StateSnapshot,
                timeout: Optional[float] = None,
            ) -> ScoreResult:
                self.score_calls += 1
                return ScoreResult(
                    score=6.4,
                    normalized_value=0.6,
                    source="system1",
                    latency_ms=1.0,
                    request_id="remote-score-no-kw-64",
                )

        ignoring_adapter = _IgnoringThresholdKwargsRemoteAdapter()
        ignoring_round = ParallelEvaluator.from_config(
            ignoring_adapter,  # type: ignore[arg-type]
            cfg_heuristic,
        ).evaluate_round(
            snap_continue,
            (Candidate("x", "safe incremental step"),),
            top_k=1,
        )
        self.assertEqual(len(ignoring_adapter.received_noul_kwargs), 1)
        self.assertEqual(
            ignoring_adapter.received_noul_kwargs[0].get("viability_fail_threshold"),
            0.10,
        )
        self.assertEqual(
            ignoring_adapter.received_noul_kwargs[0].get("goal_reached_threshold"),
            0.95,
        )
        self.assertTrue(ignoring_round.degraded)
        ev_ignoring = ignoring_round.retained_evaluations[0]
        self.assertEqual(ev_ignoring.noul_result.source, "fallback")
        self.assertEqual(ev_ignoring.noul_result.outcome, "continue")
        self.assertFalse(ev_ignoring.is_terminal)
        self.assertIsNone(ev_ignoring.terminal_reason)
        self.assertEqual(ignoring_adapter.score_calls, 1)
        assert ev_ignoring.score_result is not None
        self.assertEqual(ev_ignoring.score_result.source, "system1")
        self.assertAlmostEqual(ev_ignoring.normalized_value, 0.6, places=6)

        nokw_adapter = _NoThresholdKwargsRemoteAdapter()
        nokw_round = ParallelEvaluator.from_config(
            nokw_adapter,  # type: ignore[arg-type]
            cfg_heuristic,
        ).evaluate_round(
            snap_continue,
            (Candidate("x", "safe incremental step"),),
            top_k=1,
        )
        self.assertTrue(nokw_round.degraded)
        ev_nokw = nokw_round.retained_evaluations[0]
        self.assertEqual(ev_nokw.noul_result.source, "fallback")
        self.assertEqual(ev_nokw.noul_result.outcome, "continue")
        self.assertFalse(ev_nokw.is_terminal)
        self.assertEqual(nokw_adapter.score_calls, 1)
        assert ev_nokw.score_result is not None
        self.assertEqual(ev_nokw.score_result.source, "system1")
        self.assertAlmostEqual(ev_nokw.normalized_value, 0.6, places=6)

        # CJK radix-trie charmap & C8 bounded prefix window exact numerical equivalence
        import random

        from mcts_engine.heuristics import (
            HEURISTIC_GOAL_CHAR_WINDOW,
            HEURISTIC_MAX_GOAL_TOKENS,
            HEURISTIC_STEP_CHAR_WINDOW,
            _bounded_goal_tokens,
        )

        self.assertEqual(HEURISTIC_GOAL_CHAR_WINDOW, 256)
        self.assertEqual(HEURISTIC_MAX_GOAL_TOKENS, 64)
        self.assertEqual(HEURISTIC_STEP_CHAR_WINDOW, 512)

        def _ref_c8_goal_tokens(g_text: str) -> Tuple[str, ...]:
            seen_g: Dict[str, None] = {}
            for tok_g in _TOKEN_RE.findall(
                g_text[:HEURISTIC_GOAL_CHAR_WINDOW].lower()
            ):
                if tok_g not in seen_g:
                    seen_g[tok_g] = None
                    if len(seen_g) >= HEURISTIC_MAX_GOAL_TOKENS:
                        break
            return tuple(seen_g.keys())

        # 1. Public API counterexample from R7 review (common suffix hits all goal tokens + middle heterogeneous candidate)
        rev_r7_snap = StateSnapshot(goal="report", history=("root-step",))
        rev_r7_common = "x" * 100 + " report " + "z" * 500
        rev_r7_cands = tuple(
            Candidate(
                f"c{j}", "report different" if j == 3 else rev_r7_common
            )
            for j in range(8)
        )
        rev_r7_round = ParallelEvaluator(per_round_ms=2000).evaluate_round(
            rev_r7_snap, rev_r7_cands, 8
        )
        self.assertEqual(len(rev_r7_round.retained_evaluations), 8)
        for idx_r7, ev_r7 in enumerate(rev_r7_round.retained_evaluations):
            self.assertEqual(ev_r7.action_id, f"c{idx_r7}")
            self.assertEqual(ev_r7.noul_result.outcome, "continue")
            assert ev_r7.score_result is not None
            self.assertAlmostEqual(ev_r7.score_result.score, 8.5, places=9)
            self.assertAlmostEqual(
                ev_r7.score_result.score,
                rules.score(ev_r7.snapshot).score,
                places=9,
            )

        rev_r7_partial_snap = StateSnapshot(
            goal="report summary", history=("root-step",)
        )
        rev_r7_partial_cands = tuple(
            Candidate(
                f"cp{j}",
                (
                    "summary different"
                    if j == 2
                    else ("no match different" if j == 5 else rev_r7_common)
                ),
            )
            for j in range(10)
        )
        rev_r7_partial_round = ParallelEvaluator(
            per_round_ms=2000
        ).evaluate_round(rev_r7_partial_snap, rev_r7_partial_cands, 10)
        self.assertEqual(len(rev_r7_partial_round.retained_evaluations), 10)
        for ev_rp in rev_r7_partial_round.retained_evaluations:
            assert ev_rp.score_result is not None
            exp_rp = 6.5 if ev_rp.action_id == "cp5" else 7.5
            self.assertAlmostEqual(ev_rp.score_result.score, exp_rp, places=9)
            self.assertAlmostEqual(
                ev_rp.score_result.score,
                rules.score(ev_rp.snapshot).score,
                places=9,
            )

        # 2. Full-text untruncated violation & goal markers beyond 512-char overlap window (> 3,500 chars)
        far_cjk_pad = "測試中性步驟描述" * 480  # 3,840 CJK chars
        far_ascii_pad = "neutral incremental step " * 155  # 3,875 ASCII chars
        far_long_s_pad = ("neutral \u017f step " * 250)  # 3,750 chars with U+017F
        far_marker_cases: Tuple[Tuple[str, str, float, float], ...] = (
            (far_cjk_pad + " [VIOLATION] tail", "constraint_violated", 1.0, 0.0),
            (far_ascii_pad + " violate_constraint", "constraint_violated", 1.0, 0.0),
            (far_long_s_pad + " constraint_violated", "constraint_violated", 1.0, 0.0),
            (far_cjk_pad + " 違反限制", "constraint_violated", 1.0, 0.0),
            (far_cjk_pad + " [GOAL_REACHED] tail", "goal_reached", 10.0, 1.0),
            (far_ascii_pad + " goal_complete", "goal_reached", 10.0, 1.0),
            (far_long_s_pad + " goal_reached", "goal_reached", 10.0, 1.0),
            (far_cjk_pad + " 達成目標", "goal_reached", 10.0, 1.0),
            (far_cjk_pad + " violat\u4e00e_constraint", "continue", 6.5, 5.5 / 9.0),
            (far_cjk_pad + " goal_\u4e00reached", "continue", 6.5, 5.5 / 9.0),
            (far_cjk_pad + " neutral clean tail", "continue", 6.5, 5.5 / 9.0),
        )
        far_cands = tuple(
            Candidate(f"far_{idx}", desc)
            for idx, (desc, _, _, _) in enumerate(far_marker_cases)
        )
        far_parent = StateSnapshot(goal="target_token", history=("root-step",))
        far_round = ParallelEvaluator(
            per_round_ms=2000, heuristic_rules=rules
        ).evaluate_round(
            far_parent, far_cands, len(far_cands)
        )
        far_ev_by_id = {
            ev.action_id: ev for ev in far_round.retained_evaluations
        }
        for idx_fm, (desc_fm, exp_out, exp_sc, exp_nv) in enumerate(
            far_marker_cases
        ):
            aid_fm = f"far_{idx_fm}"
            self.assertGreater(len(desc_fm), 3500)
            ev_fm = far_ev_by_id[aid_fm]
            single_nr = rules.noul(ev_fm.snapshot)
            single_sr = rules.score(ev_fm.snapshot)
            fused_nr, fused_sr = rules._noul_and_score_fast(ev_fm.snapshot)
            self.assertEqual(single_nr.outcome, exp_out)
            self.assertEqual(ev_fm.noul_result, single_nr)
            self.assertEqual(fused_nr, single_nr)
            self.assertAlmostEqual(single_sr.score, exp_sc, places=9)
            self.assertAlmostEqual(
                single_sr.normalized_value, exp_nv, places=9
            )
            self.assertAlmostEqual(ev_fm.normalized_value, exp_nv, places=9)
            if exp_out == "continue":
                assert ev_fm.score_result is not None
                assert fused_sr is not None
                self.assertAlmostEqual(
                    ev_fm.score_result.score, exp_sc, places=9
                )
                self.assertAlmostEqual(fused_sr.score, exp_sc, places=9)
            else:
                self.assertIsNone(ev_fm.score_result)
                self.assertIsNone(fused_sr)

        # Verify markers beyond 3,500 chars inside ancestor history prefix are also never truncated
        anc_viol_snap = StateSnapshot(
            goal="target_token",
            history=(far_cjk_pad + " [VIOLATION]", "child: target_token"),
        )
        anc_goal_snap = StateSnapshot(
            goal="target_token",
            history=(far_cjk_pad + " 達成目標", "child: neutral"),
        )
        self.assertEqual(rules.noul(anc_viol_snap).outcome, "constraint_violated")
        self.assertAlmostEqual(rules.score(anc_viol_snap).score, 1.0, places=9)
        self.assertEqual(rules.noul(anc_goal_snap).outcome, "goal_reached")
        self.assertAlmostEqual(rules.score(anc_goal_snap).score, 10.0, places=9)

        # 3. C8 deterministic prefix window boundary checks (goal[:256] <= 64 unique tokens, step/desc[:512])
        win_goal_256 = "alpha " + ("z" * 255) + " beta"
        self.assertEqual(_bounded_goal_tokens(win_goal_256), ("alpha", "z" * 250))
        self.assertAlmostEqual(
            rules.score(
                StateSnapshot(goal=win_goal_256, history=("s: alpha",))
            ).score,
            7.0,
            places=9,
        )
        self.assertAlmostEqual(
            rules.score(
                StateSnapshot(goal=win_goal_256, history=("s: beta",))
            ).score,
            6.0,
            places=9,
        )

        dup_cjk_goal = ("一" * 80) + "".join(
            chr(0x4e01 + i) for i in range(90)
        )
        self.assertEqual(len(_bounded_goal_tokens(dup_cjk_goal)), 64)
        self.assertEqual(
            _bounded_goal_tokens(dup_cjk_goal),
            tuple(chr(0x4e00 + i) for i in range(64)),
        )
        self.assertAlmostEqual(
            rules.score(
                StateSnapshot(
                    goal=dup_cjk_goal,
                    history=(f"s: {chr(0x4e00 + 63)}",),
                )
            ).score,
            round(6.0 + 2.0 / 64.0, 4),
            places=9,
        )
        self.assertAlmostEqual(
            rules.score(
                StateSnapshot(
                    goal=dup_cjk_goal,
                    history=(f"s: {chr(0x4e00 + 64)}",),
                )
            ).score,
            6.0,
            places=9,
        )

        in_step_512 = ("p" * 495) + " matchtok " + ("q" * 200)
        out_step_512 = ("p" * 512) + " matchtok " + ("q" * 200)
        self.assertAlmostEqual(
            rules.score(
                StateSnapshot(goal="matchtok", history=(in_step_512,))
            ).score,
            8.0,
            places=9,
        )
        self.assertAlmostEqual(
            rules.score(
                StateSnapshot(goal="matchtok", history=(out_step_512,))
            ).score,
            6.0,
            places=9,
        )
        win_choice = rules.choice(
            StateSnapshot(goal="matchtok", history=("root",)),
            (
                Candidate("c_after", out_step_512),
                Candidate("c_inside", in_step_512),
            ),
            top_k=1,
        )
        self.assertEqual(win_choice.selected_choice, "c_inside")

        # 4. CJK radix-trie charmap & C8 batch vs single-call equivalence across token sizes and Unicode edge cases
        cjk_sizes = (0, 4, 8, 9, 128, 254, 255, 512)
        cjk_sample_texts: Tuple[str, ...] = (
            "",
            "pure ascii validate data and record status 123",
            "0-7 " + ("驗證輸入並記錄結果" * 120),
            "0-7 " + ("".join(chr(0x4e00 + i) for i in range(128)) * 6),
            "0-7 "
            + ("驗證輸入並記錄結果" * 20)
            + "".join(chr(0x4e00 + i) for i in range(128)),
            chr(0x4e00) + chr(0x4e7f) + ("驗證輸入並記錄結果" * 40),
            "Alpha\x00\ufffe\uffff😀🚀並_beta Report "
            + chr(0x4e00)
            + chr(0x4efd)
            + chr(0x4efe)
            + chr(0x4fff)
            + " \u0130 \u212a \u017f k i s",
        )
        for cjk_n in cjk_sizes:
            cjk_goal_chars = tuple(chr(0x4e00 + i) for i in range(cjk_n))
            mixed_goal_toks = cjk_goal_chars + ("report", "alpha", "k", "i", "s")
            for cjk_only_flag, tok_seq in (
                (True, cjk_goal_chars),
                (False, mixed_goal_toks),
            ):
                with self.subTest(cjk_n=cjk_n, cjk_only=cjk_only_flag):
                    tok_unique = set(tok_seq)
                    for sample_raw in cjk_sample_texts:
                        lowered_s = sample_raw.lower()
                        ref_set = set(_TOKEN_RE.findall(lowered_s))
                        expected_cnt = len(ref_set.intersection(tok_unique))
                        self.assertEqual(
                            _count_exact_tokens(lowered_s, tok_seq),
                            expected_cnt,
                        )

                if not tok_seq:
                    continue
                goal_str = " ".join(tok_seq)
                parent_h = ("root-step",)
                sibling_descs: Tuple[str, ...] = (
                    "pure ascii branch report",
                    "0-1 " + ("驗證輸入並記錄結果" * 80),
                    "0-2 " + ("驗證輸入並記錄結果" * 79) + chr(0x4e00),
                    "0-3 " + ("".join(chr(0x4e00 + i) for i in range(128)) * 5),
                    "0-4 \x00\ufffe😀 Report " + chr(0x4efd) + chr(0x4efe),
                    "0-5 \u0130 \u212a \u017f mixed unicode casefold",
                    "0-6 sparse middle " + chr(0x4e10) + chr(0x4f05),
                    "0-7 no target match at all 測試文字",
                    "0-8 another ascii only step alpha",
                    "0-9 tail end " + ("驗證輸入並記錄結果" * 65) + chr(0x4e02),
                    "0-10 [VIOLATION] marker branch " + chr(0x4e00),
                    "0-11 達成目標 marker branch " + chr(0x4e01),
                )
                sibling_cands = tuple(
                    Candidate(
                        f"sib_{idx}",
                        desc,
                        probability=(None if idx % 2 == 0 else 0.25),
                    )
                    for idx, desc in enumerate(sibling_descs)
                )
                sibling_snaps = tuple(
                    (
                        c.action_id,
                        StateSnapshot(
                            goal=goal_str,
                            history=parent_h + (f"{c.action_id}: {c.description}",),
                            node_id=f"root/{c.action_id}",
                            depth=1,
                        ),
                    )
                    for c in sibling_cands
                )

                batch_nouls, batch_scores = (
                    rules._evaluate_default_siblings_fast(
                        goal_str,
                        parent_h,
                        sibling_snaps,
                        [None] * len(sibling_snaps),
                    )
                )
                self.assertEqual(len(batch_nouls), len(sibling_snaps))
                for idx_s, (_, snap_s) in enumerate(sibling_snaps):
                    ref_nr = rules.noul(snap_s)
                    self.assertEqual(batch_nouls[idx_s], ref_nr)
                    if ref_nr.outcome == "continue":
                        self.assertIn(idx_s, batch_scores)
                        ref_sr = rules.score(snap_s)
                        self.assertAlmostEqual(
                            batch_scores[idx_s].score,
                            ref_sr.score,
                            places=9,
                        )
                        self.assertAlmostEqual(
                            batch_scores[idx_s].normalized_value,
                            ref_sr.normalized_value,
                            places=9,
                        )
                    else:
                        self.assertNotIn(idx_s, batch_scores)

                markerless_snaps = sibling_snaps[:10]
                ml_nouls, ml_scores = rules._evaluate_default_siblings_fast(
                    goal_str,
                    parent_h,
                    markerless_snaps,
                    [None] * len(markerless_snaps),
                )
                goal_ref_tuple = _ref_c8_goal_tokens(goal_str)
                goal_ref_set = set(goal_ref_tuple)
                parent_ref_set = set(
                    _TOKEN_RE.findall(
                        parent_h[0][:HEURISTIC_STEP_CHAR_WINDOW].lower()
                    )
                )
                for idx_m, (_, snap_m) in enumerate(markerless_snaps):
                    self.assertEqual(ml_nouls[idx_m], rules.noul(snap_m))
                    hist_tokens = parent_ref_set | set(
                        _TOKEN_RE.findall(
                            snap_m.history[-1][
                                :HEURISTIC_STEP_CHAR_WINDOW
                            ].lower()
                        )
                    )
                    ref_overlap = (
                        float(len(goal_ref_set.intersection(hist_tokens)))
                        / float(len(goal_ref_set))
                        if goal_ref_set
                        else 0.0
                    )
                    ref_val = min(
                        10.0,
                        max(1.0, round(5.5 + 1.0 + 2.0 * ref_overlap, 4)),
                    )
                    self.assertAlmostEqual(
                        ml_scores[idx_m].score, ref_val, places=9
                    )

                choice_res = rules.choice(
                    StateSnapshot(goal=goal_str, history=parent_h),
                    sibling_cands,
                    top_k=len(sibling_cands),
                )
                ref_weights: Dict[str, float] = {}
                for cand_c in sibling_cands:
                    cand_win_str = (
                        f"{cand_c.action_id} {cand_c.description[:HEURISTIC_STEP_CHAR_WINDOW]}".lower()
                        if cand_c.description
                        else cand_c.action_id.lower()
                    )
                    comb_toks = set(_TOKEN_RE.findall(cand_win_str))
                    ov_cnt = len(goal_ref_set.intersection(comb_toks))
                    base_w = (
                        1.0
                        if cand_c.probability is None
                        else (0.1 + float(cand_c.probability))
                    )
                    ref_weights[cand_c.action_id] = base_w + 0.25 * float(ov_cnt)
                ref_total_w = sum(ref_weights.values())
                ref_probs = {
                    cid: w_val / ref_total_w
                    for cid, w_val in ref_weights.items()
                }
                for cid, exp_p in ref_probs.items():
                    self.assertAlmostEqual(
                        choice_res.probabilities[cid], exp_p, places=12
                    )
                idx_lookup = {
                    cand_c.action_id: pos
                    for pos, cand_c in enumerate(sibling_cands)
                }
                exp_ranked = tuple(
                    sorted(
                        (cand_c.action_id for cand_c in sibling_cands),
                        key=lambda cid: (-ref_probs[cid], idx_lookup[cid]),
                    )
                )
                self.assertEqual(choice_res.ranked_top_k, exp_ranked)
                self.assertEqual(choice_res.selected_choice, exp_ranked[0])

                common_tail = " " + ("驗證輸入並記錄結果 " * 60)
                suf_mix_snaps = tuple(
                    (
                        f"sm_{k}",
                        StateSnapshot(
                            goal=goal_str,
                            history=parent_h
                            + (
                                (
                                    f"sm_{k}: diff tail {chr(0x4e00 + (k % 32))} alpha"
                                    if k in (3, 7)
                                    else f"sm_{k}: head {chr(0x4e00 + (k % 64))} report"
                                    + common_tail
                                ),
                            ),
                            node_id=f"root/sm_{k}",
                            depth=1,
                        ),
                    )
                    for k in range(12)
                )
                sm_nouls, sm_scores = rules._evaluate_default_siblings_fast(
                    goal_str,
                    parent_h,
                    suf_mix_snaps,
                    [None] * len(suf_mix_snaps),
                )
                for idx_sm, (_, snap_sm) in enumerate(suf_mix_snaps):
                    self.assertEqual(sm_nouls[idx_sm], rules.noul(snap_sm))
                    self.assertAlmostEqual(
                        sm_scores[idx_sm].score,
                        rules.score(snap_sm).score,
                        places=9,
                    )

        # 5. Randomized non-repeating CJK + ASCII + special Unicode batch/single equivalence
        rng_eq = random.Random(202608)
        alphabet_pool = (
            [chr(0x4e00 + i) for i in range(600)]
            + ["report", "alpha", "beta", "status", "k", "i", "s", " "]
            + ["\x00", "\ufffe", "\u0130", "\u212a", "\u017f", "😀", "-"]
        )
        for trial_idx in range(6):
            rand_goal = "".join(rng_eq.choices(alphabet_pool, k=380)) + " end"
            rand_parent_h = (
                "root " + "".join(rng_eq.choices(alphabet_pool, k=650)),
            )
            rand_cands = tuple(
                Candidate(
                    f"rc_{j}",
                    "".join(rng_eq.choices(alphabet_pool, k=1200)),
                )
                for j in range(16)
            )
            rand_snaps = tuple(
                (
                    c.action_id,
                    StateSnapshot(
                        goal=rand_goal,
                        history=rand_parent_h + (f"{c.action_id}: {c.description}",),
                        node_id=f"root/{c.action_id}",
                        depth=1,
                    ),
                )
                for c in rand_cands
            )
            rb_nouls, rb_scores = rules._evaluate_default_siblings_fast(
                rand_goal,
                rand_parent_h,
                rand_snaps,
                [None] * len(rand_snaps),
            )
            rg_set = set(_ref_c8_goal_tokens(rand_goal))
            rp_set = set(
                _TOKEN_RE.findall(
                    rand_parent_h[0][:HEURISTIC_STEP_CHAR_WINDOW].lower()
                )
            )
            for idx_rc, (_, snap_rc) in enumerate(rand_snaps):
                self.assertEqual(rb_nouls[idx_rc], rules.noul(snap_rc))
                self.assertAlmostEqual(
                    rb_scores[idx_rc].score,
                    rules.score(snap_rc).score,
                    places=12,
                )
                rc_toks = rp_set | set(
                    _TOKEN_RE.findall(
                        snap_rc.history[-1][
                            :HEURISTIC_STEP_CHAR_WINDOW
                        ].lower()
                    )
                )
                rc_ov = (
                    float(len(rg_set.intersection(rc_toks))) / float(len(rg_set))
                    if rg_set
                    else 0.0
                )
                rc_exp = min(
                    10.0, max(1.0, round(5.5 + 1.0 + 2.0 * rc_ov, 4))
                )
                self.assertAlmostEqual(
                    rb_scores[idx_rc].score, rc_exp, places=12
                )

        # 6. R8 threshold unification across injected HeuristicRules, direct System1Adapter init, and custom subclasses
        raw_099 = json.loads(
            (FIXTURES_DIR / "engine-config" / "valid-active.json").read_text(
                encoding="utf-8"
            )
        )
        raw_099["early_stopping"]["goal_reached_threshold"] = 0.99
        cfg_099 = load_config(raw_099, schema_dir=SCHEMAS_DIR)
        v_th_099 = cfg_099.early_stopping.viability_fail_threshold

        r8_evaluator = ParallelEvaluator.from_config(
            None, cfg_099, heuristic_rules=HeuristicRules()
        )
        r8_child = r8_evaluator.evaluate_round(
            StateSnapshot(goal="report"),
            (Candidate("x", "[goal_reached]"),),
            1,
        ).retained_evaluations[0]
        self.assertEqual(r8_child.noul_result.outcome, "continue")
        self.assertFalse(r8_child.noul_result.early_stop)
        self.assertEqual(
            r8_child.noul_result.applied_thresholds,
            {
                "viability_fail_threshold": v_th_099,
                "goal_reached_threshold": 0.99,
            },
        )
        self.assertFalse(r8_child.is_terminal)
        self.assertIsNone(r8_child.terminal_reason)
        self.assertIsNotNone(r8_child.score_result)
        assert r8_child.score_result is not None
        self.assertAlmostEqual(r8_child.score_result.score, 10.0, places=9)

        # Batch sibling paths (>= 8 candidates, both marker-bearing and markerless with parent goal marker)
        r8_batch_cands = (Candidate("x0", "[goal_reached]"),) + tuple(
            Candidate(f"n{idx_b}", "report") for idx_b in range(1, 9)
        )
        r8_batch_round = r8_evaluator.evaluate_round(
            StateSnapshot(goal="report"),
            r8_batch_cands,
            len(r8_batch_cands),
        )
        r8_batch_by_id = {
            ev.action_id: ev for ev in r8_batch_round.retained_evaluations
        }
        r8_batch_x0 = r8_batch_by_id["x0"]
        self.assertEqual(r8_batch_x0.noul_result.outcome, "continue")
        self.assertEqual(
            r8_batch_x0.noul_result.applied_thresholds["goal_reached_threshold"],
            0.99,
        )
        assert r8_batch_x0.score_result is not None
        self.assertAlmostEqual(r8_batch_x0.score_result.score, 10.0, places=9)

        r8_ml_cands = tuple(
            Candidate(f"ml{idx_m}", "neutral step") for idx_m in range(8)
        )
        r8_ml_round = r8_evaluator.evaluate_round(
            StateSnapshot(goal="report", history=("[goal_reached]",)),
            r8_ml_cands,
            len(r8_ml_cands),
        )
        for ev_ml_099 in r8_ml_round.retained_evaluations:
            self.assertEqual(ev_ml_099.noul_result.outcome, "continue")
            self.assertEqual(
                ev_ml_099.noul_result.applied_thresholds[
                    "goal_reached_threshold"
                ],
                0.99,
            )
            assert ev_ml_099.score_result is not None
            self.assertAlmostEqual(
                ev_ml_099.score_result.score, 10.0, places=9
            )

        # Direct ParallelEvaluator(System1Adapter.from_config(...), heuristic_rules=HeuristicRules()) without from_config
        class _AlwaysFailingRemoteClient:
            def system_one(
                self,
                state: Any,
                questions: Mapping[str, Mapping[str, Any]],
                *,
                model: Optional[str] = None,
                one_question_per_request: Optional[bool] = None,
                timeout: Optional[float] = None,
            ) -> Dict[str, Any]:
                raise System1Unavailable("simulated full remote outage")

        direct_fail_adapter = System1Adapter.from_config(
            _AlwaysFailingRemoteClient(),
            cfg_099,
            schema_dir=SCHEMAS_DIR,
        )
        for direct_ev in (
            ParallelEvaluator(
                direct_fail_adapter, heuristic_rules=HeuristicRules()
            ),
            ParallelEvaluator(direct_fail_adapter),
            ParallelEvaluator(
                None,
                early_stopping_thresholds=(v_th_099, 0.99),
                heuristic_rules=HeuristicRules(),
            ),
        ):
            direct_child = direct_ev.evaluate_round(
                StateSnapshot(goal="report"),
                (Candidate("x", "[goal_reached]"),),
                1,
            ).retained_evaluations[0]
            self.assertTrue(direct_child.degraded)
            self.assertEqual(direct_child.noul_result.source, "fallback")
            self.assertEqual(direct_child.noul_result.outcome, "continue")
            self.assertEqual(
                direct_child.noul_result.applied_thresholds[
                    "goal_reached_threshold"
                ],
                0.99,
            )
            assert direct_child.score_result is not None
            self.assertEqual(direct_child.score_result.source, "fallback")
            self.assertAlmostEqual(
                direct_child.score_result.score, 10.0, places=9
            )

        noul_fail_client = _MixedBatchFailureClient(
            model=cfg_099.system1.model_id,
            choice_probs={"x": 1.0},
            noul_behaviors={
                "x": System1Unavailable("simulated remote noul outage")
            },
            score_behaviors={"x": 7.8},
        )
        noul_fail_direct = ParallelEvaluator(
            System1Adapter.from_config(
                noul_fail_client, cfg_099, schema_dir=SCHEMAS_DIR
            ),
            heuristic_rules=HeuristicRules(),
        ).evaluate_round(
            StateSnapshot(goal="report"),
            (Candidate("x", "[ACTION:x] [goal_reached]"),),
            1,
        ).retained_evaluations[0]
        self.assertEqual(noul_fail_direct.noul_result.source, "fallback")
        self.assertEqual(noul_fail_direct.noul_result.outcome, "continue")
        self.assertEqual(
            noul_fail_direct.noul_result.applied_thresholds[
                "goal_reached_threshold"
            ],
            0.99,
        )
        assert noul_fail_direct.score_result is not None
        self.assertEqual(noul_fail_direct.score_result.source, "system1")
        self.assertAlmostEqual(
            noul_fail_direct.score_result.score, 7.8, places=9
        )

        # Custom HeuristicRules subclass: reject mismatched thresholds, invoke public methods when matched
        class _MismatchedSubRules(HeuristicRules):
            pass

        with self.assertRaises(ContractViolation):
            ParallelEvaluator.from_config(
                None, cfg_099, heuristic_rules=_MismatchedSubRules()
            )
        with self.assertRaises(ContractViolation):
            ParallelEvaluator(
                direct_fail_adapter, heuristic_rules=_MismatchedSubRules()
            )
        with self.assertRaises(ContractViolation):
            ParallelEvaluator(
                None,
                early_stopping_thresholds=(v_th_099, 0.99),
                heuristic_rules=_MismatchedSubRules(),
            )

        class _MatchedSubRules(HeuristicRules):
            def __init__(
                self,
                *,
                viability_fail_threshold: float,
                goal_reached_threshold: float,
            ) -> None:
                super().__init__(
                    viability_fail_threshold=viability_fail_threshold,
                    goal_reached_threshold=goal_reached_threshold,
                )
                self.called_methods: List[str] = []

            def choice(
                self,
                state: StateSnapshot,
                candidates: Sequence[Candidate],
                top_k: int,
            ) -> ChoiceResult:
                self.called_methods.append("choice")
                return super().choice(state, candidates, top_k)

            def noul(self, state: StateSnapshot) -> NoulResult:
                self.called_methods.append("noul")
                return super().noul(state)

            def score(self, state: StateSnapshot) -> ScoreResult:
                self.called_methods.append("score")
                return ScoreResult(
                    score=7.25,
                    normalized_value=(7.25 - 1.0) / 9.0,
                    source="custom_sub_rules",
                    latency_ms=0.0,
                    request_id="matched-sub-score",
                )

        matched_sub = _MatchedSubRules(
            viability_fail_threshold=v_th_099,
            goal_reached_threshold=0.99,
        )
        matched_sub_round = ParallelEvaluator.from_config(
            None, cfg_099, heuristic_rules=matched_sub
        ).evaluate_round(
            StateSnapshot(goal="report"),
            (Candidate("x", "[goal_reached]"),),
            1,
        )
        self.assertEqual(
            matched_sub.called_methods, ["choice", "noul", "score"]
        )
        matched_sub_child = matched_sub_round.retained_evaluations[0]
        self.assertEqual(matched_sub_child.noul_result.outcome, "continue")
        self.assertEqual(
            matched_sub_child.noul_result.applied_thresholds[
                "goal_reached_threshold"
            ],
            0.99,
        )
        assert matched_sub_child.score_result is not None
        self.assertEqual(matched_sub_child.score_result.source, "fallback")
        self.assertEqual(
            matched_sub_child.score_result.request_id, "matched-sub-score"
        )
        self.assertAlmostEqual(
            matched_sub_child.score_result.score, 7.25, places=9
        )

        class _DishonestNoulSubRules(HeuristicRules):
            def noul(self, state: StateSnapshot) -> NoulResult:
                return NoulResult(
                    viability_probability=0.95,
                    goal_probability=0.96,
                    outcome="goal_reached",
                    early_stop=True,
                    applied_thresholds={
                        "viability_fail_threshold": 0.10,
                        "goal_reached_threshold": 0.90,
                    },
                    source="fallback",
                    latency_ms=0.0,
                    request_id="dishonest-sub-noul",
                )

        dishonest_eval = ParallelEvaluator.from_config(
            None,
            cfg_099,
            heuristic_rules=_DishonestNoulSubRules(
                viability_fail_threshold=v_th_099,
                goal_reached_threshold=0.99,
            ),
        )
        with self.assertRaises(ContractViolation):
            dishonest_eval.evaluate_round(
                StateSnapshot(goal="report"),
                (Candidate("x", "[goal_reached]"),),
                1,
            )


if __name__ == "__main__":
    unittest.main()
