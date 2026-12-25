from __future__ import annotations

import json
import os
import sys
import unittest
import unittest.mock
from pathlib import Path
from typing import Any, Dict, List

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
SCHEMAS_DIR = REPO_ROOT / "schemas"
TESTS_DIR = Path(__file__).resolve().parent

if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

import helpers
from mcts_engine import schema_check
from mcts_engine.config import load_config
from mcts_engine.models import Candidate, StateSnapshot
from mcts_engine.overlay import PRIVATE_DIR_ENV
from mcts_engine.trajectory import TrajectoryStore
from mcts_engine.tree import (
    TERMINAL_CONSTRAINT_VIOLATED,
    TERMINAL_GOAL_REACHED,
    TreeManager,
)


def _record_source(test_case: unittest.TestCase, case_id: str, detail: str) -> None:
    run_dir = os.environ.get("AC_RUN_DIR")
    if not run_dir:
        return
    tid = "::".join(test_case.id().rsplit(".", 1))
    row = {"case": case_id, "test": tid, "mode": "fake", "detail": detail}
    with (Path(run_dir) / "data-sources.jsonl").open("a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(row, ensure_ascii=False) + "\n")


def _valid_config_dict() -> Dict[str, Any]:
    return {
        "schema_version": 1,
        "search": {
            "max_iterations": 20,
            "ucb1_c": 1.414,
            "top_k": 2,
        },
        "early_stopping": {
            "viability_fail_threshold": 0.1,
            "goal_reached_threshold": 0.9,
        },
        "system1": {
            "model_id": "kev-0.8b",
        },
        "latency_budget": {
            "per_round_ms": 1000,
            "full_run_max_seconds": 30,
        },
        "fallback": {
            "strategy": "heuristic_rules",
        },
        "rollback": {
            "env_var": "KEVH_L1_ENABLED",
            "check_before_each_iteration": True,
            "max_effect_seconds": 5,
        },
        "shadow_mode": {
            "mode": "shadow",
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
    }


def _build_tree_with_chosen_and_pruned(tree_id: str) -> TreeManager:
    root_snap = StateSnapshot(goal="assemble compliant execution plan", node_id="root", depth=0)
    tree = TreeManager(tree_id, root_snap, max_iterations=12)
    tree.expand_node(
        "root",
        candidates=[
            Candidate("act-keep", "compliant candidate", 0.7),
            Candidate("act-prune", "pruned candidate", 0.1),
            Candidate("act-violate", "violating candidate", 0.2),
        ],
        retained_action_ids=["act-keep", "act-violate"],
        child_snapshots={
            "act-keep": StateSnapshot(
                goal="assemble compliant execution plan",
                history=("act-keep",),
                node_id="node-keep",
                depth=1,
            ),
            "act-violate": StateSnapshot(
                goal="assemble compliant execution plan",
                history=("act-violate",),
                node_id="node-violate",
                depth=1,
            ),
        },
    )
    tree.backpropagate_terminal("node-violate", TERMINAL_CONSTRAINT_VIOLATED)
    tree.backpropagate_score("node-keep", 8.4)
    tree.expand_node(
        "node-keep",
        candidates=[
            Candidate("act-finish", "reach goal", 0.85),
            Candidate("act-drop", "low ranked follow-up", 0.15),
        ],
        retained_action_ids=["act-finish"],
        child_snapshots={
            "act-finish": StateSnapshot(
                goal="assemble compliant execution plan",
                history=("act-keep", "act-finish"),
                node_id="node-goal",
                depth=2,
            ),
        },
    )
    tree.backpropagate_terminal("node-goal", TERMINAL_GOAL_REACHED)
    return tree


class PackageSaveTreeHookTests(unittest.TestCase):
    """Acceptance tests for MCTSP3_S03_1 save_tree and save_from_tree before_write_hook."""

    def test_MCTSP3_S03_1_save_tree_and_save_from_tree_forward_before_write_hook_and_clean_on_error(
        self,
    ) -> None:
        _record_source(
            self,
            "MCTSP3_S03_1",
            "isolated .scratch private dir with KEV_HARNESS_PRIVATE_DIR and recording/failing before_write_hook",
        )
        scratch = helpers.make_scratch_dir(prefix="mcts-p3-s03-1-")
        self.addCleanup(helpers.cleanup_scratch_dir, scratch)

        repo_root = scratch / "repo"
        private_dir = scratch / "private_store"
        repo_root.mkdir()
        private_dir.mkdir()

        cfg = load_config(_valid_config_dict(), schema_dir=SCHEMAS_DIR)

        with unittest.mock.patch.dict(os.environ, {PRIVATE_DIR_ENV: str(private_dir)}, clear=False):
            store = TrajectoryStore.from_config(cfg, repo_root, schema_dir=SCHEMAS_DIR)

            save_tree_hooks: List[Path] = []
            save_from_tree_hooks: List[Path] = []

            def _record_save_tree(path: Path) -> None:
                save_tree_hooks.append(path)

            def _record_save_from_tree(path: Path) -> None:
                save_from_tree_hooks.append(path)

            tree_ok_1 = _build_tree_with_chosen_and_pruned("tree-hook-ok-1")
            tree_ok_2 = _build_tree_with_chosen_and_pruned("tree-hook-ok-2")

            # AC-ASSERT: MCTSP3_S03_1 save_tree and save_from_tree invoke before_write_hook once on success, persist trajectory-schema-valid files, and propagate hook RuntimeError without target or .tmp remnants
            outcome_1 = store.save_tree(tree_ok_1, before_write_hook=_record_save_tree)
            self.assertEqual(len(save_tree_hooks), 1)
            self.assertIsInstance(save_tree_hooks[0], Path)
            self.assertEqual(save_tree_hooks[0].resolve(), private_dir.resolve())
            self.assertTrue(outcome_1.saved)
            self.assertIsNotNone(outcome_1.path)
            written_1 = Path(str(outcome_1.path))
            self.assertTrue(written_1.is_file())
            schema_check.assert_valid(
                json.loads(written_1.read_text(encoding="utf-8")),
                "trajectory",
                schema_dir=SCHEMAS_DIR,
            )

            outcome_2 = store.save_from_tree(tree_ok_2, before_write_hook=_record_save_from_tree)
            self.assertEqual(len(save_from_tree_hooks), 1)
            self.assertIsInstance(save_from_tree_hooks[0], Path)
            self.assertEqual(save_from_tree_hooks[0].resolve(), private_dir.resolve())
            self.assertTrue(outcome_2.saved)
            self.assertIsNotNone(outcome_2.path)
            written_2 = Path(str(outcome_2.path))
            self.assertTrue(written_2.is_file())
            schema_check.assert_valid(
                json.loads(written_2.read_text(encoding="utf-8")),
                "trajectory",
                schema_dir=SCHEMAS_DIR,
            )

            def _boom_hook(_path: Path) -> None:
                raise RuntimeError("boom")

            tree_fail_1 = _build_tree_with_chosen_and_pruned("tree-hook-fail-1")
            with self.assertRaises(RuntimeError) as ctx_1:
                store.save_tree(tree_fail_1, before_write_hook=_boom_hook)
            self.assertEqual(str(ctx_1.exception), "boom")
            self.assertFalse(os.path.lexists(str(private_dir / "trajectory-tree-hook-fail-1.json")))

            tree_fail_2 = _build_tree_with_chosen_and_pruned("tree-hook-fail-2")
            with self.assertRaises(RuntimeError) as ctx_2:
                store.save_from_tree(tree_fail_2, before_write_hook=_boom_hook)
            self.assertEqual(str(ctx_2.exception), "boom")
            self.assertFalse(os.path.lexists(str(private_dir / "trajectory-tree-hook-fail-2.json")))

            tmp_remnants = [p.name for p in private_dir.iterdir() if ".tmp" in p.name]
            self.assertEqual(tmp_remnants, [])


if __name__ == "__main__":
    unittest.main()
