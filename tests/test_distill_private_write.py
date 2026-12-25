from __future__ import annotations

import json
import os
import sys
import unittest
import unittest.mock
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
TESTS_DIR = Path(__file__).resolve().parent

if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

import helpers
from mcts_engine.distill import export_distill_datasets
from mcts_engine.errors import (
    ContractViolation,
    ForcedPublicMode,
    PrivateDirUnavailable,
    UnsafePrivatePath,
)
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
                "value": 0.1,
            }
        ],
        "golden_trajectory": [f"{tree_id}-root", f"{tree_id}-c1"],
    }


class DistillPrivateWriteTests(unittest.TestCase):
    """Acceptance tests for MCTSP3_S13_1 private-only dataset persistence and fail-closed guards."""

    def test_MCTSP3_S13_1_writes_datasets_only_to_private_dir_and_fails_closed_on_public_or_missing(
        self,
    ) -> None:
        _record_source(
            self,
            "MCTSP3_S13_1",
            "isolated .scratch repo and private dir testing tri-state KEV_HARNESS_PRIVATE_DIR (valid external/.private, forced public mode, missing dir) and zero public/public_sample writes",
        )
        scratch_root = helpers.make_scratch_dir(prefix="p3_s13_")
        self.addCleanup(helpers.cleanup_scratch_dir, scratch_root)

        repo_root = scratch_root / "repo"
        src_dir = repo_root / "src"
        docs_dir = repo_root / "docs"
        public_sample_dir = repo_root / "public_sample"
        src_dir.mkdir(parents=True)
        docs_dir.mkdir(parents=True)
        public_sample_dir.mkdir(parents=True)
        (docs_dir / "readme.md").write_text("public doc\n", encoding="utf-8")
        (public_sample_dir / "sample.json").write_text("{}\n", encoding="utf-8")

        private_dir = scratch_root / "private_store"
        private_dir.mkdir()

        trajs = [_sample_traj("tree-priv-1"), _sample_traj("tree-priv-5")]
        task_map = {"tree-priv-1": "task-001", "tree-priv-5": "task-005"}

        src_before = _snapshot_tree(src_dir)
        docs_before = _snapshot_tree(docs_dir)
        sample_before = _snapshot_tree(public_sample_dir)

        outcome = export_distill_datasets(
            repo_root,
            trajs,
            task_map,
            kind="both",
            output_dir_rel="datasets/v1",
            env={PRIVATE_DIR_ENV: str(private_dir)},
        )
        # AC-ASSERT: MCTSP3_S13_1 compliant private mode writes Expert and DPO JSONL solely inside private_dir with zero writes to public repo or public_sample
        self.assertIn("expert_train", outcome.written_files)
        self.assertIn("expert_val", outcome.written_files)
        self.assertIn("dpo_train", outcome.written_files)
        self.assertIn("dpo_val", outcome.written_files)
        private_resolved = private_dir.resolve()
        for written_str in outcome.written_files.values():
            written_path = Path(written_str)
            self.assertTrue(written_path.is_file())
            self.assertIn(private_resolved, written_path.parents)
        self.assertEqual(list(repo_root.rglob("*.jsonl")), [])
        self.assertEqual(_snapshot_tree(src_dir), src_before)
        self.assertEqual(_snapshot_tree(docs_dir), docs_before)
        self.assertEqual(_snapshot_tree(public_sample_dir), sample_before)

        private_before_fail = _snapshot_tree(private_dir)

        # AC-ASSERT: MCTSP3_S13_1 empty/whitespace KEV_HARNESS_PRIVATE_DIR raises ForcedPublicMode and missing private dir raises PrivateDirUnavailable with zero writes
        for blank_env in ("", "   ", "\t"):
            with self.assertRaises(ForcedPublicMode):
                export_distill_datasets(
                    repo_root,
                    trajs,
                    task_map,
                    kind="both",
                    output_dir_rel="datasets/forced_public",
                    env={PRIVATE_DIR_ENV: blank_env},
                )

        # Unset env without repo/.private directory -> PrivateDirUnavailable
        with self.assertRaises(PrivateDirUnavailable):
            export_distill_datasets(
                repo_root,
                trajs,
                task_map,
                kind="both",
                output_dir_rel="datasets/missing_default",
                env={},
            )

        # Configured env pointing to non-existent directory -> PrivateDirUnavailable
        missing_dir = scratch_root / "missing_private_dir"
        with self.assertRaises(PrivateDirUnavailable):
            export_distill_datasets(
                repo_root,
                trajs,
                task_map,
                kind="both",
                output_dir_rel="datasets/missing_configured",
                env={PRIVATE_DIR_ENV: str(missing_dir)},
            )
        self.assertFalse(missing_dir.exists())

        # Unsafe traversal output_dir_rel -> UnsafePrivatePath with zero writes
        with self.assertRaises(UnsafePrivatePath):
            export_distill_datasets(
                repo_root,
                trajs,
                task_map,
                kind="both",
                output_dir_rel="../escape",
                env={PRIVATE_DIR_ENV: str(private_dir)},
            )

        # Canonical repo/.private mode when KEV_HARNESS_PRIVATE_DIR is unset
        canonical_repo = scratch_root / "repo_with_default_private"
        (canonical_repo / "public_sample").mkdir(parents=True)
        (canonical_repo / ".private").mkdir(parents=True)
        canonical_outcome = export_distill_datasets(
            canonical_repo,
            trajs,
            task_map,
            kind="both",
            output_dir_rel="datasets/default_mode",
            env={},
        )
        canonical_private_resolved = (canonical_repo / ".private").resolve()
        for written_str in canonical_outcome.written_files.values():
            self.assertIn(canonical_private_resolved, Path(written_str).parents)
        self.assertEqual(list((canonical_repo / "public_sample").rglob("*.jsonl")), [])

        self.assertEqual(_snapshot_tree(private_dir), private_before_fail)
        self.assertEqual(list(repo_root.rglob("*.jsonl")), [])
        self.assertEqual(_snapshot_tree(public_sample_dir), sample_before)

    def test_in_memory_private_write_prechecks_without_disk_writes(self) -> None:
        trajs = [_sample_traj("tree-mem-priv")]
        task_map = {"tree-mem-priv": "task-001"}

        for blank_env in ("", "   "):
            with self.assertRaises(ForcedPublicMode):
                export_distill_datasets(
                    REPO_ROOT,
                    trajs,
                    task_map,
                    kind="both",
                    output_dir_rel="datasets/mem_public",
                    env={PRIVATE_DIR_ENV: blank_env},
                )

        with self.assertRaises(PrivateDirUnavailable):
            export_distill_datasets(
                REPO_ROOT,
                trajs,
                task_map,
                kind="both",
                output_dir_rel="datasets/mem_missing",
                env={
                    PRIVATE_DIR_ENV: str(
                        REPO_ROOT.parent / "nonexistent-private-dir-for-in-memory-check"
                    )
                },
            )

        with self.assertRaises(UnsafePrivatePath):
            export_distill_datasets(
                REPO_ROOT,
                trajs,
                task_map,
                kind="both",
                output_dir_rel="datasets/mem_repo_root",
                env={PRIVATE_DIR_ENV: "."},
            )

        with unittest.mock.patch(
            "mcts_engine.overlay.require_private_dir",
            return_value=Path("in-memory-private-root"),
        ):
            with self.assertRaises(ContractViolation):
                export_distill_datasets(
                    REPO_ROOT,
                    trajs,
                    task_map,
                    kind="invalid_kind",
                    output_dir_rel="datasets/mem_bad_kind",
                    env={PRIVATE_DIR_ENV: "in-memory-private-root"},
                )


if __name__ == "__main__":
    unittest.main()
