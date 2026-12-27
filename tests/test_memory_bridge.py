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
                        "ok": True,
                        "payload": {
                            "constraints": [
                                {"id": "R1", "constraint": "Never bypass L1 guard"},
                                "Keep dependencies empty",
                            ],
                            "hits": [{"title": "DocA", "summary": "Read-only memory order"}],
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
                "[R1] Never bypass L1 guard",
                "Keep dependencies empty",
                "[DocA] Read-only memory order",
            ),
        )
        self.assertEqual(
            result.retrieved_data,
            (
                "[docs/arch.md] Previous slice verified",
                "Working context item",
            ),
        )
        self.assertEqual(result.warnings, ())

        summary = result.to_summary()
        self.assertEqual(summary["order"], ["rag", "ac"])
        self.assertEqual(summary["rag"], {"status": "ok", "count": 3})
        self.assertEqual(summary["ac"], {"status": "ok", "count": 2})
        self.assertEqual(
            summary["count"],
            {"constraints": 3, "retrieved_data": 2, "total": 5},
        )
        self.assertEqual(summary["warnings"], [])
        # Must be JSON-serializable
        json.dumps(summary, ensure_ascii=False, allow_nan=False)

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
