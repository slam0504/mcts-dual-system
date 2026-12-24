from __future__ import annotations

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
    ID_ONLY_USAGE_NOTICE,
    RECORD_LEVEL_ID_ONLY,
    RECORD_LEVEL_SEARCH_TREE,
    build_distill_datasets,
    export_distill_datasets,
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


def _make_traj(
    tree_id: str,
    traj_id: str,
    *,
    golden: List[str],
    chosen_nodes: List[Dict[str, Any]],
    rejected_nodes: List[Dict[str, Any]],
) -> Dict[str, Any]:
    return {
        "schema_version": 1,
        "trajectory_id": traj_id,
        "storage_mode": "private",
        "synthetic": False,
        "tree_id": tree_id,
        "chosen": chosen_nodes,
        "rejected": rejected_nodes,
        "golden_trajectory": golden,
    }


def _make_search_tree(tree_id: str) -> Dict[str, Any]:
    return {
        "schema_version": 1,
        "tree_id": tree_id,
        "root_id": "node-0",
        "iteration": 4,
        "max_iterations": 12,
        "nodes": [
            {
                "node_id": "node-0",
                "parent_id": None,
                "depth": 0,
                "visits": 4,
                "value_sum": 2.6,
                "status": "expanded",
                "candidate_actions": [
                    {"action_id": "act-a", "probability": 0.7},
                    {"action_id": "act-b", "probability": 0.3},
                ],
            },
            {
                "node_id": "node-1",
                "parent_id": "node-0",
                "depth": 1,
                "visits": 3,
                "value_sum": 2.4,
                "status": "terminal",
                "candidate_actions": [],
            },
            {
                "node_id": "node-2",
                "parent_id": "node-0",
                "depth": 1,
                "visits": 1,
                "value_sum": 0.2,
                "status": "pruned",
                "candidate_actions": [{"action_id": "act-b"}],
            },
        ],
        "golden_trajectory": ["node-0", "node-1"],
    }


class DistillExpertTests(unittest.TestCase):
    """Acceptance tests for MCTSP3_S10_1 Expert Iteration dataset export."""

    def test_MCTSP3_S10_1_exports_expert_iteration_with_schema_validation_id_only_and_determinism(
        self,
    ) -> None:
        _record_source(
            self,
            "MCTSP3_S10_1",
            "isolated .scratch private dir testing schema_check validation, Expert Iteration golden_trajectory/chosen export, id_only notice, search-tree linking, and byte-level determinism",
        )
        scratch_root = helpers.make_scratch_dir(prefix="p3_s10_")
        self.addCleanup(helpers.cleanup_scratch_dir, scratch_root)

        repo_root = scratch_root / "repo"
        repo_root.mkdir()
        private_dir = scratch_root / "private_store"
        private_dir.mkdir()
        env = {PRIVATE_DIR_ENV: str(private_dir)}

        traj_1 = _make_traj(
            "tree-exp-001",
            "traj-exp-001",
            golden=["node-0", "node-1"],
            chosen_nodes=[
                {
                    "node_id": "node-1",
                    "parent_node_id": "node-0",
                    "action_id": "act-a",
                    "value": 0.85,
                }
            ],
            rejected_nodes=[
                {
                    "node_id": "node-2",
                    "parent_node_id": "node-0",
                    "action_id": "act-b",
                    "value": 0.2,
                }
            ],
        )
        traj_2 = _make_traj(
            "tree-exp-002",
            "traj-exp-002",
            golden=["node-0", "node-1"],
            chosen_nodes=[
                {
                    "node_id": "node-1",
                    "parent_node_id": "node-0",
                    "action_id": "act-c",
                    "value": 0.9,
                }
            ],
            rejected_nodes=[
                {
                    "node_id": "node-2",
                    "parent_node_id": "node-0",
                    "action_id": "act-d",
                    "value": 0.1,
                }
            ],
        )

        traj_1_path = private_dir / "inputs" / "trajectory-tree-exp-001.json"
        traj_2_path = private_dir / "inputs" / "trajectory-tree-exp-002.json"
        traj_1_path.parent.mkdir(parents=True)
        traj_1_path.write_text(json.dumps(traj_1, ensure_ascii=False), encoding="utf-8")
        traj_2_path.write_text(json.dumps(traj_2, ensure_ascii=False), encoding="utf-8")

        task_map = {
            "tree-exp-001": "task-001",
            "tree-exp-002": "task-005",
        }

        outcome_run1 = export_distill_datasets(
            repo_root,
            [traj_1_path, traj_2_path],
            task_map,
            kind="expert",
            output_dir_rel="exports/run1",
            env=env,
        )
        # AC-ASSERT: MCTSP3_S10_1 expert export writes train/val JSONL with golden_trajectory, chosen, and id_only markers when search_trees are omitted
        self.assertIn("expert_train", outcome_run1.written_files)
        self.assertIn("expert_val", outcome_run1.written_files)

        train_bytes_run1 = Path(outcome_run1.written_files["expert_train"]).read_bytes()
        val_bytes_run1 = Path(outcome_run1.written_files["expert_val"]).read_bytes()
        parsed_rows = [
            json.loads(line)
            for line in (
                train_bytes_run1.decode("utf-8").splitlines()
                + val_bytes_run1.decode("utf-8").splitlines()
            )
            if line.strip()
        ]
        self.assertEqual(len(parsed_rows), 2)
        by_tree = {row["tree_id"]: row for row in parsed_rows}
        self.assertEqual(by_tree["tree-exp-001"]["golden_trajectory"], ["node-0", "node-1"])
        self.assertEqual(by_tree["tree-exp-001"]["chosen"], traj_1["chosen"])
        for row in parsed_rows:
            self.assertEqual(row["record_level"], RECORD_LEVEL_ID_ONLY)
            self.assertIs(row["has_state_context"], False)
            self.assertEqual(row["usage_notice"], ID_ONLY_USAGE_NOTICE)

        outcome_run2 = export_distill_datasets(
            repo_root,
            [traj_2_path, traj_1_path],
            task_map,
            kind="expert",
            output_dir_rel="exports/run2",
            env=env,
        )
        # AC-ASSERT: MCTSP3_S10_1 repeated export with reversed input order produces byte-identical JSONL outputs
        self.assertEqual(
            Path(outcome_run2.written_files["expert_train"]).read_bytes(),
            train_bytes_run1,
        )
        self.assertEqual(
            Path(outcome_run2.written_files["expert_val"]).read_bytes(),
            val_bytes_run1,
        )

        # Linked search-tree snapshot export
        st_1 = _make_search_tree("tree-exp-001")
        st_path = private_dir / "inputs" / "tree-exp-001.json"
        st_path.write_text(json.dumps(st_1, ensure_ascii=False), encoding="utf-8")
        outcome_linked = export_distill_datasets(
            repo_root,
            [traj_1_path],
            {"tree-exp-001": "task-001"},
            kind="expert",
            output_dir_rel="exports/linked",
            search_trees=[st_path],
            env=env,
        )
        linked_rows = [
            json.loads(line)
            for line in Path(outcome_linked.written_files["expert_train"])
            .read_text(encoding="utf-8")
            .splitlines()
        ]
        self.assertEqual(len(linked_rows), 1)
        self.assertEqual(linked_rows[0]["record_level"], RECORD_LEVEL_SEARCH_TREE)
        self.assertIs(linked_rows[0]["has_state_context"], True)
        self.assertEqual(linked_rows[0]["tree_context"]["root_id"], "node-0")
        self.assertEqual(linked_rows[0]["tree_context"]["iteration"], 4)
        self.assertIn("node-1", linked_rows[0]["tree_context"]["nodes"])

        # Invalid trajectory schema fails closed with ContractViolation and zero files written
        bad_traj = dict(traj_1)
        bad_traj["rejected"] = []
        bad_traj_path = private_dir / "inputs" / "bad-traj.json"
        bad_traj_path.write_text(json.dumps(bad_traj, ensure_ascii=False), encoding="utf-8")
        # AC-ASSERT: MCTSP3_S10_1 schema-invalid trajectory raises ContractViolation and writes zero files
        with self.assertRaises(ContractViolation):
            export_distill_datasets(
                repo_root,
                [bad_traj_path],
                {"tree-exp-001": "task-001"},
                kind="expert",
                output_dir_rel="exports/should_not_exist_traj",
                env=env,
            )
        self.assertFalse((private_dir / "exports" / "should_not_exist_traj").exists())

        # Invalid search-tree schema fails closed with ContractViolation and zero files written
        bad_st = dict(st_1)
        bad_st["iteration"] = -1
        bad_st_path = private_dir / "inputs" / "bad-st.json"
        bad_st_path.write_text(json.dumps(bad_st, ensure_ascii=False), encoding="utf-8")
        with self.assertRaises(ContractViolation):
            export_distill_datasets(
                repo_root,
                [traj_1_path],
                {"tree-exp-001": "task-001"},
                kind="expert",
                output_dir_rel="exports/should_not_exist_st",
                search_trees=[bad_st_path],
                env=env,
            )
        self.assertFalse((private_dir / "exports" / "should_not_exist_st").exists())

    def test_in_memory_expert_export_and_id_only_without_disk_writes(self) -> None:
        traj_a = _make_traj(
            "tree-mem-1",
            "traj-mem-1",
            golden=["node-0", "node-1"],
            chosen_nodes=[
                {
                    "node_id": "node-1",
                    "parent_node_id": "node-0",
                    "action_id": "act-a",
                    "value": 0.9,
                }
            ],
            rejected_nodes=[
                {
                    "node_id": "node-2",
                    "parent_node_id": "node-0",
                    "action_id": "act-b",
                    "value": 0.1,
                }
            ],
        )
        buffers_a = build_distill_datasets([traj_a], {"tree-mem-1": "task-001"})
        buffers_b = build_distill_datasets([traj_a], {"tree-mem-1": "task-001"})
        self.assertEqual(buffers_a.expert_train_bytes, buffers_b.expert_train_bytes)
        self.assertEqual(len(buffers_a.expert_train_records), 1)
        rec = buffers_a.expert_train_records[0]
        self.assertEqual(rec["record_level"], RECORD_LEVEL_ID_ONLY)
        self.assertIs(rec["has_state_context"], False)
        self.assertEqual(rec["usage_notice"], ID_ONLY_USAGE_NOTICE)

        st = _make_search_tree("tree-mem-1")
        linked = build_distill_datasets(
            [traj_a],
            {"tree-mem-1": "task-001"},
            search_trees={"tree-mem-1": st},
        )
        linked_rec = linked.expert_train_records[0]
        self.assertEqual(linked_rec["record_level"], RECORD_LEVEL_SEARCH_TREE)
        self.assertIs(linked_rec["has_state_context"], True)
        self.assertEqual(linked_rec["tree_context"]["root_id"], "node-0")

        bad_no_tree = dict(traj_a)
        del bad_no_tree["tree_id"]
        with self.assertRaises(ContractViolation):
            build_distill_datasets([bad_no_tree], {"tree-mem-1": "task-001"})

        dangling_traj = _make_traj(
            "tree-mem-1",
            "traj-mem-dangling",
            golden=["node-0", "node-missing"],
            chosen_nodes=traj_a["chosen"],
            rejected_nodes=traj_a["rejected"],
        )
        with self.assertRaises(ContractViolation):
            build_distill_datasets(
                [dangling_traj],
                {"tree-mem-1": "task-001"},
                search_trees=[st],
            )


if __name__ == "__main__":
    unittest.main()
