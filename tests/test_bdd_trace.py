from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Dict, Optional, Sequence, Set

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
TESTS_DIR = Path(__file__).resolve().parent
SCRIPT_PATH = SCRIPTS_DIR / "verify_bdd_trace.py"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

import helpers
from verify_bdd_trace import Finding, main, verify_bdd_trace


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


def _ignore_pycache(_directory: str, names: Sequence[str]) -> Set[str]:
    return {name for name in names if name == "__pycache__" or name.endswith(".pyc")}


def _copy_trace_workspace(dest_root: Path) -> Path:
    (dest_root / "docs").mkdir(parents=True, exist_ok=True)
    shutil.copytree(
        REPO_ROOT / "docs" / "acceptance",
        dest_root / "docs" / "acceptance",
        ignore=_ignore_pycache,
    )
    shutil.copytree(
        REPO_ROOT / "features",
        dest_root / "features",
        ignore=_ignore_pycache,
    )
    shutil.copytree(
        REPO_ROOT / "tests",
        dest_root / "tests",
        ignore=_ignore_pycache,
    )
    return dest_root


def _run_cli(
    cli_args: Sequence[str],
    *,
    cwd: Optional[Path] = None,
) -> subprocess.CompletedProcess:
    env: Dict[str, str] = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return subprocess.run(
        [sys.executable, str(SCRIPT_PATH), *cli_args],
        cwd=str(cwd or REPO_ROOT),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )


class BddTraceCheckerTests(unittest.TestCase):
    """Acceptance tests for scripts/verify_bdd_trace.py (MCTS_S12_4 .. MCTS_S12_6)."""

    def test_MCTS_S12_4_verify_bdd_trace_passes_on_complete_repository(self) -> None:
        _record_source(
            self,
            "MCTS_S12_4",
            "verify verify_bdd_trace API and CLI --root . against complete repository and exit code 2 on invalid CLI arguments",
        )
        findings = verify_bdd_trace(REPO_ROOT)
        proc = _run_cli(["--root", str(REPO_ROOT)])

        # AC-ASSERT: MCTS_S12_4 verify_bdd_trace returns empty findings and CLI --root . exits 0 with PASS and 0 findings
        self.assertEqual(findings, [])
        self.assertIsInstance(Finding("TEST", "tests/test_bdd_trace.py", 1, "ok"), Finding)
        self.assertEqual(proc.returncode, 0, msg=proc.stdout + proc.stderr)
        self.assertIn("PASS", proc.stdout)
        self.assertIn("0 findings", proc.stdout)
        self.assertEqual(proc.stderr, "")

        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            missing_dir = tmp_path / "does-not-exist"
            proc_missing = _run_cli(["--root", str(missing_dir)])
            self.assertEqual(proc_missing.returncode, 2)
            self.assertNotIn("Traceback", proc_missing.stderr)
            self.assertNotIn("Traceback", proc_missing.stdout)
            self.assertTrue(proc_missing.stderr.strip())

            not_a_dir = tmp_path / "file.txt"
            not_a_dir.write_text("x\n", encoding="utf-8")
            proc_file = _run_cli(["--root", str(not_a_dir)])
            self.assertEqual(proc_file.returncode, 2)
            self.assertNotIn("Traceback", proc_file.stderr)
            self.assertTrue(proc_file.stderr.strip())

        proc_unknown = _run_cli(["--unknown-flag"])
        self.assertEqual(proc_unknown.returncode, 2)
        self.assertNotIn("Traceback", proc_unknown.stderr)
        self.assertTrue(proc_unknown.stderr.strip())
        self.assertTrue(callable(main))

        with tempfile.TemporaryDirectory() as tmp_pos_dir:
            tmp_pos_base = Path(tmp_pos_dir)
            for label_pos, snippet_pos in (
                (
                    "reachable_for_continue",
                    "        for _ in (1, 2):\n            continue\n",
                ),
                (
                    "reachable_for_try_return_finally_break",
                    "        for _ in (1,):\n"
                    "            try:\n"
                    "                return\n"
                    "            finally:\n"
                    "                break\n",
                ),
                (
                    "reachable_try_raise_caught_except_pass",
                    "        try:\n"
                    '            raise ValueError("x")\n'
                    "        except ValueError:\n"
                    "            pass\n",
                ),
                (
                    "reachable_with_assert_raises",
                    "        with self.assertRaises(ValueError):\n"
                    '            raise ValueError("x")\n',
                ),
            ):
                ws_pos = _copy_trace_workspace(tmp_pos_base / label_pos)
                cfg_pos = ws_pos / "tests" / "test_engine_config.py"
                cfg_pos_text = cfg_pos.read_text(encoding="utf-8")
                mutated_pos = cfg_pos_text.replace(
                    "        # AC-ASSERT: MCTS_S01_1",
                    snippet_pos + "        # AC-ASSERT: MCTS_S01_1",
                    1,
                )
                self.assertNotEqual(mutated_pos, cfg_pos_text)
                cfg_pos.write_text(mutated_pos, encoding="utf-8")
                proc_pos = _run_cli(["--root", str(ws_pos)])
                self.assertEqual(
                    proc_pos.returncode,
                    0,
                    msg=f"{label_pos}: {proc_pos.stdout}{proc_pos.stderr}",
                )
                self.assertIn("0 findings", proc_pos.stdout)
                self.assertEqual(proc_pos.stderr, "")

    def test_MCTS_S12_5_detects_missing_ac_assert_and_duplicate_or_unregistered_ids(
        self,
    ) -> None:
        _record_source(
            self,
            "MCTS_S12_5",
            "mutate temporary copies for missing AC-ASSERT, duplicate manifest/method IDs, unregistered AC-ASSERT, and removed manifest row",
        )
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_base = Path(tmp_dir)

            # Mutation 1: delete an AC-ASSERT comment inside a test method.
            ws_missing_assert = _copy_trace_workspace(tmp_base / "missing_assert")
            cfg_test = ws_missing_assert / "tests" / "test_engine_config.py"
            cfg_text = cfg_test.read_text(encoding="utf-8")
            mutated_missing = cfg_text.replace(
                "# AC-ASSERT: MCTS_S01_1", "# removed_ac_assert", 1
            )
            self.assertNotEqual(mutated_missing, cfg_text)
            cfg_test.write_text(mutated_missing, encoding="utf-8")
            proc_missing = _run_cli(["--root", str(ws_missing_assert)])
            self.assertEqual(proc_missing.returncode, 1, msg=proc_missing.stderr)
            self.assertNotIn("Traceback", proc_missing.stderr)
            self.assertIn("MCTS_S01_1", proc_missing.stdout)

            # Mutation 2a: duplicate case ID row in .tests.md.
            ws_dup_manifest = _copy_trace_workspace(tmp_base / "dup_manifest")
            manifest_path = (
                ws_dup_manifest / "docs" / "acceptance" / "mcts-engine-p2.tests.md"
            )
            manifest_text = manifest_path.read_text(encoding="utf-8")
            manifest_path.write_text(
                manifest_text
                + "\n| MCTS_S01_2 | test_engine_config.EngineConfigTests::test_MCTS_S01_1_loads_valid_engine_config | tests/test_engine_config.py |\n",
                encoding="utf-8",
            )
            proc_dup_manifest = _run_cli(["--root", str(ws_dup_manifest)])
            self.assertEqual(proc_dup_manifest.returncode, 1, msg=proc_dup_manifest.stderr)
            self.assertNotIn("Traceback", proc_dup_manifest.stderr)
            self.assertIn("MCTS_S01_2", proc_dup_manifest.stdout)

            # Mutation 2b: same AC-ASSERT case ID placed across two distinct test methods.
            ws_dup_method = _copy_trace_workspace(tmp_base / "dup_method")
            cfg_dup_method = ws_dup_method / "tests" / "test_engine_config.py"
            cfg_dup_text = cfg_dup_method.read_text(encoding="utf-8")
            anchor = "    def test_MCTS_S01_1_loads_valid_engine_config(self) -> None:\n"
            self.assertIn(anchor, cfg_dup_text)
            cfg_dup_method.write_text(
                cfg_dup_text.replace(
                    anchor,
                    anchor + "        # AC-ASSERT: MCTS_S01_3 duplicate cross-method assert\n",
                    1,
                ),
                encoding="utf-8",
            )
            proc_dup_method = _run_cli(["--root", str(ws_dup_method)])
            self.assertEqual(proc_dup_method.returncode, 1, msg=proc_dup_method.stderr)
            self.assertNotIn("Traceback", proc_dup_method.stderr)
            self.assertIn("MCTS_S01_3", proc_dup_method.stdout)

            # Mutation 3: insert an unregistered AC-ASSERT ID inside a test method.
            ws_unreg = _copy_trace_workspace(tmp_base / "unregistered_assert")
            cfg_unreg = ws_unreg / "tests" / "test_engine_config.py"
            cfg_unreg_text = cfg_unreg.read_text(encoding="utf-8")
            cfg_unreg.write_text(
                cfg_unreg_text.replace(
                    anchor,
                    anchor + "        # AC-ASSERT: MCTS_S99_1 unregistered case assert\n",
                    1,
                ),
                encoding="utf-8",
            )
            proc_unreg = _run_cli(["--root", str(ws_unreg)])
            self.assertEqual(proc_unreg.returncode, 1, msg=proc_unreg.stderr)
            self.assertNotIn("Traceback", proc_unreg.stderr)
            self.assertIn("MCTS_S99_1", proc_unreg.stdout)

            # Mutation 4: remove an existing case row from .tests.md.
            ws_removed_row = _copy_trace_workspace(tmp_base / "removed_manifest_row")
            manifest_removed = (
                ws_removed_row / "docs" / "acceptance" / "mcts-engine-p2.tests.md"
            )
            kept_lines = [
                line
                for line in manifest_removed.read_text(encoding="utf-8").splitlines()
                if "| MCTS_S01_4 |" not in line
            ]
            manifest_removed.write_text("\n".join(kept_lines) + "\n", encoding="utf-8")
            proc_removed_row = _run_cli(["--root", str(ws_removed_row)])
            # AC-ASSERT: MCTS_S12_5 detects missing AC-ASSERT, duplicate case IDs in manifest or across methods, unregistered AC-ASSERT, and removed manifest rows
            self.assertEqual(
                proc_removed_row.returncode, 1, msg=proc_removed_row.stderr
            )
            self.assertNotIn("Traceback", proc_removed_row.stderr)
            self.assertIn("MCTS_S01_4", proc_removed_row.stdout)

            main_guard = 'if __name__ == "__main__":'

            # Mutation 5a: duplicate same-name empty test method shadowing original method.
            ws_shadow_method = _copy_trace_workspace(tmp_base / "shadow_same_name_method")
            cfg_shadow = ws_shadow_method / "tests" / "test_engine_config.py"
            cfg_shadow_text = cfg_shadow.read_text(encoding="utf-8")
            self.assertIn(main_guard, cfg_shadow_text)
            cfg_shadow.write_text(
                cfg_shadow_text.replace(
                    main_guard,
                    "    def test_MCTS_S01_1_loads_valid_engine_config(self) -> None:\n"
                    "        pass\n\n\n"
                    + main_guard,
                    1,
                ),
                encoding="utf-8",
            )
            proc_shadow_method = _run_cli(["--root", str(ws_shadow_method)])
            self.assertEqual(
                proc_shadow_method.returncode, 1, msg=proc_shadow_method.stderr
            )
            self.assertNotIn("Traceback", proc_shadow_method.stderr)
            self.assertIn("BDD-DUPLICATE-TEST-METHOD", proc_shadow_method.stdout)
            self.assertIn("BDD-SHADOWED-AC-ASSERT", proc_shadow_method.stdout)
            self.assertIn("BDD-MISSING-AC-ASSERT", proc_shadow_method.stdout)
            self.assertIn("MCTS_S01_1", proc_shadow_method.stdout)

            # Mutation 5b: duplicate top-level test class overriding prior class definition.
            ws_dup_class = _copy_trace_workspace(tmp_base / "dup_top_level_class")
            cfg_dup_class = ws_dup_class / "tests" / "test_engine_config.py"
            cfg_dup_class_text = cfg_dup_class.read_text(encoding="utf-8")
            self.assertIn(main_guard, cfg_dup_class_text)
            cfg_dup_class.write_text(
                cfg_dup_class_text.replace(
                    main_guard,
                    "class EngineConfigTests(unittest.TestCase):\n"
                    "    def test_MCTS_S01_1_loads_valid_engine_config(self) -> None:\n"
                    "        pass\n\n\n"
                    + main_guard,
                    1,
                ),
                encoding="utf-8",
            )
            proc_dup_class = _run_cli(["--root", str(ws_dup_class)])
            self.assertEqual(
                proc_dup_class.returncode, 1, msg=proc_dup_class.stderr
            )
            self.assertNotIn("Traceback", proc_dup_class.stderr)
            self.assertIn("BDD-DUPLICATE-TEST-CLASS", proc_dup_class.stdout)
            self.assertIn("BDD-MISSING-AC-ASSERT", proc_dup_class.stdout)

            # Mutation 5c: class-body attribute rebinding overwriting test method.
            ws_rebound = _copy_trace_workspace(tmp_base / "rebound_test_attr")
            cfg_rebound = ws_rebound / "tests" / "test_engine_config.py"
            cfg_rebound_text = cfg_rebound.read_text(encoding="utf-8")
            self.assertIn(main_guard, cfg_rebound_text)
            cfg_rebound.write_text(
                cfg_rebound_text.replace(
                    main_guard,
                    "    test_MCTS_S01_1_loads_valid_engine_config = None\n\n\n"
                    + main_guard,
                    1,
                ),
                encoding="utf-8",
            )
            proc_rebound = _run_cli(["--root", str(ws_rebound)])
            self.assertEqual(proc_rebound.returncode, 1, msg=proc_rebound.stderr)
            self.assertNotIn("Traceback", proc_rebound.stderr)
            self.assertIn("BDD-REBOUND-TEST-ATTR", proc_rebound.stdout)
            self.assertIn("BDD-MISSING-AC-ASSERT", proc_rebound.stdout)

            # Mutation 5d: hiding test* method and AC-ASSERT inside non-toplevel `if False:`.
            ws_if_false = _copy_trace_workspace(tmp_base / "if_false_test_def")
            cfg_if_false = ws_if_false / "tests" / "test_engine_config.py"
            cfg_if_false_text = cfg_if_false.read_text(encoding="utf-8")
            self.assertIn(main_guard, cfg_if_false_text)
            cfg_if_false_mutated = cfg_if_false_text.replace(
                "# AC-ASSERT: MCTS_S01_1", "# moved_to_if_false", 1
            ).replace(
                main_guard,
                "    if False:\n"
                "        def test_MCTS_S01_1_loads_valid_engine_config(self) -> None:\n"
                "            # AC-ASSERT: MCTS_S01_1 hidden inside dead branch\n"
                "            pass\n\n\n"
                + main_guard,
                1,
            )
            cfg_if_false.write_text(cfg_if_false_mutated, encoding="utf-8")
            proc_if_false = _run_cli(["--root", str(ws_if_false)])
            self.assertEqual(proc_if_false.returncode, 1, msg=proc_if_false.stderr)
            self.assertNotIn("Traceback", proc_if_false.stderr)
            self.assertIn("BDD-NON-TOPLEVEL-TEST-DEF", proc_if_false.stdout)
            self.assertIn("BDD-SHADOWED-AC-ASSERT", proc_if_false.stdout)
            self.assertIn("BDD-MISSING-AC-ASSERT", proc_if_false.stdout)

            # Mutation 6a: class-body conditional `if True:` rebinding test method to no-op lambda.
            ws_cond_method = _copy_trace_workspace(tmp_base / "cond_rebind_method")
            cfg_cond_method = ws_cond_method / "tests" / "test_engine_config.py"
            cfg_cond_method_text = cfg_cond_method.read_text(encoding="utf-8")
            self.assertIn(main_guard, cfg_cond_method_text)
            cfg_cond_method.write_text(
                cfg_cond_method_text.replace(
                    main_guard,
                    "    if True:\n"
                    "        test_MCTS_S01_1_loads_valid_engine_config = lambda self: None\n\n\n"
                    + main_guard,
                    1,
                ),
                encoding="utf-8",
            )
            proc_cond_method = _run_cli(["--root", str(ws_cond_method)])
            self.assertEqual(
                proc_cond_method.returncode, 1, msg=proc_cond_method.stderr
            )
            self.assertNotIn("Traceback", proc_cond_method.stderr)
            self.assertIn("BDD-REBOUND-TEST-ATTR", proc_cond_method.stdout)
            self.assertIn("BDD-SHADOWED-AC-ASSERT", proc_cond_method.stdout)
            self.assertIn("BDD-MISSING-AC-ASSERT", proc_cond_method.stdout)
            self.assertIn("MCTS_S01_1", proc_cond_method.stdout)

            # Mutation 6b: class-body loop and walrus rebinding test method.
            ws_walrus_method = _copy_trace_workspace(tmp_base / "walrus_rebind_method")
            cfg_walrus_method = ws_walrus_method / "tests" / "test_engine_config.py"
            cfg_walrus_text = cfg_walrus_method.read_text(encoding="utf-8")
            cfg_walrus_method.write_text(
                cfg_walrus_text.replace(
                    main_guard,
                    "    if (test_MCTS_S01_1_loads_valid_engine_config := (lambda self: None)):\n"
                    "        pass\n\n\n"
                    + main_guard,
                    1,
                ),
                encoding="utf-8",
            )
            proc_walrus_method = _run_cli(["--root", str(ws_walrus_method)])
            self.assertEqual(
                proc_walrus_method.returncode, 1, msg=proc_walrus_method.stderr
            )
            self.assertNotIn("Traceback", proc_walrus_method.stderr)
            self.assertIn("BDD-REBOUND-TEST-ATTR", proc_walrus_method.stdout)
            self.assertIn("BDD-MISSING-AC-ASSERT", proc_walrus_method.stdout)
            self.assertIn("MCTS_S01_1", proc_walrus_method.stdout)

            # Mutation 6c: module-level `if True:` shadowing top-level test class.
            ws_cond_class = _copy_trace_workspace(tmp_base / "cond_shadow_class")
            cfg_cond_class = ws_cond_class / "tests" / "test_engine_config.py"
            cfg_cond_class_text = cfg_cond_class.read_text(encoding="utf-8")
            cfg_cond_class.write_text(
                cfg_cond_class_text.replace(
                    main_guard,
                    "if True:\n    EngineConfigTests = None\n\n\n" + main_guard,
                    1,
                ),
                encoding="utf-8",
            )
            proc_cond_class = _run_cli(["--root", str(ws_cond_class)])
            self.assertEqual(
                proc_cond_class.returncode, 1, msg=proc_cond_class.stderr
            )
            self.assertNotIn("Traceback", proc_cond_class.stderr)
            self.assertIn("BDD-SHADOWED-TEST-CLASS", proc_cond_class.stdout)
            self.assertIn("BDD-SHADOWED-AC-ASSERT", proc_cond_class.stdout)
            self.assertIn("BDD-MISSING-AC-ASSERT", proc_cond_class.stdout)
            self.assertIn("MCTS_S01_1", proc_cond_class.stdout)

            # Mutation 6d: module-level `try ... finally` mutating test class attribute.
            ws_try_attr = _copy_trace_workspace(tmp_base / "try_finally_mutate_attr")
            cfg_try_attr = ws_try_attr / "tests" / "test_engine_config.py"
            cfg_try_attr_text = cfg_try_attr.read_text(encoding="utf-8")
            cfg_try_attr.write_text(
                cfg_try_attr_text.replace(
                    main_guard,
                    "try:\n"
                    "    pass\n"
                    "finally:\n"
                    "    EngineConfigTests.test_MCTS_S01_1_loads_valid_engine_config = lambda self: None\n\n\n"
                    + main_guard,
                    1,
                ),
                encoding="utf-8",
            )
            proc_try_attr = _run_cli(["--root", str(ws_try_attr)])
            self.assertEqual(proc_try_attr.returncode, 1, msg=proc_try_attr.stderr)
            self.assertNotIn("Traceback", proc_try_attr.stderr)
            self.assertIn("BDD-MUTATED-TEST-ATTR", proc_try_attr.stdout)
            self.assertIn("BDD-SHADOWED-AC-ASSERT", proc_try_attr.stdout)
            self.assertIn("BDD-MISSING-AC-ASSERT", proc_try_attr.stdout)
            self.assertIn("MCTS_S01_1", proc_try_attr.stdout)

            # Mutation 6e: module-level `setattr(EngineConfigTests, ...)` and `globals()[...]` mutation.
            ws_setattr = _copy_trace_workspace(tmp_base / "dynamic_setattr_mutation")
            cfg_setattr = ws_setattr / "tests" / "test_engine_config.py"
            cfg_setattr_text = cfg_setattr.read_text(encoding="utf-8")
            cfg_setattr.write_text(
                cfg_setattr_text.replace(
                    main_guard,
                    "if True:\n"
                    '    setattr(EngineConfigTests, "test_MCTS_S01_1_loads_valid_engine_config", lambda self: None)\n\n\n'
                    + main_guard,
                    1,
                ),
                encoding="utf-8",
            )
            proc_setattr = _run_cli(["--root", str(ws_setattr)])
            self.assertEqual(proc_setattr.returncode, 1, msg=proc_setattr.stderr)
            self.assertNotIn("Traceback", proc_setattr.stderr)
            self.assertIn("BDD-DYNAMIC-TEST-MUTATION", proc_setattr.stdout)
            self.assertIn("BDD-MISSING-AC-ASSERT", proc_setattr.stdout)

            ws_globals = _copy_trace_workspace(tmp_base / "dynamic_globals_mutation")
            cfg_globals = ws_globals / "tests" / "test_engine_config.py"
            cfg_globals_text = cfg_globals.read_text(encoding="utf-8")
            cfg_globals.write_text(
                cfg_globals_text.replace(
                    main_guard,
                    'globals()["EngineConfigTests"] = None\n\n\n' + main_guard,
                    1,
                ),
                encoding="utf-8",
            )
            proc_globals = _run_cli(["--root", str(ws_globals)])
            self.assertEqual(proc_globals.returncode, 1, msg=proc_globals.stderr)
            self.assertNotIn("Traceback", proc_globals.stderr)
            self.assertIn("BDD-DYNAMIC-TEST-MUTATION", proc_globals.stdout)
            self.assertIn("BDD-MISSING-AC-ASSERT", proc_globals.stdout)

            # Mutation 6f: decorator wrapping a test method to replace it at runtime.
            ws_decorated = _copy_trace_workspace(tmp_base / "decorated_test_method")
            cfg_decorated = ws_decorated / "tests" / "test_engine_config.py"
            cfg_decorated_text = cfg_decorated.read_text(encoding="utf-8")
            cfg_decorated.write_text(
                cfg_decorated_text.replace(
                    anchor,
                    "    @(lambda _fn: (lambda self: None))\n" + anchor,
                    1,
                ),
                encoding="utf-8",
            )
            proc_decorated = _run_cli(["--root", str(ws_decorated)])
            self.assertEqual(proc_decorated.returncode, 1, msg=proc_decorated.stderr)
            self.assertNotIn("Traceback", proc_decorated.stderr)
            self.assertIn("BDD-DECORATED-TEST-DEF", proc_decorated.stdout)
            self.assertIn("BDD-MISSING-AC-ASSERT", proc_decorated.stdout)
            self.assertIn("MCTS_S01_1", proc_decorated.stdout)

            # Mutation 7a: EngineConfigTests missing unittest.TestCase inheritance (bare class and object base).
            for label_7a, bad_cls_hdr in (
                ("no_base_class", "class EngineConfigTests:"),
                ("object_base_class", "class EngineConfigTests(object):"),
            ):
                ws_non_tc = _copy_trace_workspace(tmp_base / label_7a)
                cfg_non_tc = ws_non_tc / "tests" / "test_engine_config.py"
                cfg_non_tc_text = cfg_non_tc.read_text(encoding="utf-8")
                self.assertIn("class EngineConfigTests(unittest.TestCase):", cfg_non_tc_text)
                cfg_non_tc.write_text(
                    cfg_non_tc_text.replace(
                        "class EngineConfigTests(unittest.TestCase):",
                        bad_cls_hdr,
                        1,
                    ),
                    encoding="utf-8",
                )
                proc_non_tc = _run_cli(["--root", str(ws_non_tc)])
                self.assertEqual(proc_non_tc.returncode, 1, msg=proc_non_tc.stderr)
                self.assertNotIn("Traceback", proc_non_tc.stderr)
                self.assertIn("BDD-NON-TESTCASE-CLASS", proc_non_tc.stdout)
                self.assertIn("BDD-MISSING-AC-ASSERT", proc_non_tc.stdout)

            # Mutation 7b: shadowing `import unittest` with fake object before EngineConfigTests definition.
            ws_fake_u = _copy_trace_workspace(tmp_base / "shadowed_unittest_import")
            cfg_fake_u = ws_fake_u / "tests" / "test_engine_config.py"
            cfg_fake_u_text = cfg_fake_u.read_text(encoding="utf-8")
            cfg_fake_u.write_text(
                cfg_fake_u_text.replace(
                    "class EngineConfigTests(unittest.TestCase):",
                    'unittest = type("Fake", (), {"TestCase": object})\n\n'
                    "class EngineConfigTests(unittest.TestCase):",
                    1,
                ),
                encoding="utf-8",
            )
            proc_fake_u = _run_cli(["--root", str(ws_fake_u)])
            self.assertEqual(proc_fake_u.returncode, 1, msg=proc_fake_u.stderr)
            self.assertNotIn("Traceback", proc_fake_u.stderr)
            self.assertIn("BDD-NON-TESTCASE-CLASS", proc_fake_u.stdout)
            self.assertIn("BDD-MISSING-AC-ASSERT", proc_fake_u.stdout)

            # Mutation 7c: disabling tests via `__unittest_skip__ = True` on class and `self.skipTest(...)` in method.
            ws_cls_skip = _copy_trace_workspace(tmp_base / "class_unittest_skip_attr")
            cfg_cls_skip = ws_cls_skip / "tests" / "test_engine_config.py"
            cfg_cls_skip_text = cfg_cls_skip.read_text(encoding="utf-8")
            cfg_cls_skip.write_text(
                cfg_cls_skip_text.replace(
                    "class EngineConfigTests(unittest.TestCase):\n",
                    "class EngineConfigTests(unittest.TestCase):\n    __unittest_skip__ = True\n",
                    1,
                ),
                encoding="utf-8",
            )
            proc_cls_skip = _run_cli(["--root", str(ws_cls_skip)])
            self.assertEqual(proc_cls_skip.returncode, 1, msg=proc_cls_skip.stderr)
            self.assertNotIn("Traceback", proc_cls_skip.stderr)
            self.assertIn("BDD-SKIPPED-TEST-DEF", proc_cls_skip.stdout)
            self.assertIn("BDD-MISSING-AC-ASSERT", proc_cls_skip.stdout)

            ws_m_skip = _copy_trace_workspace(tmp_base / "method_skip_test_call")
            cfg_m_skip = ws_m_skip / "tests" / "test_engine_config.py"
            cfg_m_skip_text = cfg_m_skip.read_text(encoding="utf-8")
            cfg_m_skip.write_text(
                cfg_m_skip_text.replace(
                    anchor,
                    anchor + '        self.skipTest("disabled")\n',
                    1,
                ),
                encoding="utf-8",
            )
            proc_m_skip = _run_cli(["--root", str(ws_m_skip)])
            self.assertEqual(proc_m_skip.returncode, 1, msg=proc_m_skip.stderr)
            self.assertNotIn("Traceback", proc_m_skip.stderr)
            self.assertIn("BDD-SKIPPED-TEST-DEF", proc_m_skip.stdout)
            self.assertIn("BDD-MISSING-AC-ASSERT", proc_m_skip.stdout)

            # Mutation 7d: `async def` test method, generator test method, and unreachable AC-ASSERT after early return or `if False:`.
            ws_async_m = _copy_trace_workspace(tmp_base / "async_test_method")
            cfg_async_m = ws_async_m / "tests" / "test_engine_config.py"
            cfg_async_m_text = cfg_async_m.read_text(encoding="utf-8")
            cfg_async_m.write_text(
                cfg_async_m_text.replace(
                    anchor,
                    "    async def test_MCTS_S01_1_loads_valid_engine_config(self) -> None:\n",
                    1,
                ),
                encoding="utf-8",
            )
            proc_async_m = _run_cli(["--root", str(ws_async_m)])
            self.assertEqual(proc_async_m.returncode, 1, msg=proc_async_m.stderr)
            self.assertNotIn("Traceback", proc_async_m.stderr)
            self.assertIn("BDD-ASYNC-TEST-METHOD", proc_async_m.stdout)
            self.assertIn("BDD-MISSING-AC-ASSERT", proc_async_m.stdout)

            ws_gen_m = _copy_trace_workspace(tmp_base / "generator_test_method")
            cfg_gen_m = ws_gen_m / "tests" / "test_engine_config.py"
            cfg_gen_m_text = cfg_gen_m.read_text(encoding="utf-8")
            cfg_gen_m.write_text(
                cfg_gen_m_text.replace(
                    anchor,
                    anchor + "        yield None\n",
                    1,
                ),
                encoding="utf-8",
            )
            proc_gen_m = _run_cli(["--root", str(ws_gen_m)])
            self.assertEqual(proc_gen_m.returncode, 1, msg=proc_gen_m.stderr)
            self.assertNotIn("Traceback", proc_gen_m.stderr)
            self.assertIn("BDD-GENERATOR-TEST-METHOD", proc_gen_m.stdout)
            self.assertIn("BDD-MISSING-AC-ASSERT", proc_gen_m.stdout)

            ws_early_ret = _copy_trace_workspace(tmp_base / "early_return_before_assert")
            cfg_early_ret = ws_early_ret / "tests" / "test_engine_config.py"
            cfg_early_ret_text = cfg_early_ret.read_text(encoding="utf-8")
            cfg_early_ret.write_text(
                cfg_early_ret_text.replace(
                    "        # AC-ASSERT: MCTS_S01_1",
                    "        return\n        # AC-ASSERT: MCTS_S01_1",
                    1,
                ),
                encoding="utf-8",
            )
            proc_early_ret = _run_cli(["--root", str(ws_early_ret)])
            self.assertEqual(proc_early_ret.returncode, 1, msg=proc_early_ret.stderr)
            self.assertNotIn("Traceback", proc_early_ret.stderr)
            self.assertIn("BDD-SHADOWED-AC-ASSERT", proc_early_ret.stdout)
            self.assertIn("BDD-MISSING-AC-ASSERT", proc_early_ret.stdout)

            ws_dead_if = _copy_trace_workspace(tmp_base / "dead_if_false_assert")
            cfg_dead_if = ws_dead_if / "tests" / "test_engine_config.py"
            cfg_dead_if_text = cfg_dead_if.read_text(encoding="utf-8")
            cfg_dead_if.write_text(
                cfg_dead_if_text.replace(
                    "        # AC-ASSERT: MCTS_S01_1 load_config returns immutable EngineConfig matching engine-config.schema.json\n",
                    "        if False:\n"
                    "            # AC-ASSERT: MCTS_S01_1 load_config returns immutable EngineConfig matching engine-config.schema.json\n"
                    "            pass\n",
                    1,
                ),
                encoding="utf-8",
            )
            proc_dead_if = _run_cli(["--root", str(ws_dead_if)])
            self.assertEqual(proc_dead_if.returncode, 1, msg=proc_dead_if.stderr)
            self.assertNotIn("Traceback", proc_dead_if.stderr)
            self.assertIn("BDD-SHADOWED-AC-ASSERT", proc_dead_if.stdout)
            self.assertIn("BDD-MISSING-AC-ASSERT", proc_dead_if.stdout)

            # Mutation 8a: unreachable AC-ASSERT after `try: return finally: pass`.
            ws_try_fin_ret = _copy_trace_workspace(tmp_base / "try_finally_return_assert")
            cfg_try_fin = ws_try_fin_ret / "tests" / "test_engine_config.py"
            cfg_try_fin_text = cfg_try_fin.read_text(encoding="utf-8")
            cfg_try_fin.write_text(
                cfg_try_fin_text.replace(
                    "        # AC-ASSERT: MCTS_S01_1",
                    "        try:\n"
                    "            return\n"
                    "        finally:\n"
                    "            pass\n"
                    "        # AC-ASSERT: MCTS_S01_1",
                    1,
                ),
                encoding="utf-8",
            )
            proc_try_fin = _run_cli(["--root", str(ws_try_fin_ret)])
            self.assertEqual(proc_try_fin.returncode, 1, msg=proc_try_fin.stderr)
            self.assertNotIn("Traceback", proc_try_fin.stderr)
            self.assertIn("BDD-SHADOWED-AC-ASSERT", proc_try_fin.stdout)
            self.assertIn("BDD-MISSING-AC-ASSERT", proc_try_fin.stdout)
            self.assertIn("MCTS_S01_1", proc_try_fin.stdout)

            # Mutation 8b: unreachable AC-ASSERT after `try: return except ValueError: return`
            # and `try: return except Exception: pass`.
            for label_8b, snippet_8b in (
                (
                    "try_except_return_assert",
                    "        try:\n"
                    "            return\n"
                    "        except ValueError:\n"
                    "            return\n",
                ),
                (
                    "try_except_pass_nonraising_return_assert",
                    "        try:\n"
                    "            return\n"
                    "        except Exception:\n"
                    "            pass\n",
                ),
            ):
                ws_try_exc = _copy_trace_workspace(tmp_base / label_8b)
                cfg_try_exc = ws_try_exc / "tests" / "test_engine_config.py"
                cfg_try_exc_text = cfg_try_exc.read_text(encoding="utf-8")
                cfg_try_exc.write_text(
                    cfg_try_exc_text.replace(
                        "        # AC-ASSERT: MCTS_S01_1",
                        snippet_8b + "        # AC-ASSERT: MCTS_S01_1",
                        1,
                    ),
                    encoding="utf-8",
                )
                proc_try_exc = _run_cli(["--root", str(ws_try_exc)])
                self.assertEqual(proc_try_exc.returncode, 1, msg=proc_try_exc.stderr)
                self.assertNotIn("Traceback", proc_try_exc.stderr)
                self.assertIn("BDD-SHADOWED-AC-ASSERT", proc_try_exc.stdout)
                self.assertIn("BDD-MISSING-AC-ASSERT", proc_try_exc.stdout)
                self.assertIn("MCTS_S01_1", proc_try_exc.stdout)

            # Mutation 8c: unreachable AC-ASSERT after `while True: return` and `for _ in (1,): return`.
            for label_8c, snippet_8c in (
                (
                    "while_true_return_assert",
                    "        while True:\n            return\n",
                ),
                (
                    "for_nonempty_return_assert",
                    "        for _ in (1,):\n            return\n",
                ),
            ):
                ws_loop_ret = _copy_trace_workspace(tmp_base / label_8c)
                cfg_loop_ret = ws_loop_ret / "tests" / "test_engine_config.py"
                cfg_loop_ret_text = cfg_loop_ret.read_text(encoding="utf-8")
                cfg_loop_ret.write_text(
                    cfg_loop_ret_text.replace(
                        "        # AC-ASSERT: MCTS_S01_1",
                        snippet_8c + "        # AC-ASSERT: MCTS_S01_1",
                        1,
                    ),
                    encoding="utf-8",
                )
                proc_loop_ret = _run_cli(["--root", str(ws_loop_ret)])
                self.assertEqual(proc_loop_ret.returncode, 1, msg=proc_loop_ret.stderr)
                self.assertNotIn("Traceback", proc_loop_ret.stderr)
                self.assertIn("BDD-SHADOWED-AC-ASSERT", proc_loop_ret.stdout)
                self.assertIn("BDD-MISSING-AC-ASSERT", proc_loop_ret.stdout)
                self.assertIn("MCTS_S01_1", proc_loop_ret.stdout)

            # Mutation 9a: unreachable AC-ASSERT after `try: assert True; return except Exception: pass`
            # and static truthy expressions in `assert`.
            for label_9a, snippet_9a in (
                (
                    "try_assert_true_return_except_pass",
                    "        try:\n"
                    "            assert True\n"
                    "            return\n"
                    "        except Exception:\n"
                    "            pass\n",
                ),
                (
                    "try_assert_static_expr_return_except_pass",
                    "        try:\n"
                    "            assert 1 + 1 == 2\n"
                    "            return\n"
                    "        except Exception:\n"
                    "            pass\n",
                ),
            ):
                ws_9a = _copy_trace_workspace(tmp_base / label_9a)
                cfg_9a = ws_9a / "tests" / "test_engine_config.py"
                cfg_9a_text = cfg_9a.read_text(encoding="utf-8")
                cfg_9a.write_text(
                    cfg_9a_text.replace(
                        "        # AC-ASSERT: MCTS_S01_1",
                        snippet_9a + "        # AC-ASSERT: MCTS_S01_1",
                        1,
                    ),
                    encoding="utf-8",
                )
                proc_9a = _run_cli(["--root", str(ws_9a)])
                self.assertEqual(proc_9a.returncode, 1, msg=proc_9a.stderr)
                self.assertNotIn("Traceback", proc_9a.stderr)
                self.assertIn("BDD-SHADOWED-AC-ASSERT", proc_9a.stdout)
                self.assertIn("BDD-MISSING-AC-ASSERT", proc_9a.stdout)
                self.assertIn("MCTS_S01_1", proc_9a.stdout)

            # Mutation 9b: unreachable AC-ASSERT after `with self.subTest(): assert True; return`
            # and `with self.subTest(): self.assertEqual(1, 1); return`.
            for label_9b, snippet_9b in (
                (
                    "with_subtest_assert_true_return",
                    "        with self.subTest():\n"
                    "            assert True\n"
                    "            return\n",
                ),
                (
                    "with_subtest_assert_equal_return",
                    "        with self.subTest():\n"
                    "            self.assertEqual(1, 1)\n"
                    "            return\n",
                ),
            ):
                ws_9b = _copy_trace_workspace(tmp_base / label_9b)
                cfg_9b = ws_9b / "tests" / "test_engine_config.py"
                cfg_9b_text = cfg_9b.read_text(encoding="utf-8")
                cfg_9b.write_text(
                    cfg_9b_text.replace(
                        "        # AC-ASSERT: MCTS_S01_1",
                        snippet_9b + "        # AC-ASSERT: MCTS_S01_1",
                        1,
                    ),
                    encoding="utf-8",
                )
                proc_9b = _run_cli(["--root", str(ws_9b)])
                self.assertEqual(proc_9b.returncode, 1, msg=proc_9b.stderr)
                self.assertNotIn("Traceback", proc_9b.stderr)
                self.assertIn("BDD-SHADOWED-AC-ASSERT", proc_9b.stdout)
                self.assertIn("BDD-MISSING-AC-ASSERT", proc_9b.stdout)
                self.assertIn("MCTS_S01_1", proc_9b.stdout)

    def test_MCTS_S12_6_detects_missing_or_drifted_core_feature_tag_mappings(
        self,
    ) -> None:
        _record_source(
            self,
            "MCTS_S12_6",
            "mutate temporary copies for drifted/missing/duplicated BDD-CORE-TAG comments and feature file or tag count mismatches",
        )
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_base = Path(tmp_dir)

            # Mutation 1a: tamper one BDD-CORE-TAG to a drifted tag name.
            ws_drifted = _copy_trace_workspace(tmp_base / "drifted_tag")
            bdd_file = ws_drifted / "tests" / "test_bdd_scenarios.py"
            bdd_text = bdd_file.read_text(encoding="utf-8")
            self.assertIn("# BDD-CORE-TAG: @core:pruning-topk", bdd_text)
            bdd_file.write_text(
                bdd_text.replace(
                    "# BDD-CORE-TAG: @core:pruning-topk",
                    "# BDD-CORE-TAG: @core:drifted-tag",
                    1,
                ),
                encoding="utf-8",
            )
            proc_drifted = _run_cli(["--root", str(ws_drifted)])
            self.assertEqual(proc_drifted.returncode, 1, msg=proc_drifted.stderr)
            self.assertNotIn("Traceback", proc_drifted.stderr)
            self.assertIn("@core:pruning-topk", proc_drifted.stdout)
            self.assertIn("@core:drifted-tag", proc_drifted.stdout)

            # Mutation 1b: delete one BDD-CORE-TAG comment from test_bdd_scenarios.py.
            ws_missing_tag = _copy_trace_workspace(tmp_base / "missing_tag_comment")
            bdd_missing = ws_missing_tag / "tests" / "test_bdd_scenarios.py"
            bdd_missing.write_text(
                bdd_missing.read_text(encoding="utf-8").replace(
                    "# BDD-CORE-TAG: @core:manual-rollback-env",
                    "# removed core tag marker",
                    1,
                ),
                encoding="utf-8",
            )
            proc_missing_tag = _run_cli(["--root", str(ws_missing_tag)])
            self.assertEqual(
                proc_missing_tag.returncode, 1, msg=proc_missing_tag.stderr
            )
            self.assertNotIn("Traceback", proc_missing_tag.stderr)
            self.assertIn("@core:manual-rollback-env", proc_missing_tag.stdout)

            # Mutation 2: duplicate the same @core:* tag inside test_bdd_scenarios.py.
            ws_dup_tag = _copy_trace_workspace(tmp_base / "duplicate_tag_comment")
            bdd_dup = ws_dup_tag / "tests" / "test_bdd_scenarios.py"
            bdd_dup.write_text(
                bdd_dup.read_text(encoding="utf-8").replace(
                    "# BDD-CORE-TAG: @core:early-stop-goal-reached",
                    "# BDD-CORE-TAG: @core:pruning-topk",
                    1,
                ),
                encoding="utf-8",
            )
            proc_dup_tag = _run_cli(["--root", str(ws_dup_tag)])
            self.assertEqual(proc_dup_tag.returncode, 1, msg=proc_dup_tag.stderr)
            self.assertNotIn("Traceback", proc_dup_tag.stderr)
            self.assertIn("@core:pruning-topk", proc_dup_tag.stdout)

            # Mutation 3a: add a 6th .feature file so feature file count != 5.
            ws_extra_feat = _copy_trace_workspace(tmp_base / "extra_feature")
            (ws_extra_feat / "features" / "extra-sixth.feature").write_text(
                "Feature: Extra Sixth Feature\n  Scenario: Placeholder\n    Given a state\n    Then nothing\n",
                encoding="utf-8",
            )
            proc_extra_feat = _run_cli(["--root", str(ws_extra_feat)])
            self.assertEqual(proc_extra_feat.returncode, 1, msg=proc_extra_feat.stderr)
            self.assertNotIn("Traceback", proc_extra_feat.stderr)
            self.assertIn("5", proc_extra_feat.stdout)

            # Mutation 3b: delete 1 .feature file so feature file count != 5.
            ws_del_feat = _copy_trace_workspace(tmp_base / "deleted_feature")
            (ws_del_feat / "features" / "value-scoring-backpropagation.feature").unlink()
            proc_del_feat = _run_cli(["--root", str(ws_del_feat)])
            self.assertEqual(proc_del_feat.returncode, 1, msg=proc_del_feat.stderr)
            self.assertNotIn("Traceback", proc_del_feat.stderr)
            self.assertIn("5", proc_del_feat.stdout)

            # Mutation 4a: remove a @core:* tag from a .feature file so unique tag count != 9.
            ws_feat_missing_tag = _copy_trace_workspace(tmp_base / "feature_missing_tag")
            feat_score = (
                ws_feat_missing_tag
                / "features"
                / "value-scoring-backpropagation.feature"
            )
            feat_score.write_text(
                feat_score.read_text(encoding="utf-8").replace(
                    "@core:score-backprop-golden\n", "", 1
                ),
                encoding="utf-8",
            )
            proc_feat_missing = _run_cli(["--root", str(ws_feat_missing_tag)])
            self.assertEqual(
                proc_feat_missing.returncode, 1, msg=proc_feat_missing.stderr
            )
            self.assertNotIn("Traceback", proc_feat_missing.stderr)
            self.assertIn("9", proc_feat_missing.stdout)

            # Mutation 4b: duplicate a @core:* tag across .feature files.
            ws_feat_dup_tag = _copy_trace_workspace(tmp_base / "feature_dup_tag")
            feat_dup = (
                ws_feat_dup_tag / "features" / "value-scoring-backpropagation.feature"
            )
            feat_dup.write_text(
                feat_dup.read_text(encoding="utf-8").replace(
                    "@core:score-backprop-golden",
                    "@core:pruning-topk",
                    1,
                ),
                encoding="utf-8",
            )
            proc_feat_dup = _run_cli(["--root", str(ws_feat_dup_tag)])
            # AC-ASSERT: MCTS_S12_6 detects drifted/missing/duplicated BDD-CORE-TAG comments, feature count != 5, and unique core tag count != 9
            self.assertEqual(proc_feat_dup.returncode, 1, msg=proc_feat_dup.stderr)
            self.assertNotIn("Traceback", proc_feat_dup.stderr)
            self.assertIn("@core:pruning-topk", proc_feat_dup.stdout)

            # Mutation 5: duplicate same-name empty test method shadowing @core:pruning-topk.
            ws_shadow_core = _copy_trace_workspace(tmp_base / "shadow_core_tag_method")
            bdd_shadow = ws_shadow_core / "tests" / "test_bdd_scenarios.py"
            bdd_shadow_text = bdd_shadow.read_text(encoding="utf-8")
            main_guard = 'if __name__ == "__main__":'
            self.assertIn(main_guard, bdd_shadow_text)
            bdd_shadow.write_text(
                bdd_shadow_text.replace(
                    main_guard,
                    "    def test_MCTS_S10_1_core_pruning_topk(self) -> None:\n"
                    "        pass\n\n\n"
                    + main_guard,
                    1,
                ),
                encoding="utf-8",
            )
            proc_shadow_core = _run_cli(["--root", str(ws_shadow_core)])
            self.assertEqual(
                proc_shadow_core.returncode, 1, msg=proc_shadow_core.stderr
            )
            self.assertNotIn("Traceback", proc_shadow_core.stderr)
            self.assertIn("BDD-DUPLICATE-TEST-METHOD", proc_shadow_core.stdout)
            self.assertIn("BDD-SHADOWED-CORE-TAG", proc_shadow_core.stdout)
            self.assertIn("BDD-CORE-TAG-MISSING-IN-TESTS", proc_shadow_core.stdout)
            self.assertIn("@core:pruning-topk", proc_shadow_core.stdout)

            # Mutation 6a: conditional `if True:` rebinding test_MCTS_S10_1_core_pruning_topk in CoreBddScenarioTests.
            ws_cond_core = _copy_trace_workspace(tmp_base / "cond_shadow_core_tag")
            bdd_cond_core = ws_cond_core / "tests" / "test_bdd_scenarios.py"
            bdd_cond_core_text = bdd_cond_core.read_text(encoding="utf-8")
            self.assertIn(main_guard, bdd_cond_core_text)
            bdd_cond_core.write_text(
                bdd_cond_core_text.replace(
                    main_guard,
                    "    if True:\n"
                    "        test_MCTS_S10_1_core_pruning_topk = lambda self: None\n\n\n"
                    + main_guard,
                    1,
                ),
                encoding="utf-8",
            )
            proc_cond_core = _run_cli(["--root", str(ws_cond_core)])
            self.assertEqual(
                proc_cond_core.returncode, 1, msg=proc_cond_core.stderr
            )
            self.assertNotIn("Traceback", proc_cond_core.stderr)
            self.assertIn("BDD-REBOUND-TEST-ATTR", proc_cond_core.stdout)
            self.assertIn("BDD-SHADOWED-CORE-TAG", proc_cond_core.stdout)
            self.assertIn("BDD-CORE-TAG-MISSING-IN-TESTS", proc_cond_core.stdout)
            self.assertIn("@core:pruning-topk", proc_cond_core.stdout)

            # Mutation 6b: module-level conditional shadowing of CoreBddScenarioTests.
            ws_cond_core_cls = _copy_trace_workspace(
                tmp_base / "cond_shadow_core_class"
            )
            bdd_cond_cls = ws_cond_core_cls / "tests" / "test_bdd_scenarios.py"
            bdd_cond_cls_text = bdd_cond_cls.read_text(encoding="utf-8")
            bdd_cond_cls.write_text(
                bdd_cond_cls_text.replace(
                    main_guard,
                    "if True:\n    CoreBddScenarioTests = None\n\n\n" + main_guard,
                    1,
                ),
                encoding="utf-8",
            )
            proc_cond_cls = _run_cli(["--root", str(ws_cond_core_cls)])
            self.assertEqual(
                proc_cond_cls.returncode, 1, msg=proc_cond_cls.stderr
            )
            self.assertNotIn("Traceback", proc_cond_cls.stderr)
            self.assertIn("BDD-SHADOWED-TEST-CLASS", proc_cond_cls.stdout)
            self.assertIn("BDD-SHADOWED-CORE-TAG", proc_cond_cls.stdout)
            self.assertIn("BDD-CORE-TAG-MISSING-IN-TESTS", proc_cond_cls.stdout)
            self.assertIn("@core:pruning-topk", proc_cond_cls.stdout)

            # Mutation 7a: CoreBddScenarioTests missing unittest.TestCase inheritance (bare class and object base).
            for label_core_7a, bad_core_hdr in (
                ("core_no_base_class", "class CoreBddScenarioTests:"),
                ("core_object_base_class", "class CoreBddScenarioTests(object):"),
            ):
                ws_core_non_tc = _copy_trace_workspace(tmp_base / label_core_7a)
                bdd_non_tc = ws_core_non_tc / "tests" / "test_bdd_scenarios.py"
                bdd_non_tc_text = bdd_non_tc.read_text(encoding="utf-8")
                self.assertIn(
                    "class CoreBddScenarioTests(unittest.TestCase):",
                    bdd_non_tc_text,
                )
                bdd_non_tc.write_text(
                    bdd_non_tc_text.replace(
                        "class CoreBddScenarioTests(unittest.TestCase):",
                        bad_core_hdr,
                        1,
                    ),
                    encoding="utf-8",
                )
                proc_core_non_tc = _run_cli(["--root", str(ws_core_non_tc)])
                self.assertEqual(
                    proc_core_non_tc.returncode, 1, msg=proc_core_non_tc.stderr
                )
                self.assertNotIn("Traceback", proc_core_non_tc.stderr)
                self.assertIn("BDD-NON-TESTCASE-CLASS", proc_core_non_tc.stdout)
                self.assertIn(
                    "BDD-CORE-TAG-MISSING-IN-TESTS", proc_core_non_tc.stdout
                )

            # Mutation 7b: disabling CoreBddScenarioTests via `__unittest_skip__ = True` and `self.skipTest(...)`.
            ws_core_cls_skip = _copy_trace_workspace(tmp_base / "core_class_skip_attr")
            bdd_cls_skip = ws_core_cls_skip / "tests" / "test_bdd_scenarios.py"
            bdd_cls_skip_text = bdd_cls_skip.read_text(encoding="utf-8")
            bdd_cls_skip.write_text(
                bdd_cls_skip_text.replace(
                    "class CoreBddScenarioTests(unittest.TestCase):\n",
                    "class CoreBddScenarioTests(unittest.TestCase):\n    __unittest_skip__ = True\n",
                    1,
                ),
                encoding="utf-8",
            )
            proc_core_cls_skip = _run_cli(["--root", str(ws_core_cls_skip)])
            self.assertEqual(
                proc_core_cls_skip.returncode, 1, msg=proc_core_cls_skip.stderr
            )
            self.assertNotIn("Traceback", proc_core_cls_skip.stderr)
            self.assertIn("BDD-SKIPPED-TEST-DEF", proc_core_cls_skip.stdout)
            self.assertIn(
                "BDD-CORE-TAG-MISSING-IN-TESTS", proc_core_cls_skip.stdout
            )

            ws_core_m_skip = _copy_trace_workspace(tmp_base / "core_method_skip_call")
            bdd_m_skip = ws_core_m_skip / "tests" / "test_bdd_scenarios.py"
            bdd_m_skip_text = bdd_m_skip.read_text(encoding="utf-8")
            core_m_anchor = "    def test_MCTS_S10_1_core_pruning_topk(self) -> None:\n"
            self.assertIn(core_m_anchor, bdd_m_skip_text)
            bdd_m_skip.write_text(
                bdd_m_skip_text.replace(
                    core_m_anchor,
                    core_m_anchor + '        self.skipTest("disabled")\n',
                    1,
                ),
                encoding="utf-8",
            )
            proc_core_m_skip = _run_cli(["--root", str(ws_core_m_skip)])
            self.assertEqual(
                proc_core_m_skip.returncode, 1, msg=proc_core_m_skip.stderr
            )
            self.assertNotIn("Traceback", proc_core_m_skip.stderr)
            self.assertIn("BDD-SKIPPED-TEST-DEF", proc_core_m_skip.stdout)
            self.assertIn(
                "BDD-CORE-TAG-MISSING-IN-TESTS", proc_core_m_skip.stdout
            )

            # Mutation 8a: unreachable BDD-CORE-TAG and AC-ASSERT after `try: return finally: pass`
            # and `try: return except Exception: pass` in CoreBddScenarioTests.
            for label_core_8a, snippet_core_8a in (
                (
                    "core_try_finally_return",
                    "        try:\n"
                    "            return\n"
                    "        finally:\n"
                    "            pass\n",
                ),
                (
                    "core_try_except_pass_return",
                    "        try:\n"
                    "            return\n"
                    "        except Exception:\n"
                    "            pass\n",
                ),
            ):
                ws_core_try = _copy_trace_workspace(tmp_base / label_core_8a)
                bdd_core_try = ws_core_try / "tests" / "test_bdd_scenarios.py"
                bdd_core_try_text = bdd_core_try.read_text(encoding="utf-8")
                self.assertIn(core_m_anchor, bdd_core_try_text)
                bdd_core_try.write_text(
                    bdd_core_try_text.replace(
                        core_m_anchor,
                        core_m_anchor + snippet_core_8a,
                        1,
                    ),
                    encoding="utf-8",
                )
                proc_core_try = _run_cli(["--root", str(ws_core_try)])
                self.assertEqual(
                    proc_core_try.returncode, 1, msg=proc_core_try.stderr
                )
                self.assertNotIn("Traceback", proc_core_try.stderr)
                self.assertIn("BDD-SHADOWED-CORE-TAG", proc_core_try.stdout)
                self.assertIn(
                    "BDD-CORE-TAG-MISSING-IN-TESTS", proc_core_try.stdout
                )
                self.assertIn("BDD-SHADOWED-AC-ASSERT", proc_core_try.stdout)
                self.assertIn("BDD-MISSING-AC-ASSERT", proc_core_try.stdout)
                self.assertIn("@core:pruning-topk", proc_core_try.stdout)
                self.assertIn("MCTS_S10_1", proc_core_try.stdout)

            # Mutation 9a: unreachable BDD-CORE-TAG and AC-ASSERT after
            # `try: assert True; return except Exception: pass` and
            # `with self.subTest(): assert True; return` in CoreBddScenarioTests.
            for label_core_9a, snippet_core_9a in (
                (
                    "core_try_assert_true_return_except_pass",
                    "        try:\n"
                    "            assert True\n"
                    "            return\n"
                    "        except Exception:\n"
                    "            pass\n",
                ),
                (
                    "core_with_subtest_assert_true_return",
                    "        with self.subTest():\n"
                    "            assert True\n"
                    "            return\n",
                ),
            ):
                ws_core_9a = _copy_trace_workspace(tmp_base / label_core_9a)
                bdd_core_9a = ws_core_9a / "tests" / "test_bdd_scenarios.py"
                bdd_core_9a_text = bdd_core_9a.read_text(encoding="utf-8")
                self.assertIn(core_m_anchor, bdd_core_9a_text)
                bdd_core_9a.write_text(
                    bdd_core_9a_text.replace(
                        core_m_anchor,
                        core_m_anchor + snippet_core_9a,
                        1,
                    ),
                    encoding="utf-8",
                )
                proc_core_9a = _run_cli(["--root", str(ws_core_9a)])
                self.assertEqual(
                    proc_core_9a.returncode, 1, msg=proc_core_9a.stderr
                )
                self.assertNotIn("Traceback", proc_core_9a.stderr)
                self.assertIn("BDD-SHADOWED-CORE-TAG", proc_core_9a.stdout)
                self.assertIn(
                    "BDD-CORE-TAG-MISSING-IN-TESTS", proc_core_9a.stdout
                )
                self.assertIn("BDD-SHADOWED-AC-ASSERT", proc_core_9a.stdout)
                self.assertIn("BDD-MISSING-AC-ASSERT", proc_core_9a.stdout)
                self.assertIn("@core:pruning-topk", proc_core_9a.stdout)
                self.assertIn("MCTS_S10_1", proc_core_9a.stdout)

    def _write_sample_test(
        self,
        ws: Path,
        *,
        rel_test_path: str = "tests/test_synthetic_sample.py",
        class_name: str = "SyntheticSampleTests",
        case_id: Optional[str] = None,
        include_ac_assert: bool = True,
        method_name: Optional[str] = None,
    ) -> None:
        resolved_case_id = case_id or ("SYNTH_" + "S01_1")
        m_name = method_name or ("test_" + resolved_case_id + "_loads_sample")
        assert_line = (
            f"        # AC-ASSERT: {resolved_case_id} sample assertion\n"
            if include_ac_assert
            else ""
        )
        test_file = ws / rel_test_path
        test_file.write_text(
            "from __future__ import annotations\n\n"
            "import unittest\n\n\n"
            f"class {class_name}(unittest.TestCase):\n"
            f"    def {m_name}(self) -> None:\n"
            f"{assert_line}"
            "        self.assertEqual(1 + 1, 2)\n",
            encoding="utf-8",
        )

    def _ensure_simulated_p3_manifest(self, ws: Path) -> None:
        p3_manifest = ws / "docs" / "acceptance" / "mcts-engine-p3.tests.md"
        if p3_manifest.exists():
            return
        p3_case_id = "MCTSP3_" + "S01_1"
        p3_method_name = "test_" + p3_case_id + "_loads_sample"
        self._write_sample_test(
            ws,
            rel_test_path="tests/test_package_sim.py",
            class_name="PackageSimTests",
            case_id=p3_case_id,
            include_ac_assert=True,
            method_name=p3_method_name,
        )
        p3_manifest.write_text(
            "# 測試清單：Phase 3 模擬正式清單\n\n"
            "| 案例 ID | 測試識別 | 原始檔 |\n"
            "|---|---|---|\n"
            f"| {p3_case_id} | test_package_sim.PackageSimTests::{p3_method_name} | tests/test_package_sim.py |\n",
            encoding="utf-8",
        )

    def _new_scratch_dir(self, prefix: str = "bdd-multi-") -> Path:
        scratch_dir = helpers.make_scratch_dir(prefix=prefix)
        self.addCleanup(helpers.cleanup_scratch_dir, scratch_dir)
        scratch_root = helpers.SCRATCH_ROOT.resolve()
        resolved = scratch_dir.resolve()
        self.assertTrue(
            str(resolved).startswith(str(scratch_root) + os.sep),
            msg=f"{resolved} is not under {scratch_root}",
        )
        return scratch_dir

    def test_multi_manifest_aggregation_passes_with_extra_spec_and_new_test_file(
        self,
    ) -> None:
        tmp_dir = self._new_scratch_dir("bdd-multi-pass-")
        ws = _copy_trace_workspace(tmp_dir / "multi_pass")
        self._write_sample_test(ws, include_ac_assert=True)
        case_id = "SYNTH_" + "S01_1"
        method_name = "test_" + "SYNTH_" + "S01_1_loads_sample"
        (ws / "docs" / "acceptance" / "synthetic-extra.md").write_text(
            "# Extra Synthetic Acceptance Spec\n\n- Pending scenarios allowed.\n",
            encoding="utf-8",
        )
        (ws / "docs" / "acceptance" / "synthetic-extra.tests.md").write_text(
            "# 測試清單：合成額外清單\n\n"
            "| 案例 ID | 測試識別 | 原始檔 |\n"
            "|---|---|---|\n"
            f"| {case_id} | test_synthetic_sample.SyntheticSampleTests::{method_name} | tests/test_synthetic_sample.py |\n",
            encoding="utf-8",
        )
        proc = _run_cli(["--root", str(ws)])
        self.assertEqual(proc.returncode, 0, msg=proc.stdout + proc.stderr)
        self.assertEqual(proc.stderr, "")
        self.assertIn("0 findings", proc.stdout)

    def test_multi_manifest_rejects_duplicate_case_id_across_files(self) -> None:
        tmp_dir = self._new_scratch_dir("bdd-multi-dup-case-")
        ws = _copy_trace_workspace(tmp_dir / "dup_case_cross")
        self._write_sample_test(
            ws,
            include_ac_assert=False,
            method_name="test_duplicate_case_target",
        )
        dup_case = "MCTS_" + "S01_1"
        (ws / "docs" / "acceptance" / "synthetic-extra.tests.md").write_text(
            "| 案例 ID | 測試識別 | 原始檔 |\n"
            "|---|---|---|\n"
            f"| {dup_case} | test_synthetic_sample.SyntheticSampleTests::test_duplicate_case_target | tests/test_synthetic_sample.py |\n",
            encoding="utf-8",
        )
        proc = _run_cli(["--root", str(ws)])
        self.assertEqual(proc.returncode, 1, msg=proc.stdout + proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)
        self.assertIn("BDD-MANIFEST-DUP-CASE", proc.stdout)
        self.assertIn("docs/acceptance/synthetic-extra.tests.md", proc.stdout)

    def test_multi_manifest_rejects_duplicate_test_ident_across_files(self) -> None:
        tmp_dir = self._new_scratch_dir("bdd-multi-dup-ident-")
        ws = _copy_trace_workspace(tmp_dir / "dup_ident_cross")
        new_case = "SYNTH_" + "S01_1"
        existing_ident = (
            "test_engine_config.EngineConfigTests::"
            "test_" + "MCTS_" + "S01_1_loads_valid_engine_config"
        )
        (ws / "docs" / "acceptance" / "synthetic-extra.tests.md").write_text(
            "| 案例 ID | 測試識別 | 原始檔 |\n"
            "|---|---|---|\n"
            f"| {new_case} | {existing_ident} | tests/test_engine_config.py |\n",
            encoding="utf-8",
        )
        proc = _run_cli(["--root", str(ws)])
        self.assertEqual(proc.returncode, 1, msg=proc.stdout + proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)
        self.assertIn("BDD-MANIFEST-DUP-IDENT", proc.stdout)
        self.assertIn("docs/acceptance/synthetic-extra.tests.md", proc.stdout)

    def test_multi_manifest_rejects_empty_secondary_manifest(self) -> None:
        tmp_dir = self._new_scratch_dir("bdd-multi-empty-")
        ws = _copy_trace_workspace(tmp_dir / "empty_secondary")
        (ws / "docs" / "acceptance" / "synthetic-extra.tests.md").write_text(
            "# 空清單\n\n| 案例 ID | 測試識別 | 原始檔 |\n|---|---|---|\n",
            encoding="utf-8",
        )
        proc = _run_cli(["--root", str(ws)])
        self.assertEqual(proc.returncode, 1, msg=proc.stdout + proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)
        self.assertIn("BDD-MANIFEST-EMPTY", proc.stdout)
        self.assertIn("docs/acceptance/synthetic-extra.tests.md", proc.stdout)

    def test_multi_manifest_detects_missing_assert_and_source_mismatch(self) -> None:
        tmp_base = self._new_scratch_dir("bdd-multi-assert-")
        case_id = "SYNTH_" + "S01_1"
        method_name = "test_" + "SYNTH_" + "S01_1_loads_sample"

        ws_missing = _copy_trace_workspace(tmp_base / "missing_assert")
        self._write_sample_test(ws_missing, include_ac_assert=False)
        (
            ws_missing / "docs" / "acceptance" / "synthetic-extra.tests.md"
        ).write_text(
            "| 案例 ID | 測試識別 | 原始檔 |\n"
            "|---|---|---|\n"
            f"| {case_id} | test_synthetic_sample.SyntheticSampleTests::{method_name} | tests/test_synthetic_sample.py |\n",
            encoding="utf-8",
        )
        proc_missing = _run_cli(["--root", str(ws_missing)])
        self.assertEqual(
            proc_missing.returncode, 1, msg=proc_missing.stdout + proc_missing.stderr
        )
        self.assertNotIn("Traceback", proc_missing.stderr)
        self.assertIn("BDD-MISSING-AC-ASSERT", proc_missing.stdout)
        self.assertIn(case_id, proc_missing.stdout)

        ws_mismatch = _copy_trace_workspace(tmp_base / "source_mismatch")
        self._write_sample_test(ws_mismatch, include_ac_assert=True)
        (
            ws_mismatch / "docs" / "acceptance" / "synthetic-extra.tests.md"
        ).write_text(
            "| 案例 ID | 測試識別 | 原始檔 |\n"
            "|---|---|---|\n"
            f"| {case_id} | test_synthetic_sample.SyntheticSampleTests::{method_name} | tests/test_wrong_source.py |\n",
            encoding="utf-8",
        )
        proc_mismatch = _run_cli(["--root", str(ws_mismatch)])
        self.assertEqual(
            proc_mismatch.returncode,
            1,
            msg=proc_mismatch.stdout + proc_mismatch.stderr,
        )
        self.assertNotIn("Traceback", proc_mismatch.stderr)
        self.assertIn("BDD-MANIFEST-SOURCE-MISMATCH", proc_mismatch.stdout)
        self.assertIn(
            "docs/acceptance/synthetic-extra.tests.md", proc_mismatch.stdout
        )

    def test_manifest_missing_reports_error_when_no_tests_md_exists(self) -> None:
        tmp_dir = self._new_scratch_dir("bdd-multi-missing-")
        ws = _copy_trace_workspace(tmp_dir / "zero_manifests")
        removed = list((ws / "docs" / "acceptance").glob("*.tests.md"))
        self.assertGreaterEqual(len(removed), 1)
        for manifest_path in removed:
            manifest_path.unlink()
        proc = _run_cli(["--root", str(ws)])
        self.assertEqual(proc.returncode, 1, msg=proc.stdout + proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)
        self.assertIn("BDD-MANIFEST-MISSING", proc.stdout)

    def test_manifest_rejects_symlink_or_directory_without_traceback(self) -> None:
        tmp_base = self._new_scratch_dir("bdd-multi-read-err-")

        ws_dir = _copy_trace_workspace(tmp_base / "manifest_is_dir")
        (ws_dir / "docs" / "acceptance" / "synthetic-extra.tests.md").mkdir()
        proc_dir = _run_cli(["--root", str(ws_dir)])
        self.assertEqual(
            proc_dir.returncode, 1, msg=proc_dir.stdout + proc_dir.stderr
        )
        self.assertNotIn("Traceback", proc_dir.stderr)
        self.assertIn("BDD-MANIFEST-READ-ERROR", proc_dir.stdout)
        self.assertIn("docs/acceptance/synthetic-extra.tests.md", proc_dir.stdout)
        self.assertNotIn("BDD-UNREGISTERED-AC-ASSERT", proc_dir.stdout)

        ws_sym = _copy_trace_workspace(tmp_base / "manifest_is_symlink")
        outside_target = tmp_base / "outside.tests.md"
        outside_target.write_text(
            "| 案例 ID | 測試識別 | 原始檔 |\n|---|---|---|\n",
            encoding="utf-8",
        )
        (
            ws_sym / "docs" / "acceptance" / "synthetic-extra.tests.md"
        ).symlink_to(outside_target)
        proc_sym = _run_cli(["--root", str(ws_sym)])
        self.assertEqual(
            proc_sym.returncode, 1, msg=proc_sym.stdout + proc_sym.stderr
        )
        self.assertNotIn("Traceback", proc_sym.stderr)
        self.assertIn("BDD-MANIFEST-READ-ERROR", proc_sym.stdout)
        self.assertIn("docs/acceptance/synthetic-extra.tests.md", proc_sym.stdout)
        self.assertNotIn("BDD-UNREGISTERED-AC-ASSERT", proc_sym.stdout)

    def test_multi_manifest_coexists_when_p3_manifest_already_present(self) -> None:
        tmp_base = self._new_scratch_dir("bdd-multi-coexist-")
        synth_case_id = "SYNTH_" + "S01_1"
        synth_method_name = "test_" + synth_case_id + "_loads_sample"

        ws_pass = _copy_trace_workspace(tmp_base / "coexist_pass")
        self._ensure_simulated_p3_manifest(ws_pass)
        self._write_sample_test(ws_pass, include_ac_assert=True)
        (ws_pass / "docs" / "acceptance" / "synthetic-extra.tests.md").write_text(
            "# 測試清單：合成額外清單\n\n"
            "| 案例 ID | 測試識別 | 原始檔 |\n"
            "|---|---|---|\n"
            f"| {synth_case_id} | test_synthetic_sample.SyntheticSampleTests::{synth_method_name} | tests/test_synthetic_sample.py |\n",
            encoding="utf-8",
        )
        proc_pass = _run_cli(["--root", str(ws_pass)])
        self.assertEqual(
            proc_pass.returncode, 0, msg=proc_pass.stdout + proc_pass.stderr
        )
        self.assertEqual(proc_pass.stderr, "")
        self.assertIn("0 findings", proc_pass.stdout)

        ws_dir = _copy_trace_workspace(tmp_base / "coexist_dir")
        self._ensure_simulated_p3_manifest(ws_dir)
        (ws_dir / "docs" / "acceptance" / "synthetic-extra.tests.md").mkdir()
        proc_dir = _run_cli(["--root", str(ws_dir)])
        self.assertEqual(
            proc_dir.returncode, 1, msg=proc_dir.stdout + proc_dir.stderr
        )
        self.assertNotIn("Traceback", proc_dir.stderr)
        self.assertIn("BDD-MANIFEST-READ-ERROR", proc_dir.stdout)
        self.assertIn("docs/acceptance/synthetic-extra.tests.md", proc_dir.stdout)
        self.assertNotIn("BDD-UNREGISTERED-AC-ASSERT", proc_dir.stdout)

        ws_sym = _copy_trace_workspace(tmp_base / "coexist_sym")
        self._ensure_simulated_p3_manifest(ws_sym)
        outside_target = tmp_base / "coexist_outside.tests.md"
        outside_target.write_text(
            "| 案例 ID | 測試識別 | 原始檔 |\n|---|---|---|\n",
            encoding="utf-8",
        )
        (
            ws_sym / "docs" / "acceptance" / "synthetic-extra.tests.md"
        ).symlink_to(outside_target)
        proc_sym = _run_cli(["--root", str(ws_sym)])
        self.assertEqual(
            proc_sym.returncode, 1, msg=proc_sym.stdout + proc_sym.stderr
        )
        self.assertNotIn("Traceback", proc_sym.stderr)
        self.assertIn("BDD-MANIFEST-READ-ERROR", proc_sym.stdout)
        self.assertIn("docs/acceptance/synthetic-extra.tests.md", proc_sym.stdout)
        self.assertNotIn("BDD-UNREGISTERED-AC-ASSERT", proc_sym.stdout)

        ws_zero = _copy_trace_workspace(tmp_base / "coexist_zero")
        self._ensure_simulated_p3_manifest(ws_zero)
        removed = list((ws_zero / "docs" / "acceptance").glob("*.tests.md"))
        self.assertGreaterEqual(len(removed), 2)
        for manifest_path in removed:
            manifest_path.unlink()
        proc_zero = _run_cli(["--root", str(ws_zero)])
        self.assertEqual(
            proc_zero.returncode, 1, msg=proc_zero.stdout + proc_zero.stderr
        )
        self.assertNotIn("Traceback", proc_zero.stderr)
        self.assertIn("BDD-MANIFEST-MISSING", proc_zero.stdout)


if __name__ == "__main__":
    unittest.main()
