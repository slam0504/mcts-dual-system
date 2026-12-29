from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional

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
from mcts_engine.active_gate import RuntimeVersionTuple, compute_config_fingerprint
from mcts_engine.calibration import CalibrationReport, evaluate_calibration
from mcts_engine.config import EngineConfig, load_config
from mcts_engine.engine import DecisionEngine
from mcts_engine.errors import ContractViolation
from mcts_engine.fake_evaluator import FakeFastEvaluator
from mcts_engine.generators import RecordingFinalExecutor, ScriptedPolicyGenerator
from mcts_engine.local_llm_server import LocalChatServer
from mcts_engine.models import Candidate
from mcts_engine.overlay import PRIVATE_DIR_ENV
from mcts_engine.rollback import MODE_ACTIVE, MODE_L2_ONLY, MODE_SHADOW, ROLLBACK_ENV_VAR
from mcts_engine.shadow import ShadowGate


def _make_config(*, mode: str = MODE_ACTIVE, ece_max: float = 0.04) -> EngineConfig:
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
            "max_iterations": 1,
            "ucb1_c": 1.414,
            "top_k": 2,
        },
        "early_stopping": {
            "viability_fail_threshold": 0.1,
            "goal_reached_threshold": 0.95,
        },
        "system1": {
            "model_id": "kev-4b",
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


def _write_config_file(path: Path, *, mode: str = MODE_ACTIVE, ece_max: float = 0.04) -> Path:
    cfg = _make_config(mode=mode, ece_max=ece_max)
    payload = {
        "schema_version": cfg.schema_version,
        "search": {
            "max_iterations": cfg.search.max_iterations,
            "ucb1_c": cfg.search.ucb1_c,
            "top_k": cfg.search.top_k,
        },
        "early_stopping": {
            "viability_fail_threshold": cfg.early_stopping.viability_fail_threshold,
            "goal_reached_threshold": cfg.early_stopping.goal_reached_threshold,
        },
        "system1": {
            "model_id": cfg.system1.model_id,
        },
        "latency_budget": {
            "per_round_ms": cfg.latency_budget.per_round_ms,
            "full_run_max_seconds": cfg.latency_budget.full_run_max_seconds,
        },
        "fallback": {
            "strategy": cfg.fallback.strategy,
        },
        "rollback": {
            "env_var": cfg.rollback.env_var,
            "check_before_each_iteration": cfg.rollback.check_before_each_iteration,
            "max_effect_seconds": cfg.rollback.max_effect_seconds,
        },
        "shadow_mode": {
            "mode": cfg.shadow_mode.mode,
            "shadow_only": cfg.shadow_mode.shadow_only,
            "enables_l1_traffic": cfg.shadow_mode.enables_l1_traffic,
            "decision_applied": cfg.shadow_mode.decision_applied,
            "finding_c_permitted": cfg.shadow_mode.finding_c_permitted,
            "calibration_gate": {
                "ece_max": cfg.shadow_mode.calibration_gate.ece_max,
            },
        },
        "overlay": {
            "private_dir_env": cfg.overlay.private_dir_env,
            "on_unavailable": cfg.overlay.on_unavailable,
        },
    }
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return path


def _valid_calibration_report(*, ece_max: float = 0.04, human_approved: bool = True) -> CalibrationReport:
    obs = [{"sample_id": f"s-{idx}", "predicted_probability": 0.9, "outcome_label": 1} for idx in range(9)]
    obs.append({"sample_id": "s-9", "predicted_probability": 0.9, "outcome_label": 0})
    return evaluate_calibration(obs, ece_max=ece_max, human_approved=human_approved)


def _active_gate_inputs(
    cfg: EngineConfig,
    report: Optional[CalibrationReport] = None,
    *,
    dataset_fingerprint: str = "ds-promo-gate-v1",
) -> tuple[Dict[str, Any], Dict[str, Any], RuntimeVersionTuple]:
    base = (
        _valid_calibration_report(
            ece_max=cfg.shadow_mode.calibration_gate.ece_max,
            human_approved=True,
        )
        if report is None
        else report
    )
    vt = RuntimeVersionTuple(
        model_version=cfg.system1.model_id,
        config_fingerprint=compute_config_fingerprint(cfg),
        dataset_fingerprint=dataset_fingerprint,
    )
    report_dict = base.to_dict()
    report_dict.update(
        {
            "model_version": vt.model_version,
            "config_fingerprint": vt.config_fingerprint,
            "dataset_fingerprint": vt.dataset_fingerprint,
            "abstain_rate": 0.10,
            "abstain_count": 1,
            "abstain_denominator": 10,
            "post_fallback_calls": 0,
        }
    )
    approval_dict = {
        "model_version": vt.model_version,
        "config_fingerprint": vt.config_fingerprint,
        "dataset_fingerprint": vt.dataset_fingerprint,
        "approved": True,
        "approved_by": "reviewer-gate",
        "approval_ref": "APR-GATE-001",
    }
    return report_dict, approval_dict, vt


@dataclass
class _CustomReportObj:
    ece: float
    human_approved: bool
    sample_count: int


def _run_cli_subprocess(
    args: List[str],
    *,
    cwd: Path,
    private_dir: Path,
) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONPATH"] = str(SRC_DIR)
    env[PRIVATE_DIR_ENV] = str(private_dir)
    env["MCTS_SYSTEM2_API_KEY"] = "test-gate-cred-99"
    env[ROLLBACK_ENV_VAR] = "1"
    return subprocess.run(
        [sys.executable, "-m", "mcts_engine", *args],
        cwd=str(cwd),
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )


class ShadowGatePromotionTests(unittest.TestCase):
    """Tests for ShadowGate.assert_active_promotion fail-closed checks."""

    def test_non_active_modes_ignore_promotion_report(self) -> None:
        for mode in (MODE_SHADOW, MODE_L2_ONLY):
            gate = ShadowGate(mode, ece_max=0.04)
            gate.assert_active_promotion(None)
            gate.assert_active_promotion({"ece": 0.99, "human_approved": False, "sample_count": 0})

    def test_active_mode_accepts_valid_calibration_report_and_dict(self) -> None:
        gate = ShadowGate(MODE_ACTIVE, ece_max=0.04)
        report = _valid_calibration_report(ece_max=0.04, human_approved=True)
        gate.assert_active_promotion(report)
        gate.assert_active_promotion(report.to_dict())
        gate.assert_active_promotion(
            {
                "ece": Decimal("0.04"),
                "human_approved": True,
                "sample_count": 10,
            }
        )
        gate.assert_active_promotion(_CustomReportObj(ece=0.02, human_approved=True, sample_count=5))

    def test_active_mode_rejects_missing_invalid_unapproved_or_tampered_reports(self) -> None:
        gate = ShadowGate(MODE_ACTIVE, ece_max=0.03)

        bad_reports: List[Any] = [
            None,
            123,
            "promote",
            [],
            {},
            {"human_approved": True, "sample_count": 10},
            {"ece": 0.01, "sample_count": 10},
            {"ece": 0.01, "human_approved": True},
            {"ece": 0.01, "human_approved": True, "sample_count": 0},
            {"ece": 0.01, "human_approved": True, "sample_count": -5},
            {"ece": 0.01, "human_approved": True, "sample_count": True},
            {"ece": 0.01, "human_approved": True, "sample_count": 10.0},
            {"ece": 0.01, "human_approved": True, "sample_count": "10"},
            {"ece": 0.01, "human_approved": False, "sample_count": 10},
            {"ece": 0.01, "human_approved": 1, "sample_count": 10},
            {"ece": 0.01, "human_approved": "true", "sample_count": 10},
            {"ece": 0.01, "human_approved": None, "sample_count": 10},
            {"ece": 0.04, "human_approved": True, "sample_count": 10},
            {"ece": float("nan"), "human_approved": True, "sample_count": 10},
            {"ece": float("inf"), "human_approved": True, "sample_count": 10},
            {"ece": -0.01, "human_approved": True, "sample_count": 10},
            {"ece": 1.01, "human_approved": True, "sample_count": 10},
            {"ece": True, "human_approved": True, "sample_count": 10},
            {"ece": 10**400, "human_approved": True, "sample_count": 10},
            {"ece": -10**400, "human_approved": True, "sample_count": 10},
            {"ece": Decimal("sNaN"), "human_approved": True, "sample_count": 10},
            {"ece": Decimal("1e1000"), "human_approved": True, "sample_count": 10},
            {
                "ece": 0.04,
                "human_approved": True,
                "sample_count": 10,
                "can_promote": True,
                "recommendation": "promote",
            },
            {
                "ece": 0.01,
                "human_approved": True,
                "sample_count": 10,
                "can_promote": False,
                "recommendation": "promote",
            },
            {
                "ece": 0.01,
                "human_approved": True,
                "sample_count": 10,
                "can_promote": 1,
                "recommendation": "promote",
            },
            {
                "ece": 0.01,
                "human_approved": True,
                "sample_count": 10,
                "can_promote": True,
                "recommendation": "hold",
            },
            {
                "ece": 0.01,
                "human_approved": True,
                "sample_count": 10,
                "recommendation": None,
            },
            _valid_calibration_report(ece_max=0.04, human_approved=False),
        ]

        for bad in bad_reports:
            with self.subTest(bad=bad):
                with self.assertRaises(ContractViolation):
                    gate.assert_active_promotion(bad)

    def test_active_mode_rejects_overflow_and_signaling_nan_ece_as_contract_violation(
        self,
    ) -> None:
        gate = ShadowGate(MODE_ACTIVE, ece_max=0.04)
        cases = (
            ("10**400", 10**400),
            ("-10**400", -(10**400)),
            ("10**5000", 10**5000),
            ("-10**5000", -(10**5000)),
            ("Decimal('sNaN')", Decimal("sNaN")),
            ("Decimal('1e1000')", Decimal("1e1000")),
        )
        for label, bad_ece in cases:
            with self.subTest(ece=label):
                with self.assertRaises(ContractViolation):
                    gate.can_promote(bad_ece, human_approved=True)  # type: ignore[arg-type]
                with self.assertRaises(ContractViolation):
                    gate.assert_active_promotion(
                        {"sample_count": 1, "human_approved": True, "ece": bad_ece}
                    )


class DecisionEnginePromotionGateTests(unittest.TestCase):
    """Tests for DecisionEngine.__init__ promotion gate enforcement."""

    def _build_deps(self) -> tuple:
        policy_gen = ScriptedPolicyGenerator(
            {
                "root": [
                    Candidate(action_id="a1", description="step [goal_reached]", probability=0.9),
                ]
            }
        )
        executor = RecordingFinalExecutor()
        s1 = FakeFastEvaluator(model="kev-4b")
        return policy_gen, executor, s1

    def test_active_engine_requires_promotion_report_when_gate_enabled(self) -> None:
        cfg = _make_config(mode=MODE_ACTIVE, ece_max=0.04)
        policy_gen, executor, s1 = self._build_deps()

        with self.assertRaises(ContractViolation):
            DecisionEngine(
                cfg,
                policy_gen,
                executor,
                system1_client=s1,
                require_promotion_gate=True,
            )

        bad_report = _valid_calibration_report(ece_max=0.04, human_approved=False)
        with self.assertRaises(ContractViolation):
            DecisionEngine(
                cfg,
                policy_gen,
                executor,
                system1_client=s1,
                promotion_report=bad_report,
                require_promotion_gate=True,
            )

        with self.assertRaises(ContractViolation):
            DecisionEngine(
                cfg,
                policy_gen,
                executor,
                system1_client=s1,
                promotion_report=bad_report,
                require_promotion_gate=False,
            )

        with self.assertRaises(ContractViolation):
            DecisionEngine(
                cfg,
                policy_gen,
                executor,
                system1_client=s1,
                require_promotion_gate="yes",  # type: ignore[arg-type]
            )

        good_report = _valid_calibration_report(ece_max=0.04, human_approved=True)
        good_report_dict, good_approval, good_vt = _active_gate_inputs(cfg, good_report)
        engine = DecisionEngine(
            cfg,
            policy_gen,
            executor,
            system1_client=s1,
            promotion_report=good_report_dict,
            approval_record=good_approval,
            runtime_version_tuple=good_vt,
            require_promotion_gate=True,
        )
        self.assertEqual(engine.config.shadow_mode.mode, MODE_ACTIVE)

    def test_active_engine_rejects_overflow_ece_as_contract_violation(self) -> None:
        cfg = _make_config(mode=MODE_ACTIVE, ece_max=0.04)
        policy_gen, executor, s1 = self._build_deps()
        base_report, approval_dict, vt = _active_gate_inputs(cfg)
        cases = (
            ("10**400", 10**400),
            ("10**5000", 10**5000),
            ("-10**5000", -(10**5000)),
            ("Decimal('sNaN')", Decimal("sNaN")),
        )
        for label, bad_ece in cases:
            with self.subTest(ece=label):
                report_only_bad_ece = dict(base_report, ece=bad_ece)
                with self.assertRaises(ContractViolation) as ctx:
                    DecisionEngine(
                        cfg,
                        policy_gen,
                        executor,
                        system1_client=s1,
                        promotion_report=report_only_bad_ece,
                        approval_record=approval_dict,
                        runtime_version_tuple=vt,
                        require_promotion_gate=True,
                    )
                self.assertIn("report_ece_", str(ctx.exception))

    def test_shadow_and_l2_only_engines_allow_gate_flag_without_report(self) -> None:
        policy_gen, executor, s1 = self._build_deps()
        for mode in (MODE_SHADOW, MODE_L2_ONLY):
            cfg = _make_config(mode=mode, ece_max=0.04)
            engine = DecisionEngine(
                cfg,
                policy_gen,
                executor,
                system1_client=s1,
                require_promotion_gate=True,
            )
            self.assertEqual(engine.config.shadow_mode.mode, mode)


class CliPromotionGateTests(unittest.TestCase):
    """CLI subprocess tests for `python -m mcts_engine run --promotion-report`."""

    def test_cli_active_mode_promotion_gate_enforced(self) -> None:
        scratch = helpers.make_scratch_dir(prefix="p3_promo_gate_")
        self.addCleanup(helpers.cleanup_scratch_dir, scratch)

        repo_root = scratch / "repo"
        repo_root.mkdir(parents=True)
        private_dir = scratch / "private_store"
        private_dir.mkdir(parents=True)

        active_cfg = _write_config_file(scratch / "active_cfg.json", mode=MODE_ACTIVE, ece_max=0.04)
        shadow_cfg = _write_config_file(scratch / "shadow_cfg.json", mode=MODE_SHADOW, ece_max=0.04)

        server = LocalChatServer()
        server.start()
        self.addCleanup(server.stop)

        # 1. Active mode without --promotion-report -> exit 1 before touching System 2
        proc_missing = _run_cli_subprocess(
            [
                "run",
                "--goal",
                "Finish task",
                "--config",
                str(active_cfg),
                "--system1",
                "fake",
                "--system2-url",
                server.base_url,
                "--no-save-trajectory",
                "--repo-root",
                str(repo_root),
            ],
            cwd=repo_root,
            private_dir=private_dir,
        )
        self.assertEqual(proc_missing.returncode, 1)
        self.assertIn("ContractViolation", proc_missing.stderr)
        self.assertEqual(server.request_count, 0)

        # 2. Active mode with nonexistent / non-UTF8 / non-JSON-object / symlink reports -> exit 1
        bad_non_utf8 = scratch / "bad_utf8.json"
        bad_non_utf8.write_bytes(b"\xff\xfe\xfd")
        bad_array = scratch / "bad_array.json"
        bad_array.write_text("[1, 2, 3]\n", encoding="utf-8")
        bad_hold = scratch / "bad_hold.json"
        bad_hold.write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "sample_count": 10,
                    "ece": 0.01,
                    "human_approved": False,
                    "can_promote": False,
                    "recommendation": "hold",
                }
            ),
            encoding="utf-8",
        )
        bad_tampered = scratch / "bad_tampered.json"
        bad_tampered.write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "sample_count": 10,
                    "ece": 0.06,
                    "human_approved": True,
                    "can_promote": True,
                    "recommendation": "promote",
                }
            ),
            encoding="utf-8",
        )
        active_cfg_obj = _make_config(mode=MODE_ACTIVE, ece_max=0.04)
        valid_report = _valid_calibration_report(ece_max=0.04, human_approved=True)
        compliant_report_dict, compliant_approval_dict, compliant_vt = _active_gate_inputs(
            active_cfg_obj,
            valid_report,
        )
        top_report_path = scratch / "valid_report_top.json"
        top_report_path.write_text(
            json.dumps(compliant_report_dict, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        approval_path = scratch / "valid_approval.json"
        approval_path.write_text(
            json.dumps(compliant_approval_dict, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        symlink_report_path = scratch / "symlink_report.json"
        symlink_report_path.symlink_to(top_report_path)

        for idx, report_path in enumerate(
            (
                scratch / "does_not_exist.json",
                bad_non_utf8,
                bad_array,
                bad_hold,
                bad_tampered,
                symlink_report_path,
            )
        ):
            with self.subTest(case=idx, path=report_path.name):
                proc_bad = _run_cli_subprocess(
                    [
                        "run",
                        "--goal",
                        "Finish task",
                        "--config",
                        str(active_cfg),
                        "--system1",
                        "fake",
                        "--system2-url",
                        server.base_url,
                        "--promotion-report",
                        str(report_path),
                        "--approval-record",
                        str(approval_path),
                        "--dataset-fingerprint",
                        compliant_vt.dataset_fingerprint,
                        "--no-save-trajectory",
                        "--repo-root",
                        str(repo_root),
                    ],
                    cwd=repo_root,
                    private_dir=private_dir,
                )
                self.assertEqual(proc_bad.returncode, 1)
                self.assertIn("ContractViolation", proc_bad.stderr)
                self.assertEqual(server.request_count, 0)

        # 3. Active mode with valid top-level CalibrationReport JSON -> exit 0
        server.queue_candidates(
            [
                {
                    "action_id": "act_goal",
                    "description": "Finish task [goal_reached]",
                    "probability": 0.9,
                },
                {
                    "action_id": "act_alt",
                    "description": "Fallback option",
                    "probability": 0.5,
                },
            ]
        )
        server.queue_chat_content("Active run succeeded")

        proc_top_ok = _run_cli_subprocess(
            [
                "run",
                "--goal",
                "Finish task",
                "--config",
                str(active_cfg),
                "--system1",
                "fake",
                "--system2-url",
                server.base_url,
                "--promotion-report",
                str(top_report_path),
                "--approval-record",
                str(approval_path),
                "--dataset-fingerprint",
                compliant_vt.dataset_fingerprint,
                "--no-save-trajectory",
                "--repo-root",
                str(repo_root),
            ],
            cwd=repo_root,
            private_dir=private_dir,
        )
        self.assertEqual(
            proc_top_ok.returncode,
            0,
            f"active top-level report run failed: stdout={proc_top_ok.stdout!r}, stderr={proc_top_ok.stderr!r}",
        )
        top_summary = json.loads(proc_top_ok.stdout)
        self.assertEqual(top_summary["effective_mode"], MODE_ACTIVE)

        # 4. Active mode with calibrate CLI stdout wrapper format (nested under 'report') -> exit 0
        wrapped_report_path = scratch / "valid_report_wrapped.json"
        wrapped_report_path.write_text(
            json.dumps(
                {
                    "command": "calibrate",
                    "output_path": str(top_report_path),
                    "report": compliant_report_dict,
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        server.queue_candidates(
            [
                {
                    "action_id": "act_goal",
                    "description": "Finish task [goal_reached]",
                    "probability": 0.9,
                },
                {
                    "action_id": "act_alt",
                    "description": "Fallback option",
                    "probability": 0.5,
                },
            ]
        )
        server.queue_chat_content("Active wrapped run succeeded")

        proc_wrap_ok = _run_cli_subprocess(
            [
                "run",
                "--goal",
                "Finish task",
                "--config",
                str(active_cfg),
                "--system1",
                "fake",
                "--system2-url",
                server.base_url,
                "--promotion-report",
                str(wrapped_report_path),
                "--approval-record",
                str(approval_path),
                "--dataset-fingerprint",
                compliant_vt.dataset_fingerprint,
                "--no-save-trajectory",
                "--repo-root",
                str(repo_root),
            ],
            cwd=repo_root,
            private_dir=private_dir,
        )
        self.assertEqual(
            proc_wrap_ok.returncode,
            0,
            f"active wrapped report run failed: stdout={proc_wrap_ok.stdout!r}, stderr={proc_wrap_ok.stderr!r}",
        )
        wrap_summary = json.loads(proc_wrap_ok.stdout)
        self.assertEqual(wrap_summary["effective_mode"], MODE_ACTIVE)

        # 5. Shadow mode without --promotion-report still runs -> exit 0
        server.queue_candidates(
            [
                {
                    "action_id": "act_goal",
                    "description": "Finish task [goal_reached]",
                    "probability": 0.9,
                },
                {
                    "action_id": "act_alt",
                    "description": "Fallback option",
                    "probability": 0.5,
                },
            ]
        )
        server.queue_chat_content("Shadow run succeeded")
        proc_shadow_ok = _run_cli_subprocess(
            [
                "run",
                "--goal",
                "Finish task",
                "--config",
                str(shadow_cfg),
                "--system1",
                "fake",
                "--system2-url",
                server.base_url,
                "--no-save-trajectory",
                "--repo-root",
                str(repo_root),
            ],
            cwd=repo_root,
            private_dir=private_dir,
        )
        self.assertEqual(
            proc_shadow_ok.returncode,
            0,
            f"shadow run failed: stdout={proc_shadow_ok.stdout!r}, stderr={proc_shadow_ok.stderr!r}",
        )
        shadow_summary = json.loads(proc_shadow_ok.stdout)
        self.assertEqual(shadow_summary["effective_mode"], MODE_SHADOW)

        # 6. Shadow mode with malformed --promotion-report still fails closed -> exit 1
        proc_shadow_bad = _run_cli_subprocess(
            [
                "run",
                "--goal",
                "Finish task",
                "--config",
                str(shadow_cfg),
                "--system1",
                "fake",
                "--system2-url",
                server.base_url,
                "--promotion-report",
                str(bad_array),
                "--no-save-trajectory",
                "--repo-root",
                str(repo_root),
            ],
            cwd=repo_root,
            private_dir=private_dir,
        )
        self.assertEqual(proc_shadow_bad.returncode, 1)
        self.assertIn("ContractViolation", proc_shadow_bad.stderr)


if __name__ == "__main__":
    unittest.main()
