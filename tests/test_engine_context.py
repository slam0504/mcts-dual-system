from __future__ import annotations

import json
import os
import sys
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import FrozenInstanceError
from pathlib import Path
from typing import List
from typing import Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"

if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from mcts_engine.context import ContextAssembler, StateBuilder
from mcts_engine.errors import ContractViolation
from mcts_engine.models import StateSnapshot

_NOUL_VIABILITY_STATEMENT = "當前狀態路徑完全遵守所有領域規則與限制條件，且可安全繼續推進。"
_NOUL_GOAL_STATEMENT = "當前狀態節點已完整達成任務最終目標。"


def _record_source(test_case: unittest.TestCase, case_id: str, detail: str) -> None:
    run_dir = os.environ.get("AC_RUN_DIR")
    if not run_dir:
        return
    tid = "::".join(test_case.id().rsplit(".", 1))
    row = {"case": case_id, "test": tid, "mode": "fake", "detail": detail}
    with (Path(run_dir) / "data-sources.jsonl").open("a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(row, ensure_ascii=False) + "\n")


class ContextAssemblerTests(unittest.TestCase):
    """Acceptance tests for MCTS_S02_1 through MCTS_S02_3."""

    def test_MCTS_S02_1_renders_all_five_sections_deterministically(self) -> None:
        _record_source(
            self,
            "MCTS_S02_1",
            "fixed five-section inputs, partial empty collections, and StateBuilder path construction",
        )
        assembler = ContextAssembler()
        builder = StateBuilder()

        full_snapshot = assembler.build_snapshot(
            goal="Deploy zero-downtime service patch",
            history=["check health", "drain canary"],
            domain_rules=["verify checksum before rollout"],
            constraints=["keep rollback budget under 5s"],
            retrieved_data=["canary latency 12ms"],
            node_id="n1",
            depth=2,
        )
        expected_full = (
            "[Goal]\nDeploy zero-downtime service patch\n\n"
            "[History]\n- check health\n- drain canary\n\n"
            "[Domain Rules]\n- verify checksum before rollout\n\n"
            "[Constraints]\n- keep rollback budget under 5s\n\n"
            "[Retrieved Data]\n- canary latency 12ms"
        )
        # AC-ASSERT: MCTS_S02_1 renders all five sections in fixed order with placeholders and zero Noul constants
        rendered_full = full_snapshot.to_text()
        self.assertEqual(rendered_full, expected_full)
        self.assertEqual(full_snapshot.node_id, "n1")
        self.assertEqual(full_snapshot.depth, 2)
        self.assertNotIn(_NOUL_VIABILITY_STATEMENT, rendered_full)
        self.assertNotIn(_NOUL_GOAL_STATEMENT, rendered_full)

        partial_snapshot = assembler.build_snapshot(
            goal="Audit read-only index",
            history=(),
            domain_rules=["never mutate state"],
            constraints=(),
            retrieved_data=(),
        )
        expected_partial = (
            "[Goal]\nAudit read-only index\n\n"
            "[History]\n(none)\n\n"
            "[Domain Rules]\n- never mutate state\n\n"
            "[Constraints]\n(none)\n\n"
            "[Retrieved Data]\n(none)"
        )
        rendered_partial = partial_snapshot.to_text()
        self.assertEqual(rendered_partial, expected_partial)
        self.assertNotIn(_NOUL_VIABILITY_STATEMENT, rendered_partial)
        self.assertNotIn(_NOUL_GOAL_STATEMENT, rendered_partial)

        root = builder.build_root(
            "Complete migration",
            domain_rules=["preserve schema compatibility"],
            constraints=["no downtime"],
            retrieved_data=["schema v1 active"],
            root_id="root-0",
        )
        self.assertEqual(root.node_id, "root-0")
        self.assertEqual(root.depth, 0)
        self.assertEqual(root.history, ())

        child_inherited = builder.build_child(root, "prepare shadow table", child_node_id="child-1")
        self.assertEqual(child_inherited.goal, "Complete migration")
        self.assertEqual(child_inherited.history, ("prepare shadow table",))
        self.assertEqual(child_inherited.depth, 1)
        self.assertEqual(child_inherited.node_id, "child-1")
        self.assertEqual(child_inherited.domain_rules, ("preserve schema compatibility",))
        self.assertEqual(child_inherited.constraints, ("no downtime",))
        self.assertEqual(child_inherited.retrieved_data, ("schema v1 active",))
        self.assertEqual(root.history, ())
        self.assertEqual(root.depth, 0)

        child_updated = builder.build_child(
            child_inherited,
            "verify row counts",
            child_node_id="child-2",
            retrieved_data=["row count matched"],
        )
        self.assertEqual(child_updated.history, ("prepare shadow table", "verify row counts"))
        self.assertEqual(child_updated.depth, 2)
        self.assertEqual(child_updated.retrieved_data, ("row count matched",))
        self.assertNotIn(_NOUL_VIABILITY_STATEMENT, child_updated.to_text())
        self.assertNotIn(_NOUL_GOAL_STATEMENT, child_updated.to_text())

        from_path = builder.build_from_path(
            "Complete migration",
            ["prepare shadow table", "verify row counts"],
            domain_rules=["preserve schema compatibility"],
            constraints=["no downtime"],
            retrieved_data=["row count matched"],
            node_id="child-2",
        )
        self.assertEqual(from_path, child_updated)

        empty_path = builder.build_from_path("Complete migration", [])
        self.assertEqual(empty_path.depth, 0)
        self.assertEqual(empty_path.history, ())
        self.assertEqual(empty_path.node_id, "root")

    def test_MCTS_S02_2_stateless_across_calls_threads_and_immutable(self) -> None:
        _record_source(
            self,
            "MCTS_S02_2",
            "sequential isolation, caller list mutation, 8-thread concurrent assembly, and frozen immutability",
        )
        assembler = ContextAssembler()
        builder = StateBuilder()
        self.assertEqual(vars(assembler), {})
        self.assertEqual(vars(builder), {})

        history_buf: List[str] = ["step-a"]
        rules_buf: List[str] = ["rule-a"]
        constraints_buf: List[str] = ["limit-a"]
        data_buf: List[str] = ["fact-a"]

        first = assembler.build_snapshot(
            goal="Task Alpha",
            history=history_buf,
            domain_rules=rules_buf,
            constraints=constraints_buf,
            retrieved_data=data_buf,
            node_id="alpha-1",
            depth=1,
        )
        history_buf.append("mutated-after-call")
        rules_buf.append("mutated-rule")
        constraints_buf.append("mutated-constraint")
        data_buf.append("mutated-fact")

        # AC-ASSERT: MCTS_S02_2 sequential calls, external list mutations, 8-worker concurrency, and frozen writes remain isolated and immutable
        self.assertEqual(first.history, ("step-a",))
        self.assertEqual(first.domain_rules, ("rule-a",))
        self.assertEqual(first.constraints, ("limit-a",))
        self.assertEqual(first.retrieved_data, ("fact-a",))

        second = assembler.build_snapshot(goal="Task Beta")
        self.assertEqual(second.goal, "Task Beta")
        self.assertEqual(second.history, ())
        self.assertEqual(second.domain_rules, ())
        self.assertEqual(second.constraints, ())
        self.assertEqual(second.retrieved_data, ())
        self.assertNotIn("Task Alpha", second.to_text())
        self.assertNotIn("step-a", second.to_text())
        self.assertNotIn("rule-a", second.to_text())

        expected_concurrent = assembler.build_snapshot(
            goal="Concurrent goal",
            history=["act-1", "act-2"],
            domain_rules=["rule-1"],
            constraints=["const-1"],
            retrieved_data=["obs-1"],
            node_id="node-8",
            depth=2,
        ).to_text()

        def _assemble_worker(idx: int) -> str:
            noise = builder.build_from_path(
                f"Worker noise {idx}",
                [f"noise-{idx}"],
                domain_rules=[f"noise-rule-{idx}"],
            )
            self.assertEqual(noise.depth, 1)
            snap = assembler.build_snapshot(
                goal="Concurrent goal",
                history=["act-1", "act-2"],
                domain_rules=["rule-1"],
                constraints=["const-1"],
                retrieved_data=["obs-1"],
                node_id="node-8",
                depth=2,
            )
            return snap.to_text()

        with ThreadPoolExecutor(max_workers=8) as pool:
            outputs = list(pool.map(_assemble_worker, range(32)))

        self.assertEqual(len(outputs), 32)
        self.assertTrue(all(out == expected_concurrent for out in outputs))

        overlap_barrier = threading.Barrier(8, timeout=5.0)

        def _barrier_worker(idx: int) -> Tuple[str, str, str]:
            overlap_barrier.wait()
            snap_from_asm = assembler.build_snapshot(
                goal="Concurrent goal",
                history=["act-1", "act-2"],
                domain_rules=["rule-1"],
                constraints=["const-1"],
                retrieved_data=["obs-1"],
                node_id="node-8",
                depth=2,
            )
            snap_from_path = builder.build_from_path(
                "Concurrent goal",
                ["act-1", "act-2"],
                domain_rules=["rule-1"],
                constraints=["const-1"],
                retrieved_data=["obs-1"],
                node_id="node-8",
            )
            worker_snap = builder.build_from_path(
                f"Worker goal {idx}",
                [f"step-{idx}"],
                domain_rules=[f"rule-{idx}"],
            )
            return snap_from_asm.to_text(), snap_from_path.to_text(), worker_snap.to_text()

        with ThreadPoolExecutor(max_workers=8) as overlap_pool:
            overlap_outputs = list(overlap_pool.map(_barrier_worker, range(8)))

        self.assertEqual(len(overlap_outputs), 8)
        for idx, (asm_txt, path_txt, worker_txt) in enumerate(overlap_outputs):
            self.assertEqual(asm_txt, expected_concurrent)
            self.assertEqual(path_txt, expected_concurrent)
            self.assertIn(f"[Goal]\nWorker goal {idx}", worker_txt)
            self.assertNotIn("Concurrent goal", worker_txt)

        with self.assertRaises(FrozenInstanceError):
            first.goal = "tampered"  # type: ignore[misc]
        with self.assertRaises(FrozenInstanceError):
            first.depth = 99  # type: ignore[misc]

    def test_MCTS_S02_3_rejects_missing_or_blank_goal(self) -> None:
        _record_source(
            self,
            "MCTS_S02_3",
            "missing, blank, non-string, bare-string sequence, negative depth, and invalid child inputs",
        )
        assembler = ContextAssembler()
        builder = StateBuilder()
        valid_root = builder.build_root("Valid root goal")

        # AC-ASSERT: MCTS_S02_3 rejects missing/blank goals, bare string sequences, negative depth, and blank child inputs with ContractViolation
        invalid_goals = ["", "   \n\t  ", None, 42]
        for bad_goal in invalid_goals:
            with self.subTest(bad_goal=repr(bad_goal)):
                with self.assertRaises(ContractViolation):
                    assembler.build_snapshot(goal=bad_goal)  # type: ignore[arg-type]
                with self.assertRaises(ContractViolation):
                    builder.build_root(goal=bad_goal)  # type: ignore[arg-type]

        with self.assertRaises(ContractViolation):
            assembler.build_snapshot(goal="Valid", domain_rules="bad")  # type: ignore[arg-type]
        with self.assertRaises(ContractViolation):
            assembler.build_snapshot(goal="Valid", constraints=b"bad")  # type: ignore[arg-type]
        with self.assertRaises(ContractViolation):
            assembler.build_snapshot(goal="Valid", history=[123])  # type: ignore[list-item]
        with self.assertRaises(ContractViolation):
            assembler.build_snapshot(goal="Valid", retrieved_data=None)  # type: ignore[arg-type]
        with self.assertRaises(ContractViolation):
            assembler.build_snapshot(goal="Valid", depth=-1)
        with self.assertRaises(ContractViolation):
            assembler.build_snapshot(goal="Valid", depth=True)  # type: ignore[arg-type]
        with self.assertRaises(ContractViolation):
            assembler.build_snapshot(goal="Valid", node_id="   ")

        with self.assertRaises(ContractViolation):
            builder.build_child(valid_root, "", child_node_id="c1")
        with self.assertRaises(ContractViolation):
            builder.build_child(valid_root, " \t ", child_node_id="c1")
        with self.assertRaises(ContractViolation):
            builder.build_child(valid_root, "step", child_node_id="  ")
        with self.assertRaises(ContractViolation):
            builder.build_child("not-a-snapshot", "step", child_node_id="c1")  # type: ignore[arg-type]
        with self.assertRaises(ContractViolation):
            builder.build_from_path("Valid", "bare-action")  # type: ignore[arg-type]
        with self.assertRaises(ContractViolation):
            builder.build_from_path("Valid", ["ok-step", "  "])
        with self.assertRaises(ContractViolation):
            builder.build_from_path("Valid", ["ok-step"], node_id=" ")

        with self.assertRaises(ContractViolation):
            assembler.build_snapshot()
        with self.assertRaises(ContractViolation):
            builder.build_root()
        with self.assertRaises(ContractViolation):
            builder.build_from_path()
        with self.assertRaises(ContractViolation):
            builder.build_from_path(actions=[])
        with self.assertRaises(ContractViolation):
            builder.build_child()
        with self.assertRaises(ContractViolation):
            builder.build_child(valid_root)
        with self.assertRaises(ContractViolation):
            builder.build_child(valid_root, "step")

        self.assertIsInstance(valid_root, StateSnapshot)


if __name__ == "__main__":
    unittest.main()
