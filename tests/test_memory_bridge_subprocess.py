from __future__ import annotations

import contextlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Iterator

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
SCRATCH_MEMORY_ROOT = REPO_ROOT / ".scratch" / "dual-memory-tests"

if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from mcts_engine.errors import MemoryUnavailable
from mcts_engine.memory_bridge import MemoryConfig, load_dual_memory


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


def _write_rag_stub(
    rag_root: Path,
    order_log: Path,
    *,
    sleep_sec: float = 0.0,
    exit_code: int = 0,
) -> None:
    script = rag_root / "setup" / "rag-lib" / "teamwork" / "tw_adapter.py"
    script.parent.mkdir(parents=True, exist_ok=True)
    script.write_text(
        "\n".join(
            [
                "import argparse, json, sys, time",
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
                f"log_path = {str(order_log)!r}",
                "with open(log_path, 'a', encoding='utf-8') as fh:",
                "    fh.write('rag:' + args.cmd + ':' + args.text + '\\n')",
                f"if {sleep_sec} > 0:",
                f"    time.sleep({sleep_sec})",
                f"if {exit_code} != 0:",
                "    sys.stderr.write('rag stub failure\\n')",
                f"    sys.exit({exit_code})",
                "print(json.dumps({'role': args.cmd, 'ok': True, 'payload': {'query': {'text': args.text}, 'constraints': [{'id': 'R1', 'constraint': 'RAG rule 1', 'status': 'approved', 'presentation': 'active', 'verification_state': 'verified', 'superseded_by': []}], 'excluded': [], 'warnings': []}}))",
            ]
        )
        + "\n",
        encoding="utf-8",
    )


def _write_ac_stub(ac_root: Path, order_log: Path, *, sleep_sec: float = 0.0) -> None:
    pkg_dir = ac_root / "src" / "agent_context"
    pkg_dir.mkdir(parents=True, exist_ok=True)
    (pkg_dir / "__init__.py").write_text("", encoding="utf-8")
    (pkg_dir / "cli.py").write_text(
        "\n".join(
            [
                "import argparse, json, sys, time",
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
                f"log_path = {str(order_log)!r}",
                "with open(log_path, 'a', encoding='utf-8') as fh:",
                "    fh.write('ac:' + args.workflow + ' ' + args.role + ':' + args.text + '\\n')",
                f"if {sleep_sec} > 0:",
                f"    time.sleep({sleep_sec})",
                "print(json.dumps({'ok': True, 'payload': {'query': {'text': args.text, 'scope': 'default', 'limit': 10}, 'result': 'HITS', 'hits': [{'source_root_id': 'ac', 'relative_path': 'docs/ac1.md', 'snippet': 'AC memo 1'}], 'warnings': []}}))",
            ]
        )
        + "\n",
        encoding="utf-8",
    )


class MemoryBridgeSubprocessTests(unittest.TestCase):
    """Real subprocess execution tests using workspace-local scratch stub scripts."""

    # @bdd-scenario: @memory:order-rag-before-ac
    def test_real_subprocess_executes_rag_then_ac_without_bytecode(self) -> None:
        with _workspace_temp_dir() as root:
            order_log = root / "order.log"
            rag_root = root / "rag_repo"
            ac_root = root / "ac_repo"
            rag_db = root / "rag.sqlite"
            rag_db.write_text("", encoding="utf-8")
            _write_rag_stub(rag_root, order_log)
            _write_ac_stub(ac_root, order_log)

            cfg = MemoryConfig(
                rag_enabled=True,
                ac_enabled=True,
                rag_root=str(rag_root),
                rag_db=str(rag_db),
                ac_root=str(ac_root),
                rag_subcommand="planner",
                ac_subcommand="explorer",
                timeout=5.0,
            )
            result = load_dual_memory(cfg, "Verify real subprocess", environ={})

            self.assertEqual(result.order, ("rag", "ac"))
            self.assertEqual(result.rag_status, "ok")
            self.assertEqual(result.ac_status, "ok")
            self.assertEqual(result.constraints, ("[R1] RAG rule 1",))
            self.assertEqual(result.retrieved_data, ("[docs/ac1.md] AC memo 1",))
            self.assertEqual(
                order_log.read_text(encoding="utf-8").splitlines(),
                [
                    "rag:planner:Verify real subprocess",
                    "ac:workflow explorer:Verify real subprocess",
                ],
            )
            self.assertFalse((ac_root / "src" / "agent_context" / "__pycache__").exists())

    # @bdd-scenario: @memory:fault-tolerance
    def test_real_subprocess_timeout_soft_degrades_and_require_memory_fails_closed(self) -> None:
        with _workspace_temp_dir() as root:
            order_log = root / "order.log"
            rag_root = root / "rag_repo"
            ac_root = root / "ac_repo"
            rag_db = root / "rag.sqlite"
            rag_db.write_text("", encoding="utf-8")
            _write_rag_stub(rag_root, order_log, sleep_sec=2.0)
            _write_ac_stub(ac_root, order_log)

            cfg_soft = MemoryConfig(
                rag_enabled=True,
                ac_enabled=True,
                rag_root=str(rag_root),
                rag_db=str(rag_db),
                ac_root=str(ac_root),
                timeout=0.15,
                require_memory=False,
            )
            soft_res = load_dual_memory(cfg_soft, "Timeout check", environ={})
            self.assertEqual(soft_res.rag_status, "degraded")
            self.assertEqual(soft_res.ac_status, "ok")
            self.assertEqual(soft_res.retrieved_data, ("[docs/ac1.md] AC memo 1",))
            self.assertTrue(any("timed out" in w for w in soft_res.warnings))

            cfg_strict = MemoryConfig(
                rag_enabled=True,
                ac_enabled=True,
                rag_root=str(rag_root),
                rag_db=str(rag_db),
                ac_root=str(ac_root),
                timeout=0.15,
                require_memory=True,
            )
            with self.assertRaises(MemoryUnavailable):
                load_dual_memory(cfg_strict, "Timeout strict check", environ={})

    # @bdd-scenario: @memory:fault-tolerance
    def test_real_subprocess_missing_script_soft_degrades_and_fails_closed(self) -> None:
        with _workspace_temp_dir() as root:
            missing_rag = root / "missing_rag"
            missing_ac = root / "missing_ac"

            cfg_soft = MemoryConfig(
                rag_enabled=True,
                ac_enabled=True,
                rag_root=str(missing_rag),
                ac_root=str(missing_ac),
                timeout=2.0,
                require_memory=False,
            )
            soft_res = load_dual_memory(cfg_soft, "Missing check", environ={})
            self.assertEqual(soft_res.rag_status, "degraded")
            self.assertEqual(soft_res.ac_status, "degraded")
            self.assertEqual(len(soft_res.warnings), 2)

            cfg_strict = MemoryConfig(
                rag_enabled=True,
                ac_enabled=False,
                rag_root=str(missing_rag),
                timeout=2.0,
                require_memory=True,
            )
            with self.assertRaises(MemoryUnavailable):
                load_dual_memory(cfg_strict, "Missing strict check", environ={})

            cfg_strict_ac = MemoryConfig(
                rag_enabled=False,
                ac_enabled=True,
                ac_root=str(missing_ac),
                timeout=2.0,
                require_memory=True,
            )
            with self.assertRaises(MemoryUnavailable):
                load_dual_memory(cfg_strict_ac, "Missing AC strict check", environ={})

    # @bdd-scenario: @memory:fault-tolerance
    def test_real_subprocess_missing_rag_db_soft_degrades_and_fails_closed(self) -> None:
        with _workspace_temp_dir() as root:
            order_log = root / "order.log"
            rag_root = root / "rag_repo"
            ac_root = root / "ac_repo"
            _write_rag_stub(rag_root, order_log)
            _write_ac_stub(ac_root, order_log)

            cfg_soft = MemoryConfig(
                rag_enabled=True,
                ac_enabled=True,
                rag_root=str(rag_root),
                ac_root=str(ac_root),
                timeout=5.0,
                require_memory=False,
            )
            soft_res = load_dual_memory(cfg_soft, "Missing db check", environ={})
            self.assertEqual(soft_res.rag_status, "degraded")
            self.assertEqual(soft_res.ac_status, "ok")
            self.assertEqual(soft_res.retrieved_data, ("[docs/ac1.md] AC memo 1",))
            self.assertTrue(soft_res.warnings)
            self.assertTrue(any("--db" in w for w in soft_res.warnings))

            cfg_strict = MemoryConfig(
                rag_enabled=True,
                ac_enabled=True,
                rag_root=str(rag_root),
                ac_root=str(ac_root),
                timeout=5.0,
                require_memory=True,
            )
            with self.assertRaises(MemoryUnavailable):
                load_dual_memory(cfg_strict, "Missing db strict check", environ={})


if __name__ == "__main__":
    unittest.main()
