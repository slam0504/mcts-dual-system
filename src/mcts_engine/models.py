from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, FrozenSet, List, Optional, Tuple

STOP_GOAL_REACHED = "goal_reached"
STOP_MAX_ITERATIONS = "max_iterations"
STOP_LATENCY_BUDGET_EXHAUSTED = "latency_budget_exhausted"
STOP_NO_VIABLE_TRAJECTORY = "no_viable_trajectory"
STOP_SEARCH_EXHAUSTED = "search_exhausted"

VALID_STOP_REASONS: FrozenSet[str] = frozenset(
    {
        STOP_GOAL_REACHED,
        STOP_MAX_ITERATIONS,
        STOP_LATENCY_BUDGET_EXHAUSTED,
        STOP_NO_VIABLE_TRAJECTORY,
        STOP_SEARCH_EXHAUSTED,
    }
)


@dataclass(frozen=True)
class StateSnapshot:
    """Immutable five-section state snapshot assembled for stateless evaluation."""

    goal: str
    history: Tuple[str, ...] = ()
    domain_rules: Tuple[str, ...] = ()
    constraints: Tuple[str, ...] = ()
    retrieved_data: Tuple[str, ...] = ()
    node_id: str = "root"
    depth: int = 0

    def to_text(self) -> str:
        """Render all five sections in deterministic order with placeholders for empty collections."""
        sections: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
            ("Goal", (self.goal,)),
            ("History", self.history),
            ("Domain Rules", self.domain_rules),
            ("Constraints", self.constraints),
            ("Retrieved Data", self.retrieved_data),
        )
        blocks: List[str] = []
        for title, items in sections:
            if title == "Goal":
                body = items[0] if items and items[0] else "(none)"
            elif items:
                body = "\n".join(f"- {item}" for item in items)
            else:
                body = "(none)"
            blocks.append(f"[{title}]\n{body}")
        return "\n\n".join(blocks)


@dataclass(frozen=True)
class Candidate:
    """Immutable candidate action proposed by PolicyGenerator."""

    action_id: str
    description: str = ""
    probability: Optional[float] = None


@dataclass(frozen=True)
class ChoiceResult:
    """Immutable output of the Choice (Dynamic Pruning) primitive."""

    probabilities: Dict[str, float]
    ranked_top_k: Tuple[str, ...]
    selected_choice: str
    source: str = "system1"
    latency_ms: float = 0.0
    request_id: str = ""


@dataclass(frozen=True)
class NoulResult:
    """Immutable output of the Noul (Early Stopping) primitive."""

    viability_probability: float
    goal_probability: float
    outcome: str
    early_stop: bool
    applied_thresholds: Dict[str, float]
    source: str = "system1"
    latency_ms: float = 0.0
    request_id: str = ""


@dataclass(frozen=True)
class ScoreResult:
    """Immutable output of the Score (Value Scoring) primitive."""

    score: float
    normalized_value: float
    source: str = "system1"
    latency_ms: float = 0.0
    request_id: str = ""


@dataclass(frozen=True)
class TrajectoryStep:
    """Immutable branch step used in Golden Trajectory and DPO pair recording."""

    node_id: str
    parent_node_id: str
    action_id: str
    value: float
    depth: int = 0
    visits: int = 0


@dataclass(frozen=True)
class TrajectoryWriteOutcome:
    """Immutable outcome describing L4 private trajectory persistence."""

    saved: bool
    reason: str
    path: Optional[str] = None
    storage_mode: str = "private"


@dataclass(frozen=True)
class EngineResult:
    """Immutable summary returned by DecisionEngine.run()."""

    stop_reason: str
    viable: bool
    final_output: Optional[str]
    golden_trajectory: Tuple[str, ...]
    iterations: int
    system1_calls_after_rollback: int
    trajectory_outcome: Optional[TrajectoryWriteOutcome] = None
    effective_mode: str = "shadow"
    rollback_triggered: bool = False
    rollback_reason: Optional[str] = None
    search_tree_snapshot: Optional[Dict[str, Any]] = None
