from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
import unittest
from pathlib import Path
from typing import Dict, List, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
ROOT_SCHEMAS_DIR = REPO_ROOT / "schemas"
PACKAGED_SCHEMAS_DIR = SRC_DIR / "mcts_engine" / "schemas"
TESTS_DIR = Path(__file__).resolve().parent

if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

import helpers
from mcts_engine import schema_check


def _record_source(test_case: unittest.TestCase, case_id: str, detail: str) -> None:
    run_dir = os.environ.get("AC_RUN_DIR")
    if not run_dir:
        return
    tid = "::".join(test_case.id().rsplit(".", 1))
    row = {"case": case_id, "test": tid, "mode": "fake", "detail": detail}
    with (Path(run_dir) / "data-sources.jsonl").open("a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(row, ensure_ascii=False) + "\n")


def compare_schema_directories(
    packaged_dir: Path,
    root_dir: Path,
    required_names: Sequence[str] = schema_check.ALL_PACKAGED_SCHEMAS,
) -> Tuple[List[str], Dict[str, str]]:
    """Verify packaged and root schema directories contain identical non-symlink .schema.json files."""
    issues: List[str] = []
    digests: Dict[str, str] = {}

    for label, directory in (("packaged", packaged_dir), ("root", root_dir)):
        if directory.is_symlink():
            issues.append(f"{label} schema directory must not be a symlink: {directory.name}")
        elif not directory.is_dir():
            issues.append(f"{label} schema directory does not exist: {directory.name}")

    if issues:
        return issues, digests

    expected_filenames = {f"{name}.schema.json" for name in required_names}
    side_files: Dict[str, Dict[str, Path]] = {}

    for label, directory in (("packaged", packaged_dir), ("root", root_dir)):
        found: Dict[str, Path] = {}
        for entry in sorted(directory.iterdir(), key=lambda p: p.name):
            if not entry.name.endswith(".schema.json"):
                continue
            if entry.is_symlink():
                issues.append(f"{label} schema file must not be a symlink: {entry.name}")
                continue
            if not entry.is_file():
                issues.append(f"{label} schema entry is not a regular file: {entry.name}")
                continue
            found[entry.name] = entry

        missing = sorted(expected_filenames - set(found.keys()))
        extra = sorted(set(found.keys()) - expected_filenames)
        if missing:
            issues.append(f"{label} schema directory missing files: {', '.join(missing)}")
        if extra:
            issues.append(f"{label} schema directory has unexpected files: {', '.join(extra)}")
        side_files[label] = found

    for filename in sorted(expected_filenames):
        pkg_file = side_files["packaged"].get(filename)
        root_file = side_files["root"].get(filename)
        if pkg_file is None or root_file is None:
            continue
        pkg_bytes = pkg_file.read_bytes()
        root_bytes = root_file.read_bytes()
        pkg_sha = hashlib.sha256(pkg_bytes).hexdigest()
        root_sha = hashlib.sha256(root_bytes).hexdigest()
        if pkg_sha != root_sha or pkg_bytes != root_bytes:
            issues.append(
                f"schema drift detected for {filename}: packaged={pkg_sha} root={root_sha}"
            )
        else:
            digests[filename] = pkg_sha

    return issues, digests


class PackageSchemaDriftTests(unittest.TestCase):
    """Acceptance tests for MCTSP3_S02_1 packaged vs root schema zero drift."""

    def test_MCTSP3_S02_1_packaged_and_root_schemas_zero_drift_and_detects_tampering(self) -> None:
        _record_source(
            self,
            "MCTSP3_S02_1",
            "SHA-256 and byte comparison of src/mcts_engine/schemas vs schemas and .scratch negative drift cases",
        )
        scratch = helpers.make_scratch_dir(prefix="mcts-p3-s02-1-")
        self.addCleanup(helpers.cleanup_scratch_dir, scratch)

        # AC-ASSERT: MCTSP3_S02_1 packaged and root schema directories have identical 5 regular .schema.json files with matching SHA-256 digests and helper detects 1-byte tamper, missing, extra, and symlink drift
        issues, digests = compare_schema_directories(PACKAGED_SCHEMAS_DIR, ROOT_SCHEMAS_DIR)
        self.assertEqual(issues, [], f"unexpected schema drift: {issues}")
        self.assertEqual(
            set(digests.keys()),
            {f"{name}.schema.json" for name in schema_check.ALL_PACKAGED_SCHEMAS},
        )
        self.assertEqual(len(digests), len(schema_check.ALL_PACKAGED_SCHEMAS))

        root_copy = scratch / "root_schemas"
        pkg_copy = scratch / "pkg_schemas"
        shutil.copytree(ROOT_SCHEMAS_DIR, root_copy)
        shutil.copytree(ROOT_SCHEMAS_DIR, pkg_copy)

        clean_issues, clean_digests = compare_schema_directories(pkg_copy, root_copy)
        self.assertEqual(clean_issues, [])
        self.assertEqual(clean_digests, digests)

        tamper_target = pkg_copy / "engine-config.schema.json"
        original_bytes = tamper_target.read_bytes()
        tampered_bytes = original_bytes[:-1] + (b" " if original_bytes[-1:] != b" " else b"\n")
        tamper_target.write_bytes(tampered_bytes)
        tamper_issues, _ = compare_schema_directories(pkg_copy, root_copy)
        self.assertTrue(any("engine-config.schema.json" in msg and "drift" in msg for msg in tamper_issues))
        tamper_target.write_bytes(original_bytes)

        tamper_target.unlink()
        missing_issues, _ = compare_schema_directories(pkg_copy, root_copy)
        self.assertTrue(any("missing files" in msg and "engine-config.schema.json" in msg for msg in missing_issues))

        os.symlink(str(root_copy / "engine-config.schema.json"), str(tamper_target))
        symlink_issues, _ = compare_schema_directories(pkg_copy, root_copy)
        self.assertTrue(any("symlink" in msg and "engine-config.schema.json" in msg for msg in symlink_issues))
        tamper_target.unlink()
        tamper_target.write_bytes(original_bytes)

        extra_file = pkg_copy / "unexpected.schema.json"
        extra_file.write_text("{}\n", encoding="utf-8")
        extra_issues, _ = compare_schema_directories(pkg_copy, root_copy)
        self.assertTrue(any("unexpected files" in msg and "unexpected.schema.json" in msg for msg in extra_issues))


if __name__ == "__main__":
    unittest.main()
