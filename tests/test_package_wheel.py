from __future__ import annotations

import configparser
import hashlib
import json
import os
import shutil
import subprocess
import sys
import unittest
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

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


def _record_source(test_case: unittest.TestCase, case_id: str, detail: str) -> None:
    run_dir = os.environ.get("AC_RUN_DIR")
    if not run_dir:
        return
    tid = "::".join(test_case.id().rsplit(".", 1))
    row = {"case": case_id, "test": tid, "mode": "fake", "detail": detail}
    with (Path(run_dir) / "data-sources.jsonl").open("a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(row, ensure_ascii=False) + "\n")


def _strip_toml_comment(line: str) -> str:
    in_single = False
    in_double = False
    escaped = False
    for idx, ch in enumerate(line):
        if escaped:
            escaped = False
            continue
        if in_double:
            if ch == "\\":
                escaped = True
            elif ch == '"':
                in_double = False
        elif in_single:
            if ch == "'":
                in_single = False
        else:
            if ch == '"':
                in_double = True
            elif ch == "'":
                in_single = True
            elif ch == "#":
                return line[:idx]
    return line


def _split_toml_key_parts(raw_key: str) -> List[str]:
    parts: List[str] = []
    idx = 0
    length = len(raw_key)
    while idx < length:
        while idx < length and raw_key[idx] in " \t":
            idx += 1
        if idx >= length:
            break
        ch = raw_key[idx]
        if ch in ('"', "'"):
            quote = ch
            idx += 1
            buf: List[str] = []
            escaped = False
            closed = False
            while idx < length:
                cur = raw_key[idx]
                if quote == '"' and escaped:
                    buf.append(cur)
                    escaped = False
                elif quote == '"' and cur == "\\":
                    escaped = True
                elif cur == quote:
                    idx += 1
                    closed = True
                    break
                else:
                    buf.append(cur)
                idx += 1
            if not closed:
                raise ValueError(f"unterminated quoted key: {raw_key!r}")
            parts.append("".join(buf))
        else:
            start = idx
            while idx < length and raw_key[idx] not in ". \t":
                if not (raw_key[idx].isalnum() or raw_key[idx] in "_-"):
                    raise ValueError(f"invalid bare key character in {raw_key!r}")
                idx += 1
            part = raw_key[start:idx]
            if not part:
                raise ValueError(f"empty key segment in {raw_key!r}")
            parts.append(part)
        while idx < length and raw_key[idx] in " \t":
            idx += 1
        if idx < length:
            if raw_key[idx] != ".":
                raise ValueError(f"expected '.' in dotted key: {raw_key!r}")
            idx += 1
            if idx >= length:
                raise ValueError(f"trailing '.' in key: {raw_key!r}")
    if not parts:
        raise ValueError("empty TOML key")
    return parts


def _parse_toml_string(raw: str, idx: int) -> Tuple[str, int]:
    quote = raw[idx]
    idx += 1
    out: List[str] = []
    escaped = False
    while idx < len(raw):
        ch = raw[idx]
        if quote == '"' and escaped:
            esc_map = {"n": "\n", "t": "\t", "r": "\r", '"': '"', "\\": "\\"}
            out.append(esc_map.get(ch, ch))
            escaped = False
        elif quote == '"' and ch == "\\":
            escaped = True
        elif ch == quote:
            return "".join(out), idx + 1
        else:
            out.append(ch)
        idx += 1
    raise ValueError("unterminated TOML string literal")


def _parse_toml_value(raw: str, idx: int = 0) -> Tuple[Any, int]:
    length = len(raw)
    while idx < length and raw[idx] in " \t\r\n":
        idx += 1
    if idx >= length:
        raise ValueError("missing TOML value")
    ch = raw[idx]
    if ch in ('"', "'"):
        return _parse_toml_string(raw, idx)
    if ch == "[":
        idx += 1
        items: List[Any] = []
        while True:
            while idx < length and raw[idx] in " \t\r\n":
                idx += 1
            if idx >= length:
                raise ValueError("unterminated TOML array")
            if raw[idx] == "]":
                return items, idx + 1
            val, idx = _parse_toml_value(raw, idx)
            items.append(val)
            while idx < length and raw[idx] in " \t\r\n":
                idx += 1
            if idx >= length:
                raise ValueError("unterminated TOML array")
            if raw[idx] == ",":
                idx += 1
                continue
            if raw[idx] == "]":
                return items, idx + 1
            raise ValueError(f"expected ',' or ']' in TOML array at {raw[idx:]!r}")
    start = idx
    while idx < length and raw[idx] not in " \t\r\n,]":
        idx += 1
    atom = raw[start:idx]
    if atom == "true":
        return True, idx
    if atom == "false":
        return False, idx
    try:
        return int(atom), idx
    except ValueError:
        pass
    try:
        return float(atom), idx
    except ValueError:
        pass
    raise ValueError(f"unsupported TOML value: {atom!r}")


def _bracket_balance(text: str) -> int:
    depth = 0
    in_single = False
    in_double = False
    escaped = False
    for ch in text:
        if escaped:
            escaped = False
            continue
        if in_double:
            if ch == "\\":
                escaped = True
            elif ch == '"':
                in_double = False
        elif in_single:
            if ch == "'":
                in_single = False
        else:
            if ch == '"':
                in_double = True
            elif ch == "'":
                in_single = True
            elif ch == "[":
                depth += 1
            elif ch == "]":
                depth -= 1
    return depth


def parse_toml_sections(toml_text: str) -> Dict[str, Dict[str, Any]]:
    """Parse standard TOML table sections and key/value pairs using Python 3.9+ stdlib only."""
    sections: Dict[str, Dict[str, Any]] = {}
    current_section = ""
    lines = toml_text.splitlines()
    idx = 0
    while idx < len(lines):
        cleaned = _strip_toml_comment(lines[idx]).strip()
        idx += 1
        if not cleaned:
            continue
        if cleaned.startswith("[") and cleaned.endswith("]") and not cleaned.startswith("[["):
            section_name = ".".join(_split_toml_key_parts(cleaned[1:-1].strip()))
            if section_name in sections:
                raise ValueError(f"duplicate TOML section: [{section_name}]")
            sections[section_name] = {}
            current_section = section_name
            continue
        eq_pos = -1
        in_single = False
        in_double = False
        escaped = False
        for pos, ch in enumerate(cleaned):
            if escaped:
                escaped = False
                continue
            if in_double:
                if ch == "\\":
                    escaped = True
                elif ch == '"':
                    in_double = False
            elif in_single:
                if ch == "'":
                    in_single = False
            else:
                if ch == '"':
                    in_double = True
                elif ch == "'":
                    in_single = True
                elif ch == "=":
                    eq_pos = pos
                    break
        if eq_pos < 0:
            raise ValueError(f"invalid TOML line: {cleaned!r}")
        raw_key = cleaned[:eq_pos].strip()
        raw_val_parts = [cleaned[eq_pos + 1 :].strip()]
        while _bracket_balance(" ".join(raw_val_parts)) > 0:
            if idx >= len(lines):
                raise ValueError(f"unclosed multiline TOML array for key {raw_key!r}")
            next_cleaned = _strip_toml_comment(lines[idx]).strip()
            idx += 1
            if next_cleaned:
                raw_val_parts.append(next_cleaned)
        raw_val = " ".join(raw_val_parts)
        parsed_val, end_idx = _parse_toml_value(raw_val, 0)
        if raw_val[end_idx:].strip():
            raise ValueError(f"unexpected trailing characters in TOML value: {raw_val!r}")
        key_parts = _split_toml_key_parts(raw_key)
        if len(key_parts) == 1:
            target = sections.setdefault(current_section, {})
            key_name = key_parts[0]
        else:
            prefix = ".".join(([current_section] if current_section else []) + key_parts[:-1])
            target = sections.setdefault(prefix, {})
            key_name = key_parts[-1]
        if key_name in target:
            raise ValueError(f"duplicate TOML key {key_name!r} in section [{current_section}]")
        target[key_name] = parsed_val
    return sections


def _parse_setup_cfg_list(raw_value: str) -> List[str]:
    items: List[str] = []
    for line in raw_value.splitlines():
        for part in line.split(","):
            cleaned = part.strip()
            if cleaned:
                items.append(cleaned)
    return items


def _parse_setup_cfg_package_dir(raw_value: str) -> Dict[str, str]:
    mapping: Dict[str, str] = {}
    for line in raw_value.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if "=" not in stripped:
            raise ValueError(f"invalid package_dir line in setup.cfg: {line!r}")
        left, right = stripped.split("=", 1)
        mapping[left.strip()] = right.strip()
    return mapping


def check_packaging_metadata_sync(pyproject_text: str, setup_cfg_text: str) -> List[str]:
    """Validate pyproject.toml and setup.cfg packaging metadata alignment with zero drift."""
    issues: List[str] = []
    try:
        pyproject = parse_toml_sections(pyproject_text)
    except ValueError as exc:
        return [f"invalid pyproject.toml: {exc}"]

    cfg = configparser.ConfigParser(interpolation=None)
    try:
        cfg.read_string(setup_cfg_text)
    except configparser.Error as exc:
        return [f"invalid setup.cfg: {exc}"]

    project = pyproject.get("project")
    if not isinstance(project, dict):
        issues.append("pyproject.toml missing [project] section")
        return issues

    if not cfg.has_section("metadata") or not cfg.has_section("options"):
        issues.append("setup.cfg missing [metadata] or [options] section")
        return issues

    py_name = project.get("name")
    cfg_name = cfg.get("metadata", "name", fallback=None)
    if py_name != "mcts-engine" or cfg_name != "mcts-engine":
        issues.append(f"package name drift: pyproject={py_name!r} setup.cfg={cfg_name!r}")

    py_version = project.get("version")
    cfg_version = cfg.get("metadata", "version", fallback=None)
    if py_version != "0.1.0" or cfg_version != "0.1.0":
        issues.append(f"version drift: pyproject={py_version!r} setup.cfg={cfg_version!r}")

    py_desc = project.get("description")
    cfg_desc = cfg.get("metadata", "description", fallback=None)
    if not isinstance(py_desc, str) or not py_desc.strip() or py_desc != cfg_desc:
        issues.append(f"description drift: pyproject={py_desc!r} setup.cfg={cfg_desc!r}")

    py_req = project.get("requires-python")
    cfg_req = cfg.get("options", "python_requires", fallback=None)
    if py_req != ">=3.9" or cfg_req != ">=3.9":
        issues.append(f"requires-python drift: pyproject={py_req!r} setup.cfg={cfg_req!r}")

    py_deps = project.get("dependencies")
    cfg_deps_raw = cfg.get("options", "install_requires", fallback=None)
    cfg_deps = _parse_setup_cfg_list(cfg_deps_raw) if cfg_deps_raw is not None else None
    if py_deps != [] or cfg_deps != []:
        issues.append(f"dependencies drift: pyproject={py_deps!r} setup.cfg={cfg_deps!r}")

    py_find = pyproject.get("tool.setuptools.packages.find", {})
    py_where = py_find.get("where")
    cfg_packages = cfg.get("options", "packages", fallback="").strip()
    cfg_pkg_dir_raw = cfg.get("options", "package_dir", fallback="")
    try:
        cfg_pkg_dir = _parse_setup_cfg_package_dir(cfg_pkg_dir_raw)
    except ValueError as exc:
        issues.append(str(exc))
        cfg_pkg_dir = {}
    cfg_find_where = cfg.get("options.packages.find", "where", fallback="").strip()
    if py_where != ["src"] or cfg_packages != "find:" or cfg_pkg_dir != {"": "src"} or cfg_find_where != "src":
        issues.append(
            "src discovery drift: "
            f"pyproject_where={py_where!r} cfg_packages={cfg_packages!r} "
            f"cfg_package_dir={cfg_pkg_dir!r} cfg_find_where={cfg_find_where!r}"
        )

    py_pkg_data = pyproject.get("tool.setuptools.package-data", {})
    py_schemas_data = py_pkg_data.get("mcts_engine.schemas")
    if not cfg.has_section("options.package_data"):
        cfg_schemas_data: Optional[List[str]] = None
    else:
        cfg_raw_schemas = cfg.get("options.package_data", "mcts_engine.schemas", fallback=None)
        cfg_schemas_data = _parse_setup_cfg_list(cfg_raw_schemas) if cfg_raw_schemas is not None else None
    if py_schemas_data != ["*.json"] or cfg_schemas_data != ["*.json"]:
        issues.append(
            "package_data mcts_engine.schemas drift: "
            f"pyproject={py_schemas_data!r} setup.cfg={cfg_schemas_data!r}"
        )

    return issues


def check_packaging_files(pyproject_path: Path, setup_cfg_path: Path) -> List[str]:
    """Check existence, non-symlink status, and metadata zero drift for packaging files."""
    issues: List[str] = []
    for label, path in (("pyproject.toml", pyproject_path), ("setup.cfg", setup_cfg_path)):
        if path.is_symlink():
            issues.append(f"{label} must not be a symlink")
        elif not path.is_file():
            issues.append(f"{label} is missing")
    if issues:
        return issues
    return check_packaging_metadata_sync(
        pyproject_path.read_text(encoding="utf-8"),
        setup_cfg_path.read_text(encoding="utf-8"),
    )


def _load_positive_fixtures() -> List[Dict[str, Any]]:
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


class PackageWheelTests(unittest.TestCase):
    """Acceptance tests for MCTSP3_S04_1 and MCTSP3_S04_2 packaging sync and wheel build."""

    def test_MCTSP3_S04_1_setup_cfg_and_pyproject_metadata_zero_drift(self) -> None:
        _record_source(
            self,
            "MCTSP3_S04_1",
            "pyproject.toml and setup.cfg metadata zero-drift verification and negative drift probes in .scratch",
        )
        pyproject_path = REPO_ROOT / "pyproject.toml"
        setup_cfg_path = REPO_ROOT / "setup.cfg"

        # AC-ASSERT: MCTSP3_S04_1 setup.cfg and pyproject.toml both exist as non-symlinks with identical metadata, empty dependencies, src package discovery, and mcts_engine.schemas package-data rules, and drift probes fail
        issues = check_packaging_files(pyproject_path, setup_cfg_path)
        self.assertEqual(issues, [], f"packaging metadata drift detected: {issues}")

        pyproject_text = pyproject_path.read_text(encoding="utf-8")
        setup_cfg_text = setup_cfg_path.read_text(encoding="utf-8")

        scratch = helpers.make_scratch_dir(prefix="mcts-p3-s04-1-")
        self.addCleanup(helpers.cleanup_scratch_dir, scratch)

        drifted_version_dir = scratch / "drift_version"
        drifted_version_dir.mkdir()
        (drifted_version_dir / "pyproject.toml").write_text(pyproject_text, encoding="utf-8")
        (drifted_version_dir / "setup.cfg").write_text(
            setup_cfg_text.replace("version = 0.1.0", "version = 0.2.0", 1),
            encoding="utf-8",
        )
        version_issues = check_packaging_files(
            drifted_version_dir / "pyproject.toml",
            drifted_version_dir / "setup.cfg",
        )
        self.assertTrue(any("version drift" in msg for msg in version_issues), version_issues)

        drifted_deps_dir = scratch / "drift_deps"
        drifted_deps_dir.mkdir()
        (drifted_deps_dir / "pyproject.toml").write_text(
            pyproject_text.replace("dependencies = []", 'dependencies = ["requests"]', 1),
            encoding="utf-8",
        )
        (drifted_deps_dir / "setup.cfg").write_text(setup_cfg_text, encoding="utf-8")
        deps_issues = check_packaging_files(
            drifted_deps_dir / "pyproject.toml",
            drifted_deps_dir / "setup.cfg",
        )
        self.assertTrue(any("dependencies drift" in msg for msg in deps_issues), deps_issues)

        drifted_schema_dir = scratch / "drift_schema_data"
        drifted_schema_dir.mkdir()
        (drifted_schema_dir / "pyproject.toml").write_text(pyproject_text, encoding="utf-8")
        (drifted_schema_dir / "setup.cfg").write_text(
            setup_cfg_text.replace("mcts_engine.schemas = *.json", "mcts_engine.other = *.json", 1),
            encoding="utf-8",
        )
        schema_data_issues = check_packaging_files(
            drifted_schema_dir / "pyproject.toml",
            drifted_schema_dir / "setup.cfg",
        )
        self.assertTrue(
            any("mcts_engine.schemas" in msg for msg in schema_data_issues),
            schema_data_issues,
        )

    def test_MCTSP3_S04_2_offline_build_wheel_contains_schemas_and_loads_externally(self) -> None:
        _record_source(
            self,
            "MCTSP3_S04_2",
            "offline setuptools.build_meta.build_wheel in .scratch, wheel SHA-256 verification, and external unpacked import",
        )
        scratch = helpers.make_scratch_dir(prefix="mcts-p3-s04-2-")
        self.addCleanup(helpers.cleanup_scratch_dir, scratch)

        build_src = scratch / "build_src"
        build_src.mkdir()
        wheel_dir = scratch / "wheels"
        wheel_dir.mkdir()
        unpacked_wheel = scratch / "unpacked_wheel"
        unpacked_wheel.mkdir()
        outside_cwd = scratch / "outside_cwd"
        outside_cwd.mkdir()

        shutil.copy2(REPO_ROOT / "pyproject.toml", build_src / "pyproject.toml")
        setup_cfg_src = REPO_ROOT / "setup.cfg"
        if setup_cfg_src.is_file():
            shutil.copy2(setup_cfg_src, build_src / "setup.cfg")
        shutil.copytree(
            SRC_DIR,
            build_src / "src",
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.egg-info"),
        )

        build_script = (
            "from __future__ import annotations\n"
            "import sys\n"
            "from setuptools import build_meta\n"
            "wheel_name = build_meta.build_wheel(sys.argv[1])\n"
            "print(wheel_name)\n"
        )
        build_env = dict(os.environ)
        build_env["PYTHONDONTWRITEBYTECODE"] = "1"
        build_env.pop("PYTHONPATH", None)

        # AC-ASSERT: MCTSP3_S04_2 offline build_wheel builds mcts_engine-0.1.0 wheel with zero Requires-Dist and all 5 exact-SHA schemas, and external unpacked import loads and validates all 5 schemas
        build_proc = subprocess.run(
            [sys.executable, "-c", build_script, str(wheel_dir)],
            cwd=str(build_src),
            env=build_env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(
            build_proc.returncode,
            0,
            f"build_wheel failed: stdout={build_proc.stdout!r}, stderr={build_proc.stderr!r}",
        )

        wheels = sorted(wheel_dir.glob("mcts_engine-0.1.0-*.whl"))
        self.assertEqual(
            len(wheels),
            1,
            f"expected one mcts_engine-0.1.0-*.whl, found {[p.name for p in wheel_dir.iterdir()]}",
        )
        wheel_path = wheels[0]

        with zipfile.ZipFile(wheel_path, "r") as zf:
            names = set(zf.namelist())
            self.assertIn("mcts_engine/schemas/__init__.py", names)
            for schema_name in schema_check.REQUIRED_SCHEMAS:
                member = f"mcts_engine/schemas/{schema_name}.schema.json"
                self.assertIn(member, names, f"missing packaged schema in wheel: {member}")
                wheel_bytes = zf.read(member)
                root_bytes = (SCHEMAS_DIR / f"{schema_name}.schema.json").read_bytes()
                self.assertEqual(
                    hashlib.sha256(wheel_bytes).hexdigest(),
                    hashlib.sha256(root_bytes).hexdigest(),
                    f"SHA-256 mismatch in wheel for {member}",
                )
                self.assertEqual(wheel_bytes, root_bytes)

            metadata_members = [n for n in names if n.endswith(".dist-info/METADATA")]
            self.assertEqual(len(metadata_members), 1, f"unexpected METADATA entries: {metadata_members}")
            metadata_text = zf.read(metadata_members[0]).decode("utf-8")
            requires_dist_lines = [
                line for line in metadata_text.splitlines() if line.lower().startswith("requires-dist:")
            ]
            self.assertEqual(requires_dist_lines, [], f"unexpected Requires-Dist: {requires_dist_lines}")

            zf.extractall(unpacked_wheel)

        self.assertFalse((unpacked_wheel / "schemas").exists())
        self.assertFalse((outside_cwd / "schemas").exists())
        self.assertFalse((scratch / "schemas").exists())

        positive_samples = _load_positive_fixtures()
        samples_path = outside_cwd / "positive_fixtures.json"
        samples_path.write_text(json.dumps(positive_samples, ensure_ascii=False), encoding="utf-8")

        probe_script = (
            "from __future__ import annotations\n"
            "import json\n"
            "import sys\n"
            "import warnings\n"
            "from pathlib import Path\n"
            "import mcts_engine\n"
            "from mcts_engine import schema_check\n"
            "unpacked_root = Path(sys.argv[1]).resolve()\n"
            "fixtures_path = Path(sys.argv[2]).resolve()\n"
            "pkg_file = Path(mcts_engine.__file__).resolve()\n"
            "assert unpacked_root in pkg_file.parents, f'unexpected mcts_engine path: {pkg_file}'\n"
            "assert not schema_check.default_schema_dir().exists(), 'repo schemas dir must not exist'\n"
            "with warnings.catch_warnings(record=True) as caught:\n"
            "    warnings.simplefilter('always')\n"
            "    for name in schema_check.REQUIRED_SCHEMAS:\n"
            "        loaded = schema_check.load_schema(name)\n"
            "        assert isinstance(loaded, dict)\n"
            "dep_warnings = [w for w in caught if issubclass(w.category, (DeprecationWarning, PendingDeprecationWarning))]\n"
            "assert dep_warnings == [], f'unexpected deprecation warnings: {dep_warnings}'\n"
            "samples = json.loads(fixtures_path.read_text(encoding='utf-8'))\n"
            "seen = set()\n"
            "for entry in samples:\n"
            "    schema_check.assert_valid(entry['doc'], entry['schema'])\n"
            "    seen.add(entry['schema'])\n"
            "assert seen == set(schema_check.REQUIRED_SCHEMAS), f'missing schemas: {seen}'\n"
        )
        probe_env = dict(os.environ)
        probe_env["PYTHONDONTWRITEBYTECODE"] = "1"
        probe_env["PYTHONPATH"] = str(unpacked_wheel)

        probe_proc = subprocess.run(
            [sys.executable, "-c", probe_script, str(unpacked_wheel), str(samples_path)],
            cwd=str(outside_cwd),
            env=probe_env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(
            probe_proc.returncode,
            0,
            f"external unpacked wheel load failed: stdout={probe_proc.stdout!r}, stderr={probe_proc.stderr!r}",
        )


if __name__ == "__main__":
    unittest.main()
