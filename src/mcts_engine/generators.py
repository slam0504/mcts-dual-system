from __future__ import annotations

import math
import threading
from collections import deque
from typing import (
    Any,
    Callable,
    Deque,
    Dict,
    List,
    Mapping,
    Optional,
    Protocol,
    Sequence,
    Set,
    Tuple,
    runtime_checkable,
)

from mcts_engine.errors import ContractViolation
from mcts_engine.models import Candidate, StateSnapshot

DEFAULT_POLICY_TEMPERATURE = 0.8
DEFAULT_EXECUTOR_TEMPERATURE = 0.1
MIN_TEMPERATURE = 0.0
MAX_TEMPERATURE = 2.0


def validate_temperature(
    temperature: Any,
    field_name: str = "temperature",
) -> float:
    """Validate that temperature is a finite real number within [0.0, 2.0]."""
    if isinstance(temperature, bool) or not isinstance(temperature, (int, float)):
        raise ContractViolation(
            f"{field_name} must be a finite real number, got {type(temperature).__name__}"
        )
    try:
        numeric = float(temperature)
    except OverflowError as exc:
        raise ContractViolation(f"{field_name} overflowed float range") from exc
    if not math.isfinite(numeric):
        raise ContractViolation(f"{field_name} must be finite, got {temperature!r}")
    if numeric < MIN_TEMPERATURE or numeric > MAX_TEMPERATURE:
        raise ContractViolation(
            f"{field_name} must be within [{MIN_TEMPERATURE}, {MAX_TEMPERATURE}], got {numeric!r}"
        )
    if numeric == 0.0:
        return 0.0
    return numeric


def _validate_snapshot(
    snapshot: Any,
    field_name: str = "snapshot",
) -> StateSnapshot:
    if not isinstance(snapshot, StateSnapshot):
        raise ContractViolation(
            f"{field_name} must be a StateSnapshot instance, got {type(snapshot).__name__}"
        )
    if not isinstance(snapshot.goal, str) or not snapshot.goal.strip():
        raise ContractViolation(f"{field_name}.goal must be a non-empty string")
    if not isinstance(snapshot.node_id, str) or not snapshot.node_id.strip():
        raise ContractViolation(f"{field_name}.node_id must be a non-empty string")
    if (
        isinstance(snapshot.depth, bool)
        or not isinstance(snapshot.depth, int)
        or snapshot.depth < 0
    ):
        raise ContractViolation(f"{field_name}.depth must be a non-negative integer")
    return snapshot


def validate_candidate_sequence(candidates: Any) -> Tuple[Candidate, ...]:
    """Validate a non-empty sequence of unique Candidate Action instances."""
    if (
        isinstance(candidates, (str, bytes, bytearray))
        or not isinstance(candidates, Sequence)
        or len(candidates) == 0
    ):
        raise ContractViolation(
            "candidates must be a non-empty sequence of Candidate instances"
        )
    seen_ids: Set[str] = set()
    validated: List[Candidate] = []
    for idx, item in enumerate(candidates):
        if not isinstance(item, Candidate):
            raise ContractViolation(
                f"candidates[{idx}] must be a Candidate instance, got {type(item).__name__}"
            )
        if not isinstance(item.action_id, str) or not item.action_id.strip():
            raise ContractViolation(
                f"candidates[{idx}].action_id must be a non-empty string"
            )
        if not isinstance(item.description, str):
            raise ContractViolation(
                f"candidates[{idx}].description must be a string"
            )
        if item.action_id in seen_ids:
            raise ContractViolation(
                f"duplicate candidate action_id is not allowed: {item.action_id!r}"
            )
        if item.probability is not None:
            if isinstance(item.probability, bool) or not isinstance(
                item.probability, (int, float)
            ):
                raise ContractViolation(
                    f"candidates[{idx}].probability must be a finite number in [0.0, 1.0]"
                )
            prob_f = float(item.probability)
            if not math.isfinite(prob_f) or prob_f < 0.0 or prob_f > 1.0:
                raise ContractViolation(
                    f"candidates[{idx}].probability must be within [0.0, 1.0], got {item.probability!r}"
                )
        seen_ids.add(item.action_id)
        validated.append(item)
    return tuple(validated)


def _validate_golden_trajectory(trajectory: Any) -> Tuple[str, ...]:
    if (
        isinstance(trajectory, (str, bytes, bytearray))
        or not isinstance(trajectory, Sequence)
        or len(trajectory) == 0
    ):
        raise ContractViolation(
            "golden_trajectory must be a non-empty sequence of node_id strings"
        )
    items: List[str] = []
    for idx, node_id in enumerate(trajectory):
        if not isinstance(node_id, str) or not node_id.strip():
            raise ContractViolation(
                f"golden_trajectory[{idx}] must be a non-empty string"
            )
        items.append(node_id)
    return tuple(items)


@runtime_checkable
class PolicyGeneratorProtocol(Protocol):
    """High-temperature PolicyGenerator protocol proposing Candidate Action sequences."""

    def generate_candidates(
        self,
        snapshot: StateSnapshot,
        *,
        temperature: float = DEFAULT_POLICY_TEMPERATURE,
    ) -> Sequence[Candidate]:
        """Generate Candidate Action items for an immutable StateSnapshot."""
        ...


@runtime_checkable
class FinalExecutorProtocol(Protocol):
    """Low-temperature FinalExecutor protocol synthesizing the final answer."""

    def execute(
        self,
        golden_trajectory: Sequence[str],
        final_snapshot: StateSnapshot,
        *,
        temperature: float = DEFAULT_EXECUTOR_TEMPERATURE,
    ) -> str:
        """Produce a final response from the converged Golden Trajectory."""
        ...


class ScriptedPolicyGenerator:
    """Deterministic thread-safe PolicyGenerator test double supporting node, queue, or callback scripts."""

    def __init__(
        self,
        by_node_id: Optional[Mapping[str, Sequence[Candidate]]] = None,
        *,
        queued: Optional[Sequence[Sequence[Candidate]]] = None,
        default_candidates: Optional[Sequence[Candidate]] = None,
        callback: Optional[Callable[[StateSnapshot, float], Sequence[Candidate]]] = None,
    ) -> None:
        validated_by_node: Dict[str, Tuple[Candidate, ...]] = {}
        if by_node_id is not None:
            if not isinstance(by_node_id, Mapping):
                raise ContractViolation("by_node_id must be a mapping or None")
            for raw_nid, raw_seq in by_node_id.items():
                if not isinstance(raw_nid, str) or not raw_nid.strip():
                    raise ContractViolation("by_node_id keys must be non-empty strings")
                validated_by_node[raw_nid] = validate_candidate_sequence(raw_seq)

        validated_queue: Deque[Tuple[Candidate, ...]] = deque()
        if queued is not None:
            if isinstance(queued, (str, bytes, bytearray)) or not isinstance(
                queued, Sequence
            ):
                raise ContractViolation(
                    "queued must be a sequence of candidate sequences or None"
                )
            for seq in queued:
                validated_queue.append(validate_candidate_sequence(seq))

        validated_default: Optional[Tuple[Candidate, ...]] = None
        if default_candidates is not None:
            validated_default = validate_candidate_sequence(default_candidates)

        if callback is not None and not callable(callback):
            raise ContractViolation("callback must be callable or None")

        self._lock = threading.Lock()
        self._by_node_id = validated_by_node
        self._queue = validated_queue
        self._default_candidates = validated_default
        self._callback = callback
        self._calls: List[Tuple[StateSnapshot, float]] = []

    @property
    def calls(self) -> Tuple[Tuple[StateSnapshot, float], ...]:
        """Return recorded (snapshot, temperature) calls in invocation order."""
        with self._lock:
            return tuple(self._calls)

    @property
    def call_count(self) -> int:
        """Return total number of generate_candidates invocations."""
        with self._lock:
            return len(self._calls)

    def set_for_node(
        self,
        node_id: str,
        candidates: Sequence[Candidate],
    ) -> None:
        """Register or replace scripted Candidate Action items for a specific node_id."""
        if not isinstance(node_id, str) or not node_id.strip():
            raise ContractViolation("node_id must be a non-empty string")
        validated = validate_candidate_sequence(candidates)
        with self._lock:
            self._by_node_id[node_id] = validated

    def queue_candidates(self, candidates: Sequence[Candidate]) -> None:
        """Append a scripted Candidate Action sequence to the FIFO queue."""
        validated = validate_candidate_sequence(candidates)
        with self._lock:
            self._queue.append(validated)

    def generate_candidates(
        self,
        snapshot: StateSnapshot,
        *,
        temperature: float = DEFAULT_POLICY_TEMPERATURE,
    ) -> Sequence[Candidate]:
        """Return scripted Candidate Action items for snapshot and record the call."""
        valid_snap = _validate_snapshot(snapshot, "snapshot")
        temp_f = validate_temperature(temperature, "temperature")

        cb: Optional[Callable[[StateSnapshot, float], Sequence[Candidate]]] = None
        resolved: Optional[Tuple[Candidate, ...]] = None

        with self._lock:
            self._calls.append((valid_snap, temp_f))
            if self._callback is not None:
                cb = self._callback
            elif valid_snap.node_id in self._by_node_id:
                resolved = self._by_node_id[valid_snap.node_id]
            elif self._queue:
                resolved = self._queue.popleft()
            elif self._default_candidates is not None:
                resolved = self._default_candidates

        if cb is not None:
            return validate_candidate_sequence(cb(valid_snap, temp_f))
        if resolved is not None:
            return resolved
        raise ContractViolation(
            f"No scripted candidates configured for node_id {valid_snap.node_id!r}"
        )


class RecordingFinalExecutor:
    """Deterministic thread-safe FinalExecutor recording received Golden Trajectory calls."""

    def __init__(
        self,
        *,
        formatter: Optional[Callable[[Tuple[str, ...], StateSnapshot, float], str]] = None,
        prefix: str = "FINAL",
    ) -> None:
        if formatter is not None and not callable(formatter):
            raise ContractViolation("formatter must be callable or None")
        if not isinstance(prefix, str) or not prefix.strip():
            raise ContractViolation("prefix must be a non-empty string")
        self._lock = threading.Lock()
        self._formatter = formatter
        self._prefix = prefix
        self._calls: List[Tuple[Tuple[str, ...], StateSnapshot, float]] = []

    @property
    def calls(self) -> Tuple[Tuple[Tuple[str, ...], StateSnapshot, float], ...]:
        """Return recorded (golden_trajectory, final_snapshot, temperature) calls."""
        with self._lock:
            return tuple(self._calls)

    @property
    def call_count(self) -> int:
        """Return total number of execute invocations."""
        with self._lock:
            return len(self._calls)

    @property
    def last_trajectory(self) -> Optional[Tuple[str, ...]]:
        """Return the most recently executed Golden Trajectory tuple, or None."""
        with self._lock:
            return self._calls[-1][0] if self._calls else None

    @property
    def last_snapshot(self) -> Optional[StateSnapshot]:
        """Return the most recently executed terminal StateSnapshot, or None."""
        with self._lock:
            return self._calls[-1][1] if self._calls else None

    def execute(
        self,
        golden_trajectory: Sequence[str],
        final_snapshot: StateSnapshot,
        *,
        temperature: float = DEFAULT_EXECUTOR_TEMPERATURE,
    ) -> str:
        """Record the converged Golden Trajectory and synthesize a deterministic answer."""
        temp_f = validate_temperature(temperature, "temperature")
        valid_snap = _validate_snapshot(final_snapshot, "final_snapshot")
        traj_tuple = _validate_golden_trajectory(golden_trajectory)

        if self._formatter is not None:
            output = self._formatter(traj_tuple, valid_snap, temp_f)
            if not isinstance(output, str) or not output.strip():
                raise ContractViolation(
                    "FinalExecutor formatter must return a non-empty string"
                )
        else:
            path_text = " -> ".join(traj_tuple)
            output = (
                f"{self._prefix}[{path_text}] @ {valid_snap.node_id}: {valid_snap.goal}"
            )

        with self._lock:
            self._calls.append((traj_tuple, valid_snap, temp_f))
        return output


def _validate_optional_timeout(
    timeout: Any,
    field_name: str = "timeout",
) -> Optional[float]:
    if timeout is None:
        return None
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)):
        raise ContractViolation(
            f"{field_name} must be a non-negative finite number or None, got {type(timeout).__name__}"
        )
    try:
        numeric = float(timeout)
    except OverflowError as exc:
        raise ContractViolation(f"{field_name} overflowed float range") from exc
    if not math.isfinite(numeric) or numeric < 0.0:
        raise ContractViolation(
            f"{field_name} must be finite and >= 0.0, got {timeout!r}"
        )
    return 0.0 if numeric == 0.0 else numeric


class DeadlineScriptedPolicyGenerator:
    """Thread-safe PolicyGenerator test double accepting optional timeout budget."""

    def __init__(
        self,
        by_node_id: Optional[Mapping[str, Sequence[Candidate]]] = None,
        *,
        queued: Optional[Sequence[Sequence[Candidate]]] = None,
        default_candidates: Optional[Sequence[Candidate]] = None,
        callback: Optional[
            Callable[[StateSnapshot, float, Optional[float]], Sequence[Candidate]]
        ] = None,
    ) -> None:
        if callback is not None and not callable(callback):
            raise ContractViolation("callback must be callable or None")
        self._delegate = ScriptedPolicyGenerator(
            by_node_id,
            queued=queued,
            default_candidates=default_candidates,
        )
        self._callback = callback
        self._lock = threading.Lock()
        self._calls: List[Tuple[StateSnapshot, float, Optional[float]]] = []

    @property
    def calls(self) -> Tuple[Tuple[StateSnapshot, float, Optional[float]], ...]:
        """Return recorded (snapshot, temperature, timeout) calls in invocation order."""
        with self._lock:
            return tuple(self._calls)

    @property
    def recorded_timeouts(self) -> Tuple[Optional[float], ...]:
        """Return recorded optional timeout arguments in invocation order."""
        with self._lock:
            return tuple(entry[2] for entry in self._calls)

    @property
    def call_count(self) -> int:
        """Return total number of generate_candidates invocations."""
        with self._lock:
            return len(self._calls)

    def set_for_node(
        self,
        node_id: str,
        candidates: Sequence[Candidate],
    ) -> None:
        """Register or replace scripted Candidate Action items for a specific node_id."""
        self._delegate.set_for_node(node_id, candidates)

    def queue_candidates(self, candidates: Sequence[Candidate]) -> None:
        """Append a scripted Candidate Action sequence to the FIFO queue."""
        self._delegate.queue_candidates(candidates)

    def generate_candidates(
        self,
        snapshot: StateSnapshot,
        *,
        temperature: float = DEFAULT_POLICY_TEMPERATURE,
        timeout: Optional[float] = None,
    ) -> Sequence[Candidate]:
        """Return scripted Candidate Action items and record (snapshot, temperature, timeout)."""
        valid_snap = _validate_snapshot(snapshot, "snapshot")
        temp_f = validate_temperature(temperature, "temperature")
        timeout_f = _validate_optional_timeout(timeout, "timeout")

        with self._lock:
            self._calls.append((valid_snap, temp_f, timeout_f))
            cb = self._callback

        if cb is not None:
            return validate_candidate_sequence(cb(valid_snap, temp_f, timeout_f))
        return self._delegate.generate_candidates(valid_snap, temperature=temp_f)


class DeadlineRecordingFinalExecutor:
    """Thread-safe FinalExecutor test double accepting and recording optional timeout."""

    def __init__(
        self,
        *,
        formatter: Optional[
            Callable[[Tuple[str, ...], StateSnapshot, float, Optional[float]], str]
        ] = None,
        prefix: str = "FINAL",
    ) -> None:
        if formatter is not None and not callable(formatter):
            raise ContractViolation("formatter must be callable or None")
        if not isinstance(prefix, str) or not prefix.strip():
            raise ContractViolation("prefix must be a non-empty string")
        self._lock = threading.Lock()
        self._formatter = formatter
        self._prefix = prefix
        self._calls: List[
            Tuple[Tuple[str, ...], StateSnapshot, float, Optional[float]]
        ] = []

    @property
    def calls(
        self,
    ) -> Tuple[Tuple[Tuple[str, ...], StateSnapshot, float, Optional[float]], ...]:
        """Return recorded (golden_trajectory, final_snapshot, temperature, timeout) calls."""
        with self._lock:
            return tuple(self._calls)

    @property
    def recorded_timeouts(self) -> Tuple[Optional[float], ...]:
        """Return recorded optional timeout arguments in invocation order."""
        with self._lock:
            return tuple(entry[3] for entry in self._calls)

    @property
    def call_count(self) -> int:
        """Return total number of execute invocations."""
        with self._lock:
            return len(self._calls)

    @property
    def last_trajectory(self) -> Optional[Tuple[str, ...]]:
        """Return the most recently executed Golden Trajectory tuple, or None."""
        with self._lock:
            return self._calls[-1][0] if self._calls else None

    @property
    def last_snapshot(self) -> Optional[StateSnapshot]:
        """Return the most recently executed terminal StateSnapshot, or None."""
        with self._lock:
            return self._calls[-1][1] if self._calls else None

    def execute(
        self,
        golden_trajectory: Sequence[str],
        final_snapshot: StateSnapshot,
        *,
        temperature: float = DEFAULT_EXECUTOR_TEMPERATURE,
        timeout: Optional[float] = None,
    ) -> str:
        """Record Golden Trajectory with timeout and synthesize a deterministic answer."""
        temp_f = validate_temperature(temperature, "temperature")
        valid_snap = _validate_snapshot(final_snapshot, "final_snapshot")
        traj_tuple = _validate_golden_trajectory(golden_trajectory)
        timeout_f = _validate_optional_timeout(timeout, "timeout")

        if self._formatter is not None:
            output = self._formatter(traj_tuple, valid_snap, temp_f, timeout_f)
            if not isinstance(output, str) or not output.strip():
                raise ContractViolation(
                    "FinalExecutor formatter must return a non-empty string"
                )
        else:
            path_text = " -> ".join(traj_tuple)
            output = (
                f"{self._prefix}[{path_text}] @ {valid_snap.node_id}: {valid_snap.goal}"
            )

        with self._lock:
            self._calls.append((traj_tuple, valid_snap, temp_f, timeout_f))
        return output
