from __future__ import annotations

import hashlib
import json
import os
import sys
import unittest
from pathlib import Path
from typing import Any, Dict, List

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
TESTS_DIR = Path(__file__).resolve().parent

if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

import helpers
from mcts_engine.distill import (
    assign_task_split,
    build_distill_datasets,
    export_distill_datasets,
    normalize_task_map,
    parse_task_map_json,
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


def _sample_traj(tree_id: str) -> Dict[str, Any]:
    return {
        "schema_version": 1,
        "trajectory_id": f"traj-{tree_id}",
        "storage_mode": "private",
        "synthetic": False,
        "tree_id": tree_id,
        "chosen": [
            {
                "node_id": f"{tree_id}-c1",
                "parent_node_id": f"{tree_id}-root",
                "action_id": "act-1",
                "value": 0.9,
            }
        ],
        "rejected": [
            {
                "node_id": f"{tree_id}-r1",
                "parent_node_id": f"{tree_id}-root",
                "action_id": "act-2",
                "value": 0.2,
            }
        ],
        "golden_trajectory": [f"{tree_id}-root", f"{tree_id}-c1"],
    }


def _build_multi_task_fixture() -> tuple[List[Dict[str, Any]], Dict[str, str]]:
    trajs = [
        _sample_traj("tree-t1-a"),
        _sample_traj("tree-t1-b"),
        _sample_traj("tree-t2-a"),
        _sample_traj("tree-t2-b"),
        _sample_traj("tree-t5-a"),
        _sample_traj("tree-t5-b"),
        _sample_traj("tree-t9-a"),
        _sample_traj("tree-t9-b"),
    ]
    task_map = {
        "tree-t1-a": " task-001 ",
        "tree-t1-b": "task-001",
        "tree-t2-a": "task-002",
        "tree-t2-b": "task-002",
        "tree-t5-a": "task-005",
        "tree-t5-b": " task-005",
        "tree-t9-a": "task-009",
        "tree-t9-b": "task-009",
    }
    return trajs, task_map


class DistillSplitTests(unittest.TestCase):
    """Acceptance tests for MCTSP3_S12_1 and MCTSP3_S12_2 deterministic zero-leakage splits."""

    def test_MCTSP3_S12_1_splits_by_normalized_task_hash_with_zero_task_or_tree_leakage(
        self,
    ) -> None:
        _record_source(
            self,
            "MCTSP3_S12_1",
            "isolated .scratch private dir testing stable sha256(normalized_task_id) split with multi-tree tasks and empty train/val task_id & tree_id intersections",
        )
        scratch_root = helpers.make_scratch_dir(prefix="p3_s12_1_")
        self.addCleanup(helpers.cleanup_scratch_dir, scratch_root)

        repo_root = scratch_root / "repo"
        repo_root.mkdir()
        private_dir = scratch_root / "private_store"
        private_dir.mkdir()
        env = {PRIVATE_DIR_ENV: str(private_dir)}

        trajs, task_map = _build_multi_task_fixture()
        traj_paths: List[Path] = []
        inputs_dir = private_dir / "inputs"
        inputs_dir.mkdir()
        for idx, traj in enumerate(trajs):
            p = inputs_dir / f"traj-{idx}.json"
            p.write_text(json.dumps(traj, ensure_ascii=False), encoding="utf-8")
            traj_paths.append(p)

        task_map_path = inputs_dir / "task-map.json"
        task_map_path.write_text(json.dumps(task_map, ensure_ascii=False), encoding="utf-8")

        outcome = export_distill_datasets(
            repo_root,
            traj_paths,
            task_map_path,
            kind="both",
            output_dir_rel="exports/split_run",
            env=env,
        )
        self.assertIn("expert_train", outcome.written_files)
        self.assertIn("expert_val", outcome.written_files)
        self.assertIn("dpo_train", outcome.written_files)
        self.assertIn("dpo_val", outcome.written_files)

        exp_train = [
            json.loads(line)
            for line in Path(outcome.written_files["expert_train"])
            .read_text(encoding="utf-8")
            .splitlines()
            if line.strip()
        ]
        exp_val = [
            json.loads(line)
            for line in Path(outcome.written_files["expert_val"])
            .read_text(encoding="utf-8")
            .splitlines()
            if line.strip()
        ]
        dpo_train = [
            json.loads(line)
            for line in Path(outcome.written_files["dpo_train"])
            .read_text(encoding="utf-8")
            .splitlines()
            if line.strip()
        ]
        dpo_val = [
            json.loads(line)
            for line in Path(outcome.written_files["dpo_val"])
            .read_text(encoding="utf-8")
            .splitlines()
            if line.strip()
        ]

        # AC-ASSERT: MCTSP3_S12_1 all trees for a task land in the same split and train/val task_id and tree_id intersections are empty
        self.assertGreater(len(exp_train), 0)
        self.assertGreater(len(exp_val), 0)
        self.assertEqual(len(exp_train), len(dpo_train))
        self.assertEqual(len(exp_val), len(dpo_val))

        train_tasks = {r["task_id"] for r in exp_train} | {r["task_id"] for r in dpo_train}
        val_tasks = {r["task_id"] for r in exp_val} | {r["task_id"] for r in dpo_val}
        train_trees = {r["tree_id"] for r in exp_train} | {r["tree_id"] for r in dpo_train}
        val_trees = {r["tree_id"] for r in exp_val} | {r["tree_id"] for r in dpo_val}

        self.assertEqual(train_tasks & val_tasks, set())
        self.assertEqual(train_trees & val_trees, set())
        self.assertEqual(train_tasks | val_tasks, {"task-001", "task-002", "task-005", "task-009"})
        self.assertEqual(len(train_trees | val_trees), 8)
        for task_id in ("task-001", "task-002", "task-005", "task-009"):
            expected_split = assign_task_split(task_id)
            target_set = train_trees if expected_split == "train" else val_trees
            task_trees = {k for k, v in task_map.items() if v.strip() == task_id}
            self.assertTrue(task_trees.issubset(target_set))

    def test_MCTSP3_S12_2_fails_closed_on_missing_blank_or_contradictory_task_map(
        self,
    ) -> None:
        _record_source(
            self,
            "MCTSP3_S12_2",
            "isolated .scratch private dir testing missing tree_id, blank task_id, contradictory sequence, and duplicate JSON keys failing closed with zero output files",
        )
        scratch_root = helpers.make_scratch_dir(prefix="p3_s12_2_")
        self.addCleanup(helpers.cleanup_scratch_dir, scratch_root)

        repo_root = scratch_root / "repo"
        repo_root.mkdir()
        private_dir = scratch_root / "private_store"
        private_dir.mkdir()
        env = {PRIVATE_DIR_ENV: str(private_dir)}

        traj_1 = _sample_traj("tree-m-1")
        traj_2 = _sample_traj("tree-m-2")

        # 1. Missing tree_id in task_by_tree_id
        # AC-ASSERT: MCTSP3_S12_2 missing tree_id, blank task_id, and contradictory mappings raise ContractViolation and leave zero output files
        with self.assertRaises(ContractViolation):
            export_distill_datasets(
                repo_root,
                [traj_1, traj_2],
                {"tree-m-1": "task-001"},
                kind="both",
                output_dir_rel="exports/fail_missing",
                env=env,
            )
        self.assertFalse((private_dir / "exports" / "fail_missing").exists())

        # 2. Blank / whitespace task_id
        for blank_task in ("", "   ", "\t\n"):
            with self.assertRaises(ContractViolation):
                export_distill_datasets(
                    repo_root,
                    [traj_1],
                    {"tree-m-1": blank_task},
                    kind="both",
                    output_dir_rel="exports/fail_blank",
                    env=env,
                )
        self.assertFalse((private_dir / "exports" / "fail_blank").exists())

        # 3. Contradictory task_id in sequence mapping
        with self.assertRaises(ContractViolation):
            export_distill_datasets(
                repo_root,
                [traj_1],
                [("tree-m-1", "task-001"), ("tree-m-1", "task-002")],
                kind="both",
                output_dir_rel="exports/fail_contradict_seq",
                env=env,
            )
        self.assertFalse((private_dir / "exports" / "fail_contradict_seq").exists())

        # 4. Duplicate JSON key in task map JSON file
        dup_map_path = private_dir / "dup_task_map.json"
        dup_map_path.write_text(
            '{"tree-m-1": "task-001", "tree-m-1": "task-002"}',
            encoding="utf-8",
        )
        with self.assertRaises(ContractViolation):
            export_distill_datasets(
                repo_root,
                [traj_1],
                dup_map_path,
                kind="both",
                output_dir_rel="exports/fail_dup_json",
                env=env,
            )
        self.assertFalse((private_dir / "exports" / "fail_dup_json").exists())

    def test_in_memory_task_split_and_map_validation_without_disk_writes(self) -> None:
        trajs, task_map = _build_multi_task_fixture()
        buffers = build_distill_datasets(trajs, task_map)
        self.assertEqual(buffers.train_task_ids & buffers.val_task_ids, frozenset())
        self.assertEqual(buffers.train_tree_ids & buffers.val_tree_ids, frozenset())
        self.assertEqual(
            assign_task_split("  task-001  "),
            assign_task_split("task-001"),
        )

        normalized = normalize_task_map(
            [{"tree_id": "tree-a", "task_id": " task-001 "}]
        )
        self.assertEqual(normalized, {"tree-a": "task-001"})

        with self.assertRaises(ContractViolation):
            parse_task_map_json('{"tree-a": "task-001", "tree-a": "task-001"}')

        with self.assertRaises(ContractViolation):
            normalize_task_map([("tree-a", "task-001"), ("tree-a", "task-002")])

        with self.assertRaises(ContractViolation):
            normalize_task_map({"tree-a": "   "})

        with self.assertRaises(ContractViolation):
            assign_task_split("task-001", val_ratio=1.0)

        # Independent SHA-256 reference vector check (prevents self-referential drift)
        digest_alpha = hashlib.sha256(b"task-alpha").digest()
        expected_alpha_split = (
            "val"
            if (int.from_bytes(digest_alpha[:8], "big") % 10_000_000) < 2_000_000
            else "train"
        )
        self.assertEqual(
            assign_task_split("  task-alpha  ", val_ratio=0.2),
            expected_alpha_split,
        )


if __name__ == "__main__":
    unittest.main()
