from __future__ import annotations

# Unit tests for archcheck.common and tests.helpers.

import configparser
import dataclasses
import json
import os
import re
import subprocess
import unittest
from pathlib import Path
from typing import List
from unittest import mock

import helpers  # noqa: F401
from archcheck.common import (
    Finding,
    git_is_dirty,
    is_git_repo,
    iter_artifact_remnants,
    iter_worktree_unignored_files,
    list_git_tracked_files,
    load_json,
)


class CommonTests(unittest.TestCase):
    """Verify git queries, file enumeration contracts, and JSON loading."""

    def setUp(self) -> None:
        self.scratch_dirs: List[Path] = []

    def tearDown(self) -> None:
        for directory in reversed(self.scratch_dirs):
            helpers.cleanup_scratch_dir(directory)

    def _new_dir(self) -> Path:
        path = helpers.make_scratch_dir(prefix="common-")
        self.scratch_dirs.append(path)
        return path

    def test_finding_is_frozen_dataclass(self) -> None:
        finding = Finding(code="BND-TEST", path="README.md", message="sample", line=3)
        self.assertEqual(finding.code, "BND-TEST")
        self.assertEqual(finding.path, "README.md")
        self.assertEqual(finding.line, 3)
        with self.assertRaises(dataclasses.FrozenInstanceError):
            finding.code = "OTHER"  # type: ignore[misc]

    def test_non_git_dir_returns_empty_tracked_files(self) -> None:
        non_git = self._new_dir()
        (non_git / "README.md").write_text("hello\n", encoding="utf-8")
        self.assertFalse(is_git_repo(non_git))
        self.assertEqual(list_git_tracked_files(non_git), [])

    def test_enumeration_differences_for_forced_private_ignore_and_remnants(self) -> None:
        repo = self._new_dir()
        (repo / ".gitignore").write_text(
            "# comment\n.private/\n__pycache__/\n*.pyc\n.DS_Store\nignored_dir/\n*.log\n",
            encoding="utf-8",
        )
        (repo / "README.md").write_text("# Title\n", encoding="utf-8")
        (repo / "ignored.log").write_text("noise\n", encoding="utf-8")
        (repo / "ignored_dir").mkdir()
        (repo / "ignored_dir" / "note.txt").write_text("ignored\n", encoding="utf-8")
        (repo / ".private").mkdir()
        (repo / ".private" / "x.json").write_text('{"secret": true}\n', encoding="utf-8")
        (repo / ".remember").mkdir()
        (repo / ".remember" / "mem.md").write_text("memory\n", encoding="utf-8")
        (repo / "pkg").mkdir()
        (repo / "pkg" / "mod.py").write_text("x = 1\n", encoding="utf-8")
        (repo / "pkg" / "__pycache__").mkdir()
        (repo / "pkg" / "__pycache__" / "mod.cpython-39.pyc").write_bytes(b"pyc")
        (repo / "pkg" / "orphan.pyc").write_bytes(b"pyc")
        (repo / ".DS_Store").write_bytes(b"ds")

        helpers.init_temp_git_repo(repo, initial_commit=True)
        clean_env = helpers._clean_git_env()
        subprocess.run(
            ["git", "add", "-f", ".private/x.json"],
            cwd=str(repo),
            env=clean_env,
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        subprocess.run(
            ["git", "commit", "-m", "force track private"],
            cwd=str(repo),
            env=clean_env,
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )

        tracked = list_git_tracked_files(repo)
        self.assertIn(".private/x.json", tracked)
        self.assertIn("README.md", tracked)
        self.assertIn("pkg/mod.py", tracked)
        self.assertNotIn("ignored.log", tracked)

        unignored = iter_worktree_unignored_files(repo)
        self.assertIn(".gitignore", unignored)
        self.assertIn("README.md", unignored)
        self.assertIn("pkg/mod.py", unignored)
        self.assertNotIn(".private/x.json", unignored)
        self.assertNotIn(".remember/mem.md", unignored)
        self.assertNotIn("ignored.log", unignored)
        self.assertNotIn("ignored_dir/note.txt", unignored)
        self.assertFalse(any("__pycache__" in item for item in unignored))
        self.assertFalse(any(item.endswith(".pyc") for item in unignored))
        self.assertNotIn(".DS_Store", unignored)

        remnants = iter_artifact_remnants(repo)
        self.assertIn(".DS_Store", remnants)
        self.assertIn("pkg/orphan.pyc", remnants)
        self.assertTrue(any("__pycache__" in item for item in remnants))

    def test_git_is_dirty_transitions(self) -> None:
        repo = self._new_dir()
        (repo / "README.md").write_text("clean\n", encoding="utf-8")
        helpers.init_temp_git_repo(repo, initial_commit=True)

        self.assertTrue(is_git_repo(repo))
        self.assertFalse(git_is_dirty(repo))

        (repo / "untracked.txt").write_text("dirty\n", encoding="utf-8")
        self.assertTrue(git_is_dirty(repo))

    def test_load_json_valid_missing_and_malformed(self) -> None:
        root = self._new_dir()
        valid_path = root / "valid.json"
        valid_path.write_text('{"ok": 1}', encoding="utf-8")
        data, findings = load_json(valid_path, check_code="CFG-JSON", root=root)
        self.assertEqual(data, {"ok": 1})
        self.assertEqual(findings, [])

        missing_path = root / "missing.json"
        data_missing, findings_missing = load_json(
            missing_path, check_code="CFG-JSON", root=root
        )
        self.assertIsNone(data_missing)
        self.assertEqual(len(findings_missing), 1)
        self.assertEqual(findings_missing[0].code, "CFG-JSON")
        self.assertEqual(findings_missing[0].path, "missing.json")

        bad_path = root / "bad.json"
        bad_path.write_text("{bad", encoding="utf-8")
        data_bad, findings_bad = load_json(bad_path, check_code="CFG-JSON", root=root)
        self.assertIsNone(data_bad)
        self.assertEqual(len(findings_bad), 1)
        self.assertEqual(findings_bad[0].code, "CFG-JSON")
        self.assertEqual(findings_bad[0].path, "bad.json")

        for idx, nonfinite in enumerate(("NaN", "Infinity", "-Infinity")):
            nf_path = root / f"nf_{idx}.json"
            nf_path.write_text(f'{{"score": {nonfinite}}}', encoding="utf-8")
            data_nf, findings_nf = load_json(nf_path, check_code="CFG-JSON", root=root)
            self.assertIsNone(data_nf)
            self.assertEqual(len(findings_nf), 1)
            self.assertEqual(findings_nf[0].code, "CFG-JSON")
            self.assertEqual(findings_nf[0].path, f"nf_{idx}.json")

    def test_copy_repo_to_scratch_excludes_private_and_remember(self) -> None:
        source = self._new_dir()
        (source / "README.md").write_text("keep\n", encoding="utf-8")
        (source / ".private").mkdir()
        (source / ".private" / "secret.json").write_text("{}", encoding="utf-8")
        (source / ".remember").mkdir()
        (source / ".remember" / "notes.md").write_text("note", encoding="utf-8")
        (source / "__pycache__").mkdir()
        (source / "__pycache__" / "x.pyc").write_bytes(b"pyc")

        copied = helpers.copy_repo_to_scratch(src_root=source)
        self.scratch_dirs.append(copied)

        self.assertTrue((copied / "README.md").exists())
        self.assertFalse((copied / ".private").exists())
        self.assertFalse((copied / ".remember").exists())
        self.assertFalse((copied / "__pycache__").exists())

    def test_all_python_files_start_with_future_annotations(self) -> None:
        py_files = [
            path for path in iter_worktree_unignored_files(helpers.REPO_ROOT) if path.endswith(".py")
        ]
        self.assertTrue(py_files)
        for rel in py_files:
            lines = (helpers.REPO_ROOT / rel).read_text(encoding="utf-8").splitlines()
            self.assertGreater(len(lines), 0, msg=f"{rel} is empty")
            self.assertEqual(
                lines[0],
                "from __future__ import annotations",
                msg=f"{rel} line 1 mismatch",
            )

    def test_worktree_dot_git_pointer_file_excluded(self) -> None:
        worktree = self._new_dir()
        (worktree / ".git").write_text(
            "gitdir: /tmp/fake-main/.git/worktrees/m1\n",
            encoding="utf-8",
        )
        (worktree / ".private").write_text("secret\n", encoding="utf-8")
        (worktree / ".remember").write_text("memory\n", encoding="utf-8")
        (worktree / ".scratch").write_text("scratch\n", encoding="utf-8")
        (worktree / ".gitignore").write_text(".DS_Store\n", encoding="utf-8")
        (worktree / "README.md").write_text("# Demo\n", encoding="utf-8")
        (worktree / ".DS_Store").write_bytes(b"ds")

        unignored = iter_worktree_unignored_files(worktree)
        self.assertEqual(unignored, [".gitignore", "README.md"])
        self.assertNotIn(".git", unignored)

        remnants = iter_artifact_remnants(worktree)
        self.assertEqual(remnants, [".DS_Store"])
        self.assertNotIn(".git", remnants)

        repo_unignored = iter_worktree_unignored_files(helpers.REPO_ROOT)
        self.assertNotIn(".git", repo_unignored)
        repo_remnants = iter_artifact_remnants(helpers.REPO_ROOT)
        self.assertNotIn(".git", repo_remnants)

    def test_public_boundary_patterns_and_zero_hits_on_m1_files(self) -> None:
        cfg_path = helpers.REPO_ROOT / "config" / "public_boundary.json"
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        abs_regexes = [re.compile(pat) for pat in cfg["abs_path_patterns"]]
        secret_regexes = [re.compile(pat) for pat in cfg["secret_patterns"]]

        json_secret_sample = json.dumps({"api_" + "key": "X" * 24})
        self.assertTrue(any(rx.search(json_secret_sample) for rx in secret_regexes))
        token_sample = json.dumps({"token": "Y" * 24})
        self.assertTrue(any(rx.search(token_sample) for rx in secret_regexes))
        special_pwd_json = json.dumps({"pass" + "word": "X" * 12 + "!" + "X" * 11})
        self.assertTrue(any(rx.search(special_pwd_json) for rx in secret_regexes))
        quote_pwd_json = json.dumps({"pass" + "word": "Pass'word\"!123456"})
        self.assertTrue(any(rx.search(quote_pwd_json) for rx in secret_regexes))
        unquoted_pwd = "pass" + "word=" + "X" * 12 + "!" + "X" * 11
        self.assertTrue(any(rx.search(unquoted_pwd) for rx in secret_regexes))
        basic_auth_url = "https://" + "svc_user:S3cr3t!Pass@example.com/v1"
        self.assertTrue(any(rx.search(basic_auth_url) for rx in secret_regexes))

        for cred_key in (
            "access_" + "token",
            "service_access_" + "token",
            "pass" + "word",
            "GITHUB_" + "TOKEN",
        ):
            for length in (1, 6, 11, 24):
                val = ("X!9aB2#" * 4)[:length]
                kv_sample = f"{cred_key}={val}"
                json_sample = json.dumps({cred_key: val})
                self.assertTrue(
                    any(rx.search(kv_sample) for rx in secret_regexes),
                    msg=f"missed kv credential {cred_key} len={length}",
                )
                self.assertTrue(
                    any(rx.search(json_sample) for rx in secret_regexes),
                    msg=f"missed json credential {cred_key} len={length}",
                )

        for prefix in ("false-", "none.", "true!", "null@", "none,", "null,", "abc\\", "p'q", "=", "==", "x="):
            val = prefix + "Synthetic9!"
            for cred_key in ("pass" + "word", "DB_" + "PASS" + "WORD", "access_" + "token"):
                kv_sample = f"{cred_key}={val}"
                export_sample = f"export {cred_key}={val}"
                yaml_sample = f"{cred_key}: {val}"
                squote_sample = f"{cred_key}='{val.replace(chr(39), '')}'"
                json_sample = json.dumps({cred_key: val})
                self.assertTrue(
                    any(rx.search(kv_sample) for rx in secret_regexes),
                    msg=f"missed kv {cred_key}={val}",
                )
                self.assertTrue(
                    any(rx.search(export_sample) for rx in secret_regexes),
                    msg=f"missed export {export_sample}",
                )
                self.assertTrue(
                    any(rx.search(yaml_sample) for rx in secret_regexes),
                    msg=f"missed yaml {cred_key}: {val}",
                )
                self.assertTrue(
                    any(rx.search(squote_sample) for rx in secret_regexes),
                    msg=f"missed single-quoted {squote_sample}",
                )
                self.assertTrue(
                    any(rx.search(json_sample) for rx in secret_regexes),
                    msg=f"missed json {cred_key}={val}",
                )

        extra_secret_samples = [
            "export DB_" + "PASS" + "WORD=$'Synthetic9!'",
            "export DB_" + "PASS" + 'WORD=="Synthetic9!"',
            "DB_" + "PASS" + 'WORD=""Synthetic9!',
            "--pass" + "word==Synthetic9!",
            "pass" + "word: null,",
            "{user: demo, pass" + "word: Synthetic9!}",
            '{\n  "pass' + 'word":\n    "Synthetic9!"\n}',
            "github_" + "token: Synthetic9!",
            "token: " + "Synthetic9!",
            "token=" + "Synthetic9!",
            "pass" + "word = Synthetic9!",
            "eyJhbGciOiJIUzI1NiJ9." + "eyJzdWIiOiIxMjM0NTY3ODkwIn0",
            "hf_" + "A" * 24,
            "AIza" + "B" * 35,
        ]
        for sample in extra_secret_samples:
            self.assertTrue(
                any(rx.search(sample) for rx in secret_regexes),
                msg=f"missed extra secret sample: {sample}",
            )

        naming_variant_keys = (
            "pass" + "word",
            "DB_" + "PASS" + "WORD",
            "db" + "Pass" + "word",
            "access_" + "token",
            "access" + "Token",
            "serviceAccess" + "Token",
            "refresh" + "Token",
            "client_" + "secret",
            "client" + "Secret",
            "api" + "Key",
            "openaiApi" + "Key",
            "private" + "Key",
            "sshPrivate" + "Key",
            "secret" + "Key",
            "awsSecretAccess" + "Key",
            "github" + "Token",
            "sec" + "ret",
            "token",
        )
        json_seps = (": ", ":\n  ", ":\n", ":\r\n", ":\n\n  ", "\n:\n", " : ")
        for cred_key in naming_variant_keys:
            for val in ("Synthetic9!", "=Synthetic9!", "null,Synthetic9!"):
                expected_obj = {cred_key: val}
                for sep in json_seps:
                    json_doc = json.dumps(expected_obj, separators=(",", sep))
                    self.assertEqual(json.loads(json_doc), expected_obj)
                    self.assertTrue(
                        any(rx.search(json_doc) for rx in secret_regexes),
                        msg=f"missed json sep={sep!r} key={cred_key}",
                    )

        ini_seps = ("=", " = ", "= ", " =", ":", ": ", " :", " : ", " =\n  ", ":\n  ")
        for cred_key in naming_variant_keys[:-1]:
            for val in ("Synthetic9!", "=Synthetic9!", "null,Synthetic9!"):
                for sep in ini_seps:
                    ini_doc = f"[db]\n{cred_key}{sep}{val}\n"
                    parser = configparser.ConfigParser()
                    parser.read_string(ini_doc)
                    self.assertEqual(parser["db"][cred_key.lower()].strip(), val)
                    self.assertTrue(
                        any(rx.search(ini_doc) for rx in secret_regexes),
                        msg=f"missed ini sep={sep!r} key={cred_key}",
                    )

        upper_win_raw = "C:\\" + "USERS\\demo\\a"
        upper_win_json = json.dumps({"path": upper_win_raw})
        self.assertTrue(any(rx.search(upper_win_raw) for rx in abs_regexes))
        self.assertTrue(any(rx.search(upper_win_json) for rx in abs_regexes))

        non_ascii_users = "/" + "Users/\u6e2c\u8a66/a"
        non_ascii_home = "/" + "home/\u6e2c\u8a66/a"
        non_ascii_win = "C:\\" + "Users\\\u6e2c\u8a66\\a"
        json_win_path = json.dumps({"path": "C:\\" + "Users\\demo\\a"})
        json_non_ascii_win = json.dumps({"path": non_ascii_win})
        slash_win_path = "C:/" + "Users/demo/a"
        self.assertTrue(any(rx.search(non_ascii_users) for rx in abs_regexes))
        self.assertTrue(any(rx.search(non_ascii_home) for rx in abs_regexes))
        self.assertTrue(any(rx.search(non_ascii_win) for rx in abs_regexes))
        self.assertTrue(any(rx.search(json_win_path) for rx in abs_regexes))
        self.assertTrue(any(rx.search(json_non_ascii_win) for rx in abs_regexes))
        self.assertTrue(any(rx.search(slash_win_path) for rx in abs_regexes))

        benign_samples = [
            'token = token.replace("~1", "/").replace("~0", "~")',
            'header_token = "sequenceDiagram"',
            "token = raw_pointer_part",
            'if token == "Scenario Outline":',
            "KEVH_L1_ENABLED=0",
            'KEV_HARNESS_PRIVATE_DIR=""',
            '"$schema": "https://json-schema.org/draft/2020-12/schema"',
            "pass" + "word = None",
            '{"pass' + 'word": null}',
            '{"pass' + 'word": ""}',
            "pass" + "word: null",
            "{user: demo, pass" + "word: null}",
            '{"sec' + 'ret": true}',
            '{"resetPass' + 'word": false}',
            'valid_token = "ok"',
            'validToken = "ok"',
            'headerToken = "sequenceDiagram"',
            json.dumps({"pass" + "word": None, "other": 1}, indent=2),
            "    token: Optional[str] = None,",
            "DB_" + "PASS" + "WORD=${DB_" + "PASS" + "WORD}",
            'DB_' + 'PASS' + 'WORD="${DB_' + 'PASS' + 'WORD}"',
            "pass" + "word == other",
            "if pass" + "word==other:",
            "if a or pass" + "word==other:",
        ]
        for benign in benign_samples:
            for rx in secret_regexes:
                self.assertIsNone(
                    rx.search(benign),
                    msg=f"false positive secret hit on {benign!r}: {rx.pattern}",
                )

        m1_files = [
            ".gitignore",
            "config/public_boundary.json",
            "scripts/verify_arch.py",
            "scripts/archcheck/__init__.py",
            "scripts/archcheck/common.py",
            "tests/helpers.py",
            "tests/test_cli.py",
            "tests/test_common.py",
        ]
        for rel in m1_files:
            text = (helpers.REPO_ROOT / rel).read_text(encoding="utf-8")
            for rx in abs_regexes:
                self.assertIsNone(rx.search(text), msg=f"abs_path hit in {rel}: {rx.pattern}")
            for rx in secret_regexes:
                self.assertIsNone(rx.search(text), msg=f"secret hit in {rel}: {rx.pattern}")

    def test_git_is_dirty_ignores_show_untracked_files_no(self) -> None:
        repo = self._new_dir()
        (repo / "README.md").write_text("clean\n", encoding="utf-8")
        helpers.init_temp_git_repo(repo, initial_commit=True)
        subprocess.run(
            ["git", "config", "status.showUntrackedFiles", "no"],
            cwd=str(repo),
            env=helpers._clean_git_env(),
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        (repo / "hidden_untracked.txt").write_text("dirty\n", encoding="utf-8")
        self.assertTrue(git_is_dirty(repo))

        def fake_status_fail(target_root: Path, args: list, binary: bool = False) -> subprocess.CompletedProcess:
            if args and args[0] == "status":
                return subprocess.CompletedProcess(
                    args=["git", *args],
                    returncode=128,
                    stdout="",
                    stderr="fatal: status error",
                )
            return subprocess.CompletedProcess(
                args=["git", *args],
                returncode=0,
                stdout="true\n",
                stderr="",
            )

        with mock.patch("archcheck.common._run_git_readonly", side_effect=fake_status_fail):
            with self.assertRaises(RuntimeError):
                git_is_dirty(repo)

        def fake_status_oserror(target_root: Path, args: list, binary: bool = False) -> subprocess.CompletedProcess:
            if args and args[0] == "status":
                raise OSError("status spawn failed")
            return subprocess.CompletedProcess(
                args=["git", *args],
                returncode=0,
                stdout="true\n",
                stderr="",
            )

        with mock.patch("archcheck.common._run_git_readonly", side_effect=fake_status_oserror):
            with self.assertRaises(RuntimeError):
                git_is_dirty(repo)

    def test_load_json_never_returns_or_leaks_absolute_paths(self) -> None:
        root = self._new_dir()
        outside = self._new_dir()

        missing_in_root = root / "missing.json"
        data_no_root, findings_no_root = load_json(missing_in_root, check_code="CFG-JSON")
        self.assertIsNone(data_no_root)
        self.assertEqual(len(findings_no_root), 1)
        self.assertFalse(findings_no_root[0].path.startswith("/"))
        self.assertNotIn(":", findings_no_root[0].path)
        self.assertNotIn(str(root), findings_no_root[0].message)

        outside_missing = outside / "outside.json"
        data_outside, findings_outside = load_json(
            outside_missing, check_code="CFG-JSON", root=root
        )
        self.assertIsNone(data_outside)
        self.assertEqual(len(findings_outside), 1)
        self.assertEqual(findings_outside[0].path, "outside.json")
        self.assertNotIn(str(outside), findings_outside[0].message)

        outside_err = outside / "secret.json"
        outside_err.write_text("{}", encoding="utf-8")
        with mock.patch.object(
            Path,
            "read_text",
            side_effect=PermissionError(13, "Permission denied", str(outside_err)),
        ):
            data_err, findings_err = load_json(outside_err, check_code="CFG-JSON", root=root)
        self.assertIsNone(data_err)
        self.assertEqual(len(findings_err), 1)
        self.assertEqual(findings_err[0].path, "secret.json")
        self.assertNotIn(str(outside), findings_err[0].message)

    def test_list_git_tracked_files_raises_on_git_error(self) -> None:
        repo = self._new_dir()
        (repo / "README.md").write_text("clean\n", encoding="utf-8")
        helpers.init_temp_git_repo(repo, initial_commit=True)

        def fake_git(target_root: Path, args: list, binary: bool = False) -> subprocess.CompletedProcess:
            if args and args[0] == "ls-files":
                return subprocess.CompletedProcess(
                    args=["git", *args],
                    returncode=128,
                    stdout=b"",
                    stderr=b"fatal: index error",
                )
            return subprocess.CompletedProcess(
                args=["git", *args],
                returncode=0,
                stdout="true\n",
                stderr="",
            )

        with mock.patch("archcheck.common._run_git_readonly", side_effect=fake_git):
            with self.assertRaises(RuntimeError):
                list_git_tracked_files(repo)

    def test_list_git_tracked_files_preserves_backslashes_without_collision(self) -> None:
        repo = self._new_dir()
        (repo / "README.md").write_text("clean\n", encoding="utf-8")
        helpers.init_temp_git_repo(repo, initial_commit=True)

        real_run_git = subprocess.run

        def fake_git(target_root: Path, args: list, binary: bool = False) -> subprocess.CompletedProcess:
            if args and args[0] == "ls-files":
                return subprocess.CompletedProcess(
                    args=["git", *args],
                    returncode=0,
                    stdout=b"a\\b.txt\x00a/b.txt\x00",
                    stderr=b"",
                )
            cmd = ["git", "--no-optional-locks", "-C", str(target_root), *args]
            return real_run_git(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=not binary,
                encoding=None if binary else "utf-8",
                check=False,
            )

        with mock.patch("archcheck.common._run_git_readonly", side_effect=fake_git):
            tracked = list_git_tracked_files(repo)
        self.assertEqual(tracked, ["a/b.txt", "a\\b.txt"])

    def test_is_git_repo_raises_when_dot_git_exists_but_git_execution_fails(self) -> None:
        repo = self._new_dir()
        (repo / "README.md").write_text("clean\n", encoding="utf-8")
        helpers.init_temp_git_repo(repo, initial_commit=True)

        with mock.patch.dict(os.environ, {"PATH": ""}, clear=False):
            with self.assertRaises(RuntimeError):
                is_git_repo(repo)
            with self.assertRaises(RuntimeError):
                list_git_tracked_files(repo)

        failed_rev_parse = subprocess.CompletedProcess(
            args=["git", "rev-parse", "--is-inside-work-tree"],
            returncode=128,
            stdout="",
            stderr="fatal: not a valid git repository",
        )
        with mock.patch("archcheck.common._run_git_readonly", return_value=failed_rev_parse):
            with self.assertRaises(RuntimeError):
                is_git_repo(repo)

        non_git = self._new_dir()
        with mock.patch.dict(os.environ, {"PATH": ""}, clear=False):
            self.assertFalse(is_git_repo(non_git))
            self.assertEqual(list_git_tracked_files(non_git), [])

    def test_copy_repo_to_scratch_skips_symlinks_to_prevent_external_writes(self) -> None:
        external = self._new_dir()
        ext_file = external / "leak.txt"
        ext_file.write_text("do not dereference or mutate\n", encoding="utf-8")
        source = self._new_dir()
        (source / "README.md").write_text("keep\n", encoding="utf-8")
        os.symlink(str(external), str(source / "alias_dir"))
        os.symlink(str(ext_file), str(source / "alias_file.txt"))
        os.symlink(str(source / "README.md"), str(source / "self_abs_link.md"))

        copied = helpers.copy_repo_to_scratch(src_root=source)
        self.scratch_dirs.append(copied)

        for link_name in ("alias_dir", "alias_file.txt", "self_abs_link.md"):
            copied_entry = copied / link_name
            self.assertFalse(copied_entry.exists(), msg=f"{link_name} should not exist")
            self.assertFalse(copied_entry.is_symlink(), msg=f"{link_name} should not be a symlink")

        (copied / "README.md").write_text("mutated in scratch\n", encoding="utf-8")
        self.assertEqual((source / "README.md").read_text(encoding="utf-8"), "keep\n")
        self.assertEqual(ext_file.read_text(encoding="utf-8"), "do not dereference or mutate\n")

    def test_os_walk_permission_error_propagates_instead_of_silently_skipping(self) -> None:
        root = self._new_dir()

        def fake_walk(top: Path, topdown: bool = True, followlinks: bool = False, onerror: object = None):
            if callable(onerror):
                onerror(PermissionError(13, "Permission denied", str(top)))
            return iter(())

        with mock.patch("archcheck.common.os.walk", side_effect=fake_walk):
            with self.assertRaises(PermissionError):
                iter_worktree_unignored_files(root)
            with self.assertRaises(PermissionError):
                iter_artifact_remnants(root)

    def test_cleanup_scratch_dir_preserves_preexisting_empty_scratch(self) -> None:
        sandbox = self._new_dir()
        fresh_scratch = sandbox / "fresh_scratch"
        with mock.patch.object(helpers, "SCRATCH_ROOT", fresh_scratch):
            created_dir = helpers.make_scratch_dir(prefix="unit-")
            self.assertTrue(fresh_scratch.exists())
            helpers.cleanup_scratch_dir(created_dir)
            self.assertFalse(fresh_scratch.exists())

        existing_scratch = sandbox / "existing_scratch"
        existing_scratch.mkdir()
        with mock.patch.object(helpers, "SCRATCH_ROOT", existing_scratch):
            created_dir2 = helpers.make_scratch_dir(prefix="unit-")
            helpers.cleanup_scratch_dir(created_dir2)
            self.assertTrue(existing_scratch.exists())
            self.assertEqual(list(existing_scratch.iterdir()), [])
            # Idempotent second call when directory is already removed.
            helpers.cleanup_scratch_dir(created_dir2)

    def test_cleanup_scratch_dir_rejects_unowned_dirs_and_symlinks(self) -> None:
        sandbox = self._new_dir()
        scratch_root = sandbox / "scratch_root"
        scratch_root.mkdir()
        unowned_existing = scratch_root / "preexisting_sibling"
        unowned_existing.mkdir()
        sentinel_file = unowned_existing / "keep.txt"
        sentinel_file.write_text("do not delete\n", encoding="utf-8")
        external_dir = sandbox / "external_keep"
        external_dir.mkdir()
        external_file = external_dir / "safe.txt"
        external_file.write_text("safe\n", encoding="utf-8")

        with mock.patch.object(helpers, "SCRATCH_ROOT", scratch_root):
            for forbidden in (
                scratch_root,
                sandbox,
                unowned_existing,
                scratch_root / "never_created",
            ):
                with self.assertRaises(AssertionError):
                    helpers.cleanup_scratch_dir(forbidden)
            self.assertTrue(sentinel_file.is_file())

            owned_then_symlink = helpers.make_scratch_dir(prefix="sym-")
            owned_then_symlink.rmdir()
            os.symlink(str(external_dir), str(owned_then_symlink))
            with self.assertRaises(AssertionError):
                helpers.cleanup_scratch_dir(owned_then_symlink)
            self.assertTrue(external_file.is_file())
            owned_then_symlink.unlink()

            owned_recreated = helpers.make_scratch_dir(prefix="recreated-")
            helpers.cleanup_scratch_dir(owned_recreated)
            self.assertFalse(owned_recreated.exists())
            owned_recreated.mkdir()
            (owned_recreated / "new_unowned.txt").write_text("keep\n", encoding="utf-8")
            with self.assertRaises(AssertionError):
                helpers.cleanup_scratch_dir(owned_recreated)
            self.assertTrue((owned_recreated / "new_unowned.txt").is_file())

            # Replaced BEFORE first cleanup with a different directory inode at the exact same path.
            owned_swapped = helpers.make_scratch_dir(prefix="swapped-")
            moved_aside = sandbox / "moved_original"
            owned_swapped.rename(moved_aside)
            owned_swapped.mkdir()
            swapped_keep = owned_swapped / "must_survive.txt"
            swapped_keep.write_text("unowned replacement\n", encoding="utf-8")
            with self.assertRaises(AssertionError):
                helpers.cleanup_scratch_dir(owned_swapped)
            self.assertTrue(swapped_keep.is_file())
            helpers._ACTIVE_SCRATCH_DIRS.pop(owned_swapped.resolve(), None)

            # copy_repo_to_scratch cleans up created directory if copytree raises.
            before_children = set(scratch_root.iterdir())
            with mock.patch.object(helpers.shutil, "copytree", side_effect=OSError("copy boom")):
                with self.assertRaises(OSError):
                    helpers.copy_repo_to_scratch(src_root=external_dir)
            self.assertEqual(set(scratch_root.iterdir()), before_children)

    def test_gitignore_read_permission_error_propagates(self) -> None:
        root = self._new_dir()
        gi = root / ".gitignore"
        gi.write_text("*.pyc\n", encoding="utf-8")
        orig_read_text = Path.read_text

        def fake_read_text(self_path: Path, *args: object, **kwargs: object) -> str:
            if self_path.resolve() == gi.resolve():
                raise PermissionError(13, "Permission denied", str(self_path))
            return orig_read_text(self_path, *args, **kwargs)  # type: ignore[arg-type]

        with mock.patch.object(Path, "read_text", fake_read_text):
            with self.assertRaises(PermissionError):
                iter_worktree_unignored_files(root)

    def test_temp_git_repo_enforces_generic_author_and_committer_against_caller_env(self) -> None:
        injected_env = {
            "GIT_AUTHOR_NAME": "SyntheticAuthor",
            "GIT_AUTHOR_EMAIL": "synthetic-author@example.invalid",
            "GIT_COMMITTER_NAME": "SyntheticCommitter",
            "GIT_COMMITTER_EMAIL": "synthetic-committer@example.invalid",
            "GIT_CONFIG_COUNT": "2",
            "GIT_CONFIG_KEY_0": "user.name",
            "GIT_CONFIG_VALUE_0": "OverrideName",
            "GIT_CONFIG_KEY_1": "user.email",
            "GIT_CONFIG_VALUE_1": "override@example.invalid",
            "EMAIL": "fallback@example.invalid",
        }
        repo = self._new_dir()
        (repo / "README.md").write_text("identity test\n", encoding="utf-8")
        with mock.patch.dict(os.environ, injected_env, clear=False):
            helpers.init_temp_git_repo(repo, initial_commit=True)
            clean_env = helpers._clean_git_env()
            for role in ("AUTHOR", "COMMITTER"):
                ident = subprocess.check_output(
                    ["git", "var", f"GIT_{role}_IDENT"],
                    cwd=str(repo),
                    env=clean_env,
                    stderr=subprocess.PIPE,
                    text=True,
                )
                self.assertTrue(
                    ident.startswith("test <test@example.com> "),
                    msg=f"unexpected {role} ident: {ident!r}",
                )
            commit_ident = subprocess.check_output(
                ["git", "log", "-1", "--format=%an <%ae>|%cn <%ce>"],
                cwd=str(repo),
                env=clean_env,
                stderr=subprocess.PIPE,
                text=True,
            ).strip()
            self.assertEqual(
                commit_ident,
                "test <test@example.com>|test <test@example.com>",
            )


if __name__ == "__main__":
    unittest.main()
