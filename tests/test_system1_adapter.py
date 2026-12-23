from __future__ import annotations

import json
import os
import sys
import unittest
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
SCHEMAS_DIR = REPO_ROOT / "schemas"
FIXTURES_DIR = REPO_ROOT / "fixtures"

if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from mcts_engine.adapter import (
    NOUL_GOAL_COMPLETION_KIND,
    NOUL_GOAL_COMPLETION_STATEMENT,
    NOUL_VIABILITY_KIND,
    NOUL_VIABILITY_STATEMENT,
    KevClientProtocol,
    System1Adapter,
)
from mcts_engine.config import load_config
from mcts_engine.errors import ContractViolation, System1Unavailable
from mcts_engine.fake_evaluator import FakeFastEvaluator
from mcts_engine.models import (
    Candidate,
    ChoiceResult,
    NoulResult,
    ScoreResult,
    StateSnapshot,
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


class _TimeoutAwareClient:
    """Minimal KevClientProtocol double accepting an optional timeout keyword."""

    def __init__(self) -> None:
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
        self.received_timeouts.append(timeout)
        return {
            "model": model or "kev-4b",
            "answers": {
                "score": {"question_id": "score", "type": "score", "score": 7.0}
            },
            "latency_ms": 5.0,
        }


class System1AdapterTests(unittest.TestCase):
    """Acceptance tests for MCTS_S04_1 through MCTS_S04_6."""

    def test_MCTS_S04_1_choice_topk_and_index_tiebreak(self) -> None:
        _record_source(
            self,
            "MCTS_S04_1",
            "FakeFastEvaluator scripted Choice probability distributions for M>K, M<=K, and ties",
        )
        evaluator = FakeFastEvaluator(model="kev-0.8b")
        self.assertIsInstance(evaluator, KevClientProtocol)
        adapter = System1Adapter(
            evaluator, model_id="kev-0.8b", schema_dir=SCHEMAS_DIR
        )

        snapshot = StateSnapshot(
            goal="Choose the optimal compliant step",
            history=("step-0",),
            domain_rules=("rule-1",),
            constraints=("constraint-1",),
            retrieved_data=("fact-1",),
        )
        five_candidates = [
            Candidate("cand-0", "Option 0"),
            Candidate("cand-1", "Option 1"),
            Candidate("cand-2", "Option 2"),
            Candidate("cand-3", "Option 3"),
            Candidate("cand-4", "Option 4"),
        ]
        queued_probs = {
            "cand-0": 0.10,
            "cand-1": 0.45,
            "cand-2": 0.25,
            "cand-3": 0.15,
            "cand-4": 0.05,
        }
        evaluator.queue_choice(queued_probs)
        res_gt = adapter.choice(snapshot, five_candidates, top_k=3, timeout=1.5)
        queued_probs["cand-0"] = 0.99  # Must not mutate already-returned ChoiceResult

        # AC-ASSERT: MCTS_S04_1 Choice retains min(M, K) candidates sorted by descending probability and breaks ties by original index
        self.assertIsInstance(res_gt, ChoiceResult)
        self.assertEqual(res_gt.ranked_top_k, ("cand-1", "cand-2", "cand-3"))
        self.assertEqual(res_gt.selected_choice, "cand-1")
        self.assertEqual(res_gt.source, "system1")
        self.assertAlmostEqual(res_gt.probabilities["cand-0"], 0.10)
        res_gt.probabilities["cand-1"] = 0.0
        self.assertNotEqual(res_gt.probabilities["cand-1"], 0.45)

        evaluator.queue_choice({"x0": 0.30, "x1": 0.70})
        res_le = adapter.choice("State text for M <= K", ["x0", "x1"], top_k=3)
        self.assertEqual(res_le.ranked_top_k, ("x1", "x0"))
        self.assertEqual(res_le.selected_choice, "x1")

        evaluator.queue_choice({"t0": 0.25, "t1": 0.25, "t2": 0.25, "t3": 0.25})
        res_full_tie = adapter.choice(
            "State text full tie", ["t0", "t1", "t2", "t3"], top_k=3
        )
        self.assertEqual(res_full_tie.ranked_top_k, ("t0", "t1", "t2"))
        self.assertEqual(res_full_tie.selected_choice, "t0")

        evaluator.queue_choice({"p0": 0.40, "p1": 0.30, "p2": 0.40, "p3": 0.30})
        res_partial_tie = adapter.choice(
            "State text partial tie", ["p0", "p1", "p2", "p3"], top_k=3
        )
        self.assertEqual(res_partial_tie.ranked_top_k, ("p0", "p2", "p1"))
        self.assertEqual(res_partial_tie.selected_choice, "p0")

        evaluator.queue_choice({"a_act": 0.50, "m_act": 0.50, "z_act": 0.50})
        res_reverse_tie = adapter.choice(
            "State text reverse-lexical tiebreak",
            ["z_act", "a_act", "m_act"],
            top_k=2,
        )
        self.assertEqual(res_reverse_tie.ranked_top_k, ("z_act", "a_act"))
        self.assertEqual(res_reverse_tie.selected_choice, "z_act")

    def test_MCTS_S04_2_noul_locked_propositions_and_viability_first_priority(
        self,
    ) -> None:
        _record_source(
            self,
            "MCTS_S04_2",
            "system1-request.schema.json proposition consts and FakeFastEvaluator conflicting viability/goal probabilities",
        )
        req_schema = json.loads(
            (SCHEMAS_DIR / "system1-request.schema.json").read_text(encoding="utf-8")
        )
        props = req_schema["properties"]["propositions"]["properties"]
        expected_v_kind = props["viability"]["properties"]["kind"]["const"]
        expected_v_stmt = props["viability"]["properties"]["statement"]["const"]
        expected_g_kind = props["goal_completion"]["properties"]["kind"]["const"]
        expected_g_stmt = props["goal_completion"]["properties"]["statement"]["const"]

        evaluator = FakeFastEvaluator(model="kev-4b", one_question_per_request=True)
        adapter = System1Adapter(
            evaluator,
            model_id="kev-4b",
            viability_fail_threshold=0.10,
            goal_reached_threshold=0.95,
            one_question_per_request=True,
            schema_dir=SCHEMAS_DIR,
        )

        evaluator.queue_noul(0.04, 0.98)
        result = adapter.noul("Current state node under rule compliance check")

        # AC-ASSERT: MCTS_S04_2 Noul proposition constants match schema const verbatim and constraint_violated takes priority over goal_reached
        self.assertEqual(NOUL_VIABILITY_KIND, expected_v_kind)
        self.assertEqual(NOUL_VIABILITY_STATEMENT, expected_v_stmt)
        self.assertEqual(NOUL_GOAL_COMPLETION_KIND, expected_g_kind)
        self.assertEqual(NOUL_GOAL_COMPLETION_STATEMENT, expected_g_stmt)
        self.assertIsInstance(result, NoulResult)
        self.assertEqual(result.outcome, "constraint_violated")
        self.assertTrue(result.early_stop)
        self.assertAlmostEqual(result.viability_probability, 0.04)
        self.assertAlmostEqual(result.goal_probability, 0.98)
        self.assertEqual(result.source, "system1")

        last_call = evaluator.calls[-1]
        self.assertTrue(last_call["one_question_per_request"])
        self.assertEqual(
            last_call["questions"]["viability"]["statement"], expected_v_stmt
        )
        self.assertEqual(
            last_call["questions"]["goal_completion"]["statement"], expected_g_stmt
        )

        evaluator.queue_noul(0.10, 0.99)
        boundary_violated = adapter.noul("Boundary viability equal to threshold")
        self.assertEqual(boundary_violated.outcome, "constraint_violated")
        self.assertTrue(boundary_violated.early_stop)

        with self.assertRaises(ContractViolation):
            System1Adapter(evaluator, one_question_per_request=False)
        cfg_shadow = load_config(
            FIXTURES_DIR / "engine-config" / "valid-shadow.json",
            schema_dir=SCHEMAS_DIR,
        )
        with self.assertRaises(ContractViolation):
            System1Adapter.from_config(
                evaluator, cfg_shadow, one_question_per_request=False
            )

        adapter._one_question_per_request = False  # type: ignore[attr-defined]
        evaluator.queue_noul(0.90, 0.20)
        tampered_res = adapter.noul("Tampered isolation attribute check")
        self.assertEqual(tampered_res.outcome, "continue")
        self.assertIs(evaluator.calls[-1]["one_question_per_request"], True)

        evaluator.queue_raw_response(
            {
                "model": "kev-4b",
                "isolation_mode": "server_packed_rows_batch",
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
                        "noul": 0.20,
                    },
                },
            }
        )
        with self.assertRaises(ContractViolation):
            adapter.noul("Server packed batch isolation violation")

        evaluator.queue_raw_response(
            {
                "model": "kev-4b",
                "isolation_mode": "one_question_per_request",
                "request_count": 1,
                "answers": {
                    "viability": {
                        "question_id": "viability",
                        "type": "noul",
                        "noul": 0.90,
                    },
                    "goal_completion": {
                        "question_id": "goal_completion",
                        "type": "noul",
                        "noul": 0.20,
                    },
                },
            }
        )
        with self.assertRaises(ContractViolation):
            adapter.noul("Mismatched request_count isolation violation")

    def test_MCTS_S04_3_noul_goal_reached_and_continue_outcomes(self) -> None:
        _record_source(
            self,
            "MCTS_S04_3",
            "EngineConfig thresholds and FakeFastEvaluator goal_reached and continue outcomes",
        )
        cfg = load_config(
            FIXTURES_DIR / "engine-config" / "valid-shadow.json",
            schema_dir=SCHEMAS_DIR,
        )
        evaluator = FakeFastEvaluator(model="laya-multilingual")
        adapter = System1Adapter.from_config(
            evaluator, cfg, schema_dir=SCHEMAS_DIR
        )

        evaluator.queue_noul(0.96, 0.97)
        goal_res = adapter.noul(
            "State completed goal", model_id="laya-multilingual"
        )

        evaluator.queue_noul(0.94, 0.20)
        cont_res = adapter.noul("State compliant and still progressing")

        # AC-ASSERT: MCTS_S04_3 Noul classifies compliant goal_reached and continue outcomes with exact applied_thresholds
        self.assertEqual(goal_res.outcome, "goal_reached")
        self.assertTrue(goal_res.early_stop)
        self.assertEqual(
            goal_res.applied_thresholds,
            {
                "viability_fail_threshold": 0.1,
                "goal_reached_threshold": 0.95,
            },
        )
        self.assertEqual(cont_res.outcome, "continue")
        self.assertFalse(cont_res.early_stop)
        self.assertEqual(
            cont_res.applied_thresholds,
            {
                "viability_fail_threshold": 0.1,
                "goal_reached_threshold": 0.95,
            },
        )
        goal_res.applied_thresholds["viability_fail_threshold"] = 0.45
        self.assertEqual(cont_res.applied_thresholds["viability_fail_threshold"], 0.1)

        evaluator.queue_raw_response(
            {
                "model": cfg.system1.model_id,
                "isolation_mode": "one_question_per_request",
                "request_count": 2,
                "answers": {
                    "viability": {
                        "question_id": "viability",
                        "type": "noul",
                        "noul": 0.96,
                        "probabilities": {"false": 0.04, "true": 0.96},
                    },
                    "goal_completion": {
                        "question_id": "goal_completion",
                        "type": "noul",
                        "noul": 0.97,
                        "probabilities": {"false": 0.03, "true": 0.97},
                    },
                },
                "wall_latency_ms": 8.5,
            }
        )
        normalized_noul = adapter.noul("Normalized KevClient-style noul response")
        self.assertEqual(normalized_noul.outcome, "goal_reached")
        self.assertAlmostEqual(normalized_noul.latency_ms, 8.5)

    def test_MCTS_S04_4_score_accepts_inclusive_bounds_one_to_ten(self) -> None:
        _record_source(
            self,
            "MCTS_S04_4",
            "FakeFastEvaluator inclusive boundary scores 1.0, 10.0, and midpoint 5.5",
        )
        evaluator = FakeFastEvaluator(model="laya-multilingual")
        adapter = System1Adapter(
            evaluator, model_id="laya-multilingual", schema_dir=SCHEMAS_DIR
        )

        evaluator.queue_score(1.0)
        low_res = adapter.score("Lowest compliant score state")

        evaluator.queue_score(10.0)
        high_res = adapter.score("Highest compliant score state")

        evaluator.queue_score(5.5)
        mid_res = adapter.score("Midpoint compliant score state")

        # AC-ASSERT: MCTS_S04_4 Score accepts inclusive [1.0, 10.0] bounds and normalizes linearly to [0.0, 1.0]
        self.assertIsInstance(low_res, ScoreResult)
        self.assertAlmostEqual(low_res.score, 1.0)
        self.assertAlmostEqual(low_res.normalized_value, 0.0)
        self.assertIsInstance(high_res, ScoreResult)
        self.assertAlmostEqual(high_res.score, 10.0)
        self.assertAlmostEqual(high_res.normalized_value, 1.0)
        self.assertAlmostEqual(mid_res.score, 5.5)
        self.assertAlmostEqual(mid_res.normalized_value, 0.5)
        self.assertEqual(mid_res.source, "system1")

        evaluator.queue_raw_response(
            {
                "model": "laya-multilingual",
                "answers": {
                    "score": {
                        "question_id": "score",
                        "type": "score",
                        "score": 7.2,
                        "probabilities": {"7": 0.8, "8": 0.2},
                    }
                },
                "server_latency_ms": 6.25,
            }
        )
        normalized_score = adapter.score("Normalized KevClient-style score response")
        self.assertAlmostEqual(normalized_score.score, 7.2)
        self.assertAlmostEqual(normalized_score.normalized_value, (7.2 - 1.0) / 9.0)
        self.assertAlmostEqual(normalized_score.latency_ms, 6.25)

    def test_MCTS_S04_5_score_out_of_range_or_non_finite_fails_closed(self) -> None:
        _record_source(
            self,
            "MCTS_S04_5",
            "FakeFastEvaluator injected out-of-range, non-finite, boolean, and non-numeric scores",
        )
        evaluator = FakeFastEvaluator(model="kev-4b")
        adapter = System1Adapter(evaluator, model_id="kev-4b", schema_dir=SCHEMAS_DIR)

        invalid_scores: List[Any] = [
            0.99,
            10.01,
            -1.0,
            float("nan"),
            float("inf"),
            float("-inf"),
            True,
            False,
            "7.0",
            None,
            {},
        ]

        # AC-ASSERT: MCTS_S04_5 Score rejects out-of-range, NaN/Inf, bool, and non-numeric values fail-closed with ContractViolation
        for bad_score in invalid_scores:
            evaluator.queue_score(bad_score)
            with self.assertRaises(ContractViolation, msg=f"bad_score={bad_score!r}"):
                adapter.score("State under fail-closed score validation")

    def test_MCTS_S04_6_rejects_malformed_request_and_response_contracts(self) -> None:
        _record_source(
            self,
            "MCTS_S04_6",
            "Malformed request payloads, missing/unknown response contracts, and transport error translation",
        )
        evaluator = FakeFastEvaluator(model="kev-4b")
        adapter = System1Adapter(evaluator, model_id="kev-4b", schema_dir=SCHEMAS_DIR)

        # AC-ASSERT: MCTS_S04_6 malformed requests, malformed/mismatched responses, and schema helper violations raise ContractViolation
        with self.assertRaises(ContractViolation):
            adapter.score("Valid state text", model_id="unknown-model")
        with self.assertRaises(ContractViolation):
            adapter.score("")
        with self.assertRaises(ContractViolation):
            adapter.score("   ")
        with self.assertRaises(ContractViolation):
            adapter.choice("Valid state text", [], top_k=1)
        with self.assertRaises(ContractViolation):
            adapter.choice("Valid state text", ["a", "a"], top_k=1)
        with self.assertRaises(ContractViolation):
            adapter.choice("Valid state text", ["a", "b"], top_k=0)

        malformed_responses: List[Any] = [
            None,
            {"model": "kev-4b"},
            {"model": "kev-4b", "answers": {}},
            {
                "model": "unknown-model",
                "answers": {"score": {"question_id": "score", "type": "score", "score": 5.0}},
            },
            {
                "model": "kev-0.8b",
                "answers": {"score": {"question_id": "score", "type": "score", "score": 5.0}},
            },
            {
                "model": "kev-4b",
                "ok": False,
                "answers": {"score": {"question_id": "score", "type": "score", "score": 5.0}},
            },
        ]
        for raw_payload in malformed_responses:
            evaluator.queue_raw_response(raw_payload)
            with self.assertRaises(ContractViolation, msg=f"raw_payload={raw_payload!r}"):
                adapter.score("Valid state text for malformed response check")

        evaluator.queue_choice({"a": 0.5})
        with self.assertRaises(ContractViolation):
            adapter.choice("Valid state text", ["a", "b"], top_k=1)

        evaluator.queue_choice({"a": 0.5, "b": 0.5, "extra": 0.1})
        with self.assertRaises(ContractViolation):
            adapter.choice("Valid state text", ["a", "b"], top_k=1)

        evaluator.queue_noul(True, 0.5)
        with self.assertRaises(ContractViolation):
            adapter.noul("Valid state text")

        with self.assertRaises(ContractViolation):
            adapter.validate_request({"schema_version": 1, "primitive": "score"})
        with self.assertRaises(ContractViolation):
            adapter.validate_response({"schema_version": 1, "primitive": "score"})

        evaluator.queue_exception(TimeoutError("loopback timeout"))
        with self.assertRaises(System1Unavailable):
            adapter.score("Valid state text for timeout translation")

        timeout_client = _TimeoutAwareClient()
        timeout_adapter = System1Adapter(
            timeout_client, model_id="kev-4b", schema_dir=SCHEMAS_DIR
        )
        res = timeout_adapter.score("State with timeout forwarding", timeout=0.75)
        self.assertAlmostEqual(res.score, 7.0)
        self.assertEqual(timeout_client.received_timeouts, [0.75])

        evaluator.queue_raw_response(
            {
                "model": "kev-4b",
                "answers": {
                    "choice": {
                        "type": "score",
                        "score": 8,
                        "probabilities": {"1": 0.1, "2": 0.9},
                    }
                },
            }
        )
        with self.assertRaises(ContractViolation):
            adapter.choice("Valid state", ["1", "2"], top_k=1)

        evaluator.queue_raw_response(
            {
                "model": "kev-4b",
                "answers": {
                    "viability": {
                        "question_id": "viability",
                        "type": "choice",
                        "choice": "true",
                        "probabilities": {"true": 0.9},
                    },
                    "goal_completion": {
                        "question_id": "goal_completion",
                        "type": "noul",
                        "noul": 0.2,
                    },
                },
            }
        )
        with self.assertRaises(ContractViolation):
            adapter.noul("Valid state")

        evaluator.queue_raw_response(
            {
                "model": "kev-4b",
                "answers": {
                    "score": {
                        "question_id": "score",
                        "type": "noul",
                        "noul": 0.8,
                    }
                },
            }
        )
        with self.assertRaises(ContractViolation):
            adapter.score("Valid state")

        invalid_latency_payloads: List[Dict[str, Any]] = [
            {
                "model": "kev-4b",
                "latency_ms": -1.0,
                "answers": {
                    "score": {"question_id": "score", "type": "score", "score": 7.0}
                },
            },
            {
                "model": "kev-4b",
                "latency_ms": 10**400,
                "answers": {
                    "score": {"question_id": "score", "type": "score", "score": 7.0}
                },
            },
            {
                "model": "kev-4b",
                "wall_latency_ms": 10**400,
                "answers": {
                    "score": {"question_id": "score", "type": "score", "score": 7.0}
                },
            },
            {
                "model": "kev-4b",
                "server_latency_ms": 10**400,
                "answers": {
                    "score": {"question_id": "score", "type": "score", "score": 7.0}
                },
            },
        ]
        for bad_latency_payload in invalid_latency_payloads:
            evaluator.queue_raw_response(bad_latency_payload)
            with self.assertRaises(ContractViolation):
                adapter.score("Valid state for invalid latency check")


if __name__ == "__main__":
    unittest.main()
