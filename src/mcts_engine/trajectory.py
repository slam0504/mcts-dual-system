from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple, Union

from mcts_engine import schema_check
from mcts_engine.config import EngineConfig
from mcts_engine.errors import ContractViolation, UnsafePrivatePath
from mcts_engine.models import TrajectoryStep, TrajectoryWriteOutcome
from mcts_engine.overlay import (
    DEFAULT_PRIVATE_DIR_NAME,
    PRIVATE_DIR_ENV,
    atomic_write_private_json,
    require_private_dir,
    resolve_private_file_path,
    validate_relative_private_path,
    validate_tree_id,
)
from mcts_engine.tree import (
    STATUS_PRUNED,
    TERMINAL_CONSTRAINT_VIOLATED,
    TreeManager,
)

_ALLOWED_BRANCH_KEYS = frozenset({"node_id", "parent_node_id", "action_id", "value"})


def _require_non_empty_str(value: Any, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ContractViolation(f"{field_name} must be a non-empty string")
    return value


def _require_finite_float(value: Any, field_name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ContractViolation(f"{field_name} must be a finite real number")
    try:
        numeric = float(value)
    except OverflowError as exc:
        raise ContractViolation(f"{field_name} overflowed float range") from exc
    if not math.isfinite(numeric):
        raise ContractViolation(f"{field_name} must be finite, got {value!r}")
    return 0.0 if numeric == 0.0 else numeric


def _require_non_negative_int(value: Any, field_name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ContractViolation(f"{field_name} must be an integer >= 0")
    return value


def _coerce_trajectory_step(
    step_or_node_id: Union[TrajectoryStep, Mapping[str, Any], str],
    *,
    parent_node_id: Optional[str] = None,
    action_id: Optional[str] = None,
    value: Optional[float] = None,
    depth: int = 0,
    visits: int = 0,
) -> TrajectoryStep:
    if isinstance(step_or_node_id, TrajectoryStep):
        return TrajectoryStep(
            node_id=_require_non_empty_str(step_or_node_id.node_id, "node_id"),
            parent_node_id=_require_non_empty_str(
                step_or_node_id.parent_node_id,
                "parent_node_id",
            ),
            action_id=_require_non_empty_str(step_or_node_id.action_id, "action_id"),
            value=_require_finite_float(step_or_node_id.value, "value"),
            depth=_require_non_negative_int(step_or_node_id.depth, "depth"),
            visits=_require_non_negative_int(step_or_node_id.visits, "visits"),
        )
    if isinstance(step_or_node_id, Mapping):
        unknown_keys = set(step_or_node_id.keys()) - (
            _ALLOWED_BRANCH_KEYS | {"depth", "visits"}
        )
        if unknown_keys:
            raise ContractViolation(
                f"unexpected branch field(s): {sorted(unknown_keys)}"
            )
        return TrajectoryStep(
            node_id=_require_non_empty_str(step_or_node_id.get("node_id"), "node_id"),
            parent_node_id=_require_non_empty_str(
                step_or_node_id.get("parent_node_id"),
                "parent_node_id",
            ),
            action_id=_require_non_empty_str(
                step_or_node_id.get("action_id"),
                "action_id",
            ),
            value=_require_finite_float(step_or_node_id.get("value"), "value"),
            depth=_require_non_negative_int(step_or_node_id.get("depth", 0), "depth"),
            visits=_require_non_negative_int(
                step_or_node_id.get("visits", 0),
                "visits",
            ),
        )
    if isinstance(step_or_node_id, str):
        return TrajectoryStep(
            node_id=_require_non_empty_str(step_or_node_id, "node_id"),
            parent_node_id=_require_non_empty_str(parent_node_id, "parent_node_id"),
            action_id=_require_non_empty_str(action_id, "action_id"),
            value=_require_finite_float(value, "value"),
            depth=_require_non_negative_int(depth, "depth"),
            visits=_require_non_negative_int(visits, "visits"),
        )
    raise ContractViolation(
        "branch entry must be a TrajectoryStep, Mapping, or node_id string"
    )


def _step_to_branch_dict(
    item: Union[TrajectoryStep, Mapping[str, Any]],
) -> Dict[str, Any]:
    if isinstance(item, TrajectoryStep):
        validated = _coerce_trajectory_step(item)
        return {
            "node_id": validated.node_id,
            "parent_node_id": validated.parent_node_id,
            "action_id": validated.action_id,
            "value": validated.value,
        }
    if isinstance(item, Mapping):
        unknown_keys = set(item.keys()) - _ALLOWED_BRANCH_KEYS
        if unknown_keys:
            raise ContractViolation(
                f"trajectory branch allows only {sorted(_ALLOWED_BRANCH_KEYS)}, got extra {sorted(unknown_keys)}"
            )
        return {
            "node_id": _require_non_empty_str(item.get("node_id"), "node_id"),
            "parent_node_id": _require_non_empty_str(
                item.get("parent_node_id"),
                "parent_node_id",
            ),
            "action_id": _require_non_empty_str(item.get("action_id"), "action_id"),
            "value": _require_finite_float(item.get("value"), "value"),
        }
    raise ContractViolation("trajectory branch item must be a TrajectoryStep or Mapping")


def _validate_sequence_arg(
    seq: Any,
    field_name: str,
) -> Tuple[Any, ...]:
    if isinstance(seq, (str, bytes, bytearray)) or not isinstance(seq, Sequence):
        raise ContractViolation(f"{field_name} must be a sequence")
    return tuple(seq)


class TrajectoryLogger:
    """Collects sibling Chosen and Rejected branch pairs for L4 private persistence."""

    def __init__(
        self,
        tree_id: Optional[str] = None,
        *,
        schema_dir: Optional[Path] = None,
    ) -> None:
        self._tree_id = tree_id
        self._schema_dir = schema_dir
        self._chosen: List[TrajectoryStep] = []
        self._rejected: List[TrajectoryStep] = []
        self._golden_trajectory: Tuple[str, ...] = ()

    @property
    def chosen_steps(self) -> Tuple[TrajectoryStep, ...]:
        """Return recorded Chosen steps in insertion order."""
        return tuple(self._chosen)

    @property
    def rejected_steps(self) -> Tuple[TrajectoryStep, ...]:
        """Return recorded Rejected steps in insertion order."""
        return tuple(self._rejected)

    def clear(self) -> None:
        """Reset recorded Chosen, Rejected, and Golden Trajectory buffers."""
        self._chosen.clear()
        self._rejected.clear()
        self._golden_trajectory = ()

    def record_chosen(
        self,
        step_or_node_id: Union[TrajectoryStep, Mapping[str, Any], str],
        *,
        parent_node_id: Optional[str] = None,
        action_id: Optional[str] = None,
        value: Optional[float] = None,
        depth: int = 0,
        visits: int = 0,
    ) -> TrajectoryStep:
        """Record one compliant Chosen branch step."""
        step = _coerce_trajectory_step(
            step_or_node_id,
            parent_node_id=parent_node_id,
            action_id=action_id,
            value=value,
            depth=depth,
            visits=visits,
        )
        self._chosen.append(step)
        return step

    def record_rejected(
        self,
        step_or_node_id: Union[TrajectoryStep, Mapping[str, Any], str],
        *,
        parent_node_id: Optional[str] = None,
        action_id: Optional[str] = None,
        value: Optional[float] = None,
        depth: int = 0,
        visits: int = 0,
    ) -> TrajectoryStep:
        """Record one pruned or violated Rejected branch step."""
        step = _coerce_trajectory_step(
            step_or_node_id,
            parent_node_id=parent_node_id,
            action_id=action_id,
            value=value,
            depth=depth,
            visits=visits,
        )
        self._rejected.append(step)
        return step

    def collect_from_tree(
        self,
        tree: TreeManager,
    ) -> Tuple[Tuple[TrajectoryStep, ...], Tuple[TrajectoryStep, ...]]:
        """Extract sibling-paired Chosen and Rejected branches from a Search Tree."""
        if not isinstance(tree, TreeManager):
            raise ContractViolation("tree must be a TreeManager")

        paired_chosen: List[TrajectoryStep] = []
        paired_rejected: List[TrajectoryStep] = []

        for parent in tree.all_nodes():
            if not parent.children_ids:
                continue
            parent_chosen: List[TrajectoryStep] = []
            parent_rejected: List[TrajectoryStep] = []

            for cid in parent.children_ids:
                child = tree.get_node(cid)
                action_id = _require_non_empty_str(
                    child.action_id,
                    f"node {child.node_id!r} action_id",
                )
                is_rejected = (
                    child.status == STATUS_PRUNED
                    or child.terminal_reason == TERMINAL_CONSTRAINT_VIOLATED
                )
                if is_rejected:
                    raw_val = child.win_rate if child.visits > 0 else 0.0
                    parent_rejected.append(
                        TrajectoryStep(
                            node_id=child.node_id,
                            parent_node_id=parent.node_id,
                            action_id=action_id,
                            value=_require_finite_float(raw_val, "rejected.value"),
                            depth=child.depth,
                            visits=child.visits,
                        )
                    )
                else:
                    raw_val = (
                        child.win_rate
                        if child.visits > 0
                        else float(child.prior_probability or 0.0)
                    )
                    parent_chosen.append(
                        TrajectoryStep(
                            node_id=child.node_id,
                            parent_node_id=parent.node_id,
                            action_id=action_id,
                            value=_require_finite_float(raw_val, "chosen.value"),
                            depth=child.depth,
                            visits=child.visits,
                        )
                    )

            if parent_chosen and parent_rejected:
                paired_chosen.extend(parent_chosen)
                paired_rejected.extend(parent_rejected)

        self._tree_id = tree.tree_id
        self._chosen = list(paired_chosen)
        self._rejected = list(paired_rejected)
        self._golden_trajectory = tree.extract_golden_trajectory()
        return tuple(paired_chosen), tuple(paired_rejected)

    def build_payload(
        self,
        tree_id: Optional[str] = None,
        *,
        chosen: Optional[Sequence[Union[TrajectoryStep, Mapping[str, Any]]]] = None,
        rejected: Optional[Sequence[Union[TrajectoryStep, Mapping[str, Any]]]] = None,
        golden_trajectory: Optional[Sequence[str]] = None,
        trajectory_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Build and schema-validate a private trajectory payload dict."""
        resolved_tree_id = self._tree_id if tree_id is None else tree_id
        if resolved_tree_id is None:
            raise ContractViolation("tree_id is required to build trajectory payload")
        safe_tree_id = validate_tree_id(resolved_tree_id)

        if trajectory_id is None:
            resolved_traj_id = f"traj-{safe_tree_id}"
        else:
            resolved_traj_id = _require_non_empty_str(trajectory_id, "trajectory_id")

        chosen_seq = (
            tuple(self._chosen)
            if chosen is None
            else _validate_sequence_arg(chosen, "chosen")
        )
        rejected_seq = (
            tuple(self._rejected)
            if rejected is None
            else _validate_sequence_arg(rejected, "rejected")
        )
        golden_seq = (
            self._golden_trajectory
            if golden_trajectory is None
            else _validate_sequence_arg(golden_trajectory, "golden_trajectory")
        )

        chosen_dicts = [_step_to_branch_dict(item) for item in chosen_seq]
        rejected_dicts = [_step_to_branch_dict(item) for item in rejected_seq]
        golden_list = [
            _require_non_empty_str(node_id, "golden_trajectory item")
            for node_id in golden_seq
        ]

        payload: Dict[str, Any] = {
            "schema_version": 1,
            "trajectory_id": resolved_traj_id,
            "storage_mode": "private",
            "synthetic": False,
            "tree_id": safe_tree_id,
            "chosen": chosen_dicts,
            "rejected": rejected_dicts,
            "golden_trajectory": golden_list,
        }
        schema_check.assert_valid(
            payload,
            "trajectory.schema.json",
            schema_dir=self._schema_dir,
        )
        return payload


class TrajectoryStore:
    """Persists schema-validated private trajectories under C10 fail-closed guards."""

    def __init__(
        self,
        repo_root: Union[str, Path],
        *,
        env: Optional[Mapping[str, str]] = None,
        private_dir_env: str = PRIVATE_DIR_ENV,
        schema_dir: Optional[Path] = None,
    ) -> None:
        if not isinstance(repo_root, (str, Path)) or (
            isinstance(repo_root, str) and not repo_root.strip()
        ):
            raise ContractViolation("repo_root must be a non-empty str or Path")
        if env is not None and not isinstance(env, Mapping):
            raise ContractViolation("env must be a mapping when provided")
        if not isinstance(private_dir_env, str) or not private_dir_env.strip():
            raise ContractViolation("private_dir_env must be a non-empty string")
        self._repo_root = Path(repo_root)
        self._env = env
        self._private_dir_env = private_dir_env
        self._schema_dir = schema_dir

    @classmethod
    def from_config(
        cls,
        config: EngineConfig,
        repo_root: Union[str, Path],
        *,
        env: Optional[Mapping[str, str]] = None,
        schema_dir: Optional[Path] = None,
    ) -> TrajectoryStore:
        """Construct a TrajectoryStore bound to EngineConfig overlay settings."""
        if not isinstance(config, EngineConfig):
            raise ContractViolation("config must be an EngineConfig")
        if config.overlay.on_unavailable != "fail_closed":
            raise ContractViolation("overlay.on_unavailable must be 'fail_closed'")
        return cls(
            repo_root,
            env=env,
            private_dir_env=config.overlay.private_dir_env,
            schema_dir=schema_dir,
        )

    def _prepare_target(
        self,
        tree_id: str,
        rel_path: Optional[Union[str, Path]],
    ) -> Tuple[str, Path, Path]:
        safe_tree_id = validate_tree_id(tree_id)
        target_rel = validate_relative_private_path(
            f"trajectory-{safe_tree_id}.json" if rel_path is None else rel_path
        )
        private_root = require_private_dir(
            self._repo_root,
            env=self._env,
            env_var=self._private_dir_env,
        )
        resolved_target = resolve_private_file_path(private_root, target_rel)
        repo_resolved = self._repo_root.expanduser().resolve(strict=True)
        canonical_in_repo = repo_resolved / DEFAULT_PRIVATE_DIR_NAME
        if resolved_target == repo_resolved or (
            repo_resolved in resolved_target.parents
            and canonical_in_repo not in resolved_target.parents
        ):
            raise UnsafePrivatePath(
                "target trajectory file resolves inside public repository tree"
            )
        return safe_tree_id, private_root, target_rel

    def save(
        self,
        tree_id: str,
        *,
        chosen: Sequence[Union[TrajectoryStep, Mapping[str, Any]]],
        rejected: Sequence[Union[TrajectoryStep, Mapping[str, Any]]],
        golden_trajectory: Sequence[str],
        trajectory_id: Optional[str] = None,
        rel_path: Optional[Union[str, Path]] = None,
        before_open_hook: Optional[Callable[[Path], None]] = None,
        before_write_hook: Optional[Callable[[Path], None]] = None,
        before_replace_hook: Optional[Callable[[Path], None]] = None,
        before_commit_hook: Optional[Callable[[Path], None]] = None,
    ) -> TrajectoryWriteOutcome:
        """Validate private directory, verify paired branches, and persist atomically."""
        safe_tree_id, private_root, target_rel = self._prepare_target(tree_id, rel_path)

        chosen_seq = _validate_sequence_arg(chosen, "chosen")
        rejected_seq = _validate_sequence_arg(rejected, "rejected")
        golden_seq = _validate_sequence_arg(golden_trajectory, "golden_trajectory")

        if len(rejected_seq) == 0:
            return TrajectoryWriteOutcome(
                saved=False,
                reason="no_rejected_branches",
                path=None,
                storage_mode="private",
            )

        logger = TrajectoryLogger(safe_tree_id, schema_dir=self._schema_dir)
        payload = logger.build_payload(
            safe_tree_id,
            chosen=chosen_seq,
            rejected=rejected_seq,
            golden_trajectory=golden_seq,
            trajectory_id=trajectory_id,
        )
        written_path = atomic_write_private_json(
            private_root,
            target_rel,
            payload,
            before_open_hook=before_open_hook,
            before_write_hook=before_write_hook,
            before_replace_hook=before_replace_hook,
            before_commit_hook=before_commit_hook,
        )
        return TrajectoryWriteOutcome(
            saved=True,
            reason="written",
            path=str(written_path),
            storage_mode="private",
        )

    def save_from_tree(
        self,
        tree_or_id: Union[TreeManager, str],
        tree_manager: Optional[TreeManager] = None,
        *,
        golden_trajectory: Optional[Sequence[str]] = None,
        trajectory_id: Optional[str] = None,
        rel_path: Optional[Union[str, Path]] = None,
        before_open_hook: Optional[Callable[[Path], None]] = None,
        before_write_hook: Optional[Callable[[Path], None]] = None,
        before_replace_hook: Optional[Callable[[Path], None]] = None,
        before_commit_hook: Optional[Callable[[Path], None]] = None,
    ) -> TrajectoryWriteOutcome:
        """Extract paired branches from TreeManager and persist under C10 ordering."""
        if tree_manager is None:
            if not isinstance(tree_or_id, TreeManager):
                raise ContractViolation(
                    "save_from_tree requires a TreeManager or (tree_id, TreeManager)"
                )
            resolved_tree = tree_or_id
            resolved_tree_id = resolved_tree.tree_id
        else:
            if not isinstance(tree_or_id, str):
                raise UnsafePrivatePath("tree_id must be a string")
            resolved_tree_id = tree_or_id
            resolved_tree = tree_manager

        safe_tree_id, private_root, target_rel = self._prepare_target(
            resolved_tree_id,
            rel_path,
        )
        if not isinstance(resolved_tree, TreeManager):
            raise ContractViolation("tree_manager must be a TreeManager")

        logger = TrajectoryLogger(safe_tree_id, schema_dir=self._schema_dir)
        chosen_steps, rejected_steps = logger.collect_from_tree(resolved_tree)
        if len(rejected_steps) == 0:
            return TrajectoryWriteOutcome(
                saved=False,
                reason="no_rejected_branches",
                path=None,
                storage_mode="private",
            )

        resolved_golden = (
            resolved_tree.extract_golden_trajectory()
            if golden_trajectory is None
            else golden_trajectory
        )
        payload = logger.build_payload(
            safe_tree_id,
            chosen=chosen_steps,
            rejected=rejected_steps,
            golden_trajectory=resolved_golden,
            trajectory_id=trajectory_id,
        )
        written_path = atomic_write_private_json(
            private_root,
            target_rel,
            payload,
            before_open_hook=before_open_hook,
            before_write_hook=before_write_hook,
            before_replace_hook=before_replace_hook,
            before_commit_hook=before_commit_hook,
        )
        return TrajectoryWriteOutcome(
            saved=True,
            reason="written",
            path=str(written_path),
            storage_mode="private",
        )

    def save_tree(
        self,
        tree_or_id: Union[TreeManager, str],
        tree_manager: Optional[TreeManager] = None,
        *,
        golden_trajectory: Optional[Sequence[str]] = None,
        trajectory_id: Optional[str] = None,
        rel_path: Optional[Union[str, Path]] = None,
        before_open_hook: Optional[Callable[[Path], None]] = None,
        before_write_hook: Optional[Callable[[Path], None]] = None,
        before_replace_hook: Optional[Callable[[Path], None]] = None,
        before_commit_hook: Optional[Callable[[Path], None]] = None,
    ) -> TrajectoryWriteOutcome:
        """Alias of save_from_tree supporting both (tree) and (tree_id, tree)."""
        return self.save_from_tree(
            tree_or_id,
            tree_manager,
            golden_trajectory=golden_trajectory,
            trajectory_id=trajectory_id,
            rel_path=rel_path,
            before_open_hook=before_open_hook,
            before_write_hook=before_write_hook,
            before_replace_hook=before_replace_hook,
            before_commit_hook=before_commit_hook,
        )
