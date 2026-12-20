from __future__ import annotations

from collections.abc import Sequence
from typing import Optional, Tuple

from .errors import ContractViolation
from .models import StateSnapshot


def _require_non_blank_str(value: object, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ContractViolation(f"{field_name} must be a non-empty, non-whitespace string")
    return value


def _require_non_negative_int(value: object, field_name: str) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise ContractViolation(f"{field_name} must be a non-negative integer")
    return value


def _require_str_tuple(
    values: object,
    field_name: str,
    *,
    reject_blank_items: bool = False,
) -> Tuple[str, ...]:
    if not isinstance(values, Sequence) or isinstance(values, (str, bytes, bytearray)):
        raise ContractViolation(f"{field_name} must be a sequence of strings, not str or bytes")
    items = []
    for idx, item in enumerate(values):
        if not isinstance(item, str):
            raise ContractViolation(f"{field_name}[{idx}] must be a str")
        if reject_blank_items and not item.strip():
            raise ContractViolation(f"{field_name}[{idx}] must not be blank")
        items.append(item)
    return tuple(items)


def _assemble_snapshot(
    goal: Optional[str],
    history: Sequence[str] = (),
    domain_rules: Sequence[str] = (),
    constraints: Sequence[str] = (),
    retrieved_data: Sequence[str] = (),
    *,
    node_id: str = "root",
    depth: int = 0,
    reject_blank_history: bool = False,
) -> StateSnapshot:
    valid_goal = _require_non_blank_str(goal, "goal")
    valid_node_id = _require_non_blank_str(node_id, "node_id")
    valid_depth = _require_non_negative_int(depth, "depth")
    history_tuple = _require_str_tuple(
        history,
        "history",
        reject_blank_items=reject_blank_history,
    )
    rules_tuple = _require_str_tuple(domain_rules, "domain_rules")
    constraints_tuple = _require_str_tuple(constraints, "constraints")
    retrieved_tuple = _require_str_tuple(retrieved_data, "retrieved_data")
    return StateSnapshot(
        goal=valid_goal,
        history=history_tuple,
        domain_rules=rules_tuple,
        constraints=constraints_tuple,
        retrieved_data=retrieved_tuple,
        node_id=valid_node_id,
        depth=valid_depth,
    )


class ContextAssembler:
    """Stateless L1 Context Assembler producing immutable five-section StateSnapshot objects."""

    def build_snapshot(
        self,
        goal: Optional[str] = None,
        history: Sequence[str] = (),
        domain_rules: Sequence[str] = (),
        constraints: Sequence[str] = (),
        retrieved_data: Sequence[str] = (),
        *,
        node_id: str = "root",
        depth: int = 0,
    ) -> StateSnapshot:
        """Validate inputs and assemble an immutable StateSnapshot without retaining state."""
        return _assemble_snapshot(
            goal=goal,
            history=history,
            domain_rules=domain_rules,
            constraints=constraints,
            retrieved_data=retrieved_data,
            node_id=node_id,
            depth=depth,
        )


class StateBuilder:
    """Stateless builder for root, child, and path-derived StateSnapshot instances."""

    def build_root(
        self,
        goal: Optional[str] = None,
        *,
        domain_rules: Sequence[str] = (),
        constraints: Sequence[str] = (),
        retrieved_data: Sequence[str] = (),
        root_id: str = "root",
    ) -> StateSnapshot:
        """Build a depth-0 root StateSnapshot with empty action history."""
        return _assemble_snapshot(
            goal=goal,
            history=(),
            domain_rules=domain_rules,
            constraints=constraints,
            retrieved_data=retrieved_data,
            node_id=root_id,
            depth=0,
        )

    def build_child(
        self,
        parent: Optional[StateSnapshot] = None,
        action: Optional[str] = None,
        *,
        child_node_id: Optional[str] = None,
        retrieved_data: Optional[Sequence[str]] = None,
    ) -> StateSnapshot:
        """Build a new child StateSnapshot from an immutable parent without mutating parent."""
        if not isinstance(parent, StateSnapshot):
            raise ContractViolation("parent must be a StateSnapshot instance")
        valid_action = _require_non_blank_str(action, "action")
        valid_child_id = _require_non_blank_str(child_node_id, "child_node_id")
        parent_depth = _require_non_negative_int(parent.depth, "parent.depth")
        parent_history = _require_str_tuple(parent.history, "parent.history")
        next_retrieved: Sequence[str] = (
            parent.retrieved_data if retrieved_data is None else retrieved_data
        )
        return _assemble_snapshot(
            goal=parent.goal,
            history=parent_history + (valid_action,),
            domain_rules=parent.domain_rules,
            constraints=parent.constraints,
            retrieved_data=next_retrieved,
            node_id=valid_child_id,
            depth=parent_depth + 1,
        )

    def build_from_path(
        self,
        goal: Optional[str] = None,
        actions: Sequence[str] = (),
        *,
        domain_rules: Sequence[str] = (),
        constraints: Sequence[str] = (),
        retrieved_data: Sequence[str] = (),
        node_id: Optional[str] = None,
    ) -> StateSnapshot:
        """Statelessly build a StateSnapshot from a root goal and an action sequence."""
        actions_tuple = _require_str_tuple(
            actions,
            "actions",
            reject_blank_items=True,
        )
        resolved_node_id: str
        if node_id is None:
            resolved_node_id = "root" if not actions_tuple else f"path_d{len(actions_tuple)}"
        else:
            resolved_node_id = _require_non_blank_str(node_id, "node_id")
        return _assemble_snapshot(
            goal=goal,
            history=actions_tuple,
            domain_rules=domain_rules,
            constraints=constraints,
            retrieved_data=retrieved_data,
            node_id=resolved_node_id,
            depth=len(actions_tuple),
            reject_blank_history=True,
        )
