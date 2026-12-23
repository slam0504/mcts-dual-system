from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Dict, FrozenSet, List, Mapping, Optional, Sequence, Tuple, Union

from mcts_engine import schema_check
from mcts_engine.errors import ContractViolation
from mcts_engine.models import (
    STOP_GOAL_REACHED,
    STOP_MAX_ITERATIONS,
    STOP_SEARCH_EXHAUSTED,
    Candidate,
    StateSnapshot,
)

STATUS_OPEN = "open"
STATUS_EXPANDED = "expanded"
STATUS_PRUNED = "pruned"
STATUS_TERMINAL = "terminal"

VALID_NODE_STATUSES: FrozenSet[str] = frozenset(
    {
        STATUS_OPEN,
        STATUS_EXPANDED,
        STATUS_PRUNED,
        STATUS_TERMINAL,
    }
)

VALID_INITIAL_CHILD_STATUSES: FrozenSet[str] = frozenset(
    {
        STATUS_OPEN,
        STATUS_PRUNED,
    }
)

TERMINAL_CONSTRAINT_VIOLATED = "constraint_violated"
TERMINAL_GOAL_REACHED = "goal_reached"

VALID_TERMINAL_REASONS: FrozenSet[str] = frozenset(
    {
        TERMINAL_CONSTRAINT_VIOLATED,
        TERMINAL_GOAL_REACHED,
    }
)


def _require_non_empty_str(value: Any, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ContractViolation(f"{field_name} must be a non-empty string")
    return value


def _require_finite_number(value: Any, field_name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ContractViolation(f"{field_name} must be a finite real number")
    try:
        numeric = float(value)
    except OverflowError as exc:
        raise ContractViolation(f"{field_name} overflowed float range") from exc
    if not math.isfinite(numeric):
        raise ContractViolation(f"{field_name} must be finite (got {value!r})")
    return numeric


def _validate_probability(value: Any, field_name: str) -> float:
    prob_val = _require_finite_number(value, field_name)
    if prob_val < 0.0 or prob_val > 1.0:
        raise ContractViolation(
            f"{field_name} must be within [0.0, 1.0], got {prob_val!r}"
        )
    return prob_val


def normalize_score(score: float) -> float:
    """Linearly normalize a [1.0, 10.0] score into [0.0, 1.0]."""
    numeric = _require_finite_number(score, "score")
    if numeric < 1.0 or numeric > 10.0:
        raise ContractViolation(f"score must be within [1.0, 10.0], got {numeric!r}")
    return (numeric - 1.0) / 9.0


def terminal_value(reason: str) -> float:
    """Map a terminal reason to its Backpropagation value (0.0 or 1.0)."""
    if reason == TERMINAL_CONSTRAINT_VIOLATED:
        return 0.0
    if reason == TERMINAL_GOAL_REACHED:
        return 1.0
    raise ContractViolation(f"invalid terminal reason: {reason!r}")


@dataclass
class StateNode:
    """Mutable Search Tree State Node tracked by TreeManager."""

    node_id: str
    parent_id: Optional[str]
    depth: int
    snapshot: StateSnapshot
    action_id: Optional[str] = None
    action_description: str = ""
    prior_probability: Optional[float] = None
    creation_index: int = 0
    visits: int = 0
    value_sum: float = 0.0
    status: str = STATUS_OPEN
    terminal_reason: Optional[str] = None
    candidate_actions: List[Candidate] = field(default_factory=list)
    children_ids: List[str] = field(default_factory=list)

    @property
    def win_rate(self) -> float:
        """Return empirical mean win rate (0.0 when unvisited)."""
        return self.value_sum / self.visits if self.visits > 0 else 0.0


class TreeManager:
    """Pure L2 algorithmic Search Tree, UCB1 selection, and Golden Trajectory manager."""

    def __init__(
        self,
        tree_id: str,
        root_snapshot: StateSnapshot,
        *,
        max_iterations: int = 30,
        ucb1_c: float = 1.4142135623730951,
        root_id: Optional[str] = None,
    ) -> None:
        self.tree_id = _require_non_empty_str(tree_id, "tree_id")
        if not isinstance(root_snapshot, StateSnapshot):
            raise ContractViolation("root_snapshot must be a StateSnapshot")
        if (
            isinstance(max_iterations, bool)
            or not isinstance(max_iterations, int)
            or max_iterations < 1
        ):
            raise ContractViolation("max_iterations must be an integer >= 1")
        c_val = _require_finite_number(ucb1_c, "ucb1_c")
        if c_val < 0.0:
            raise ContractViolation("ucb1_c must be >= 0.0")

        resolved_root_id = root_snapshot.node_id if root_id is None else root_id
        self.root_id = _require_non_empty_str(resolved_root_id, "root_id")
        self.max_iterations = max_iterations
        self.ucb1_c = c_val
        self.iteration = 0

        synced_root_snapshot = root_snapshot
        if (
            root_snapshot.node_id != self.root_id
            or type(root_snapshot.depth) is not int
            or root_snapshot.depth != 0
        ):
            synced_root_snapshot = replace(
                root_snapshot,
                node_id=self.root_id,
                depth=0,
            )

        root_node = StateNode(
            node_id=self.root_id,
            parent_id=None,
            depth=0,
            snapshot=synced_root_snapshot,
            creation_index=0,
            status=STATUS_OPEN,
        )
        self._nodes: Dict[str, StateNode] = {self.root_id: root_node}
        self._creation_order: List[str] = [self.root_id]
        self._next_creation_index = 1

    def get_node(self, node_id: str) -> StateNode:
        """Return StateNode by node_id or raise ContractViolation if missing."""
        if not isinstance(node_id, str) or node_id not in self._nodes:
            raise ContractViolation(f"unknown node_id: {node_id!r}")
        return self._nodes[node_id]

    def all_nodes(self) -> Tuple[StateNode, ...]:
        """Return all StateNodes in creation order."""
        return tuple(self._nodes[nid] for nid in self._creation_order)

    def increment_iteration(self) -> int:
        """Advance iteration counter by 1 and return the updated value."""
        self.iteration += 1
        return self.iteration

    def _has_open_descendant(self, node: StateNode) -> bool:
        stack: List[StateNode] = [node]
        visited: set = set()
        while stack:
            cur = stack.pop()
            if cur.node_id in visited:
                continue
            visited.add(cur.node_id)
            if cur.status == STATUS_OPEN:
                return True
            if cur.status in (STATUS_PRUNED, STATUS_TERMINAL):
                continue
            for cid in cur.children_ids:
                stack.append(self._nodes[cid])
        return False

    def select_node(self) -> Optional[StateNode]:
        """Select the next open StateNode using UCB1 with deterministic tie-breaking."""
        current = self._nodes[self.root_id]
        visited_path: set = set()
        while True:
            if current.node_id in visited_path:
                return None
            visited_path.add(current.node_id)
            if current.status == STATUS_OPEN:
                return current
            if current.status in (STATUS_PRUNED, STATUS_TERMINAL):
                return None
            if len(current.children_ids) == 1:
                current = self._nodes[current.children_ids[0]]
                continue

            eligible = [
                self._nodes[cid]
                for cid in current.children_ids
                if self._has_open_descendant(self._nodes[cid])
            ]
            if not eligible:
                return None

            unvisited = [child for child in eligible if child.visits == 0]
            if unvisited:
                current = min(unvisited, key=lambda child: child.creation_index)
                continue

            n_parent = max(current.visits, sum(child.visits for child in eligible))
            log_n = math.log(n_parent)
            current = max(
                eligible,
                key=lambda child: (
                    (child.value_sum / child.visits)
                    + self.ucb1_c * math.sqrt(log_n / child.visits),
                    -child.creation_index,
                ),
            )

    def add_child(
        self,
        parent_id: str,
        node_id: str,
        snapshot: StateSnapshot,
        *,
        action_id: Optional[str] = None,
        action_description: str = "",
        prior_probability: Optional[float] = None,
        status: str = STATUS_OPEN,
    ) -> StateNode:
        """Attach a child StateNode under parent_id and transition parent to expanded."""
        parent = self.get_node(parent_id)
        if parent.status in (STATUS_PRUNED, STATUS_TERMINAL):
            raise ContractViolation(
                f"cannot add child to {parent.status} node {parent_id!r}"
            )
        clean_node_id = _require_non_empty_str(node_id, "node_id")
        if clean_node_id in self._nodes:
            raise ContractViolation(f"duplicate node_id: {clean_node_id!r}")
        if not isinstance(snapshot, StateSnapshot):
            raise ContractViolation("snapshot must be a StateSnapshot")
        if status not in VALID_INITIAL_CHILD_STATUSES:
            raise ContractViolation(f"invalid initial child status: {status!r}")
        if not isinstance(action_description, str):
            raise ContractViolation("action_description must be a string")

        clean_action_id: Optional[str] = None
        if action_id is not None:
            clean_action_id = _require_non_empty_str(action_id, "action_id")

        prob_val: Optional[float] = None
        if prior_probability is not None:
            prob_val = _validate_probability(prior_probability, "prior_probability")

        child_depth = parent.depth + 1
        synced_snapshot = snapshot
        if (
            snapshot.node_id != clean_node_id
            or type(snapshot.depth) is not int
            or snapshot.depth != child_depth
        ):
            synced_snapshot = replace(
                snapshot,
                node_id=clean_node_id,
                depth=child_depth,
            )

        creation_idx = self._next_creation_index
        self._next_creation_index += 1

        child = StateNode(
            node_id=clean_node_id,
            parent_id=parent_id,
            depth=child_depth,
            snapshot=synced_snapshot,
            action_id=clean_action_id,
            action_description=action_description,
            prior_probability=prob_val,
            creation_index=creation_idx,
            status=status,
        )
        self._nodes[clean_node_id] = child
        self._creation_order.append(clean_node_id)
        parent.children_ids.append(clean_node_id)
        parent.status = STATUS_EXPANDED

        if clean_action_id is not None:
            existing_ids = {cand.action_id for cand in parent.candidate_actions}
            if clean_action_id not in existing_ids:
                parent.candidate_actions.append(
                    Candidate(
                        action_id=clean_action_id,
                        description=action_description,
                        probability=prob_val,
                    )
                )
        return child

    def _allocate_child_node_id(
        self,
        parent_id: str,
        action_id: str,
        snapshot: Optional[StateSnapshot],
        reserved_ids: set,
    ) -> str:
        if (
            snapshot is not None
            and isinstance(snapshot.node_id, str)
            and snapshot.node_id.strip()
            and snapshot.node_id != "root"
            and snapshot.node_id not in self._nodes
            and snapshot.node_id not in reserved_ids
        ):
            return snapshot.node_id
        candidate_id = f"{parent_id}:{action_id}"
        if candidate_id not in self._nodes and candidate_id not in reserved_ids:
            return candidate_id
        suffix = self._next_creation_index + len(reserved_ids)
        while True:
            numbered = f"{parent_id}:{action_id}:{suffix}"
            if numbered not in self._nodes and numbered not in reserved_ids:
                return numbered
            suffix += 1

    def _build_batch_child_plans(
        self,
        parent: StateNode,
        candidates: Sequence[Union[Candidate, Mapping[str, Any]]],
        *,
        retained_action_ids: Optional[Sequence[str]],
        child_snapshots: Optional[
            Union[Mapping[str, StateSnapshot], Sequence[StateSnapshot]]
        ],
        probabilities: Optional[Mapping[str, float]],
        require_retained_snapshots: bool,
        allow_mapping_specs: bool,
    ) -> Tuple[
        List[Candidate],
        List[Tuple[Candidate, str, StateSnapshot, str]],
    ]:
        if isinstance(candidates, (str, bytes, bytearray)) or not isinstance(
            candidates, Sequence
        ):
            raise ContractViolation("candidates must be a non-empty sequence")
        candidate_items = tuple(candidates)
        if not candidate_items:
            raise ContractViolation("candidates must be non-empty")

        validated_probs: Optional[Dict[str, float]] = None
        if probabilities is not None:
            if not isinstance(probabilities, Mapping):
                raise ContractViolation("probabilities must be a mapping")
            validated_probs = {}
            for raw_key, raw_prob in probabilities.items():
                key = _require_non_empty_str(raw_key, "probabilities key")
                validated_probs[key] = _validate_probability(
                    raw_prob, f"probabilities[{key!r}]"
                )

        snapshot_by_action: Optional[Dict[str, StateSnapshot]] = None
        snapshot_seq: Optional[Tuple[StateSnapshot, ...]] = None
        if child_snapshots is not None:
            if isinstance(child_snapshots, Mapping):
                snapshot_by_action = {}
                for raw_key, raw_snap in child_snapshots.items():
                    key = _require_non_empty_str(raw_key, "child_snapshots key")
                    if not isinstance(raw_snap, StateSnapshot):
                        raise ContractViolation(
                            f"child_snapshots[{key!r}] must be a StateSnapshot"
                        )
                    snapshot_by_action[key] = raw_snap
            elif isinstance(child_snapshots, Sequence) and not isinstance(
                child_snapshots, (str, bytes, bytearray)
            ):
                snapshot_seq = tuple(child_snapshots)
                if len(snapshot_seq) != len(candidate_items):
                    raise ContractViolation(
                        "snapshots sequence length must match candidates length"
                    )
                for idx, item_snap in enumerate(snapshot_seq):
                    if not isinstance(item_snap, StateSnapshot):
                        raise ContractViolation(
                            f"snapshots[{idx}] must be a StateSnapshot"
                        )
            else:
                raise ContractViolation(
                    "child_snapshots must be a mapping or sequence of StateSnapshot"
                )

        candidate_map: Dict[str, Candidate] = {}
        ordered_candidates: List[Candidate] = []
        spec_overrides: Dict[
            str, Tuple[Optional[str], Optional[StateSnapshot], Optional[str]]
        ] = {}

        for raw_item in candidate_items:
            explicit_node_id: Optional[str] = None
            explicit_snapshot: Optional[StateSnapshot] = None
            explicit_status: Optional[str] = None
            if isinstance(raw_item, Candidate):
                aid = _require_non_empty_str(
                    raw_item.action_id, "candidate.action_id"
                )
                if not isinstance(raw_item.description, str):
                    raise ContractViolation("action_description must be a string")
                desc_val = raw_item.description
                item_prob: Optional[float] = None
                if raw_item.probability is not None:
                    item_prob = _validate_probability(
                        raw_item.probability, "candidate.probability"
                    )
            elif allow_mapping_specs and isinstance(raw_item, Mapping):
                aid = _require_non_empty_str(
                    raw_item.get("action_id"), "candidate.action_id"
                )
                if "description" in raw_item and not isinstance(
                    raw_item["description"], str
                ):
                    raise ContractViolation("action_description must be a string")
                if "action_description" in raw_item and not isinstance(
                    raw_item["action_description"], str
                ):
                    raise ContractViolation("action_description must be a string")
                desc_val = (
                    raw_item["description"]
                    if "description" in raw_item
                    else raw_item.get("action_description", "")
                )
                item_prob = None
                if "probability" in raw_item and raw_item["probability"] is not None:
                    item_prob = _validate_probability(
                        raw_item["probability"], "candidate.probability"
                    )
                if (
                    "prior_probability" in raw_item
                    and raw_item["prior_probability"] is not None
                ):
                    prior_prob = _validate_probability(
                        raw_item["prior_probability"],
                        "candidate.prior_probability",
                    )
                    if (
                        "probability" not in raw_item
                        or raw_item["probability"] is None
                    ):
                        item_prob = prior_prob
                if "node_id" in raw_item:
                    explicit_node_id = _require_non_empty_str(
                        raw_item["node_id"], "candidate.node_id"
                    )
                if "snapshot" in raw_item:
                    if not isinstance(raw_item["snapshot"], StateSnapshot):
                        raise ContractViolation(
                            "candidate.snapshot must be a StateSnapshot"
                        )
                    explicit_snapshot = raw_item["snapshot"]
                if "status" in raw_item:
                    raw_status = raw_item["status"]
                    if raw_status not in VALID_INITIAL_CHILD_STATUSES:
                        raise ContractViolation(
                            f"invalid initial candidate status: {raw_status!r}"
                        )
                    explicit_status = raw_status
            else:
                raise ContractViolation("every candidate must be a Candidate")

            if aid in candidate_map:
                raise ContractViolation(f"duplicate candidate action_id: {aid!r}")

            prob_val = (
                validated_probs[aid]
                if validated_probs is not None and aid in validated_probs
                else item_prob
            )
            normalized_cand = Candidate(
                action_id=aid,
                description=desc_val,
                probability=prob_val,
            )
            candidate_map[aid] = normalized_cand
            ordered_candidates.append(normalized_cand)
            spec_overrides[aid] = (
                explicit_node_id,
                explicit_snapshot,
                explicit_status,
            )

        retained_set: Optional[set] = None
        if retained_action_ids is not None:
            if isinstance(
                retained_action_ids, (str, bytes, bytearray)
            ) or not isinstance(retained_action_ids, (Sequence, set, frozenset)):
                raise ContractViolation(
                    "retained_action_ids must be a sequence or set of action_ids"
                )
            retained_set = set()
            for raw_aid in retained_action_ids:
                aid = _require_non_empty_str(raw_aid, "retained_action_id")
                if aid not in candidate_map:
                    raise ContractViolation(
                        f"retained action_id {aid!r} does not exist in candidates"
                    )
                retained_set.add(aid)

        planned: List[Tuple[Candidate, str, StateSnapshot, str]] = []
        reserved_ids: set = set()
        child_depth = parent.depth + 1
        for idx, cand in enumerate(ordered_candidates):
            explicit_node_id, explicit_snapshot, explicit_status = spec_overrides[
                cand.action_id
            ]
            if retained_set is None:
                child_status = (
                    explicit_status if explicit_status is not None else STATUS_OPEN
                )
                is_retained = child_status == STATUS_OPEN
            else:
                is_retained = cand.action_id in retained_set
                child_status = STATUS_OPEN if is_retained else STATUS_PRUNED

            snap: Optional[StateSnapshot] = explicit_snapshot
            if snap is None and snapshot_by_action is not None:
                snap = snapshot_by_action.get(cand.action_id)
            elif snap is None and snapshot_seq is not None:
                snap = snapshot_seq[idx]

            if require_retained_snapshots and is_retained and snap is None:
                raise ContractViolation(
                    f"missing child snapshot for retained action {cand.action_id!r}"
                )

            if explicit_node_id is not None:
                if explicit_node_id in self._nodes or explicit_node_id in reserved_ids:
                    raise ContractViolation(
                        f"duplicate node_id: {explicit_node_id!r}"
                    )
                child_node_id = explicit_node_id
            else:
                child_node_id = self._allocate_child_node_id(
                    parent.node_id,
                    cand.action_id,
                    snap,
                    reserved_ids,
                )
            reserved_ids.add(child_node_id)

            if snap is None:
                synced_snap = replace(
                    parent.snapshot,
                    node_id=child_node_id,
                    depth=child_depth,
                )
            elif (
                snap.node_id != child_node_id
                or type(snap.depth) is not int
                or snap.depth != child_depth
            ):
                synced_snap = replace(
                    snap,
                    node_id=child_node_id,
                    depth=child_depth,
                )
            else:
                synced_snap = snap
            planned.append((cand, child_node_id, synced_snap, child_status))

        return ordered_candidates, planned

    def _commit_batch_children(
        self,
        parent: StateNode,
        planned: Sequence[Tuple[Candidate, str, StateSnapshot, str]],
    ) -> Tuple[StateNode, ...]:
        existing_action_ids = {cand.action_id for cand in parent.candidate_actions}
        created: List[StateNode] = []
        child_depth = parent.depth + 1
        for cand, child_node_id, synced_snap, child_status in planned:
            creation_idx = self._next_creation_index
            self._next_creation_index += 1
            child = StateNode(
                node_id=child_node_id,
                parent_id=parent.node_id,
                depth=child_depth,
                snapshot=synced_snap,
                action_id=cand.action_id,
                action_description=cand.description,
                prior_probability=cand.probability,
                creation_index=creation_idx,
                status=child_status,
            )
            self._nodes[child_node_id] = child
            self._creation_order.append(child_node_id)
            parent.children_ids.append(child_node_id)
            if cand.action_id not in existing_action_ids:
                parent.candidate_actions.append(cand)
                existing_action_ids.add(cand.action_id)
            created.append(child)
        parent.status = STATUS_EXPANDED
        return tuple(created)

    def add_children(
        self,
        parent_node_id: str,
        candidates: Sequence[Union[Candidate, Mapping[str, Any]]],
        snapshots: Optional[
            Union[Mapping[str, StateSnapshot], Sequence[StateSnapshot]]
        ] = None,
        ranked_top_k: Optional[Sequence[str]] = None,
        probabilities: Optional[Mapping[str, float]] = None,
    ) -> Tuple[StateNode, ...]:
        """Batch-attach child StateNodes under parent_node_id atomically after full pre-validation."""
        parent = self.get_node(parent_node_id)
        if parent.status in (STATUS_PRUNED, STATUS_TERMINAL):
            raise ContractViolation(
                f"cannot add children to {parent.status} node {parent_node_id!r}"
            )
        _, planned = self._build_batch_child_plans(
            parent,
            candidates,
            retained_action_ids=ranked_top_k,
            child_snapshots=snapshots,
            probabilities=probabilities,
            require_retained_snapshots=False,
            allow_mapping_specs=True,
        )
        return self._commit_batch_children(parent, planned)

    def expand_node(
        self,
        parent_id: str,
        candidates: Sequence[Candidate],
        retained_action_ids: Sequence[str],
        child_snapshots: Mapping[str, StateSnapshot],
        probabilities: Optional[Mapping[str, float]] = None,
    ) -> List[StateNode]:
        """Expand parent_id once atomically, creating open retained children and pruned rejected children."""
        parent = self.get_node(parent_id)
        if (
            parent.status != STATUS_OPEN
            or parent.children_ids
            or parent.candidate_actions
        ):
            raise ContractViolation(
                f"cannot expand node {parent_id!r} in status {parent.status!r}"
            )
        if retained_action_ids is None:
            raise ContractViolation(
                "retained_action_ids must be a sequence or set of action_ids"
            )
        if not isinstance(child_snapshots, Mapping):
            raise ContractViolation("child_snapshots must be a mapping")

        _, planned = self._build_batch_child_plans(
            parent,
            candidates,
            retained_action_ids=retained_action_ids,
            child_snapshots=child_snapshots,
            probabilities=probabilities,
            require_retained_snapshots=True,
            allow_mapping_specs=False,
        )
        created = self._commit_batch_children(parent, planned)
        return [node for node in created if node.status == STATUS_OPEN]

    def mark_pruned(self, node_id: str) -> StateNode:
        """Mark a non-root open StateNode as pruned."""
        node = self.get_node(node_id)
        if node_id == self.root_id:
            raise ContractViolation("root node cannot be pruned")
        if node.status in (STATUS_TERMINAL, STATUS_EXPANDED) or node.children_ids:
            raise ContractViolation(f"cannot prune {node.status} node {node_id!r}")
        node.status = STATUS_PRUNED
        return node

    def mark_terminal(self, node_id: str, reason: str) -> StateNode:
        """Mark an unvisited open StateNode as terminal with a validated terminal_reason."""
        node = self.get_node(node_id)
        if reason not in VALID_TERMINAL_REASONS:
            raise ContractViolation(f"invalid terminal reason: {reason!r}")
        if node.status in (STATUS_PRUNED, STATUS_EXPANDED) or node.children_ids:
            raise ContractViolation(
                f"cannot mark {node.status} node {node_id!r} as terminal"
            )
        if node.status == STATUS_TERMINAL:
            if node.terminal_reason != reason:
                raise ContractViolation(
                    f"node {node_id!r} is already terminal with reason {node.terminal_reason!r}"
                )
            return node
        if node.status != STATUS_OPEN:
            raise ContractViolation(
                f"cannot mark {node.status} node {node_id!r} as terminal"
            )
        if node.visits > 0 or node.value_sum != 0.0:
            raise ContractViolation(
                f"cannot mark visited open node {node_id!r} as terminal"
            )
        node.status = STATUS_TERMINAL
        node.terminal_reason = reason
        return node

    def _collect_ancestor_chain(self, node: StateNode) -> List[StateNode]:
        chain: List[StateNode] = []
        visited_guard: set = set()
        cur: Optional[StateNode] = node
        while cur is not None:
            if cur.node_id in visited_guard:
                raise ContractViolation(f"cycle detected at node {cur.node_id!r}")
            visited_guard.add(cur.node_id)
            chain.append(cur)
            if cur.parent_id is None:
                cur = None
            else:
                if (
                    not isinstance(cur.parent_id, str)
                    or cur.parent_id not in self._nodes
                ):
                    raise ContractViolation(
                        f"unknown parent_id {cur.parent_id!r} for node {cur.node_id!r}"
                    )
                cur = self._nodes[cur.parent_id]
        for ancestor in chain[1:]:
            if (
                ancestor.status not in VALID_NODE_STATUSES
                or ancestor.status in (STATUS_PRUNED, STATUS_TERMINAL)
            ):
                raise ContractViolation(
                    f"cannot backpropagate through {ancestor.status} ancestor {ancestor.node_id!r}"
                )
        return chain

    def _accumulate_ancestors(self, node: StateNode, val: float) -> None:
        chain = self._collect_ancestor_chain(node)
        for cur in chain:
            cur.visits += 1
            cur.value_sum += val

    def backpropagate(self, node_id: str, normalized_value: float) -> None:
        """Accumulate normalized_value in [0.0, 1.0] from node_id up to root_id."""
        node = self.get_node(node_id)
        if node.status == STATUS_PRUNED:
            raise ContractViolation(
                f"cannot backpropagate from pruned node {node_id!r}"
            )
        if node.status not in VALID_NODE_STATUSES:
            raise ContractViolation(f"invalid node status: {node.status!r}")
        val = _require_finite_number(normalized_value, "normalized_value")
        if val < 0.0 or val > 1.0:
            raise ContractViolation(
                f"normalized_value must be within [0.0, 1.0], got {val!r}"
            )
        if val == 0.0:
            val = 0.0

        if node.status == STATUS_TERMINAL:
            if node.children_ids:
                raise ContractViolation(
                    f"terminal node {node_id!r} cannot have children"
                )
            if node.terminal_reason not in VALID_TERMINAL_REASONS:
                raise ContractViolation(
                    f"terminal node {node_id!r} has invalid terminal_reason: {node.terminal_reason!r}"
                )
            expected_val = terminal_value(node.terminal_reason)
            if val != expected_val:
                raise ContractViolation(
                    f"terminal node {node_id!r} with reason {node.terminal_reason!r} "
                    f"requires value {expected_val!r}, got {val!r}"
                )
            if node.visits != 0 or node.value_sum != 0.0:
                raise ContractViolation(
                    f"terminal node {node_id!r} has already been backpropagated"
                )

        self._accumulate_ancestors(node, val)

    def backpropagate_score(self, node_id: str, raw_score: float) -> float:
        """Normalize a [1.0, 10.0] score and Backpropagate along ancestors."""
        node = self.get_node(node_id)
        if node.status in (STATUS_TERMINAL, STATUS_PRUNED):
            raise ContractViolation(
                f"cannot backpropagate score for {node.status} node {node_id!r}"
            )
        val = normalize_score(raw_score)
        self.backpropagate(node_id, val)
        return val

    def backpropagate_terminal(self, node_id: str, reason: str) -> float:
        """Mark an unvisited open StateNode terminal and Backpropagate terminal_value(reason)."""
        node = self.get_node(node_id)
        val = terminal_value(reason)
        if (
            node.status != STATUS_OPEN
            or node.children_ids
            or node.visits != 0
            or node.value_sum != 0.0
        ):
            raise ContractViolation(
                f"cannot backpropagate terminal for {node.status} node {node_id!r}"
            )
        self._collect_ancestor_chain(node)
        self.mark_terminal(node_id, reason)
        self.backpropagate(node_id, val)
        return val

    def check_convergence(self) -> Optional[str]:
        """Return stop_reason if converged, otherwise None."""
        for node in self._nodes.values():
            if (
                node.status == STATUS_TERMINAL
                and node.terminal_reason == TERMINAL_GOAL_REACHED
            ):
                return STOP_GOAL_REACHED
        if self.iteration >= self.max_iterations:
            return STOP_MAX_ITERATIONS
        if self.select_node() is None:
            return STOP_SEARCH_EXHAUSTED
        return None

    @staticmethod
    def _is_viable_child(node: StateNode) -> bool:
        return (
            node.visits > 0
            and node.status != STATUS_PRUNED
            and node.terminal_reason != TERMINAL_CONSTRAINT_VIOLATED
        )

    def has_viable_trajectory(self) -> bool:
        """Return True iff the tree retains at least one compliant visited trajectory."""
        root = self._nodes[self.root_id]
        if (
            root.terminal_reason == TERMINAL_CONSTRAINT_VIOLATED
            or root.status == STATUS_PRUNED
        ):
            return False
        if root.children_ids:
            return any(
                self._is_viable_child(self._nodes[cid]) for cid in root.children_ids
            )
        return root.visits > 0 or root.terminal_reason == TERMINAL_GOAL_REACHED

    def extract_golden_trajectory(self) -> Tuple[str, ...]:
        """Extract the Golden Trajectory prioritizing highest win rate, then visits, then creation_index."""
        current = self._nodes[self.root_id]
        if (
            current.terminal_reason == TERMINAL_CONSTRAINT_VIOLATED
            or current.status == STATUS_PRUNED
        ):
            return (self.root_id,)

        trajectory: List[str] = [current.node_id]
        while True:
            if current.status == STATUS_TERMINAL:
                break
            eligible = [
                self._nodes[cid]
                for cid in current.children_ids
                if self._is_viable_child(self._nodes[cid])
            ]
            if not eligible:
                break
            best_child = max(
                eligible,
                key=lambda child: (
                    child.value_sum / child.visits,
                    child.visits,
                    -child.creation_index,
                ),
            )
            trajectory.append(best_child.node_id)
            current = best_child
        return tuple(trajectory)

    def export_search_tree(
        self,
        *,
        schema_dir: Optional[Path] = None,
    ) -> Dict[str, Any]:
        """Export Search Tree snapshot dict validated against search-tree.schema.json."""
        nodes_payload: List[Dict[str, Any]] = []
        for nid in self._creation_order:
            node = self._nodes[nid]
            if node.status == STATUS_TERMINAL:
                if node.terminal_reason not in VALID_TERMINAL_REASONS:
                    raise ContractViolation(
                        f"terminal node {node.node_id!r} has invalid terminal_reason: {node.terminal_reason!r}"
                    )
                if node.children_ids:
                    raise ContractViolation(
                        f"terminal node {node.node_id!r} cannot have children"
                    )
                if node.visits < 0 or (node.visits == 0 and node.value_sum != 0.0):
                    raise ContractViolation(
                        f"terminal node {node.node_id!r} has inconsistent unvisited stats"
                    )
                if node.visits > 0:
                    expected_terminal_val = terminal_value(node.terminal_reason)
                    if node.visits != 1 or node.value_sum != expected_terminal_val:
                        raise ContractViolation(
                            f"terminal node {node.node_id!r} has inconsistent stats: "
                            f"visits={node.visits}, value_sum={node.value_sum!r}, "
                            f"reason={node.terminal_reason!r}"
                        )
            cand_payload: List[Dict[str, Any]] = []
            for cand in node.candidate_actions:
                item: Dict[str, Any] = {"action_id": cand.action_id}
                if cand.probability is not None:
                    item["probability"] = float(cand.probability)
                cand_payload.append(item)
            nodes_payload.append(
                {
                    "node_id": node.node_id,
                    "parent_id": node.parent_id,
                    "depth": node.depth,
                    "visits": node.visits,
                    "value_sum": float(node.value_sum),
                    "status": node.status,
                    "candidate_actions": cand_payload,
                }
            )

        doc: Dict[str, Any] = {
            "schema_version": 1,
            "tree_id": self.tree_id,
            "root_id": self.root_id,
            "iteration": self.iteration,
            "max_iterations": self.max_iterations,
            "nodes": nodes_payload,
            "golden_trajectory": list(self.extract_golden_trajectory()),
        }
        schema_check.assert_valid(doc, "search-tree.schema.json", schema_dir=schema_dir)
        return doc
