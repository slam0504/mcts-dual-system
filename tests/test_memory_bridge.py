from __future__ import annotations

import ast
import contextlib
import dataclasses
import json
import os
import re
import subprocess
import sys
import tempfile
import tokenize
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, Iterator, List, Mapping, Optional, Sequence, Set

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"

if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from mcts_engine import memory_bridge
from mcts_engine.errors import ConfigError, ContractViolation, EngineError, MemoryUnavailable
from mcts_engine.memory_bridge import (
    ENV_AC_CONFIG_DIR,
    ENV_AC_LOCAL_CONFIG,
    ENV_AC_PYTHON,
    ENV_AC_ROOT,
    ENV_RAG_DB,
    ENV_RAG_ROOT,
    FORBIDDEN_WRITE_TOKENS,
    MemoryConfig,
    MemoryLayer,
    MemoryLoadResult,
    build_ac_argv,
    build_rag_argv,
    load_dual_memory,
    validate_readonly_argv,
)

SCRATCH_MEMORY_ROOT = REPO_ROOT / ".scratch" / "dual-memory-tests"
_MEMORY_TAG_RE = re.compile(r"@memory:[a-z0-9]+(?:-[a-z0-9]+)*")
_BDD_SCENARIO_COMMENT_RE = re.compile(
    r"^#\s*@bdd-scenario:\s*(@memory:[a-z0-9]+(?:-[a-z0-9]+)*)\s*$"
)


@contextlib.contextmanager
def _workspace_temp_dir() -> Iterator[Path]:
    SCRATCH_MEMORY_ROOT.mkdir(parents=True, exist_ok=True)
    try:
        with tempfile.TemporaryDirectory(dir=str(SCRATCH_MEMORY_ROOT)) as tmp_dir:
            yield Path(tmp_dir)
    finally:
        for candidate in (SCRATCH_MEMORY_ROOT, REPO_ROOT / ".scratch"):
            try:
                candidate.rmdir()
            except OSError:
                break


def _ok_proc(argv: Sequence[str], payload: Dict[str, Any]) -> subprocess.CompletedProcess:
    return subprocess.CompletedProcess(
        args=list(argv),
        returncode=0,
        stdout=json.dumps(payload, ensure_ascii=False),
        stderr="",
    )


def _extract_meta(entry: str) -> Dict[str, Any]:
    marker = " | meta="
    if marker not in entry:
        raise AssertionError(f"missing structured meta suffix in: {entry!r}")
    _, raw_json = entry.rsplit(marker, 1)
    data = json.loads(raw_json)
    if not isinstance(data, dict):
        raise AssertionError(f"meta payload must be an object: {data!r}")
    return data


class MemoryBridgeUnitTests(unittest.TestCase):
    """Unit tests for dual-memory value objects, guardrails, order, and fault tolerance."""

    def test_dataclasses_are_frozen_and_architecture_clean(self) -> None:
        cfg = MemoryConfig(rag_enabled=True, ac_enabled=True)
        with self.assertRaises(dataclasses.FrozenInstanceError):
            cfg.timeout = 5.0  # type: ignore[misc]

        res = MemoryLoadResult(
            constraints=("c1",),
            retrieved_data=("d1",),
            order=("rag", "ac"),
            rag_status="ok",
            ac_status="ok",
        )
        with self.assertRaises(dataclasses.FrozenInstanceError):
            res.rag_status = "degraded"  # type: ignore[misc]

        src_text = (SRC_DIR / "mcts_engine" / "memory_bridge.py").read_text(encoding="utf-8")
        self.assertNotIn("mcts_engine.engine", src_text)
        self.assertNotIn("mcts_engine.kevh_bridge", src_text)
        tree = ast.parse(src_text)
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                for kw in node.keywords:
                    if kw.arg == "shell":
                        self.assertIsInstance(kw.value, ast.Constant)
                        self.assertIs(kw.value.value, False)
        self.assertTrue(issubclass(MemoryUnavailable, EngineError))

    def test_memory_config_from_args_env_priority_and_enablement(self) -> None:
        # Clean or whitespace-only env without CLI args keeps both layers disabled.
        for empty_env in ({}, {ENV_RAG_ROOT: "   ", ENV_AC_ROOT: ""}):
            cfg_disabled = MemoryConfig.from_args_env(SimpleNamespace(), empty_env)
            self.assertFalse(cfg_disabled.rag_enabled)
            self.assertFalse(cfg_disabled.ac_enabled)
            self.assertFalse(cfg_disabled.any_enabled)

        # Non-empty RAG env vars automatically enable RAG without CLI flags.
        for rag_key, rag_val in (
            (ENV_RAG_ROOT, "/env/rag-root"),
            (ENV_RAG_DB, "/env/rag.db"),
        ):
            with self.subTest(rag_env=rag_key):
                cfg_rag_env = MemoryConfig.from_args_env(SimpleNamespace(), {rag_key: rag_val})
                self.assertTrue(cfg_rag_env.rag_enabled)
                self.assertFalse(cfg_rag_env.ac_enabled)
                self.assertTrue(cfg_rag_env.any_enabled)

        # Non-empty AC env vars automatically enable AC without CLI flags.
        for ac_key, ac_val in (
            (ENV_AC_ROOT, "/env/ac-root"),
            (ENV_AC_PYTHON, "/env/bin/python"),
            (ENV_AC_CONFIG_DIR, "/env/ac-cfg"),
            (ENV_AC_LOCAL_CONFIG, "/env/ac-local.json"),
        ):
            with self.subTest(ac_env=ac_key):
                cfg_ac_env = MemoryConfig.from_args_env(SimpleNamespace(), {ac_key: ac_val})
                self.assertFalse(cfg_ac_env.rag_enabled)
                self.assertTrue(cfg_ac_env.ac_enabled)
                self.assertTrue(cfg_ac_env.any_enabled)

        env = {
            ENV_RAG_ROOT: "/env/rag-root",
            ENV_RAG_DB: "/env/rag.db",
            ENV_AC_ROOT: "/env/ac-root",
            ENV_AC_PYTHON: "/env/bin/python",
            ENV_AC_CONFIG_DIR: "/env/ac-cfg",
            ENV_AC_LOCAL_CONFIG: "/env/ac-local.json",
        }
        cfg_env_both = MemoryConfig.from_args_env(SimpleNamespace(), env)
        self.assertTrue(cfg_env_both.rag_enabled)
        self.assertTrue(cfg_env_both.ac_enabled)
        self.assertEqual(cfg_env_both.rag_root, "/env/rag-root")
        self.assertEqual(cfg_env_both.rag_db, "/env/rag.db")
        self.assertEqual(cfg_env_both.ac_root, "/env/ac-root")
        self.assertEqual(cfg_env_both.ac_python, "/env/bin/python")
        self.assertEqual(cfg_env_both.ac_config_dir, "/env/ac-cfg")
        self.assertEqual(cfg_env_both.ac_local_config, "/env/ac-local.json")

        # Explicit CLI args take priority over environment variables.
        args_explicit = SimpleNamespace(
            rag_root="/cli/rag-root",
            rag_db="/cli/rag.db",
            rag_project="proj-a",
            ac_root="/cli/ac-root",
            ac_python="/cli/bin/python",
            ac_config_dir="/cli/ac-cfg",
            ac_local_config="/cli/ac-local.json",
            ac_cwd="/cli/cwd",
            memory_timeout=3.5,
            require_memory=True,
        )
        cfg_cli = MemoryConfig.from_args_env(args_explicit, env)
        self.assertTrue(cfg_cli.rag_enabled)
        self.assertTrue(cfg_cli.ac_enabled)
        self.assertEqual(cfg_cli.rag_root, "/cli/rag-root")
        self.assertEqual(cfg_cli.rag_db, "/cli/rag.db")
        self.assertEqual(cfg_cli.rag_project, "proj-a")
        self.assertEqual(cfg_cli.ac_root, "/cli/ac-root")
        self.assertEqual(cfg_cli.ac_python, "/cli/bin/python")
        self.assertEqual(cfg_cli.ac_config_dir, "/cli/ac-cfg")
        self.assertEqual(cfg_cli.ac_local_config, "/cli/ac-local.json")
        self.assertEqual(cfg_cli.ac_cwd, "/cli/cwd")
        self.assertEqual(cfg_cli.timeout, 3.5)
        self.assertTrue(cfg_cli.require_memory)

    def test_rag_script_resolution_and_text_cli_flags(self) -> None:
        with _workspace_temp_dir() as tmp_root:
            rag_root = tmp_root / "rag_harness"
            primary = rag_root / "setup" / "rag-lib" / "teamwork" / "tw_adapter.py"
            direct = rag_root / "tw_adapter.py"
            scripts_fallback = rag_root / "scripts" / "tw_adapter.py"

            scripts_fallback.parent.mkdir(parents=True, exist_ok=True)
            scripts_fallback.write_text("", encoding="utf-8")
            cfg = MemoryConfig(rag_enabled=True, rag_root=str(rag_root), rag_db="rag.db")
            argv_scripts = build_rag_argv(cfg, "find rules")
            self.assertEqual(argv_scripts[2], str(scripts_fallback))

            direct.write_text("", encoding="utf-8")
            argv_direct = build_rag_argv(cfg, "find rules")
            self.assertEqual(argv_direct[2], str(direct))

            primary.parent.mkdir(parents=True, exist_ok=True)
            primary.write_text("", encoding="utf-8")
            argv_primary = build_rag_argv(cfg, "find rules")
            self.assertEqual(argv_primary[2], str(primary))
            self.assertIn("--text", argv_primary)
            self.assertNotIn("--query", argv_primary)

        ac_cfg = MemoryConfig(ac_enabled=True, ac_root="ac_dir")
        ac_argv = build_ac_argv(ac_cfg, "find context")
        self.assertIn("--text", ac_argv)
        self.assertNotIn("--query", ac_argv)

    # @bdd-scenario: @memory:timeout-validation
    def test_timeout_validation_rejects_non_positive_non_finite_and_bool(self) -> None:
        bad_values: List[Any] = [
            0,
            0.0,
            -1,
            -0.05,
            float("nan"),
            float("inf"),
            float("-inf"),
            True,
            False,
            "10",
        ]
        for bad in bad_values:
            with self.subTest(timeout=bad):
                with self.assertRaises(ConfigError):
                    MemoryConfig(timeout=bad)
                with self.assertRaises(ConfigError):
                    MemoryConfig.from_args_env(SimpleNamespace(memory_timeout=bad), {})

    # @bdd-scenario: @memory:readonly-guardrail
    def test_readonly_guardrails_reject_write_keywords_traversal_and_non_whitelist(self) -> None:
        # Allowed read-only commands
        self.assertEqual(
            validate_readonly_argv(["python3", "-B", "tw_adapter.py", "explorer", "--text", "q"]),
            ("python3", "-B", "tw_adapter.py", "explorer", "--text", "q"),
        )
        self.assertEqual(
            validate_readonly_argv(["python3", "-B", "tw_adapter.py", "planner", "--text", "q"]),
            ("python3", "-B", "tw_adapter.py", "planner", "--text", "q"),
        )
        self.assertEqual(
            validate_readonly_argv(
                ["python3", "-B", "-m", "agent_context.cli", "workflow", "explorer", "--text", "q"]
            ),
            ("python3", "-B", "-m", "agent_context.cli", "workflow", "explorer", "--text", "q"),
        )
        self.assertEqual(
            validate_readonly_argv(
                ["python3", "-B", "-m", "agent_context.cli", "workflow", "planner", "--text", "q"]
            ),
            ("python3", "-B", "-m", "agent_context.cli", "workflow", "planner", "--text", "q"),
        )

        # Every forbidden write keyword rejected case-insensitively and across flag styles
        for kw in sorted(FORBIDDEN_WRITE_TOKENS):
            variants = [
                ["python3", "-B", "tw_adapter.py", kw],
                ["python3", "-B", "tw_adapter.py", "explorer", kw.upper()],
                ["python3", "-B", "tw_adapter.py", "explorer", f"--{kw}"],
                ["python3", "-B", "-m", "agent_context.cli", "workflow", "explorer", f"--mode={kw}"],
            ]
            for bad_argv in variants:
                with self.subTest(keyword=kw, argv=bad_argv):
                    with self.assertRaises(ContractViolation):
                        validate_readonly_argv(bad_argv)

        # Path traversal '..' rejected across segments
        traversal_cases = [
            ["python3", "-B", "tw_adapter.py", "explorer", "--db", ".."],
            ["python3", "-B", "tw_adapter.py", "explorer", "--db", "../secret.db"],
            ["python3", "-B", "tw_adapter.py", "explorer", "--db", "a/../b.db"],
            ["python3", "-B", "tw_adapter.py", "explorer", "--db=a\\..\\b.db"],
            ["python3", "-B", "../tw_adapter.py", "explorer"],
        ]
        for bad_argv in traversal_cases:
            with self.subTest(traversal=bad_argv):
                with self.assertRaises(ContractViolation):
                    validate_readonly_argv(bad_argv)

        # Non-whitelisted subcommands and entrypoints rejected
        non_whitelist_cases = [
            [],
            ["bash", "-c", "echo hi"],
            ["python3", "-c", "print(1)", "tw_adapter.py", "explorer"],
            ["python3", "-B", "tw_adapter.py"],
            ["python3", "-B", "tw_adapter.py", "ingest"],
            ["python3", "-B", "tw_adapter.py", "--db", "x.db", "explorer"],
            ["python3", "-B", "-m", "agent_context.cli", "explorer"],
            ["python3", "-B", "-m", "agent_context.cli", "workflow", "sync"],
            ["python3", "-B", "other.py", "explorer"],
        ]
        for bad_argv in non_whitelist_cases:
            with self.subTest(non_whitelist=bad_argv):
                with self.assertRaises(ContractViolation):
                    validate_readonly_argv(bad_argv)

    # @bdd-scenario: @memory:readonly-guardrail
    def test_guardrail_violation_never_soft_degrades_and_never_calls_runner(self) -> None:
        called = []

        def spy_runner(*args: Any, **kwargs: Any) -> subprocess.CompletedProcess:
            called.append((args, kwargs))
            return _ok_proc([], {"ok": True, "payload": {}})

        cfg_traversal = MemoryConfig(
            rag_enabled=True,
            rag_root="rag",
            rag_db="../escape.db",
            require_memory=False,
        )
        with self.assertRaises(ContractViolation):
            load_dual_memory(cfg_traversal, "check policy", runner=spy_runner)
        self.assertEqual(called, [])

        cfg_write_kw = MemoryConfig(
            rag_enabled=True,
            rag_root="rag",
            rag_project="rebuild",
            require_memory=False,
        )
        with self.assertRaises(ContractViolation):
            load_dual_memory(cfg_write_kw, "check policy", runner=spy_runner)
        self.assertEqual(called, [])

    # @bdd-scenario: @memory:readonly-guardrail
    def test_ac_and_all_path_fields_reject_traversal_before_runner(self) -> None:
        called = []

        def spy_runner(*args: Any, **kwargs: Any) -> subprocess.CompletedProcess:
            called.append((args, kwargs))
            return _ok_proc([], {"ok": True, "payload": {}})

        path_cases = [
            ("ac_root", "../other-repo", {"ac_enabled": True}),
            ("ac_root_colon_sep", "safe:../other-repo", {"ac_enabled": True}),
            ("ac_root_semicolon_sep", "safe;../other-repo", {"ac_enabled": True}),
            ("ac_root_nul", "safe\x00other", {"ac_enabled": True}),
            ("ac_cwd", "../other-workdir", {"ac_enabled": True}),
            ("ac_root_with_rag", "../other-repo", {"rag_enabled": True, "rag_root": "rag", "rag_db": "rag.db", "ac_enabled": True}),
            ("ac_root_colon_with_rag", "safe:../other-repo", {"rag_enabled": True, "rag_root": "rag", "rag_db": "rag.db", "ac_enabled": True}),
            ("ac_root_semicolon_with_rag", "safe;../other-repo", {"rag_enabled": True, "rag_root": "rag", "rag_db": "rag.db", "ac_enabled": True}),
            ("ac_cwd_with_rag", "../other-workdir", {"rag_enabled": True, "rag_root": "rag", "rag_db": "rag.db", "ac_enabled": True}),
            ("rag_root", "../other-rag", {"rag_enabled": True}),
            ("rag_db", "../other.db", {"rag_enabled": True}),
            ("ac_python", "../bin/python3", {"ac_enabled": True}),
            ("ac_config_dir", "../cfg", {"ac_enabled": True}),
            ("ac_local_config", "../local.json", {"ac_enabled": True}),
        ]
        for label, bad_path, base_kwargs in path_cases:
            field_name = (
                "ac_root"
                if label.startswith("ac_root")
                else label.replace("_with_rag", "")
            )
            for require_memory in (False, True):
                with self.subTest(case=label, require_memory=require_memory):
                    kwargs = dict(base_kwargs)
                    kwargs[field_name] = bad_path
                    kwargs["require_memory"] = require_memory
                    cfg = MemoryConfig(**kwargs)
                    with self.assertRaises(ContractViolation):
                        load_dual_memory(cfg, "check policy", runner=spy_runner, environ={})
                    self.assertEqual(called, [])

        for bad_ac_root in (
            "../other-repo",
            "safe:../other-repo",
            "safe;../other-repo",
            f"safe{os.pathsep}../other-repo",
            "safe\x00other",
        ):
            with self.subTest(bad_ac_root=bad_ac_root):
                cfg_bad_ac = MemoryConfig(ac_enabled=True, ac_root=bad_ac_root)
                with self.assertRaises(ContractViolation):
                    build_ac_argv(cfg_bad_ac, "query")
                with self.assertRaises(ContractViolation):
                    memory_bridge._build_ac_subprocess_env(cfg_bad_ac, {})
                cfg_env = MemoryConfig.from_args_env(
                    SimpleNamespace(), {ENV_AC_ROOT: bad_ac_root}
                )
                with self.assertRaises(ContractViolation):
                    load_dual_memory(cfg_env, "query", runner=spy_runner, environ={})
        with self.assertRaises(ContractViolation):
            build_rag_argv(MemoryConfig(rag_enabled=True, rag_root="../other-rag"), "query")
        self.assertEqual(called, [])

    # @bdd-scenario: @memory:order-rag-before-ac
    def test_fixed_order_rag_before_ac_and_summary_structure(self) -> None:
        calls: List[Dict[str, Any]] = []

        def fake_runner(
            argv: Sequence[str],
            *,
            timeout: float,
            env: Optional[Mapping[str, str]] = None,
            cwd: Optional[str] = None,
        ) -> subprocess.CompletedProcess:
            calls.append(
                {
                    "argv": list(argv),
                    "timeout": timeout,
                    "env": dict(env or {}),
                    "cwd": cwd,
                }
            )
            if any("tw_adapter.py" in tok for tok in argv):
                return _ok_proc(
                    argv,
                    {
                        "role": "planner",
                        "ok": True,
                        "payload": {
                            "query": {"text": "Verify order"},
                            "constraints": [
                                {
                                    "project": "mcts",
                                    "doc_id": "R1",
                                    "constraint": "Never bypass L1 guard",
                                    "status": "approved",
                                    "presentation": "active",
                                    "verification_state": "verified",
                                    "superseded_by": [],
                                },
                                {
                                    "project": "mcts",
                                    "doc_id": "R2",
                                    "constraint": "Keep dependencies empty",
                                    "status": "approved",
                                    "presentation": "active",
                                    "verification_state": "not-applicable",
                                    "superseded_by": [],
                                },
                            ],
                            "excluded": [
                                {
                                    "project": "mcts",
                                    "doc_id": "DocA",
                                    "title": "DocA",
                                    "summary": "Read-only memory order",
                                    "status": "draft",
                                    "presentation": "draft",
                                    "verification_state": "not-applicable",
                                    "superseded_by": [],
                                    "reason": "not_approved",
                                }
                            ],
                            "warnings": [],
                        },
                    },
                )
            return _ok_proc(
                argv,
                {
                    "ok": True,
                    "payload": {
                        "hits": [
                            {"relative_path": "docs/arch.md", "snippet": "Previous slice verified"},
                            "Working context item",
                        ]
                    },
                },
            )

        cfg = MemoryConfig(
            rag_enabled=True,
            ac_enabled=True,
            rag_root="rag_dir",
            rag_db="rag.sqlite",
            rag_project="mcts",
            ac_root="ac_dir",
            ac_config_dir="ac_cfg",
            ac_local_config="ac_local.json",
            ac_cwd="ac_workdir",
            timeout=4.5,
        )
        result = load_dual_memory(cfg, "Verify order", runner=fake_runner, environ={})

        self.assertEqual(len(calls), 2)
        self.assertTrue(any("tw_adapter.py" in tok for tok in calls[0]["argv"]))
        self.assertEqual(calls[0]["argv"][3], "planner")
        self.assertIn("--text", calls[0]["argv"])
        self.assertIn("agent_context.cli", calls[1]["argv"])
        self.assertIn("--text", calls[1]["argv"])
        self.assertIn("-B", calls[0]["argv"])
        self.assertIn("-B", calls[1]["argv"])
        self.assertEqual(calls[0]["timeout"], 4.5)
        self.assertEqual(calls[1]["timeout"], 4.5)
        self.assertEqual(calls[1]["cwd"], "ac_workdir")
        self.assertTrue(
            calls[1]["env"]["PYTHONPATH"].startswith(str(Path("ac_dir") / "src"))
        )
        self.assertEqual(calls[1]["env"]["PYTHONDONTWRITEBYTECODE"], "1")

        self.assertEqual(result.order, ("rag", "ac"))
        self.assertEqual(result.rag_status, "ok")
        self.assertEqual(result.ac_status, "ok")
        self.assertEqual(
            result.constraints,
            (
                "[mcts:R1] Never bypass L1 guard",
                "[mcts:R2] Keep dependencies empty",
            ),
        )
        self.assertEqual(len(result.retrieved_data), 3)
        self.assertIn("[mcts:DocA] Read-only memory order", result.retrieved_data[0])
        doc_a_meta = _extract_meta(result.retrieved_data[0])
        self.assertEqual(
            doc_a_meta,
            {
                "doc_id": "DocA",
                "presentation": "draft",
                "project": "mcts",
                "reason": "not_approved",
                "source": "planner.excluded",
                "status": "draft",
                "superseded_by": [],
                "verification_state": "not-applicable",
            },
        )
        self.assertEqual(
            result.retrieved_data[1:],
            (
                "[docs/arch.md] Previous slice verified",
                "Working context item",
            ),
        )
        self.assertEqual(result.warnings, ())

        summary = result.to_summary()
        self.assertEqual(summary["order"], ["rag", "ac"])
        self.assertEqual(summary["rag"], {"status": "ok", "count": 2})
        self.assertEqual(summary["ac"], {"status": "ok", "count": 2})
        self.assertEqual(
            summary["count"],
            {"constraints": 2, "retrieved_data": 3, "total": 5},
        )
        self.assertEqual(summary["warnings"], [])
        # Must be JSON-serializable
        json.dumps(summary, ensure_ascii=False, allow_nan=False)

    def test_default_rag_subcommand_is_planner_and_explorer_routes_hits_to_retrieved_data(self) -> None:
        default_cfg = MemoryConfig(rag_enabled=True, rag_root="rag_dir")
        self.assertEqual(default_cfg.rag_subcommand, "planner")
        default_argv = build_rag_argv(default_cfg, "check constraints")
        self.assertEqual(default_argv[3], "planner")

        captured_argv: List[List[str]] = []

        def explorer_runner(
            argv: Sequence[str],
            *,
            timeout: float,
            env: Optional[Mapping[str, str]] = None,
            cwd: Optional[str] = None,
        ) -> subprocess.CompletedProcess:
            del timeout, env, cwd
            captured_argv.append(list(argv))
            return _ok_proc(
                argv,
                {
                    "role": "explorer",
                    "ok": True,
                    "payload": {
                        "hits": [
                            {
                                "project": "proj-a",
                                "doc_id": "PA-001",
                                "snippet": "Approved hit still exploratory",
                                "status": "approved",
                                "presentation": "active",
                                "verification_state": "verified",
                                "superseded_by": [],
                            },
                            {
                                "project": "proj-b",
                                "doc_id": "PA-001",
                                "snippet": "Draft cross-project hit",
                                "status": "draft",
                                "presentation": "draft",
                                "verification_state": "not-applicable",
                                "superseded_by": [],
                            },
                        ],
                        "constraints": [
                            {
                                "project": "proj-a",
                                "doc_id": "PA-999",
                                "snippet": "Unexpected constraints key in explorer output",
                                "status": "approved",
                                "presentation": "active",
                                "verification_state": "verified",
                                "superseded_by": [],
                            }
                        ],
                    },
                },
            )

        explorer_cfg = MemoryConfig(
            rag_enabled=True,
            rag_root="rag_dir",
            rag_subcommand="explorer",
        )
        res = load_dual_memory(explorer_cfg, "explore", runner=explorer_runner, environ={})
        self.assertEqual(captured_argv[0][3], "explorer")
        self.assertEqual(res.rag_status, "ok")
        self.assertEqual(res.ac_status, "disabled")
        self.assertEqual(res.constraints, ())
        self.assertEqual(len(res.retrieved_data), 3)
        metas = [_extract_meta(item) for item in res.retrieved_data]
        self.assertEqual(metas[0]["project"], "proj-a")
        self.assertEqual(metas[0]["doc_id"], "PA-001")
        self.assertEqual(metas[0]["status"], "approved")
        self.assertEqual(metas[0]["presentation"], "active")
        self.assertEqual(metas[0]["verification_state"], "verified")
        self.assertEqual(metas[0]["superseded_by"], [])
        self.assertEqual(metas[0]["reason"], "explorer_mode")
        self.assertEqual(metas[1]["project"], "proj-b")
        self.assertEqual(metas[1]["doc_id"], "PA-001")
        self.assertEqual(metas[1]["status"], "draft")
        self.assertEqual(metas[1]["reason"], "explorer_mode")
        self.assertEqual(metas[2]["doc_id"], "PA-999")
        self.assertEqual(metas[2]["source"], "explorer.constraints")
        self.assertEqual(metas[2]["reason"], "explorer_mode")
        summary = res.to_summary()
        self.assertEqual(summary["ac"], {"status": "disabled", "count": 0})
        self.assertEqual(summary["count"], {"constraints": 0, "retrieved_data": 3, "total": 3})

    def test_evaluate_constraint_eligibility_pure_function(self) -> None:
        fn = memory_bridge.evaluate_constraint_eligibility

        ok_cases = [
            {
                "id": "R1",
                "constraint": "Valid verified",
                "status": "approved",
                "presentation": "active",
                "verification_state": "verified",
            },
            {
                "id": "R2",
                "constraint": "Valid not-applicable",
                "status": "approved",
                "presentation": "active",
                "verification_state": "not-applicable",
                "superseded_by": [],
            },
        ]
        for item in ok_cases:
            with self.subTest(ok_item=item["id"]):
                self.assertEqual(fn(item), (True, None))

        bad_cases = [
            ("non_dict", "plain rule", "missing_fields:status,presentation,verification_state"),
            (
                "missing_all",
                {"id": "R1", "constraint": "only text"},
                "missing_fields:status,presentation,verification_state",
            ),
            (
                "missing_status",
                {"id": "R1", "presentation": "active", "verification_state": "verified"},
                "missing_fields:status",
            ),
            (
                "missing_presentation",
                {"id": "R1", "status": "approved", "verification_state": "verified"},
                "missing_fields:presentation",
            ),
            (
                "missing_verification_state",
                {"id": "R1", "status": "approved", "presentation": "active"},
                "missing_fields:verification_state",
            ),
            (
                "blank_status",
                {"status": "  ", "presentation": "active", "verification_state": "verified"},
                "missing_fields:status",
            ),
            (
                "none_verification_state",
                {"status": "approved", "presentation": "active", "verification_state": None},
                "missing_fields:verification_state",
            ),
            (
                "wrong_type_status",
                {"status": True, "presentation": "active", "verification_state": "verified"},
                "invalid_fields:status",
            ),
            (
                "draft",
                {"status": "draft", "presentation": "draft", "verification_state": "not-applicable"},
                "not_approved",
            ),
            (
                "custom_published_status",
                {"status": "published", "presentation": "active", "verification_state": "not-applicable"},
                "not_approved",
            ),
            (
                "superseded_by_list",
                {
                    "status": "approved",
                    "presentation": "active",
                    "verification_state": "verified",
                    "superseded_by": ["PA-002"],
                },
                "superseded",
            ),
            (
                "superseded_presentation",
                {"status": "approved", "presentation": "superseded", "verification_state": "verified"},
                "superseded",
            ),
            (
                "superseded_status",
                {"status": "superseded", "presentation": "active", "verification_state": "verified"},
                "superseded",
            ),
            (
                "hash_mismatch",
                {
                    "status": "approved",
                    "presentation": "active",
                    "verification_state": "SOURCE_HASH_MISMATCH",
                },
                "verification_failed",
            ),
            (
                "source_unavailable",
                {
                    "status": "approved",
                    "presentation": "active",
                    "verification_state": "source_unavailable",
                },
                "verification_failed",
            ),
        ]
        for label, item, expected_reason in bad_cases:
            with self.subTest(bad_case=label):
                self.assertEqual(fn(item), (False, expected_reason))

    def test_planner_rejects_unqualified_and_missing_fields_to_retrieved_data(self) -> None:
        def planner_runner(
            argv: Sequence[str],
            *,
            timeout: float,
            env: Optional[Mapping[str, str]] = None,
            cwd: Optional[str] = None,
        ) -> subprocess.CompletedProcess:
            del timeout, env, cwd
            return _ok_proc(
                argv,
                {
                    "role": "planner",
                    "ok": True,
                    "payload": {
                        "constraints": [
                            {
                                "project": "proj-a",
                                "doc_id": "SHARED-001",
                                "snippet": "Approved verified rule",
                                "status": "approved",
                                "presentation": "active",
                                "verification_state": "verified",
                                "superseded_by": [],
                            },
                            {
                                "project": "proj-a",
                                "doc_id": "PA-002",
                                "snippet": "Approved NA rule",
                                "status": "approved",
                                "presentation": "active",
                                "verification_state": "not-applicable",
                                "superseded_by": [],
                            },
                            {"id": "R-MISS-ALL", "constraint": "Missing all three fields"},
                            {
                                "project": "proj-a",
                                "doc_id": "R-MISS-VER",
                                "constraint": "Missing verification_state",
                                "status": "approved",
                                "presentation": "active",
                            },
                            {
                                "project": "proj-a",
                                "doc_id": "R-MISS-PRES",
                                "constraint": "Missing presentation",
                                "status": "approved",
                                "verification_state": "verified",
                            },
                            {
                                "project": "proj-a",
                                "doc_id": "R-MISS-STATUS",
                                "constraint": "Missing status",
                                "presentation": "active",
                                "verification_state": "verified",
                            },
                            "Plain string without metadata",
                            {
                                "project": "proj-a",
                                "doc_id": "PA-DRAFT-IN-C",
                                "snippet": "Draft leaked into constraints",
                                "status": "draft",
                                "presentation": "draft",
                                "verification_state": "not-applicable",
                                "superseded_by": [],
                            },
                            {
                                "project": "proj-a",
                                "doc_id": "PA-SUP-IN-C",
                                "snippet": "Superseded leaked into constraints",
                                "status": "approved",
                                "presentation": "active",
                                "verification_state": "verified",
                                "superseded_by": ["PA-NEW"],
                            },
                            {
                                "project": "proj-a",
                                "doc_id": "PA-HASH-IN-C",
                                "snippet": "Hash mismatch leaked into constraints",
                                "status": "approved",
                                "presentation": "active",
                                "verification_state": "SOURCE_HASH_MISMATCH",
                                "superseded_by": [],
                            },
                        ],
                        "excluded": [
                            {
                                "project": "proj-b",
                                "doc_id": "SHARED-001",
                                "snippet": "Cross-project draft doc",
                                "status": "draft",
                                "presentation": "draft",
                                "verification_state": "not-applicable",
                                "superseded_by": [],
                                "reason": "not_approved",
                            },
                            {
                                "project": "proj-a",
                                "doc_id": "PA-SUP-EX",
                                "snippet": "Superseded excluded doc",
                                "status": "approved",
                                "presentation": "superseded",
                                "verification_state": "not-applicable",
                                "superseded_by": ["PA-002"],
                                "reason": "superseded",
                            },
                            {
                                "project": "proj-a",
                                "doc_id": "PA-HASH-EX",
                                "snippet": "Tampered excluded doc",
                                "status": "approved",
                                "presentation": "active",
                                "verification_state": "SOURCE_HASH_MISMATCH",
                                "superseded_by": [],
                                "reason": "verification_failed",
                            },
                        ],
                        "hits": [
                            {
                                "project": "proj-a",
                                "doc_id": "PA-HIT-IN-PLANNER",
                                "snippet": "Unexpected hit in planner output",
                                "status": "approved",
                                "presentation": "active",
                                "verification_state": "verified",
                                "superseded_by": [],
                            }
                        ],
                    },
                },
            )

        cfg = MemoryConfig(rag_enabled=True, rag_root="rag_dir")
        res = load_dual_memory(cfg, "check", runner=planner_runner, environ={})
        self.assertEqual(
            res.constraints,
            (
                "[proj-a:SHARED-001] Approved verified rule",
                "[proj-a:PA-002] Approved NA rule",
            ),
        )
        self.assertEqual(len(res.retrieved_data), 12)
        by_key = {
            (m["project"], m["doc_id"], m["source"]): m
            for m in (_extract_meta(item) for item in res.retrieved_data)
        }
        # Missing fields keep None instead of default-filling.
        miss_all = by_key[(None, None, "planner.constraints")]
        self.assertIsNone(miss_all["status"])
        self.assertIsNone(miss_all["presentation"])
        self.assertIsNone(miss_all["verification_state"])
        self.assertEqual(
            miss_all["reason"], "missing_fields:status,presentation,verification_state"
        )
        self.assertEqual(
            by_key[("proj-a", "R-MISS-VER", "planner.constraints")]["reason"],
            "missing_fields:verification_state",
        )
        self.assertEqual(
            by_key[("proj-a", "R-MISS-PRES", "planner.constraints")]["reason"],
            "missing_fields:presentation",
        )
        self.assertEqual(
            by_key[("proj-a", "R-MISS-STATUS", "planner.constraints")]["reason"],
            "missing_fields:status",
        )
        self.assertEqual(
            by_key[("proj-a", "PA-DRAFT-IN-C", "planner.constraints")]["reason"],
            "not_approved",
        )
        self.assertEqual(
            by_key[("proj-a", "PA-SUP-IN-C", "planner.constraints")]["reason"],
            "superseded",
        )
        self.assertEqual(
            by_key[("proj-a", "PA-SUP-IN-C", "planner.constraints")]["superseded_by"],
            ["PA-NEW"],
        )
        self.assertEqual(
            by_key[("proj-a", "PA-HASH-IN-C", "planner.constraints")]["reason"],
            "verification_failed",
        )
        self.assertEqual(
            by_key[("proj-b", "SHARED-001", "planner.excluded")]["status"],
            "draft",
        )
        self.assertEqual(
            by_key[("proj-b", "SHARED-001", "planner.excluded")]["reason"],
            "not_approved",
        )
        self.assertEqual(
            by_key[("proj-a", "PA-SUP-EX", "planner.excluded")]["superseded_by"],
            ["PA-002"],
        )
        self.assertEqual(
            by_key[("proj-a", "PA-SUP-EX", "planner.excluded")]["reason"],
            "superseded",
        )
        self.assertEqual(
            by_key[("proj-a", "PA-HASH-EX", "planner.excluded")]["verification_state"],
            "SOURCE_HASH_MISMATCH",
        )
        self.assertEqual(
            by_key[("proj-a", "PA-HASH-EX", "planner.excluded")]["reason"],
            "verification_failed",
        )
        self.assertEqual(
            by_key[("proj-a", "PA-HIT-IN-PLANNER", "planner.hits")]["reason"],
            "unverified_hit",
        )

    def test_ac_payload_formats_hits_constraints_and_results(self) -> None:
        cases = [
            (
                "explorer_hits",
                {"hits": [{"relative_path": "docs/a.md", "snippet": "Explorer hit"}]},
                ("[docs/a.md] Explorer hit",),
            ),
            (
                "planner_constraints",
                {"constraints": [{"relative_path": "docs/b.md", "snippet": "Planner constraint"}]},
                ("[docs/b.md] Planner constraint",),
            ),
            (
                "legacy_results",
                {"results": [{"title": "Legacy", "summary": "Fallback item"}]},
                ("[Legacy] Fallback item",),
            ),
        ]
        for label, payload, expected in cases:
            with self.subTest(ac_format=label):
                def ac_runner(
                    argv: Sequence[str],
                    *,
                    timeout: float,
                    env: Optional[Mapping[str, str]] = None,
                    cwd: Optional[str] = None,
                ) -> subprocess.CompletedProcess:
                    del timeout, env, cwd
                    return _ok_proc(argv, {"ok": True, "payload": payload})

                cfg = MemoryConfig(ac_enabled=True, ac_root="ac_dir")
                res = load_dual_memory(cfg, "query", runner=ac_runner, environ={})
                self.assertEqual(res.ac_status, "ok")
                self.assertEqual(res.retrieved_data, expected)
                self.assertEqual(res.to_summary()["ac"]["count"], len(expected))

    # @bdd-scenario: @memory:fault-tolerance
    def test_soft_degrade_vs_fail_closed_and_secret_redaction(self) -> None:
        secret_val = "-".join(["mem", "test", "cred", "alpha42"])
        key_name = "MCTS_SYSTEM2_API_KEY"
        env = {key_name: secret_val}

        failure_modes = [
            ("timeout", subprocess.TimeoutExpired(cmd=["tw_adapter.py"], timeout=1.0)),
            ("missing", FileNotFoundError(2, "No such file", "tw_adapter.py")),
            (
                "nonzero",
                subprocess.CompletedProcess(
                    args=["tw_adapter.py"],
                    returncode=2,
                    stdout="",
                    stderr=f"auth failed with {secret_val}",
                ),
            ),
            (
                "bad_json",
                subprocess.CompletedProcess(
                    args=["tw_adapter.py"],
                    returncode=0,
                    stdout="{not-json",
                    stderr="",
                ),
            ),
            (
                "ok_false",
                subprocess.CompletedProcess(
                    args=["tw_adapter.py"],
                    returncode=0,
                    stdout=json.dumps({"ok": False, "error": f"bad {secret_val}"}),
                    stderr="",
                ),
            ),
        ]

        for label, rag_outcome in failure_modes:
            with self.subTest(mode=label):
                def mixed_runner(
                    argv: Sequence[str],
                    *,
                    timeout: float,
                    env: Optional[Mapping[str, str]] = None,
                    cwd: Optional[str] = None,
                ) -> subprocess.CompletedProcess:
                    del timeout, env, cwd
                    if any("tw_adapter.py" in tok for tok in argv):
                        if isinstance(rag_outcome, BaseException):
                            raise rag_outcome
                        return rag_outcome
                    return _ok_proc(
                        argv,
                        {"ok": True, "payload": {"hits": ["AC surviving item"]}},
                    )

                cfg_soft = MemoryConfig(
                    rag_enabled=True,
                    ac_enabled=True,
                    require_memory=False,
                    timeout=1.0,
                )
                soft_res = load_dual_memory(
                    cfg_soft, "query", runner=mixed_runner, environ=env
                )
                self.assertEqual(soft_res.rag_status, "degraded")
                self.assertEqual(soft_res.ac_status, "ok")
                self.assertEqual(soft_res.constraints, ())
                self.assertEqual(soft_res.retrieved_data, ("AC surviving item",))
                self.assertEqual(len(soft_res.warnings), 1)
                self.assertNotIn(secret_val, soft_res.warnings[0])

                cfg_strict = MemoryConfig(
                    rag_enabled=True,
                    ac_enabled=True,
                    require_memory=True,
                    timeout=1.0,
                )
                with self.assertRaises(MemoryUnavailable) as ctx:
                    load_dual_memory(
                        cfg_strict, "query", runner=mixed_runner, environ=env
                    )
                self.assertNotIn(secret_val, str(ctx.exception))

    def test_missing_ac_cli_and_file_not_found_deidentify_absolute_paths(self) -> None:
        fictional_prefix = "/".join(("", "Users", "fictional-owner", "private-workspace"))
        fictional_ac_root = f"{fictional_prefix}/ac-repo"
        cfg = MemoryConfig(ac_enabled=True, ac_root=fictional_ac_root)

        result = load_dual_memory(cfg, "query", environ={})
        self.assertEqual(result.ac_status, "degraded")
        self.assertEqual(len(result.warnings), 1)
        self.assertIn("missing executable or script", result.warnings[0])
        self.assertIn("src/agent_context/cli.py", result.warnings[0])
        self.assertNotIn(fictional_ac_root, result.warnings[0])
        self.assertNotIn(fictional_prefix, result.warnings[0])

        summary_json = json.dumps(result.to_summary(), ensure_ascii=False)
        self.assertNotIn(fictional_ac_root, summary_json)
        self.assertNotIn(fictional_prefix, summary_json)

        def missing_exe_runner(
            argv: Sequence[str],
            *,
            timeout: float,
            env: Optional[Mapping[str, str]] = None,
            cwd: Optional[str] = None,
        ) -> subprocess.CompletedProcess:
            del argv, timeout, env, cwd
            raise FileNotFoundError(
                2, "No such file or directory", f"{fictional_prefix}/venv/bin/python"
            )

        runner_result = load_dual_memory(
            cfg, "query", runner=missing_exe_runner, environ={}
        )
        self.assertEqual(runner_result.ac_status, "degraded")
        self.assertEqual(len(runner_result.warnings), 1)
        self.assertIn("missing executable or script", runner_result.warnings[0])
        self.assertIn("python", runner_result.warnings[0])
        self.assertNotIn(fictional_prefix, runner_result.warnings[0])

        runner_summary_json = json.dumps(runner_result.to_summary(), ensure_ascii=False)
        self.assertNotIn(fictional_prefix, runner_summary_json)

    def test_missing_rag_script_and_warning_branches_redact_absolute_paths(self) -> None:
        fictional_prefix = "/".join(("", "Users", "fictional-owner", "private-workspace"))
        fictional_rag_root = f"{fictional_prefix}/missing-rag"
        cfg_missing = MemoryConfig(rag_enabled=True, rag_root=fictional_rag_root)

        result = load_dual_memory(cfg_missing, "audit missing adapter", environ={})
        self.assertEqual(result.rag_status, "degraded")
        self.assertEqual(len(result.warnings), 1)
        self.assertIn("exit code 2", result.warnings[0])
        self.assertNotIn(fictional_prefix, result.warnings[0])
        self.assertNotIn(fictional_rag_root, result.warnings[0])
        self.assertNotIn(sys.executable, result.warnings[0])
        self.assertIsNone(
            re.search(r"(?<![A-Za-z0-9_.\-])/(?:[^\s'\"`()\[\]{}:;,]+/)+", result.warnings[0])
        )
        summary_json = json.dumps(result.to_summary(), ensure_ascii=False)
        self.assertNotIn(fictional_prefix, summary_json)
        self.assertNotIn(fictional_rag_root, summary_json)
        self.assertNotIn(sys.executable, summary_json)

        cfg_missing_strict = MemoryConfig(
            rag_enabled=True,
            rag_root=fictional_rag_root,
            require_memory=True,
        )
        with self.assertRaises(MemoryUnavailable) as strict_ctx:
            load_dual_memory(cfg_missing_strict, "audit missing adapter", environ={})
        self.assertNotIn(fictional_prefix, str(strict_ctx.exception))
        self.assertNotIn(sys.executable, str(strict_ctx.exception))

        spaced_rag_db = f"{fictional_prefix}/my data/rag.sqlite"
        win_db = "\\".join(("C:", "Users", "fictional-owner", "private data", "rag.sqlite"))
        cases = [
            (
                "nonzero_posix_and_rag_db",
                MemoryConfig(rag_enabled=True, rag_root=fictional_rag_root, rag_db=spaced_rag_db),
                subprocess.CompletedProcess(
                    args=["tw_adapter.py"],
                    returncode=2,
                    stdout="",
                    stderr=(
                        f"cannot open {spaced_rag_db} via "
                        "/opt/private/tool/bin.py: missing --db"
                    ),
                ),
                ("exit code 2", "--db", "<path>"),
                (fictional_prefix, spaced_rag_db, "my data", "/opt/private"),
            ),
            (
                "nonzero_windows_paths",
                MemoryConfig(rag_enabled=True, rag_root=fictional_rag_root, rag_db=win_db),
                subprocess.CompletedProcess(
                    args=["tw_adapter.py"],
                    returncode=2,
                    stdout="",
                    stderr=(
                        f"failed reading {win_db} and "
                        r"D:\other-owner\workspace\tool.py (exit)"
                    ),
                ),
                ("exit code 2", "<path>"),
                (fictional_prefix, "fictional-owner", "private data", r"D:\other-owner"),
            ),
            (
                "nonzero_windows_forward_slash",
                MemoryConfig(rag_enabled=True, rag_root=fictional_rag_root),
                subprocess.CompletedProcess(
                    args=["tw_adapter.py"],
                    returncode=1,
                    stdout="",
                    stderr="missing D:/other-owner/workspace/rag.sqlite for --db",
                ),
                ("exit code 1", "--db", "<path>"),
                ("D:/other-owner", "other-owner"),
            ),
            (
                "ok_false_with_abs_paths",
                MemoryConfig(rag_enabled=True, rag_root=fictional_rag_root, rag_db=spaced_rag_db),
                subprocess.CompletedProcess(
                    args=["tw_adapter.py"],
                    returncode=0,
                    stdout=json.dumps(
                        {
                            "ok": False,
                            "error": (
                                f"db error at {spaced_rag_db} "
                                f"and C:\\secret\\file.db"
                            ),
                        }
                    ),
                    stderr="",
                ),
                ("query failed:", "<path>"),
                (fictional_prefix, "my data", r"C:\secret"),
            ),
        ]

        for label, cfg_case, proc_outcome, must_contain, must_not_contain in cases:
            with self.subTest(case=label):
                def stub_runner(
                    argv: Sequence[str],
                    *,
                    timeout: float,
                    env: Optional[Mapping[str, str]] = None,
                    cwd: Optional[str] = None,
                    outcome: subprocess.CompletedProcess = proc_outcome,
                ) -> subprocess.CompletedProcess:
                    del argv, timeout, env, cwd
                    return outcome

                case_res = load_dual_memory(
                    cfg_case, "audit warning redaction", runner=stub_runner, environ={}
                )
                self.assertEqual(case_res.rag_status, "degraded")
                self.assertEqual(len(case_res.warnings), 1)
                warn = case_res.warnings[0]
                case_summary_json = json.dumps(case_res.to_summary(), ensure_ascii=False)
                for expected in must_contain:
                    self.assertIn(expected, warn)
                for forbidden in must_not_contain:
                    self.assertNotIn(forbidden, warn)
                    self.assertNotIn(forbidden, case_summary_json)

    def test_warning_redaction_covers_single_segment_unc_home_and_preserves_non_paths(self) -> None:
        repro_cases = [
            ("single_segment_posix", "/fictional-private.sqlite"),
            ("windows_unc", r"\\fictional-host\private-share\rag.sqlite"),
            ("home_posix", "~/private/rag.sqlite"),
            ("home_windows", r"~\private\rag.sqlite"),
        ]
        for label, unconfigured_path in repro_cases:
            with self.subTest(case=label):
                def stderr_runner(
                    argv: Sequence[str],
                    *,
                    timeout: float,
                    env: Optional[Mapping[str, str]] = None,
                    cwd: Optional[str] = None,
                    target_path: str = unconfigured_path,
                ) -> subprocess.CompletedProcess:
                    del argv, timeout, env, cwd
                    return subprocess.CompletedProcess(
                        args=["tw_adapter.py"],
                        returncode=2,
                        stdout="",
                        stderr=f"cannot read {target_path}: permission denied",
                    )

                cfg_soft = MemoryConfig(
                    rag_enabled=True,
                    rag_root="rag_dir",
                    require_memory=False,
                )
                soft_res = load_dual_memory(
                    cfg_soft,
                    "audit warning redaction",
                    runner=stderr_runner,
                    environ={},
                )
                self.assertEqual(soft_res.rag_status, "degraded")
                self.assertEqual(len(soft_res.warnings), 1)
                self.assertIn("<path>: permission denied", soft_res.warnings[0])
                self.assertNotIn(unconfigured_path, soft_res.warnings[0])

                summary = json.loads(json.dumps(soft_res.to_summary(), ensure_ascii=False))
                self.assertEqual(len(summary["warnings"]), 1)
                self.assertIn("<path>: permission denied", summary["warnings"][0])
                self.assertNotIn(unconfigured_path, summary["warnings"][0])

                cfg_strict = MemoryConfig(
                    rag_enabled=True,
                    rag_root="rag_dir",
                    require_memory=True,
                )
                with self.assertRaises(MemoryUnavailable) as strict_ctx:
                    load_dual_memory(
                        cfg_strict,
                        "audit warning redaction",
                        runner=stderr_runner,
                        environ={},
                    )
                strict_msg = str(strict_ctx.exception)
                self.assertIn("<path>: permission denied", strict_msg)
                self.assertNotIn(unconfigured_path, strict_msg)

        # Preserve non-path text, bare "/", URLs, flags, ratios, and redaction markers,
        # while redacting unconfigured paths and preserving trailing punctuation.
        def preserve_runner(
            argv: Sequence[str],
            *,
            timeout: float,
            env: Optional[Mapping[str, str]] = None,
            cwd: Optional[str] = None,
        ) -> subprocess.CompletedProcess:
            del argv, timeout, env, cwd
            return subprocess.CompletedProcess(
                args=["tw_adapter.py"],
                returncode=2,
                stdout="",
                stderr=(
                    'src/agent_context/cli.py --db 1/2 timed out "/" '
                    "http://example.com/a/b " + "Bearer " + "tok_secret99 [REDACTED] "
                    r"at /fictional-private.sqlite, (\\fictional-host\private-share\rag.sqlite) "
                    "and ~/private/rag.sqlite."
                ),
            )

        cfg_preserve = MemoryConfig(rag_enabled=True, rag_root="rag_dir")
        preserve_res = load_dual_memory(
            cfg_preserve,
            "audit non-path preservation",
            runner=preserve_runner,
            environ={},
        )
        warn = preserve_res.warnings[0]
        summary_warn = preserve_res.to_summary()["warnings"][0]
        for target_warn in (warn, summary_warn):
            for kept in (
                "src/agent_context/cli.py",
                "--db",
                "1/2",
                "timed out",
                "exit code 2",
                '"/"',
                "http://example.com/a/b",
                "Bearer [REDACTED]",
                "[REDACTED]",
                "at <path>, (<path>) and <path>.",
            ):
                self.assertIn(kept, target_warn)
            for leaked in (
                "/fictional-private.sqlite",
                r"\\fictional-host\private-share\rag.sqlite",
                "~/private/rag.sqlite",
                "tok_secret99",
            ):
                self.assertNotIn(leaked, target_warn)

    def test_warning_redaction_covers_angle_brackets_and_semicolon_boundaries(self) -> None:
        angle_cases = [
            ("multi_segment_posix", "/fictional/private.sqlite"),
            ("single_segment_posix", "/fictional-private.sqlite"),
            ("windows_unc", r"\\fictional-host\private-share\rag.sqlite"),
            ("home_posix", "~/private/rag.sqlite"),
            ("home_windows", r"~\private\rag.sqlite"),
            ("windows_drive", "\\".join(("C:", "Users", "bob", "rag.sqlite"))),
        ]
        for label, unconfigured_path in angle_cases:
            with self.subTest(case=f"angle_{label}"):
                def angle_runner(
                    argv: Sequence[str],
                    *,
                    timeout: float,
                    env: Optional[Mapping[str, str]] = None,
                    cwd: Optional[str] = None,
                    target_path: str = unconfigured_path,
                ) -> subprocess.CompletedProcess:
                    del argv, timeout, env, cwd
                    return subprocess.CompletedProcess(
                        args=["tw_adapter.py"],
                        returncode=2,
                        stdout="",
                        stderr=f"cannot read <{target_path}>: permission denied",
                    )

                soft_res = load_dual_memory(
                    MemoryConfig(rag_enabled=True, rag_root="rag_dir"),
                    "audit angle bracket redaction",
                    runner=angle_runner,
                    environ={},
                )
                self.assertEqual(soft_res.rag_status, "degraded")
                self.assertEqual(len(soft_res.warnings), 1)
                summary_warn = soft_res.to_summary()["warnings"][0]
                for target_warn in (soft_res.warnings[0], summary_warn):
                    self.assertIn("cannot read <<path>>: permission denied", target_warn)
                    self.assertNotIn(unconfigured_path, target_warn)

                with self.assertRaises(MemoryUnavailable) as strict_ctx:
                    load_dual_memory(
                        MemoryConfig(
                            rag_enabled=True,
                            rag_root="rag_dir",
                            require_memory=True,
                        ),
                        "audit angle bracket redaction",
                        runner=angle_runner,
                        environ={},
                    )
                strict_msg = str(strict_ctx.exception)
                self.assertIn("cannot read <<path>>: permission denied", strict_msg)
                self.assertNotIn(unconfigured_path, strict_msg)

        # Semicolon-delimited paths, configured prefix inside <...>, and non-path controls.
        def mixed_runner(
            argv: Sequence[str],
            *,
            timeout: float,
            env: Optional[Mapping[str, str]] = None,
            cwd: Optional[str] = None,
        ) -> subprocess.CompletedProcess:
            del argv, timeout, env, cwd
            return subprocess.CompletedProcess(
                args=["tw_adapter.py"],
                returncode=2,
                stdout="",
                stderr=(
                    "paths=/opt/a;/fictional/private.sqlite;/fictional-private.sqlite;"
                    r"\\fictional-host\private-share\rag.sqlite;~/private/rag.sqlite;"
                    + "\\".join(("C:", "Users", "bob", "rag.sqlite"))
                    + " "
                    "cfg=</opt/rag/sub.db> "
                    'http://example.com/a/b <https://example.com/a/b> status/code "/" </>'
                ),
            )

        mixed_res = load_dual_memory(
            MemoryConfig(rag_enabled=True, rag_root="rag_dir", rag_db="/opt/rag"),
            "audit semicolon and url preservation",
            runner=mixed_runner,
            environ={},
        )
        mixed_warn = mixed_res.warnings[0]
        mixed_summary_warn = mixed_res.to_summary()["warnings"][0]
        for target_warn in (mixed_warn, mixed_summary_warn):
            for kept in (
                "paths=<path>;<path>;<path>;<path>;<path>;<path>",
                "cfg=<<path>>",
                "http://example.com/a/b",
                "<https://example.com/a/b>",
                "status/code",
                '"/"',
                "</>",
            ):
                self.assertIn(kept, target_warn)
            for leaked in (
                "/opt/a",
                "/fictional/private.sqlite",
                "/fictional-private.sqlite",
                r"\\fictional-host\private-share\rag.sqlite",
                "~/private/rag.sqlite",
                "\\".join(("C:", "Users", "bob", "rag.sqlite")),
                "/opt/rag/sub.db",
            ):
                self.assertNotIn(leaked, target_warn)

    def test_all_memory_bdd_scenarios_bound_to_tests(self) -> None:
        feature_path = REPO_ROOT / "features" / "memory" / "dual-memory-readonly.feature"
        feature_text = feature_path.read_text(encoding="utf-8")
        feature_tags: Set[str] = set(_MEMORY_TAG_RE.findall(feature_text))
        self.assertEqual(len(feature_tags), 6)

        bound_tags: Set[str] = set()
        for test_file in sorted((REPO_ROOT / "tests").glob("test_memory_*.py")):
            src = test_file.read_text(encoding="utf-8")
            tree = ast.parse(src)
            test_func_ranges: List[tuple[int, int]] = []
            for node in ast.walk(tree):
                if isinstance(node, ast.FunctionDef) and node.name.startswith("test_"):
                    end_lineno = getattr(node, "end_lineno", node.lineno)
                    test_func_ranges.append((max(1, node.lineno - 5), end_lineno))

            with test_file.open("r", encoding="utf-8") as fh:
                for tok in tokenize.generate_tokens(fh.readline):
                    if tok.type == tokenize.COMMENT:
                        match = _BDD_SCENARIO_COMMENT_RE.match(tok.string.strip())
                        if match:
                            line_no = tok.start[0]
                            in_test = any(
                                start <= line_no <= end
                                for start, end in test_func_ranges
                            )
                            self.assertTrue(
                                in_test,
                                f"{test_file.name}:{line_no} @bdd-scenario must be attached to a test_* method",
                            )
                            bound_tags.add(match.group(1))

        missing = sorted(feature_tags - bound_tags)
        self.assertEqual(missing, [], f"Unbound @memory:* BDD scenarios: {missing}")


if __name__ == "__main__":
    unittest.main()
