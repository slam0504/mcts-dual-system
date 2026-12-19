from __future__ import annotations

# Unit and mutation tests for scripts/archcheck/boundary.py.

import json
import os
import shutil
import subprocess
import unittest
from pathlib import Path
from typing import Dict, List, Sequence, Tuple

import helpers  # noqa: F401
from archcheck import boundary
from archcheck.common import Finding

_ABSTRACT_TERM = "".join(("Jev", " AI"))


class BoundaryCheckerTests(unittest.TestCase):
    """Verify boundary.check(root) zero-exemption scans, config checks, and mutations."""

    def setUp(self) -> None:
        self.scratch_dirs: List[Path] = []

    def tearDown(self) -> None:
        for directory in reversed(self.scratch_dirs):
            helpers.cleanup_scratch_dir(directory)

    def _new_dir(self) -> Path:
        path = helpers.make_scratch_dir(prefix="bnd-")
        self.scratch_dirs.append(path)
        return path

    def _copy_repo(self, init_git: bool = True) -> Path:
        repo = helpers.copy_repo_to_scratch()
        self.scratch_dirs.append(repo)
        if init_git:
            helpers.init_temp_git_repo(repo, initial_commit=True)
        return repo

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
        findings: List[Finding],
        code: str,
        rel_path: str,
        require_line: bool = False,
    ) -> None:
        matches = [f for f in findings if f.code == code and f.path == rel_path]
        self.assertTrue(
            matches,
            msg=f"expected ({code}, {rel_path}), got: {findings!r}",
        )
        if require_line:
            self.assertTrue(
                any(f.line is not None for f in matches),
                msg=f"expected non-None line for ({code}, {rel_path}), got: {matches!r}",
            )

    def test_real_repo_self_scan_zero_findings_and_future_headers(self) -> None:
        findings = boundary.check(helpers.REPO_ROOT)
        self.assertEqual(findings, [])

        for rel_py in ("scripts/archcheck/boundary.py", "tests/test_boundary.py"):
            lines = (helpers.REPO_ROOT / rel_py).read_text(encoding="utf-8").splitlines()
            self.assertGreater(len(lines), 0, msg=f"{rel_py} is empty")
            self.assertEqual(
                lines[0],
                "from __future__ import annotations",
                msg=f"{rel_py} must start with future annotations import",
            )

    def test_parameterized_self_scan_zero_exemption_for_three_core_files(self) -> None:
        targets = (
            "scripts/archcheck/boundary.py",
            "tests/test_boundary.py",
            "config/public_boundary.json",
        )
        leaked_path = "/" + "Users/leak"
        for rel_target in targets:
            with self.subTest(target=rel_target):
                repo = self._copy_repo(init_git=True)
                target_file = repo / rel_target
                if rel_target.endswith(".json"):
                    data = json.loads(target_file.read_text(encoding="utf-8"))
                    data["forbidden_path_globs"].append(leaked_path)
                    target_file.write_text(
                        json.dumps(data, ensure_ascii=False, indent=2) + "\n",
                        encoding="utf-8",
                    )
                else:
                    original = target_file.read_text(encoding="utf-8")
                    target_file.write_text(
                        original + f"\n# leaked: {leaked_path}\n",
                        encoding="utf-8",
                    )

                findings = boundary.check(repo)
                self._assert_has_finding(
                    findings,
                    code="BND-ABS-PATH",
                    rel_path=rel_target,
                    require_line=True,
                )

    def test_forbidden_paths_tracked_and_unignored(self) -> None:
        repo = self._copy_repo(init_git=True)

        (repo / ".private").mkdir(exist_ok=True)
        (repo / ".private" / "x.json").write_text('{"safe": true}\n', encoding="utf-8")
        self._git(repo, "add", "-f", ".private/x.json")

        (repo / ".remember").mkdir(exist_ok=True)
        (repo / ".remember" / "mem.md").write_text("# Memory\n", encoding="utf-8")
        self._git(repo, "add", "-f", ".remember/mem.md")

        (repo / ".scratch").mkdir(exist_ok=True)
        (repo / ".scratch" / "note.txt").write_text("temp\n", encoding="utf-8")
        self._git(repo, "add", "-f", ".scratch/note.txt")

        (repo / "config" / "secret.local.json").write_text('{"ok": 1}\n', encoding="utf-8")

        findings = boundary.check(repo)
        for forbidden_rel in (
            ".private/x.json",
            ".remember/mem.md",
            ".scratch/note.txt",
            "config/secret.local.json",
        ):
            self._assert_has_finding(findings, code="BND-FORBIDDEN-PATH", rel_path=forbidden_rel)

        self.assertTrue(boundary._match_glob(".private/a/b/c.json", ".private/**"))
        self.assertTrue(boundary._match_glob("__pycache__/x.pyc", "**/__pycache__/**"))
        self.assertTrue(boundary._match_glob("pkg/__pycache__/x.pyc", "**/__pycache__/**"))
        self.assertFalse(boundary._match_glob("config/sub/dev.local.json", "config/*.local.json"))

    def test_artifact_remnants_detection(self) -> None:
        repo = self._copy_repo(init_git=True)

        pycache_dir = repo / "pkg" / "__pycache__"
        pycache_dir.mkdir(parents=True)
        (pycache_dir / "mod.cpython-39.pyc").write_bytes(b"pyc-bytes")
        (repo / "root.pyc").write_bytes(b"pyc-bytes")
        sub_dir = repo / "sub"
        sub_dir.mkdir(parents=True)
        (sub_dir / ".DS_Store").write_bytes(b"ds-bytes")

        findings = boundary.check(repo)
        self._assert_has_finding(findings, code="BND-ARTIFACT", rel_path="pkg/__pycache__")
        self._assert_has_finding(findings, code="BND-ARTIFACT", rel_path="root.pyc")
        self._assert_has_finding(findings, code="BND-ARTIFACT", rel_path="sub/.DS_Store")

    def test_secret_abs_path_and_unicode_escape_bypass_samples(self) -> None:
        secret_samples = (
            ("aws_key", "AKIA" + "0123456789ABCDEF"),
            ("github_pat", "ghp_" + "A" * 36),
            ("sk_key", "sk-" + "a" * 32),
            ("pem_header", "-----BEGIN " + "RSA PRIVATE KEY-----"),
            ("api_key_assign", "api_" + "key" + ' = "' + "S3cr3tValue12345" + '"'),
            (
                "json_unicode_aws",
                '{"k": "' + "\\u0041" + "KIA" + "0123456789ABCDEF" + '"}',
            ),
            (
                "json_unicode_key",
                '{"' + "\\u0061" + "pi_" + "key" + '": "' + "S3cr3tValue12345" + '"}',
            ),
        )
        for label, payload in secret_samples:
            with self.subTest(secret=label):
                repo = self._copy_repo(init_git=False)
                rel = "scripts/sample_leak.txt"
                (repo / rel).write_text("header\n" + payload + "\n", encoding="utf-8")
                findings = boundary.check(repo)
                self._assert_has_finding(
                    findings,
                    code="BND-SECRET",
                    rel_path=rel,
                    require_line=True,
                )

        abs_samples = (
            ("mac_users", "/" + "Users/alice/workspace"),
            ("linux_home", "/" + "home/alice/workspace"),
            ("mac_private_var", "/" + "private/var/tmp/leak"),
            ("win_users", "C:" + "\\Users\\bob\\workspace"),
            (
                "json_unicode_path",
                '{"path": "' + "\\u002f" + "Users" + "\\u002f" + "leak" + '"}',
            ),
        )
        for label, payload in abs_samples:
            with self.subTest(abs_path=label):
                repo = self._copy_repo(init_git=False)
                rel = "scripts/path_leak.txt"
                (repo / rel).write_text("header\n" + payload + "\n", encoding="utf-8")
                findings = boundary.check(repo)
                self._assert_has_finding(
                    findings,
                    code="BND-ABS-PATH",
                    rel_path=rel,
                    require_line=True,
                )

        with self.subTest(unicode_scope="json_unicode_abstract"):
            repo = self._copy_repo(init_git=False)
            rel = "scripts/scope_leak.json"
            encoded_term = '"' + "\\u004a" + "ev" + " AI" + '"'
            (repo / rel).write_text('{\n  "model": ' + encoded_term + "\n}\n", encoding="utf-8")
            findings = boundary.check(repo)
            self._assert_has_finding(
                findings,
                code="BND-JEVAI-SCOPE",
                rel_path=rel,
                require_line=True,
            )

    def test_non_utf8_symlink_and_deleted_tracked_file_do_not_crash(self) -> None:
        repo = self._copy_repo(init_git=True)

        non_utf8_path = repo / "scripts" / "raw_bytes.dat"
        non_utf8_path.write_bytes(b"\xff\xfe\x00" + ("/" + "Users/latin1leak\n").encode("ascii"))

        link_path = repo / "scripts" / "leak_link"
        os.symlink("/" + "Users/symlinkleak", str(link_path))

        tracked_deleted = repo / "scripts" / "temp_tracked.txt"
        tracked_deleted.write_text("tracked\n", encoding="utf-8")
        self._git(repo, "add", "scripts/temp_tracked.txt")
        self._git(repo, "commit", "-m", "track temp")
        tracked_deleted.unlink()

        findings = boundary.check(repo)
        self._assert_has_finding(
            findings,
            code="BND-ABS-PATH",
            rel_path="scripts/raw_bytes.dat",
            require_line=True,
        )
        self._assert_has_finding(
            findings,
            code="BND-ABS-PATH",
            rel_path="scripts/leak_link",
            require_line=True,
        )

    def test_utf16_and_utf32_encodings_are_scanned(self) -> None:
        sample_path = "/" + "Users/encodedleak"
        sample_token = "ghp_" + "B" * 36
        payload = f"header\n{sample_path}\n{sample_token}\n{_ABSTRACT_TERM}\n"
        encodings = ("utf-16", "utf-16-le", "utf-16-be", "utf-32", "utf-32-le", "utf-32-be")

        for enc in encodings:
            with self.subTest(encoding=enc):
                repo = self._copy_repo(init_git=False)
                rel = "scripts/encoded_leak.txt"
                (repo / rel).write_bytes(payload.encode(enc))
                findings = boundary.check(repo)
                self._assert_has_finding(findings, code="BND-ABS-PATH", rel_path=rel, require_line=True)
                self._assert_has_finding(findings, code="BND-SECRET", rel_path=rel, require_line=True)
                self._assert_has_finding(findings, code="BND-JEVAI-SCOPE", rel_path=rel, require_line=True)

    def test_gitignore_mutations(self) -> None:
        base_entries = [".private/", ".remember/", ".scratch/", "__pycache__/", "*.pyc", ".DS_Store"]
        for missing_entry in base_entries:
            with self.subTest(missing=missing_entry):
                repo = self._copy_repo(init_git=False)
                kept = [e for e in base_entries if e != missing_entry]
                (repo / ".gitignore").write_text("\n".join(kept) + "\n", encoding="utf-8")
                findings = boundary.check(repo)
                self._assert_has_finding(findings, code="BND-GITIGNORE", rel_path=".gitignore")

        commented_cases = (
            ("commented_private", ["# .private/", ".remember/", ".scratch/", "__pycache__/", "*.pyc", ".DS_Store"]),
            ("commented_remember", [".private/", "# .remember/", ".scratch/", "__pycache__/", "*.pyc", ".DS_Store"]),
            ("commented_scratch", [".private/", ".remember/", "# .scratch/", "__pycache__/", "*.pyc", ".DS_Store"]),
            ("negated_private_slash", [*base_entries, "!.private/"]),
            ("negated_private_glob", [*base_entries, "!.private/**"]),
            ("negated_private_subfile", [*base_entries, "!.private/foo"]),
            ("negated_remember_slash", [*base_entries, "!.remember/"]),
            ("negated_scratch_slash", [*base_entries, "!.scratch/"]),
            ("negated_pyc", [*base_entries, "!*.pyc"]),
            ("negated_star", [*base_entries, "!*"]),
            ("negated_doublestar", [*base_entries, "!**"]),
            ("negated_dotstar", [*base_entries, "!.*"]),
            ("negated_star_slash", [*base_entries, "!*/"]),
            ("negated_doublestar_slash_star", [*base_entries, "!**/*"]),
        )
        for label, lines in commented_cases:
            with self.subTest(case=label):
                repo = self._copy_repo(init_git=False)
                (repo / ".gitignore").write_text("\n".join(lines) + "\n", encoding="utf-8")
                findings = boundary.check(repo)
                self._assert_has_finding(findings, code="BND-GITIGNORE", rel_path=".gitignore")

        with self.subTest(case="missing_gitignore"):
            repo = self._copy_repo(init_git=False)
            (repo / ".gitignore").unlink()
            findings = boundary.check(repo)
            self._assert_has_finding(findings, code="BND-GITIGNORE", rel_path=".gitignore")

        with self.subTest(case="normalized_forms_pass"):
            repo = self._copy_repo(init_git=False)
            (repo / ".gitignore").write_text(
                "/.private\n/.remember\n.scratch\n__pycache__\n*.pyc\n.DS_Store\n",
                encoding="utf-8",
            )
            findings = boundary.check(repo)
            self.assertFalse(
                any(f.code == "BND-GITIGNORE" for f in findings),
                msg=f"unexpected BND-GITIGNORE: {findings!r}",
            )

        for entry in base_entries:
            for ws_label, prefix in (("leading_space", " "), ("leading_tab", "\t")):
                with self.subTest(case=ws_label, entry=entry):
                    repo = self._copy_repo(init_git=False)
                    mutated = [f"{prefix}{e}" if e == entry else e for e in base_entries]
                    (repo / ".gitignore").write_text("\n".join(mutated) + "\n", encoding="utf-8")
                    findings = boundary.check(repo)
                    self._assert_has_finding(findings, code="BND-GITIGNORE", rel_path=".gitignore")

        for ws_label, bad_first in (
            ("trailing_tab", ".private/\t"),
            ("trailing_escaped_space", ".private/\\ "),
            ("indented_comment_before_rule", " # .private/"),
            ("double_utf8_bom_prefix", "\ufeff\ufeff.private/"),
        ):
            with self.subTest(case=ws_label):
                repo = self._copy_repo(init_git=False)
                mutated = [bad_first, *base_entries[1:]]
                (repo / ".gitignore").write_text("\n".join(mutated) + "\n", encoding="utf-8")
                findings = boundary.check(repo)
                self._assert_has_finding(findings, code="BND-GITIGNORE", rel_path=".gitignore")

        with self.subTest(case="trailing_unescaped_spaces_pass"):
            repo = self._copy_repo(init_git=False)
            lines = [".private/   ", *base_entries[1:]]
            (repo / ".gitignore").write_text("\n".join(lines) + "\n", encoding="utf-8")
            findings = boundary.check(repo)
            self.assertFalse(
                any(f.code == "BND-GITIGNORE" for f in findings),
                msg=f"unexpected BND-GITIGNORE: {findings!r}",
            )

    def test_gitignore_line_endings_bom_and_native_git_parity(self) -> None:
        base_entries = [".private/", ".remember/", ".scratch/", "__pycache__/", "*.pyc", ".DS_Store"]
        encoded_entries = [e.encode("utf-8") for e in base_entries]
        lf_bytes = b"\n".join(encoded_entries) + b"\n"
        crlf_bytes = b"\r\n".join(encoded_entries) + b"\r\n"

        positive_payloads: Tuple[Tuple[str, bytes], ...] = (
            ("lf", lf_bytes),
            ("lf_no_trailing_newline", b"\n".join(encoded_entries)),
            ("crlf", crlf_bytes),
            ("crlf_no_trailing_newline", b"\r\n".join(encoded_entries)),
            ("single_utf8_bom_lf", b"\xef\xbb\xbf" + lf_bytes),
            ("single_utf8_bom_crlf", b"\xef\xbb\xbf" + crlf_bytes),
            ("unrelated_negation_passes", lf_bytes + b"*.log\n!important.log\n"),
        )
        for label, payload in positive_payloads:
            with self.subTest(positive=label):
                repo = self._copy_repo(init_git=False)
                (repo / ".gitignore").write_bytes(payload)
                findings = boundary.check(repo)
                self.assertEqual(
                    findings,
                    [],
                    msg=f"expected 0 findings for {label}, got: {findings!r}",
                )

        with self.subTest(negative="standalone_cr_from_repo_gitignore"):
            repo = self._copy_repo(init_git=False)
            orig_bytes = (repo / ".gitignore").read_bytes()
            cr_mutated = orig_bytes.replace(b"\r\n", b"\n").replace(b"\n", b"\r")
            self.assertNotIn(b"\n", cr_mutated)
            self.assertIn(b"\r", cr_mutated)
            (repo / ".gitignore").write_bytes(cr_mutated)
            findings = boundary.check(repo)
            self._assert_has_finding(findings, code="BND-GITIGNORE", rel_path=".gitignore")

        negative_payloads: Tuple[Tuple[str, bytes], ...] = (
            ("standalone_cr_with_trailing", b"\r".join(encoded_entries) + b"\r"),
            ("standalone_cr_without_trailing", b"\r".join(encoded_entries)),
            (
                "mixed_cr_first_line",
                b".private/\r.remember/\n.scratch/\n__pycache__/\n*.pyc\n.DS_Store\n",
            ),
            ("double_cr_before_lf", b"\r\r\n".join(encoded_entries) + b"\r\r\n"),
            ("vertical_tab_separator", b"\x0b".join(encoded_entries) + b"\n"),
            ("form_feed_separator", b"\x0c".join(encoded_entries) + b"\n"),
            (
                "unicode_line_separator_u2028",
                "\u2028".join(base_entries).encode("utf-8") + b"\n",
            ),
            ("double_utf8_bom", b"\xef\xbb\xbf\xef\xbb\xbf" + lf_bytes),
            (
                "second_line_utf8_bom",
                b".private/\n\xef\xbb\xbf.remember/\n.scratch/\n__pycache__/\n*.pyc\n.DS_Store\n",
            ),
            (
                "embedded_nul_byte",
                b".private/\x00\n.remember/\n.scratch/\n__pycache__/\n*.pyc\n.DS_Store\n",
            ),
            ("utf16_encoded_gitignore", ("\n".join(base_entries) + "\n").encode("utf-16")),
        )
        for label, payload in negative_payloads:
            with self.subTest(negative=label):
                repo = self._copy_repo(init_git=False)
                (repo / ".gitignore").write_bytes(payload)
                findings = boundary.check(repo)
                self._assert_has_finding(findings, code="BND-GITIGNORE", rel_path=".gitignore")

        if shutil.which("git") is not None:
            probe_repo = self._new_dir()
            helpers.init_temp_git_repo(probe_repo, initial_commit=False)
            git_env = helpers._clean_git_env()

            def _git_check_ignore_all(repo_dir: Path, targets: Sequence[str]) -> bool:
                all_ignored = True
                for target in targets:
                    proc = subprocess.run(
                        ["git", "--no-optional-locks", "check-ignore", "--no-index", target],
                        cwd=str(repo_dir),
                        env=git_env,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE,
                        text=True,
                    )
                    self.assertIn(proc.returncode, (0, 1), msg=proc.stderr)
                    if proc.returncode != 0:
                        all_ignored = False
                return all_ignored

            sample_targets = (
                ".private/x.json",
                ".remember/mem.md",
                ".scratch/note.txt",
                "__pycache__/mod.pyc",
                "pkg/__pycache__/probe.txt",
                "sample.pyc",
                ".DS_Store",
            )
            parity_cases: Tuple[Tuple[str, bytes, bool], ...] = (
                ("lf", lf_bytes, True),
                ("crlf", crlf_bytes, True),
                ("standalone_cr", b"\r".join(encoded_entries) + b"\r", False),
                ("single_utf8_bom", b"\xef\xbb\xbf" + lf_bytes, True),
                ("double_utf8_bom", b"\xef\xbb\xbf\xef\xbb\xbf" + lf_bytes, False),
                ("leading_space", b" " + lf_bytes, False),
                ("escaped_negation_private", lf_bytes + b"!\\.private/\n", False),
                ("escaped_dot_after_slash_negation_private", lf_bytes + b"!/\\.private/\n", False),
                ("escaped_negation_pyc", lf_bytes + b"!*\\.pyc\n", False),
                ("escaped_negation_ds_store", lf_bytes + b"!\\.DS_Store\n", False),
                ("pycache_root_glob_only", lf_bytes.replace(b"__pycache__/", b"__pycache__/**"), False),
            )
            for label, payload, expected_ok in parity_cases:
                with self.subTest(git_parity=label):
                    (probe_repo / ".gitignore").write_bytes(payload)
                    git_all_ignored = _git_check_ignore_all(probe_repo, sample_targets)
                    checker_ok = len(boundary._check_gitignore(probe_repo, base_entries)) == 0
                    self.assertEqual(git_all_ignored, expected_ok)
                    self.assertEqual(checker_ok, git_all_ignored)

    def test_gitignore_escaped_negations_and_pycache_depth_regression(self) -> None:
        base_entries = [".private/", ".remember/", ".scratch/", "__pycache__/", "*.pyc", ".DS_Store"]
        # Git treats \/ as a literal escaped slash rather than a path separator (exit 0),
        # while the static parser conservatively rejects !\/.private/ as BND-GITIGNORE.
        regression_cases: Tuple[Tuple[str, List[str], str, int], ...] = (
            ("escaped_negation_private", [*base_entries, r"!\.private/"], ".private/x.json", 1),
            ("escaped_dot_after_slash_negation_private", [*base_entries, r"!/\.private/"], ".private/x.json", 1),
            ("escaped_slash_negation_private", [*base_entries, r"!\/.private/"], ".private/x.json", 0),
            ("escaped_negation_pyc", [*base_entries, r"!*\.pyc"], "sample.pyc", 1),
            ("escaped_negation_ds_store", [*base_entries, r"!\.DS_Store"], ".DS_Store", 1),
            (
                "pycache_root_glob_only",
                ["__pycache__/**" if e == "__pycache__/" else e for e in base_entries],
                "pkg/__pycache__/probe.txt",
                1,
            ),
        )
        has_git = shutil.which("git") is not None
        git_env = helpers._clean_git_env()

        for init_git in (False, True):
            for label, lines, probe_target, expected_git_exit in regression_cases:
                with self.subTest(init_git=init_git, case=label):
                    repo = self._copy_repo(init_git=init_git)
                    (repo / ".gitignore").write_text("\n".join(lines) + "\n", encoding="utf-8")
                    findings = boundary.check(repo)
                    self._assert_has_finding(findings, code="BND-GITIGNORE", rel_path=".gitignore")

                    if init_git and has_git:
                        proc = subprocess.run(
                            ["git", "--no-optional-locks", "check-ignore", "--no-index", probe_target],
                            cwd=str(repo),
                            env=git_env,
                            stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE,
                            text=True,
                        )
                        self.assertIn(proc.returncode, (0, 1), msg=proc.stderr)
                        self.assertEqual(
                            proc.returncode,
                            expected_git_exit,
                            msg=f"unexpected native git exit for {probe_target} under {label}",
                        )

    def test_jev_ai_scope_allow_list_and_missing_terms_behavior(self) -> None:
        with self.subTest(case="allowed_paths_pass"):
            repo = self._copy_repo(init_git=False)
            (repo / "README.md").write_text(f"# Intro\nUses {_ABSTRACT_TERM}.\n", encoding="utf-8")
            (repo / "docs").mkdir(exist_ok=True)
            (repo / "docs" / "architecture.md").write_text(
                f"Model: {_ABSTRACT_TERM}\n",
                encoding="utf-8",
            )
            findings = boundary.check(repo)
            self.assertEqual(findings, [])

        forbidden_targets = (
            "scripts/verify_arch.py",
            "features/dynamic-pruning.feature",
            "fixtures/sample.json",
            "tests/test_boundary.py",
        )
        for rel_target in forbidden_targets:
            with self.subTest(disallowed=rel_target):
                repo = self._copy_repo(init_git=False)
                target_file = repo / rel_target
                target_file.parent.mkdir(parents=True, exist_ok=True)
                if rel_target.endswith(".json"):
                    target_file.write_text(
                        json.dumps({"model": _ABSTRACT_TERM}) + "\n",
                        encoding="utf-8",
                    )
                elif rel_target.endswith(".feature"):
                    target_file.write_text(
                        f"Feature: Scope test\n  # {_ABSTRACT_TERM}\n",
                        encoding="utf-8",
                    )
                else:
                    existing = target_file.read_text(encoding="utf-8") if target_file.exists() else ""
                    target_file.write_text(
                        existing + f"\n# {_ABSTRACT_TERM}\n",
                        encoding="utf-8",
                    )
                findings = boundary.check(repo)
                self._assert_has_finding(
                    findings,
                    code="BND-JEVAI-SCOPE",
                    rel_path=rel_target,
                    require_line=True,
                )

        with self.subTest(case="missing_terms_json_skips_scope_check"):
            repo = self._copy_repo(init_git=False)
            (repo / "config" / "terms.json").unlink()
            (repo / "scripts" / "extra.py").write_text(
                f"# {_ABSTRACT_TERM}\n",
                encoding="utf-8",
            )
            findings = boundary.check(repo)
            self.assertFalse(
                any(f.code in ("BND-JEVAI-SCOPE", "BND-CONFIG") for f in findings),
                msg=f"expected no BND-JEVAI-SCOPE or BND-CONFIG when terms.json absent: {findings!r}",
            )

        with self.subTest(case="corrupt_terms_json_reports_bnd_config"):
            repo = self._copy_repo(init_git=False)
            (repo / "config" / "terms.json").write_text('{"model_mapping": {"abstract": ""}}\n', encoding="utf-8")
            findings = boundary.check(repo)
            self._assert_has_finding(findings, code="BND-CONFIG", rel_path="config/terms.json")

    def test_public_boundary_config_mutations(self) -> None:
        cfg_rel = "config/public_boundary.json"

        with self.subTest(case="missing_config"):
            repo = self._copy_repo(init_git=False)
            (repo / cfg_rel).unlink()
            findings = boundary.check(repo)
            self._assert_has_finding(findings, code="BND-CONFIG", rel_path=cfg_rel)

        with self.subTest(case="malformed_json"):
            repo = self._copy_repo(init_git=False)
            (repo / cfg_rel).write_text("{broken", encoding="utf-8")
            findings = boundary.check(repo)
            self._assert_has_finding(findings, code="BND-CONFIG", rel_path=cfg_rel)

        with self.subTest(case="duplicate_json_key"):
            repo = self._copy_repo(init_git=False)
            base_text = (repo / cfg_rel).read_text(encoding="utf-8")
            dup_text = base_text.rstrip()[:-1] + ',\n  "forbidden_path_globs": []\n}\n'
            (repo / cfg_rel).write_text(dup_text, encoding="utf-8")
            findings = boundary.check(repo)
            self._assert_has_finding(findings, code="BND-CONFIG", rel_path=cfg_rel)

        def _mutate_cfg(mutator: object) -> List[Finding]:
            repo = self._copy_repo(init_git=False)
            cfg_path = repo / cfg_rel
            data: Dict[str, object] = json.loads(cfg_path.read_text(encoding="utf-8"))
            mutator(data)  # type: ignore[operator]
            cfg_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
            return boundary.check(repo)

        with self.subTest(case="unknown_exemption_key"):
            findings = _mutate_cfg(lambda d: d.update({"exclude_paths": ["scripts/**"]}))
            self._assert_has_finding(findings, code="BND-CONFIG", rel_path=cfg_rel)

        with self.subTest(case="unknown_term_scan_exclude_key"):
            findings = _mutate_cfg(lambda d: d.update({"term_scan_exclude_paths": ["scripts/**"]}))
            self._assert_has_finding(findings, code="BND-CONFIG", rel_path=cfg_rel)

        with self.subTest(case="wrong_schema_version"):
            findings = _mutate_cfg(lambda d: d.update({"schema_version": 2}))
            self._assert_has_finding(findings, code="BND-CONFIG", rel_path=cfg_rel)

        with self.subTest(case="reduced_forbidden_path_globs"):
            findings = _mutate_cfg(lambda d: d["forbidden_path_globs"].pop(0))
            self._assert_has_finding(findings, code="BND-CONFIG", rel_path=cfg_rel)

        with self.subTest(case="extra_forbidden_path_glob_eighth_rule"):
            findings = _mutate_cfg(lambda d: d["forbidden_path_globs"].append("extra/**"))
            self._assert_has_finding(findings, code="BND-CONFIG", rel_path=cfg_rel)

        with self.subTest(case="duplicate_forbidden_path_glob"):
            findings = _mutate_cfg(lambda d: d["forbidden_path_globs"].append(".private/**"))
            self._assert_has_finding(findings, code="BND-CONFIG", rel_path=cfg_rel)

        with self.subTest(case="expanded_jev_ai_allowed_globs_cannot_bypass_scope"):
            repo = self._copy_repo(init_git=False)
            cfg_path = repo / cfg_rel
            data: Dict[str, object] = json.loads(cfg_path.read_text(encoding="utf-8"))
            allowed_list = list(data["jev_ai_allowed_globs"])  # type: ignore[arg-type]
            allowed_list.append("scripts/**")
            data["jev_ai_allowed_globs"] = allowed_list
            cfg_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")

            verify_path = repo / "scripts" / "verify_arch.py"
            verify_path.write_text(
                verify_path.read_text(encoding="utf-8") + f"\n# {_ABSTRACT_TERM}\n",
                encoding="utf-8",
            )
            findings = boundary.check(repo)
            self._assert_has_finding(findings, code="BND-CONFIG", rel_path=cfg_rel)
            self._assert_has_finding(
                findings,
                code="BND-JEVAI-SCOPE",
                rel_path="scripts/verify_arch.py",
                require_line=True,
            )

        with self.subTest(case="reduced_jev_ai_allowed_globs"):
            findings = _mutate_cfg(lambda d: d["jev_ai_allowed_globs"].pop(0))
            self._assert_has_finding(findings, code="BND-CONFIG", rel_path=cfg_rel)

        with self.subTest(case="duplicate_jev_ai_allowed_globs"):
            findings = _mutate_cfg(lambda d: d["jev_ai_allowed_globs"].append("README.md"))
            self._assert_has_finding(findings, code="BND-CONFIG", rel_path=cfg_rel)

        with self.subTest(case="reduced_required_gitignore_entries"):
            findings = _mutate_cfg(lambda d: d["required_gitignore_entries"].pop(0))
            self._assert_has_finding(findings, code="BND-CONFIG", rel_path=cfg_rel)

        with self.subTest(case="invalid_regex"):
            findings = _mutate_cfg(lambda d: d["abs_path_patterns"].append("[unclosed"))
            self._assert_has_finding(findings, code="BND-CONFIG", rel_path=cfg_rel)

        with self.subTest(case="overflow_regex_abs_path"):
            findings = _mutate_cfg(lambda d: d["abs_path_patterns"].append("a{99999999999999999999}"))
            self._assert_has_finding(findings, code="BND-CONFIG", rel_path=cfg_rel)

        with self.subTest(case="overflow_regex_secret"):
            findings = _mutate_cfg(lambda d: d["secret_patterns"].append("a{99999999999999999999}"))
            self._assert_has_finding(findings, code="BND-CONFIG", rel_path=cfg_rel)

        with self.subTest(case="empty_regex"):
            findings = _mutate_cfg(lambda d: d["secret_patterns"].append(""))
            self._assert_has_finding(findings, code="BND-CONFIG", rel_path=cfg_rel)

        with self.subTest(case="secret_in_unknown_json_key_not_echoed"):
            val_unknown = "ghp_" + "A" * 36
            repo = self._copy_repo(init_git=False)
            cfg_path = repo / cfg_rel
            base_text = cfg_path.read_text(encoding="utf-8")
            injected = base_text.rstrip()[:-1] + f',\n  "{val_unknown}": "x"\n}}\n'
            cfg_path.write_text(injected, encoding="utf-8")
            findings = boundary.check(repo)
            self._assert_has_finding(findings, code="BND-CONFIG", rel_path=cfg_rel)
            self._assert_has_finding(findings, code="BND-SECRET", rel_path=cfg_rel, require_line=True)
            serialized = json.dumps(
                [{"code": f.code, "path": f.path, "message": f.message, "line": f.line} for f in findings]
            )
            for finding in findings:
                self.assertNotIn(val_unknown, finding.message)
            self.assertNotIn(val_unknown, serialized)

        with self.subTest(case="secret_in_duplicate_json_key_not_echoed"):
            val_dup = "AKIA" + "0" * 16
            repo = self._copy_repo(init_git=False)
            cfg_path = repo / cfg_rel
            base_text = cfg_path.read_text(encoding="utf-8")
            injected = base_text.rstrip()[:-1] + f',\n  "{val_dup}": 1,\n  "{val_dup}": 2\n}}\n'
            cfg_path.write_text(injected, encoding="utf-8")
            findings = boundary.check(repo)
            self._assert_has_finding(findings, code="BND-CONFIG", rel_path=cfg_rel)
            self._assert_has_finding(findings, code="BND-SECRET", rel_path=cfg_rel, require_line=True)
            serialized = json.dumps(
                [{"code": f.code, "path": f.path, "message": f.message, "line": f.line} for f in findings]
            )
            for finding in findings:
                self.assertNotIn(val_dup, finding.message)
            self.assertNotIn(val_dup, serialized)

        with self.subTest(case="secret_in_unknown_and_duplicate_json_keys_not_echoed"):
            val_unknown = "ghp_" + "A" * 36
            val_dup = "AKIA" + "0" * 16
            repo = self._copy_repo(init_git=False)
            cfg_path = repo / cfg_rel
            base_text = cfg_path.read_text(encoding="utf-8")
            injected = (
                base_text.rstrip()[:-1]
                + f',\n  "{val_unknown}": "x"'
                + f',\n  "{val_dup}": 1'
                + f',\n  "{val_dup}": 2\n}}\n'
            )
            cfg_path.write_text(injected, encoding="utf-8")
            findings = boundary.check(repo)
            self._assert_has_finding(findings, code="BND-CONFIG", rel_path=cfg_rel)
            self._assert_has_finding(findings, code="BND-SECRET", rel_path=cfg_rel, require_line=True)
            serialized = json.dumps(
                [{"code": f.code, "path": f.path, "message": f.message, "line": f.line} for f in findings]
            )
            for finding in findings:
                self.assertNotIn(val_unknown, finding.message)
                self.assertNotIn(val_dup, finding.message)
            self.assertNotIn(val_unknown, serialized)
            self.assertNotIn(val_dup, serialized)

        with self.subTest(case="weakened_abs_path_patterns_retains_baseline"):
            repo = self._copy_repo(init_git=False)
            cfg_path = repo / cfg_rel
            data = json.loads(cfg_path.read_text(encoding="utf-8"))
            orig_abs = list(data["abs_path_patterns"])
            filtered_abs = [p for p in orig_abs if "[/]users" not in p]
            self.assertLess(len(filtered_abs), len(orig_abs))
            data["abs_path_patterns"] = filtered_abs
            cfg_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")

            leak_rel = "scripts/weakened_abs_leak.txt"
            (repo / leak_rel).write_text("path=" + "/" + "Users/leak\n", encoding="utf-8")
            findings = boundary.check(repo)
            self._assert_has_finding(
                findings,
                code="BND-ABS-PATH",
                rel_path=leak_rel,
                require_line=True,
            )

        with self.subTest(case="weakened_secret_patterns_retains_baseline"):
            repo = self._copy_repo(init_git=False)
            cfg_path = repo / cfg_rel
            data = json.loads(cfg_path.read_text(encoding="utf-8"))
            orig_secrets = list(data["secret_patterns"])
            filtered_secrets = [p for p in orig_secrets if "gh[pousr]" not in p]
            self.assertLess(len(filtered_secrets), len(orig_secrets))
            data["secret_patterns"] = filtered_secrets
            cfg_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")

            leak_rel = "scripts/weakened_secret_leak.txt"
            (repo / leak_rel).write_text("ghp_" + "B" * 36 + "\n", encoding="utf-8")
            findings = boundary.check(repo)
            self._assert_has_finding(
                findings,
                code="BND-SECRET",
                rel_path=leak_rel,
                require_line=True,
            )


if __name__ == "__main__":
    unittest.main()
