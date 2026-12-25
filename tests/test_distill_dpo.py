from __future__ import annotations

import json
import os
import sys
import unittest
from pathlib import Path
from decimal import Decimal, localcontext
from typing import Any, Dict, List

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
TESTS_DIR = Path(__file__).resolve().parent

if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

import helpers
from mcts_engine import schema_check
from mcts_engine.distill import (
    ID_ONLY_USAGE_NOTICE,
    RECORD_LEVEL_ID_ONLY,
    build_distill_datasets,
    export_distill_datasets,
    parse_strict_json,
    serialize_jsonl_records,
)
from mcts_engine.errors import ContractViolation
from mcts_engine.overlay import PRIVATE_DIR_ENV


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


def _dpo_boundary_trajectory() -> Dict[str, Any]:
    return {
        "schema_version": 1,
        "trajectory_id": "traj-dpo-001",
        "storage_mode": "private",
        "synthetic": False,
        "tree_id": "tree-dpo-001",
        "chosen": [
            {
                "node_id": "node-c-strict-gt",
                "parent_node_id": "node-p1",
                "action_id": "act-gt",
                "value": 0.85,
            },
            {
                "node_id": "node-c-exact-eq",
                "parent_node_id": "node-p1",
                "action_id": "act-eq",
                "value": 0.8,
            },
            {
                "node_id": "node-c-lt",
                "parent_node_id": "node-p1",
                "action_id": "act-lt",
                "value": 0.75,
            },
            {
                "node_id": "node-c-other-parent",
                "parent_node_id": "node-p2",
                "action_id": "act-other-p2",
                "value": 0.99,
            },
        ],
        "rejected": [
            {
                "node_id": "node-r-p1",
                "parent_node_id": "node-p1",
                "action_id": "act-rej-p1",
                "value": 0.6,
            },
            {
                "node_id": "node-r-p2",
                "parent_node_id": "node-p2",
                "action_id": "act-rej-p2",
                "value": 0.9,
            },
        ],
        "golden_trajectory": ["node-0", "node-p1", "node-c-strict-gt"],
    }


class DistillDpoTests(unittest.TestCase):
    """Acceptance tests for MCTSP3_S11_1 DPO sibling pairing and strict margin filtering."""

    def test_MCTSP3_S11_1_pairs_same_parent_strictly_above_min_margin_and_rejects_negative(
        self,
    ) -> None:
        _record_source(
            self,
            "MCTSP3_S11_1",
            "isolated .scratch private dir testing DPO same-parent pairing, Decimal strict > min_margin (excluding 0.8 - 0.6 == 0.2), id_only notice, and negative min_margin rejection",
        )
        scratch_root = helpers.make_scratch_dir(prefix="p3_s11_")
        self.addCleanup(helpers.cleanup_scratch_dir, scratch_root)

        repo_root = scratch_root / "repo"
        repo_root.mkdir()
        private_dir = scratch_root / "private_store"
        private_dir.mkdir()
        env = {PRIVATE_DIR_ENV: str(private_dir)}

        traj = _dpo_boundary_trajectory()
        traj_path = private_dir / "inputs" / "trajectory-dpo-001.json"
        traj_path.parent.mkdir(parents=True)
        traj_path.write_text(json.dumps(traj, ensure_ascii=False), encoding="utf-8")

        outcome = export_distill_datasets(
            repo_root,
            [traj_path],
            {"tree-dpo-001": "task-001"},
            kind="dpo",
            min_margin=0.2,
            output_dir_rel="exports/dpo_run",
            env=env,
        )
        self.assertIn("dpo_train", outcome.written_files)
        self.assertIn("dpo_val", outcome.written_files)

        dpo_lines: List[Dict[str, Any]] = [
            json.loads(line)
            for line in (
                Path(outcome.written_files["dpo_train"])
                .read_text(encoding="utf-8")
                .splitlines()
                + Path(outcome.written_files["dpo_val"])
                .read_text(encoding="utf-8")
                .splitlines()
            )
            if line.strip()
        ]
        # AC-ASSERT: MCTSP3_S11_1 only same-parent pairs with chosen.value - rejected.value > min_margin are retained (0.8 - 0.6 == 0.2, < 0.2, and cross-parent excluded)
        self.assertEqual(len(dpo_lines), 1)
        pair = dpo_lines[0]
        self.assertEqual(pair["parent_node_id"], "node-p1")
        self.assertEqual(pair["chosen"]["node_id"], "node-c-strict-gt")
        self.assertEqual(pair["rejected"]["node_id"], "node-r-p1")
        self.assertAlmostEqual(pair["margin"], 0.25, places=9)
        self.assertEqual(pair["record_level"], RECORD_LEVEL_ID_ONLY)
        self.assertIs(pair["has_state_context"], False)
        self.assertEqual(pair["usage_notice"], ID_ONLY_USAGE_NOTICE)

        # AC-ASSERT: MCTSP3_S11_1 negative min_margin raises ContractViolation with zero files written
        with self.assertRaises(ContractViolation):
            export_distill_datasets(
                repo_root,
                [traj_path],
                {"tree-dpo-001": "task-001"},
                kind="dpo",
                min_margin=-0.01,
                output_dir_rel="exports/dpo_negative",
                env=env,
            )
        self.assertFalse((private_dir / "exports" / "dpo_negative").exists())

        # Large-integer exact Decimal margin regression (> 2**53)
        large_int_traj: Dict[str, Any] = {
            "schema_version": 1,
            "trajectory_id": "traj-dpo-large-int",
            "storage_mode": "private",
            "synthetic": False,
            "tree_id": "tree-dpo-large-int",
            "chosen": [
                {
                    "node_id": "node-c-int",
                    "parent_node_id": "node-p-int",
                    "action_id": "act-c-int",
                    "value": 9007199254740993,
                }
            ],
            "rejected": [
                {
                    "node_id": "node-r-int",
                    "parent_node_id": "node-p-int",
                    "action_id": "act-r-int",
                    "value": 9007199254740992,
                }
            ],
            "golden_trajectory": ["node-p-int", "node-c-int"],
        }
        schema_check.assert_valid(large_int_traj, "trajectory.schema.json")
        large_int_path = private_dir / "inputs" / "trajectory-dpo-large-int.json"
        large_int_path.write_text(
            json.dumps(large_int_traj, ensure_ascii=False), encoding="utf-8"
        )

        # AC-ASSERT: MCTSP3_S11_1 large-integer values above 2**53 preserve exact Decimal difference (margin == 1 at min_margin=0 and 0.5, excluded at min_margin=1)
        out_int_zero = export_distill_datasets(
            repo_root,
            [large_int_path],
            {"tree-dpo-large-int": "task-001"},
            kind="dpo",
            min_margin=0,
            output_dir_rel="exports/dpo_large_int_zero",
            env=env,
        )
        int_zero_lines = [
            json.loads(line)
            for line in (
                Path(out_int_zero.written_files["dpo_train"])
                .read_text(encoding="utf-8")
                .splitlines()
                + Path(out_int_zero.written_files["dpo_val"])
                .read_text(encoding="utf-8")
                .splitlines()
            )
            if line.strip()
        ]
        self.assertEqual(len(int_zero_lines), 1)
        self.assertEqual(int_zero_lines[0]["margin"], 1)
        self.assertIsInstance(int_zero_lines[0]["margin"], int)

        out_int_half = export_distill_datasets(
            repo_root,
            [large_int_path],
            {"tree-dpo-large-int": "task-001"},
            kind="dpo",
            min_margin=0.5,
            output_dir_rel="exports/dpo_large_int_half",
            env=env,
        )
        int_half_lines = [
            json.loads(line)
            for line in (
                Path(out_int_half.written_files["dpo_train"])
                .read_text(encoding="utf-8")
                .splitlines()
                + Path(out_int_half.written_files["dpo_val"])
                .read_text(encoding="utf-8")
                .splitlines()
            )
            if line.strip()
        ]
        self.assertEqual(len(int_half_lines), 1)
        self.assertEqual(int_half_lines[0]["margin"], 1)

        out_int_one = export_distill_datasets(
            repo_root,
            [large_int_path],
            {"tree-dpo-large-int": "task-001"},
            kind="dpo",
            min_margin=1,
            output_dir_rel="exports/dpo_large_int_one",
            env=env,
        )
        int_one_lines = [
            json.loads(line)
            for line in (
                Path(out_int_one.written_files["dpo_train"])
                .read_text(encoding="utf-8")
                .splitlines()
                + Path(out_int_one.written_files["dpo_val"])
                .read_text(encoding="utf-8")
                .splitlines()
            )
            if line.strip()
        ]
        self.assertEqual(len(int_one_lines), 0)

        # R3: mixed huge-int and float margin exceeding IEEE-754 float range (10**400 - 0.5)
        mixed_huge_traj: Dict[str, Any] = {
            "schema_version": 1,
            "trajectory_id": "traj-dpo-mixed-huge",
            "storage_mode": "private",
            "synthetic": False,
            "tree_id": "tree-dpo-mixed-huge",
            "chosen": [
                {
                    "node_id": "node-c-mixed-huge",
                    "parent_node_id": "node-p-mixed-huge",
                    "action_id": "act-c-mixed-huge",
                    "value": 10**400,
                }
            ],
            "rejected": [
                {
                    "node_id": "node-r-mixed-huge",
                    "parent_node_id": "node-p-mixed-huge",
                    "action_id": "act-r-mixed-huge",
                    "value": 0.5,
                }
            ],
            "golden_trajectory": ["node-p-mixed-huge", "node-c-mixed-huge"],
        }
        schema_check.assert_valid(mixed_huge_traj, "trajectory.schema.json")
        mixed_huge_path = private_dir / "inputs" / "trajectory-dpo-mixed-huge.json"
        mixed_huge_path.write_text(
            json.dumps(mixed_huge_traj, ensure_ascii=False), encoding="utf-8"
        )
        out_mixed_huge = export_distill_datasets(
            repo_root,
            [mixed_huge_path],
            {"tree-dpo-mixed-huge": "task-001"},
            kind="dpo",
            min_margin=0,
            output_dir_rel="exports/dpo_mixed_huge",
            env=env,
        )
        mixed_huge_lines = [
            json.loads(line, parse_float=Decimal)
            for line in (
                Path(out_mixed_huge.written_files["dpo_train"])
                .read_text(encoding="utf-8")
                .splitlines()
                + Path(out_mixed_huge.written_files["dpo_val"])
                .read_text(encoding="utf-8")
                .splitlines()
            )
            if line.strip()
        ]
        self.assertEqual(len(mixed_huge_lines), 1)
        with localcontext() as ctx:
            ctx.prec = 420
            expected_mixed_huge = Decimal(10**400) - Decimal("0.5")
        self.assertEqual(expected_mixed_huge, Decimal("9" * 400 + ".5"))
        self.assertEqual(
            mixed_huge_lines[0]["margin"],
            expected_mixed_huge,
        )

        # R3: dual large floats subtraction exceeding IEEE-754 float max (1.7e308 - (-1.7e308))
        dual_large_float_traj: Dict[str, Any] = {
            "schema_version": 1,
            "trajectory_id": "traj-dpo-dual-float",
            "storage_mode": "private",
            "synthetic": False,
            "tree_id": "tree-dpo-dual-float",
            "chosen": [
                {
                    "node_id": "node-c-df",
                    "parent_node_id": "node-p-df",
                    "action_id": "act-c-df",
                    "value": 1.7e308,
                }
            ],
            "rejected": [
                {
                    "node_id": "node-r-df",
                    "parent_node_id": "node-p-df",
                    "action_id": "act-r-df",
                    "value": -1.7e308,
                }
            ],
            "golden_trajectory": ["node-p-df", "node-c-df"],
        }
        schema_check.assert_valid(dual_large_float_traj, "trajectory.schema.json")
        dual_float_path = private_dir / "inputs" / "trajectory-dpo-dual-float.json"
        dual_float_path.write_text(
            json.dumps(dual_large_float_traj, ensure_ascii=False), encoding="utf-8"
        )
        out_dual_float = export_distill_datasets(
            repo_root,
            [dual_float_path],
            {"tree-dpo-dual-float": "task-001"},
            kind="dpo",
            min_margin=0,
            output_dir_rel="exports/dpo_dual_float",
            env=env,
        )
        dual_float_lines = [
            json.loads(line, parse_float=Decimal)
            for line in (
                Path(out_dual_float.written_files["dpo_train"])
                .read_text(encoding="utf-8")
                .splitlines()
                + Path(out_dual_float.written_files["dpo_val"])
                .read_text(encoding="utf-8")
                .splitlines()
            )
            if line.strip()
        ]
        self.assertEqual(len(dual_float_lines), 1)
        self.assertEqual(
            dual_float_lines[0]["margin"],
            Decimal(str(1.7e308)) - Decimal(str(-1.7e308)),
        )

        # R3: mixed 53-bit precision boundary ((2**53 + 1) - 0.5 == 9007199254740992.5)
        mixed_53_traj: Dict[str, Any] = {
            "schema_version": 1,
            "trajectory_id": "traj-dpo-mixed-53",
            "storage_mode": "private",
            "synthetic": False,
            "tree_id": "tree-dpo-mixed-53",
            "chosen": [
                {
                    "node_id": "node-c-m53",
                    "parent_node_id": "node-p-m53",
                    "action_id": "act-c-m53",
                    "value": 9007199254740993,
                }
            ],
            "rejected": [
                {
                    "node_id": "node-r-m53",
                    "parent_node_id": "node-p-m53",
                    "action_id": "act-r-m53",
                    "value": 0.5,
                }
            ],
            "golden_trajectory": ["node-p-m53", "node-c-m53"],
        }
        schema_check.assert_valid(mixed_53_traj, "trajectory.schema.json")
        mixed_53_path = private_dir / "inputs" / "trajectory-dpo-mixed-53.json"
        mixed_53_path.write_text(
            json.dumps(mixed_53_traj, ensure_ascii=False), encoding="utf-8"
        )
        out_m53_eq = export_distill_datasets(
            repo_root,
            [mixed_53_path],
            {"tree-dpo-mixed-53": "task-001"},
            kind="dpo",
            min_margin=Decimal("9007199254740992.5"),
            output_dir_rel="exports/dpo_m53_eq",
            env=env,
        )
        m53_eq_lines = [
            line
            for line in (
                Path(out_m53_eq.written_files["dpo_train"])
                .read_text(encoding="utf-8")
                .splitlines()
                + Path(out_m53_eq.written_files["dpo_val"])
                .read_text(encoding="utf-8")
                .splitlines()
            )
            if line.strip()
        ]
        self.assertEqual(len(m53_eq_lines), 0)

        out_m53_lt = export_distill_datasets(
            repo_root,
            [mixed_53_path],
            {"tree-dpo-mixed-53": "task-001"},
            kind="dpo",
            min_margin=9007199254740992,
            output_dir_rel="exports/dpo_m53_lt",
            env=env,
        )
        m53_lt_lines = [
            json.loads(line, parse_float=Decimal)
            for line in (
                Path(out_m53_lt.written_files["dpo_train"])
                .read_text(encoding="utf-8")
                .splitlines()
                + Path(out_m53_lt.written_files["dpo_val"])
                .read_text(encoding="utf-8")
                .splitlines()
            )
            if line.strip()
        ]
        self.assertEqual(len(m53_lt_lines), 1)
        self.assertEqual(
            m53_lt_lines[0]["margin"],
            Decimal("9007199254740992.5"),
        )

        # R3: dynamic Decimal precision on large difference (10**400 + 1 vs 0) and >4300-digit int (10**5000)
        dyn_prec_traj: Dict[str, Any] = {
            "schema_version": 1,
            "trajectory_id": "traj-dpo-dyn-prec",
            "storage_mode": "private",
            "synthetic": False,
            "tree_id": "tree-dpo-dyn-prec",
            "chosen": [
                {
                    "node_id": "node-c-dp",
                    "parent_node_id": "node-p-dp",
                    "action_id": "act-c-dp",
                    "value": 10**400 + 1,
                }
            ],
            "rejected": [
                {
                    "node_id": "node-r-dp",
                    "parent_node_id": "node-p-dp",
                    "action_id": "act-r-dp",
                    "value": 0,
                }
            ],
            "golden_trajectory": ["node-p-dp", "node-c-dp"],
        }
        schema_check.assert_valid(dyn_prec_traj, "trajectory.schema.json")
        dyn_prec_path = private_dir / "inputs" / "trajectory-dpo-dyn-prec.json"
        dyn_prec_path.write_text(
            json.dumps(dyn_prec_traj, ensure_ascii=False), encoding="utf-8"
        )
        out_dp_gt = export_distill_datasets(
            repo_root,
            [dyn_prec_path],
            {"tree-dpo-dyn-prec": "task-001"},
            kind="dpo",
            min_margin=10**400,
            output_dir_rel="exports/dpo_dp_gt",
            env=env,
        )
        self.assertEqual(
            out_dp_gt.counts["dpo_train"] + out_dp_gt.counts["dpo_val"],
            1,
        )
        out_dp_eq = export_distill_datasets(
            repo_root,
            [dyn_prec_path],
            {"tree-dpo-dyn-prec": "task-001"},
            kind="dpo",
            min_margin=10**400 + 1,
            output_dir_rel="exports/dpo_dp_eq",
            env=env,
        )
        self.assertEqual(
            out_dp_eq.counts["dpo_train"] + out_dp_eq.counts["dpo_val"],
            0,
        )

        ultra_int_traj: Dict[str, Any] = {
            "schema_version": 1,
            "trajectory_id": "traj-dpo-ultra-5000",
            "storage_mode": "private",
            "synthetic": False,
            "tree_id": "tree-dpo-ultra-5000",
            "chosen": [
                {
                    "node_id": "node-c-u5000",
                    "parent_node_id": "node-p-u5000",
                    "action_id": "act-c-u5000",
                    "value": 10**5000,
                }
            ],
            "rejected": [
                {
                    "node_id": "node-r-u5000",
                    "parent_node_id": "node-p-u5000",
                    "action_id": "act-r-u5000",
                    "value": 0,
                }
            ],
            "golden_trajectory": ["node-p-u5000", "node-c-u5000"],
        }
        schema_check.assert_valid(ultra_int_traj, "trajectory.schema.json")
        ultra_int_path = private_dir / "inputs" / "trajectory-dpo-ultra-5000.json"
        ultra_int_path.write_bytes(serialize_jsonl_records([ultra_int_traj]))
        out_ultra = export_distill_datasets(
            repo_root,
            [ultra_int_path],
            {"tree-dpo-ultra-5000": "task-001"},
            kind="dpo",
            min_margin=0,
            output_dir_rel="exports/dpo_ultra_5000",
            env=env,
        )
        ultra_lines = [
            parse_strict_json(line)
            for line in (
                Path(out_ultra.written_files["dpo_train"])
                .read_text(encoding="utf-8")
                .splitlines()
                + Path(out_ultra.written_files["dpo_val"])
                .read_text(encoding="utf-8")
                .splitlines()
            )
            if line.strip()
        ]
        self.assertEqual(len(ultra_lines), 1)
        self.assertEqual(ultra_lines[0]["margin"], 10**5000)

    def test_in_memory_dpo_decimal_margin_boundary_without_disk_writes(self) -> None:
        traj = _dpo_boundary_trajectory()
        buffers = build_distill_datasets(
            [traj],
            {"tree-dpo-001": "task-001"},
            min_margin=0.2,
        )
        self.assertEqual(len(buffers.dpo_train_records), 1)
        pair = buffers.dpo_train_records[0]
        self.assertEqual(pair["parent_node_id"], "node-p1")
        self.assertEqual(pair["chosen"]["node_id"], "node-c-strict-gt")
        self.assertEqual(pair["rejected"]["node_id"], "node-r-p1")
        self.assertEqual(pair["record_level"], RECORD_LEVEL_ID_ONLY)
        self.assertIs(pair["has_state_context"], False)

        # With min_margin=0.0, 0.85>0.6 (0.25), 0.8>0.6 (0.2), 0.75>0.6 (0.15) on p1, plus 0.99>0.9 (0.09) on p2
        buffers_zero = build_distill_datasets(
            [traj],
            {"tree-dpo-001": "task-001"},
            min_margin=0.0,
        )
        self.assertEqual(len(buffers_zero.dpo_train_records), 4)

        for bad_margin in (-0.1, -1, True, float("nan"), float("inf")):
            with self.assertRaises(ContractViolation):
                build_distill_datasets(
                    [traj],
                    {"tree-dpo-001": "task-001"},
                    min_margin=bad_margin,  # type: ignore[arg-type]
                )

        # Large-integer exact Decimal margin regression (> 2**53 and > 28 digits)
        large_int_traj: Dict[str, Any] = {
            "schema_version": 1,
            "trajectory_id": "traj-mem-large-int",
            "storage_mode": "private",
            "synthetic": False,
            "tree_id": "tree-mem-large-int",
            "chosen": [
                {
                    "node_id": "node-c-int",
                    "parent_node_id": "node-p-int",
                    "action_id": "act-c-int",
                    "value": 9007199254740993,
                }
            ],
            "rejected": [
                {
                    "node_id": "node-r-int",
                    "parent_node_id": "node-p-int",
                    "action_id": "act-r-int",
                    "value": 9007199254740992,
                }
            ],
            "golden_trajectory": ["node-p-int", "node-c-int"],
        }
        schema_check.assert_valid(large_int_traj, "trajectory.schema.json")

        buf_int_zero = build_distill_datasets(
            [large_int_traj],
            {"tree-mem-large-int": "task-001"},
            min_margin=0,
        )
        int_zero_pairs = buf_int_zero.dpo_train_records + buf_int_zero.dpo_val_records
        self.assertEqual(len(int_zero_pairs), 1)
        self.assertEqual(int_zero_pairs[0]["margin"], 1)
        self.assertIsInstance(int_zero_pairs[0]["margin"], int)
        self.assertEqual(int_zero_pairs[0]["min_margin"], 0)
        self.assertIsInstance(int_zero_pairs[0]["min_margin"], int)

        buf_int_half = build_distill_datasets(
            [large_int_traj],
            {"tree-mem-large-int": "task-001"},
            min_margin=0.5,
        )
        int_half_pairs = buf_int_half.dpo_train_records + buf_int_half.dpo_val_records
        self.assertEqual(len(int_half_pairs), 1)
        self.assertEqual(int_half_pairs[0]["margin"], 1)

        buf_int_one = build_distill_datasets(
            [large_int_traj],
            {"tree-mem-large-int": "task-001"},
            min_margin=1,
        )
        int_one_pairs = buf_int_one.dpo_train_records + buf_int_one.dpo_val_records
        self.assertEqual(len(int_one_pairs), 0)

        huge_int_traj: Dict[str, Any] = {
            "schema_version": 1,
            "trajectory_id": "traj-mem-huge-int",
            "storage_mode": "private",
            "synthetic": False,
            "tree_id": "tree-mem-huge-int",
            "chosen": [
                {
                    "node_id": "node-c-huge",
                    "parent_node_id": "node-p-huge",
                    "action_id": "act-c-huge",
                    "value": 10**400 + 1,
                }
            ],
            "rejected": [
                {
                    "node_id": "node-r-huge",
                    "parent_node_id": "node-p-huge",
                    "action_id": "act-r-huge",
                    "value": 10**400,
                }
            ],
            "golden_trajectory": ["node-p-huge", "node-c-huge"],
        }
        schema_check.assert_valid(huge_int_traj, "trajectory.schema.json")
        buf_huge_zero = build_distill_datasets(
            [huge_int_traj],
            {"tree-mem-huge-int": "task-001"},
            min_margin=0,
        )
        huge_pairs = buf_huge_zero.dpo_train_records + buf_huge_zero.dpo_val_records
        self.assertEqual(len(huge_pairs), 1)
        self.assertEqual(huge_pairs[0]["margin"], 1)
        self.assertIsInstance(huge_pairs[0]["margin"], int)

        # R3.1: review-p8-r2 counterexample (10**400 vs 0.5, min_margin=0)
        mixed_huge_traj: Dict[str, Any] = {
            "schema_version": 1,
            "trajectory_id": "traj-mem-mixed-huge",
            "storage_mode": "private",
            "synthetic": False,
            "tree_id": "tree-mem-mixed-huge",
            "chosen": [
                {
                    "node_id": "node-c-mh",
                    "parent_node_id": "node-p-mh",
                    "action_id": "act-c-mh",
                    "value": 10**400,
                }
            ],
            "rejected": [
                {
                    "node_id": "node-r-mh",
                    "parent_node_id": "node-p-mh",
                    "action_id": "act-r-mh",
                    "value": 0.5,
                }
            ],
            "golden_trajectory": ["node-p-mh", "node-c-mh"],
        }
        schema_check.assert_valid(mixed_huge_traj, "trajectory.schema.json")
        buf_mixed_huge = build_distill_datasets(
            [mixed_huge_traj],
            {"tree-mem-mixed-huge": "task-001"},
            min_margin=0,
        )
        mixed_huge_pairs = (
            buf_mixed_huge.dpo_train_records + buf_mixed_huge.dpo_val_records
        )
        self.assertEqual(len(mixed_huge_pairs), 1)
        mixed_huge_jsonl = (
            buf_mixed_huge.dpo_train_bytes + buf_mixed_huge.dpo_val_bytes
        ).decode("utf-8").strip()
        mixed_huge_parsed = json.loads(mixed_huge_jsonl, parse_float=Decimal)
        with localcontext() as ctx:
            ctx.prec = 420
            expected_mem_mixed_huge = Decimal(10**400) - Decimal("0.5")
        self.assertEqual(expected_mem_mixed_huge, Decimal("9" * 400 + ".5"))
        self.assertEqual(
            mixed_huge_parsed["margin"],
            expected_mem_mixed_huge,
        )

        # R3.2: dual large floats exceeding IEEE-754 float range (1.7e308 - (-1.7e308))
        dual_float_traj: Dict[str, Any] = {
            "schema_version": 1,
            "trajectory_id": "traj-mem-dual-float",
            "storage_mode": "private",
            "synthetic": False,
            "tree_id": "tree-mem-dual-float",
            "chosen": [
                {
                    "node_id": "node-c-df",
                    "parent_node_id": "node-p-df",
                    "action_id": "act-c-df",
                    "value": 1.7e308,
                }
            ],
            "rejected": [
                {
                    "node_id": "node-r-df",
                    "parent_node_id": "node-p-df",
                    "action_id": "act-r-df",
                    "value": -1.7e308,
                }
            ],
            "golden_trajectory": ["node-p-df", "node-c-df"],
        }
        schema_check.assert_valid(dual_float_traj, "trajectory.schema.json")
        buf_dual_float = build_distill_datasets(
            [dual_float_traj],
            {"tree-mem-dual-float": "task-001"},
            min_margin=0,
        )
        dual_float_pairs = (
            buf_dual_float.dpo_train_records + buf_dual_float.dpo_val_records
        )
        self.assertEqual(len(dual_float_pairs), 1)
        dual_float_jsonl = (
            buf_dual_float.dpo_train_bytes + buf_dual_float.dpo_val_bytes
        ).decode("utf-8").strip()
        dual_float_parsed = json.loads(dual_float_jsonl, parse_float=Decimal)
        self.assertEqual(
            dual_float_parsed["margin"],
            Decimal(str(1.7e308)) - Decimal(str(-1.7e308)),
        )
        self.assertGreater(dual_float_parsed["margin"], 0)

        # R3.3: mixed 53-bit precision boundary ((2**53 + 1) - 0.5 == 9007199254740992.5)
        mixed_53_traj: Dict[str, Any] = {
            "schema_version": 1,
            "trajectory_id": "traj-mem-mixed-53",
            "storage_mode": "private",
            "synthetic": False,
            "tree_id": "tree-mem-mixed-53",
            "chosen": [
                {
                    "node_id": "node-c-m53",
                    "parent_node_id": "node-p-m53",
                    "action_id": "act-c-m53",
                    "value": 9007199254740993,
                }
            ],
            "rejected": [
                {
                    "node_id": "node-r-m53",
                    "parent_node_id": "node-p-m53",
                    "action_id": "act-r-m53",
                    "value": 0.5,
                }
            ],
            "golden_trajectory": ["node-p-m53", "node-c-m53"],
        }
        schema_check.assert_valid(mixed_53_traj, "trajectory.schema.json")
        buf_m53_eq = build_distill_datasets(
            [mixed_53_traj],
            {"tree-mem-mixed-53": "task-001"},
            min_margin=Decimal("9007199254740992.5"),
        )
        self.assertEqual(
            len(buf_m53_eq.dpo_train_records + buf_m53_eq.dpo_val_records),
            0,
        )
        buf_m53_lt = build_distill_datasets(
            [mixed_53_traj],
            {"tree-mem-mixed-53": "task-001"},
            min_margin=9007199254740992,
        )
        m53_lt_pairs = buf_m53_lt.dpo_train_records + buf_m53_lt.dpo_val_records
        self.assertEqual(len(m53_lt_pairs), 1)
        self.assertEqual(m53_lt_pairs[0]["margin"], Decimal("9007199254740992.5"))
        m53_lt_jsonl = (
            buf_m53_lt.dpo_train_bytes + buf_m53_lt.dpo_val_bytes
        ).decode("utf-8").strip()
        self.assertEqual(
            json.loads(m53_lt_jsonl, parse_float=Decimal)["margin"],
            Decimal("9007199254740992.5"),
        )

        # R3.4: audit-m8-r2 dynamic precision on large difference (10**400 + 1 - 0) & 10**5000 JSONL serialization
        dyn_prec_traj: Dict[str, Any] = {
            "schema_version": 1,
            "trajectory_id": "traj-mem-dyn-prec",
            "storage_mode": "private",
            "synthetic": False,
            "tree_id": "tree-mem-dyn-prec",
            "chosen": [
                {
                    "node_id": "node-c-dp",
                    "parent_node_id": "node-p-dp",
                    "action_id": "act-c-dp",
                    "value": 10**400 + 1,
                }
            ],
            "rejected": [
                {
                    "node_id": "node-r-dp",
                    "parent_node_id": "node-p-dp",
                    "action_id": "act-r-dp",
                    "value": 0,
                }
            ],
            "golden_trajectory": ["node-p-dp", "node-c-dp"],
        }
        schema_check.assert_valid(dyn_prec_traj, "trajectory.schema.json")
        buf_dp_gt = build_distill_datasets(
            [dyn_prec_traj],
            {"tree-mem-dyn-prec": "task-001"},
            min_margin=10**400,
        )
        self.assertEqual(
            len(buf_dp_gt.dpo_train_records + buf_dp_gt.dpo_val_records),
            1,
        )
        buf_dp_eq = build_distill_datasets(
            [dyn_prec_traj],
            {"tree-mem-dyn-prec": "task-001"},
            min_margin=10**400 + 1,
        )
        self.assertEqual(
            len(buf_dp_eq.dpo_train_records + buf_dp_eq.dpo_val_records),
            0,
        )

        ultra_int_traj: Dict[str, Any] = {
            "schema_version": 1,
            "trajectory_id": "traj-mem-ultra-5000",
            "storage_mode": "private",
            "synthetic": False,
            "tree_id": "tree-mem-ultra-5000",
            "chosen": [
                {
                    "node_id": "node-c-u5000",
                    "parent_node_id": "node-p-u5000",
                    "action_id": "act-c-u5000",
                    "value": 10**5000,
                }
            ],
            "rejected": [
                {
                    "node_id": "node-r-u5000",
                    "parent_node_id": "node-p-u5000",
                    "action_id": "act-r-u5000",
                    "value": 0.5,
                }
            ],
            "golden_trajectory": ["node-p-u5000", "node-c-u5000"],
        }
        schema_check.assert_valid(ultra_int_traj, "trajectory.schema.json")
        buf_ultra = build_distill_datasets(
            [ultra_int_traj],
            {"tree-mem-ultra-5000": "task-001"},
            min_margin=0,
        )
        ultra_pairs = buf_ultra.dpo_train_records + buf_ultra.dpo_val_records
        self.assertEqual(len(ultra_pairs), 1)
        ultra_jsonl = (
            buf_ultra.dpo_train_bytes + buf_ultra.dpo_val_bytes
        ).decode("utf-8").strip()
        ultra_parsed = json.loads(
            ultra_jsonl,
            parse_float=Decimal,
            parse_int=lambda s: int(Decimal(s)),
        )
        with localcontext() as ctx:
            ctx.prec = 5020
            expected_ultra_margin = Decimal(10**5000) - Decimal("0.5")
        self.assertEqual(expected_ultra_margin, Decimal("9" * 5000 + ".5"))
        self.assertEqual(
            ultra_parsed["margin"],
            expected_ultra_margin,
        )
        self.assertEqual(ultra_parsed["chosen"]["value"], 10**5000)


if __name__ == "__main__":
    unittest.main()
