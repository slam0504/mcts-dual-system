from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT_PATH = REPO_ROOT / "scripts" / "run_dual_python.sh"
ACTIVE_GUARD_VAR = "MCTS_DUAL_PYTHON_ACTIVE"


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


def _build_isolated_env(
    extra_env: Optional[Dict[str, Optional[str]]] = None,
) -> Dict[str, str]:
    env = dict(os.environ)
    env.pop(ACTIVE_GUARD_VAR, None)
    if extra_env:
        for key, value in extra_env.items():
            if value is None:
                env.pop(key, None)
            else:
                env[key] = value
    return env


def _write_fake_python(
    target_path: Path,
    role_label: str,
    version_tuple: Tuple[int, int, int],
    log_path: Path,
    *,
    fail_unittest: bool = False,
    fail_verify_arch: bool = False,
) -> Path:
    major, minor, micro = version_tuple
    script_body = "\n".join(
        [
            "#!/usr/bin/env bash",
            "set -euo pipefail",
            f'ROLE={json.dumps(role_label)}',
            f'MAJOR={major}',
            f'MINOR={minor}',
            f'MICRO={micro}',
            f'LOG_FILE={json.dumps(str(log_path))}',
            f'FAIL_UNITTEST={1 if fail_unittest else 0}',
            f'FAIL_VERIFY_ARCH={1 if fail_verify_arch else 0}',
            'if [[ "${1:-}" == "-c" ]]; then',
            """  echo "${MAJOR} ${MINOR} ${MICRO} (${MAJOR}, ${MINOR}, ${MICRO}, 'final', 0)" """,
            '  exit 0',
            'fi',
            'ARGS_JOINED="$*"',
            'KIND="other"',
            'if [[ "${1:-}" == "-m" && "${2:-}" == "unittest" ]]; then',
            '  KIND="unittest"',
            'elif [[ "${1:-}" == *"verify_arch.py"* ]]; then',
            '  KIND="verify_arch"',
            'fi',
            'printf "%s\\t%s\\t%s\\t%s\\t%s\\t%s\\n" '
            '"${ROLE}" "${KIND}" "${PYTHONDONTWRITEBYTECODE:-}" '
            '"${PYTHONPATH:-}" "${MCTS_DUAL_PYTHON_ACTIVE:-}" "${ARGS_JOINED}" >> "${LOG_FILE}"',
            'if [[ "${KIND}" == "unittest" && "${FAIL_UNITTEST}" -eq 1 ]]; then',
            '  echo "simulated unittest failure for ${ROLE}" >&2',
            '  exit 1',
            'fi',
            'if [[ "${KIND}" == "verify_arch" && "${FAIL_VERIFY_ARCH}" -eq 1 ]]; then',
            '  echo "simulated verify_arch failure for ${ROLE}" >&2',
            '  exit 1',
            'fi',
            'exit 0',
        ]
    )
    target_path.write_text(script_body + "\n", encoding="utf-8")
    current_mode = target_path.stat().st_mode
    target_path.chmod(current_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return target_path


def _parse_invocations(log_path: Path) -> List[Dict[str, str]]:
    if not log_path.exists():
        return []
    entries: List[Dict[str, str]] = []
    for raw_line in log_path.read_text(encoding="utf-8").splitlines():
        if not raw_line.strip():
            continue
        parts = raw_line.split("\t", 5)
        if len(parts) != 6:
            raise AssertionError(f"Unexpected fake python log format: {raw_line!r}")
        entries.append(
            {
                "role": parts[0],
                "kind": parts[1],
                "pythondontwritebytecode": parts[2],
                "pythonpath": parts[3],
                "active_guard": parts[4],
                "args": parts[5],
            }
        )
    return entries


def _run_script(
    cli_args: Sequence[str],
    env: Dict[str, str],
) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["bash", str(SCRIPT_PATH), *cli_args],
        cwd=str(REPO_ROOT),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )


class DualPythonScriptTests(unittest.TestCase):
    """Acceptance tests for scripts/run_dual_python.sh (MCTS_S12_1 .. MCTS_S12_3)."""

    def test_MCTS_S12_1_runs_both_interpreters_and_forwards_clean_git_flag(self) -> None:
        _record_source(
            self,
            "MCTS_S12_1",
            "fake interpreters in TemporaryDirectory verify order, env propagation, --require-clean-git, PATH default, and fail-fast",
        )
        expected_src = str((REPO_ROOT / "src").resolve())

        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_root = Path(tmp_dir)
            log_default = tmp_root / "invocations_default.log"
            py_old = _write_fake_python(tmp_root / "py_old", "old", (3, 9, 6), log_default)
            py_new = _write_fake_python(tmp_root / "py_new", "new", (3, 15, 2), log_default)

            env_default = _build_isolated_env(
                {
                    "PY_OLD": str(py_old),
                    "PY_NEW": str(py_new),
                    "PYTHONDONTWRITEBYTECODE": None,
                    "PYTHONPATH": None,
                }
            )
            proc_default = _run_script([], env_default)
            # AC-ASSERT: MCTS_S12_1 script runs both PY_OLD and PY_NEW in sequence with PYTHONDONTWRITEBYTECODE=1, PYTHONPATH=src, and prints sys.version_info
            self.assertEqual(proc_default.returncode, 0, msg=proc_default.stderr)
            self.assertIn("3.9.6", proc_default.stdout)
            self.assertIn("3.15.2", proc_default.stdout)

            calls_default = _parse_invocations(log_default)
            self.assertEqual(
                [(c["role"], c["kind"]) for c in calls_default],
                [
                    ("old", "unittest"),
                    ("old", "verify_arch"),
                    ("new", "unittest"),
                    ("new", "verify_arch"),
                ],
            )
            for call in calls_default:
                self.assertEqual(call["pythondontwritebytecode"], "1")
                self.assertEqual(call["active_guard"], "1")
                self.assertIn(expected_src, call["pythonpath"].split(os.pathsep))
                if call["kind"] == "unittest":
                    self.assertEqual(call["args"], "-m unittest discover -s tests -v")
                elif call["kind"] == "verify_arch":
                    self.assertIn("--all", call["args"].split())
                    self.assertNotIn("--require-clean-git", call["args"].split())

            log_clean = tmp_root / "invocations_clean.log"
            py_old_clean = _write_fake_python(tmp_root / "py_old_clean", "old", (3, 9, 6), log_clean)
            py_new_clean = _write_fake_python(tmp_root / "py_new_clean", "new", (3, 15, 2), log_clean)
            env_clean = _build_isolated_env(
                {
                    "PY_OLD": str(py_old_clean),
                    "PY_NEW": str(py_new_clean),
                }
            )
            proc_clean = _run_script(["--require-clean-git"], env_clean)
            self.assertEqual(proc_clean.returncode, 0, msg=proc_clean.stderr)
            calls_clean = _parse_invocations(log_clean)
            arch_calls = [c for c in calls_clean if c["kind"] == "verify_arch"]
            self.assertEqual(len(arch_calls), 2)
            for arch_call in arch_calls:
                self.assertIn("--all", arch_call["args"].split())
                self.assertIn("--require-clean-git", arch_call["args"].split())

            fake_bin = tmp_root / "bin"
            fake_bin.mkdir()
            log_path_fallback = tmp_root / "invocations_path_fallback.log"
            _write_fake_python(fake_bin / "python3", "path_py3", (3, 11, 4), log_path_fallback)
            env_fallback = _build_isolated_env(
                {
                    "PY_OLD": None,
                    "PY_NEW": None,
                    "PATH": f"{fake_bin}{os.pathsep}{os.environ.get('PATH', '/usr/bin:/bin')}",
                }
            )
            proc_fallback = _run_script([], env_fallback)
            self.assertEqual(proc_fallback.returncode, 0, msg=proc_fallback.stderr)
            calls_fallback = _parse_invocations(log_path_fallback)
            self.assertEqual(
                [c["kind"] for c in calls_fallback],
                ["unittest", "verify_arch", "unittest", "verify_arch"],
            )

            log_fail_ut = tmp_root / "invocations_fail_ut.log"
            py_old_fail_ut = _write_fake_python(
                tmp_root / "py_old_fail_ut",
                "old",
                (3, 9, 6),
                log_fail_ut,
                fail_unittest=True,
            )
            py_new_ok = _write_fake_python(
                tmp_root / "py_new_ok", "new", (3, 15, 2), log_fail_ut
            )
            proc_fail_ut = _run_script(
                [],
                _build_isolated_env(
                    {"PY_OLD": str(py_old_fail_ut), "PY_NEW": str(py_new_ok)}
                ),
            )
            self.assertNotEqual(proc_fail_ut.returncode, 0)
            self.assertEqual(
                [(c["role"], c["kind"]) for c in _parse_invocations(log_fail_ut)],
                [("old", "unittest")],
            )

            log_fail_arch = tmp_root / "invocations_fail_arch.log"
            py_old_fail_arch = _write_fake_python(
                tmp_root / "py_old_fail_arch",
                "old",
                (3, 9, 6),
                log_fail_arch,
                fail_verify_arch=True,
            )
            py_new_after_arch = _write_fake_python(
                tmp_root / "py_new_after_arch", "new", (3, 15, 2), log_fail_arch
            )
            proc_fail_arch = _run_script(
                [],
                _build_isolated_env(
                    {"PY_OLD": str(py_old_fail_arch), "PY_NEW": str(py_new_after_arch)}
                ),
            )
            self.assertNotEqual(proc_fail_arch.returncode, 0)
            self.assertEqual(
                [(c["role"], c["kind"]) for c in _parse_invocations(log_fail_arch)],
                [("old", "unittest"), ("old", "verify_arch")],
            )

            proc_unknown = _run_script(["--unknown-flag"], env_default)
            self.assertEqual(proc_unknown.returncode, 2)

    def test_MCTS_S12_2_rejects_below_py39_and_identical_minors_when_required(self) -> None:
        _record_source(
            self,
            "MCTS_S12_2",
            "fake interpreters validate <3.9 rejection and --require-distinct-minors enforcement",
        )
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_root = Path(tmp_dir)

            log_old_38 = tmp_root / "old_38.log"
            py_38 = _write_fake_python(tmp_root / "py_38", "old", (3, 8, 18), log_old_38)
            py_315 = _write_fake_python(tmp_root / "py_315", "new", (3, 15, 2), log_old_38)
            proc_old_38 = _run_script(
                [],
                _build_isolated_env({"PY_OLD": str(py_38), "PY_NEW": str(py_315)}),
            )
            # AC-ASSERT: MCTS_S12_2 rejects PY_OLD below Python 3.9 with exit code 1 before running tests or arch checks
            self.assertEqual(proc_old_38.returncode, 1)
            self.assertIn("3.9", proc_old_38.stderr)
            self.assertEqual(_parse_invocations(log_old_38), [])

            log_new_38 = tmp_root / "new_38.log"
            py_39_ok = _write_fake_python(tmp_root / "py_39_ok", "old", (3, 9, 6), log_new_38)
            py_38_new = _write_fake_python(tmp_root / "py_38_new", "new", (3, 8, 18), log_new_38)
            proc_new_38 = _run_script(
                [],
                _build_isolated_env({"PY_OLD": str(py_39_ok), "PY_NEW": str(py_38_new)}),
            )
            self.assertEqual(proc_new_38.returncode, 1)
            self.assertIn("3.9", proc_new_38.stderr)
            self.assertEqual(_parse_invocations(log_new_38), [])

            log_same_minor_req = tmp_root / "same_minor_req.log"
            py_39_a = _write_fake_python(
                tmp_root / "py_39_a", "old", (3, 9, 6), log_same_minor_req
            )
            py_39_b = _write_fake_python(
                tmp_root / "py_39_b", "new", (3, 9, 19), log_same_minor_req
            )
            proc_same_req = _run_script(
                ["--require-distinct-minors"],
                _build_isolated_env({"PY_OLD": str(py_39_a), "PY_NEW": str(py_39_b)}),
            )
            # AC-ASSERT: MCTS_S12_2 rejects identical major.minor interpreters when --require-distinct-minors is set
            self.assertEqual(proc_same_req.returncode, 1)
            self.assertIn("--require-distinct-minors", proc_same_req.stderr)
            self.assertEqual(_parse_invocations(log_same_minor_req), [])

            log_same_minor_ok = tmp_root / "same_minor_ok.log"
            py_39_a_ok = _write_fake_python(
                tmp_root / "py_39_a_ok", "old", (3, 9, 6), log_same_minor_ok
            )
            py_39_b_ok = _write_fake_python(
                tmp_root / "py_39_b_ok", "new", (3, 9, 19), log_same_minor_ok
            )
            proc_same_ok = _run_script(
                [],
                _build_isolated_env({"PY_OLD": str(py_39_a_ok), "PY_NEW": str(py_39_b_ok)}),
            )
            self.assertEqual(proc_same_ok.returncode, 0, msg=proc_same_ok.stderr)
            self.assertEqual(len(_parse_invocations(log_same_minor_ok)), 4)

            log_distinct_ok = tmp_root / "distinct_ok.log"
            py_39_dist = _write_fake_python(
                tmp_root / "py_39_dist", "old", (3, 9, 6), log_distinct_ok
            )
            py_315_dist = _write_fake_python(
                tmp_root / "py_315_dist", "new", (3, 15, 2), log_distinct_ok
            )
            proc_distinct_ok = _run_script(
                ["--require-distinct-minors"],
                _build_isolated_env({"PY_OLD": str(py_39_dist), "PY_NEW": str(py_315_dist)}),
            )
            self.assertEqual(proc_distinct_ok.returncode, 0, msg=proc_distinct_ok.stderr)
            self.assertEqual(len(_parse_invocations(log_distinct_ok)), 4)

    def test_MCTS_S12_3_blocks_nested_recursive_invocation(self) -> None:
        _record_source(
            self,
            "MCTS_S12_3",
            "inject MCTS_DUAL_PYTHON_ACTIVE=1 to verify recursive invocation guard returns exit 2",
        )
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_root = Path(tmp_dir)
            log_recursive = tmp_root / "recursive.log"
            py_old = _write_fake_python(tmp_root / "py_old", "old", (3, 9, 6), log_recursive)
            py_new = _write_fake_python(tmp_root / "py_new", "new", (3, 15, 2), log_recursive)

            env_recursive = _build_isolated_env(
                {
                    "PY_OLD": str(py_old),
                    "PY_NEW": str(py_new),
                    ACTIVE_GUARD_VAR: "1",
                }
            )
            proc_recursive = _run_script([], env_recursive)
            # AC-ASSERT: MCTS_S12_3 immediately blocks nested invocation with exit code 2 and zero interpreter calls when MCTS_DUAL_PYTHON_ACTIVE is set
            self.assertEqual(proc_recursive.returncode, 2)
            self.assertIn(ACTIVE_GUARD_VAR, proc_recursive.stderr)
            self.assertIn("recursive", proc_recursive.stderr.lower())
            self.assertEqual(_parse_invocations(log_recursive), [])
