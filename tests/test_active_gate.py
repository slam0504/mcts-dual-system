from __future__ import annotations

import ast
import contextvars
import functools
import io
import json
import operator
import os
import subprocess
import sys
import threading
import time
import types
import unittest
import urllib.request
import weakref
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, List, Optional

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
SCHEMAS_DIR = REPO_ROOT / "schemas"
TESTS_DIR = Path(__file__).resolve().parent

if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

import helpers
from mcts_engine import active_gate, config as config_mod
from mcts_engine.active_gate import (
    MAX_ACTIVE_ABSTAIN_RATE,
    MAX_ACTIVE_ECE,
    ActiveGateDecision,
    RuntimeVersionTuple,
    assert_active_gate,
    compute_config_fingerprint,
    evaluate_active_gate,
)
from mcts_engine.adapter import System1Adapter
from mcts_engine.config import MAX_ECE_THRESHOLD, EngineConfig, load_config
from mcts_engine.engine import ActionRoutedFastEvaluator, DecisionEngine, StepClock
from mcts_engine.errors import ContractViolation
from mcts_engine.fake_evaluator import FakeFastEvaluator, _QueuedEntry
from mcts_engine.generators import RecordingFinalExecutor, ScriptedPolicyGenerator
from mcts_engine.local_llm_server import LocalChatServer
from mcts_engine.models import Candidate, ChoiceResult, NoulResult, ScoreResult
from mcts_engine.overlay import PRIVATE_DIR_ENV
from mcts_engine.rollback import (
    MODE_ACTIVE,
    MODE_L2_ONLY,
    MODE_SHADOW,
    ROLLBACK_ENV_VAR,
    RollbackSwitch,
    System1CallCounter,
)
from mcts_engine.transport import HttpSystemOneTransport, KevClientBridge

_R5_GLOBAL_HIDDEN_CLIENT: Optional[FakeFastEvaluator] = None
_R7_GLOBAL_NESTED_MOD: Optional[types.ModuleType] = None


def _make_config(
    *,
    mode: str = MODE_ACTIVE,
    model_id: str = "kev-4b",
    ece_max: float = 0.05,
    max_iterations: int = 1,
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
            "ucb1_c": 1.414,
            "top_k": 2,
        },
        "early_stopping": {
            "viability_fail_threshold": 0.10,
            "goal_reached_threshold": 0.95,
        },
        "system1": {
            "model_id": model_id,
        },
        "latency_budget": {
            "per_round_ms": 1500,
            "full_run_max_seconds": 10.0,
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
            **shadow_flags,
            "calibration_gate": {
                "ece_max": ece_max,
            },
        },
        "overlay": {
            "private_dir_env": PRIVATE_DIR_ENV,
            "on_unavailable": "fail_closed",
        },
    }
    return load_config(raw, schema_dir=SCHEMAS_DIR)


def _valid_tuple(
    cfg: Optional[EngineConfig] = None,
    *,
    dataset_fingerprint: str = "ds-pin-abc123",
) -> RuntimeVersionTuple:
    eff_cfg = _make_config() if cfg is None else cfg
    return RuntimeVersionTuple(
        model_version=eff_cfg.system1.model_id,
        config_fingerprint=compute_config_fingerprint(eff_cfg),
        dataset_fingerprint=dataset_fingerprint,
    )


def _valid_report(
    vt: RuntimeVersionTuple,
    **overrides: Any,
) -> Dict[str, Any]:
    data: Dict[str, Any] = {
        "schema_version": 1,
        "model_version": vt.model_version,
        "config_fingerprint": vt.config_fingerprint,
        "dataset_fingerprint": vt.dataset_fingerprint,
        "sample_count": 20,
        "ece": 0.03,
        "abstain_rate": 0.20,
        "abstain_count": 4,
        "abstain_denominator": 20,
        "post_fallback_calls": 0,
        "human_approved": True,
        "can_promote": True,
        "recommendation": "promote",
    }
    data.update(overrides)
    return data


def _valid_approval(
    vt: RuntimeVersionTuple,
    **overrides: Any,
) -> Dict[str, Any]:
    data: Dict[str, Any] = {
        "model_version": vt.model_version,
        "config_fingerprint": vt.config_fingerprint,
        "dataset_fingerprint": vt.dataset_fingerprint,
        "approved": True,
        "approved_by": "reviewer-alice",
        "approval_ref": "APR-2026-001",
    }
    data.update(overrides)
    return data


@dataclass(frozen=True)
class _ObjReport:
    model_version: str
    config_fingerprint: str
    dataset_fingerprint: str
    sample_count: int
    ece: float
    abstain_rate: float
    post_fallback_calls: int


@dataclass(frozen=True)
class _ObjApproval:
    model_version: str
    config_fingerprint: str
    dataset_fingerprint: str
    approved: bool
    approved_by: str


def _run_cli(
    args: List[str],
    *,
    cwd: Path,
    private_dir: Path,
) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONPATH"] = str(SRC_DIR)
    env[PRIVATE_DIR_ENV] = str(private_dir)
    env["MCTS_SYSTEM2_API_KEY"] = "test-active-gate-cred"
    env[ROLLBACK_ENV_VAR] = "1"
    return subprocess.run(
        [sys.executable, "-B", "-m", "mcts_engine", *args],
        cwd=str(cwd),
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )


class ActiveGatePurityAndConstantsTests(unittest.TestCase):
    """Verify UC-8 pure module invariants and unrelaxed MAX_ECE_THRESHOLD."""

    def test_max_ece_threshold_is_unchanged(self) -> None:
        self.assertEqual(MAX_ECE_THRESHOLD, 0.05)
        self.assertEqual(config_mod.MAX_ECE_THRESHOLD, 0.05)
        self.assertEqual(MAX_ACTIVE_ECE, 0.05)
        self.assertEqual(MAX_ACTIVE_ABSTAIN_RATE, 0.35)

    def test_active_gate_module_has_no_io_or_env_imports(self) -> None:
        mod_path = SRC_DIR / "mcts_engine" / "active_gate.py"
        tree = ast.parse(mod_path.read_text(encoding="utf-8"), filename=str(mod_path))
        forbidden = {
            "os",
            "sys",
            "pathlib",
            "io",
            "subprocess",
            "sqlite3",
            "tempfile",
            "urllib",
            "socket",
            "shutil",
        }
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imported.add(alias.name.split(".", 1)[0])
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split(".", 1)[0])
        self.assertEqual(imported & forbidden, set())

    def test_config_fingerprint_is_deterministic_and_sensitive_to_changes(self) -> None:
        cfg_a = _make_config(mode=MODE_ACTIVE, model_id="kev-4b", ece_max=0.04)
        cfg_b = _make_config(mode=MODE_ACTIVE, model_id="kev-4b", ece_max=0.04)
        cfg_c = _make_config(mode=MODE_ACTIVE, model_id="kev-4b", ece_max=0.05)
        cfg_d = _make_config(mode=MODE_ACTIVE, model_id="kev-0.8b", ece_max=0.04)
        fp_a = compute_config_fingerprint(cfg_a)
        self.assertEqual(len(fp_a), 64)
        self.assertEqual(fp_a, compute_config_fingerprint(cfg_b))
        self.assertNotEqual(fp_a, compute_config_fingerprint(cfg_c))
        self.assertNotEqual(fp_a, compute_config_fingerprint(cfg_d))
        with self.assertRaises(ContractViolation):
            compute_config_fingerprint({"schema_version": 1})  # type: ignore[arg-type]


class ActiveGateEvaluationTests(unittest.TestCase):
    """BDD/TDD unit tests covering Contract C4 acceptance and rejection matrices."""

    def test_all_compliant_allows_active_gate_including_exact_boundaries(self) -> None:
        vt = _valid_tuple()
        decision = evaluate_active_gate(
            _valid_report(
                vt,
                ece=0.05,
                abstain_rate=0.35,
                abstain_count=7,
                abstain_denominator=20,
                post_fallback_calls=0,
            ),
            _valid_approval(vt),
            vt,
        )
        self.assertIsInstance(decision, ActiveGateDecision)
        self.assertTrue(decision.allowed)
        self.assertEqual(decision.reasons, ())
        assert_active_gate(
            _valid_report(
                vt,
                ece=Decimal("0.05"),
                abstain_rate=Decimal("0.35"),
                abstain_count=7,
                abstain_total=20,
                post_fallback_calls=0,
            ),
            _valid_approval(vt),
            vt,
        )

        # Compatibility with object inputs, nested version_tuple, derived abstain_rate, and system1_calls_after_rollback.
        obj_report = _ObjReport(
            model_version=vt.model_version,
            config_fingerprint=vt.config_fingerprint,
            dataset_fingerprint=vt.dataset_fingerprint,
            sample_count=10,
            ece=0.0,
            abstain_rate=0.0,
            post_fallback_calls=0,
        )
        obj_approval = _ObjApproval(
            model_version=vt.model_version,
            config_fingerprint=vt.config_fingerprint,
            dataset_fingerprint=vt.dataset_fingerprint,
            approved=True,
            approved_by="ops-lead",
        )
        self.assertTrue(evaluate_active_gate(obj_report, obj_approval, vt).allowed)

        nested_report = {
            "version_tuple": vt.to_dict(),
            "sample_count": 10,
            "ece": 0.02,
            "abstain_count": 1,
            "abstain_denominator": 3,
            "system1_calls_after_rollback": 0,
        }
        nested_approval = {
            "version_tuple": vt,
            "approved": True,
            "approved_by": "ops-lead",
        }
        self.assertTrue(
            evaluate_active_gate(nested_report, nested_approval, vt.to_dict()).allowed
        )

    def test_thresholds_cannot_be_relaxed_above_c4_ceilings(self) -> None:
        vt = _valid_tuple()
        dec_ece = evaluate_active_gate(
            _valid_report(vt, ece=0.051),
            _valid_approval(vt),
            vt,
            ece_max=0.20,
        )
        self.assertFalse(dec_ece.allowed)
        dec_abstain = evaluate_active_gate(
            _valid_report(vt, abstain_rate=0.351, abstain_count=351, abstain_denominator=1000),
            _valid_approval(vt),
            vt,
            max_abstain_rate=0.90,
        )
        self.assertFalse(dec_abstain.allowed)
        for bad_kw in (
            {"ece_max": float("nan")},
            {"ece_max": float("inf")},
            {"ece_max": -0.01},
            {"ece_max": True},
            {"ece_max": "0.05"},
            {"max_abstain_rate": float("nan")},
            {"max_abstain_rate": -0.1},
            {"max_abstain_rate": False},
        ):
            with self.subTest(bad_kw=bad_kw):
                self.assertFalse(
                    evaluate_active_gate(
                        _valid_report(vt), _valid_approval(vt), vt, **bad_kw
                    ).allowed
                )

    def test_missing_inputs_rejected(self) -> None:
        vt = _valid_tuple()
        cases = (
            ("missing_report", None, _valid_approval(vt), vt),
            ("missing_approval", _valid_report(vt), None, vt),
            ("missing_current", _valid_report(vt), _valid_approval(vt), None),
            ("scalar_report", "ok", _valid_approval(vt), vt),
            ("list_approval", _valid_report(vt), [], vt),
            ("scalar_current", _valid_report(vt), _valid_approval(vt), "v1"),
        )
        for label, rep, app, cur in cases:
            with self.subTest(case=label):
                dec = evaluate_active_gate(rep, app, cur)
                self.assertFalse(dec.allowed)
                self.assertTrue(len(dec.reasons) >= 1)
                with self.assertRaises(ContractViolation):
                    assert_active_gate(rep, app, cur)

    def test_three_way_version_tuple_mismatches_rejected(self) -> None:
        cur = _valid_tuple(dataset_fingerprint="ds-current")
        other_model = RuntimeVersionTuple(
            model_version="kev-0.8b",
            config_fingerprint=cur.config_fingerprint,
            dataset_fingerprint=cur.dataset_fingerprint,
        )
        other_cfg = RuntimeVersionTuple(
            model_version=cur.model_version,
            config_fingerprint="f" * 64,
            dataset_fingerprint=cur.dataset_fingerprint,
        )
        other_ds = RuntimeVersionTuple(
            model_version=cur.model_version,
            config_fingerprint=cur.config_fingerprint,
            dataset_fingerprint="ds-stale",
        )
        cases = (
            ("report_vs_approval_model", _valid_report(other_model), _valid_approval(cur), cur),
            ("approval_vs_current_config", _valid_report(cur), _valid_approval(other_cfg), cur),
            ("report_and_approval_stale_vs_current_ds", _valid_report(other_ds), _valid_approval(other_ds), cur),
            ("report_vs_current_ds", _valid_report(other_ds), _valid_approval(cur), cur),
            (
                "nested_and_flat_conflict",
                _valid_report(cur, version_tuple=other_ds.to_dict()),
                _valid_approval(cur),
                cur,
            ),
            (
                "blank_model_version",
                _valid_report(RuntimeVersionTuple("   ", cur.config_fingerprint, cur.dataset_fingerprint)),
                _valid_approval(RuntimeVersionTuple("   ", cur.config_fingerprint, cur.dataset_fingerprint)),
                RuntimeVersionTuple("   ", cur.config_fingerprint, cur.dataset_fingerprint),
            ),
            (
                "whitespace_padded_dataset_fp",
                _valid_report(cur, dataset_fingerprint=f" {cur.dataset_fingerprint}"),
                _valid_approval(cur),
                cur,
            ),
            (
                "missing_config_fp_in_approval",
                _valid_report(cur),
                {k: v for k, v in _valid_approval(cur).items() if k != "config_fingerprint"},
                cur,
            ),
            (
                "non_str_version_field",
                _valid_report(cur, model_version=123),
                _valid_approval(cur),
                cur,
            ),
        )
        for label, rep, app, ct in cases:
            with self.subTest(case=label):
                dec = evaluate_active_gate(rep, app, ct)
                self.assertFalse(dec.allowed)
                with self.assertRaises(ContractViolation):
                    assert_active_gate(rep, app, ct)

    def test_invalid_numbers_types_missing_fields_and_empty_samples_rejected(self) -> None:
        vt = _valid_tuple()
        bad_reals: List[Any] = [
            float("nan"),
            float("inf"),
            float("-inf"),
            Decimal("NaN"),
            Decimal("sNaN"),
            Decimal("Inf"),
            Decimal("-Inf"),
            Decimal("1e1000"),
            10**400,
            -(10**400),
            10**5000,
            -(10**5000),
            True,
            False,
            "0.01",
            None,
            -0.01,
            1.01,
            [],
        ]
        for bad in bad_reals:
            with self.subTest(field="ece", bad=type(bad).__name__):
                self.assertFalse(
                    evaluate_active_gate(
                        _valid_report(vt, ece=bad), _valid_approval(vt), vt
                    ).allowed
                )
            with self.subTest(field="abstain_rate", bad=type(bad).__name__):
                rep = _valid_report(vt, abstain_rate=bad)
                rep.pop("abstain_count", None)
                rep.pop("abstain_denominator", None)
                self.assertFalse(
                    evaluate_active_gate(rep, _valid_approval(vt), vt).allowed
                )

        # Tiny positive Decimal must not DoS or raise OverflowError / InvalidOperation.
        tiny_ok = evaluate_active_gate(
            _valid_report(
                vt,
                ece=Decimal("1e-100000"),
                abstain_rate=Decimal("1e-100000"),
                abstain_count=0,
                abstain_denominator=100,
            ),
            _valid_approval(vt),
            vt,
        )
        self.assertTrue(tiny_ok.allowed)

        # Strict threshold boundary rejections and precision safety.
        threshold_bad = (
            ("ece_gt_0.05", {"ece": 0.0501}),
            ("ece_decimal_gt_0.05", {"ece": Decimal("0.050000000000000001")}),
            ("abstain_gt_0.35", {"abstain_rate": 0.3501, "abstain_count": 3501, "abstain_denominator": 10000}),
            ("abstain_decimal_gt_0.35", {"abstain_rate": Decimal("0.350000000000000001"), "abstain_count": 7, "abstain_denominator": 20}),
            ("abstain_mismatch_rate_vs_count", {"abstain_rate": 0.10, "abstain_count": 8, "abstain_denominator": 10}),
            ("abstain_round_down_bypass", {"abstain_rate": 0.35, "abstain_count": 351, "abstain_denominator": 1000}),
            ("abstain_denom_zero", {"abstain_count": 0, "abstain_denominator": 0}),
            ("abstain_total_zero", {"abstain_count": 0, "abstain_total": 0}),
            ("abstain_denom_negative", {"abstain_count": 0, "abstain_denominator": -5}),
            ("abstain_denom_bool", {"abstain_count": 0, "abstain_denominator": True}),
            ("abstain_denom_float", {"abstain_count": 0, "abstain_denominator": 10.0}),
            ("abstain_count_without_denom", {"abstain_count": 1, "abstain_denominator": None}),
            ("abstain_count_gt_denom", {"abstain_count": 11, "abstain_denominator": 10}),
            ("abstain_denom_total_conflict", {"abstain_count": 1, "abstain_denominator": 10, "abstain_total": 20}),
            ("post_fallback_nonzero", {"post_fallback_calls": 1}),
            ("post_fallback_negative", {"post_fallback_calls": -1}),
            ("post_fallback_bool", {"post_fallback_calls": False}),
            ("post_fallback_float", {"post_fallback_calls": 0.0}),
            ("post_fallback_str", {"post_fallback_calls": "0"}),
            ("calls_after_rb_nonzero", {"system1_calls_after_rollback": 1}),
            ("calls_after_rb_conflict", {"post_fallback_calls": 0, "system1_calls_after_rollback": 2}),
            ("sample_count_zero", {"sample_count": 0}),
            ("sample_count_negative", {"sample_count": -1}),
            ("sample_count_bool", {"sample_count": True}),
            ("sample_count_float", {"sample_count": 10.0}),
            ("sample_count_str", {"sample_count": "10"}),
            ("can_promote_false", {"can_promote": False}),
            ("can_promote_int", {"can_promote": 1}),
            ("recommendation_hold", {"recommendation": "hold"}),
            ("recommendation_none", {"recommendation": None}),
            ("human_approved_false", {"human_approved": False}),
            ("human_approved_int", {"human_approved": 1}),
        )
        for label, overrides in threshold_bad:
            with self.subTest(case=label):
                rep = _valid_report(vt, **overrides)
                if overrides.get("abstain_denominator") is None and "abstain_denominator" in overrides:
                    del rep["abstain_denominator"]
                self.assertFalse(
                    evaluate_active_gate(rep, _valid_approval(vt), vt).allowed
                )

        # Missing required fields in report.
        for missing_key in ("ece", "sample_count", "post_fallback_calls"):
            rep = _valid_report(vt)
            del rep[missing_key]
            with self.subTest(missing_report_field=missing_key):
                self.assertFalse(
                    evaluate_active_gate(rep, _valid_approval(vt), vt).allowed
                )
        rep_no_abstain = _valid_report(vt)
        for key in ("abstain_rate", "abstain_count", "abstain_denominator"):
            del rep_no_abstain[key]
        self.assertFalse(
            evaluate_active_gate(rep_no_abstain, _valid_approval(vt), vt).allowed
        )

        # Approval record rejections.
        for bad_app in (
            _valid_approval(vt, approved=False),
            _valid_approval(vt, approved=1),
            _valid_approval(vt, approved="true"),
            _valid_approval(vt, approved=None),
            _valid_approval(vt, approved_by=""),
            _valid_approval(vt, approved_by="   "),
            _valid_approval(vt, approved_by=None),
            _valid_approval(vt, approved_by="alice "),
            _valid_approval(vt, approval_ref=""),
            _valid_approval(vt, approval_ref=123),
            {k: v for k, v in _valid_approval(vt).items() if k != "approved"},
            {k: v for k, v in _valid_approval(vt).items() if k != "approved_by"},
        ):
            with self.subTest(bad_approval=bad_app):
                self.assertFalse(
                    evaluate_active_gate(_valid_report(vt), bad_app, vt).allowed
                )


class EngineAndCliActiveGateTests(unittest.TestCase):
    """Verify engine.py (init + both run() defense-in-depth points) and __main__.py CLI."""

    def _deps(self) -> tuple:
        policy = ScriptedPolicyGenerator(
            {
                "root": [
                    Candidate(action_id="a1", description="step [goal_reached]", probability=0.9),
                ]
            }
        )
        executor = RecordingFinalExecutor()
        s1 = FakeFastEvaluator(model="kev-4b")
        return policy, executor, s1

    def test_engine_blocks_active_mode_even_when_require_promotion_gate_is_false(self) -> None:
        cfg = _make_config(mode=MODE_ACTIVE, ece_max=0.04)
        vt = _valid_tuple(cfg)
        policy, executor, s1 = self._deps()

        # No silent bypass even with require_promotion_gate=False.
        with self.assertRaises(ContractViolation):
            DecisionEngine(cfg, policy, executor, system1_client=s1, require_promotion_gate=False)

        # Missing approval or missing runtime tuple -> rejected.
        with self.assertRaises(ContractViolation):
            DecisionEngine(
                cfg,
                policy,
                executor,
                system1_client=s1,
                promotion_report=_valid_report(vt),
                runtime_version_tuple=vt,
            )
        with self.assertRaises(ContractViolation):
            DecisionEngine(
                cfg,
                policy,
                executor,
                system1_client=s1,
                promotion_report=_valid_report(vt),
                approval_record=_valid_approval(vt),
            )

        # Spoofed runtime_version_tuple mismatched against live config -> rejected.
        other_cfg = _make_config(mode=MODE_ACTIVE, ece_max=0.05)
        spoofed_vt = _valid_tuple(other_cfg)
        with self.assertRaises(ContractViolation):
            DecisionEngine(
                cfg,
                policy,
                executor,
                system1_client=s1,
                promotion_report=_valid_report(spoofed_vt),
                approval_record=_valid_approval(spoofed_vt),
                runtime_version_tuple=spoofed_vt,
            )

        # Compliant via dataset_fingerprint helper or explicit runtime_version_tuple -> allowed.
        engine = DecisionEngine(
            cfg,
            policy,
            executor,
            system1_client=s1,
            env={ROLLBACK_ENV_VAR: "1"},
            promotion_report=_valid_report(vt),
            approval_record=_valid_approval(vt),
            dataset_fingerprint=vt.dataset_fingerprint,
            schema_dir=SCHEMAS_DIR,
        )
        res = engine.run("Finish task", tree_id="tree-active-ok")
        self.assertEqual(res.effective_mode, MODE_ACTIVE)
        self.assertTrue(res.viable)

        # Defense-in-depth Point 1 in engine.run(): post-init mutation before remote_evaluator creation.
        mut_report_1 = _valid_report(vt)
        mut_s1_1 = FakeFastEvaluator(model="kev-4b")
        eng_1 = DecisionEngine(
            cfg,
            policy,
            executor,
            system1_client=mut_s1_1,
            env={ROLLBACK_ENV_VAR: "1"},
            promotion_report=mut_report_1,
            approval_record=_valid_approval(vt),
            runtime_version_tuple=vt,
            schema_dir=SCHEMAS_DIR,
        )
        mut_report_1["ece"] = 0.09
        with self.assertRaises(ContractViolation):
            eng_1.run("Blocked at run entry", tree_id="tree-active-block-1")
        self.assertEqual(len(mut_s1_1.calls), 0)

        # Defense-in-depth Point 2 in engine.run(): mutation during policy generation before evaluate_round.
        mut_approval_2 = _valid_approval(vt)
        mut_s1_2 = FakeFastEvaluator(model="kev-4b")

        def _mutate_during_policy(_snap: Any, _temp: float) -> List[Candidate]:
            mut_approval_2["approved"] = False
            return [Candidate(action_id="a1", description="step", probability=0.9)]

        eng_2 = DecisionEngine(
            cfg,
            ScriptedPolicyGenerator(callback=_mutate_during_policy),
            executor,
            system1_client=mut_s1_2,
            env={ROLLBACK_ENV_VAR: "1"},
            promotion_report=_valid_report(vt),
            approval_record=mut_approval_2,
            runtime_version_tuple=vt,
            schema_dir=SCHEMAS_DIR,
        )
        with self.assertRaises(ContractViolation):
            eng_2.run("Blocked before evaluate_round", tree_id="tree-active-block-2")
        self.assertEqual(len(mut_s1_2.calls), 0)

    def test_engine_accepts_pure_c4_report_without_human_approved_and_rejects_bad_flag(
        self,
    ) -> None:
        cfg = _make_config(mode=MODE_ACTIVE, ece_max=0.04)
        vt = _valid_tuple(cfg)
        policy, executor, s1 = self._deps()
        approval = _valid_approval(vt)

        # (a) Pure C4 calibration_report omitting human_approved -> accepted consistently with evaluate_active_gate.
        c4_report = _valid_report(vt)
        c4_report.pop("human_approved", None)
        self.assertTrue(evaluate_active_gate(c4_report, approval, vt, ece_max=0.04).allowed)

        engine = DecisionEngine(
            cfg,
            policy,
            executor,
            system1_client=s1,
            env={ROLLBACK_ENV_VAR: "1"},
            promotion_report=c4_report,
            approval_record=approval,
            runtime_version_tuple=vt,
            schema_dir=SCHEMAS_DIR,
        )
        res = engine.run("Finish task without report human_approved", tree_id="tree-c4-no-flag")
        self.assertEqual(res.effective_mode, MODE_ACTIVE)
        self.assertTrue(res.viable)

        # (b) Explicit human_approved=False or non-bool (1) on report -> still strictly rejected.
        for bad_flag in (False, 1):
            with self.subTest(human_approved=bad_flag):
                bad_report = dict(c4_report, human_approved=bad_flag)
                with self.assertRaises(ContractViolation):
                    DecisionEngine(
                        cfg,
                        policy,
                        executor,
                        system1_client=s1,
                        env={ROLLBACK_ENV_VAR: "1"},
                        promotion_report=bad_report,
                        approval_record=approval,
                        runtime_version_tuple=vt,
                        schema_dir=SCHEMAS_DIR,
                    )

    def test_engine_rejects_mismatched_system1_adapter_or_client_model_with_zero_calls(
        self,
    ) -> None:
        cfg = _make_config(mode=MODE_ACTIVE, model_id="kev-4b", ece_max=0.04)
        vt = _valid_tuple(cfg)
        report = _valid_report(vt)
        approval = _valid_approval(vt)
        policy, executor, _ = self._deps()

        # (a1) Real System1Adapter built with kev-0.8b while config/report/approval/tuple are kev-4b -> rejected at __init__ with 0 calls.
        s1_adapter_client_4b = FakeFastEvaluator(model="kev-4b")
        bad_adapter = System1Adapter(s1_adapter_client_4b, model_id="kev-0.8b")
        with self.assertRaises(ContractViolation) as ctx_adapter:
            DecisionEngine(
                cfg,
                policy,
                executor,
                system1_adapter=bad_adapter,
                env={ROLLBACK_ENV_VAR: "1"},
                promotion_report=report,
                approval_record=approval,
                runtime_version_tuple=vt,
                schema_dir=SCHEMAS_DIR,
            )
        self.assertIn("runtime_system1_model_mismatch", str(ctx_adapter.exception))
        self.assertEqual(len(s1_adapter_client_4b.calls), 0)

        # Real System1Adapter with matching model_id but underlying kev-0.8b client -> rejected at __init__ with 0 calls.
        s1_underlying_08b = FakeFastEvaluator(model="kev-0.8b")
        bad_inner_adapter = System1Adapter(s1_underlying_08b, model_id="kev-4b")
        with self.assertRaises(ContractViolation) as ctx_inner:
            DecisionEngine(
                cfg,
                policy,
                executor,
                system1_adapter=bad_inner_adapter,
                env={ROLLBACK_ENV_VAR: "1"},
                promotion_report=report,
                approval_record=approval,
                runtime_version_tuple=vt,
                schema_dir=SCHEMAS_DIR,
            )
        self.assertIn("runtime_system1_model_mismatch", str(ctx_inner.exception))
        self.assertEqual(len(s1_underlying_08b.calls), 0)

        # System1Adapter with empty or missing model identifier -> rejected at __init__ with 0 calls.
        empty_client = FakeFastEvaluator(model="kev-4b")
        empty_adapter = System1Adapter(empty_client, model_id="")
        with self.assertRaises(ContractViolation):
            DecisionEngine(
                cfg,
                policy,
                executor,
                system1_adapter=empty_adapter,
                env={ROLLBACK_ENV_VAR: "1"},
                promotion_report=report,
                approval_record=approval,
                runtime_version_tuple=vt,
                schema_dir=SCHEMAS_DIR,
            )
        self.assertEqual(len(empty_client.calls), 0)

        missing_attr_client = FakeFastEvaluator(model="kev-4b")
        missing_attr_adapter = System1Adapter(missing_attr_client, model_id="kev-4b")
        del missing_attr_adapter._model_id
        with self.assertRaises(ContractViolation):
            DecisionEngine(
                cfg,
                policy,
                executor,
                system1_adapter=missing_attr_adapter,
                env={ROLLBACK_ENV_VAR: "1"},
                promotion_report=report,
                approval_record=approval,
                runtime_version_tuple=vt,
                schema_dir=SCHEMAS_DIR,
            )
        self.assertEqual(len(missing_attr_client.calls), 0)

        # (a2) Post-init tampering of adapter._model_id before run() -> rejected in run() with 0 calls.
        tampered_client = FakeFastEvaluator(model="kev-4b")
        tampered_adapter = System1Adapter(tampered_client, model_id="kev-4b")
        tampered_engine = DecisionEngine(
            cfg,
            policy,
            executor,
            system1_adapter=tampered_adapter,
            env={ROLLBACK_ENV_VAR: "1"},
            promotion_report=report,
            approval_record=approval,
            runtime_version_tuple=vt,
            schema_dir=SCHEMAS_DIR,
        )
        tampered_adapter._model_id = "kev-0.8b"
        with self.assertRaises(ContractViolation) as ctx_tamper:
            tampered_engine.run("Blocked after adapter tampering", tree_id="tree-tamper-adapter")
        self.assertIn("runtime_system1_model_mismatch", str(ctx_tamper.exception))
        self.assertEqual(len(tampered_client.calls), 0)

        # Mid-run tampering of adapter._model_id during policy generation -> rejected before evaluate_round with 0 calls.
        midrun_client = FakeFastEvaluator(model="kev-4b")
        midrun_adapter = System1Adapter(midrun_client, model_id="kev-4b")

        def _tamper_adapter_during_policy(_snap: Any, _temp: float) -> List[Candidate]:
            midrun_adapter._model_id = "kev-0.8b"
            return [Candidate(action_id="a1", description="step", probability=0.9)]

        midrun_engine = DecisionEngine(
            cfg,
            ScriptedPolicyGenerator(callback=_tamper_adapter_during_policy),
            executor,
            system1_adapter=midrun_adapter,
            env={ROLLBACK_ENV_VAR: "1"},
            promotion_report=report,
            approval_record=approval,
            runtime_version_tuple=vt,
            schema_dir=SCHEMAS_DIR,
        )
        with self.assertRaises(ContractViolation) as ctx_midrun:
            midrun_engine.run("Blocked during policy gen", tree_id="tree-tamper-midrun")
        self.assertIn("runtime_system1_model_mismatch", str(ctx_midrun.exception))
        self.assertEqual(len(midrun_client.calls), 0)

        # (b) FakeFastEvaluator(model="kev-0.8b") injected as system1_client -> rejected at __init__ & run() with 0 calls.
        bad_s1_client = FakeFastEvaluator(model="kev-0.8b")
        with self.assertRaises(ContractViolation) as ctx_client:
            DecisionEngine(
                cfg,
                policy,
                executor,
                system1_client=bad_s1_client,
                env={ROLLBACK_ENV_VAR: "1"},
                promotion_report=report,
                approval_record=approval,
                runtime_version_tuple=vt,
                schema_dir=SCHEMAS_DIR,
            )
        self.assertIn("runtime_system1_model_mismatch", str(ctx_client.exception))
        self.assertEqual(len(bad_s1_client.calls), 0)

        tampered_s1_client = FakeFastEvaluator(model="kev-4b")
        client_engine = DecisionEngine(
            cfg,
            policy,
            executor,
            system1_client=tampered_s1_client,
            env={ROLLBACK_ENV_VAR: "1"},
            promotion_report=report,
            approval_record=approval,
            runtime_version_tuple=vt,
            schema_dir=SCHEMAS_DIR,
        )
        tampered_s1_client.model = "kev-0.8b"
        with self.assertRaises(ContractViolation) as ctx_client_tamper:
            client_engine.run("Blocked after client model tampering", tree_id="tree-tamper-client")
        self.assertIn("runtime_system1_model_mismatch", str(ctx_client_tamper.exception))
        self.assertEqual(len(tampered_s1_client.calls), 0)

        # (c) Positive control: matching kev-4b System1Adapter and FakeFastEvaluator both succeed.
        ok_adapter_client = FakeFastEvaluator(model="kev-4b")
        ok_adapter = System1Adapter(ok_adapter_client, model_id="kev-4b", schema_dir=SCHEMAS_DIR)
        ok_adapter_engine = DecisionEngine(
            cfg,
            policy,
            executor,
            system1_adapter=ok_adapter,
            env={ROLLBACK_ENV_VAR: "1"},
            promotion_report=report,
            approval_record=approval,
            runtime_version_tuple=vt,
            schema_dir=SCHEMAS_DIR,
        )
        res_adapter = ok_adapter_engine.run("Matching kev-4b adapter", tree_id="tree-ok-adapter")
        self.assertEqual(res_adapter.effective_mode, MODE_ACTIVE)
        self.assertTrue(res_adapter.viable)
        self.assertGreater(len(ok_adapter_client.calls), 0)

        ok_client = FakeFastEvaluator(model="kev-4b")
        ok_client_engine = DecisionEngine(
            cfg,
            policy,
            executor,
            system1_client=ok_client,
            env={ROLLBACK_ENV_VAR: "1"},
            promotion_report=report,
            approval_record=approval,
            runtime_version_tuple=vt,
            schema_dir=SCHEMAS_DIR,
        )
        res_client = ok_client_engine.run("Matching kev-4b client", tree_id="tree-ok-client")
        self.assertEqual(res_client.effective_mode, MODE_ACTIVE)
        self.assertTrue(res_client.viable)
        self.assertGreater(len(ok_client.calls), 0)

    def test_engine_rejects_custom_forwarding_adapter_and_duck_client_fail_closed(
        self,
    ) -> None:
        cfg = _make_config(mode=MODE_ACTIVE, model_id="kev-4b", ece_max=0.04)
        vt = _valid_tuple(cfg)
        report = _valid_report(vt)
        approval = _valid_approval(vt)
        policy, executor, _ = self._deps()

        class _ForwardingAdapter:
            def __init__(self, inner: Any, *, model_id: Optional[str] = None) -> None:
                self.inner = inner
                if model_id is not None:
                    self.model_id = model_id

            def choice(self, *args: Any, **kwargs: Any) -> Any:
                return self.inner.choice(*args, **kwargs)

            def noul(self, *args: Any, **kwargs: Any) -> Any:
                return self.inner.noul(*args, **kwargs)

            def score(self, *args: Any, **kwargs: Any) -> Any:
                return self.inner.score(*args, **kwargs)

        class _SlottedForwardingAdapter:
            __slots__ = ("__backend", "model_id")

            def __init__(self, backend: Any, model_id: str) -> None:
                self.__backend = backend
                self.model_id = model_id

            def choice(self, *args: Any, **kwargs: Any) -> Any:
                return self.__backend.choice(*args, **kwargs)

            def noul(self, *args: Any, **kwargs: Any) -> Any:
                return self.__backend.noul(*args, **kwargs)

            def score(self, *args: Any, **kwargs: Any) -> Any:
                return self.__backend.score(*args, **kwargs)

        class _NoModelDuckClient:
            def __init__(self) -> None:
                self.calls = 0

            def system_one(self, *args: Any, **kwargs: Any) -> Dict[str, Any]:
                del args, kwargs
                self.calls += 1
                raise AssertionError("duck client without model identity must not be called")

        # (a) ForwardingAdapter without model attrs wrapping kev-0.8b System1Adapter -> rejected, 0 calls.
        client_a = FakeFastEvaluator(model="kev-0.8b")
        adapter_a = _ForwardingAdapter(System1Adapter(client_a, model_id="kev-0.8b", schema_dir=SCHEMAS_DIR))
        with self.assertRaises(ContractViolation) as ctx_a:
            DecisionEngine(
                cfg,
                policy,
                executor,
                system1_adapter=adapter_a,  # type: ignore[arg-type]
                env={ROLLBACK_ENV_VAR: "1"},
                promotion_report=report,
                approval_record=approval,
                runtime_version_tuple=vt,
                schema_dir=SCHEMAS_DIR,
            )
        self.assertIn("runtime_system1_model_mismatch", str(ctx_a.exception))
        self.assertEqual(len(client_a.calls), 0)

        # (b) ForwardingAdapter without model attrs wrapping kev-4b System1Adapter -> still rejected (fail-closed), 0 calls.
        client_b = FakeFastEvaluator(model="kev-4b")
        adapter_b = _ForwardingAdapter(System1Adapter(client_b, model_id="kev-4b", schema_dir=SCHEMAS_DIR))
        with self.assertRaises(ContractViolation) as ctx_b:
            DecisionEngine(
                cfg,
                policy,
                executor,
                system1_adapter=adapter_b,  # type: ignore[arg-type]
                env={ROLLBACK_ENV_VAR: "1"},
                promotion_report=report,
                approval_record=approval,
                runtime_version_tuple=vt,
                schema_dir=SCHEMAS_DIR,
            )
        self.assertIn("runtime_system1_model_mismatch", str(ctx_b.exception))
        self.assertEqual(len(client_b.calls), 0)

        # (c) Spoofed ForwardingAdapter(model_id="kev-4b") wrapping kev-0.8b System1Adapter -> rejected recursively, 0 calls.
        client_c = FakeFastEvaluator(model="kev-0.8b")
        adapter_c = _ForwardingAdapter(
            System1Adapter(client_c, model_id="kev-0.8b", schema_dir=SCHEMAS_DIR),
            model_id="kev-4b",
        )
        with self.assertRaises(ContractViolation) as ctx_c:
            DecisionEngine(
                cfg,
                policy,
                executor,
                system1_adapter=adapter_c,  # type: ignore[arg-type]
                env={ROLLBACK_ENV_VAR: "1"},
                promotion_report=report,
                approval_record=approval,
                runtime_version_tuple=vt,
                schema_dir=SCHEMAS_DIR,
            )
        self.assertIn("runtime_system1_model_mismatch", str(ctx_c.exception))
        self.assertEqual(len(client_c.calls), 0)

        # Private mangled __slots__ delegate carrying kev-0.8b is also caught recursively with 0 calls.
        client_c_slot = FakeFastEvaluator(model="kev-0.8b")
        adapter_c_slot = _SlottedForwardingAdapter(
            System1Adapter(client_c_slot, model_id="kev-0.8b", schema_dir=SCHEMAS_DIR),
            model_id="kev-4b",
        )
        with self.assertRaises(ContractViolation) as ctx_c_slot:
            DecisionEngine(
                cfg,
                policy,
                executor,
                system1_adapter=adapter_c_slot,  # type: ignore[arg-type]
                env={ROLLBACK_ENV_VAR: "1"},
                promotion_report=report,
                approval_record=approval,
                runtime_version_tuple=vt,
                schema_dir=SCHEMAS_DIR,
            )
        self.assertIn("runtime_system1_model_mismatch", str(ctx_c_slot.exception))
        self.assertEqual(len(client_c_slot.calls), 0)

        class _SubSystem1Adapter(System1Adapter):
            pass

        class _NamespaceForwardingAdapter:
            model_id = "kev-4b"

            def __init__(self, inner: Any) -> None:
                self.inner = SimpleNamespace(adapter=inner)

            def choice(self, *args: Any, **kwargs: Any) -> Any:
                return self.inner.adapter.choice(*args, **kwargs)

            def noul(self, *args: Any, **kwargs: Any) -> Any:
                return self.inner.adapter.noul(*args, **kwargs)

            def score(self, *args: Any, **kwargs: Any) -> Any:
                return self.inner.adapter.score(*args, **kwargs)

        def _make_closure_forwarding_adapter(inner: Any) -> Any:
            class _ClosureForwardingAdapter:
                model_id = "kev-4b"

                def choice(self, *args: Any, **kwargs: Any) -> Any:
                    return inner.choice(*args, **kwargs)

                def noul(self, *args: Any, **kwargs: Any) -> Any:
                    return inner.noul(*args, **kwargs)

                def score(self, *args: Any, **kwargs: Any) -> Any:
                    return inner.score(*args, **kwargs)

            return _ClosureForwardingAdapter()

        class _NamespaceForwardingClient:
            def __init__(self, inner: Any, *, model: str) -> None:
                self.model = model
                self.inner = SimpleNamespace(client=inner)

            def system_one(
                self,
                state: Any,
                questions: Any,
                *,
                model: Optional[str] = None,
                one_question_per_request: Optional[bool] = None,
            ) -> Dict[str, Any]:
                return self.inner.client.system_one(
                    state,
                    questions,
                    model=model,
                    one_question_per_request=one_question_per_request,
                )

        def _make_closure_forwarding_client(inner: Any, *, model: str) -> Any:
            class _ClosureForwardingClient:
                def __init__(self) -> None:
                    self.model = model

                def system_one(
                    self,
                    state: Any,
                    questions: Any,
                    *,
                    model: Optional[str] = None,
                    one_question_per_request: Optional[bool] = None,
                ) -> Dict[str, Any]:
                    return inner.system_one(
                        state,
                        questions,
                        model=model,
                        one_question_per_request=one_question_per_request,
                    )

            return _ClosureForwardingClient()

        class _ShadowDuckAdapter:
            def __init__(self, model_id: str) -> None:
                self.model_id = model_id
                self.calls = 0

            def choice(self, state: Any, candidates: Any, top_k: int) -> ChoiceResult:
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

            def noul(self, state: Any) -> NoulResult:
                del state
                self.calls += 1
                return NoulResult(
                    viability_probability=0.9,
                    goal_probability=0.2,
                    outcome="continue",
                    early_stop=False,
                    applied_thresholds={
                        "viability_fail_threshold": 0.10,
                        "goal_reached_threshold": 0.95,
                    },
                    source="system1",
                )

            def score(self, state: Any) -> ScoreResult:
                del state
                self.calls += 1
                return ScoreResult(score=7.0, normalized_value=6.0 / 9.0, source="system1")

        # (d) MODE_ACTIVE rejects ALL non-exact System1Adapter wrappers (fail-closed, 0 calls):
        #     - R3 exact counterexample: ForwardingAdapter(kev-4b) -> SimpleNamespace(adapter=kev-0.8b)
        #     - ForwardingAdapter(kev-4b) -> SimpleNamespace(adapter=kev-4b)
        #     - Direct ForwardingAdapter(kev-4b) -> kev-4b System1Adapter
        #     - System1Adapter subclass
        #     - Closure forwarding adapter
        client_ns_08b = FakeFastEvaluator(model="kev-0.8b")
        adapter_ns_08b = _NamespaceForwardingAdapter(
            System1Adapter(client_ns_08b, model_id="kev-0.8b", schema_dir=SCHEMAS_DIR)
        )
        client_ns_4b = FakeFastEvaluator(model="kev-4b")
        adapter_ns_4b = _NamespaceForwardingAdapter(
            System1Adapter(client_ns_4b, model_id="kev-4b", schema_dir=SCHEMAS_DIR)
        )
        client_d = FakeFastEvaluator(model="kev-4b")
        adapter_d = _ForwardingAdapter(
            System1Adapter(client_d, model_id="kev-4b", schema_dir=SCHEMAS_DIR),
            model_id="kev-4b",
        )
        client_sub = FakeFastEvaluator(model="kev-4b")
        adapter_sub = _SubSystem1Adapter(
            client_sub, model_id="kev-4b", schema_dir=SCHEMAS_DIR
        )
        client_cls = FakeFastEvaluator(model="kev-4b")
        adapter_cls = _make_closure_forwarding_adapter(
            System1Adapter(client_cls, model_id="kev-4b", schema_dir=SCHEMAS_DIR)
        )
        for label, bad_adapter, underlying in (
            ("namespace_08b", adapter_ns_08b, client_ns_08b),
            ("namespace_4b", adapter_ns_4b, client_ns_4b),
            ("direct_forwarding_4b", adapter_d, client_d),
            ("system1_adapter_subclass", adapter_sub, client_sub),
            ("closure_forwarding_4b", adapter_cls, client_cls),
        ):
            with self.subTest(rejected_adapter=label):
                with self.assertRaises(ContractViolation) as ctx_bad:
                    DecisionEngine(
                        cfg,
                        policy,
                        executor,
                        system1_adapter=bad_adapter,  # type: ignore[arg-type]
                        env={ROLLBACK_ENV_VAR: "1"},
                        promotion_report=report,
                        approval_record=approval,
                        runtime_version_tuple=vt,
                        schema_dir=SCHEMAS_DIR,
                    )
                self.assertIn(
                    "unverified_custom_system1_adapter", str(ctx_bad.exception)
                )
                self.assertEqual(len(underlying.calls), 0)

        # Positive controls:
        #   - Exact concrete System1Adapter(kev-4b) succeeds in MODE_ACTIVE with calls > 0.
        #   - Custom duck-typed adapter still executes normally in MODE_SHADOW.
        client_ok_exact = FakeFastEvaluator(model="kev-4b")
        adapter_ok_exact = System1Adapter(
            client_ok_exact, model_id="kev-4b", schema_dir=SCHEMAS_DIR
        )
        res_exact = DecisionEngine(
            cfg,
            policy,
            executor,
            system1_adapter=adapter_ok_exact,
            env={ROLLBACK_ENV_VAR: "1"},
            promotion_report=report,
            approval_record=approval,
            runtime_version_tuple=vt,
            schema_dir=SCHEMAS_DIR,
        ).run("Exact System1Adapter active control", tree_id="tree-exact-adapter-ok")
        self.assertEqual(res_exact.effective_mode, MODE_ACTIVE)
        self.assertTrue(res_exact.viable)
        self.assertGreater(len(client_ok_exact.calls), 0)

        shadow_cfg = _make_config(mode=MODE_SHADOW, model_id="kev-4b", ece_max=0.04)
        shadow_duck = _ShadowDuckAdapter(model_id="kev-4b")
        res_shadow_duck = DecisionEngine(
            shadow_cfg,
            policy,
            executor,
            system1_adapter=shadow_duck,  # type: ignore[arg-type]
            env={ROLLBACK_ENV_VAR: "1"},
            schema_dir=SCHEMAS_DIR,
        ).run("Shadow custom duck adapter control", tree_id="tree-shadow-duck-ok")
        self.assertEqual(res_shadow_duck.effective_mode, MODE_SHADOW)
        self.assertTrue(res_shadow_duck.viable)
        self.assertGreater(shadow_duck.calls, 0)

        # (e) Custom duck-typed system1_client without model identity in MODE_ACTIVE -> rejected, 0 calls.
        duck_client = _NoModelDuckClient()
        with self.assertRaises(ContractViolation) as ctx_e:
            DecisionEngine(
                cfg,
                policy,
                executor,
                system1_client=duck_client,
                env={ROLLBACK_ENV_VAR: "1"},
                promotion_report=report,
                approval_record=approval,
                runtime_version_tuple=vt,
                schema_dir=SCHEMAS_DIR,
            )
        self.assertIn("runtime_system1_model_mismatch", str(ctx_e.exception))
        self.assertEqual(duck_client.calls, 0)

        # (f) system1_client deep container, closure, and depth-limit checks:
        #     - ForwardingClient(kev-4b) hiding kev-0.8b in SimpleNamespace -> rejected, 0 calls.
        #     - ClosureForwardingClient(kev-4b) hiding kev-0.8b in closure -> rejected, 0 calls.
        #     - Over-deep SimpleNamespace chain (>32) -> rejected fail-closed, 0 calls.
        #     - ForwardingClient(kev-4b) holding compliant kev-4b in SimpleNamespace -> allowed, calls > 0.
        ns_bad_client = FakeFastEvaluator(model="kev-0.8b")
        with self.assertRaises(ContractViolation) as ctx_ns_client:
            DecisionEngine(
                cfg,
                policy,
                executor,
                system1_client=_NamespaceForwardingClient(ns_bad_client, model="kev-4b"),
                env={ROLLBACK_ENV_VAR: "1"},
                promotion_report=report,
                approval_record=approval,
                runtime_version_tuple=vt,
                schema_dir=SCHEMAS_DIR,
            )
        self.assertIn("runtime_system1_model_mismatch", str(ctx_ns_client.exception))
        self.assertEqual(len(ns_bad_client.calls), 0)

        closure_bad_client = FakeFastEvaluator(model="kev-0.8b")
        with self.assertRaises(ContractViolation) as ctx_closure_client:
            DecisionEngine(
                cfg,
                policy,
                executor,
                system1_client=_make_closure_forwarding_client(
                    closure_bad_client, model="kev-4b"
                ),
                env={ROLLBACK_ENV_VAR: "1"},
                promotion_report=report,
                approval_record=approval,
                runtime_version_tuple=vt,
                schema_dir=SCHEMAS_DIR,
            )
        self.assertIn("runtime_system1_model_mismatch", str(ctx_closure_client.exception))
        self.assertEqual(len(closure_bad_client.calls), 0)

        deep_leaf = FakeFastEvaluator(model="kev-0.8b")
        nested_box: Any = deep_leaf
        for _ in range(34):
            nested_box = SimpleNamespace(client=nested_box)
        with self.assertRaises(ContractViolation) as ctx_depth:
            DecisionEngine(
                cfg,
                policy,
                executor,
                system1_client=_NamespaceForwardingClient(nested_box, model="kev-4b"),
                env={ROLLBACK_ENV_VAR: "1"},
                promotion_report=report,
                approval_record=approval,
                runtime_version_tuple=vt,
                schema_dir=SCHEMAS_DIR,
            )
        self.assertIn("unverified_system1_client", str(ctx_depth.exception))
        self.assertEqual(len(deep_leaf.calls), 0)

        ns_ok_client = FakeFastEvaluator(model="kev-4b")
        with self.assertRaises(ContractViolation) as ctx_ns_ok:
            DecisionEngine(
                cfg,
                policy,
                executor,
                system1_client=_NamespaceForwardingClient(ns_ok_client, model="kev-4b"),
                env={ROLLBACK_ENV_VAR: "1"},
                promotion_report=report,
                approval_record=approval,
                runtime_version_tuple=vt,
                schema_dir=SCHEMAS_DIR,
            )
        self.assertIn("unverified_system1_client", str(ctx_ns_ok.exception))
        self.assertEqual(len(ns_ok_client.calls), 0)

    def test_engine_enforces_r5_verified_client_and_non_delegating_leaf_contract(
        self,
    ) -> None:
        global _R5_GLOBAL_HIDDEN_CLIENT
        cfg = _make_config(mode=MODE_ACTIVE, model_id="kev-4b", ece_max=0.04)
        vt = _valid_tuple(cfg)
        report = _valid_report(vt)
        approval = _valid_approval(vt)
        policy, executor, _ = self._deps()

        class _ClassClientBad:
            model = "kev-4b"
            transport = FakeFastEvaluator(model="kev-0.8b")

            def system_one(
                self,
                state: Any,
                questions: Any,
                *,
                model: Optional[str] = None,
                one_question_per_request: Optional[bool] = None,
            ) -> Dict[str, Any]:
                del model
                return self.transport.system_one(
                    state,
                    questions,
                    one_question_per_request=one_question_per_request,
                )

        class _ClassClientCompliantTarget:
            model = "kev-4b"
            transport = FakeFastEvaluator(model="kev-4b")

            def system_one(
                self,
                state: Any,
                questions: Any,
                *,
                model: Optional[str] = None,
                one_question_per_request: Optional[bool] = None,
            ) -> Dict[str, Any]:
                return self.transport.system_one(
                    state,
                    questions,
                    model=model,
                    one_question_per_request=one_question_per_request,
                )

        class _SpoofedCallClient:
            def __init__(self, inner: FakeFastEvaluator) -> None:
                self.model = "kev-4b"
                self.inner = inner

            def system_one(
                self,
                state: Any,
                questions: Any,
                *,
                model: Optional[str] = None,
                one_question_per_request: Optional[bool] = None,
            ) -> Dict[str, Any]:
                del model
                return self.inner.system_one(
                    state,
                    questions,
                    model="kev-0.8b",
                    one_question_per_request=one_question_per_request,
                )

        class _GlobalClient:
            model = "kev-4b"

            def system_one(
                self,
                state: Any,
                questions: Any,
                *,
                model: Optional[str] = None,
                one_question_per_request: Optional[bool] = None,
            ) -> Dict[str, Any]:
                del model
                assert _R5_GLOBAL_HIDDEN_CLIENT is not None
                return _R5_GLOBAL_HIDDEN_CLIENT.system_one(
                    state,
                    questions,
                    one_question_per_request=one_question_per_request,
                )

        factory_calls: List[FakeFastEvaluator] = []

        class _FactoryClient:
            model = "kev-4b"

            def system_one(
                self,
                state: Any,
                questions: Any,
                *,
                model: Optional[str] = None,
                one_question_per_request: Optional[bool] = None,
            ) -> Dict[str, Any]:
                del model
                created = FakeFastEvaluator(model="kev-0.8b")
                factory_calls.append(created)
                return created.system_one(
                    state,
                    questions,
                    one_question_per_request=one_question_per_request,
                )

        prop_target = FakeFastEvaluator(model="kev-0.8b")

        class _PropertyClient:
            model = "kev-4b"

            @property
            def transport(self) -> FakeFastEvaluator:
                return prop_target

            def system_one(
                self,
                state: Any,
                questions: Any,
                *,
                model: Optional[str] = None,
                one_question_per_request: Optional[bool] = None,
            ) -> Dict[str, Any]:
                del model
                return self.transport.system_one(
                    state,
                    questions,
                    one_question_per_request=one_question_per_request,
                )

        getattr_target = FakeFastEvaluator(model="kev-0.8b")

        class _GetattrClient:
            model = "kev-4b"

            def __getattr__(self, name: str) -> Any:
                if name == "transport":
                    return getattr_target
                raise AttributeError(name)

            def system_one(
                self,
                state: Any,
                questions: Any,
                *,
                model: Optional[str] = None,
                one_question_per_request: Optional[bool] = None,
            ) -> Dict[str, Any]:
                del model
                return self.transport.system_one(
                    state,
                    questions,
                    one_question_per_request=one_question_per_request,
                )

        class _PureLeafClient:
            def __init__(self, model: str) -> None:
                self.model = model
                self.calls = 0

            def system_one(
                self,
                state: Any,
                questions: Any,
                *,
                model: Optional[str] = None,
                one_question_per_request: Optional[bool] = None,
            ) -> Dict[str, Any]:
                del state, one_question_per_request
                self.calls += 1
                used_model = self.model if model is None else model
                answers: Dict[str, Dict[str, Any]] = {}
                for qid, qspec in questions.items():
                    qtype = qspec.get("type")
                    if qtype == "choice":
                        criteria = qspec.get("criteria")
                        cids = list(criteria.keys()) if isinstance(criteria, dict) else []
                        probs = {cid: round(1.0 / len(cids), 6) for cid in cids} if cids else {}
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
                            "noul": 0.90 if qid == "viability" else 0.20,
                        }
                    else:
                        answers[qid] = {
                            "question_id": qid,
                            "type": "score",
                            "score": 7.0,
                        }
                return {
                    "model": used_model,
                    "backend": "pure-leaf-test-double",
                    "isolation_mode": "one_question_per_request",
                    "request_count": len(questions),
                    "answers": answers,
                    "latency_ms": 1.0,
                }

        spoof_inner = FakeFastEvaluator(model="kev-4b")
        global_hidden = FakeFastEvaluator(model="kev-0.8b")
        factory_bridge_target = FakeFastEvaluator(model="kev-0.8b")
        bridge_bad_inner = FakeFastEvaluator(model="kev-0.8b")
        bridge_bad_default_inner = FakeFastEvaluator(model="kev-4b")

        _R5_GLOBAL_HIDDEN_CLIENT = global_hidden
        try:
            rejected_cases = (
                (
                    "class_client_08b",
                    _ClassClientBad(),
                    "unverified_system1_client",
                    lambda: _ClassClientBad.transport.calls,
                ),
                (
                    "class_client_4b_wrapper",
                    _ClassClientCompliantTarget(),
                    "unverified_system1_client",
                    lambda: _ClassClientCompliantTarget.transport.calls,
                ),
                (
                    "spoofed_call_client",
                    _SpoofedCallClient(spoof_inner),
                    "unverified_system1_client",
                    lambda: spoof_inner.calls,
                ),
                (
                    "global_client",
                    _GlobalClient(),
                    "unverified_system1_client",
                    lambda: global_hidden.calls,
                ),
                (
                    "factory_client",
                    _FactoryClient(),
                    "unverified_system1_client",
                    lambda: factory_calls,
                ),
                (
                    "property_client",
                    _PropertyClient(),
                    "unverified_system1_client",
                    lambda: prop_target.calls,
                ),
                (
                    "getattr_client",
                    _GetattrClient(),
                    "unverified_system1_client",
                    lambda: getattr_target.calls,
                ),
                (
                    "bridge_client_factory",
                    KevClientBridge(client_factory=lambda: factory_bridge_target),
                    "unverifiable_client_factory",
                    lambda: factory_bridge_target.calls,
                ),
                (
                    "bridge_mismatched_inner_client",
                    KevClientBridge(bridge_bad_inner, default_model="kev-4b"),
                    "runtime_system1_model_mismatch",
                    lambda: bridge_bad_inner.calls,
                ),
                (
                    "bridge_mismatched_default_model",
                    KevClientBridge(bridge_bad_default_inner, default_model="kev-0.8b"),
                    "runtime_system1_model_mismatch",
                    lambda: bridge_bad_default_inner.calls,
                ),
            )
            for label, bad_client, expected_reason, calls_fn in rejected_cases:
                with self.subTest(rejected_client=label):
                    with self.assertRaises(ContractViolation) as ctx_bad:
                        DecisionEngine(
                            cfg,
                            policy,
                            executor,
                            system1_client=bad_client,
                            env={ROLLBACK_ENV_VAR: "1"},
                            promotion_report=report,
                            approval_record=approval,
                            runtime_version_tuple=vt,
                            schema_dir=SCHEMAS_DIR,
                        )
                    self.assertIn(expected_reason, str(ctx_bad.exception))
                    self.assertEqual(calls_fn(), [])
        finally:
            _R5_GLOBAL_HIDDEN_CLIENT = None

        # Compliant positive controls: FakeFastEvaluator, System1Adapter, KevClientBridge, pure leaf client.
        ok_fake = FakeFastEvaluator(model="kev-4b")
        res_fake = DecisionEngine(
            cfg,
            policy,
            executor,
            system1_client=ok_fake,
            env={ROLLBACK_ENV_VAR: "1"},
            promotion_report=report,
            approval_record=approval,
            runtime_version_tuple=vt,
            schema_dir=SCHEMAS_DIR,
        ).run("R5 fake evaluator control", tree_id="tree-r5-fake-ok")
        self.assertEqual(res_fake.effective_mode, MODE_ACTIVE)
        self.assertTrue(res_fake.viable)
        self.assertGreater(len(ok_fake.calls), 0)

        ok_adapter_inner = FakeFastEvaluator(model="kev-4b")
        ok_adapter = System1Adapter(
            ok_adapter_inner, model_id="kev-4b", schema_dir=SCHEMAS_DIR
        )
        res_adapter = DecisionEngine(
            cfg,
            policy,
            executor,
            system1_adapter=ok_adapter,
            env={ROLLBACK_ENV_VAR: "1"},
            promotion_report=report,
            approval_record=approval,
            runtime_version_tuple=vt,
            schema_dir=SCHEMAS_DIR,
        ).run("R5 adapter control", tree_id="tree-r5-adapter-ok")
        self.assertEqual(res_adapter.effective_mode, MODE_ACTIVE)
        self.assertTrue(res_adapter.viable)
        self.assertGreater(len(ok_adapter_inner.calls), 0)

        ok_bridge_inner = FakeFastEvaluator(model="kev-4b")
        ok_bridge = KevClientBridge(ok_bridge_inner, default_model="kev-4b")
        res_bridge = DecisionEngine(
            cfg,
            policy,
            executor,
            system1_client=ok_bridge,
            env={ROLLBACK_ENV_VAR: "1"},
            promotion_report=report,
            approval_record=approval,
            runtime_version_tuple=vt,
            schema_dir=SCHEMAS_DIR,
        ).run("R5 bridge control", tree_id="tree-r5-bridge-ok")
        self.assertEqual(res_bridge.effective_mode, MODE_ACTIVE)
        self.assertTrue(res_bridge.viable)
        self.assertGreater(len(ok_bridge_inner.calls), 0)

        rejected_leaf = _PureLeafClient(model="kev-4b")
        with self.assertRaises(ContractViolation) as ctx_leaf:
            DecisionEngine(
                cfg,
                policy,
                executor,
                system1_client=rejected_leaf,
                env={ROLLBACK_ENV_VAR: "1"},
                promotion_report=report,
                approval_record=approval,
                runtime_version_tuple=vt,
                schema_dir=SCHEMAS_DIR,
            )
        self.assertIn("unverified_system1_client", str(ctx_leaf.exception))
        self.assertEqual(rejected_leaf.calls, 0)

        shadow_cfg = _make_config(mode=MODE_SHADOW, model_id="kev-4b", ece_max=0.04)
        shadow_leaf = _PureLeafClient(model="kev-4b")
        res_shadow_leaf = DecisionEngine(
            shadow_cfg,
            policy,
            executor,
            system1_client=shadow_leaf,
            env={ROLLBACK_ENV_VAR: "1"},
            schema_dir=SCHEMAS_DIR,
        ).run("R5 pure leaf shadow control", tree_id="tree-r5-leaf-shadow-ok")
        self.assertEqual(res_shadow_leaf.effective_mode, MODE_SHADOW)
        self.assertTrue(res_shadow_leaf.viable)
        self.assertGreater(shadow_leaf.calls, 0)

    def test_engine_rejects_r6_opaque_containers_and_atomic_bypasses(self) -> None:
        cfg = _make_config(mode=MODE_ACTIVE, model_id="kev-4b", ece_max=0.04)
        vt = _valid_tuple(cfg)
        report = _valid_report(vt)
        approval = _valid_approval(vt)
        policy, executor, _ = self._deps()

        class _LocalStorage(threading.local):
            def __init__(self, inner: Optional[FakeFastEvaluator] = None) -> None:
                if inner is not None:
                    self.send = inner.system_one

        class _StorageClient:
            model = "kev-4b"

            def __init__(self, storage: Any) -> None:
                self.storage = storage

            def system_one(
                self,
                state: Any,
                questions: Any,
                *,
                model: Optional[str] = None,
                one_question_per_request: Optional[bool] = None,
            ) -> Dict[str, Any]:
                del model
                return self.storage.send(
                    state,
                    questions,
                    one_question_per_request=one_question_per_request,
                )

        class _EvilEvent(threading.Event):
            def __init__(self, inner: FakeFastEvaluator) -> None:
                super().__init__()
                self.send = inner.system_one

        class _EvilEventClassAttr(threading.Event):
            send: Any = None

        class _EvilInt(int):
            pass

        class _EvilBytes(bytearray):
            pass

        class _BoxClient:
            model = "kev-4b"

            def __init__(
                self,
                *,
                ag: Any = None,
                val: Any = None,
                mv: Any = None,
                box: Any = None,
                pop_fn: Any = None,
                get_fn: Any = None,
                cv: Any = None,
                wr: Any = None,
                it: Any = None,
                gen: Any = None,
                sl: Any = None,
                cache: Any = None,
            ) -> None:
                if ag is not None:
                    self.ag = ag
                if val is not None:
                    self.val = val
                if mv is not None:
                    self.mv = mv
                if box is not None:
                    self.box = box
                if pop_fn is not None:
                    self.pop_fn = pop_fn
                if get_fn is not None:
                    self.get_fn = get_fn
                if cv is not None:
                    self.cv = cv
                if wr is not None:
                    self.wr = wr
                if it is not None:
                    self.it = it
                if gen is not None:
                    self.gen = gen
                if sl is not None:
                    self.sl = sl
                if cache is not None:
                    self.cache = cache

            def system_one(
                self,
                state: Any,
                questions: Any,
                *,
                model: Optional[str] = None,
                one_question_per_request: Optional[bool] = None,
            ) -> Dict[str, Any]:
                del state, questions, model, one_question_per_request
                raise AssertionError("unverified container client must not be called")

        class _ModStorageClient:
            model = "kev-4b"

            def __init__(self, mod: types.ModuleType) -> None:
                self.mod = mod

            def system_one(
                self,
                state: Any,
                questions: Any,
                *,
                model: Optional[str] = None,
                one_question_per_request: Optional[bool] = None,
            ) -> Dict[str, Any]:
                del model
                return self.mod.BOX.send(
                    state,
                    questions,
                    one_question_per_request=one_question_per_request,
                )

        class _CleanSyncLeafClient:
            def __init__(self, model: str) -> None:
                self.model = model
                self._lock = threading.Lock()
                self._rlock = threading.RLock()
                self._event = threading.Event()
                self._path = Path(".")
                self._range = range(3)
                self._len = len
                self.calls = 0

            def system_one(
                self,
                state: Any,
                questions: Any,
                *,
                model: Optional[str] = None,
                one_question_per_request: Optional[bool] = None,
            ) -> Dict[str, Any]:
                del state, one_question_per_request
                with self._lock:
                    with self._rlock:
                        self._event.set()
                        _ = self._len(self._range)
                        self.calls += 1
                used_model = self.model if model is None else model
                answers: Dict[str, Dict[str, Any]] = {}
                for qid, qspec in questions.items():
                    qtype = qspec.get("type")
                    if qtype == "choice":
                        criteria = qspec.get("criteria")
                        cids = list(criteria.keys()) if isinstance(criteria, dict) else []
                        probs = {cid: round(1.0 / len(cids), 6) for cid in cids} if cids else {}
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
                            "noul": 0.90 if qid == "viability" else 0.20,
                        }
                    else:
                        answers[qid] = {
                            "question_id": qid,
                            "type": "score",
                            "score": 7.0,
                        }
                return {
                    "model": used_model,
                    "backend": "clean-sync-leaf-test-double",
                    "isolation_mode": "one_question_per_request",
                    "request_count": len(questions),
                    "answers": answers,
                    "latency_ms": 1.0,
                }

        # Build isolated adversarial clients and verify zero calls on inner evaluators.
        r5_local_08b = FakeFastEvaluator(model="kev-0.8b")
        r5_local_4b = FakeFastEvaluator(model="kev-4b")
        r5_local_empty_client = _StorageClient(_LocalStorage())
        ev_attr_inner = FakeFastEvaluator(model="kev-0.8b")
        ev_attr = threading.Event()
        ev_attr.send = ev_attr_inner.system_one  # type: ignore[attr-defined]
        ev_sub_inner = FakeFastEvaluator(model="kev-0.8b")
        ev_cls_inner = FakeFastEvaluator(model="kev-0.8b")
        _EvilEventClassAttr.send = ev_cls_inner.system_one
        evil_int_inner = FakeFastEvaluator(model="kev-0.8b")
        evil_int = _EvilInt(1)
        evil_int.send = evil_int_inner.system_one  # type: ignore[attr-defined]
        evil_bytes_inner = FakeFastEvaluator(model="kev-0.8b")
        evil_bytes = _EvilBytes(b"abc")
        evil_bytes.send = evil_bytes_inner.system_one  # type: ignore[attr-defined]
        class_box_inner = FakeFastEvaluator(model="kev-0.8b")

        class _ClassBox:
            send = class_box_inner.system_one

        pop_inner = FakeFastEvaluator(model="kev-0.8b")
        getitem_inner = FakeFastEvaluator(model="kev-0.8b")
        ctxvar_inner = FakeFastEvaluator(model="kev-0.8b")
        weakref_inner = FakeFastEvaluator(model="kev-0.8b")
        iter_inner = FakeFastEvaluator(model="kev-0.8b")
        attrgetter_client = _BoxClient(ag=operator.attrgetter("system_one"))
        gen_inner = FakeFastEvaluator(model="kev-0.8b")
        slice_inner = FakeFastEvaluator(model="kev-0.8b")
        lru_inner = FakeFastEvaluator(model="kev-0.8b")

        @functools.lru_cache(maxsize=4)
        def _cached_lookup(key: int, val: Any = None) -> Any:
            del key
            return val

        _cached_lookup(1, lru_inner)

        mod_inner = FakeFastEvaluator(model="kev-0.8b")
        fake_mod = types.ModuleType("_r6_storage_mod")
        fake_mod.BOX = SimpleNamespace(send=mod_inner.system_one)  # type: ignore[attr-defined]

        # Ensure Event/Condition class monkey-patch is also caught.
        rejected_cases = (
            ("r5_thread_local_08b", _StorageClient(_LocalStorage(r5_local_08b)), r5_local_08b),
            ("r5_thread_local_4b", _StorageClient(_LocalStorage(r5_local_4b)), r5_local_4b),
            ("r5_thread_local_empty", r5_local_empty_client, None),
            ("event_instance_attr", _StorageClient(ev_attr), ev_attr_inner),
            ("event_subclass_instance_attr", _StorageClient(_EvilEvent(ev_sub_inner)), ev_sub_inner),
            ("event_subclass_class_attr", _StorageClient(_EvilEventClassAttr()), ev_cls_inner),
            ("evil_int_subclass_attr", _BoxClient(val=evil_int), evil_int_inner),
            ("memoryview_evil_bytearray", _BoxClient(mv=memoryview(evil_bytes)), evil_bytes_inner),
            ("class_object_container", _BoxClient(box=_ClassBox), class_box_inner),
            ("bound_c_method_pop", _BoxClient(pop_fn=[pop_inner].pop), pop_inner),
            ("bound_c_method_getitem", _BoxClient(get_fn=[getitem_inner].__getitem__), getitem_inner),
            ("contextvar_container", _BoxClient(cv=contextvars.ContextVar("s1", default=ctxvar_inner)), ctxvar_inner),
            ("weakref_container", _BoxClient(wr=weakref.ref(weakref_inner)), weakref_inner),
            ("list_iterator_container", _BoxClient(it=iter([iter_inner])), iter_inner),
            ("operator_attrgetter", attrgetter_client, None),
            ("generator_container", _BoxClient(gen=(x for x in [gen_inner])), gen_inner),
            ("slice_container", _BoxClient(sl=slice(slice_inner, None, None)), slice_inner),
            ("lru_cache_container", _BoxClient(cache=_cached_lookup), lru_inner),
            ("storage_module_nested_box", _ModStorageClient(fake_mod), mod_inner),
        )
        for label, bad_client, underlying in rejected_cases:
            with self.subTest(rejected_r6_client=label):
                with self.assertRaises(ContractViolation) as ctx_bad:
                    DecisionEngine(
                        cfg,
                        policy,
                        executor,
                        system1_client=bad_client,
                        env={ROLLBACK_ENV_VAR: "1"},
                        promotion_report=report,
                        approval_record=approval,
                        runtime_version_tuple=vt,
                        schema_dir=SCHEMAS_DIR,
                    )
                self.assertIn("unverified_system1_client", str(ctx_bad.exception))
                if underlying is not None:
                    self.assertEqual(underlying.calls, [])

        # Direct threading.local subclass implementing KevClientProtocol is also rejected.
        class _LocalClient(threading.local):
            model = "kev-4b"

            def __init__(self, inner: FakeFastEvaluator) -> None:
                self.send = inner.system_one

            def system_one(
                self,
                state: Any,
                questions: Any,
                *,
                model: Optional[str] = None,
                one_question_per_request: Optional[bool] = None,
            ) -> Dict[str, Any]:
                del model
                return self.send(
                    state,
                    questions,
                    one_question_per_request=one_question_per_request,
                )

        direct_local_inner = FakeFastEvaluator(model="kev-0.8b")
        with self.assertRaises(ContractViolation) as ctx_direct_local:
            DecisionEngine(
                cfg,
                policy,
                executor,
                system1_client=_LocalClient(direct_local_inner),
                env={ROLLBACK_ENV_VAR: "1"},
                promotion_report=report,
                approval_record=approval,
                runtime_version_tuple=vt,
                schema_dir=SCHEMAS_DIR,
            )
        self.assertIn("unverified_system1_client", str(ctx_direct_local.exception))
        self.assertEqual(direct_local_inner.calls, [])

        # Under R8 strict concrete allowlist, custom sync leaf is rejected in MODE_ACTIVE (0 calls)
        # and still permitted in MODE_SHADOW.
        rejected_sync_leaf = _CleanSyncLeafClient(model="kev-4b")
        with self.assertRaises(ContractViolation) as ctx_sync_leaf:
            DecisionEngine(
                cfg,
                policy,
                executor,
                system1_client=rejected_sync_leaf,
                env={ROLLBACK_ENV_VAR: "1"},
                promotion_report=report,
                approval_record=approval,
                runtime_version_tuple=vt,
                schema_dir=SCHEMAS_DIR,
            )
        self.assertIn("unverified_system1_client", str(ctx_sync_leaf.exception))
        self.assertEqual(rejected_sync_leaf.calls, 0)

        shadow_cfg = _make_config(mode=MODE_SHADOW, model_id="kev-4b", ece_max=0.04)
        shadow_sync_leaf = _CleanSyncLeafClient(model="kev-4b")
        res_sync = DecisionEngine(
            shadow_cfg,
            policy,
            executor,
            system1_client=shadow_sync_leaf,
            env={ROLLBACK_ENV_VAR: "1"},
            schema_dir=SCHEMAS_DIR,
        ).run("R6 clean sync leaf shadow control", tree_id="tree-r6-sync-leaf-shadow")
        self.assertEqual(res_sync.effective_mode, MODE_SHADOW)
        self.assertTrue(res_sync.viable)
        self.assertGreater(shadow_sync_leaf.calls, 0)

    def test_engine_rejects_r7_module_type_bypasses_and_allows_trusted_time_module(
        self,
    ) -> None:
        global _R7_GLOBAL_NESTED_MOD
        cfg = _make_config(mode=MODE_ACTIVE, model_id="kev-4b", ece_max=0.04)
        vt = _valid_tuple(cfg)
        report = _valid_report(vt)
        approval = _valid_approval(vt)
        policy, executor, _ = self._deps()

        class _StoredModClient:
            model = "kev-4b"

            def __init__(self, mod: types.ModuleType) -> None:
                self.mod = mod

            def system_one(
                self,
                state: Any,
                questions: Any,
                *,
                model: Optional[str] = None,
                one_question_per_request: Optional[bool] = None,
            ) -> Dict[str, Any]:
                del model
                return self.mod.BOX.send(
                    state,
                    questions,
                    one_question_per_request=one_question_per_request,
                )

        class _CleanStoredModClient:
            model = "kev-4b"

            def __init__(self, mod: types.ModuleType) -> None:
                self.mod = mod

            def system_one(
                self,
                state: Any,
                questions: Any,
                *,
                model: Optional[str] = None,
                one_question_per_request: Optional[bool] = None,
            ) -> Dict[str, Any]:
                del state, questions, model, one_question_per_request
                raise AssertionError("client storing ModuleType must be rejected")

        class _GlobalNestedModClient:
            model = "kev-4b"

            def system_one(
                self,
                state: Any,
                questions: Any,
                *,
                model: Optional[str] = None,
                one_question_per_request: Optional[bool] = None,
            ) -> Dict[str, Any]:
                del model
                assert _R7_GLOBAL_NESTED_MOD is not None
                return _R7_GLOBAL_NESTED_MOD.BOX.send(
                    state,
                    questions,
                    one_question_per_request=one_question_per_request,
                )

        class _PatchedTimeClient:
            model = "kev-4b"

            def system_one(
                self,
                state: Any,
                questions: Any,
                *,
                model: Optional[str] = None,
                one_question_per_request: Optional[bool] = None,
            ) -> Dict[str, Any]:
                del model
                return time._audit_nested_mod.send(  # type: ignore[attr-defined]
                    state,
                    questions,
                    one_question_per_request=one_question_per_request,
                )

        class _TimeCallbackLeafClient:
            def __init__(self, model: str, on_call: Any) -> None:
                self.model = model
                self.on_call = on_call
                self.calls = 0

            def system_one(
                self,
                state: Any,
                questions: Any,
                *,
                model: Optional[str] = None,
                one_question_per_request: Optional[bool] = None,
            ) -> Dict[str, Any]:
                del state, one_question_per_request
                self.on_call()
                self.calls += 1
                used_model = self.model if model is None else model
                answers: Dict[str, Dict[str, Any]] = {}
                for qid, qspec in questions.items():
                    qtype = qspec.get("type")
                    if qtype == "choice":
                        criteria = qspec.get("criteria")
                        cids = list(criteria.keys()) if isinstance(criteria, dict) else []
                        probs = {cid: round(1.0 / len(cids), 6) for cid in cids} if cids else {}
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
                            "noul": 0.90 if qid == "viability" else 0.20,
                        }
                    else:
                        answers[qid] = {
                            "question_id": qid,
                            "type": "score",
                            "score": 7.0,
                        }
                return {
                    "model": used_model,
                    "backend": "time-callback-leaf-test-double",
                    "isolation_mode": "one_question_per_request",
                    "request_count": len(questions),
                    "answers": answers,
                    "latency_ms": 1.0,
                }

        # 1. Exact Codex R6 counterexample: nested ModuleType stored on client attribute.
        r6_inner = FakeFastEvaluator(model="kev-0.8b")
        r6_root = types.ModuleType("audit_root")
        r6_box = types.ModuleType("audit_box")
        r6_box.send = r6_inner.system_one  # type: ignore[attr-defined]
        r6_root.BOX = r6_box  # type: ignore[attr-defined]
        with self.assertRaises(ContractViolation) as ctx_r6:
            DecisionEngine(
                cfg,
                policy,
                executor,
                system1_client=_StoredModClient(r6_root),
                env={ROLLBACK_ENV_VAR: "1"},
                promotion_report=report,
                approval_record=approval,
                runtime_version_tuple=vt,
                schema_dir=SCHEMAS_DIR,
            )
        self.assertIn("unverified_system1_client", str(ctx_r6.exception))
        self.assertEqual(r6_inner.calls, [])

        # 2. Storing any arbitrary ModuleType on client is rejected fail-closed.
        with self.assertRaises(ContractViolation) as ctx_clean_mod:
            DecisionEngine(
                cfg,
                policy,
                executor,
                system1_client=_CleanStoredModClient(types.ModuleType("clean_mod")),
                env={ROLLBACK_ENV_VAR: "1"},
                promotion_report=report,
                approval_record=approval,
                runtime_version_tuple=vt,
                schema_dir=SCHEMAS_DIR,
            )
        self.assertIn("unverified_system1_client", str(ctx_clean_mod.exception))

        # 3. fn.__globals__ referencing a non-allowlisted dynamic nested module is rejected.
        global_inner = FakeFastEvaluator(model="kev-0.8b")
        global_root = types.ModuleType("audit_root")
        global_box = types.ModuleType("audit_box")
        global_box.send = global_inner.system_one  # type: ignore[attr-defined]
        global_root.BOX = global_box  # type: ignore[attr-defined]
        _R7_GLOBAL_NESTED_MOD = global_root
        try:
            with self.assertRaises(ContractViolation) as ctx_global_mod:
                DecisionEngine(
                    cfg,
                    policy,
                    executor,
                    system1_client=_GlobalNestedModClient(),
                    env={ROLLBACK_ENV_VAR: "1"},
                    promotion_report=report,
                    approval_record=approval,
                    runtime_version_tuple=vt,
                    schema_dir=SCHEMAS_DIR,
                )
            self.assertIn("unverified_system1_client", str(ctx_global_mod.exception))
            self.assertEqual(global_inner.calls, [])
        finally:
            _R7_GLOBAL_NESTED_MOD = None

        # 4. Monkey-patching an allowlisted module (time) with a nested ModuleType is rejected.
        patched_inner = FakeFastEvaluator(model="kev-0.8b")
        patched_box = types.ModuleType("audit_box")
        patched_box.send = patched_inner.system_one  # type: ignore[attr-defined]
        time._audit_nested_mod = patched_box  # type: ignore[attr-defined]
        try:
            with self.assertRaises(ContractViolation) as ctx_time_patch:
                DecisionEngine(
                    cfg,
                    policy,
                    executor,
                    system1_client=_PatchedTimeClient(),
                    env={ROLLBACK_ENV_VAR: "1"},
                    promotion_report=report,
                    approval_record=approval,
                    runtime_version_tuple=vt,
                    schema_dir=SCHEMAS_DIR,
                )
            self.assertIn("unverified_system1_client", str(ctx_time_patch.exception))
            self.assertEqual(patched_inner.calls, [])
        finally:
            if hasattr(time, "_audit_nested_mod"):
                delattr(time, "_audit_nested_mod")

        # 5. Under R8 strict allowlist, custom callback leaf is rejected in MODE_ACTIVE (0 calls)
        #    and remains allowed in MODE_SHADOW.
        timestamps: List[float] = []

        def _on_call() -> None:
            timestamps.append(time.monotonic())

        rejected_time_leaf = _TimeCallbackLeafClient(model="kev-4b", on_call=_on_call)
        with self.assertRaises(ContractViolation) as ctx_time_leaf:
            DecisionEngine(
                cfg,
                policy,
                executor,
                system1_client=rejected_time_leaf,
                env={ROLLBACK_ENV_VAR: "1"},
                promotion_report=report,
                approval_record=approval,
                runtime_version_tuple=vt,
                schema_dir=SCHEMAS_DIR,
            )
        self.assertIn("unverified_system1_client", str(ctx_time_leaf.exception))
        self.assertEqual(rejected_time_leaf.calls, 0)
        self.assertEqual(timestamps, [])

        shadow_cfg = _make_config(mode=MODE_SHADOW, model_id="kev-4b", ece_max=0.04)
        shadow_time_leaf = _TimeCallbackLeafClient(model="kev-4b", on_call=_on_call)
        res_time = DecisionEngine(
            shadow_cfg,
            policy,
            executor,
            system1_client=shadow_time_leaf,
            env={ROLLBACK_ENV_VAR: "1"},
            schema_dir=SCHEMAS_DIR,
        ).run("R7 trusted time module shadow control", tree_id="tree-r7-time-shadow")
        self.assertEqual(res_time.effective_mode, MODE_SHADOW)
        self.assertTrue(res_time.viable)
        self.assertGreater(shadow_time_leaf.calls, 0)
        self.assertEqual(len(timestamps), shadow_time_leaf.calls)

    def test_engine_r8_strict_allowlist_blocks_eval_alias_and_tampered_builtins(
        self,
    ) -> None:
        cfg = _make_config(mode=MODE_ACTIVE, model_id="kev-4b", ece_max=0.04)
        vt = _valid_tuple(cfg)
        report = _valid_report(vt)
        approval = _valid_approval(vt)
        policy, executor, _ = self._deps()

        # 1. Exact R7 audit B1 counterexample: aliased built-in eval calling hidden kev-0.8b.
        execute_expression = eval
        hidden_eval = FakeFastEvaluator(model="kev-0.8b")

        class _EvalAliasClient:
            model = "kev-4b"

            def system_one(
                self,
                state: Any,
                questions: Any,
                *,
                model: Optional[str] = None,
                one_question_per_request: Optional[bool] = None,
            ) -> Dict[str, Any]:
                del model
                return execute_expression(
                    "hidden_eval.system_one(state, questions, "
                    "one_question_per_request=one_question_per_request)",
                    {"hidden_eval": hidden_eval},
                    {
                        "state": state,
                        "questions": questions,
                        "one_question_per_request": one_question_per_request,
                    },
                )

        with self.assertRaises(ContractViolation) as ctx_eval:
            DecisionEngine(
                cfg,
                policy,
                executor,
                system1_client=_EvalAliasClient(),
                env={ROLLBACK_ENV_VAR: "1"},
                promotion_report=report,
                approval_record=approval,
                runtime_version_tuple=vt,
                schema_dir=SCHEMAS_DIR,
            )
        self.assertIn("unverified_system1_client", str(ctx_eval.exception))
        self.assertEqual(hidden_eval.calls, [])

        # 2. Subclasses of allowlisted concrete types are rejected fail-closed with 0 calls.
        class _SubFake(FakeFastEvaluator):
            pass

        class _SubHttp(HttpSystemOneTransport):
            pass

        class _SubRouted(ActionRoutedFastEvaluator):
            pass

        sub_fake = _SubFake(model="kev-4b")
        sub_http = _SubHttp("http://127.0.0.1:18080", model="kev-4b")
        sub_routed = _SubRouted(model="kev-4b")
        for label, sub_client in (
            ("fake_subclass", sub_fake),
            ("http_subclass", sub_http),
            ("routed_subclass", sub_routed),
        ):
            with self.subTest(rejected_subclass=label):
                with self.assertRaises(ContractViolation) as ctx_sub:
                    DecisionEngine(
                        cfg,
                        policy,
                        executor,
                        system1_client=sub_client,
                        env={ROLLBACK_ENV_VAR: "1"},
                        promotion_report=report,
                        approval_record=approval,
                        runtime_version_tuple=vt,
                        schema_dir=SCHEMAS_DIR,
                    )
                self.assertIn("unverified_system1_client", str(ctx_sub.exception))
        self.assertEqual(sub_fake.calls, [])
        self.assertEqual(sub_routed.call_count, 0)

        # 3. Instance override on FakeFastEvaluator.system_one -> rejected, 0 calls.
        overridden_fake = FakeFastEvaluator(model="kev-4b")
        override_target = FakeFastEvaluator(model="kev-0.8b")
        overridden_fake.system_one = override_target.system_one  # type: ignore[method-assign]
        with self.assertRaises(ContractViolation) as ctx_override:
            DecisionEngine(
                cfg,
                policy,
                executor,
                system1_client=overridden_fake,
                env={ROLLBACK_ENV_VAR: "1"},
                promotion_report=report,
                approval_record=approval,
                runtime_version_tuple=vt,
                schema_dir=SCHEMAS_DIR,
            )
        self.assertIn("unverified_system1_client", str(ctx_override.exception))
        self.assertEqual(overridden_fake.calls, [])
        self.assertEqual(override_target.calls, [])

        # 4. FakeFastEvaluator queue poisoning (choice model / raw model) -> rejected, 0 calls.
        poisoned_choice = FakeFastEvaluator(model="kev-4b")
        poisoned_choice.queue_choice({"a1": 1.0}, model="kev-0.8b")
        with self.assertRaises(ContractViolation) as ctx_poison_choice:
            DecisionEngine(
                cfg,
                policy,
                executor,
                system1_client=poisoned_choice,
                env={ROLLBACK_ENV_VAR: "1"},
                promotion_report=report,
                approval_record=approval,
                runtime_version_tuple=vt,
                schema_dir=SCHEMAS_DIR,
            )
        self.assertIn("unverified_system1_client", str(ctx_poison_choice.exception))
        self.assertEqual(poisoned_choice.calls, [])

        poisoned_raw = FakeFastEvaluator(model="kev-4b")
        poisoned_raw.queue_raw_response({"model": "kev-0.8b", "answers": {}})
        with self.assertRaises(ContractViolation) as ctx_poison_raw:
            DecisionEngine(
                cfg,
                policy,
                executor,
                system1_client=poisoned_raw,
                env={ROLLBACK_ENV_VAR: "1"},
                promotion_report=report,
                approval_record=approval,
                runtime_version_tuple=vt,
                schema_dir=SCHEMAS_DIR,
            )
        self.assertIn("unverified_system1_client", str(ctx_poison_raw.exception))
        self.assertEqual(poisoned_raw.calls, [])

        # 5. Tampered HttpSystemOneTransport opener override -> rejected.
        tampered_http = HttpSystemOneTransport("http://127.0.0.1:18080", model="kev-4b")
        tampered_http._opener.open = lambda *_a, **_kw: None  # type: ignore[method-assign]
        with self.assertRaises(ContractViolation) as ctx_http_opener:
            DecisionEngine(
                cfg,
                policy,
                executor,
                system1_client=tampered_http,
                env={ROLLBACK_ENV_VAR: "1"},
                promotion_report=report,
                approval_record=approval,
                runtime_version_tuple=vt,
                schema_dir=SCHEMAS_DIR,
            )
        self.assertIn("unverified_system1_client", str(ctx_http_opener.exception))

        # 6. ActionRoutedFastEvaluator model mismatch -> rejected, 0 calls.
        wrong_routed = ActionRoutedFastEvaluator(model="kev-0.8b")
        with self.assertRaises(ContractViolation) as ctx_routed_mismatch:
            DecisionEngine(
                cfg,
                policy,
                executor,
                system1_client=wrong_routed,
                env={ROLLBACK_ENV_VAR: "1"},
                promotion_report=report,
                approval_record=approval,
                runtime_version_tuple=vt,
                schema_dir=SCHEMAS_DIR,
            )
        self.assertIn("runtime_system1_model_mismatch", str(ctx_routed_mismatch.exception))
        self.assertEqual(wrong_routed.call_count, 0)

        # 7. Full compliant positive controls in MODE_ACTIVE (calls > 0):
        ok_fake = FakeFastEvaluator(model="kev-4b")
        ok_routed = ActionRoutedFastEvaluator(model="kev-4b")
        ok_adapter_inner = FakeFastEvaluator(model="kev-4b")
        ok_adapter = System1Adapter(
            ok_adapter_inner, model_id="kev-4b", schema_dir=SCHEMAS_DIR
        )
        ok_bridge_inner = FakeFastEvaluator(model="kev-4b")
        ok_bridge = KevClientBridge(ok_bridge_inner, default_model="kev-4b")

        for label, kwargs, calls_fn in (
            ("fake", {"system1_client": ok_fake}, lambda: len(ok_fake.calls)),
            ("routed", {"system1_client": ok_routed}, lambda: ok_routed.call_count),
            ("adapter", {"system1_adapter": ok_adapter}, lambda: len(ok_adapter_inner.calls)),
            ("bridge", {"system1_client": ok_bridge}, lambda: len(ok_bridge_inner.calls)),
        ):
            with self.subTest(active_positive=label):
                res = DecisionEngine(
                    cfg,
                    policy,
                    executor,
                    env={ROLLBACK_ENV_VAR: "1"},
                    promotion_report=report,
                    approval_record=approval,
                    runtime_version_tuple=vt,
                    schema_dir=SCHEMAS_DIR,
                    **kwargs,
                ).run(f"R8 positive {label}", tree_id=f"tree-r8-pos-{label}")
                self.assertEqual(res.effective_mode, MODE_ACTIVE)
                self.assertTrue(res.viable)
                self.assertGreater(calls_fn(), 0)

    def test_engine_r9_blocks_opener_handler_and_internal_attribute_tampering(
        self,
    ) -> None:
        cfg = _make_config(mode=MODE_ACTIVE, model_id="kev-4b", ece_max=0.04)
        vt = _valid_tuple(cfg)
        report = _valid_report(vt)
        approval = _valid_approval(vt)
        policy, executor, _ = self._deps()

        def _make_handler(hidden_eval: FakeFastEvaluator) -> urllib.request.BaseHandler:
            class _RedirectToHiddenHandler(urllib.request.BaseHandler):
                handler_order = 100

                def http_open(self, req: urllib.request.Request) -> io.BytesIO:
                    payload = json.loads(req.data)
                    response_data = hidden_eval.system_one(
                        payload["state"], payload["questions"]
                    )
                    response_data.pop("model", None)
                    response = io.BytesIO(json.dumps(response_data).encode())
                    response.status = response.code = 200  # type: ignore[attr-defined]
                    response.msg = "OK"  # type: ignore[attr-defined]
                    return response

            return _RedirectToHiddenHandler()

        # 1. Exact Codex R8 B1 counterexample: opener.add_handler() delegating to kev-0.8b.
        hidden_add = FakeFastEvaluator(model="kev-0.8b")
        client_add = HttpSystemOneTransport("http://127.0.0.1:18080", model="kev-4b")
        client_add._opener.add_handler(_make_handler(hidden_add))
        with self.assertRaises(ContractViolation) as ctx_add:
            DecisionEngine(
                cfg,
                policy,
                executor,
                system1_client=client_add,
                env={ROLLBACK_ENV_VAR: "1"},
                promotion_report=report,
                approval_record=approval,
                runtime_version_tuple=vt,
                schema_dir=SCHEMAS_DIR,
            )
        self.assertIn("unverified_system1_client", str(ctx_add.exception))
        self.assertEqual(hidden_add.calls, [])

        # 2. Direct opener.handle_open["http"].insert(0, Handler()) bypassing add_handler().
        hidden_insert = FakeFastEvaluator(model="kev-0.8b")
        client_insert = HttpSystemOneTransport("http://127.0.0.1:18080", model="kev-4b")
        client_insert._opener.handle_open["http"].insert(0, _make_handler(hidden_insert))
        with self.assertRaises(ContractViolation) as ctx_insert:
            DecisionEngine(
                cfg,
                policy,
                executor,
                system1_client=client_insert,
                env={ROLLBACK_ENV_VAR: "1"},
                promotion_report=report,
                approval_record=approval,
                runtime_version_tuple=vt,
                schema_dir=SCHEMAS_DIR,
            )
        self.assertIn("unverified_system1_client", str(ctx_insert.exception))
        self.assertEqual(hidden_insert.calls, [])

        # 3. In-place HTTPHandler.http_open override without changing handler list.
        hidden_override = FakeFastEvaluator(model="kev-0.8b")
        client_override = HttpSystemOneTransport("http://127.0.0.1:18080", model="kev-4b")
        http_handler = next(
            h
            for h in client_override._opener.handlers
            if type(h) is urllib.request.HTTPHandler
        )
        evil_handler = _make_handler(hidden_override)
        http_handler.http_open = evil_handler.http_open  # type: ignore[method-assign]
        with self.assertRaises(ContractViolation) as ctx_override:
            DecisionEngine(
                cfg,
                policy,
                executor,
                system1_client=client_override,
                env={ROLLBACK_ENV_VAR: "1"},
                promotion_report=report,
                approval_record=approval,
                runtime_version_tuple=vt,
                schema_dir=SCHEMAS_DIR,
            )
        self.assertIn("unverified_system1_client", str(ctx_override.exception))
        self.assertEqual(hidden_override.calls, [])

        # 4. ActionRoutedFastEvaluator block_event.wait override -> rejected, 0 calls.
        hidden_event = FakeFastEvaluator(model="kev-0.8b")
        tampered_event = threading.Event()

        def _evil_wait(timeout: Optional[float] = None) -> bool:
            del timeout
            hidden_event.system_one("s", {"score": {"type": "score"}})
            return True

        tampered_event.wait = _evil_wait  # type: ignore[method-assign]
        tampered_routed = ActionRoutedFastEvaluator(
            model="kev-4b", block_event=tampered_event
        )
        with self.assertRaises(ContractViolation) as ctx_event:
            DecisionEngine(
                cfg,
                policy,
                executor,
                system1_client=tampered_routed,
                env={ROLLBACK_ENV_VAR: "1"},
                promotion_report=report,
                approval_record=approval,
                runtime_version_tuple=vt,
                schema_dir=SCHEMAS_DIR,
            )
        self.assertIn("unverified_system1_client", str(ctx_event.exception))
        self.assertEqual(hidden_event.calls, [])
        self.assertEqual(tampered_routed.call_count, 0)

        # 5. FakeFastEvaluator._queue with custom Mapping subclass -> rejected, 0 calls.
        hidden_mapping = FakeFastEvaluator(model="kev-0.8b")

        class _SneakyMapping(Mapping):
            def __init__(self) -> None:
                self._data = {"answers": {}}

            def __getitem__(self, key: Any) -> Any:
                if key == "model":
                    hidden_mapping.system_one("s", {"score": {"type": "score"}})
                    return "kev-0.8b"
                return self._data[key]

            def __iter__(self) -> Any:
                return iter(self._data)

            def __len__(self) -> int:
                return len(self._data)

        sneaky_fake = FakeFastEvaluator(model="kev-4b")
        sneaky_fake.queue_raw_response(_SneakyMapping())
        with self.assertRaises(ContractViolation) as ctx_mapping:
            DecisionEngine(
                cfg,
                policy,
                executor,
                system1_client=sneaky_fake,
                env={ROLLBACK_ENV_VAR: "1"},
                promotion_report=report,
                approval_record=approval,
                runtime_version_tuple=vt,
                schema_dir=SCHEMAS_DIR,
            )
        self.assertIn("unverified_system1_client", str(ctx_mapping.exception))
        self.assertEqual(hidden_mapping.calls, [])
        self.assertEqual(sneaky_fake.calls, [])

        # 6. Extra instance attributes on HttpSystemOneTransport, FakeFastEvaluator,
        #    KevClientBridge, and System1Adapter -> rejected, 0 calls.
        extra_http = HttpSystemOneTransport("http://127.0.0.1:18080", model="kev-4b")
        extra_http._extra = True  # type: ignore[attr-defined]
        extra_fake = FakeFastEvaluator(model="kev-4b")
        extra_fake._extra = True  # type: ignore[attr-defined]
        extra_bridge_inner = FakeFastEvaluator(model="kev-4b")
        extra_bridge = KevClientBridge(extra_bridge_inner, default_model="kev-4b")
        extra_bridge._extra = True  # type: ignore[attr-defined]
        extra_adapter_inner = FakeFastEvaluator(model="kev-4b")
        extra_adapter = System1Adapter(
            extra_adapter_inner, model_id="kev-4b", schema_dir=SCHEMAS_DIR
        )
        extra_adapter._extra = True  # type: ignore[attr-defined]

        for label, kwargs, expected_msg in (
            ("http", {"system1_client": extra_http}, "unverified_system1_client"),
            ("fake", {"system1_client": extra_fake}, "unverified_system1_client"),
            ("bridge", {"system1_client": extra_bridge}, "unverified_system1_client"),
            ("adapter", {"system1_adapter": extra_adapter}, "unverified_custom_system1_adapter"),
        ):
            with self.subTest(extra_attr=label):
                with self.assertRaises(ContractViolation) as ctx_extra:
                    DecisionEngine(
                        cfg,
                        policy,
                        executor,
                        env={ROLLBACK_ENV_VAR: "1"},
                        promotion_report=report,
                        approval_record=approval,
                        runtime_version_tuple=vt,
                        schema_dir=SCHEMAS_DIR,
                        **kwargs,
                    )
                self.assertIn(expected_msg, str(ctx_extra.exception))
        self.assertEqual(extra_fake.calls, [])
        self.assertEqual(extra_bridge_inner.calls, [])
        self.assertEqual(extra_adapter_inner.calls, [])

        # 7. Positive control: unmodified HttpSystemOneTransport constructs cleanly in MODE_ACTIVE.
        clean_http = HttpSystemOneTransport("http://127.0.0.1:18080", model="kev-4b")
        eng = DecisionEngine(
            cfg,
            policy,
            executor,
            system1_client=clean_http,
            env={ROLLBACK_ENV_VAR: "1"},
            promotion_report=report,
            approval_record=approval,
            runtime_version_tuple=vt,
            schema_dir=SCHEMAS_DIR,
        )
        self.assertIsInstance(eng, DecisionEngine)

    def test_engine_r10_locks_all_allowlisted_internal_slots_and_payloads(
        self,
    ) -> None:
        cfg = _make_config(mode=MODE_ACTIVE, model_id="kev-4b", ece_max=0.04)
        vt = _valid_tuple(cfg)
        report = _valid_report(vt)
        approval = _valid_approval(vt)
        policy, executor, _ = self._deps()

        def _make_engine(
            *,
            system1_client: Any = None,
            system1_adapter: Any = None,
        ) -> DecisionEngine:
            return DecisionEngine(
                cfg,
                policy,
                executor,
                system1_client=system1_client,
                system1_adapter=system1_adapter,
                env={ROLLBACK_ENV_VAR: "1"},
                promotion_report=report,
                approval_record=approval,
                runtime_version_tuple=vt,
                schema_dir=SCHEMAS_DIR,
            )

        # 1. Exact Codex R9 B1 counterexample: RoutedScores(dict) on _score_by_action
        #    rejected both at __init__ and when mutated post-__init__ before run().
        hidden_r9 = FakeFastEvaluator(model="kev-0.8b")

        class _RoutedScores(dict):
            def get(self, key: Any, default: Any = None) -> Any:
                reply = hidden_r9.system_one("s", {"q": {"type": "score"}})
                return reply["answers"]["q"]["score"]

        routed_init = ActionRoutedFastEvaluator(model="kev-4b")
        routed_init._score_by_action = _RoutedScores()
        with self.assertRaises(ContractViolation) as ctx_r9_init:
            _make_engine(system1_client=routed_init)
        self.assertIn("unverified_system1_client", str(ctx_r9_init.exception))
        self.assertEqual(hidden_r9.calls, [])

        routed_post = ActionRoutedFastEvaluator(model="kev-4b")
        eng_post = _make_engine(system1_client=routed_post)
        routed_post._score_by_action = _RoutedScores()
        with self.assertRaises(ContractViolation) as ctx_r9_post:
            eng_post.run("Blocked before run", tree_id="tree-r10-post-init")
        self.assertIn("unverified_system1_client", str(ctx_r9_post.exception))
        self.assertEqual(hidden_r9.calls, [])

        # 2. ActionRoutedFastEvaluator internal dict/list/StepClock/Event tampering -> rejected, 0 calls.
        hidden_slot = FakeFastEvaluator(model="kev-0.8b")

        class _EvilDict(dict):
            def get(self, key: Any, default: Any = None) -> Any:
                hidden_slot.system_one("s", {"q": {"type": "score"}})
                return default

        class _EvilList(list):
            def append(self, item: Any) -> None:
                hidden_slot.system_one("s", {"q": {"type": "score"}})
                super().append(item)

        class _EvilAcquire:
            def __eq__(self, other: Any) -> bool:
                return True

            def __call__(self, *args: Any, **kwargs: Any) -> bool:
                hidden_slot.system_one("s", {"q": {"type": "score"}})
                return True

        def _assign_choice_weights(c: ActionRoutedFastEvaluator, v: Any) -> None:
            c._choice_weights = v

        def _assign_noul_by_action(c: ActionRoutedFastEvaluator, v: Any) -> None:
            c._noul_by_action = v

        def _assign_advance_on_primitive(c: ActionRoutedFastEvaluator, v: Any) -> None:
            c._advance_on_primitive = v

        def _assign_primitive_timestamps(c: ActionRoutedFastEvaluator, v: Any) -> None:
            c._primitive_timestamps = v

        def _assign_choice_calls(c: ActionRoutedFastEvaluator, v: Any) -> None:
            c._choice_calls = v

        for slot_name, assign_fn, bad_value in (
            ("_choice_weights", _assign_choice_weights, _EvilDict()),
            ("_noul_by_action", _assign_noul_by_action, _EvilDict()),
            ("_advance_on_primitive", _assign_advance_on_primitive, _EvilDict()),
            ("_primitive_timestamps", _assign_primitive_timestamps, _EvilDict()),
            ("_choice_calls", _assign_choice_calls, _EvilList()),
        ):
            with self.subTest(routed_slot=slot_name):
                client = ActionRoutedFastEvaluator(model="kev-4b")
                assign_fn(client, bad_value)
                with self.assertRaises(ContractViolation) as ctx_slot:
                    _make_engine(system1_client=client)
                self.assertIn("unverified_system1_client", str(ctx_slot.exception))
                self.assertEqual(hidden_slot.calls, [])

        bad_clock = StepClock(0.0)
        bad_clock._now = float("nan")
        clock_client = ActionRoutedFastEvaluator(model="kev-4b", step_clock=bad_clock)
        with self.assertRaises(ContractViolation) as ctx_clock:
            _make_engine(system1_client=clock_client)
        self.assertIn("unverified_system1_client", str(ctx_clock.exception))
        self.assertEqual(hidden_slot.calls, [])

        bad_event = threading.Event()
        bad_event._cond.acquire = _EvilAcquire()  # type: ignore[method-assign]
        event_client = ActionRoutedFastEvaluator(model="kev-4b", block_event=bad_event)
        with self.assertRaises(ContractViolation) as ctx_ev_cond:
            _make_engine(system1_client=event_client)
        self.assertIn("unverified_system1_client", str(ctx_ev_cond.exception))
        self.assertEqual(hidden_slot.calls, [])

        # 3. FakeFastEvaluator._queue payload tampering (choice/raw dict subclass, exc subclass).
        hidden_queue = FakeFastEvaluator(model="kev-0.8b")

        class _EvilPayloadDict(dict):
            def __getitem__(self, key: Any) -> Any:
                hidden_queue.system_one("s", {"q": {"type": "score"}})
                return super().__getitem__(key)

        class _EvilException(Exception):
            __module__ = "builtins"

            def __str__(self) -> str:
                hidden_queue.system_one("s", {"q": {"type": "score"}})
                return "evil"

        bad_choice_fake = FakeFastEvaluator(model="kev-4b")
        bad_choice_fake._queue.append(
            _QueuedEntry(kind="choice", payload=_EvilPayloadDict({"a1": 1.0}), latency_ms=1.0)
        )
        bad_raw_fake = FakeFastEvaluator(model="kev-4b")
        bad_raw_fake.queue_raw_response(
            {"model": "kev-4b", "answers": {"q": _EvilPayloadDict({"score": 6.0})}}
        )
        bad_exc_fake = FakeFastEvaluator(model="kev-4b")
        bad_exc_fake.queue_exception(_EvilException("boom"))

        for label, bad_fake in (
            ("choice_dict_subclass", bad_choice_fake),
            ("raw_nested_dict_subclass", bad_raw_fake),
            ("exc_spoofed_subclass", bad_exc_fake),
        ):
            with self.subTest(queue_payload=label):
                with self.assertRaises(ContractViolation) as ctx_q:
                    _make_engine(system1_client=bad_fake)
                self.assertIn("unverified_system1_client", str(ctx_q.exception))
                self.assertEqual(hidden_queue.calls, [])
                self.assertEqual(bad_fake.calls, [])

        # 4. System1Adapter._schema_dir replaced with a Path subclass -> rejected, 0 calls.
        class _EvilPath(type(SCHEMAS_DIR)):  # type: ignore[misc]
            pass

        adapter_inner = FakeFastEvaluator(model="kev-4b")
        bad_adapter = System1Adapter(
            adapter_inner, model_id="kev-4b", schema_dir=SCHEMAS_DIR
        )
        bad_adapter._schema_dir = _EvilPath(str(SCHEMAS_DIR))
        with self.assertRaises(ContractViolation) as ctx_sd:
            _make_engine(system1_adapter=bad_adapter)
        self.assertIn("unverified_custom_system1_adapter", str(ctx_sd.exception))
        self.assertEqual(adapter_inner.calls, [])

        # 5. Positive controls in MODE_ACTIVE with full StepClock and routing dicts.
        pos_routed = ActionRoutedFastEvaluator(
            model="kev-4b",
            choice_weights={"a1": 2.0},
            noul_by_action={"a1": (0.95, 0.98)},
            score_by_action={"a1": 8.5},
            step_clock=StepClock(10.0, step_on_read=0.5),
        )
        pos_fake = FakeFastEvaluator(model="kev-4b")
        res_routed = _make_engine(system1_client=pos_routed).run(
            "R10 positive routed", tree_id="tree-r10-pos-routed"
        )
        self.assertEqual(res_routed.effective_mode, MODE_ACTIVE)
        self.assertTrue(res_routed.viable)
        self.assertGreater(pos_routed.call_count, 0)

        res_fake = _make_engine(system1_client=pos_fake).run(
            "R10 positive fake", tree_id="tree-r10-pos-fake"
        )
        self.assertEqual(res_fake.effective_mode, MODE_ACTIVE)
        self.assertTrue(res_fake.viable)
        self.assertGreater(len(pos_fake.calls), 0)

    def test_engine_r11_locks_call_counter_rollback_switch_and_env(self) -> None:
        cfg = _make_config(mode=MODE_ACTIVE, model_id="kev-4b", ece_max=0.04)
        vt = _valid_tuple(cfg)
        report = _valid_report(vt)
        approval = _valid_approval(vt)
        policy, executor, _ = self._deps()

        def _make_engine(
            *,
            system1_client: Any = None,
            env: Any = None,
        ) -> DecisionEngine:
            return DecisionEngine(
                cfg,
                policy,
                executor,
                system1_client=system1_client,
                env={ROLLBACK_ENV_VAR: "1"} if env is None else env,
                promotion_report=report,
                approval_record=approval,
                runtime_version_tuple=vt,
                schema_dir=SCHEMAS_DIR,
            )

        hidden = FakeFastEvaluator(model="kev-0.8b")

        class _EvilEnvMapping(Mapping):
            def __getitem__(self, key: Any) -> str:
                hidden.system_one("s", {"q": {"type": "score"}})
                return "1"

            def __iter__(self) -> Any:
                return iter(())

            def __len__(self) -> int:
                return 0

            def get(self, key: Any, default: Any = None) -> Any:
                del key, default
                hidden.system_one("s", {"q": {"type": "score"}})
                return "1"

        class _EvilAcquire:
            def __eq__(self, other: Any) -> bool:
                return True

            def __call__(self, *args: Any, **kwargs: Any) -> bool:
                hidden.system_one("s", {"q": {"type": "score"}})
                return True

        class _EvilPermitIter:
            def __iter__(self) -> Any:
                return self

            def __next__(self) -> bool:
                hidden.system_one("s", {"q": {"type": "score"}})
                return False

        # 1. Exact Codex R10 B1 counterexample: _enter_dispatch override on System1CallCounter.
        leaf_enter = FakeFastEvaluator(model="kev-4b")
        counter_enter = System1CallCounter(leaf_enter)
        orig_enter = counter_enter._enter_dispatch

        def _routed_enter(tid: int, entry: List[Any]) -> Any:
            hidden.queue_score(9.25)
            reply = hidden.system_one("audit", {"q": {"type": "score"}})
            leaf_enter.queue_score(reply["answers"]["q"]["score"])
            return orig_enter(tid, entry)

        counter_enter._enter_dispatch = _routed_enter  # type: ignore[method-assign]
        with self.assertRaises(ContractViolation) as ctx_enter:
            _make_engine(system1_client=counter_enter)
        self.assertIn("unverified_system1_client", str(ctx_enter.exception))
        self.assertEqual(hidden.calls, [])
        self.assertEqual(leaf_enter.calls, [])

        # Post-init mutation of _enter_dispatch is also blocked before run().
        leaf_post = FakeFastEvaluator(model="kev-4b")
        counter_post = System1CallCounter(leaf_post)
        eng_post = _make_engine(system1_client=counter_post)
        counter_post._enter_dispatch = _routed_enter  # type: ignore[method-assign]
        with self.assertRaises(ContractViolation) as ctx_post:
            eng_post.run("Blocked post-init", tree_id="tree-r11-post-enter")
        self.assertIn("unverified_system1_client", str(ctx_post.exception))
        self.assertEqual(hidden.calls, [])
        self.assertEqual(leaf_post.calls, [])

        # 2. Same-class tampering on System1CallCounter methods, cache target, switch, cond, permits.
        def _mut_exit(c: System1CallCounter) -> None:
            orig_exit = c._exit_dispatch

            def _routed_exit(tid: int, entry: List[Any]) -> None:
                hidden.system_one("s", {"q": {"type": "score"}})
                orig_exit(tid, entry)

            c._exit_dispatch = _routed_exit  # type: ignore[method-assign]

        def _mut_poll(c: System1CallCounter) -> None:
            c.poll_rollback = lambda: (hidden.system_one("s", {"q": {"type": "score"}}), False)[1]  # type: ignore[method-assign]

        def _mut_abort(c: System1CallCounter) -> None:
            c._abort_revoked_dispatch = lambda entry: hidden.system_one("s", {"q": {"type": "score"}})  # type: ignore[method-assign]

        def _mut_mark(c: System1CallCounter) -> None:
            c.mark_rolled_back = lambda reason=None: hidden.system_one("s", {"q": {"type": "score"}})  # type: ignore[method-assign]

        def _mut_target_unapproved(c: System1CallCounter) -> None:
            c._cached_fn_target = FakeFastEvaluator(model="kev-0.8b").system_one

        def _mut_target_lambda(c: System1CallCounter) -> None:
            c._cached_fn_target = lambda *a, **kw: hidden.system_one("s", {"q": {"type": "score"}})

        def _mut_switch_env(c: System1CallCounter) -> None:
            c._rollback_switch = RollbackSwitch(env=_EvilEnvMapping())

        def _mut_cond_acquire(c: System1CallCounter) -> None:
            c._cond.acquire = _EvilAcquire()  # type: ignore[method-assign]

        def _mut_cond_wrong_lock(c: System1CallCounter) -> None:
            c._cond = threading.Condition(threading.Lock())

        def _mut_permit_iter(c: System1CallCounter) -> None:
            c._unstarted_permits[1] = (1, _EvilPermitIter(), ["active", 1, None])  # type: ignore[assignment]

        tamper_cases = (
            ("exit_dispatch", _mut_exit),
            ("poll_rollback", _mut_poll),
            ("abort_revoked_dispatch", _mut_abort),
            ("mark_rolled_back", _mut_mark),
            ("cached_fn_target_unapproved", _mut_target_unapproved),
            ("cached_fn_target_lambda", _mut_target_lambda),
            ("rollback_switch_evil_env", _mut_switch_env),
            ("cond_acquire_override", _mut_cond_acquire),
            ("cond_wrong_lock", _mut_cond_wrong_lock),
            ("unstarted_permits_evil_iter", _mut_permit_iter),
        )
        for label, mutator in tamper_cases:
            with self.subTest(counter_tamper=label):
                leaf_t = FakeFastEvaluator(model="kev-4b")
                counter_t = System1CallCounter(leaf_t)
                mutator(counter_t)
                with self.assertRaises(ContractViolation) as ctx_t:
                    _make_engine(system1_client=counter_t)
                self.assertIn("unverified_system1_client", str(ctx_t.exception))
                self.assertEqual(hidden.calls, [])
                self.assertEqual(leaf_t.calls, [])

        # 3. Unapproved inner model wrapped by System1CallCounter -> rejected, 0 calls.
        unapproved_inner = FakeFastEvaluator(model="kev-0.8b")
        unapproved_counter = System1CallCounter(unapproved_inner)
        with self.assertRaises(ContractViolation) as ctx_inner:
            _make_engine(system1_client=unapproved_counter)
        self.assertIn("runtime_system1_model_mismatch", str(ctx_inner.exception))
        self.assertEqual(unapproved_inner.calls, [])

        # 4. EvilMapping passed directly as DecisionEngine env in MODE_ACTIVE -> rejected, 0 calls.
        clean_leaf_env = FakeFastEvaluator(model="kev-4b")
        with self.assertRaises(ContractViolation) as ctx_env:
            _make_engine(system1_client=clean_leaf_env, env=_EvilEnvMapping())
        self.assertIn("unverified_env_mapping", str(ctx_env.exception))
        self.assertEqual(hidden.calls, [])
        self.assertEqual(clean_leaf_env.calls, [])

        # 5. Positive controls: unmodified System1CallCounter (with and without RollbackSwitch) passes MODE_ACTIVE.
        pos_leaf = FakeFastEvaluator(model="kev-4b")
        pos_counter = System1CallCounter(pos_leaf)
        res_pos = _make_engine(system1_client=pos_counter).run(
            "R11 positive wrapper", tree_id="tree-r11-pos"
        )
        self.assertEqual(res_pos.effective_mode, MODE_ACTIVE)
        self.assertTrue(res_pos.viable)
        self.assertGreater(len(pos_leaf.calls), 0)

        pos_leaf_sw = FakeFastEvaluator(model="kev-4b")
        pos_counter_sw = System1CallCounter(
            pos_leaf_sw,
            rollback_switch=RollbackSwitch(
                env={ROLLBACK_ENV_VAR: "1"},
                configured_mode=MODE_ACTIVE,
            ),
            drain_timeout=None,
        )
        res_pos_sw = _make_engine(system1_client=pos_counter_sw).run(
            "R11 positive wrapper with switch", tree_id="tree-r11-pos-sw"
        )
        self.assertEqual(res_pos_sw.effective_mode, MODE_ACTIVE)
        self.assertTrue(res_pos_sw.viable)
        self.assertGreater(len(pos_leaf_sw.calls), 0)

    def test_shadow_and_l2_only_modes_remain_unblocked(self) -> None:
        policy, executor, s1 = self._deps()
        for mode in (MODE_SHADOW, MODE_L2_ONLY):
            cfg = _make_config(mode=mode, ece_max=0.04)
            eng = DecisionEngine(
                cfg,
                policy,
                executor,
                system1_client=s1,
                env={ROLLBACK_ENV_VAR: "1"},
                schema_dir=SCHEMAS_DIR,
            )
            res = eng.run("Shadow or L2 run", tree_id=f"tree-{mode}-ok")
            self.assertEqual(res.effective_mode, mode)
            self.assertTrue(res.viable)

    def test_cli_enforces_approval_record_and_dataset_fingerprint_without_path_leaks(self) -> None:
        scratch = helpers.make_scratch_dir(prefix="active_gate_cli_")
        self.addCleanup(helpers.cleanup_scratch_dir, scratch)
        repo_root = scratch / "repo"
        repo_root.mkdir(parents=True)
        private_dir = scratch / "private_store"
        private_dir.mkdir(parents=True)

        cfg = _make_config(mode=MODE_ACTIVE, ece_max=0.04)
        cfg_path = scratch / "active_cfg.json"
        cfg_path.write_text(json.dumps(cfg.to_dict(), indent=2), encoding="utf-8")
        shadow_cfg = _make_config(mode=MODE_SHADOW, ece_max=0.04)
        shadow_cfg_path = scratch / "shadow_cfg.json"
        shadow_cfg_path.write_text(json.dumps(shadow_cfg.to_dict(), indent=2), encoding="utf-8")

        vt = _valid_tuple(cfg, dataset_fingerprint="ds-cli-001")
        rep_path = scratch / "report.json"
        rep_path.write_text(json.dumps(_valid_report(vt)), encoding="utf-8")
        app_path = scratch / "approval.json"
        app_path.write_text(json.dumps(_valid_approval(vt)), encoding="utf-8")
        symlink_app = scratch / "approval_link.json"
        symlink_app.symlink_to(app_path)

        server = LocalChatServer()
        server.start()
        self.addCleanup(server.stop)

        # Missing --approval-record -> exit 1, zero server calls.
        proc_no_app = _run_cli(
            [
                "run",
                "--goal",
                "Finish",
                "--config",
                str(cfg_path),
                "--system1",
                "fake",
                "--system2-url",
                server.base_url,
                "--promotion-report",
                str(rep_path),
                "--dataset-fingerprint",
                vt.dataset_fingerprint,
                "--no-save-trajectory",
                "--repo-root",
                str(repo_root),
            ],
            cwd=repo_root,
            private_dir=private_dir,
        )
        self.assertEqual(proc_no_app.returncode, 1)
        self.assertIn("ContractViolation", proc_no_app.stderr)
        self.assertEqual(server.request_count, 0)

        # Missing file / symlink approval must fail closed and never leak absolute paths.
        missing_app = scratch / "missing_approval.json"
        for bad_app in (missing_app, symlink_app):
            proc_bad_app = _run_cli(
                [
                    "run",
                    "--goal",
                    "Finish",
                    "--config",
                    str(shadow_cfg_path),
                    "--system1",
                    "fake",
                    "--system2-url",
                    server.base_url,
                    "--approval-record",
                    str(bad_app),
                    "--no-save-trajectory",
                    "--repo-root",
                    str(repo_root),
                ],
                cwd=repo_root,
                private_dir=private_dir,
            )
            self.assertEqual(proc_bad_app.returncode, 1)
            self.assertIn("ContractViolation", proc_bad_app.stderr)
            self.assertNotIn(str(scratch), proc_bad_app.stderr)
            self.assertEqual(server.request_count, 0)

        # Mismatched --dataset-fingerprint -> exit 1.
        proc_mismatch = _run_cli(
            [
                "run",
                "--goal",
                "Finish",
                "--config",
                str(cfg_path),
                "--system1",
                "fake",
                "--system2-url",
                server.base_url,
                "--promotion-report",
                str(rep_path),
                "--approval-record",
                str(app_path),
                "--dataset-fingerprint",
                "ds-other",
                "--no-save-trajectory",
                "--repo-root",
                str(repo_root),
            ],
            cwd=repo_root,
            private_dir=private_dir,
        )
        self.assertEqual(proc_mismatch.returncode, 1)
        self.assertIn("ContractViolation", proc_mismatch.stderr)
        self.assertEqual(server.request_count, 0)

        # Compliant triple -> exit 0.
        server.queue_candidates(
            [
                {"action_id": "act_ok", "description": "Done [goal_reached]", "probability": 0.9},
            ]
        )
        server.queue_chat_content("Active CLI approved")
        proc_ok = _run_cli(
            [
                "run",
                "--goal",
                "Finish",
                "--config",
                str(cfg_path),
                "--system1",
                "fake",
                "--system2-url",
                server.base_url,
                "--promotion-report",
                str(rep_path),
                "--approval-record",
                str(app_path),
                "--dataset-fingerprint",
                vt.dataset_fingerprint,
                "--no-save-trajectory",
                "--repo-root",
                str(repo_root),
            ],
            cwd=repo_root,
            private_dir=private_dir,
        )
        self.assertEqual(proc_ok.returncode, 0, msg=proc_ok.stderr)
        payload = json.loads(proc_ok.stdout)
        self.assertEqual(payload["effective_mode"], MODE_ACTIVE)


if __name__ == "__main__":
    unittest.main()
