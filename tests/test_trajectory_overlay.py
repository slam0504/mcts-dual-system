from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from typing import List

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"

if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from mcts_engine.errors import (
    ForcedPublicMode,
    PrivateDirUnavailable,
    UnsafePrivatePath,
)
from mcts_engine.overlay import (
    DEFAULT_PRIVATE_DIR_NAME,
    PRIVATE_DIR_ENV,
    atomic_write_private_json,
    is_forced_public_mode,
    is_private_mode,
    require_private_dir,
    resolve_private_dir,
    resolve_private_file_path,
    validate_relative_private_path,
    validate_tree_id,
)


def _record_source(test_case: unittest.TestCase, case_id: str, detail: str) -> None:
    run_dir = os.environ.get("AC_RUN_DIR")
    if not run_dir:
        return
    tid = "::".join(test_case.id().rsplit(".", 1))
    row = {"case": case_id, "test": tid, "mode": "fake", "detail": detail}
    with (Path(run_dir) / "data-sources.jsonl").open("a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(row, ensure_ascii=False) + "\n")


class TrajectoryOverlayTests(unittest.TestCase):
    """Acceptance tests for MCTS_S08_1 through MCTS_S08_3."""

    def test_MCTS_S08_1_resolves_tri_state_private_dir_and_whitespace_public_mode(self) -> None:
        _record_source(
            self,
            "MCTS_S08_1",
            "temp sandbox directories exercising unset, empty/whitespace forced-public, relative, and external absolute KEV_HARNESS_PRIVATE_DIR",
        )
        with tempfile.TemporaryDirectory() as tmp_dir:
            sandbox = Path(tmp_dir)
            repo_root = sandbox / "repo"
            repo_root.mkdir()
            sibling_private = sandbox / "sibling_private"
            sibling_private.mkdir()
            external_private = sandbox / "external_private"
            external_private.mkdir()

            self.assertFalse(is_forced_public_mode(env={}))
            self.assertIsNone(resolve_private_dir(repo_root, env={}, strict=False))
            self.assertFalse(is_private_mode(repo_root, env={}, strict=False))
            with self.assertRaises(PrivateDirUnavailable):
                resolve_private_dir(repo_root, env={}, strict=True)
            with self.assertRaises(PrivateDirUnavailable):
                require_private_dir(repo_root, env={})

            default_private = repo_root / DEFAULT_PRIVATE_DIR_NAME
            default_private.write_text("not-a-directory\n", encoding="utf-8")
            self.assertIsNone(resolve_private_dir(repo_root, env={}, strict=False))
            with self.assertRaises(PrivateDirUnavailable):
                require_private_dir(repo_root, env={})
            default_private.unlink()

            default_private.mkdir()
            expected_default = default_private.resolve()
            self.assertEqual(resolve_private_dir(repo_root, env={}), expected_default)
            self.assertEqual(require_private_dir(repo_root, env={}), expected_default)
            self.assertTrue(is_private_mode(repo_root, env={}))

            # AC-ASSERT: MCTS_S08_1 empty and whitespace KEV_HARNESS_PRIVATE_DIR force public mode even when .private exists while valid relative and external dirs resolve
            for blank_val in ("", "   ", "\t\n  "):
                blank_env = {PRIVATE_DIR_ENV: blank_val}
                self.assertTrue(is_forced_public_mode(env=blank_env))
                self.assertIsNone(resolve_private_dir(repo_root, env=blank_env, strict=False))
                self.assertFalse(is_private_mode(repo_root, env=blank_env, strict=False))
                with self.assertRaises(ForcedPublicMode):
                    resolve_private_dir(repo_root, env=blank_env, strict=True)
                with self.assertRaises(ForcedPublicMode):
                    require_private_dir(repo_root, env=blank_env)

            in_repo_rel_env = {PRIVATE_DIR_ENV: ".private"}
            self.assertEqual(resolve_private_dir(repo_root, env=in_repo_rel_env), expected_default)

            sibling_rel_env = {PRIVATE_DIR_ENV: "  ../sibling_private  "}
            self.assertEqual(
                require_private_dir(repo_root, env=sibling_rel_env),
                sibling_private.resolve(),
            )

            external_abs_env = {PRIVATE_DIR_ENV: str(external_private)}
            self.assertEqual(
                require_private_dir(repo_root, env=external_abs_env),
                external_private.resolve(),
            )

            missing_ext_env = {PRIVATE_DIR_ENV: str(sandbox / "missing_ext_dir")}
            self.assertIsNone(resolve_private_dir(repo_root, env=missing_ext_env, strict=False))
            with self.assertRaises(PrivateDirUnavailable):
                require_private_dir(repo_root, env=missing_ext_env)

    def test_MCTS_S08_2_rejects_repo_root_and_public_subdirs_or_symlinks(self) -> None:
        _record_source(
            self,
            "MCTS_S08_2",
            "temp repo with docs/src subdirs and symlinks verifying UnsafePrivatePath fail-closed boundary",
        )
        with tempfile.TemporaryDirectory() as tmp_dir:
            sandbox = Path(tmp_dir)
            repo_root = sandbox / "repo"
            docs_dir = repo_root / "docs"
            src_dir = repo_root / "src"
            docs_dir.mkdir(parents=True)
            src_dir.mkdir(parents=True)
            external_real = sandbox / "external_real"
            external_real.mkdir()

            ext_link_to_docs = sandbox / "link_to_docs"
            os.symlink(str(docs_dir), str(ext_link_to_docs))
            ext_link_to_external = sandbox / "link_to_external"
            os.symlink(str(external_real), str(ext_link_to_external))

            forbidden_env_values: List[str] = [
                ".",
                str(repo_root),
                "docs",
                "docs/..",
                "docs/nested",
                "src",
                "uncreated_public_subdir",
                str(docs_dir),
                str(ext_link_to_docs),
                str(ext_link_to_external),
            ]
            # AC-ASSERT: MCTS_S08_2 pointing private root to repo_root, public subdirs, or symlinks fails closed with UnsafePrivatePath
            for bad_dir in forbidden_env_values:
                bad_env = {PRIVATE_DIR_ENV: bad_dir}
                with self.assertRaises(UnsafePrivatePath):
                    resolve_private_dir(repo_root, env=bad_env, strict=False)
                with self.assertRaises(UnsafePrivatePath):
                    require_private_dir(repo_root, env=bad_env)

            private_symlink = repo_root / DEFAULT_PRIVATE_DIR_NAME
            os.symlink(str(docs_dir), str(private_symlink))
            with self.assertRaises(UnsafePrivatePath):
                resolve_private_dir(repo_root, env={}, strict=False)
            with self.assertRaises(UnsafePrivatePath):
                require_private_dir(repo_root, env={})
            with self.assertRaises(UnsafePrivatePath):
                resolve_private_dir(repo_root, env={PRIVATE_DIR_ENV: ".private"}, strict=False)
            private_symlink.unlink()

            os.symlink(str(external_real), str(private_symlink))
            with self.assertRaises(UnsafePrivatePath):
                resolve_private_dir(repo_root, env={}, strict=False)
            with self.assertRaises(UnsafePrivatePath):
                require_private_dir(repo_root, env={})

    def test_MCTS_S08_3_rejects_traversal_tilde_absolute_and_escaping_symlinks(self) -> None:
        _record_source(
            self,
            "MCTS_S08_3",
            "invalid tree_id tokens, traversal/tilde/absolute rel_paths, and escaping symlinks inside private dir",
        )
        with tempfile.TemporaryDirectory() as tmp_dir:
            sandbox = Path(tmp_dir)
            private_root = sandbox / "private_store"
            private_root.mkdir()
            outside_dir = sandbox / "outside_zone"
            outside_dir.mkdir()

            self.assertEqual(validate_tree_id("tree-001"), "tree-001")
            self.assertEqual(validate_tree_id("Tree_Alpha_9"), "Tree_Alpha_9")
            self.assertEqual(validate_tree_id("A" * 128), "A" * 128)

            invalid_tree_ids: List[str] = [
                "",
                "   ",
                ".",
                "..",
                ".hidden",
                "-leading",
                "_leading",
                "../escape",
                "tree/child",
                "tree\\child",
                "~tree",
                " tree-001",
                "tree-001 ",
                "tree-001\n",
                "tree.json",
                "A" * 129,
            ]
            # AC-ASSERT: MCTS_S08_3 unsafe tree_ids, relative paths with traversal/tilde/absolute prefixes, and escaping symlinks raise UnsafePrivatePath
            for bad_id in invalid_tree_ids:
                with self.assertRaises(UnsafePrivatePath):
                    validate_tree_id(bad_id)

            self.assertEqual(
                validate_relative_private_path("runs/batch1/trajectory-tree-001.json"),
                Path("runs/batch1/trajectory-tree-001.json"),
            )

            abs_probe = str((outside_dir / "abs_target.json").resolve())
            invalid_rel_paths: List[object] = [
                "",
                "   ",
                Path(""),
                "~",
                "~/trajectory.json",
                "/opt/trajectory.json",
                abs_probe,
                "..",
                "../outside.json",
                "..\\outside.json",
                "runs/../../outside.json",
                "./trajectory.json",
                ".hidden.json",
                "runs/.git/config",
                "runs//trajectory.json",
                "runs/",
                "D:trajectory.json",
                " trajectory.json",
                "trajectory.json\n",
            ]
            for bad_rel in invalid_rel_paths:
                with self.assertRaises(UnsafePrivatePath):
                    validate_relative_private_path(bad_rel)  # type: ignore[arg-type]

            escape_subdir = private_root / "escape_dir"
            os.symlink(str(outside_dir), str(escape_subdir))
            with self.assertRaises(UnsafePrivatePath):
                resolve_private_file_path(private_root, "escape_dir/trajectory.json")
            with self.assertRaises(UnsafePrivatePath):
                atomic_write_private_json(
                    private_root,
                    "escape_dir/trajectory.json",
                    {"probe": 1},
                )

            escape_leaf = private_root / "hijack.json"
            os.symlink(str(outside_dir / "stolen.json"), str(escape_leaf))
            with self.assertRaises(UnsafePrivatePath):
                resolve_private_file_path(private_root, "hijack.json")
            with self.assertRaises(UnsafePrivatePath):
                atomic_write_private_json(
                    private_root,
                    "hijack.json",
                    {"probe": 1},
                )
            self.assertEqual(list(outside_dir.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
