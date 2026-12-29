from __future__ import annotations

import contextlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Dict, Iterator, List, Optional

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
SCRATCH_MEMORY_ROOT = REPO_ROOT / ".scratch" / "dual-memory-tests"

if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from mcts_engine.local_llm_server import LocalChatServer
from mcts_engine.memory_bridge import (
    ENV_AC_CONFIG_DIR,
    ENV_AC_LOCAL_CONFIG,
    ENV_AC_PYTHON,
    ENV_AC_ROOT,
    ENV_RAG_DB,
    ENV_RAG_ROOT,
)
from mcts_engine.rollback import ROLLBACK_ENV_VAR

_MEMORY_ENV_KEYS = (
    ENV_RAG_ROOT,
    ENV_RAG_DB,
    ENV_AC_ROOT,
    ENV_AC_PYTHON,
    ENV_AC_CONFIG_DIR,
    ENV_AC_LOCAL_CONFIG,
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


def _build_cli_cred() -> str:
    return "-".join(["mem", "cli", "cred", "77"])


def _run_cli(
    args: List[str],
    *,
    cwd: Path,
    extra_env: Optional[Dict[str, str]] = None,
) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    for key in _MEMORY_ENV_KEYS:
        env.pop(key, None)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONPATH"] = str(SRC_DIR)
    env["MCTS_SYSTEM2_API_KEY"] = _build_cli_cred()
    env[ROLLBACK_ENV_VAR] = "1"
    if extra_env:
        env.update(extra_env)
    return subprocess.run(
        [sys.executable, "-m", "mcts_engine", *args],
        cwd=str(cwd),
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )


def _create_stub_memory_repos(
    base: Path,
    *,
    rag_label: str = "Loaded RAG constraint",
    ac_label: str = "Loaded AC item",
    prefix: str = "",
) -> tuple[Path, Path]:
    rag_root = base / f"{prefix}rag_repo"
    rag_script = rag_root / "setup" / "rag-lib" / "teamwork" / "tw_adapter.py"
    rag_script.parent.mkdir(parents=True, exist_ok=True)
    rag_script.write_text(
        "\n".join(
            [
                "import argparse, json, sys",
                "if '--query' in sys.argv:",
                "    sys.stderr.write('unexpected --query flag\\n')",
                "    sys.exit(2)",
                "parser = argparse.ArgumentParser()",
                "sub = parser.add_subparsers(dest='cmd', required=True)",
                "for name in ('explorer', 'planner'):",
                "    p = sub.add_parser(name)",
                "    p.add_argument('--text', required=True)",
                "    p.add_argument('--db', required=True)",
                "    p.add_argument('--project', default=None)",
                "args = parser.parse_args()",
                f"print(json.dumps({{'role': args.cmd, 'ok': True, 'payload': {{'query': {{'text': args.text}}, 'constraints': [{{'id': 'R1', 'constraint': {rag_label!r}, 'status': 'approved', 'presentation': 'active', 'verification_state': 'verified', 'superseded_by': []}}], 'excluded': [], 'warnings': []}}}}))",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    ac_root = base / f"{prefix}ac_repo"
    pkg = ac_root / "src" / "agent_context"
    pkg.mkdir(parents=True, exist_ok=True)
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "cli.py").write_text(
        "\n".join(
            [
                "import argparse, json, sys",
                "if '--query' in sys.argv:",
                "    sys.stderr.write('unexpected --query flag\\n')",
                "    sys.exit(2)",
                "parser = argparse.ArgumentParser()",
                "parser.add_argument('workflow')",
                "parser.add_argument('role', choices=('explorer', 'planner'))",
                "parser.add_argument('--text', required=True)",
                "parser.add_argument('--config-dir', default=None)",
                "parser.add_argument('--local-config', default=None)",
                "args = parser.parse_args()",
                "if args.workflow != 'workflow':",
                "    sys.exit(2)",
                f"print(json.dumps({{'ok': True, 'payload': {{'query': {{'text': args.text, 'scope': 'default', 'limit': 10}}, 'result': 'HITS', 'hits': [{{'source_root_id': 'ac', 'relative_path': 'docs/ctx.md', 'snippet': {ac_label!r}}}], 'warnings': []}}}}))",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    return rag_root, ac_root


class MemoryCliIntegrationTests(unittest.TestCase):
    """CLI integration tests for dual-memory flags, env auto-enable, merge order, and compat."""

    # @bdd-scenario: @memory:backward-compatible-disabled
    def test_disabled_memory_preserves_legacy_output_when_unconfigured(self) -> None:
        server = LocalChatServer()
        server.start()
        self.addCleanup(server.stop)
        server.queue_candidates(
            [{"action_id": "act_done", "description": "Done [goal_reached]", "probability": 0.9}]
        )
        server.queue_chat_content("Legacy output")

        with _workspace_temp_dir() as root:
            proc = _run_cli(
                [
                    "run",
                    "--goal",
                    "Legacy run",
                    "--system2-url",
                    server.base_url,
                    "--no-save-trajectory",
                ],
                cwd=root,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            payload = json.loads(proc.stdout)
            self.assertNotIn("memory_context", payload)
            self.assertEqual(
                set(payload.keys()),
                {
                    "command",
                    "tree_id",
                    "stop_reason",
                    "viable",
                    "final_output",
                    "golden_trajectory",
                    "iterations",
                    "effective_mode",
                    "rollback_triggered",
                    "rollback_reason",
                    "system1_calls_after_rollback",
                    "trajectory_saved",
                    "trajectory_reason",
                    "trajectory_path",
                    "search_tree_path",
                },
            )

    def test_env_vars_auto_enable_memory_and_cli_flags_override(self) -> None:
        server = LocalChatServer()
        server.start()
        self.addCleanup(server.stop)
        server.queue_candidates(
            [{"action_id": "act_done", "description": "Done [goal_reached]", "probability": 0.9}]
        )
        server.queue_chat_content("Env-enabled output")

        with _workspace_temp_dir() as root:
            env_db = root / "env_rag.sqlite"
            cli_db = root / "cli_rag.sqlite"
            env_db.write_text("", encoding="utf-8")
            cli_db.write_text("", encoding="utf-8")
            env_rag, env_ac = _create_stub_memory_repos(
                root,
                rag_label="Env RAG constraint",
                ac_label="Env AC item",
                prefix="env_",
            )
            cli_rag, _ = _create_stub_memory_repos(
                root,
                rag_label="CLI RAG override",
                ac_label="Unused AC",
                prefix="cli_",
            )
            proc = _run_cli(
                [
                    "run",
                    "--goal",
                    "Auto-enable via env",
                    "--system2-url",
                    server.base_url,
                    "--no-save-trajectory",
                    "--rag-root",
                    str(cli_rag),
                    "--rag-db",
                    str(cli_db),
                ],
                cwd=root,
                extra_env={
                    ENV_RAG_ROOT: str(env_rag),
                    ENV_RAG_DB: str(env_db),
                    ENV_AC_ROOT: str(env_ac),
                },
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            payload = json.loads(proc.stdout)
            self.assertIn("memory_context", payload)
            mem_ctx = payload["memory_context"]
            self.assertEqual(mem_ctx["order"], ["rag", "ac"])
            self.assertEqual(mem_ctx["rag"], {"status": "ok", "count": 1})
            self.assertEqual(mem_ctx["ac"], {"status": "ok", "count": 1})
            first_req_text = json.dumps(server.received_payloads[0], ensure_ascii=False)
            self.assertIn("CLI RAG override", first_req_text)
            self.assertNotIn("Env RAG constraint", first_req_text)
            self.assertIn("Env AC item", first_req_text)

    # @bdd-scenario: @memory:merge-preserve-manual
    def test_enabled_memory_merges_after_manual_items_and_outputs_summary(self) -> None:
        server = LocalChatServer()
        server.start()
        self.addCleanup(server.stop)
        server.queue_candidates(
            [{"action_id": "act_done", "description": "Done [goal_reached]", "probability": 0.9}]
        )
        server.queue_chat_content("Memory-aware output")

        with _workspace_temp_dir() as root:
            rag_db = root / "rag.sqlite"
            rag_db.write_text("", encoding="utf-8")
            rag_root, ac_root = _create_stub_memory_repos(root)
            proc = _run_cli(
                [
                    "run",
                    "--goal",
                    "Solve with memory",
                    "--system2-url",
                    server.base_url,
                    "--no-save-trajectory",
                    "--domain-rule",
                    "Manual domain rule",
                    "--constraint",
                    "Manual constraint",
                    "--retrieved-data",
                    "Manual retrieved item",
                    "--memory-rag",
                    "--memory-ac",
                    "--rag-root",
                    str(rag_root),
                    "--rag-db",
                    str(rag_db),
                    "--ac-root",
                    str(ac_root),
                ],
                cwd=root,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            payload = json.loads(proc.stdout)
            self.assertIn("memory_context", payload)
            mem_ctx = payload["memory_context"]
            self.assertEqual(mem_ctx["order"], ["rag", "ac"])
            self.assertEqual(mem_ctx["rag"]["status"], "ok")
            self.assertEqual(mem_ctx["ac"]["status"], "ok")
            self.assertEqual(mem_ctx["rag"]["count"], 1)
            self.assertEqual(mem_ctx["ac"]["count"], 1)

            # Verify System 2 received manual items BEFORE loaded memory items
            self.assertGreaterEqual(len(server.received_payloads), 1)
            first_req_text = json.dumps(server.received_payloads[0], ensure_ascii=False)
            self.assertIn("Manual domain rule", first_req_text)
            idx_manual_c = first_req_text.find("Manual constraint")
            idx_loaded_c = first_req_text.find("Loaded RAG constraint")
            self.assertNotEqual(idx_manual_c, -1)
            self.assertNotEqual(idx_loaded_c, -1)
            self.assertLess(idx_manual_c, idx_loaded_c)

            idx_manual_d = first_req_text.find("Manual retrieved item")
            idx_loaded_d = first_req_text.find("Loaded AC item")
            self.assertNotEqual(idx_manual_d, -1)
            self.assertNotEqual(idx_loaded_d, -1)
            self.assertLess(idx_manual_d, idx_loaded_d)

    # @bdd-scenario: @memory:fault-tolerance
    def test_require_memory_exits_nonzero_on_failure_and_rejects_bad_timeout(self) -> None:
        server = LocalChatServer()
        server.start()
        self.addCleanup(server.stop)

        with _workspace_temp_dir() as root:
            req_before = server.request_count
            proc_fail = _run_cli(
                [
                    "run",
                    "--goal",
                    "Fail closed",
                    "--system2-url",
                    server.base_url,
                    "--no-save-trajectory",
                    "--memory-rag",
                    "--rag-root",
                    str(root / "nonexistent_rag"),
                    "--require-memory",
                ],
                cwd=root,
            )
            self.assertNotEqual(proc_fail.returncode, 0)
            self.assertIn("MemoryUnavailable", proc_fail.stderr)
            self.assertEqual(server.request_count, req_before)

            for bad_timeout in ("0", "-2", "nan", "inf"):
                with self.subTest(timeout=bad_timeout):
                    proc_bad_t = _run_cli(
                        [
                            "run",
                            "--goal",
                            "Bad timeout",
                            "--system2-url",
                            server.base_url,
                            "--no-save-trajectory",
                            "--memory-timeout",
                            bad_timeout,
                        ],
                        cwd=root,
                    )
                    self.assertNotEqual(proc_bad_t.returncode, 0)
                    self.assertIn("ConfigError", proc_bad_t.stderr)
                    self.assertEqual(server.request_count, req_before)

    # @bdd-scenario: @memory:readonly-guardrail
    def test_soft_degrade_and_guardrail_rejection_via_cli(self) -> None:
        server = LocalChatServer()
        server.start()
        self.addCleanup(server.stop)
        server.queue_candidates(
            [{"action_id": "act_done", "description": "Done [goal_reached]", "probability": 0.9}]
        )
        server.queue_chat_content("Degraded output")

        with _workspace_temp_dir() as root:
            _, ac_root = _create_stub_memory_repos(root)

            # Soft degrade when RAG is missing and --require-memory is not set
            proc_soft = _run_cli(
                [
                    "run",
                    "--goal",
                    "Proceed with degraded RAG",
                    "--system2-url",
                    server.base_url,
                    "--no-save-trajectory",
                    "--memory-rag",
                    "--memory-ac",
                    "--rag-root",
                    str(root / "missing_rag"),
                    "--ac-root",
                    str(ac_root),
                    "--memory-query",
                    "Custom query",
                ],
                cwd=root,
            )
            self.assertEqual(proc_soft.returncode, 0, msg=proc_soft.stderr)
            soft_payload = json.loads(proc_soft.stdout)
            mem_ctx = soft_payload["memory_context"]
            self.assertEqual(mem_ctx["order"], ["rag", "ac"])
            self.assertEqual(mem_ctx["rag"]["status"], "degraded")
            self.assertEqual(mem_ctx["ac"]["status"], "ok")
            self.assertEqual(len(mem_ctx["warnings"]), 1)

            # Guardrail violation must fail closed even without --require-memory
            req_before = server.request_count
            proc_guard = _run_cli(
                [
                    "run",
                    "--goal",
                    "Attempt unsafe traversal",
                    "--system2-url",
                    server.base_url,
                    "--no-save-trajectory",
                    "--memory-rag",
                    "--rag-root",
                    str(root),
                    "--rag-db",
                    "../escape.db",
                ],
                cwd=root,
            )
            self.assertNotEqual(proc_guard.returncode, 0)
            self.assertIn("ContractViolation", proc_guard.stderr)
            self.assertEqual(server.request_count, req_before)

    # @bdd-scenario: @memory:readonly-guardrail
    def test_ac_path_traversal_via_env_and_cli_exits_nonzero_without_inference(self) -> None:
        server = LocalChatServer()
        server.start()
        self.addCleanup(server.stop)

        with _workspace_temp_dir() as root:
            cases = [
                ("env_ac_root", [], {ENV_AC_ROOT: "../other-repo"}),
                ("env_ac_root_colon_sep", [], {ENV_AC_ROOT: "safe:../other-repo"}),
                ("env_ac_root_semicolon_sep", [], {ENV_AC_ROOT: "safe;../other-repo"}),
                ("cli_ac_root", ["--ac-root", "../other-repo"], None),
                ("cli_ac_root_colon_sep", ["--ac-root", "safe:../other-repo"], None),
                ("cli_ac_root_semicolon_sep", ["--ac-root", "safe;../other-repo"], None),
                ("cli_ac_cwd", ["--ac-cwd", "../other-workdir"], None),
            ]
            for label, extra_args, extra_env in cases:
                for require_flag in ([], ["--require-memory"]):
                    with self.subTest(case=label, require_memory=bool(require_flag)):
                        req_before = server.request_count
                        proc = _run_cli(
                            [
                                "run",
                                "--goal",
                                "Attempt AC path traversal",
                                "--system2-url",
                                server.base_url,
                                "--no-save-trajectory",
                                *extra_args,
                                *require_flag,
                            ],
                            cwd=root,
                            extra_env=extra_env,
                        )
                        self.assertNotEqual(proc.returncode, 0)
                        self.assertIn("ContractViolation", proc.stderr)
                        self.assertEqual(server.request_count, req_before)

    # @bdd-scenario: @memory:fault-tolerance
    def test_missing_rag_db_soft_degrades_and_require_memory_exits_nonzero(self) -> None:
        server = LocalChatServer()
        server.start()
        self.addCleanup(server.stop)
        server.queue_candidates(
            [{"action_id": "act_done", "description": "Done [goal_reached]", "probability": 0.9}]
        )
        server.queue_chat_content("Degraded without rag db")

        with _workspace_temp_dir() as root:
            rag_root, ac_root = _create_stub_memory_repos(root)

            proc_soft = _run_cli(
                [
                    "run",
                    "--goal",
                    "Missing rag db soft",
                    "--system2-url",
                    server.base_url,
                    "--no-save-trajectory",
                    "--memory-rag",
                    "--memory-ac",
                    "--rag-root",
                    str(rag_root),
                    "--ac-root",
                    str(ac_root),
                ],
                cwd=root,
            )
            self.assertEqual(proc_soft.returncode, 0, msg=proc_soft.stderr)
            soft_payload = json.loads(proc_soft.stdout)
            mem_ctx = soft_payload["memory_context"]
            self.assertEqual(mem_ctx["order"], ["rag", "ac"])
            self.assertEqual(mem_ctx["rag"]["status"], "degraded")
            self.assertEqual(mem_ctx["ac"]["status"], "ok")
            self.assertTrue(mem_ctx["warnings"])
            self.assertTrue(any("--db" in w for w in mem_ctx["warnings"]))

            req_before = server.request_count
            proc_strict = _run_cli(
                [
                    "run",
                    "--goal",
                    "Missing rag db strict",
                    "--system2-url",
                    server.base_url,
                    "--no-save-trajectory",
                    "--memory-rag",
                    "--memory-ac",
                    "--rag-root",
                    str(rag_root),
                    "--ac-root",
                    str(ac_root),
                    "--require-memory",
                ],
                cwd=root,
            )
            self.assertNotEqual(proc_strict.returncode, 0)
            self.assertIn("MemoryUnavailable", proc_strict.stderr)
            self.assertEqual(server.request_count, req_before)


if __name__ == "__main__":
    unittest.main()
