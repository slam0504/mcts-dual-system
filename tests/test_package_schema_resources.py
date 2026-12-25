from __future__ import annotations

import importlib.resources
import json
import os
import shutil
import subprocess
import sys
import unittest
import warnings
from pathlib import Path
from typing import Any, Dict, List

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
SCHEMAS_DIR = REPO_ROOT / "schemas"
FIXTURES_DIR = REPO_ROOT / "fixtures"
TESTS_DIR = Path(__file__).resolve().parent

if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

import helpers
from mcts_engine import schema_check
from mcts_engine.errors import ContractViolation


def _record_source(test_case: unittest.TestCase, case_id: str, detail: str) -> None:
    run_dir = os.environ.get("AC_RUN_DIR")
    if not run_dir:
        return
    tid = "::".join(test_case.id().rsplit(".", 1))
    row = {"case": case_id, "test": tid, "mode": "fake", "detail": detail}
    with (Path(run_dir) / "data-sources.jsonl").open("a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(row, ensure_ascii=False) + "\n")


def _load_positive_fixtures_by_schema() -> List[Dict[str, Any]]:
    manifest = json.loads((FIXTURES_DIR / "manifest.json").read_text(encoding="utf-8"))
    samples: List[Dict[str, Any]] = []
    for entry in manifest["entries"]:
        if entry.get("valid") is True:
            payload = json.loads((FIXTURES_DIR / entry["path"]).read_text(encoding="utf-8"))
            samples.append(
                {
                    "schema": entry["schema"],
                    "path": entry["path"],
                    "doc": payload,
                }
            )
    return samples


def _copy_package_without_repo_schemas(dest_site: Path) -> Path:
    pkg_dst = dest_site / "mcts_engine"
    shutil.copytree(
        SRC_DIR / "mcts_engine",
        pkg_dst,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
    return pkg_dst


def _isolated_python_env(isolated_site: Path) -> Dict[str, str]:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONPATH"] = str(isolated_site)
    return env


class PackageSchemaResourcesTests(unittest.TestCase):
    """Acceptance tests for MCTSP3_S01_1 and MCTSP3_S01_2 packaged schema loading."""

    def test_MCTSP3_S01_1_loads_packaged_schemas_zero_warnings_and_preserves_custom_dir(self) -> None:
        _record_source(
            self,
            "MCTSP3_S01_1",
            "importlib.resources mcts_engine.schemas loading, zero warnings, isolated copy, and custom schema_dir compatibility",
        )
        scratch = helpers.make_scratch_dir(prefix="mcts-p3-s01-1-")
        self.addCleanup(helpers.cleanup_scratch_dir, scratch)

        resources_root = importlib.resources.files("mcts_engine.schemas")
        positive_samples = _load_positive_fixtures_by_schema()
        first_by_schema: Dict[str, Dict[str, Any]] = {}
        for sample in positive_samples:
            first_by_schema.setdefault(sample["schema"], sample["doc"])

        # AC-ASSERT: MCTSP3_S01_1 importlib.resources exposes all 5 packaged schemas, load_schema(schema_dir=None) emits zero deprecation warnings even in isolated copy, and custom schema_dir/default_schema_dir remain compatible
        for schema_name in schema_check.REQUIRED_SCHEMAS:
            res = resources_root.joinpath(f"{schema_name}.schema.json")
            self.assertTrue(res.is_file(), f"missing packaged resource for {schema_name}")
            try:
                res_path = Path(os.fspath(res))
            except TypeError:
                res_path = None
            if res_path is not None:
                self.assertFalse(res_path.is_symlink(), f"packaged schema must not be symlink: {res_path}")

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            for schema_name in schema_check.REQUIRED_SCHEMAS:
                loaded = schema_check.load_schema(schema_name, schema_dir=None)
                self.assertIsInstance(loaded, dict)
                schema_check.assert_valid(first_by_schema[schema_name], schema_name, schema_dir=None)

        dep_warnings = [
            w for w in caught if issubclass(w.category, (DeprecationWarning, PendingDeprecationWarning))
        ]
        self.assertEqual(dep_warnings, [])

        self.assertEqual(schema_check.default_schema_dir().resolve(), SCHEMAS_DIR.resolve())
        self.assertTrue(schema_check.default_schema_dir().is_dir())

        custom_dir = scratch / "custom_schemas"
        custom_dir.mkdir()
        for schema_name in schema_check.REQUIRED_SCHEMAS:
            src_file = SCHEMAS_DIR / f"{schema_name}.schema.json"
            (custom_dir / src_file.name).write_bytes(src_file.read_bytes())

        for schema_name in schema_check.REQUIRED_SCHEMAS:
            custom_loaded = schema_check.load_schema(schema_name, schema_dir=custom_dir)
            self.assertIsInstance(custom_loaded, dict)
            schema_check.assert_valid(first_by_schema[schema_name], schema_name, schema_dir=custom_dir)

        empty_dir = scratch / "empty_schemas"
        empty_dir.mkdir()
        with self.assertRaises(ContractViolation):
            schema_check.load_schema("engine-config", schema_dir=empty_dir)

        isolated_site = scratch / "isolated_site"
        isolated_site.mkdir()
        _copy_package_without_repo_schemas(isolated_site)
        self.assertFalse((isolated_site / "schemas").exists())
        self.assertFalse((scratch / "schemas").exists())

        outside_cwd = scratch / "outside_cwd"
        outside_cwd.mkdir()
        probe_script = (
            "from __future__ import annotations\n"
            "import sys\n"
            "from pathlib import Path\n"
            "import mcts_engine\n"
            "from mcts_engine import schema_check\n"
            "site = Path(sys.argv[1]).resolve()\n"
            "pkg_file = Path(mcts_engine.__file__).resolve()\n"
            "assert site in pkg_file.parents, pkg_file\n"
            "assert not schema_check.default_schema_dir().exists()\n"
            "for name in schema_check.REQUIRED_SCHEMAS:\n"
            "    loaded = schema_check.load_schema(name)\n"
            "    assert isinstance(loaded, dict)\n"
        )
        proc = subprocess.run(
            [sys.executable, "-c", probe_script, str(isolated_site)],
            cwd=str(outside_cwd),
            env=_isolated_python_env(isolated_site),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(
            proc.returncode,
            0,
            f"isolated load failed: stdout={proc.stdout!r}, stderr={proc.stderr!r}",
        )

    def test_MCTSP3_S01_2_loads_and_validates_in_external_cwd_subprocess(self) -> None:
        _record_source(
            self,
            "MCTSP3_S01_2",
            "external .scratch cwd subprocess with isolated PYTHONPATH loads and validates all 5 schemas",
        )
        isolated_site = helpers.make_scratch_dir(prefix="mcts-p3-s01-2-site-")
        self.addCleanup(helpers.cleanup_scratch_dir, isolated_site)
        outside_cwd = helpers.make_scratch_dir(prefix="mcts-p3-s01-2-cwd-")
        self.addCleanup(helpers.cleanup_scratch_dir, outside_cwd)

        _copy_package_without_repo_schemas(isolated_site)
        self.assertFalse((isolated_site / "schemas").exists())
        self.assertFalse((isolated_site.parent / "schemas").exists())

        positive_samples = _load_positive_fixtures_by_schema()
        samples_path = outside_cwd / "positive_fixtures.json"
        samples_path.write_text(json.dumps(positive_samples, ensure_ascii=False), encoding="utf-8")

        runner_path = outside_cwd / "verify_external_cwd.py"
        runner_code = (
            "from __future__ import annotations\n"
            "import json\n"
            "import sys\n"
            "from pathlib import Path\n"
            "import mcts_engine\n"
            "from mcts_engine import schema_check\n"
            "site_root = Path(sys.argv[1]).resolve()\n"
            "fixtures_file = Path(sys.argv[2]).resolve()\n"
            "pkg_path = Path(mcts_engine.__file__).resolve()\n"
            "if site_root not in pkg_path.parents:\n"
            "    raise AssertionError(f'unexpected import path: {pkg_path}')\n"
            "if schema_check.default_schema_dir().exists():\n"
            "    raise AssertionError('isolated layout must not contain repo schemas dir')\n"
            "for name in schema_check.REQUIRED_SCHEMAS:\n"
            "    loaded = schema_check.load_schema(name)\n"
            "    if not isinstance(loaded, dict):\n"
            "        raise AssertionError(f'failed to load schema {name}')\n"
            "samples = json.loads(fixtures_file.read_text(encoding='utf-8'))\n"
            "seen = set()\n"
            "for entry in samples:\n"
            "    schema_check.assert_valid(entry['doc'], entry['schema'])\n"
            "    seen.add(entry['schema'])\n"
            "if seen != set(schema_check.REQUIRED_SCHEMAS):\n"
            "    raise AssertionError(f'missing schemas in validation: {seen}')\n"
        )
        runner_path.write_text(runner_code, encoding="utf-8")

        # AC-ASSERT: MCTSP3_S01_2 external-cwd subprocess with isolated PYTHONPATH loads all 5 packaged schemas and validates positive fixtures with exit code 0
        proc = subprocess.run(
            [sys.executable, str(runner_path), str(isolated_site), str(samples_path)],
            cwd=str(outside_cwd),
            env=_isolated_python_env(isolated_site),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(
            proc.returncode,
            0,
            f"external cwd subprocess failed: stdout={proc.stdout!r}, stderr={proc.stderr!r}",
        )


if __name__ == "__main__":
    unittest.main()
