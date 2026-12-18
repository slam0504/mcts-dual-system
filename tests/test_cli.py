from __future__ import annotations

# Unit tests for scripts/verify_arch.py CLI contract and exit codes.

import contextlib
import io
import json
import os
import subprocess
import sys
import types
import unittest
from pathlib import Path
from typing import List
from unittest import mock

import helpers
import verify_arch
from archcheck.common import Finding


class CliTests(unittest.TestCase):
    """Verify CLI flags, exit code matrix (0/1/2), and --require-clean-git."""

    def setUp(self) -> None:
        self.scratch_dirs: List[Path] = []

    def tearDown(self) -> None:
        for directory in reversed(self.scratch_dirs):
            helpers.cleanup_scratch_dir(directory)

    def _new_dir(self) -> Path:
        path = helpers.make_scratch_dir(prefix="cli-")
        self.scratch_dirs.append(path)
        return path

    def _run_cli(self, argv: List[str]) -> tuple:
        stdout_buf = io.StringIO()
        stderr_buf = io.StringIO()
        with contextlib.redirect_stdout(stdout_buf), contextlib.redirect_stderr(stderr_buf):
            code = verify_arch.main(argv)
        return code, stdout_buf.getvalue(), stderr_buf.getvalue()

    def test_no_check_flags_returns_2(self) -> None:
        code, _out, _err = self._run_cli([])
        self.assertEqual(code, 2)

        code_clean_only, _out2, _err2 = self._run_cli(["--require-clean-git"])
        self.assertEqual(code_clean_only, 2)

    def test_unknown_flag_returns_2(self) -> None:
        code, _out, _err = self._run_cli(["--bogus"])
        self.assertEqual(code, 2)

    def test_abbreviated_flag_returns_2(self) -> None:
        root = self._new_dir()
        clean_mod = types.SimpleNamespace(check=lambda _root: [])
        with mock.patch("verify_arch.importlib.import_module", return_value=clean_mod):
            code, _out, _err = self._run_cli(["--root", str(root), "--check-doc"])
        self.assertEqual(code, 2)

    def test_missing_root_returns_2(self) -> None:
        missing = self._new_dir() / "does-not-exist"
        code, _out, _err = self._run_cli(["--root", str(missing), "--check-docs"])
        self.assertEqual(code, 2)

    def test_missing_checker_module_returns_2_without_traceback(self) -> None:
        root = self._new_dir()
        with mock.patch(
            "verify_arch.importlib.import_module",
            side_effect=ModuleNotFoundError("No module named 'archcheck.docs'", name="archcheck.docs"),
        ):
            code, _out, err = self._run_cli(["--root", str(root), "--check-docs"])
        self.assertEqual(code, 2)
        self.assertNotIn("Traceback", err)

    def test_check_docs_pass_and_fail_exit_codes(self) -> None:
        root = self._new_dir()
        clean_mod = types.SimpleNamespace(check=lambda _root: [])
        with mock.patch("verify_arch.importlib.import_module", return_value=clean_mod):
            code, out, _err = self._run_cli(["--root", str(root), "--check-docs"])
        self.assertEqual(code, 0)
        self.assertIn("PASS", out)

        failing_mod = types.SimpleNamespace(
            check=lambda _root: [Finding(code="DOC-MISSING", path="README.md", message="missing")]
        )
        with mock.patch("verify_arch.importlib.import_module", return_value=failing_mod):
            code_fail, out_fail, _err_fail = self._run_cli(
                ["--root", str(root), "--check-docs"]
            )
        self.assertEqual(code_fail, 1)
        self.assertIn("[DOC-MISSING] README.md:", out_fail)
        self.assertIn("FAIL 1 findings", out_fail)

    def test_all_flag_invokes_four_checkers_and_supports_json(self) -> None:
        root = self._new_dir()
        called: List[tuple] = []

        def fake_import(module_name: str) -> types.SimpleNamespace:
            def _check(target_root: Path) -> List[Finding]:
                called.append((module_name, target_root))
                return []

            return types.SimpleNamespace(check=_check)

        with mock.patch("verify_arch.importlib.import_module", side_effect=fake_import):
            code, out, _err = self._run_cli(["--root", str(root), "--all", "--json"])
        self.assertEqual(code, 0)
        self.assertEqual(
            called,
            [
                ("archcheck.docs", root.resolve()),
                ("archcheck.features", root.resolve()),
                ("archcheck.schemas", root.resolve()),
                ("archcheck.boundary", root.resolve()),
            ],
        )
        payload = json.loads(out)
        self.assertEqual(payload["status"], "PASS")
        self.assertEqual(payload["count"], 0)

        called_fail: List[tuple] = []
        findings_by_mod = {
            "archcheck.docs": Finding(code="DOC-1", path="README.md", message="doc"),
            "archcheck.features": Finding(code="FEAT-1", path="features/a.feature", message="feat"),
            "archcheck.schemas": Finding(code="SCH-1", path="schemas/a.schema.json", message="sch"),
            "archcheck.boundary": Finding(code="BND-1", path=".gitignore", message="bnd"),
        }

        def fake_import_fail(module_name: str) -> types.SimpleNamespace:
            def _check(target_root: Path) -> List[Finding]:
                called_fail.append((module_name, target_root))
                return [findings_by_mod[module_name]]

            return types.SimpleNamespace(check=_check)

        with mock.patch("verify_arch.importlib.import_module", side_effect=fake_import_fail):
            code_fail, out_fail, _err_fail = self._run_cli(["--root", str(root), "--all"])
        self.assertEqual(code_fail, 1)
        self.assertEqual(
            called_fail,
            [
                ("archcheck.docs", root.resolve()),
                ("archcheck.features", root.resolve()),
                ("archcheck.schemas", root.resolve()),
                ("archcheck.boundary", root.resolve()),
            ],
        )
        self.assertIn("[DOC-1] README.md:", out_fail)
        self.assertIn("[FEAT-1] features/a.feature:", out_fail)
        self.assertIn("[SCH-1] schemas/a.schema.json:", out_fail)
        self.assertIn("[BND-1] .gitignore:", out_fail)
        self.assertIn("FAIL 4 findings", out_fail)

    def test_all_flag_json_failure_preserves_findings_and_line(self) -> None:
        root = self._new_dir()
        findings_by_mod = {
            "archcheck.docs": Finding(code="DOC-1", path="README.md", message="doc"),
            "archcheck.features": Finding(
                code="FEAT-1",
                path="features/a.feature",
                message="feat",
                line=42,
            ),
            "archcheck.schemas": Finding(code="SCH-1", path="schemas/a.schema.json", message="sch"),
            "archcheck.boundary": Finding(code="BND-1", path=".gitignore", message="bnd"),
        }

        def fake_import_fail(module_name: str) -> types.SimpleNamespace:
            return types.SimpleNamespace(check=lambda _root: [findings_by_mod[module_name]])

        with mock.patch("verify_arch.importlib.import_module", side_effect=fake_import_fail):
            code_fail, out_fail, _err_fail = self._run_cli(
                ["--root", str(root), "--all", "--json"]
            )
        self.assertEqual(code_fail, 1)
        payload = json.loads(out_fail)
        self.assertEqual(payload["status"], "FAIL")
        self.assertEqual(payload["count"], 4)
        self.assertEqual(len(payload["findings"]), 4)
        self.assertEqual(
            [(item["code"], item["path"], item.get("line")) for item in payload["findings"]],
            [
                ("DOC-1", "README.md", None),
                ("FEAT-1", "features/a.feature", 42),
                ("SCH-1", "schemas/a.schema.json", None),
                ("BND-1", ".gitignore", None),
            ],
        )
        self.assertNotIn("line", payload["findings"][0])
        self.assertEqual(payload["findings"][1]["line"], 42)

    def test_multiline_finding_fields_emit_single_line_in_text_and_roundtrip_in_json(self) -> None:
        root = self._new_dir()
        raw_path = "docs/example\nPASS\r\nnext\u2028sep"
        raw_msg = "line1\nFAIL 0 findings\r\u2029tail"
        weird_finding = Finding(code="BND-SECRET", path=raw_path, message=raw_msg, line=7)
        checker = types.SimpleNamespace(check=lambda _root: [weird_finding])

        with mock.patch.object(verify_arch.importlib, "import_module", return_value=checker):
            rc_text, out_text, _err_text = self._run_cli(["--root", str(root), "--check-boundary"])
        self.assertEqual(rc_text, 1)
        lines = out_text.splitlines()
        self.assertEqual(len(lines), 2, msg=f"expected 2 lines, got {lines!r}")
        self.assertTrue(lines[0].startswith("[BND-SECRET] docs/example\\nPASS\\r\\nnext\\u2028sep: "))
        self.assertEqual(lines[1], "FAIL 1 findings")
        self.assertNotEqual(
            verify_arch._escape_single_line("a\nb"),
            verify_arch._escape_single_line(r"a\nb"),
        )

        with mock.patch.object(verify_arch.importlib, "import_module", return_value=checker):
            rc_json, out_json, _err_json = self._run_cli(
                ["--root", str(root), "--check-boundary", "--json"]
            )
        self.assertEqual(rc_json, 1)
        parsed = json.loads(out_json)
        self.assertEqual(parsed["count"], 1)
        self.assertEqual(parsed["findings"][0]["path"], raw_path)
        self.assertEqual(parsed["findings"][0]["message"], raw_msg)
        self.assertEqual(parsed["findings"][0]["line"], 7)

        surrogate_finding = Finding(
            code="BND-SECRET",
            path="bad\udcffname.txt",
            message="non-utf8 path",
        )
        surrogate_checker = types.SimpleNamespace(check=lambda _root: [surrogate_finding])
        raw_bytes_buf = io.BytesIO()
        utf8_stream = io.TextIOWrapper(
            raw_bytes_buf, encoding="utf-8", errors="surrogateescape"
        )
        with mock.patch.object(
            verify_arch.importlib, "import_module", return_value=surrogate_checker
        ):
            with contextlib.redirect_stdout(utf8_stream):
                rc_sur = verify_arch.main(
                    ["--root", str(root), "--check-boundary", "--json"]
                )
        utf8_stream.flush()
        self.assertEqual(rc_sur, 1)
        decoded_utf8 = raw_bytes_buf.getvalue().decode("utf-8")
        parsed_sur = json.loads(decoded_utf8)
        self.assertEqual(parsed_sur["findings"][0]["path"], "bad\udcffname.txt")

    def test_require_clean_git_behaviors(self) -> None:
        non_git = self._new_dir()
        clean_mod = types.SimpleNamespace(check=lambda _root: [])
        with mock.patch("verify_arch.importlib.import_module", return_value=clean_mod):
            code_non_git, _out, _err = self._run_cli(
                ["--root", str(non_git), "--check-docs", "--require-clean-git"]
            )
        self.assertEqual(code_non_git, 2)

        git_repo = self._new_dir()
        (git_repo / "README.md").write_text("clean\n", encoding="utf-8")
        helpers.init_temp_git_repo(git_repo, initial_commit=True)

        with mock.patch("verify_arch.importlib.import_module", return_value=clean_mod):
            code_clean, out_clean, _err = self._run_cli(
                ["--root", str(git_repo), "--check-docs", "--require-clean-git"]
            )
        self.assertEqual(code_clean, 0)
        self.assertIn("PASS", out_clean)

        (git_repo / "dirty.txt").write_text("dirty\n", encoding="utf-8")
        with mock.patch("verify_arch.importlib.import_module", return_value=clean_mod):
            code_dirty, out_dirty, _err = self._run_cli(
                ["--root", str(git_repo), "--check-docs", "--require-clean-git"]
            )
        self.assertEqual(code_dirty, 1)
        self.assertIn("[CLI-DIRTY-GIT] .:", out_dirty)
        self.assertIn("FAIL 1 findings", out_dirty)

        subprocess.run(
            ["git", "config", "status.showUntrackedFiles", "no"],
            cwd=str(git_repo),
            env=helpers._clean_git_env(),
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        with mock.patch("verify_arch.importlib.import_module", return_value=clean_mod):
            code_hidden, out_hidden, _err = self._run_cli(
                ["--root", str(git_repo), "--check-docs", "--require-clean-git"]
            )
        self.assertEqual(code_hidden, 1)
        self.assertIn("[CLI-DIRTY-GIT] .:", out_hidden)
        self.assertIn("FAIL 1 findings", out_hidden)

    def test_subprocess_exit_code_2_smoke(self) -> None:
        env = dict(os.environ)
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        proc = subprocess.run(
            [sys.executable, str(helpers.SCRIPTS_DIR / "verify_arch.py"), "--bogus"],
            cwd=str(helpers.REPO_ROOT),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 2)

    def test_git_runtime_error_returns_2_without_traceback(self) -> None:
        root = self._new_dir()
        clean_mod = types.SimpleNamespace(check=lambda _root: [])
        with mock.patch.object(verify_arch, "is_git_repo", side_effect=RuntimeError("git broken")):
            with mock.patch.object(verify_arch.importlib, "import_module", return_value=clean_mod):
                code, _out, err = self._run_cli(
                    ["--root", str(root), "--check-docs", "--require-clean-git"]
                )
        self.assertEqual(code, 2)
        self.assertIn("git broken", err)
        self.assertNotIn("Traceback", err)

        with mock.patch.object(verify_arch, "is_git_repo", return_value=True):
            with mock.patch.object(
                verify_arch,
                "git_is_dirty",
                side_effect=RuntimeError("git status failed"),
            ):
                with mock.patch.object(verify_arch.importlib, "import_module", return_value=clean_mod):
                    code2, _out2, err2 = self._run_cli(
                        ["--root", str(root), "--check-docs", "--require-clean-git"]
                    )
        self.assertEqual(code2, 2)
        self.assertIn("git status failed", err2)
        self.assertNotIn("Traceback", err2)


if __name__ == "__main__":
    unittest.main()
