from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path
from typing import Any, Dict, List

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
SCHEMAS_DIR = REPO_ROOT / "schemas"

if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from mcts_engine import schema_check
from mcts_engine.config import load_config
from mcts_engine.errors import (
    ContractViolation,
    ForcedPublicMode,
    PrivateDirUnavailable,
    UnsafePrivatePath,
)
from mcts_engine.models import (
    Candidate,
    StateSnapshot,
    TrajectoryStep,
    TrajectoryWriteOutcome,
)
from mcts_engine.overlay import DEFAULT_PRIVATE_DIR_NAME, PRIVATE_DIR_ENV
from mcts_engine.trajectory import TrajectoryLogger, TrajectoryStore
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


def _snapshot_tree_entries(root: Path) -> List[str]:
    entries: List[str] = []
    if not root.exists() and not root.is_symlink():
        return entries
    for dirpath, dirnames, filenames in os.walk(str(root), followlinks=False):
        base = Path(dirpath)
        dirnames.sort()
        filenames.sort()
        for dname in dirnames:
            child = base / dname
            rel = child.relative_to(root).as_posix()
            if child.is_symlink():
                entries.append(f"L:{rel}")
            else:
                entries.append(f"D:{rel}")
        for fname in filenames:
            child = base / fname
            rel = child.relative_to(root).as_posix()
            if child.is_symlink():
                entries.append(f"L:{rel}")
            else:
                entries.append(f"F:{rel}")
    entries.sort()
    return entries


def _build_pruned_and_violated_tree(tree_id: str = "tree-paired-01") -> TreeManager:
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
    tree.backpropagate_score("node-keep", 8.2)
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


class TrajectoryStoreTests(unittest.TestCase):
    """Acceptance tests for MCTS_S08_4 through MCTS_S08_7."""

    def test_MCTS_S08_4_writes_schema_valid_chosen_rejected_trajectory_to_private_dir(self) -> None:
        _record_source(
            self,
            "MCTS_S08_4",
            "temp repo .private write and readback validated against trajectory.schema.json with sibling preservation",
        )
        with tempfile.TemporaryDirectory() as tmp_dir:
            sandbox = Path(tmp_dir)
            repo_root = sandbox / "repo"
            docs_dir = repo_root / "docs"
            private_dir = repo_root / DEFAULT_PRIVATE_DIR_NAME
            docs_dir.mkdir(parents=True)
            private_dir.mkdir(parents=True)

            public_doc = docs_dir / "architecture.md"
            public_doc.write_text("# Public Doc\n", encoding="utf-8")
            unrelated_private = private_dir / "unrelated-note.txt"
            unrelated_private.write_text("preserve-me\n", encoding="utf-8")

            public_before = _snapshot_tree_entries(docs_dir)

            cfg = load_config(_valid_config_dict(), schema_dir=SCHEMAS_DIR)
            tree = _build_pruned_and_violated_tree("tree-paired-01")
            logger = TrajectoryLogger(schema_dir=SCHEMAS_DIR)
            chosen_steps, rejected_steps = logger.collect_from_tree(tree)

            store = TrajectoryStore.from_config(
                cfg,
                repo_root,
                env={},
                schema_dir=SCHEMAS_DIR,
            )
            outcome = store.save_from_tree(tree)

            # AC-ASSERT: MCTS_S08_4 saved trajectory inside .private passes trajectory.schema.json with paired parent_node_ids and zero public leakage
            self.assertTrue(outcome.saved)
            self.assertEqual(outcome.reason, "written")
            self.assertEqual(outcome.storage_mode, "private")
            self.assertIsNotNone(outcome.path)

            written_path = Path(str(outcome.path))
            self.assertEqual(written_path.parent, private_dir.resolve())
            self.assertTrue(written_path.is_file())

            loaded = json.loads(written_path.read_text(encoding="utf-8"))
            schema_check.assert_valid(loaded, "trajectory.schema.json", schema_dir=SCHEMAS_DIR)
            self.assertEqual(loaded["schema_version"], 1)
            self.assertEqual(loaded["storage_mode"], "private")
            self.assertIs(loaded["synthetic"], False)
            self.assertEqual(loaded["tree_id"], "tree-paired-01")
            self.assertEqual(loaded["golden_trajectory"], ["root", "node-keep", "node-goal"])
            self.assertEqual(len(loaded["chosen"]), len(chosen_steps))
            self.assertEqual(len(loaded["rejected"]), len(rejected_steps))

            expected_branch_keys = {"node_id", "parent_node_id", "action_id", "value"}
            for branch in loaded["chosen"] + loaded["rejected"]:
                self.assertEqual(set(branch.keys()), expected_branch_keys)

            chosen_parents = {b["parent_node_id"] for b in loaded["chosen"]}
            rejected_parents = {b["parent_node_id"] for b in loaded["rejected"]}
            self.assertTrue(rejected_parents.issubset(chosen_parents))
            self.assertEqual(chosen_parents, {"root", "node-keep"})

            explicit_outcome = store.save(
                "tree-explicit-02",
                chosen=[
                    TrajectoryStep(
                        node_id="n-keep",
                        parent_node_id="root",
                        action_id="a-keep",
                        value=0.9,
                        depth=2,
                        visits=4,
                    )
                ],
                rejected=[
                    TrajectoryStep(
                        node_id="n-drop",
                        parent_node_id="root",
                        action_id="a-drop",
                        value=0.0,
                        depth=2,
                        visits=0,
                    )
                ],
                golden_trajectory=["root", "n-keep"],
            )
            self.assertTrue(explicit_outcome.saved)
            explicit_doc = json.loads(Path(str(explicit_outcome.path)).read_text(encoding="utf-8"))
            schema_check.assert_valid(explicit_doc, "trajectory.schema.json", schema_dir=SCHEMAS_DIR)
            self.assertNotIn("depth", explicit_doc["chosen"][0])
            self.assertNotIn("visits", explicit_doc["chosen"][0])

            with self.assertRaises(ContractViolation):
                store.save(
                    "tree-orphan-03",
                    chosen=[
                        TrajectoryStep(
                            node_id="n1",
                            parent_node_id="parent-a",
                            action_id="a1",
                            value=0.75,
                        )
                    ],
                    rejected=[
                        TrajectoryStep(
                            node_id="n2",
                            parent_node_id="parent-b",
                            action_id="a2",
                            value=0.0,
                        )
                    ],
                    golden_trajectory=["root", "n1"],
                )
            self.assertFalse((private_dir / "trajectory-tree-orphan-03.json").exists())
            self.assertEqual(unrelated_private.read_text(encoding="utf-8"), "preserve-me\n")
            self.assertEqual(_snapshot_tree_entries(docs_dir), public_before)
            self.assertFalse((repo_root / "public_sample").exists())
            leftover_tmps = [p.name for p in private_dir.iterdir() if p.name.startswith(".tmp-")]
            self.assertEqual(leftover_tmps, [])

            sentinel_bytes = b"UNRELATED-DATA-DO-NOT-OVERWRITE"
            collision_chosen = [
                TrajectoryStep(
                    node_id="n-keep",
                    parent_node_id="root",
                    action_id="a-keep",
                    value=0.9,
                )
            ]
            collision_rejected = [
                TrajectoryStep(
                    node_id="n-drop",
                    parent_node_id="root",
                    action_id="a-drop",
                    value=0.0,
                )
            ]

            default_collision = private_dir / "trajectory-tree_collision.json"
            default_collision.write_bytes(sentinel_bytes)
            default_st = os.lstat(str(default_collision))
            default_ident = (default_st.st_dev, default_st.st_ino)

            with self.assertRaises(UnsafePrivatePath):
                store.save(
                    "tree_collision",
                    chosen=collision_chosen,
                    rejected=collision_rejected,
                    golden_trajectory=["root", "n-keep"],
                )
            with self.assertRaises(UnsafePrivatePath):
                store.save_from_tree(_build_pruned_and_violated_tree("tree_collision"))
            self.assertEqual(default_collision.read_bytes(), sentinel_bytes)
            post_default_st = os.lstat(str(default_collision))
            self.assertEqual(
                (post_default_st.st_dev, post_default_st.st_ino),
                default_ident,
            )

            custom_dir = private_dir / "custom"
            custom_dir.mkdir()
            custom_collision = custom_dir / "existing-notes.json"
            custom_collision.write_bytes(sentinel_bytes)
            custom_st = os.lstat(str(custom_collision))
            custom_ident = (custom_st.st_dev, custom_st.st_ino)

            with self.assertRaises(UnsafePrivatePath):
                store.save(
                    "tree-custom-collision",
                    chosen=collision_chosen,
                    rejected=collision_rejected,
                    golden_trajectory=["root", "n-keep"],
                    rel_path="custom/existing-notes.json",
                )
            self.assertEqual(custom_collision.read_bytes(), sentinel_bytes)
            post_custom_st = os.lstat(str(custom_collision))
            self.assertEqual(
                (post_custom_st.st_dev, post_custom_st.st_ino),
                custom_ident,
            )
            self.assertEqual(
                [p.name for p in private_dir.iterdir() if p.name.startswith(".tmp-")],
                [],
            )
            self.assertEqual(
                [p.name for p in custom_dir.iterdir() if p.name.startswith(".tmp-")],
                [],
            )

            with unittest.mock.patch(
                "mcts_engine.overlay._supports_anchored_dir_fd",
                return_value=False,
            ):
                fallback_outcome = store.save(
                    "tree-fallback-04",
                    chosen=collision_chosen,
                    rejected=collision_rejected,
                    golden_trajectory=["root", "n-keep"],
                    rel_path="custom/fallback-trajectory.json",
                )
                self.assertTrue(fallback_outcome.saved)
                self.assertEqual(fallback_outcome.reason, "written")
                fallback_path = Path(str(fallback_outcome.path))
                self.assertTrue(fallback_path.is_file())
                fallback_doc = json.loads(fallback_path.read_text(encoding="utf-8"))
                schema_check.assert_valid(
                    fallback_doc,
                    "trajectory.schema.json",
                    schema_dir=SCHEMAS_DIR,
                )
                self.assertEqual(fallback_doc["tree_id"], "tree-fallback-04")

                with self.assertRaises(UnsafePrivatePath):
                    store.save(
                        "tree_collision",
                        chosen=collision_chosen,
                        rejected=collision_rejected,
                        golden_trajectory=["root", "n-keep"],
                    )
                with self.assertRaises(UnsafePrivatePath):
                    store.save(
                        "tree-fallback-custom-collision",
                        chosen=collision_chosen,
                        rejected=collision_rejected,
                        golden_trajectory=["root", "n-keep"],
                        rel_path="custom/existing-notes.json",
                    )

            self.assertEqual(default_collision.read_bytes(), sentinel_bytes)
            fb_default_st = os.lstat(str(default_collision))
            self.assertEqual(
                (fb_default_st.st_dev, fb_default_st.st_ino),
                default_ident,
            )
            self.assertEqual(custom_collision.read_bytes(), sentinel_bytes)
            fb_custom_st = os.lstat(str(custom_collision))
            self.assertEqual(
                (fb_custom_st.st_dev, fb_custom_st.st_ino),
                custom_ident,
            )
            self.assertEqual(
                [p.name for p in private_dir.iterdir() if p.name.startswith(".tmp-")],
                [],
            )
            self.assertEqual(
                [p.name for p in custom_dir.iterdir() if p.name.startswith(".tmp-")],
                [],
            )
            self.assertEqual(_snapshot_tree_entries(docs_dir), public_before)
            self.assertFalse((repo_root / "public_sample").exists())
            self.assertEqual(os.lstat(str(written_path)).st_nlink, 1)
            self.assertEqual(
                os.lstat(str(Path(str(explicit_outcome.path)))).st_nlink,
                1,
            )
            self.assertEqual(os.lstat(str(fallback_path)).st_nlink, 1)

    def test_MCTS_S08_5_fails_closed_when_public_or_unavailable_with_zero_files_written(self) -> None:
        _record_source(
            self,
            "MCTS_S08_5",
            "forced public mode and missing private dir fail-closed before branch checks with zero files written",
        )
        with tempfile.TemporaryDirectory() as tmp_dir:
            sandbox = Path(tmp_dir)
            repo_root = sandbox / "repo"
            docs_dir = repo_root / "docs"
            public_sample_dir = repo_root / "public_sample"
            private_dir = repo_root / DEFAULT_PRIVATE_DIR_NAME
            docs_dir.mkdir(parents=True)
            public_sample_dir.mkdir(parents=True)
            private_dir.mkdir(parents=True)

            chosen_sample = [
                TrajectoryStep(
                    node_id="node-1",
                    parent_node_id="root",
                    action_id="act-1",
                    value=0.85,
                )
            ]
            rejected_sample = [
                TrajectoryStep(
                    node_id="node-2",
                    parent_node_id="root",
                    action_id="act-2",
                    value=0.0,
                )
            ]
            unpruned_tree = TreeManager(
                "tree-unpruned-fc",
                StateSnapshot(goal="check fail-closed priority", node_id="root", depth=0),
            )

            before_forced_public = _snapshot_tree_entries(sandbox)

            # AC-ASSERT: MCTS_S08_5 forced public mode and unavailable private dirs fail closed ahead of branch checks with zero files created
            for forced_val in ("", "   "):
                forced_store = TrajectoryStore(
                    repo_root,
                    env={PRIVATE_DIR_ENV: forced_val},
                    schema_dir=SCHEMAS_DIR,
                )
                with self.assertRaises(ForcedPublicMode):
                    forced_store.save(
                        "tree-fc-01",
                        chosen=chosen_sample,
                        rejected=rejected_sample,
                        golden_trajectory=["root", "node-1"],
                    )
                with self.assertRaises(ForcedPublicMode):
                    forced_store.save(
                        "tree-fc-empty",
                        chosen=chosen_sample,
                        rejected=[],
                        golden_trajectory=["root", "node-1"],
                    )
                with self.assertRaises(ForcedPublicMode):
                    forced_store.save_from_tree(unpruned_tree)

            unsafe_store = TrajectoryStore(
                repo_root,
                env={PRIVATE_DIR_ENV: "docs"},
                schema_dir=SCHEMAS_DIR,
            )
            with self.assertRaises(UnsafePrivatePath):
                unsafe_store.save(
                    "tree-unsafe-empty",
                    chosen=[],
                    rejected=[],
                    golden_trajectory=["root"],
                )

            self.assertEqual(_snapshot_tree_entries(sandbox), before_forced_public)

            private_dir.rmdir()
            before_missing = _snapshot_tree_entries(sandbox)

            unset_missing_store = TrajectoryStore(
                repo_root,
                env={},
                schema_dir=SCHEMAS_DIR,
            )
            with self.assertRaises(PrivateDirUnavailable):
                unset_missing_store.save(
                    "tree-missing-01",
                    chosen=chosen_sample,
                    rejected=rejected_sample,
                    golden_trajectory=["root", "node-1"],
                )
            with self.assertRaises(PrivateDirUnavailable):
                unset_missing_store.save(
                    "tree-missing-empty",
                    chosen=chosen_sample,
                    rejected=[],
                    golden_trajectory=["root", "node-1"],
                )
            with self.assertRaises(PrivateDirUnavailable):
                unset_missing_store.save_from_tree(unpruned_tree)

            ext_missing_store = TrajectoryStore(
                repo_root,
                env={PRIVATE_DIR_ENV: str(sandbox / "nonexistent_private_mount")},
                schema_dir=SCHEMAS_DIR,
            )
            with self.assertRaises(PrivateDirUnavailable):
                ext_missing_store.save(
                    "tree-ext-missing",
                    chosen=chosen_sample,
                    rejected=rejected_sample,
                    golden_trajectory=["root", "node-1"],
                )

            self.assertEqual(_snapshot_tree_entries(sandbox), before_missing)

    def test_MCTS_S08_6_returns_no_rejected_branches_outcome_when_unpruned(self) -> None:
        _record_source(
            self,
            "MCTS_S08_6",
            "unpruned compliant tree and all-violated tree return no_rejected_branches outcome with zero files",
        )
        with tempfile.TemporaryDirectory() as tmp_dir:
            sandbox = Path(tmp_dir)
            repo_root = sandbox / "repo"
            private_dir = repo_root / DEFAULT_PRIVATE_DIR_NAME
            private_dir.mkdir(parents=True)

            unpruned_tree = TreeManager(
                "tree-unpruned-01",
                StateSnapshot(goal="single compliant branch", node_id="root", depth=0),
            )
            unpruned_tree.expand_node(
                "root",
                candidates=[Candidate("act-only", "compliant step", 1.0)],
                retained_action_ids=["act-only"],
                child_snapshots={
                    "act-only": StateSnapshot(
                        goal="single compliant branch",
                        history=("act-only",),
                        node_id="node-only",
                        depth=1,
                    )
                },
            )
            unpruned_tree.backpropagate_score("node-only", 9.1)

            store = TrajectoryStore(repo_root, env={}, schema_dir=SCHEMAS_DIR)
            outcome = store.save_from_tree(unpruned_tree)

            # AC-ASSERT: MCTS_S08_6 unpruned tree with available private dir returns saved=False and reason='no_rejected_branches' without writing files
            self.assertEqual(
                outcome,
                TrajectoryWriteOutcome(
                    saved=False,
                    reason="no_rejected_branches",
                    path=None,
                    storage_mode="private",
                ),
            )
            self.assertEqual(list(private_dir.iterdir()), [])

            direct_outcome = store.save(
                "tree-unpruned-02",
                chosen=[
                    TrajectoryStep(
                        node_id="node-only",
                        parent_node_id="root",
                        action_id="act-only",
                        value=0.9,
                    )
                ],
                rejected=[],
                golden_trajectory=["root", "node-only"],
            )
            self.assertFalse(direct_outcome.saved)
            self.assertEqual(direct_outcome.reason, "no_rejected_branches")
            self.assertIsNone(direct_outcome.path)
            self.assertEqual(list(private_dir.iterdir()), [])

            all_violated_tree = TreeManager(
                "tree-all-violated-03",
                StateSnapshot(goal="all candidates violate constraint", node_id="root", depth=0),
            )
            all_violated_tree.expand_node(
                "root",
                candidates=[
                    Candidate("act-bad-1", "bad 1", 0.6),
                    Candidate("act-bad-2", "bad 2", 0.4),
                ],
                retained_action_ids=["act-bad-1", "act-bad-2"],
                child_snapshots={
                    "act-bad-1": StateSnapshot(
                        goal="all candidates violate constraint",
                        history=("act-bad-1",),
                        node_id="node-bad-1",
                        depth=1,
                    ),
                    "act-bad-2": StateSnapshot(
                        goal="all candidates violate constraint",
                        history=("act-bad-2",),
                        node_id="node-bad-2",
                        depth=1,
                    ),
                },
            )
            all_violated_tree.backpropagate_terminal("node-bad-1", TERMINAL_CONSTRAINT_VIOLATED)
            all_violated_tree.backpropagate_terminal("node-bad-2", TERMINAL_CONSTRAINT_VIOLATED)

            violated_outcome = store.save_tree(all_violated_tree)
            self.assertFalse(violated_outcome.saved)
            self.assertEqual(violated_outcome.reason, "no_rejected_branches")
            self.assertEqual(list(private_dir.iterdir()), [])

    def test_MCTS_S08_7_prevents_symlink_swap_race_during_atomic_write(self) -> None:
        _record_source(
            self,
            "MCTS_S08_7",
            "simulated TOCTOU directory-to-symlink swaps at before_open and before_replace hooks",
        )
        with tempfile.TemporaryDirectory() as tmp_dir:
            sandbox = Path(tmp_dir)
            repo_root = sandbox / "repo"
            private_dir = repo_root / DEFAULT_PRIVATE_DIR_NAME
            private_dir.mkdir(parents=True)

            honeypot_dir = sandbox / "external_honeypot"
            honeypot_dir.mkdir()
            honeypot_marker = honeypot_dir / "keep.txt"
            honeypot_marker.write_text("untouched\n", encoding="utf-8")

            chosen_steps = [
                TrajectoryStep(
                    node_id="node-keep",
                    parent_node_id="root",
                    action_id="act-keep",
                    value=0.8,
                )
            ]
            rejected_steps = [
                TrajectoryStep(
                    node_id="node-drop",
                    parent_node_id="root",
                    action_id="act-drop",
                    value=0.0,
                )
            ]

            displaced_open = sandbox / "displaced_before_open"

            def _swap_before_open(target_root: Path) -> None:
                os.rename(str(target_root), str(displaced_open))
                os.symlink(str(honeypot_dir), str(target_root))

            store = TrajectoryStore(repo_root, env={}, schema_dir=SCHEMAS_DIR)
            # AC-ASSERT: MCTS_S08_7 replacing private directory or target file with an external symlink mid-write raises UnsafePrivatePath with zero external files written
            with self.assertRaises(UnsafePrivatePath):
                store.save(
                    "tree-race-open",
                    chosen=chosen_steps,
                    rejected=rejected_steps,
                    golden_trajectory=["root", "node-keep"],
                    before_open_hook=_swap_before_open,
                )
            self.assertEqual([p.name for p in honeypot_dir.iterdir()], ["keep.txt"])
            self.assertEqual(honeypot_marker.read_text(encoding="utf-8"), "untouched\n")
            self.assertEqual(list(displaced_open.iterdir()), [])

            private_dir.unlink()
            os.rename(str(displaced_open), str(private_dir))
            innocent_file = private_dir / "innocent.json"
            innocent_file.write_text('{"keep": true}\n', encoding="utf-8")

            displaced_replace = sandbox / "displaced_before_replace"

            def _swap_before_replace(target_root: Path) -> None:
                os.rename(str(target_root), str(displaced_replace))
                os.symlink(str(honeypot_dir), str(target_root))

            with self.assertRaises(UnsafePrivatePath):
                store.save(
                    "tree-race-replace",
                    chosen=chosen_steps,
                    rejected=rejected_steps,
                    golden_trajectory=["root", "node-keep"],
                    before_replace_hook=_swap_before_replace,
                )
            self.assertEqual([p.name for p in honeypot_dir.iterdir()], ["keep.txt"])
            self.assertEqual([p.name for p in displaced_replace.iterdir()], ["innocent.json"])

            private_dir.unlink()
            os.rename(str(displaced_replace), str(private_dir))

            def _plant_leaf_symlink(target_root: Path) -> None:
                os.symlink(
                    str(honeypot_dir / "hijacked.json"),
                    str(target_root / "trajectory-tree-race-leaf.json"),
                )

            with self.assertRaises(UnsafePrivatePath):
                store.save(
                    "tree-race-leaf",
                    chosen=chosen_steps,
                    rejected=rejected_steps,
                    golden_trajectory=["root", "node-keep"],
                    before_replace_hook=_plant_leaf_symlink,
                )
            self.assertEqual([p.name for p in honeypot_dir.iterdir()], ["keep.txt"])
            leftover_tmps = [p.name for p in private_dir.iterdir() if p.name.startswith(".tmp-")]
            self.assertEqual(leftover_tmps, [])
            self.assertEqual((private_dir / "innocent.json").read_text(encoding="utf-8"), '{"keep": true}\n')

            raced_bytes = b"RACED-UNRELATED-FILE"
            raced_dirfd_path = private_dir / "trajectory-tree-race-regfile.json"
            raced_dirfd_idents: List[Any] = []

            def _plant_regular_file_dirfd(target_root: Path) -> None:
                planted = target_root / "trajectory-tree-race-regfile.json"
                planted.write_bytes(raced_bytes)
                planted_st = os.lstat(str(planted))
                raced_dirfd_idents.append((planted_st.st_dev, planted_st.st_ino))

            with self.assertRaises(UnsafePrivatePath):
                store.save(
                    "tree-race-regfile",
                    chosen=chosen_steps,
                    rejected=rejected_steps,
                    golden_trajectory=["root", "node-keep"],
                    before_replace_hook=_plant_regular_file_dirfd,
                )
            self.assertEqual(len(raced_dirfd_idents), 1)
            self.assertEqual(raced_dirfd_path.read_bytes(), raced_bytes)
            post_dirfd_st = os.lstat(str(raced_dirfd_path))
            self.assertEqual(
                (post_dirfd_st.st_dev, post_dirfd_st.st_ino),
                raced_dirfd_idents[0],
            )
            self.assertEqual(
                [p.name for p in private_dir.iterdir() if p.name.startswith(".tmp-")],
                [],
            )

            raced_fb_path = private_dir / "trajectory-tree-race-fb-regfile.json"
            raced_fb_idents: List[Any] = []

            def _plant_regular_file_fallback(target_root: Path) -> None:
                planted = target_root / "trajectory-tree-race-fb-regfile.json"
                planted.write_bytes(raced_bytes)
                planted_st = os.lstat(str(planted))
                raced_fb_idents.append((planted_st.st_dev, planted_st.st_ino))

            def _plant_fb_leaf_symlink(target_root: Path) -> None:
                os.symlink(
                    str(honeypot_dir / "fb-hijacked.json"),
                    str(target_root / "trajectory-tree-race-fb-leaf.json"),
                )

            displaced_fb_replace = sandbox / "displaced_fb_before_replace"

            def _swap_fb_before_replace(target_root: Path) -> None:
                os.rename(str(target_root), str(displaced_fb_replace))
                os.symlink(str(honeypot_dir), str(target_root))

            with unittest.mock.patch(
                "mcts_engine.overlay._supports_anchored_dir_fd",
                return_value=False,
            ):
                with self.assertRaises(UnsafePrivatePath):
                    store.save(
                        "tree-race-fb-regfile",
                        chosen=chosen_steps,
                        rejected=rejected_steps,
                        golden_trajectory=["root", "node-keep"],
                        before_replace_hook=_plant_regular_file_fallback,
                    )
                self.assertEqual(len(raced_fb_idents), 1)
                self.assertEqual(raced_fb_path.read_bytes(), raced_bytes)
                post_fb_st = os.lstat(str(raced_fb_path))
                self.assertEqual(
                    (post_fb_st.st_dev, post_fb_st.st_ino),
                    raced_fb_idents[0],
                )
                self.assertEqual(
                    [p.name for p in private_dir.iterdir() if p.name.startswith(".tmp-")],
                    [],
                )

                with self.assertRaises(UnsafePrivatePath):
                    store.save(
                        "tree-race-fb-leaf",
                        chosen=chosen_steps,
                        rejected=rejected_steps,
                        golden_trajectory=["root", "node-keep"],
                        before_replace_hook=_plant_fb_leaf_symlink,
                    )
                self.assertEqual([p.name for p in honeypot_dir.iterdir()], ["keep.txt"])
                self.assertEqual(
                    [p.name for p in private_dir.iterdir() if p.name.startswith(".tmp-")],
                    [],
                )

                with self.assertRaises(UnsafePrivatePath):
                    store.save(
                        "tree-race-fb-dir",
                        chosen=chosen_steps,
                        rejected=rejected_steps,
                        golden_trajectory=["root", "node-keep"],
                        before_replace_hook=_swap_fb_before_replace,
                    )

            self.assertEqual([p.name for p in honeypot_dir.iterdir()], ["keep.txt"])
            self.assertEqual(honeypot_marker.read_text(encoding="utf-8"), "untouched\n")
            private_dir.unlink()
            os.rename(str(displaced_fb_replace), str(private_dir))
            self.assertEqual(
                (private_dir / "innocent.json").read_text(encoding="utf-8"),
                '{"keep": true}\n',
            )
            self.assertFalse(
                os.path.lexists(
                    str(private_dir / "trajectory-tree-race-fb-dir.json")
                )
            )
            isolated_fb_tmps = [
                p.name for p in private_dir.iterdir() if p.name.startswith(".tmp-")
            ]
            self.assertEqual(isolated_fb_tmps, [])

            commit_raced_bytes = b"COMMIT-INSTANT-UNRELATED-FILE"
            commit_dirfd_reg = private_dir / "trajectory-tree-commit-regfile.json"
            commit_dirfd_idents: List[Any] = []

            def _plant_commit_regfile_dirfd(target_root: Path) -> None:
                planted = target_root / "trajectory-tree-commit-regfile.json"
                planted.write_bytes(commit_raced_bytes)
                planted_st = os.lstat(str(planted))
                commit_dirfd_idents.append((planted_st.st_dev, planted_st.st_ino))

            with self.assertRaises(UnsafePrivatePath):
                store.save(
                    "tree-commit-regfile",
                    chosen=chosen_steps,
                    rejected=rejected_steps,
                    golden_trajectory=["root", "node-keep"],
                    before_commit_hook=_plant_commit_regfile_dirfd,
                )
            self.assertEqual(len(commit_dirfd_idents), 1)
            self.assertEqual(commit_dirfd_reg.read_bytes(), commit_raced_bytes)
            post_commit_dirfd_st = os.lstat(str(commit_dirfd_reg))
            self.assertEqual(
                (post_commit_dirfd_st.st_dev, post_commit_dirfd_st.st_ino),
                commit_dirfd_idents[0],
            )
            self.assertEqual(post_commit_dirfd_st.st_nlink, 1)
            self.assertEqual(
                [p.name for p in private_dir.iterdir() if p.name.startswith(".tmp-")],
                [],
            )
            commit_dirfd_reg.unlink()

            commit_tree_reg = private_dir / "trajectory-tree-commit-savetree.json"
            commit_tree_idents: List[Any] = []

            def _plant_commit_regfile_savetree(target_root: Path) -> None:
                planted = target_root / "trajectory-tree-commit-savetree.json"
                planted.write_bytes(commit_raced_bytes)
                planted_st = os.lstat(str(planted))
                commit_tree_idents.append((planted_st.st_dev, planted_st.st_ino))

            with self.assertRaises(UnsafePrivatePath):
                store.save_tree(
                    _build_pruned_and_violated_tree("tree-commit-savetree"),
                    before_commit_hook=_plant_commit_regfile_savetree,
                )
            self.assertEqual(len(commit_tree_idents), 1)
            self.assertEqual(commit_tree_reg.read_bytes(), commit_raced_bytes)
            post_commit_tree_st = os.lstat(str(commit_tree_reg))
            self.assertEqual(
                (post_commit_tree_st.st_dev, post_commit_tree_st.st_ino),
                commit_tree_idents[0],
            )
            self.assertEqual(post_commit_tree_st.st_nlink, 1)
            self.assertEqual(
                [p.name for p in private_dir.iterdir() if p.name.startswith(".tmp-")],
                [],
            )
            commit_tree_reg.unlink()

            def _plant_commit_dangling_symlink_dirfd(target_root: Path) -> None:
                os.symlink(
                    str(honeypot_dir / "commit-dangling.json"),
                    str(target_root / "trajectory-tree-commit-dangling.json"),
                )

            with self.assertRaises(UnsafePrivatePath):
                store.save(
                    "tree-commit-dangling",
                    chosen=chosen_steps,
                    rejected=rejected_steps,
                    golden_trajectory=["root", "node-keep"],
                    before_commit_hook=_plant_commit_dangling_symlink_dirfd,
                )
            self.assertEqual([p.name for p in honeypot_dir.iterdir()], ["keep.txt"])
            self.assertTrue(
                os.path.islink(
                    str(private_dir / "trajectory-tree-commit-dangling.json")
                )
            )
            self.assertEqual(
                [p.name for p in private_dir.iterdir() if p.name.startswith(".tmp-")],
                [],
            )
            (private_dir / "trajectory-tree-commit-dangling.json").unlink()

            honeypot_existing = honeypot_dir / "commit-hijacked.json"
            ext_bytes = b'{"external": "do-not-clobber"}\n'
            honeypot_existing.write_bytes(ext_bytes)
            ext_st = os.lstat(str(honeypot_existing))
            ext_ident = (ext_st.st_dev, ext_st.st_ino)

            def _plant_commit_ext_symlink_dirfd(target_root: Path) -> None:
                os.symlink(
                    str(honeypot_existing),
                    str(target_root / "trajectory-tree-commit-extlink.json"),
                )

            with self.assertRaises(UnsafePrivatePath):
                store.save(
                    "tree-commit-extlink",
                    chosen=chosen_steps,
                    rejected=rejected_steps,
                    golden_trajectory=["root", "node-keep"],
                    before_commit_hook=_plant_commit_ext_symlink_dirfd,
                )
            self.assertEqual(honeypot_existing.read_bytes(), ext_bytes)
            post_ext_st = os.lstat(str(honeypot_existing))
            self.assertEqual(
                (post_ext_st.st_dev, post_ext_st.st_ino),
                ext_ident,
            )
            self.assertEqual(post_ext_st.st_nlink, 1)
            self.assertEqual(
                sorted(p.name for p in honeypot_dir.iterdir()),
                ["commit-hijacked.json", "keep.txt"],
            )
            self.assertTrue(
                os.path.islink(
                    str(private_dir / "trajectory-tree-commit-extlink.json")
                )
            )
            self.assertEqual(
                [p.name for p in private_dir.iterdir() if p.name.startswith(".tmp-")],
                [],
            )
            (private_dir / "trajectory-tree-commit-extlink.json").unlink()

            commit_fb_reg = private_dir / "trajectory-tree-commit-fb-regfile.json"
            commit_fb_idents: List[Any] = []

            def _plant_commit_regfile_fb(target_root: Path) -> None:
                planted = target_root / "trajectory-tree-commit-fb-regfile.json"
                planted.write_bytes(commit_raced_bytes)
                planted_st = os.lstat(str(planted))
                commit_fb_idents.append((planted_st.st_dev, planted_st.st_ino))

            def _plant_commit_dangling_symlink_fb(target_root: Path) -> None:
                os.symlink(
                    str(honeypot_dir / "fb-commit-dangling.json"),
                    str(target_root / "trajectory-tree-commit-fb-dangling.json"),
                )

            def _plant_commit_ext_symlink_fb(target_root: Path) -> None:
                os.symlink(
                    str(honeypot_existing),
                    str(target_root / "trajectory-tree-commit-fb-extlink.json"),
                )

            with unittest.mock.patch(
                "mcts_engine.overlay._supports_anchored_dir_fd",
                return_value=False,
            ):
                with self.assertRaises(UnsafePrivatePath):
                    store.save(
                        "tree-commit-fb-regfile",
                        chosen=chosen_steps,
                        rejected=rejected_steps,
                        golden_trajectory=["root", "node-keep"],
                        before_commit_hook=_plant_commit_regfile_fb,
                    )
                self.assertEqual(len(commit_fb_idents), 1)
                self.assertEqual(commit_fb_reg.read_bytes(), commit_raced_bytes)
                post_commit_fb_st = os.lstat(str(commit_fb_reg))
                self.assertEqual(
                    (post_commit_fb_st.st_dev, post_commit_fb_st.st_ino),
                    commit_fb_idents[0],
                )
                self.assertEqual(post_commit_fb_st.st_nlink, 1)
                self.assertEqual(
                    [
                        p.name
                        for p in private_dir.iterdir()
                        if p.name.startswith(".tmp-")
                    ],
                    [],
                )
                commit_fb_reg.unlink()

                with self.assertRaises(UnsafePrivatePath):
                    store.save(
                        "tree-commit-fb-dangling",
                        chosen=chosen_steps,
                        rejected=rejected_steps,
                        golden_trajectory=["root", "node-keep"],
                        before_commit_hook=_plant_commit_dangling_symlink_fb,
                    )
                self.assertEqual(
                    sorted(p.name for p in honeypot_dir.iterdir()),
                    ["commit-hijacked.json", "keep.txt"],
                )
                self.assertTrue(
                    os.path.islink(
                        str(
                            private_dir
                            / "trajectory-tree-commit-fb-dangling.json"
                        )
                    )
                )
                self.assertEqual(
                    [
                        p.name
                        for p in private_dir.iterdir()
                        if p.name.startswith(".tmp-")
                    ],
                    [],
                )
                (private_dir / "trajectory-tree-commit-fb-dangling.json").unlink()

                with self.assertRaises(UnsafePrivatePath):
                    store.save(
                        "tree-commit-fb-extlink",
                        chosen=chosen_steps,
                        rejected=rejected_steps,
                        golden_trajectory=["root", "node-keep"],
                        before_commit_hook=_plant_commit_ext_symlink_fb,
                    )
                self.assertEqual(honeypot_existing.read_bytes(), ext_bytes)
                post_fb_ext_st = os.lstat(str(honeypot_existing))
                self.assertEqual(
                    (post_fb_ext_st.st_dev, post_fb_ext_st.st_ino),
                    ext_ident,
                )
                self.assertEqual(post_fb_ext_st.st_nlink, 1)
                self.assertEqual(
                    sorted(p.name for p in honeypot_dir.iterdir()),
                    ["commit-hijacked.json", "keep.txt"],
                )
                self.assertTrue(
                    os.path.islink(
                        str(
                            private_dir
                            / "trajectory-tree-commit-fb-extlink.json"
                        )
                    )
                )
                self.assertEqual(
                    [
                        p.name
                        for p in private_dir.iterdir()
                        if p.name.startswith(".tmp-")
                    ],
                    [],
                )
                (private_dir / "trajectory-tree-commit-fb-extlink.json").unlink()

            honeypot_existing.unlink()
            self.assertEqual([p.name for p in honeypot_dir.iterdir()], ["keep.txt"])
            self.assertEqual(honeypot_marker.read_text(encoding="utf-8"), "untouched\n")
            self.assertEqual(
                (private_dir / "innocent.json").read_text(encoding="utf-8"),
                '{"keep": true}\n',
            )

            displaced_write_dirfd = sandbox / "displaced_before_write_dirfd"
            midflight_dirfd_root: List[Any] = []

            def _swap_before_write_dirfd(target_root: Path) -> None:
                os.rename(str(target_root), str(displaced_write_dirfd))
                os.symlink(str(honeypot_dir), str(target_root))

            def _inspect_midflight_dirfd_root(_target_root: Path) -> None:
                midflight_dirfd_root.append(
                    (
                        [p.name for p in honeypot_dir.iterdir()],
                        [
                            p.name
                            for p in displaced_write_dirfd.iterdir()
                            if p.name.startswith(".tmp-")
                        ],
                    )
                )

            with self.assertRaises(UnsafePrivatePath):
                store.save(
                    "tree-race-write-dirfd",
                    chosen=chosen_steps,
                    rejected=rejected_steps,
                    golden_trajectory=["root", "node-keep"],
                    before_write_hook=_swap_before_write_dirfd,
                    before_replace_hook=_inspect_midflight_dirfd_root,
                )
            self.assertEqual(len(midflight_dirfd_root), 1)
            self.assertEqual(midflight_dirfd_root[0][0], ["keep.txt"])
            self.assertEqual(len(midflight_dirfd_root[0][1]), 1)
            self.assertEqual([p.name for p in honeypot_dir.iterdir()], ["keep.txt"])
            self.assertEqual(honeypot_marker.read_text(encoding="utf-8"), "untouched\n")
            private_dir.unlink()
            os.rename(str(displaced_write_dirfd), str(private_dir))
            self.assertEqual(
                [p.name for p in private_dir.iterdir() if p.name.startswith(".tmp-")],
                [],
            )
            self.assertFalse(
                os.path.lexists(
                    str(private_dir / "trajectory-tree-race-write-dirfd.json")
                )
            )

            displaced_nested_dirfd = sandbox / "displaced_nested_write_dirfd"
            midflight_dirfd_nested: List[Any] = []

            def _swap_nested_before_write_dirfd(target_root: Path) -> None:
                nested_dir = target_root / "nested"
                os.rename(str(nested_dir), str(displaced_nested_dirfd))
                os.symlink(str(honeypot_dir), str(nested_dir))

            def _inspect_midflight_dirfd_nested(_target_root: Path) -> None:
                midflight_dirfd_nested.append(
                    (
                        [p.name for p in honeypot_dir.iterdir()],
                        [
                            p.name
                            for p in (displaced_nested_dirfd / "sub").iterdir()
                            if p.name.startswith(".tmp-")
                        ],
                    )
                )

            with self.assertRaises(UnsafePrivatePath):
                store.save(
                    "tree-race-write-nested-dirfd",
                    chosen=chosen_steps,
                    rejected=rejected_steps,
                    golden_trajectory=["root", "node-keep"],
                    rel_path="nested/sub/trajectory.json",
                    before_write_hook=_swap_nested_before_write_dirfd,
                    before_replace_hook=_inspect_midflight_dirfd_nested,
                )
            self.assertEqual(len(midflight_dirfd_nested), 1)
            self.assertEqual(midflight_dirfd_nested[0][0], ["keep.txt"])
            self.assertEqual(len(midflight_dirfd_nested[0][1]), 1)
            self.assertEqual([p.name for p in honeypot_dir.iterdir()], ["keep.txt"])
            self.assertEqual(honeypot_marker.read_text(encoding="utf-8"), "untouched\n")
            self.assertEqual(
                [
                    p.name
                    for p in (displaced_nested_dirfd / "sub").iterdir()
                    if p.name.startswith(".tmp-")
                ],
                [],
            )
            self.assertFalse(
                os.path.lexists(
                    str(displaced_nested_dirfd / "sub" / "trajectory.json")
                )
            )
            (private_dir / "nested").unlink()
            (displaced_nested_dirfd / "sub").rmdir()
            displaced_nested_dirfd.rmdir()

            parent_cwd_before = os.getcwd()
            displaced_write_fb = sandbox / "displaced_before_write_fb"
            midflight_fb_root: List[Any] = []

            def _swap_before_write_fb(target_root: Path) -> None:
                self.assertEqual(os.getcwd(), parent_cwd_before)
                os.rename(str(target_root), str(displaced_write_fb))
                os.symlink(str(honeypot_dir), str(target_root))

            def _inspect_midflight_fb_root(_target_root: Path) -> None:
                self.assertEqual(os.getcwd(), parent_cwd_before)
                midflight_fb_root.append(
                    (
                        [p.name for p in honeypot_dir.iterdir()],
                        [
                            p.name
                            for p in displaced_write_fb.iterdir()
                            if p.name.startswith(".tmp-")
                        ],
                    )
                )

            displaced_nested_fb = sandbox / "displaced_nested_write_fb"
            midflight_fb_nested: List[Any] = []

            def _swap_nested_before_write_fb(target_root: Path) -> None:
                self.assertEqual(os.getcwd(), parent_cwd_before)
                nested_dir = target_root / "nested"
                os.rename(str(nested_dir), str(displaced_nested_fb))
                os.symlink(str(honeypot_dir), str(nested_dir))

            def _inspect_midflight_fb_nested(_target_root: Path) -> None:
                self.assertEqual(os.getcwd(), parent_cwd_before)
                midflight_fb_nested.append(
                    (
                        [p.name for p in honeypot_dir.iterdir()],
                        [
                            p.name
                            for p in (displaced_nested_fb / "sub").iterdir()
                            if p.name.startswith(".tmp-")
                        ],
                    )
                )

            with unittest.mock.patch(
                "mcts_engine.overlay._supports_anchored_dir_fd",
                return_value=False,
            ):
                with self.assertRaises(UnsafePrivatePath):
                    store.save(
                        "tree-race-write-fb",
                        chosen=chosen_steps,
                        rejected=rejected_steps,
                        golden_trajectory=["root", "node-keep"],
                        before_write_hook=_swap_before_write_fb,
                        before_replace_hook=_inspect_midflight_fb_root,
                    )
                self.assertEqual(os.getcwd(), parent_cwd_before)
                self.assertEqual(len(midflight_fb_root), 1)
                self.assertEqual(midflight_fb_root[0][0], ["keep.txt"])
                self.assertEqual(len(midflight_fb_root[0][1]), 1)
                self.assertEqual(
                    [p.name for p in honeypot_dir.iterdir()],
                    ["keep.txt"],
                )
                self.assertEqual(
                    honeypot_marker.read_text(encoding="utf-8"),
                    "untouched\n",
                )
                private_dir.unlink()
                os.rename(str(displaced_write_fb), str(private_dir))
                self.assertEqual(
                    [
                        p.name
                        for p in private_dir.iterdir()
                        if p.name.startswith(".tmp-")
                    ],
                    [],
                )
                self.assertFalse(
                    os.path.lexists(
                        str(private_dir / "trajectory-tree-race-write-fb.json")
                    )
                )

                with self.assertRaises(UnsafePrivatePath):
                    store.save(
                        "tree-race-write-nested-fb",
                        chosen=chosen_steps,
                        rejected=rejected_steps,
                        golden_trajectory=["root", "node-keep"],
                        rel_path="nested/sub/trajectory.json",
                        before_write_hook=_swap_nested_before_write_fb,
                        before_replace_hook=_inspect_midflight_fb_nested,
                    )
                self.assertEqual(os.getcwd(), parent_cwd_before)
                self.assertEqual(len(midflight_fb_nested), 1)
                self.assertEqual(midflight_fb_nested[0][0], ["keep.txt"])
                self.assertEqual(len(midflight_fb_nested[0][1]), 1)
                self.assertEqual(
                    [p.name for p in honeypot_dir.iterdir()],
                    ["keep.txt"],
                )
                self.assertEqual(
                    honeypot_marker.read_text(encoding="utf-8"),
                    "untouched\n",
                )
                self.assertEqual(
                    [
                        p.name
                        for p in (displaced_nested_fb / "sub").iterdir()
                        if p.name.startswith(".tmp-")
                    ],
                    [],
                )
                self.assertFalse(
                    os.path.lexists(
                        str(displaced_nested_fb / "sub" / "trajectory.json")
                    )
                )
                (private_dir / "nested").unlink()
                (displaced_nested_fb / "sub").rmdir()
                displaced_nested_fb.rmdir()

                ok_fb_nested = store.save(
                    "tree-fb-cwd-ok",
                    chosen=chosen_steps,
                    rejected=rejected_steps,
                    golden_trajectory=["root", "node-keep"],
                    rel_path="nested/ok/trajectory.json",
                )
                self.assertEqual(os.getcwd(), parent_cwd_before)
                self.assertTrue(ok_fb_nested.saved)
                ok_fb_path = Path(str(ok_fb_nested.path))
                self.assertTrue(ok_fb_path.is_file())
                self.assertEqual(os.lstat(str(ok_fb_path)).st_nlink, 1)
                ok_fb_doc = json.loads(ok_fb_path.read_text(encoding="utf-8"))
                schema_check.assert_valid(
                    ok_fb_doc,
                    "trajectory.schema.json",
                    schema_dir=SCHEMAS_DIR,
                )
                self.assertEqual(
                    [
                        p.name
                        for p in ok_fb_path.parent.iterdir()
                        if p.name.startswith(".tmp-")
                    ],
                    [],
                )

            self.assertEqual(os.getcwd(), parent_cwd_before)
            self.assertEqual([p.name for p in honeypot_dir.iterdir()], ["keep.txt"])
            self.assertEqual(honeypot_marker.read_text(encoding="utf-8"), "untouched\n")
            self.assertEqual(
                (private_dir / "innocent.json").read_text(encoding="utf-8"),
                '{"keep": true}\n',
            )


if __name__ == "__main__":
    unittest.main()
