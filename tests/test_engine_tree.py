from __future__ import annotations

import ast
import json
import os
import sys
import unittest
from pathlib import Path
from typing import Set

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
SCHEMAS_DIR = REPO_ROOT / "schemas"

if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from mcts_engine import schema_check
from mcts_engine.errors import ContractViolation
from mcts_engine.models import (
    STOP_GOAL_REACHED,
    STOP_MAX_ITERATIONS,
    STOP_SEARCH_EXHAUSTED,
    Candidate,
    StateSnapshot,
)
from mcts_engine.tree import (
    STATUS_EXPANDED,
    STATUS_OPEN,
    STATUS_PRUNED,
    STATUS_TERMINAL,
    TERMINAL_CONSTRAINT_VIOLATED,
    TERMINAL_GOAL_REACHED,
    TreeManager,
    normalize_score,
    terminal_value,
)


def _record_source(test_case: unittest.TestCase, case_id: str, detail: str) -> None:
    run_dir = os.environ.get("AC_RUN_DIR")
    if not run_dir:
        return
    tid = "::".join(test_case.id().rsplit(".", 1))
    row = {"case": case_id, "test": tid, "mode": "fake", "detail": detail}
    with (Path(run_dir) / "data-sources.jsonl").open("a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(row, ensure_ascii=False) + "\n")


def _snap(node_id: str, depth: int = 0, step: str = "") -> StateSnapshot:
    history = (step,) if step else ()
    return StateSnapshot(
        goal="Solve routing constraint cleanly",
        history=history,
        domain_rules=("Keep state transitions pure",),
        constraints=("No side effects",),
        retrieved_data=("fact-1",),
        node_id=node_id,
        depth=depth,
    )


class TreeManagerTests(unittest.TestCase):
    """Acceptance tests for MCTS_S03_1 through MCTS_S03_7."""

    def test_MCTS_S03_1_ucb1_unvisited_first_and_deterministic_tiebreak(self) -> None:
        _record_source(
            self,
            "MCTS_S03_1",
            "in-memory Search Tree verifying unvisited priority, pruned/terminal exclusion, tie-break, and subtree switch",
        )
        manager = TreeManager("tree-s03-1", _snap("root", 0), max_iterations=20)
        self.assertEqual(manager.select_node().node_id, "root")  # type: ignore[union-attr]

        manager.add_child("root", "n_pruned", _snap("n_pruned", 1), action_id="act_p", status=STATUS_PRUNED)
        manager.add_child("root", "n_term", _snap("n_term", 1), action_id="act_t")
        manager.backpropagate_terminal("n_term", TERMINAL_CONSTRAINT_VIOLATED)
        manager.add_child("root", "n_visited", _snap("n_visited", 1), action_id="act_v")
        manager.backpropagate_score("n_visited", 10.0)
        manager.add_child("root", "n_unvisited_1", _snap("n_unvisited_1", 1), action_id="act_u1")
        manager.add_child("root", "n_unvisited_2", _snap("n_unvisited_2", 1), action_id="act_u2")

        # AC-ASSERT: MCTS_S03_1 UCB1 selects lowest creation_index unvisited non-pruned non-terminal child first
        selected_unvisited = manager.select_node()
        self.assertIsNotNone(selected_unvisited)
        self.assertEqual(selected_unvisited.node_id, "n_unvisited_1")  # type: ignore[union-attr]

        # Deterministic tie-breaking across 100 reruns when all eligible children have equal score and visits
        tie_tree = TreeManager("tree-tie", _snap("root", 0), max_iterations=20)
        tie_tree.add_child("root", "c_first", _snap("c_first", 1), action_id="a1")
        tie_tree.add_child("root", "c_second", _snap("c_second", 1), action_id="a2")
        tie_tree.add_child("root", "c_third", _snap("c_third", 1), action_id="a3")
        for cid in ("c_first", "c_second", "c_third"):
            tie_tree.backpropagate(cid, 0.5)
            tie_tree.backpropagate(cid, 0.5)

        tie_picks = [tie_tree.select_node().node_id for _ in range(100)]  # type: ignore[union-attr]
        self.assertEqual(set(tie_picks), {"c_first"})

        # Exhausted high-value subtree automatically switches to remaining unexhausted subtree
        switch_tree = TreeManager("tree-switch", _snap("root", 0), max_iterations=20)
        switch_tree.add_child("root", "left", _snap("left", 1), action_id="left")
        switch_tree.add_child("root", "right", _snap("right", 1), action_id="right")
        switch_tree.add_child("left", "left_term", _snap("left_term", 2), action_id="lt")
        switch_tree.backpropagate_terminal("left_term", TERMINAL_CONSTRAINT_VIOLATED)
        switch_tree.add_child("left", "left_pruned", _snap("left_pruned", 2), action_id="lp", status=STATUS_PRUNED)
        switch_tree.backpropagate("left", 1.0)
        switch_tree.add_child("right", "right_open", _snap("right_open", 2), action_id="ro")
        switch_tree.backpropagate("right", 0.2)

        switched = switch_tree.select_node()
        self.assertIsNotNone(switched)
        self.assertEqual(switched.node_id, "right_open")  # type: ignore[union-attr]

        # UCB1 exploration term counterexample: A(visits=10, mean=0.8) vs B(visits=1, mean=0.4)
        ucb_explore_tree = TreeManager("tree-ucb-explore", _snap("root", 0), max_iterations=20, ucb1_c=1.414)
        ucb_explore_tree.add_child("root", "A", _snap("A", 1), action_id="act_a")
        ucb_explore_tree.add_child("root", "B", _snap("B", 1), action_id="act_b")
        for _ in range(10):
            ucb_explore_tree.backpropagate("A", 0.8)
        ucb_explore_tree.backpropagate("B", 0.4)
        explore_pick = ucb_explore_tree.select_node()
        self.assertIsNotNone(explore_pick)
        self.assertEqual(explore_pick.node_id, "B")  # type: ignore[union-attr]

        ucb_greedy_tree = TreeManager("tree-ucb-greedy", _snap("root", 0), max_iterations=20, ucb1_c=0.0)
        ucb_greedy_tree.add_child("root", "A", _snap("A", 1), action_id="act_a")
        ucb_greedy_tree.add_child("root", "B", _snap("B", 1), action_id="act_b")
        for _ in range(10):
            ucb_greedy_tree.backpropagate("A", 0.8)
        ucb_greedy_tree.backpropagate("B", 0.4)
        greedy_pick = ucb_greedy_tree.select_node()
        self.assertIsNotNone(greedy_pick)
        self.assertEqual(greedy_pick.node_id, "A")  # type: ignore[union-attr]

        # Batch add_children() and snapshot node_id/depth synchronization
        batch_tree = TreeManager(
            "tree-batch-children",
            StateSnapshot(goal="Batch goal", node_id="wrong_id", depth=9),
            root_id="custom_root",
        )
        root_batch_node = batch_tree.get_node("custom_root")
        self.assertEqual(root_batch_node.snapshot.node_id, "custom_root")
        self.assertEqual(root_batch_node.snapshot.depth, 0)

        batch_nodes = batch_tree.add_children(
            "custom_root",
            [
                Candidate(action_id="c1", description="first", probability=0.7),
                Candidate(action_id="c2", description="second", probability=0.3),
            ],
            snapshots={
                "c1": StateSnapshot(goal="Batch goal", history=("c1",)),
            },
            ranked_top_k=["c1"],
            probabilities={"c1": 0.9, "c2": 0.1},
        )
        self.assertEqual(len(batch_nodes), 2)
        self.assertEqual(batch_nodes[0].node_id, "custom_root:c1")
        self.assertEqual(batch_nodes[0].depth, 1)
        self.assertEqual(batch_nodes[0].status, STATUS_OPEN)
        self.assertAlmostEqual(batch_nodes[0].prior_probability, 0.9)  # type: ignore[arg-type]
        self.assertEqual(batch_nodes[0].snapshot.node_id, batch_nodes[0].node_id)
        self.assertEqual(batch_nodes[0].snapshot.depth, 1)
        self.assertEqual(batch_nodes[1].status, STATUS_PRUNED)
        self.assertEqual(batch_nodes[1].snapshot.node_id, batch_nodes[1].node_id)
        self.assertEqual(batch_nodes[1].snapshot.depth, 1)

        pure_batch_nodes = batch_tree.add_children(
            batch_nodes[0].node_id,
            [
                Candidate(action_id="d1", description="depth-2 first"),
                Candidate(action_id="d2", description="depth-2 second"),
            ],
        )
        self.assertEqual([n.status for n in pure_batch_nodes], [STATUS_OPEN, STATUS_OPEN])
        self.assertEqual([n.depth for n in pure_batch_nodes], [2, 2])
        self.assertEqual(pure_batch_nodes[0].snapshot.node_id, pure_batch_nodes[0].node_id)
        self.assertEqual(pure_batch_nodes[0].snapshot.depth, 2)

        # Strong batch atomicity for expand_node(): invalid item leaves tree untouched and retry succeeds
        atomic_expand_tree = TreeManager("tree-atomic-expand", _snap("root", 0), max_iterations=10)
        snap_base = StateSnapshot("g")
        with self.assertRaises(ContractViolation):
            atomic_expand_tree.expand_node(
                "root",
                [Candidate("a"), Candidate("b", None)],  # type: ignore[arg-type]
                ["a", "b"],
                {"a": snap_base, "b": snap_base},
            )
        with self.assertRaises(ContractViolation):
            atomic_expand_tree.expand_node(
                "root",
                [Candidate("a", "ok", 0.5), Candidate("b", "bad-prob", 1.5)],
                ["a", "b"],
                {"a": snap_base, "b": snap_base},
            )
        with self.assertRaises(ContractViolation):
            atomic_expand_tree.expand_node(
                "root",
                [Candidate("a", "ok"), Candidate("b", "missing-snap")],
                ["a", "b"],
                {"a": snap_base},
            )
        atomic_expand_root = atomic_expand_tree.get_node("root")
        self.assertEqual(atomic_expand_root.status, STATUS_OPEN)
        self.assertEqual(atomic_expand_root.candidate_actions, [])
        self.assertEqual(atomic_expand_root.children_ids, [])
        self.assertEqual([n.node_id for n in atomic_expand_tree.all_nodes()], ["root"])
        self.assertEqual(atomic_expand_tree._next_creation_index, 1)

        retried_retained = atomic_expand_tree.expand_node(
            "root",
            [Candidate("a", "first", 0.6), Candidate("b", "second", 0.4)],
            ["a", "b"],
            {"a": snap_base, "b": snap_base},
        )
        self.assertEqual([n.node_id for n in retried_retained], ["root:a", "root:b"])
        self.assertEqual([n.creation_index for n in retried_retained], [1, 2])
        clean_expand_tree = TreeManager("tree-atomic-expand", _snap("root", 0), max_iterations=10)
        clean_expand_tree.expand_node(
            "root",
            [Candidate("a", "first", 0.6), Candidate("b", "second", 0.4)],
            ["a", "b"],
            {"a": snap_base, "b": snap_base},
        )
        self.assertEqual(
            atomic_expand_tree.export_search_tree(schema_dir=SCHEMAS_DIR),
            clean_expand_tree.export_search_tree(schema_dir=SCHEMAS_DIR),
        )

        # Strong batch atomicity for add_children(): invalid item leaves tree untouched and retry succeeds
        atomic_batch_tree = TreeManager("tree-atomic-batch", _snap("root", 0), max_iterations=10)
        with self.assertRaises(ContractViolation):
            atomic_batch_tree.add_children(
                "root",
                [Candidate("a", "ok"), Candidate("b", None)],  # type: ignore[arg-type]
                snapshots={"a": snap_base, "b": snap_base},
                ranked_top_k=["a"],
            )
        with self.assertRaises(ContractViolation):
            atomic_batch_tree.add_children(
                "root",
                [{"action_id": "a", "description": "ok"}, {"action_id": "b", "description": None}],
            )
        with self.assertRaises(ContractViolation):
            atomic_batch_tree.add_children(
                "root",
                [{"action_id": "a"}, {"action_id": "b", "node_id": "root:a"}],
            )
        atomic_batch_root = atomic_batch_tree.get_node("root")
        self.assertEqual(atomic_batch_root.status, STATUS_OPEN)
        self.assertEqual(atomic_batch_root.candidate_actions, [])
        self.assertEqual(atomic_batch_root.children_ids, [])
        self.assertEqual([n.node_id for n in atomic_batch_tree.all_nodes()], ["root"])
        self.assertEqual(atomic_batch_tree._next_creation_index, 1)

        retried_batch = atomic_batch_tree.add_children(
            "root",
            [Candidate("a", "first", 0.7), Candidate("b", "second", 0.3)],
            snapshots={"a": snap_base, "b": snap_base},
            ranked_top_k=["a"],
        )
        self.assertEqual([n.node_id for n in retried_batch], ["root:a", "root:b"])
        self.assertEqual([n.creation_index for n in retried_batch], [1, 2])
        clean_batch_tree = TreeManager("tree-atomic-batch", _snap("root", 0), max_iterations=10)
        clean_batch_tree.add_children(
            "root",
            [Candidate("a", "first", 0.7), Candidate("b", "second", 0.3)],
            snapshots={"a": snap_base, "b": snap_base},
            ranked_top_k=["a"],
        )
        self.assertEqual(
            atomic_batch_tree.export_search_tree(schema_dir=SCHEMAS_DIR),
            clean_batch_tree.export_search_tree(schema_dir=SCHEMAS_DIR),
        )

    def test_MCTS_S03_2_normalizes_score_and_backpropagates_along_ancestors(self) -> None:
        _record_source(
            self,
            "MCTS_S03_2",
            "boundary scores [1.0, 5.5, 10.0], terminal reasons, invalid inputs, and ancestor chain Backpropagation",
        )
        # AC-ASSERT: MCTS_S03_2 normalize_score and terminal_value map bounds accurately and backpropagate updates ancestors
        self.assertAlmostEqual(normalize_score(1.0), 0.0)
        self.assertAlmostEqual(normalize_score(5.5), 0.5)
        self.assertAlmostEqual(normalize_score(10.0), 1.0)
        self.assertAlmostEqual(terminal_value(TERMINAL_CONSTRAINT_VIOLATED), 0.0)
        self.assertAlmostEqual(terminal_value(TERMINAL_GOAL_REACHED), 1.0)

        for bad_score in (0.99, 10.01, float("nan"), float("inf"), float("-inf"), True, False, "5"):
            with self.subTest(bad_score=bad_score):
                with self.assertRaises(ContractViolation):
                    normalize_score(bad_score)  # type: ignore[arg-type]

        with self.assertRaises(ContractViolation):
            terminal_value("unknown_reason")

        manager = TreeManager("tree-s03-2", _snap("root", 0))
        manager.add_child("root", "n1", _snap("n1", 1), action_id="step1")
        manager.add_child("n1", "n2", _snap("n2", 2), action_id="step2")
        manager.add_child("n1", "n3", _snap("n3", 2), action_id="step3")

        val_mid = manager.backpropagate_score("n2", 5.5)
        self.assertAlmostEqual(val_mid, 0.5)

        val_goal = manager.backpropagate_terminal("n3", TERMINAL_GOAL_REACHED)
        self.assertAlmostEqual(val_goal, 1.0)

        n3 = manager.get_node("n3")
        n2 = manager.get_node("n2")
        n1 = manager.get_node("n1")
        root = manager.get_node("root")

        self.assertEqual(n3.status, STATUS_TERMINAL)
        self.assertEqual(n3.terminal_reason, TERMINAL_GOAL_REACHED)
        self.assertEqual(n2.visits, 1)
        self.assertAlmostEqual(n2.value_sum, 0.5)
        self.assertEqual(n1.visits, 2)
        self.assertAlmostEqual(n1.value_sum, 1.5)
        self.assertAlmostEqual(n1.win_rate, 0.75)
        self.assertEqual(root.visits, 2)
        self.assertAlmostEqual(root.value_sum, 1.5)

        with self.assertRaises(ContractViolation):
            manager.backpropagate_score("n3", 8.0)

        # Extreme integer float overflow must fail-closed with ContractViolation
        with self.assertRaises(ContractViolation):
            normalize_score(10**400)
        with self.assertRaises(ContractViolation):
            normalize_score(-(10**400))
        with self.assertRaises(ContractViolation):
            manager.backpropagate("n2", 10**400)

        # Visited/scored open node cannot later be converted into terminal
        for term_reason in (TERMINAL_CONSTRAINT_VIOLATED, TERMINAL_GOAL_REACHED):
            with self.assertRaises(ContractViolation):
                manager.mark_terminal("n2", term_reason)
            with self.assertRaises(ContractViolation):
                manager.backpropagate_terminal("n2", term_reason)
        self.assertEqual(n2.status, STATUS_OPEN)
        self.assertIsNone(n2.terminal_reason)
        self.assertEqual(n2.visits, 1)
        self.assertAlmostEqual(n2.value_sum, 0.5)
        self.assertEqual(n1.visits, 2)
        self.assertAlmostEqual(n1.value_sum, 1.5)
        self.assertEqual(root.visits, 2)
        self.assertAlmostEqual(root.value_sum, 1.5)

        # Bidirectional terminal value consistency and single-accumulation guard on backpropagate()
        violated_term_tree = TreeManager("tree-term-violated-guard", _snap("root", 0))
        violated_term_tree.add_child("root", "n", _snap("n", 1), action_id="violate")
        violated_term_tree.mark_terminal("n", TERMINAL_CONSTRAINT_VIOLATED)
        self.assertIs(
            violated_term_tree.mark_terminal("n", TERMINAL_CONSTRAINT_VIOLATED),
            violated_term_tree.get_node("n"),
        )
        for wrong_val in (1.0, 0.5):
            with self.assertRaises(ContractViolation):
                violated_term_tree.backpropagate("n", wrong_val)
            self.assertEqual(
                [(node.visits, node.value_sum) for node in violated_term_tree.all_nodes()],
                [(0, 0.0), (0, 0.0)],
            )
        violated_term_tree.backpropagate("n", 0.0)
        self.assertEqual(
            [(node.visits, node.value_sum) for node in violated_term_tree.all_nodes()],
            [(1, 0.0), (1, 0.0)],
        )
        with self.assertRaises(ContractViolation):
            violated_term_tree.backpropagate("n", 0.0)
        self.assertEqual(
            [(node.visits, node.value_sum) for node in violated_term_tree.all_nodes()],
            [(1, 0.0), (1, 0.0)],
        )

        goal_term_tree = TreeManager("tree-term-goal-guard", _snap("root", 0))
        goal_term_tree.add_child("root", "g", _snap("g", 1), action_id="reach")
        goal_term_tree.mark_terminal("g", TERMINAL_GOAL_REACHED)
        for wrong_val in (0.0, 0.5):
            with self.assertRaises(ContractViolation):
                goal_term_tree.backpropagate("g", wrong_val)
            self.assertEqual(
                [(node.visits, node.value_sum) for node in goal_term_tree.all_nodes()],
                [(0, 0.0), (0, 0.0)],
            )
        goal_term_tree.backpropagate("g", 1.0)
        self.assertEqual(
            [(node.visits, node.value_sum) for node in goal_term_tree.all_nodes()],
            [(1, 1.0), (1, 1.0)],
        )
        with self.assertRaises(ContractViolation):
            goal_term_tree.backpropagate("g", 1.0)
        self.assertEqual(
            [(node.visits, node.value_sum) for node in goal_term_tree.all_nodes()],
            [(1, 1.0), (1, 1.0)],
        )

        # Atomic ancestor chain validation: invalid intermediate ancestor leaves leaf untouched
        atomic_anc_tree = TreeManager("tree-atomic-ancestor", _snap("root", 0))
        atomic_anc_tree.add_child("root", "mid", _snap("mid", 1), action_id="m")
        atomic_anc_tree.add_child("mid", "leaf", _snap("leaf", 2), action_id="l")
        atomic_anc_tree.get_node("mid").status = STATUS_PRUNED
        with self.assertRaises(ContractViolation):
            atomic_anc_tree.backpropagate("leaf", 0.5)
        self.assertEqual(atomic_anc_tree.get_node("leaf").visits, 0)
        self.assertEqual(atomic_anc_tree.get_node("leaf").value_sum, 0.0)
        self.assertEqual(atomic_anc_tree.get_node("root").visits, 0)

    def test_MCTS_S03_3_golden_trajectory_prefers_highest_win_rate_over_visits(self) -> None:
        _record_source(
            self,
            "MCTS_S03_3",
            "explicit counterexample A(visits=10, value_sum=6.0) vs B(visits=5, value_sum=4.5) and tie-breakers",
        )
        manager = TreeManager("tree-s03-3", _snap("root", 0))
        manager.add_child("root", "A", _snap("A", 1), action_id="act_a")
        manager.add_child("root", "B", _snap("B", 1), action_id="act_b")

        for _ in range(10):
            manager.backpropagate("A", 0.6)
        for _ in range(5):
            manager.backpropagate("B", 0.9)

        # AC-ASSERT: MCTS_S03_3 extract_golden_trajectory selects higher win_rate B (0.90) over higher visits A (0.60)
        self.assertEqual(manager.extract_golden_trajectory(), ("root", "B"))
        self.assertTrue(manager.has_viable_trajectory())

        # Tie on win_rate -> higher visits wins
        tie_visits = TreeManager("tree-tie-visits", _snap("root", 0))
        tie_visits.add_child("root", "low_v", _snap("low_v", 1), action_id="a1")
        tie_visits.add_child("root", "high_v", _snap("high_v", 1), action_id="a2")
        for _ in range(2):
            tie_visits.backpropagate("low_v", 0.8)
        for _ in range(4):
            tie_visits.backpropagate("high_v", 0.8)
        self.assertEqual(tie_visits.extract_golden_trajectory(), ("root", "high_v"))

        # Tie on win_rate and visits -> smaller creation_index wins
        tie_idx = TreeManager("tree-tie-idx", _snap("root", 0))
        tie_idx.add_child("root", "early", _snap("early", 1), action_id="a1")
        tie_idx.add_child("root", "late", _snap("late", 1), action_id="a2")
        for _ in range(3):
            tie_idx.backpropagate("early", 0.7)
            tie_idx.backpropagate("late", 0.7)
        self.assertEqual(tie_idx.extract_golden_trajectory(), ("root", "early"))

    def test_MCTS_S03_4_golden_trajectory_excludes_violated_and_pruned_paths(self) -> None:
        _record_source(
            self,
            "MCTS_S03_4",
            "all children marked constraint_violated or pruned returns [root_id] and viable=False",
        )
        manager = TreeManager("tree-s03-4", _snap("root", 0))
        with self.assertRaises(ContractViolation):
            manager.mark_pruned("root")

        candidates = [
            Candidate(action_id="act_keep_violated", description="violated branch", probability=0.8),
            Candidate(action_id="act_rejected", description="pruned branch", probability=0.2),
        ]
        manager.expand_node(
            "root",
            candidates,
            ["act_keep_violated"],
            {"act_keep_violated": _snap("n_violated", 1, "step")},
        )
        manager.backpropagate_terminal("n_violated", TERMINAL_CONSTRAINT_VIOLATED)

        # AC-ASSERT: MCTS_S03_4 extract_golden_trajectory returns (root_id,) and has_viable_trajectory is False
        self.assertEqual(manager.extract_golden_trajectory(), ("root",))
        self.assertFalse(manager.has_viable_trajectory())

        # Pure all-violated children case (no pruned siblings mixed in)
        all_violated_tree = TreeManager("tree-all-violated", _snap("root", 0), max_iterations=10)
        violated_children = all_violated_tree.add_children(
            "root",
            [
                Candidate(action_id="v1", description="violated 1", probability=0.5),
                Candidate(action_id="v2", description="violated 2", probability=0.3),
                Candidate(action_id="v3", description="violated 3", probability=0.2),
            ],
        )
        for v_node in violated_children:
            all_violated_tree.backpropagate_terminal(v_node.node_id, TERMINAL_CONSTRAINT_VIOLATED)
        self.assertEqual(all_violated_tree.extract_golden_trajectory(), (all_violated_tree.root_id,))
        self.assertFalse(all_violated_tree.has_viable_trajectory())
        self.assertEqual(all_violated_tree.check_convergence(), STOP_SEARCH_EXHAUSTED)

        # Visited high-value node later marked pruned must be excluded from Golden Trajectory
        visited_pruned_tree = TreeManager("tree-visited-pruned", _snap("root", 0), max_iterations=10)
        visited_pruned_tree.add_child("root", "high_pruned", _snap("high_pruned", 1), action_id="hp")
        visited_pruned_tree.add_child("root", "low_valid", _snap("low_valid", 1), action_id="lv")
        visited_pruned_tree.backpropagate_score("high_pruned", 10.0)
        visited_pruned_tree.backpropagate_score("high_pruned", 10.0)
        visited_pruned_tree.mark_pruned("high_pruned")
        visited_pruned_tree.backpropagate_score("low_valid", 3.0)
        self.assertEqual(visited_pruned_tree.extract_golden_trajectory(), ("root", "low_valid"))

        # Pruned and expanded/terminal nodes strictly block illegal terminal/pruned transitions
        pruned_guard_tree = TreeManager("tree-pruned-guard", _snap("root", 0), max_iterations=10)
        kept_child, rejected_child = pruned_guard_tree.add_children(
            "root",
            [
                Candidate(action_id="x", description="keep", probability=0.8),
                Candidate(action_id="y", description="drop", probability=0.2),
            ],
            ranked_top_k=["x"],
        )
        self.assertEqual(rejected_child.status, STATUS_PRUNED)
        with self.assertRaises(ContractViolation):
            pruned_guard_tree.mark_terminal(rejected_child.node_id, TERMINAL_GOAL_REACHED)
        with self.assertRaises(ContractViolation):
            pruned_guard_tree.backpropagate_terminal(rejected_child.node_id, TERMINAL_GOAL_REACHED)
        with self.assertRaises(ContractViolation):
            pruned_guard_tree.backpropagate_terminal(rejected_child.node_id, TERMINAL_CONSTRAINT_VIOLATED)
        with self.assertRaises(ContractViolation):
            pruned_guard_tree.backpropagate(rejected_child.node_id, 1.0)
        self.assertEqual(rejected_child.status, STATUS_PRUNED)
        self.assertIsNone(rejected_child.terminal_reason)
        self.assertEqual(rejected_child.visits, 0)
        self.assertEqual(pruned_guard_tree.get_node("root").visits, 0)
        self.assertIsNone(pruned_guard_tree.check_convergence())
        self.assertEqual(pruned_guard_tree.extract_golden_trajectory(), ("root",))

        pruned_guard_tree.backpropagate_score(kept_child.node_id, 8.2)
        term_child = pruned_guard_tree.add_child(
            kept_child.node_id,
            "x_term",
            _snap("x_term", 2),
            action_id="finish",
        )
        with self.assertRaises(ContractViolation):
            pruned_guard_tree.mark_pruned(kept_child.node_id)
        with self.assertRaises(ContractViolation):
            pruned_guard_tree.mark_terminal(kept_child.node_id, TERMINAL_GOAL_REACHED)

        pruned_guard_tree.backpropagate_terminal(term_child.node_id, TERMINAL_CONSTRAINT_VIOLATED)
        with self.assertRaises(ContractViolation):
            pruned_guard_tree.backpropagate_terminal(term_child.node_id, TERMINAL_CONSTRAINT_VIOLATED)
        with self.assertRaises(ContractViolation):
            pruned_guard_tree.backpropagate_terminal(term_child.node_id, TERMINAL_GOAL_REACHED)
        with self.assertRaises(ContractViolation):
            pruned_guard_tree.mark_terminal(term_child.node_id, TERMINAL_GOAL_REACHED)
        with self.assertRaises(ContractViolation):
            pruned_guard_tree.mark_pruned(term_child.node_id)
        self.assertEqual(term_child.visits, 1)
        self.assertEqual(term_child.terminal_reason, TERMINAL_CONSTRAINT_VIOLATED)
        self.assertEqual(pruned_guard_tree.extract_golden_trajectory(), ("root", kept_child.node_id))

        # Multi-layer routing counterexample (B4): terminal leaf blocks contradictory/repeat backpropagate()
        b4_snap = StateSnapshot("g")
        b4_tree = TreeManager("tree-b4-routing", b4_snap)
        for parent_id, child_id in (("root", "A"), ("root", "B"), ("A", "bad")):
            b4_tree.add_child(parent_id, child_id, b4_snap)
        b4_tree.backpropagate("B", 0.4)
        b4_tree.backpropagate_terminal("bad", TERMINAL_CONSTRAINT_VIOLATED)
        before_doc = b4_tree.export_search_tree(schema_dir=SCHEMAS_DIR)
        self.assertEqual(b4_tree.extract_golden_trajectory(), ("root", "B"))

        with self.assertRaises(ContractViolation):
            b4_tree.backpropagate("bad", 1.0)
        with self.assertRaises(ContractViolation):
            b4_tree.backpropagate("bad", 0.0)

        bad_node = b4_tree.get_node("bad")
        a_node = b4_tree.get_node("A")
        b_node = b4_tree.get_node("B")
        b4_root = b4_tree.get_node("root")
        self.assertEqual(bad_node.terminal_reason, TERMINAL_CONSTRAINT_VIOLATED)
        self.assertEqual(bad_node.visits, 1)
        self.assertAlmostEqual(bad_node.value_sum, 0.0)
        self.assertEqual(a_node.visits, 1)
        self.assertAlmostEqual(a_node.win_rate, 0.0)
        self.assertEqual(b_node.visits, 1)
        self.assertAlmostEqual(b_node.win_rate, 0.4)
        self.assertEqual(b4_root.visits, 2)
        self.assertAlmostEqual(b4_root.value_sum, 0.4)
        self.assertEqual(b4_tree.extract_golden_trajectory(), ("root", "B"))
        self.assertEqual(b4_tree.export_search_tree(schema_dir=SCHEMAS_DIR), before_doc)

        # S4 initial child status guard: add_child and add_children reject terminal/expanded initial status
        s4_tree = TreeManager("tree-s4-initial-status", _snap("root", 0), max_iterations=10)
        for illegal_status in (STATUS_TERMINAL, STATUS_EXPANDED):
            with self.assertRaises(ContractViolation):
                s4_tree.add_child("root", "bad_single", _snap("bad_single", 1), status=illegal_status)
            with self.assertRaises(ContractViolation):
                s4_tree.add_children(
                    "root",
                    [
                        {"action_id": "ok_first", "status": STATUS_OPEN},
                        {"action_id": "bad_batch", "status": illegal_status},
                    ],
                )
        s4_root = s4_tree.get_node("root")
        self.assertEqual(s4_root.status, STATUS_OPEN)
        self.assertEqual(s4_root.children_ids, [])
        self.assertEqual(s4_root.candidate_actions, [])
        self.assertEqual([n.node_id for n in s4_tree.all_nodes()], ["root"])
        self.assertEqual(s4_tree._next_creation_index, 1)

    def test_MCTS_S03_5_budget_exhausted_without_terminal_returns_best_visited_path(self) -> None:
        _record_source(
            self,
            "MCTS_S03_5",
            "finite budget without terminal nodes and unvisited siblings avoids ZeroDivisionError",
        )
        manager = TreeManager("tree-s03-5", _snap("root", 0), max_iterations=2)
        manager.add_child("root", "branch_a", _snap("branch_a", 1), action_id="a")
        manager.add_child("root", "branch_b", _snap("branch_b", 1), action_id="b")
        manager.add_child("root", "branch_unvisited", _snap("branch_unvisited", 1), action_id="c")
        manager.add_child("branch_b", "b_leaf", _snap("b_leaf", 2), action_id="b1")
        manager.add_child("branch_b", "b_unvisited", _snap("b_unvisited", 2), action_id="b2")

        manager.backpropagate_score("branch_a", 4.6)  # 0.4
        manager.backpropagate_score("b_leaf", 8.2)  # 0.8
        manager.increment_iteration()
        manager.increment_iteration()

        # AC-ASSERT: MCTS_S03_5 returns best visited compliant path without ZeroDivisionError on unvisited siblings
        self.assertEqual(manager.check_convergence(), STOP_MAX_ITERATIONS)
        self.assertTrue(manager.has_viable_trajectory())
        self.assertEqual(manager.extract_golden_trajectory(), ("root", "branch_b", "b_leaf"))

    def test_MCTS_S03_6_detects_max_iterations_and_search_exhausted(self) -> None:
        _record_source(
            self,
            "MCTS_S03_6",
            "check_convergence for goal_reached, max_iterations=1, and search_exhausted",
        )
        # 1) max_iterations=1
        max_iter_tree = TreeManager("tree-max-iter", _snap("root", 0), max_iterations=1)
        self.assertIsNone(max_iter_tree.check_convergence())
        self.assertEqual(max_iter_tree.increment_iteration(), 1)
        # AC-ASSERT: MCTS_S03_6 detects max_iterations, search_exhausted, and goal_reached convergence
        self.assertEqual(max_iter_tree.check_convergence(), STOP_MAX_ITERATIONS)

        # 2) search_exhausted (all leaves pruned or constraint_violated terminal)
        exhausted_tree = TreeManager("tree-exhausted", _snap("root", 0), max_iterations=10)
        exhausted_tree.expand_node(
            "root",
            [
                Candidate(action_id="a1", probability=0.7),
                Candidate(action_id="a2", probability=0.3),
            ],
            ["a1"],
            {"a1": _snap("leaf_1", 1)},
        )
        exhausted_tree.backpropagate_terminal("leaf_1", TERMINAL_CONSTRAINT_VIOLATED)
        self.assertIsNone(exhausted_tree.select_node())
        self.assertEqual(exhausted_tree.check_convergence(), STOP_SEARCH_EXHAUSTED)

        # 3) goal_reached
        goal_tree = TreeManager("tree-goal", _snap("root", 0), max_iterations=10)
        goal_tree.add_child("root", "goal_leaf", _snap("goal_leaf", 1), action_id="solve")
        goal_tree.backpropagate_terminal("goal_leaf", TERMINAL_GOAL_REACHED)
        self.assertEqual(goal_tree.check_convergence(), STOP_GOAL_REACHED)

        # 4) deep tree (depth=1100, max_iterations=2000) without RecursionError
        deep_tree = TreeManager("tree-deep-1100", _snap("root", 0), max_iterations=2000)
        cur_parent = "root"
        for depth_idx in range(1, 1101):
            next_id = f"d_{depth_idx}"
            deep_tree.add_child(cur_parent, next_id, _snap(next_id, depth_idx), action_id=f"step_{depth_idx}")
            deep_tree.backpropagate_score(cur_parent, 6.0)
            deep_tree.increment_iteration()
            cur_parent = next_id
        self.assertIsNone(deep_tree.check_convergence())
        deep_selected = deep_tree.select_node()
        self.assertIsNotNone(deep_selected)
        self.assertEqual(deep_selected.node_id, "d_1100")  # type: ignore[union-attr]
        deep_tree.backpropagate_terminal("d_1100", TERMINAL_CONSTRAINT_VIOLATED)
        self.assertIsNone(deep_tree.select_node())
        self.assertEqual(deep_tree.check_convergence(), STOP_SEARCH_EXHAUSTED)
        deep_tree.add_child("root", "alt_open", _snap("alt_open", 1), action_id="alt_step")
        alt_selected = deep_tree.select_node()
        self.assertIsNotNone(alt_selected)
        self.assertEqual(alt_selected.node_id, "alt_open")  # type: ignore[union-attr]

    def test_MCTS_S03_7_exports_valid_search_tree_schema_with_zero_ai_imports(self) -> None:
        _record_source(
            self,
            "MCTS_S03_7",
            "export_search_tree schema validation across all 4 node statuses and AST import scan of tree.py",
        )
        manager = TreeManager("tree-s03-7", _snap("root", 0), max_iterations=10)
        manager.expand_node(
            "root",
            [
                Candidate(action_id="act_keep_1", description="keep 1", probability=0.6),
                Candidate(action_id="act_keep_2", description="keep 2"),
                Candidate(action_id="act_drop", description="drop", probability=0.1),
            ],
            ["act_keep_1", "act_keep_2"],
            {
                "act_keep_1": _snap("node_k1", 1, "k1"),
                "act_keep_2": _snap("node_k2", 1, "k2"),
            },
        )
        manager.backpropagate_score("node_k1", 7.3)
        manager.add_child("node_k1", "node_goal", _snap("node_goal", 2, "goal"), action_id="finish")
        manager.backpropagate_terminal("node_goal", TERMINAL_GOAL_REACHED)
        manager.increment_iteration()

        doc = manager.export_search_tree(schema_dir=SCHEMAS_DIR)
        statuses_in_doc = {node["status"] for node in doc["nodes"]}

        # AC-ASSERT: MCTS_S03_7 exported search tree validates against search-tree.schema.json and tree.py has zero AI/network imports
        self.assertEqual(
            schema_check.validate_instance(doc, "search-tree", schema_dir=SCHEMAS_DIR),
            [],
        )
        self.assertEqual(
            statuses_in_doc,
            {STATUS_EXPANDED, STATUS_OPEN, STATUS_PRUNED, STATUS_TERMINAL},
        )
        self.assertEqual(doc["golden_trajectory"], ["root", "node_k1", "node_goal"])

        tree_py_path = SRC_DIR / "mcts_engine" / "tree.py"
        parsed = ast.parse(tree_py_path.read_text(encoding="utf-8"), filename=str(tree_py_path))
        imported_roots: Set[str] = set()
        for stmt in ast.walk(parsed):
            if isinstance(stmt, ast.Import):
                for alias in stmt.names:
                    imported_roots.add(alias.name.split(".")[0])
            elif isinstance(stmt, ast.ImportFrom):
                if stmt.module:
                    imported_roots.add(stmt.module.split(".")[0])

        forbidden_modules = {
            "urllib",
            "http",
            "socket",
            "ssl",
            "ftplib",
            "poplib",
            "imaplib",
            "smtplib",
            "telnetlib",
            "requests",
            "httpx",
            "aiohttp",
            "openai",
            "anthropic",
            "google",
            "transformers",
            "torch",
            "vllm",
            "litellm",
            "langchain",
        }
        self.assertTrue(imported_roots.isdisjoint(forbidden_modules))
        allowed_roots = {"__future__", "dataclasses", "math", "pathlib", "typing", "mcts_engine"}
        self.assertTrue(imported_roots.issubset(allowed_roots))

        # Negative contract check: corrupted internal node state fails export_search_tree schema validation
        corrupted_tree = TreeManager("tree-corrupt-export", _snap("root", 0), max_iterations=10)
        corrupted_tree.get_node("root").status = "invalid_status"
        with self.assertRaises(ContractViolation):
            corrupted_tree.export_search_tree(schema_dir=SCHEMAS_DIR)

        corrupt_term_tree = TreeManager("tree-corrupt-terminal", _snap("root", 0), max_iterations=10)
        corrupt_term_tree.add_child("root", "bad_t", _snap("bad_t", 1), action_id="bt")
        corrupt_term_tree.backpropagate_terminal("bad_t", TERMINAL_CONSTRAINT_VIOLATED)
        corrupt_term_tree.get_node("bad_t").value_sum = 1.0
        with self.assertRaises(ContractViolation):
            corrupt_term_tree.export_search_tree(schema_dir=SCHEMAS_DIR)


if __name__ == "__main__":
    unittest.main()
