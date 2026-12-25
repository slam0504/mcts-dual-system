from __future__ import annotations

import json
import os
import sys
import unittest
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
TESTS_DIR = Path(__file__).resolve().parent
FIXTURES_DIR = REPO_ROOT / "fixtures"
SCHEMAS_DIR = REPO_ROOT / "schemas"

if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

import helpers
from mcts_engine.calibration import (
    CalibrationReport,
    CalibrationSample,
    CalibrationWriteOutcome,
    evaluate_calibration,
    load_labels_file,
    load_observations_file,
    run_batch_calibration,
    write_calibration_report,
)
from mcts_engine.config import (
    CalibrationGateConfig,
    EarlyStoppingConfig,
    EngineConfig,
    FallbackConfig,
    LatencyBudgetConfig,
    OverlayConfig,
    RollbackConfig,
    SearchConfig,
    ShadowModeConfig,
    System1Config,
    load_config,
)
from mcts_engine.errors import (
    ContractViolation,
    ForcedPublicMode,
    PrivateDirUnavailable,
    UnsafePrivatePath,
)
from mcts_engine.overlay import PRIVATE_DIR_ENV
from mcts_engine.shadow import FIXED_SHADOW_FLAGS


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


def _snapshot_tree(root: Path) -> List[Tuple[str, Optional[bytes]]]:
    entries: List[Tuple[str, Optional[bytes]]] = []
    if not root.exists():
        return entries
    for item in sorted(root.rglob("*")):
        rel = item.relative_to(root).as_posix()
        if item.is_symlink() or not item.is_file():
            entries.append((rel, None))
        else:
            entries.append((rel, item.read_bytes()))
    return entries


def _perfect_observations() -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for idx in range(9):
        rows.append(
            {
                "sample_id": f"perf-{idx:02d}",
                "predicted_probability": 0.9,
                "outcome_label": 1,
            }
        )
    rows.append(
        {
            "sample_id": "perf-09",
            "predicted_probability": 0.9,
            "outcome_label": 0,
        }
    )
    return rows


def _boundary_ece_005_observations() -> List[Dict[str, Any]]:
    return [
        {
            "sample_id": "bound-a",
            "predicted_probability": 0.95,
            "outcome_label": 1,
        },
        {
            "sample_id": "bound-b",
            "predicted_probability": 0.05,
            "outcome_label": 0,
        },
    ]


def _miscalibrated_observations() -> List[Dict[str, Any]]:
    return [
        {
            "sample_id": "bad-a",
            "predicted_probability": 0.9,
            "outcome_label": 0,
        },
        {
            "sample_id": "bad-b",
            "predicted_probability": 0.1,
            "outcome_label": 1,
        },
    ]


def _in_memory_engine_config(
    *,
    mode: str = "shadow",
    ece_max: float = 0.04,
) -> EngineConfig:
    return EngineConfig(
        schema_version=1,
        search=SearchConfig(max_iterations=30, ucb1_c=1.414, top_k=3),
        early_stopping=EarlyStoppingConfig(
            viability_fail_threshold=0.1,
            goal_reached_threshold=0.95,
        ),
        system1=System1Config(model_id="kev-0.8b"),
        latency_budget=LatencyBudgetConfig(
            per_round_ms=2000,
            full_run_max_seconds=60.0,
        ),
        fallback=FallbackConfig(strategy="heuristic_rules"),
        rollback=RollbackConfig(
            env_var="KEVH_L1_ENABLED",
            check_before_each_iteration=True,
            max_effect_seconds=5.0,
        ),
        shadow_mode=ShadowModeConfig(
            mode=mode,
            shadow_only=(mode == "shadow"),
            enables_l1_traffic=(mode == "active"),
            decision_applied=(mode == "active"),
            finding_c_permitted=False,
            calibration_gate=CalibrationGateConfig(ece_max=ece_max),
        ),
        overlay=OverlayConfig(
            private_dir_env=PRIVATE_DIR_ENV,
            on_unavailable="fail_closed",
        ),
    )


class CalibrationTests(unittest.TestCase):
    """Acceptance and in-memory tests for MCTSP3_S16_1 and MCTSP3_S16_2."""

    def test_MCTSP3_S16_1_evaluates_ece_enforces_human_gate_and_writes_deterministic_private_report(
        self,
    ) -> None:
        _record_source(
            self,
            "MCTSP3_S16_1",
            "isolated .scratch private dir with perfectly calibrated, ECE=0.05 boundary, and miscalibrated JSON/JSONL observations and external truth labels",
        )
        scratch = helpers.make_scratch_dir(prefix="p3_s16_1_")
        self.addCleanup(helpers.cleanup_scratch_dir, scratch)

        repo_root = scratch / "repo"
        src_dir = repo_root / "src"
        docs_dir = repo_root / "docs"
        sample_dir = repo_root / "public_sample"
        src_dir.mkdir(parents=True)
        docs_dir.mkdir(parents=True)
        sample_dir.mkdir(parents=True)
        (docs_dir / "readme.md").write_text("public\n", encoding="utf-8")
        (sample_dir / "sample.json").write_text("{}\n", encoding="utf-8")

        private_dir = scratch / "private_store"
        private_dir.mkdir()
        env = {PRIVATE_DIR_ENV: str(private_dir)}

        src_before = _snapshot_tree(src_dir)
        docs_before = _snapshot_tree(docs_dir)
        sample_before = _snapshot_tree(sample_dir)

        # 1. Perfectly calibrated JSON array (ECE = 0.0)
        perfect_json = scratch / "perfect.json"
        perfect_json.write_text(
            json.dumps(_perfect_observations(), indent=2),
            encoding="utf-8",
        )
        unapproved = evaluate_calibration(perfect_json, human_approved=False)
        # AC-ASSERT: MCTSP3_S16_1 CalibrationReport computes exact ECE, enforces human_approved=True and ece_max<=0.05, locks four Shadow safety flags, and writes deterministic private report
        self.assertIsInstance(unapproved, CalibrationReport)
        self.assertEqual(unapproved.schema_version, 1)
        self.assertEqual(unapproved.sample_count, 10)
        self.assertEqual(unapproved.num_bins, 10)
        self.assertAlmostEqual(unapproved.ece, 0.0, places=12)
        self.assertAlmostEqual(unapproved.ece_max, 0.05, places=12)
        self.assertFalse(unapproved.human_approved)
        self.assertFalse(unapproved.can_promote)
        self.assertEqual(unapproved.recommendation, "hold")
        self.assertEqual(dict(unapproved.safety_flags), dict(FIXED_SHADOW_FLAGS))
        with self.assertRaises(TypeError):
            unapproved.safety_flags["shadow_only"] = False  # type: ignore[index]

        approved = evaluate_calibration(perfect_json, human_approved=True)
        self.assertTrue(approved.human_approved)
        self.assertTrue(approved.can_promote)
        self.assertEqual(approved.recommendation, "promote")
        self.assertEqual(dict(approved.safety_flags), dict(FIXED_SHADOW_FLAGS))

        # 2. Exact ECE = 0.05 boundary (0.95 -> 1, 0.05 -> 0)
        boundary_obs = _boundary_ece_005_observations()
        boundary_unapproved = evaluate_calibration(boundary_obs, human_approved=False)
        self.assertAlmostEqual(boundary_unapproved.ece, 0.05, places=12)
        self.assertFalse(boundary_unapproved.can_promote)
        self.assertEqual(boundary_unapproved.recommendation, "hold")

        boundary_approved = evaluate_calibration(boundary_obs, human_approved=True)
        self.assertAlmostEqual(boundary_approved.ece, 0.05, places=12)
        self.assertTrue(boundary_approved.can_promote)
        self.assertEqual(boundary_approved.recommendation, "promote")

        # Stricter threshold rejects ECE = 0.05 even with human_approved=True
        boundary_strict = evaluate_calibration(
            boundary_obs,
            ece_max=0.04,
            human_approved=True,
        )
        self.assertAlmostEqual(boundary_strict.ece_max, 0.04, places=12)
        self.assertFalse(boundary_strict.can_promote)
        self.assertEqual(boundary_strict.recommendation, "hold")

        # 3. Severe miscalibration (ECE = 0.9 > 0.05) never promotes
        miscal = evaluate_calibration(_miscalibrated_observations(), human_approved=True)
        self.assertAlmostEqual(miscal.ece, 0.9, places=12)
        self.assertFalse(miscal.can_promote)
        self.assertEqual(miscal.recommendation, "hold")

        # 4. Observations wrapper object + JSONL (single-line and multi-line)
        wrapped_file = scratch / "wrapped.json"
        wrapped_file.write_text(
            json.dumps({"observations": boundary_obs}),
            encoding="utf-8",
        )
        self.assertEqual(len(load_observations_file(wrapped_file)), 2)
        self.assertAlmostEqual(
            evaluate_calibration(wrapped_file, human_approved=True).ece,
            0.05,
            places=12,
        )

        single_jsonl = scratch / "single.jsonl"
        single_jsonl.write_text(
            json.dumps(
                {"sample_id": "s-only", "predicted_probability": 1.0, "outcome_label": 1}
            )
            + "\n",
            encoding="utf-8",
        )
        single_report = evaluate_calibration(single_jsonl, human_approved=True)
        self.assertEqual(single_report.sample_count, 1)
        self.assertAlmostEqual(single_report.ece, 0.0, places=12)
        self.assertTrue(single_report.can_promote)

        # 5. Shadow predictions (without outcome_label) + 3 external label formats
        preds_only = [
            {"sample_id": "ext-b", "predicted_probability": 0.05},
            {"sample_id": "ext-a", "predicted_probability": 0.95},
        ]
        preds_jsonl = scratch / "preds.jsonl"
        preds_jsonl.write_text(
            "\n".join(json.dumps(row) for row in preds_only) + "\n",
            encoding="utf-8",
        )

        labels_mapping_file = scratch / "labels_map.json"
        labels_mapping_file.write_text(
            json.dumps({"ext-a": 1, "ext-b": 0}),
            encoding="utf-8",
        )
        labels_array_file = scratch / "labels_arr.json"
        labels_array_file.write_text(
            json.dumps(
                [
                    {"sample_id": "ext-a", "outcome_label": 1},
                    {"sample_id": "ext-b", "outcome_label": 0},
                ]
            ),
            encoding="utf-8",
        )
        labels_jsonl_file = scratch / "labels.jsonl"
        labels_jsonl_file.write_text(
            "\n".join(
                [
                    json.dumps({"sample_id": "ext-b", "outcome_label": 0}),
                    json.dumps({"sample_id": "ext-a", "outcome_label": 1}),
                ]
            )
            + "\n",
            encoding="utf-8",
        )

        for lbl_file in (labels_mapping_file, labels_array_file, labels_jsonl_file):
            loaded_lbl = load_labels_file(lbl_file)
            self.assertEqual(loaded_lbl, {"ext-a": 1, "ext-b": 0})
            rep = evaluate_calibration(
                preds_jsonl,
                labels=lbl_file,
                human_approved=True,
            )
            self.assertAlmostEqual(rep.ece, 0.05, places=12)
            self.assertTrue(rep.can_promote)

        # Inline label matching external label is allowed
        matching_inline_rep = evaluate_calibration(
            boundary_obs,
            labels={"bound-a": 1, "bound-b": 0},
            human_approved=True,
        )
        self.assertTrue(matching_inline_rep.can_promote)

        # 6. EngineConfig loading (instance and path)
        shadow_cfg_path = FIXTURES_DIR / "engine-config" / "valid-shadow.json"
        shadow_cfg = load_config(shadow_cfg_path, schema_dir=SCHEMAS_DIR)
        rep_cfg_obj = evaluate_calibration(
            boundary_obs,
            config=shadow_cfg,
            human_approved=True,
        )
        rep_cfg_path = evaluate_calibration(
            boundary_obs,
            config=shadow_cfg_path,
            human_approved=True,
        )
        self.assertAlmostEqual(rep_cfg_obj.ece_max, 0.04, places=12)
        self.assertFalse(rep_cfg_obj.can_promote)
        self.assertEqual(rep_cfg_obj.to_bytes(), rep_cfg_path.to_bytes())

        # 7. Private overlay writes & byte-level determinism across shuffled input order
        perf_rows = _perfect_observations()
        shuffled_rows = list(reversed(perf_rows))
        outcome_1 = run_batch_calibration(
            repo_root,
            perf_rows,
            output_rel_path="run1/report.json",
            human_approved=True,
            env=env,
        )
        outcome_2 = run_batch_calibration(
            repo_root,
            shuffled_rows,
            output_rel_path="run2/report.json",
            human_approved=True,
            env=env,
        )
        self.assertIsInstance(outcome_1, CalibrationWriteOutcome)
        self.assertEqual(outcome_1.private_dir, private_dir.resolve())
        self.assertTrue(outcome_1.output_path.is_file())
        self.assertTrue(outcome_2.output_path.is_file())
        bytes_1 = outcome_1.output_path.read_bytes()
        bytes_2 = outcome_2.output_path.read_bytes()
        self.assertEqual(bytes_1, bytes_2)
        self.assertEqual(bytes_1, outcome_1.report.to_bytes())

        parsed_written = json.loads(bytes_1.decode("utf-8"))
        self.assertEqual(parsed_written["schema_version"], 1)
        self.assertEqual(parsed_written["sample_count"], 10)
        self.assertEqual(parsed_written["num_bins"], 10)
        self.assertEqual(parsed_written["ece"], 0.0)
        self.assertEqual(parsed_written["ece_max"], 0.05)
        self.assertTrue(parsed_written["human_approved"])
        self.assertTrue(parsed_written["can_promote"])
        self.assertEqual(parsed_written["recommendation"], "promote")
        self.assertEqual(parsed_written["safety_flags"], dict(FIXED_SHADOW_FLAGS))

        direct_outcome = write_calibration_report(
            repo_root,
            approved,
            output_rel_path="run3/direct-report.json",
            env=env,
        )
        self.assertEqual(direct_outcome.output_path.read_bytes(), bytes_1)

        # Fail-closed on forced public mode, missing private dir, and unsafe path
        with self.assertRaises(ForcedPublicMode):
            run_batch_calibration(
                repo_root,
                perf_rows,
                output_rel_path="pub/report.json",
                env={PRIVATE_DIR_ENV: "   "},
            )
        with self.assertRaises(PrivateDirUnavailable):
            run_batch_calibration(
                repo_root,
                perf_rows,
                output_rel_path="miss/report.json",
                env={PRIVATE_DIR_ENV: str(scratch / "missing_priv")},
            )
        with self.assertRaises(UnsafePrivatePath):
            run_batch_calibration(
                repo_root,
                perf_rows,
                output_rel_path="../escape.json",
                env=env,
            )

        self.assertEqual(_snapshot_tree(src_dir), src_before)
        self.assertEqual(_snapshot_tree(docs_dir), docs_before)
        self.assertEqual(_snapshot_tree(sample_dir), sample_before)

    def test_MCTSP3_S16_2_fails_closed_on_missing_labels_duplicate_ids_and_invalid_inputs(
        self,
    ) -> None:
        _record_source(
            self,
            "MCTSP3_S16_2",
            "fail-closed negative fixtures in .scratch/ testing missing labels, duplicates, non-binary labels, out-of-range/non-finite probabilities, empty collections, duplicate JSON keys, and symlinks",
        )
        scratch = helpers.make_scratch_dir(prefix="p3_s16_2_")
        self.addCleanup(helpers.cleanup_scratch_dir, scratch)

        repo_root = scratch / "repo"
        repo_root.mkdir()
        private_dir = scratch / "private_store"
        private_dir.mkdir()
        env = {PRIVATE_DIR_ENV: str(private_dir)}

        # 1. Missing independent ground truth (must NEVER infer from predicted_probability)
        # AC-ASSERT: MCTSP3_S16_2 Calibration rejects missing truth labels, duplicate IDs, non-binary labels, out-of-range/non-finite probabilities, empty sets, duplicate keys, and symlinks with ContractViolation and zero private writes
        with self.assertRaises(ContractViolation):
            evaluate_calibration([{"sample_id": "s1", "predicted_probability": 0.99}])
        with self.assertRaises(ContractViolation):
            evaluate_calibration(
                [{"sample_id": "s1", "predicted_probability": 0.01, "outcome_label": None}]
            )

        # Missing sample_id in external labels and contradictory labels
        with self.assertRaises(ContractViolation):
            evaluate_calibration(
                [
                    {"sample_id": "s1", "predicted_probability": 0.8},
                    {"sample_id": "s2", "predicted_probability": 0.2},
                ],
                labels={"s1": 1},
            )
        with self.assertRaises(ContractViolation):
            evaluate_calibration(
                [{"sample_id": "s1", "predicted_probability": 0.8, "outcome_label": 0}],
                labels={"s1": 1},
            )

        # 2. Duplicate sample_id in observations and in external labels list
        with self.assertRaises(ContractViolation):
            evaluate_calibration(
                [
                    {"sample_id": "dup", "predicted_probability": 0.8, "outcome_label": 1},
                    {"sample_id": "dup", "predicted_probability": 0.8, "outcome_label": 1},
                ]
            )
        with self.assertRaises(ContractViolation):
            evaluate_calibration(
                [{"sample_id": "s1", "predicted_probability": 0.8}],
                labels=[
                    {"sample_id": "s1", "outcome_label": 1},
                    {"sample_id": "s1", "outcome_label": 1},
                ],
            )

        # Invalid sample_id values
        for bad_id in ("", "   ", " s1", "s1 ", "s1\n", "s1\r", "s1\x00", 123, None):
            with self.subTest(bad_id=bad_id):
                with self.assertRaises(ContractViolation):
                    evaluate_calibration(
                        [
                            {
                                "sample_id": bad_id,
                                "predicted_probability": 0.5,
                                "outcome_label": 1,
                            }
                        ]
                    )

        # 3. Non-{0, 1} outcome_label (inline and external)
        for bad_label in (2, -1, True, False, 1.0, 0.0, Decimal("1.0"), "1", "0", None):
            with self.subTest(bad_label=bad_label):
                with self.assertRaises(ContractViolation):
                    evaluate_calibration(
                        [
                            {
                                "sample_id": "s1",
                                "predicted_probability": 0.5,
                                "outcome_label": bad_label,
                            }
                        ]
                    )
                with self.assertRaises(ContractViolation):
                    evaluate_calibration(
                        [{"sample_id": "s1", "predicted_probability": 0.5}],
                        labels={"s1": bad_label},
                    )

        # 4. Out-of-range, non-finite, or wrong-type predicted_probability
        for bad_prob in (
            1.2,
            -0.01,
            Decimal("1.00000000000000004"),
            Decimal("-1e-400"),
            float("nan"),
            float("inf"),
            float("-inf"),
            "0.5",
            True,
            False,
            10**500,
            None,
        ):
            with self.subTest(bad_prob=bad_prob):
                with self.assertRaises(ContractViolation):
                    evaluate_calibration(
                        [
                            {
                                "sample_id": "s1",
                                "predicted_probability": bad_prob,
                                "outcome_label": 1,
                            }
                        ]
                    )

        # 5. Invalid ece_max, config conflict, non-shadow mode, human_approved, num_bins
        valid_obs = [{"sample_id": "s1", "predicted_probability": 0.9, "outcome_label": 1}]
        for bad_ece_max in (
            0.051,
            0.06,
            Decimal("0.050000000000000001"),
            -0.01,
            True,
            float("nan"),
            float("inf"),
            "0.05",
        ):
            with self.subTest(bad_ece_max=bad_ece_max):
                with self.assertRaises(ContractViolation):
                    evaluate_calibration(valid_obs, ece_max=bad_ece_max)

        with self.assertRaises(ContractViolation):
            evaluate_calibration(
                valid_obs,
                config=_in_memory_engine_config(mode="shadow", ece_max=0.04),
                ece_max=0.04,
            )
        with self.assertRaises(ContractViolation):
            evaluate_calibration(
                valid_obs,
                config=_in_memory_engine_config(mode="active", ece_max=0.04),
            )
        for bad_approved in (1, 0, "true", None):
            with self.assertRaises(ContractViolation):
                evaluate_calibration(valid_obs, human_approved=bad_approved)  # type: ignore[arg-type]
        for bad_bins in (0, -2, True, 2.5):
            with self.assertRaises(ContractViolation):
                evaluate_calibration(valid_obs, num_bins=bad_bins)  # type: ignore[arg-type]

        # 6. Empty collections (memory and files)
        with self.assertRaises(ContractViolation):
            evaluate_calibration([])
        with self.assertRaises(ContractViolation):
            evaluate_calibration(valid_obs, labels={})
        with self.assertRaises(ContractViolation):
            evaluate_calibration(valid_obs, labels=[])

        empty_file = scratch / "empty.json"
        empty_file.write_text("   \n", encoding="utf-8")
        empty_array_file = scratch / "empty_arr.json"
        empty_array_file.write_text("[]", encoding="utf-8")
        empty_wrapped_file = scratch / "empty_wrapped.json"
        empty_wrapped_file.write_text('{"observations": []}', encoding="utf-8")
        for fpath in (empty_file, empty_array_file, empty_wrapped_file):
            with self.assertRaises(ContractViolation):
                load_observations_file(fpath)
            with self.assertRaises(ContractViolation):
                evaluate_calibration(fpath)
        with self.assertRaises(ContractViolation):
            load_labels_file(empty_file)
        with self.assertRaises(ContractViolation):
            load_labels_file(empty_array_file)

        # 7. Duplicate JSON keys, NaN/Infinity literals, and >4300-digit integer JSON
        dup_obs_file = scratch / "dup_obs.json"
        dup_obs_file.write_text(
            '[{"sample_id": "s1", "predicted_probability": 0.5, "predicted_probability": 0.6, "outcome_label": 1}]',
            encoding="utf-8",
        )
        dup_lbl_file = scratch / "dup_lbl.json"
        dup_lbl_file.write_text('{"s1": 0, "s1": 1}', encoding="utf-8")
        nan_obs_file = scratch / "nan_obs.json"
        nan_obs_file.write_text(
            '[{"sample_id": "s1", "predicted_probability": NaN, "outcome_label": 1}]',
            encoding="utf-8",
        )
        huge_int_file = scratch / "huge_int.json"
        huge_int_file.write_text(
            '[{"sample_id": "s1", "predicted_probability": '
            + ("9" * 4500)
            + ', "outcome_label": 1}]',
            encoding="utf-8",
        )
        for bad_file in (dup_obs_file, nan_obs_file, huge_int_file):
            with self.assertRaises(ContractViolation):
                evaluate_calibration(bad_file)
        with self.assertRaises(ContractViolation):
            load_labels_file(dup_lbl_file)

        # 8. Symlink input files, directories, and missing files
        target_obs = scratch / "real_obs.json"
        target_obs.write_text(json.dumps(valid_obs), encoding="utf-8")
        symlink_obs = scratch / "link_obs.json"
        symlink_obs.symlink_to(target_obs)

        target_lbl = scratch / "real_lbl.json"
        target_lbl.write_text('{"s1": 1}', encoding="utf-8")
        symlink_lbl = scratch / "link_lbl.json"
        symlink_lbl.symlink_to(target_lbl)

        with self.assertRaises(ContractViolation):
            load_observations_file(symlink_obs)
        with self.assertRaises(ContractViolation):
            load_observations_file(scratch)
        with self.assertRaises(ContractViolation):
            load_observations_file(scratch / "does-not-exist.json")
        with self.assertRaises(ContractViolation):
            load_labels_file(symlink_lbl)
        with self.assertRaises(ContractViolation):
            load_labels_file(scratch)
        with self.assertRaises(ContractViolation):
            load_labels_file(scratch / "missing-labels.json")

        # 9. Failed batch calibration writes ZERO files or directories into private_dir
        with self.assertRaises(ContractViolation):
            run_batch_calibration(
                repo_root,
                [{"sample_id": "s1", "predicted_probability": 0.9}],
                output_rel_path="calibration/should-not-exist.json",
                env=env,
            )
        self.assertEqual(list(private_dir.rglob("*")), [])

    def test_in_memory_calibration_without_disk_or_network(self) -> None:
        """Pure in-memory sandbox check without disk I/O or TCP bind()."""
        sample = CalibrationSample(
            sample_id="mem-1",
            predicted_probability=0.95,
            outcome_label=1,
        )
        self.assertEqual(sample.sample_id, "mem-1")

        perfect = _perfect_observations()
        rep_hold = evaluate_calibration(perfect, human_approved=False)
        self.assertEqual(rep_hold.sample_count, 10)
        self.assertAlmostEqual(rep_hold.ece, 0.0, places=12)
        self.assertFalse(rep_hold.can_promote)
        self.assertEqual(rep_hold.recommendation, "hold")
        self.assertEqual(dict(rep_hold.safety_flags), dict(FIXED_SHADOW_FLAGS))

        rep_promote = evaluate_calibration(perfect, human_approved=True)
        self.assertTrue(rep_promote.can_promote)
        self.assertEqual(rep_promote.recommendation, "promote")

        boundary = _boundary_ece_005_observations()
        rep_bound = evaluate_calibration(boundary, human_approved=True)
        self.assertAlmostEqual(rep_bound.ece, 0.05, places=12)
        self.assertTrue(rep_bound.can_promote)

        rep_cfg = evaluate_calibration(
            boundary,
            config=_in_memory_engine_config(mode="shadow", ece_max=0.04),
            human_approved=True,
        )
        self.assertAlmostEqual(rep_cfg.ece_max, 0.04, places=12)
        self.assertFalse(rep_cfg.can_promote)

        # External labels in memory + order invariance
        preds = [
            {"sample_id": "z", "predicted_probability": 0.05},
            {"sample_id": "a", "predicted_probability": 0.95},
        ]
        rep_a = evaluate_calibration(
            preds,
            labels={"a": 1, "z": 0},
            human_approved=True,
        )
        rep_b = evaluate_calibration(
            list(reversed(preds)),
            labels=[
                {"sample_id": "a", "outcome_label": 1},
                {"sample_id": "z", "outcome_label": 0},
            ],
            human_approved=True,
        )
        self.assertEqual(rep_a.to_bytes(), rep_b.to_bytes())

        # In-memory ContractViolation checks
        with self.assertRaises(ContractViolation):
            evaluate_calibration(preds)
        with self.assertRaises(ContractViolation):
            evaluate_calibration(
                [{"sample_id": "a", "predicted_probability": 0.5, "outcome_label": True}]
            )
        with self.assertRaises(ContractViolation):
            evaluate_calibration(
                [
                    {
                        "sample_id": "a",
                        "predicted_probability": Decimal("1.00000000000000004"),
                        "outcome_label": 1,
                    }
                ]
            )
        with self.assertRaises(ContractViolation):
            evaluate_calibration(
                [
                    {
                        "sample_id": "a",
                        "predicted_probability": Decimal("-1e-400"),
                        "outcome_label": 0,
                    }
                ]
            )
        with self.assertRaises(ContractViolation):
            evaluate_calibration(
                [
                    {
                        "sample_id": "a",
                        "predicted_probability": 10**500,
                        "outcome_label": 1,
                    }
                ]
            )
        with self.assertRaises(ContractViolation):
            evaluate_calibration(perfect, ece_max=0.051, human_approved=True)
        with self.assertRaises(ContractViolation):
            evaluate_calibration([])


if __name__ == "__main__":
    unittest.main()
