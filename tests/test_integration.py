from __future__ import annotations

# Cross-checker integration and CLI exit-code regression tests.

import contextlib
import io
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import helpers
import verify_arch

VERIFY_SCRIPT = helpers.SCRIPTS_DIR / "verify_arch.py"

REQUIRED_FILES: Tuple[Tuple[str, str, str, Optional[str]], ...] = (
    ("README.md", "DOC-MISSING", "README.md", None),
    ("docs/glossary.md", "DOC-MISSING", "docs/glossary.md", None),
    ("docs/architecture.md", "DOC-MISSING", "docs/architecture.md", None),
    ("docs/overlay-and-rollback.md", "DOC-MISSING", "docs/overlay-and-rollback.md", None),
    ("docs/adr/ADR-001-layered-architecture.md", "DOC-ADR-COUNT", "docs/adr", "ADR-001"),
    ("docs/adr/ADR-002-dual-system-naming.md", "DOC-ADR-COUNT", "docs/adr", "ADR-002"),
    ("docs/adr/ADR-003-pure-search-control.md", "DOC-ADR-COUNT", "docs/adr", "ADR-003"),
    ("docs/adr/ADR-004-parallel-evaluation-order.md", "DOC-ADR-COUNT", "docs/adr", "ADR-004"),
    ("docs/adr/ADR-005-latency-budget.md", "DOC-ADR-COUNT", "docs/adr", "ADR-005"),
    ("docs/adr/ADR-006-degradation-fallback.md", "DOC-ADR-COUNT", "docs/adr", "ADR-006"),
    ("docs/adr/ADR-007-shadow-mode-rollback.md", "DOC-ADR-COUNT", "docs/adr", "ADR-007"),
    ("docs/adr/ADR-008-trajectory-local-overlay.md", "DOC-ADR-COUNT", "docs/adr", "ADR-008"),
    ("docs/adr/ADR-009-system1-gateway-adapter.md", "DOC-ADR-COUNT", "docs/adr", "ADR-009"),
    ("docs/adr/ADR-010-public-boundary-verification.md", "DOC-ADR-COUNT", "docs/adr", "ADR-010"),
    ("schemas/system1-request.schema.json", "SCH-SCHEMA", "schemas/system1-request.schema.json", None),
    ("schemas/system1-response.schema.json", "SCH-SCHEMA", "schemas/system1-response.schema.json", None),
    ("schemas/search-tree.schema.json", "SCH-SCHEMA", "schemas/search-tree.schema.json", None),
    ("schemas/trajectory.schema.json", "SCH-SCHEMA", "schemas/trajectory.schema.json", None),
    ("schemas/engine-config.schema.json", "SCH-SCHEMA", "schemas/engine-config.schema.json", None),
    ("fixtures/manifest.json", "SCH-MANIFEST", "fixtures/manifest.json", None),
    (
        "fixtures/system1-request/valid-choice.json",
        "SCH-MISSING-FIXTURE",
        "fixtures/system1-request/valid-choice.json",
        None,
    ),
    ("features/dynamic-pruning.feature", "FEAT-MISSING", "features/dynamic-pruning.feature", None),
    ("features/early-stopping.feature", "FEAT-MISSING", "features/early-stopping.feature", None),
    (
        "features/value-scoring-backpropagation.feature",
        "FEAT-MISSING",
        "features/value-scoring-backpropagation.feature",
        None,
    ),
    (
        "features/system1-degradation-rollback.feature",
        "FEAT-MISSING",
        "features/system1-degradation-rollback.feature",
        None,
    ),
    (
        "features/trajectory-private-isolation.feature",
        "FEAT-MISSING",
        "features/trajectory-private-isolation.feature",
        None,
    ),
    ("config/terms.json", "DOC-TERMS", "config/terms.json", None),
    ("config/public_boundary.json", "BND-CONFIG", "config/public_boundary.json", None),
    (".gitignore", "BND-GITIGNORE", ".gitignore", None),
)

SAMPLED_TEXT_CLI_DELETIONS = {
    "README.md",
    "config/public_boundary.json",
    ".gitignore",
    "docs/adr/ADR-001-layered-architecture.md",
    "schemas/system1-request.schema.json",
    "features/dynamic-pruning.feature",
}


class IntegrationTests(unittest.TestCase):
    """End-to-end integration tests across all checkers and CLI exit-code contracts."""

    def setUp(self) -> None:
        self.scratch_dirs: List[Path] = []

    def tearDown(self) -> None:
        for directory in reversed(self.scratch_dirs):
            helpers.cleanup_scratch_dir(directory)

    def _copy_repo(self, init_git: bool = False) -> Path:
        repo = helpers.copy_repo_to_scratch()
        self.scratch_dirs.append(repo)
        if init_git:
            helpers.init_temp_git_repo(repo, initial_commit=True)
        return repo

    def _new_dir(self) -> Path:
        path = helpers.make_scratch_dir(prefix="int-")
        self.scratch_dirs.append(path)
        return path

    def _subprocess_env(self, extra: Optional[Dict[str, str]] = None) -> Dict[str, str]:
        env = dict(os.environ)
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        if extra:
            env.update(extra)
        return env

    def _run_cli_subprocess(
        self,
        argv: Sequence[str],
        cwd: Optional[Path] = None,
        script_path: Optional[Path] = None,
    ) -> subprocess.CompletedProcess:
        target_script = script_path or VERIFY_SCRIPT
        return subprocess.run(
            [sys.executable, "-B", str(target_script), *argv],
            cwd=str(cwd or helpers.REPO_ROOT),
            env=self._subprocess_env(),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            check=False,
        )

    def _run_cli_inproc(self, argv: Sequence[str]) -> Tuple[int, str, str]:
        stdout_buf = io.StringIO()
        stderr_buf = io.StringIO()
        with contextlib.redirect_stdout(stdout_buf), contextlib.redirect_stderr(stderr_buf):
            code = verify_arch.main(list(argv))
        return code, stdout_buf.getvalue(), stderr_buf.getvalue()

    def _git(self, repo: Path, *args: str) -> None:
        subprocess.run(
            ["git", *args],
            cwd=str(repo),
            env=helpers._clean_git_env(),
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )

    def _assert_has_finding(
        self,
        findings: Sequence[Dict[str, Any]],
        expected_code: str,
        rel_path: str,
        msg_substr: Optional[str] = None,
    ) -> Dict[str, Any]:
        for item in findings:
            code = str(item.get("code", ""))
            path = str(item.get("path", ""))
            msg = str(item.get("message", ""))
            if (
                code == expected_code
                and path == rel_path
                and (msg_substr is None or msg_substr in msg)
            ):
                return dict(item)
        self.fail(
            f"expected finding with code={expected_code!r}, path={rel_path!r}, "
            f"msg_substr={msg_substr!r}; got {findings!r}"
        )

    def test_real_repo_ac_flags_and_all_json_pass_via_subprocess(self) -> None:
        for flag in (
            "--check-docs",
            "--check-features",
            "--check-schemas",
            "--check-boundary",
            "--all",
        ):
            with self.subTest(flag=flag):
                proc = self._run_cli_subprocess([flag])
                self.assertEqual(proc.returncode, 0, msg=proc.stderr or proc.stdout)
                self.assertEqual(proc.stdout, "PASS\n")
                self.assertEqual(proc.stderr, "")

        proc_json = self._run_cli_subprocess(["--all", "--json"])
        self.assertEqual(proc_json.returncode, 0, msg=proc_json.stderr or proc_json.stdout)
        self.assertEqual(proc_json.stderr, "")
        self.assertEqual(
            json.loads(proc_json.stdout),
            {"status": "PASS", "count": 0, "findings": []},
        )

    def test_deleting_each_required_file_returns_exit_1_with_finding(self) -> None:
        self.assertEqual(len(REQUIRED_FILES), 29)
        self.assertEqual(len({item[0] for item in REQUIRED_FILES}), 29)
        for deleted_rel, expected_code, expected_path, msg_substr in REQUIRED_FILES:
            with self.subTest(deleted=deleted_rel):
                scratch = self._copy_repo(init_git=False)
                try:
                    target = scratch / deleted_rel
                    self.assertTrue(target.is_file(), msg=f"missing baseline file: {deleted_rel}")
                    target.unlink()

                    rc, out, err = self._run_cli_inproc(["--all", "--json", "--root", str(scratch)])
                    self.assertEqual(rc, 1, msg=f"expected exit 1, got {rc}: {err or out}")
                    payload = json.loads(out)
                    self.assertEqual(payload["status"], "FAIL")
                    self.assertGreaterEqual(payload["count"], 1)
                    matched = self._assert_has_finding(
                        payload["findings"],
                        expected_code=expected_code,
                        rel_path=expected_path,
                        msg_substr=msg_substr,
                    )

                    if deleted_rel in SAMPLED_TEXT_CLI_DELETIONS:
                        proc = self._run_cli_subprocess(["--all", "--root", str(scratch)])
                        self.assertEqual(proc.returncode, 1, msg=proc.stderr or proc.stdout)
                        lines = proc.stdout.splitlines()
                        self.assertGreaterEqual(len(lines), 2)
                        expected_prefix_text = f"[{matched['code']}] {expected_path}: "
                        self.assertTrue(
                            any(line.startswith(expected_prefix_text) for line in lines[:-1]),
                            msg=f"expected line starting with {expected_prefix_text!r} in {lines!r}",
                        )
                        self.assertEqual(lines[-1], f"FAIL {payload['count']} findings")
                finally:
                    helpers.cleanup_scratch_dir(scratch)

    def test_injected_artifacts_leaks_and_cross_checker_violations_return_exit_1(self) -> None:
        with self.subTest(case="pycache_remnants"):
            scratch = self._copy_repo(init_git=False)
            try:
                (scratch / "__pycache__").mkdir()
                (scratch / "__pycache__" / "rogue.pyc").write_bytes(b"pyc")
                nested_pycache = scratch / "scripts" / "__pycache__"
                nested_pycache.mkdir()
                (nested_pycache / "x.pyc").write_bytes(b"pyc")

                proc = self._run_cli_subprocess(["--all", "--json", "--root", str(scratch)])
                self.assertEqual(proc.returncode, 1, msg=proc.stderr or proc.stdout)
                payload = json.loads(proc.stdout)
                self._assert_has_finding(payload["findings"], "BND-ARTIFACT", "__pycache__")
                self._assert_has_finding(payload["findings"], "BND-ARTIFACT", "scripts/__pycache__")
            finally:
                helpers.cleanup_scratch_dir(scratch)

        with self.subTest(case="ds_store_remnants"):
            scratch = self._copy_repo(init_git=False)
            try:
                (scratch / ".DS_Store").write_bytes(b"ds")
                (scratch / "docs" / ".DS_Store").write_bytes(b"ds")

                rc, out, err = self._run_cli_inproc(["--all", "--json", "--root", str(scratch)])
                self.assertEqual(rc, 1, msg=err or out)
                payload = json.loads(out)
                self._assert_has_finding(payload["findings"], "BND-ARTIFACT", ".DS_Store")
                self._assert_has_finding(payload["findings"], "BND-ARTIFACT", "docs/.DS_Store")
            finally:
                helpers.cleanup_scratch_dir(scratch)

        with self.subTest(case="abs_path_leak"):
            scratch = self._copy_repo(init_git=False)
            try:
                arch_doc = scratch / "docs" / "architecture.md"
                leaked_abs = "/" + "Users/leak_check"
                arch_doc.write_text(
                    arch_doc.read_text(encoding="utf-8") + f"\n{leaked_abs}\n",
                    encoding="utf-8",
                )

                rc, out, err = self._run_cli_inproc(["--all", "--json", "--root", str(scratch)])
                self.assertEqual(rc, 1, msg=err or out)
                payload = json.loads(out)
                self._assert_has_finding(payload["findings"], "BND-ABS-PATH", "docs/architecture.md")
            finally:
                helpers.cleanup_scratch_dir(scratch)

        with self.subTest(case="credential_leak_redacted"):
            scratch = self._copy_repo(init_git=False)
            try:
                readme = scratch / "README.md"
                sample_payload = "ghp_" + "Z" * 36
                readme.write_text(
                    readme.read_text(encoding="utf-8") + f"\n{sample_payload}\n",
                    encoding="utf-8",
                )

                proc_json = self._run_cli_subprocess(["--all", "--json", "--root", str(scratch)])
                self.assertEqual(proc_json.returncode, 1, msg=proc_json.stderr or proc_json.stdout)
                payload = json.loads(proc_json.stdout)
                self._assert_has_finding(payload["findings"], "BND-SECRET", "README.md")
                self.assertNotIn(sample_payload, proc_json.stdout)
                self.assertNotIn(sample_payload, proc_json.stderr)

                proc_text = self._run_cli_subprocess(["--all", "--root", str(scratch)])
                self.assertEqual(proc_text.returncode, 1)
                self.assertIn("[BND-SECRET] README.md:", proc_text.stdout)
                self.assertNotIn(sample_payload, proc_text.stdout)
                self.assertNotIn(sample_payload, proc_text.stderr)
            finally:
                helpers.cleanup_scratch_dir(scratch)

        with self.subTest(case="cross_checker_abstract_model_leak_in_feature"):
            scratch = self._copy_repo(init_git=False)
            try:
                feat = scratch / "features" / "dynamic-pruning.feature"
                abstract_term = "".join(("Jev", " AI"))
                original_text = feat.read_text(encoding="utf-8")
                self.assertIn("kev-0.8b", original_text)
                feat.write_text(
                    original_text.replace("kev-0.8b", abstract_term, 1),
                    encoding="utf-8",
                )

                proc = self._run_cli_subprocess(["--all", "--json", "--root", str(scratch)])
                self.assertEqual(proc.returncode, 1, msg=proc.stderr or proc.stdout)
                payload = json.loads(proc.stdout)
                self.assertTrue(
                    any(
                        f["code"] == "FEAT-JEVAI"
                        and f["path"] == "features/dynamic-pruning.feature"
                        for f in payload["findings"]
                    ),
                    msg=f"expected exact FEAT-JEVAI finding, got {payload['findings']!r}",
                )
                self.assertTrue(
                    any(
                        f["code"] == "BND-JEVAI-SCOPE"
                        and f["path"] == "features/dynamic-pruning.feature"
                        for f in payload["findings"]
                    ),
                    msg=f"expected exact BND-JEVAI-SCOPE finding, got {payload['findings']!r}",
                )
                self.assertFalse(
                    any(f["code"] == "FEAT-SYNTAX" for f in payload["findings"]),
                    msg=f"unexpected FEAT-SYNTAX finding in {payload['findings']!r}",
                )
            finally:
                helpers.cleanup_scratch_dir(scratch)

    def test_require_clean_git_transitions_and_non_git_exit_codes(self) -> None:
        git_repo = self._copy_repo(init_git=True)
        try:
            proc_clean = self._run_cli_subprocess(
                ["--all", "--require-clean-git", "--root", str(git_repo)]
            )
            self.assertEqual(proc_clean.returncode, 0, msg=proc_clean.stderr or proc_clean.stdout)
            self.assertEqual(proc_clean.stdout, "PASS\n")

            untracked = git_repo / "notes.txt"
            untracked.write_text("temporary note\n", encoding="utf-8")
            proc_untracked = self._run_cli_subprocess(
                ["--all", "--require-clean-git", "--root", str(git_repo)]
            )
            self.assertEqual(proc_untracked.returncode, 1)
            self.assertIn("[CLI-DIRTY-GIT] .:", proc_untracked.stdout)
            self.assertIn("FAIL 1 findings", proc_untracked.stdout)

            proc_untracked_json = self._run_cli_subprocess(
                ["--all", "--require-clean-git", "--json", "--root", str(git_repo)]
            )
            self.assertEqual(proc_untracked_json.returncode, 1)
            payload_untracked = json.loads(proc_untracked_json.stdout)
            self._assert_has_finding(payload_untracked["findings"], "CLI-DIRTY-GIT", ".")

            untracked.unlink()
            readme = git_repo / "README.md"
            readme.write_text(readme.read_text(encoding="utf-8") + "\n", encoding="utf-8")
            proc_modified = self._run_cli_subprocess(
                ["--all", "--require-clean-git", "--root", str(git_repo)]
            )
            self.assertEqual(proc_modified.returncode, 1)
            self.assertIn("[CLI-DIRTY-GIT] .:", proc_modified.stdout)

            self._git(git_repo, "add", "README.md")
            self._git(git_repo, "commit", "-m", "update readme")
            proc_recommitted = self._run_cli_subprocess(
                ["--all", "--require-clean-git", "--root", str(git_repo)]
            )
            self.assertEqual(
                proc_recommitted.returncode,
                0,
                msg=proc_recommitted.stderr or proc_recommitted.stdout,
            )
            self.assertEqual(proc_recommitted.stdout, "PASS\n")
        finally:
            helpers.cleanup_scratch_dir(git_repo)

        non_git = self._copy_repo(init_git=False)
        try:
            proc_non_git_ok = self._run_cli_subprocess(["--all", "--root", str(non_git)])
            self.assertEqual(
                proc_non_git_ok.returncode,
                0,
                msg=proc_non_git_ok.stderr or proc_non_git_ok.stdout,
            )
            self.assertEqual(proc_non_git_ok.stdout, "PASS\n")

            proc_non_git_err = self._run_cli_subprocess(
                ["--all", "--require-clean-git", "--root", str(non_git)]
            )
            self.assertEqual(proc_non_git_err.returncode, 2)
            self.assertTrue(proc_non_git_err.stderr.strip())
            self.assertNotIn("Traceback", proc_non_git_err.stderr)
        finally:
            helpers.cleanup_scratch_dir(non_git)

    def test_usage_errors_and_missing_checker_module_return_exit_2(self) -> None:
        missing_root = self._new_dir() / "nonexistent-root"
        for argv in (
            [],
            ["--require-clean-git"],
            ["--unknown-flag"],
            ["--all", "--root", str(missing_root)],
        ):
            with self.subTest(argv=argv):
                proc = self._run_cli_subprocess(argv)
                self.assertEqual(proc.returncode, 2, msg=proc.stderr or proc.stdout)
                self.assertTrue(proc.stderr.strip())
                self.assertNotIn("Traceback", proc.stderr)

        scratch = self._copy_repo(init_git=False)
        try:
            (scratch / "scripts" / "archcheck" / "boundary.py").unlink()
            proc_missing_mod = self._run_cli_subprocess(
                ["--all", "--root", str(scratch)],
                cwd=scratch,
                script_path=scratch / "scripts" / "verify_arch.py",
            )
            self.assertEqual(
                proc_missing_mod.returncode,
                2,
                msg=proc_missing_mod.stderr or proc_missing_mod.stdout,
            )
            self.assertIn("archcheck.boundary", proc_missing_mod.stderr)
            self.assertNotIn("Traceback", proc_missing_mod.stderr)
        finally:
            helpers.cleanup_scratch_dir(scratch)


if __name__ == "__main__":
    unittest.main()
