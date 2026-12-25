from __future__ import annotations

import json
import os
import sys
import unittest
import unittest.mock
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
TESTS_DIR = Path(__file__).resolve().parent

if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

import helpers
from mcts_engine.errors import (
    ContractViolation,
    ForcedPublicMode,
    PrivateDirUnavailable,
    UnsafePrivatePath,
)
from mcts_engine.overlay import (
    PRIVATE_DIR_ENV,
    atomic_write_private_bytes,
    atomic_write_private_json,
    require_private_dir,
)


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


def _find_tmp_remnants(root: Path) -> List[Path]:
    return sorted(p for p in root.rglob("*") if ".tmp" in p.name)


def _snapshot_tree(root: Path) -> List[Tuple[str, Optional[bytes]]]:
    entries: List[Tuple[str, Optional[bytes]]] = []
    if not root.exists():
        return entries
    for item in sorted(root.rglob("*")):
        rel = item.relative_to(root).as_posix()
        if item.is_symlink():
            entries.append((rel, None))
        elif item.is_file():
            entries.append((rel, item.read_bytes()))
        else:
            entries.append((rel, None))
    return entries


class DistillOverlayWriteTests(unittest.TestCase):
    """Acceptance tests for MCTSP3_S09_1 and MCTSP3_S09_2 overlay atomic byte writes."""

    def test_MCTSP3_S09_1_atomic_write_private_bytes_shares_hooks_fallback_and_cleans_on_error(
        self,
    ) -> None:
        _record_source(
            self,
            "MCTSP3_S09_1",
            "isolated .scratch private dir testing atomic_write_private_bytes, JSON delegation, 4-stage hook order, dir_fd/fallback paths, and error cleanup",
        )
        scratch_root = helpers.make_scratch_dir(prefix="p3_s09_")
        self.addCleanup(helpers.cleanup_scratch_dir, scratch_root)

        private_dir = scratch_root / "private_store"
        private_dir.mkdir()

        jsonl_bytes = (
            '{"id":"row-1","text":"alpha"}\n'
            '{"id":"row-2","text":"beta-\\u4e2d\\u6587"}\n'
        ).encode("utf-8")

        written = atomic_write_private_bytes(
            private_dir,
            "exports/dpo/train.jsonl",
            jsonl_bytes,
        )
        # AC-ASSERT: MCTSP3_S09_1 atomic_write_private_bytes atomically writes UTF-8 JSONL bytes and matches read-back bytes
        self.assertEqual(
            written,
            (private_dir / "exports" / "dpo" / "train.jsonl").resolve(),
        )
        self.assertTrue(written.is_file())
        self.assertEqual(written.read_bytes(), jsonl_bytes)

        ba_payload = bytearray(b'{"split":"expert","idx":1}\n')
        written_ba = atomic_write_private_bytes(
            private_dir,
            "exports/expert/train.jsonl",
            ba_payload,
        )
        self.assertEqual(written_ba.read_bytes(), bytes(ba_payload))

        mv_raw = b'{"split":"expert","idx":2}\n'
        written_mv = atomic_write_private_bytes(
            private_dir,
            "exports/expert/val.jsonl",
            memoryview(mv_raw),
        )
        self.assertEqual(written_mv.read_bytes(), mv_raw)

        written_empty = atomic_write_private_bytes(
            private_dir,
            "exports/empty.jsonl",
            b"",
        )
        self.assertEqual(written_empty.read_bytes(), b"")

        # Verify atomic_write_private_json delegates to atomic_write_private_bytes
        json_hook_events: List[Tuple[str, Path]] = []

        def _make_recorder(events: List[Tuple[str, Path]], label: str) -> Callable[[Path], None]:
            def _hook(root_path: Path) -> None:
                events.append((label, root_path))

            return _hook

        with unittest.mock.patch(
            "mcts_engine.overlay.atomic_write_private_bytes",
            wraps=atomic_write_private_bytes,
        ) as mock_bytes:
            json_written = atomic_write_private_json(
                private_dir,
                "runs/tree-001.json",
                {"tree_id": "tree-001", "score": 0.9},
                before_open_hook=_make_recorder(json_hook_events, "before_open"),
                before_write_hook=_make_recorder(json_hook_events, "before_write"),
                before_replace_hook=_make_recorder(json_hook_events, "before_replace"),
                before_commit_hook=_make_recorder(json_hook_events, "before_commit"),
            )
            # AC-ASSERT: MCTSP3_S09_1 atomic_write_private_json delegates to atomic_write_private_bytes with all four hooks preserved
            self.assertEqual(mock_bytes.call_count, 1)
        self.assertEqual(
            json.loads(json_written.read_text(encoding="utf-8")),
            {"tree_id": "tree-001", "score": 0.9},
        )
        self.assertEqual(
            [item[0] for item in json_hook_events],
            ["before_open", "before_write", "before_replace", "before_commit"],
        )

        # Verify 4-stage hook order and error cleanup on both dir_fd and fallback paths
        sibling_file = private_dir / "exports" / "keep.jsonl"
        sibling_bytes = b'{"keep":true}\n'
        atomic_write_private_bytes(private_dir, "exports/keep.jsonl", sibling_bytes)

        for mode_label, use_fallback in (("dir_fd", False), ("fallback", True)):
            hook_events: List[Tuple[str, Path]] = []
            rel_ok = f"modes/{mode_label}/ok.jsonl"
            payload_ok = f'{{"mode":"{mode_label}"}}\n'.encode("utf-8")

            if use_fallback:
                with unittest.mock.patch(
                    "mcts_engine.overlay._supports_anchored_dir_fd",
                    return_value=False,
                ):
                    ok_path = atomic_write_private_bytes(
                        private_dir,
                        rel_ok,
                        payload_ok,
                        before_open_hook=_make_recorder(hook_events, "before_open"),
                        before_write_hook=_make_recorder(hook_events, "before_write"),
                        before_replace_hook=_make_recorder(hook_events, "before_replace"),
                        before_commit_hook=_make_recorder(hook_events, "before_commit"),
                    )
            else:
                ok_path = atomic_write_private_bytes(
                    private_dir,
                    rel_ok,
                    payload_ok,
                    before_open_hook=_make_recorder(hook_events, "before_open"),
                    before_write_hook=_make_recorder(hook_events, "before_write"),
                    before_replace_hook=_make_recorder(hook_events, "before_replace"),
                    before_commit_hook=_make_recorder(hook_events, "before_commit"),
                )

            # AC-ASSERT: MCTSP3_S09_1 both dir_fd and fallback paths invoke four hooks in strict order and persist exact bytes
            self.assertEqual(
                [item[0] for item in hook_events],
                ["before_open", "before_write", "before_replace", "before_commit"],
            )
            for _, received_root in hook_events:
                self.assertEqual(received_root, Path(private_dir))
            self.assertEqual(ok_path.read_bytes(), payload_ok)

            # Non-overwriting contract when target already exists
            with self.assertRaises(UnsafePrivatePath):
                if use_fallback:
                    with unittest.mock.patch(
                        "mcts_engine.overlay._supports_anchored_dir_fd",
                        return_value=False,
                    ):
                        atomic_write_private_bytes(
                            private_dir,
                            rel_ok,
                            b'{"overwrite":true}\n',
                        )
                else:
                    atomic_write_private_bytes(
                        private_dir,
                        rel_ok,
                        b'{"overwrite":true}\n',
                    )
            self.assertEqual(ok_path.read_bytes(), payload_ok)

            # Hook RuntimeError propagation and zero target/.tmp remnants
            for fail_stage in ("before_open", "before_write", "before_replace", "before_commit"):
                fail_rel = f"modes/{mode_label}/fail-{fail_stage}.jsonl"
                fail_target = private_dir / fail_rel
                boom_msg = f"boom-{mode_label}-{fail_stage}"

                def _boom(_root: Path, msg: str = boom_msg) -> None:
                    raise RuntimeError(msg)

                kwargs: Dict[str, Optional[Callable[[Path], None]]] = {
                    "before_open_hook": _boom if fail_stage == "before_open" else None,
                    "before_write_hook": _boom if fail_stage == "before_write" else None,
                    "before_replace_hook": _boom if fail_stage == "before_replace" else None,
                    "before_commit_hook": _boom if fail_stage == "before_commit" else None,
                }
                with self.assertRaises(RuntimeError) as err_ctx:
                    if use_fallback:
                        with unittest.mock.patch(
                            "mcts_engine.overlay._supports_anchored_dir_fd",
                            return_value=False,
                        ):
                            atomic_write_private_bytes(
                                private_dir,
                                fail_rel,
                                b'{"should_not_exist":true}\n',
                                before_open_hook=kwargs["before_open_hook"],
                                before_write_hook=kwargs["before_write_hook"],
                                before_replace_hook=kwargs["before_replace_hook"],
                                before_commit_hook=kwargs["before_commit_hook"],
                            )
                    else:
                        atomic_write_private_bytes(
                            private_dir,
                            fail_rel,
                            b'{"should_not_exist":true}\n',
                            before_open_hook=kwargs["before_open_hook"],
                            before_write_hook=kwargs["before_write_hook"],
                            before_replace_hook=kwargs["before_replace_hook"],
                            before_commit_hook=kwargs["before_commit_hook"],
                        )
                # AC-ASSERT: MCTSP3_S09_1 failing hook propagates RuntimeError, leaves target uncreated, preserves sibling data, and leaves zero .tmp remnants
                self.assertEqual(str(err_ctx.exception), boom_msg)
                self.assertFalse(os.path.lexists(str(fail_target)))
                self.assertEqual(sibling_file.read_bytes(), sibling_bytes)
                self.assertEqual(_find_tmp_remnants(private_dir), [])

    def test_MCTSP3_S09_2_atomic_write_private_bytes_fails_closed_on_traversal_symlink_and_public_modes(
        self,
    ) -> None:
        _record_source(
            self,
            "MCTSP3_S09_2",
            "isolated .scratch repo and private dir testing non-bytes/non-callable ContractViolation, traversal, symlink targets, forced public mode, and unavailable private dir",
        )
        scratch_root = helpers.make_scratch_dir(prefix="p3_s09_")
        self.addCleanup(helpers.cleanup_scratch_dir, scratch_root)

        repo_root = scratch_root / "repo"
        docs_dir = repo_root / "docs"
        public_sample_dir = repo_root / "public_sample"
        docs_dir.mkdir(parents=True)
        public_sample_dir.mkdir(parents=True)
        (docs_dir / "readme.md").write_text("public doc\n", encoding="utf-8")
        (public_sample_dir / "sample.json").write_text("{}\n", encoding="utf-8")

        private_dir = scratch_root / "private_store"
        private_dir.mkdir()
        outside_dir = scratch_root / "outside_store"
        outside_dir.mkdir()

        docs_before = _snapshot_tree(docs_dir)
        sample_before = _snapshot_tree(public_sample_dir)
        outside_before = _snapshot_tree(outside_dir)

        # AC-ASSERT: MCTSP3_S09_2 non-bytes payloads and non-callable hooks fail closed with ContractViolation
        for bad_data in ("string-payload", {"a": 1}, None, 123):
            with self.assertRaises(ContractViolation):
                atomic_write_private_bytes(
                    private_dir,
                    "exports/invalid.jsonl",
                    bad_data,  # type: ignore[arg-type]
                )

        for hook_kw in (
            "before_open_hook",
            "before_write_hook",
            "before_replace_hook",
            "before_commit_hook",
        ):
            bad_hooks: Dict[str, object] = {hook_kw: "not-callable"}
            with self.assertRaises(ContractViolation):
                atomic_write_private_bytes(
                    private_dir,
                    "exports/invalid-hook.jsonl",
                    b"{}\n",
                    **bad_hooks,  # type: ignore[arg-type]
                )

        abs_target = str((outside_dir / "abs_escape.jsonl").resolve())
        bad_rel_paths = (
            "../escape.jsonl",
            "a/../../escape.jsonl",
            "/etc/escape.jsonl",
            abs_target,
            "~",
            "~/escape.jsonl",
            ".secret.jsonl",
            "exports/.hidden.jsonl",
            "./train.jsonl",
            "",
            "   ",
        )
        # AC-ASSERT: MCTSP3_S09_2 path traversal, absolute, home-prefixed, and hidden paths fail closed with UnsafePrivatePath
        for bad_rel in bad_rel_paths:
            with self.assertRaises(UnsafePrivatePath):
                atomic_write_private_bytes(private_dir, bad_rel, b"{}\n")

        # Symlink as private_root itself
        symlink_private_root = scratch_root / "symlink_private_root"
        os.symlink(str(outside_dir), str(symlink_private_root))
        with self.assertRaises(UnsafePrivatePath):
            atomic_write_private_bytes(symlink_private_root, "exports/train.jsonl", b"{}\n")

        # Intermediate subdirectory symlink escaping to outside_dir
        link_subdir = private_dir / "link_sub"
        os.symlink(str(outside_dir), str(link_subdir))

        # Target leaf symlink (both pointing outside and dangling)
        link_leaf = private_dir / "link_leaf.jsonl"
        os.symlink(str(outside_dir / "hijacked.jsonl"), str(link_leaf))
        dangling_leaf = private_dir / "dangling_leaf.jsonl"
        os.symlink(str(outside_dir / "dangling.jsonl"), str(dangling_leaf))

        # AC-ASSERT: MCTSP3_S09_2 symlink private_root, intermediate symlink subdir, and symlink leaf targets fail closed in both dir_fd and fallback modes with zero outside/public writes
        for use_fallback in (False, True):
            if use_fallback:
                with unittest.mock.patch(
                    "mcts_engine.overlay._supports_anchored_dir_fd",
                    return_value=False,
                ):
                    with self.assertRaises(UnsafePrivatePath):
                        atomic_write_private_bytes(
                            symlink_private_root, "exports/train.jsonl", b"{}\n"
                        )
                    with self.assertRaises(UnsafePrivatePath):
                        atomic_write_private_bytes(
                            private_dir, "link_sub/train.jsonl", b"{}\n"
                        )
                    with self.assertRaises(UnsafePrivatePath):
                        atomic_write_private_bytes(
                            private_dir, "link_leaf.jsonl", b"{}\n"
                        )
                    with self.assertRaises(UnsafePrivatePath):
                        atomic_write_private_bytes(
                            private_dir, "dangling_leaf.jsonl", b"{}\n"
                        )
            else:
                with self.assertRaises(UnsafePrivatePath):
                    atomic_write_private_bytes(
                        private_dir, "link_sub/train.jsonl", b"{}\n"
                    )
                with self.assertRaises(UnsafePrivatePath):
                    atomic_write_private_bytes(
                        private_dir, "link_leaf.jsonl", b"{}\n"
                    )
                with self.assertRaises(UnsafePrivatePath):
                    atomic_write_private_bytes(
                        private_dir, "dangling_leaf.jsonl", b"{}\n"
                    )

        # Forced public mode & unavailable private dir via require_private_dir
        # AC-ASSERT: MCTSP3_S09_2 require_private_dir raises ForcedPublicMode on empty/whitespace env and PrivateDirUnavailable when private dir is missing with zero writes
        for blank_env_val in ("", "   ", "\t"):
            with self.assertRaises(ForcedPublicMode):
                require_private_dir(repo_root, env={PRIVATE_DIR_ENV: blank_env_val})

        with self.assertRaises(PrivateDirUnavailable):
            require_private_dir(repo_root, env={})

        missing_private = scratch_root / "missing_private_dir"
        with self.assertRaises(PrivateDirUnavailable):
            require_private_dir(repo_root, env={PRIVATE_DIR_ENV: str(missing_private)})
        with self.assertRaises(PrivateDirUnavailable):
            atomic_write_private_bytes(missing_private, "exports/train.jsonl", b"{}\n")

        self.assertEqual(_snapshot_tree(docs_dir), docs_before)
        self.assertEqual(_snapshot_tree(public_sample_dir), sample_before)
        self.assertEqual(_snapshot_tree(outside_dir), outside_before)
        self.assertEqual(_find_tmp_remnants(private_dir), [])

    def test_in_memory_validation_guards_without_disk_writes(self) -> None:
        in_memory_root = Path("in-memory-nonexistent-private-root")
        for bad_data in ("text", [1, 2], {"k": "v"}, None):
            with self.assertRaises(ContractViolation):
                atomic_write_private_bytes(
                    in_memory_root,
                    "exports/sample.jsonl",
                    bad_data,  # type: ignore[arg-type]
                )
        for bad_hook_key in (
            "before_open_hook",
            "before_write_hook",
            "before_replace_hook",
            "before_commit_hook",
        ):
            hook_args: Dict[str, object] = {bad_hook_key: 42}
            with self.assertRaises(ContractViolation):
                atomic_write_private_bytes(
                    in_memory_root,
                    "exports/sample.jsonl",
                    b"{}\n",
                    **hook_args,  # type: ignore[arg-type]
                )
        for bad_rel in ("../escape.jsonl", "a/../../escape.jsonl", "/abs.jsonl", "~", ".hidden.jsonl"):
            with self.assertRaises(UnsafePrivatePath):
                atomic_write_private_bytes(in_memory_root, bad_rel, b"{}\n")


if __name__ == "__main__":
    unittest.main()
