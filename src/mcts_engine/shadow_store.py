from __future__ import annotations

import json
import math
import os
import re
import stat
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from types import MappingProxyType
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Set, Tuple, Union

from mcts_engine import overlay, shadow
from mcts_engine.errors import ContractViolation, UnsafePrivatePath
from mcts_engine.models import EngineResult

SHADOW_OBSERVATION_SCHEMA_VERSION = 1
DEFAULT_SHADOW_OBS_REL_PATH = "shadow/observations.jsonl"

_SENSITIVE_LOCAL_PATH_PATTERNS: Tuple[re.Pattern[str], ...] = (
    re.compile(r"(?i)(?<![A-Za-z0-9_.-])[/]users(?:\\)?[/][^/\s'\"`<>]+"),
    re.compile(r"(?i)(?<![A-Za-z0-9_.-])[/]home(?:\\)?[/][^/\s'\"`<>]+"),
    re.compile(r"(?i)[A-Za-z]:[\\/]+users[\\/]+[^\\/\s'\"`<>]+"),
    re.compile(r"(?i)(?<![A-Za-z0-9_.-])[/]private(?:\\)?[/](?:var|tmp|etc)(?:\\)?[/][^/\s'\"`<>]+"),
    re.compile(r"(?i)(?<![A-Za-z0-9_.-])[/]tmp(?:\\)?[/][^/\s'\"`<>]+"),
)

_CONTROL_CHAR_RE = re.compile(r"[\x00-\x1f\x7f]")


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _assert_no_sensitive_local_path(value: str, *, field_name: str) -> None:
    for pattern in _SENSITIVE_LOCAL_PATH_PATTERNS:
        if pattern.search(value) is not None:
            raise ContractViolation(
                f"{field_name} contains a forbidden local path pattern"
            )


def _validate_non_empty_token(value: Any, *, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        raise ContractViolation(
            f"{field_name} must be a non-empty string without surrounding whitespace"
        )
    if _CONTROL_CHAR_RE.search(value) is not None:
        raise ContractViolation(
            f"{field_name} must not contain control characters"
        )
    _assert_no_sensitive_local_path(value, field_name=field_name)
    return value


def _validate_optional_token(value: Any, *, field_name: str) -> Optional[str]:
    if value is None:
        return None
    return _validate_non_empty_token(value, field_name=field_name)


def _validate_probability(value: Any, *, field_name: str = "predicted_probability") -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
        raise ContractViolation(
            f"{field_name} must be a finite real number in [0.0, 1.0], got {value!r}"
        )
    prob = float(value)
    if not math.isfinite(prob) or prob < 0.0 or prob > 1.0:
        raise ContractViolation(
            f"{field_name} must be finite and within [0.0, 1.0], got {value!r}"
        )
    return prob


def _validate_optional_binary_label(value: Any) -> Optional[int]:
    if value is None:
        return None
    if isinstance(value, bool):
        return 1 if value else 0
    if isinstance(value, int) and value in (0, 1):
        return value
    raise ContractViolation(
        f"outcome_label must be None, bool, or integer 0/1, got {value!r}"
    )


def _validate_safety_flags(flags: Any) -> Mapping[str, bool]:
    if not isinstance(flags, Mapping):
        raise ContractViolation("safety_flags must be a mapping")
    expected = shadow.FIXED_SHADOW_FLAGS
    if set(flags.keys()) != set(expected.keys()):
        raise ContractViolation(
            f"safety_flags keys must match {sorted(expected.keys())}"
        )
    normalized: Dict[str, bool] = {}
    for key, expected_val in expected.items():
        actual = flags[key]
        if not isinstance(actual, bool) or actual is not expected_val:
            raise ContractViolation(
                f"safety_flags[{key!r}] must be {expected_val!r}, got {actual!r}"
            )
        normalized[key] = actual
    return MappingProxyType(normalized)


@dataclass(frozen=True)
class ShadowObservation:
    """Validated immutable shadow observation compatible with calibration.py."""

    sample_id: str
    predicted_probability: float
    tree_id: str
    node_id: str
    recorded_at: str
    schema_version: int = SHADOW_OBSERVATION_SCHEMA_VERSION
    action_id: Optional[str] = None
    outcome_label: Optional[int] = None
    effective_mode: str = "shadow"
    shadow_only: bool = True
    safety_flags: Mapping[str, bool] = shadow.FIXED_SHADOW_FLAGS
    stop_reason: Optional[str] = None
    viable: Optional[bool] = None

    def __post_init__(self) -> None:
        if (
            isinstance(self.schema_version, bool)
            or not isinstance(self.schema_version, int)
            or self.schema_version != SHADOW_OBSERVATION_SCHEMA_VERSION
        ):
            raise ContractViolation(
                f"schema_version must be {SHADOW_OBSERVATION_SCHEMA_VERSION}"
            )
        object.__setattr__(
            self,
            "sample_id",
            _validate_non_empty_token(self.sample_id, field_name="sample_id"),
        )
        object.__setattr__(
            self,
            "predicted_probability",
            _validate_probability(self.predicted_probability),
        )
        object.__setattr__(self, "tree_id", overlay.validate_tree_id(self.tree_id))
        object.__setattr__(
            self,
            "node_id",
            _validate_non_empty_token(self.node_id, field_name="node_id"),
        )
        object.__setattr__(
            self,
            "recorded_at",
            _validate_non_empty_token(self.recorded_at, field_name="recorded_at"),
        )
        object.__setattr__(
            self,
            "action_id",
            _validate_optional_token(self.action_id, field_name="action_id"),
        )
        object.__setattr__(
            self,
            "outcome_label",
            _validate_optional_binary_label(self.outcome_label),
        )
        if not isinstance(self.effective_mode, str) or self.effective_mode not in shadow.VALID_SHADOW_MODES:
            raise ContractViolation(
                f"effective_mode must be one of {sorted(shadow.VALID_SHADOW_MODES)}, got {self.effective_mode!r}"
            )
        if not isinstance(self.shadow_only, bool) or self.shadow_only is not True:
            raise ContractViolation("shadow_only must be strictly True")
        object.__setattr__(
            self,
            "safety_flags",
            _validate_safety_flags(self.safety_flags),
        )
        object.__setattr__(
            self,
            "stop_reason",
            _validate_optional_token(self.stop_reason, field_name="stop_reason"),
        )
        if self.viable is not None and not isinstance(self.viable, bool):
            raise ContractViolation(
                f"viable must be bool or None, got {self.viable!r}"
            )

    def to_dict(self) -> Dict[str, Any]:
        """Convert observation into a JSON-serializable dict compatible with calibration.py."""
        payload: Dict[str, Any] = {
            "schema_version": self.schema_version,
            "sample_id": self.sample_id,
            "predicted_probability": self.predicted_probability,
            "tree_id": self.tree_id,
            "node_id": self.node_id,
            "recorded_at": self.recorded_at,
            "effective_mode": self.effective_mode,
            "shadow_only": True,
            "safety_flags": dict(self.safety_flags),
        }
        if self.action_id is not None:
            payload["action_id"] = self.action_id
        if self.outcome_label is not None:
            payload["outcome_label"] = self.outcome_label
        if self.stop_reason is not None:
            payload["stop_reason"] = self.stop_reason
        if self.viable is not None:
            payload["viable"] = self.viable
        return payload

    def to_json_line(self) -> str:
        """Serialize observation into a single finite UTF-8 JSON line."""
        return json.dumps(
            self.to_dict(),
            ensure_ascii=False,
            sort_keys=True,
            allow_nan=False,
        )


def validate_shadow_observation(item: Any) -> ShadowObservation:
    """Validate and normalize a ShadowObservation instance or mapping."""
    if isinstance(item, ShadowObservation):
        return item
    if not isinstance(item, Mapping):
        raise ContractViolation(
            "shadow observation must be a ShadowObservation or mapping"
        )
    required = ("sample_id", "predicted_probability", "tree_id", "node_id")
    for key in required:
        if key not in item:
            raise ContractViolation(f"shadow observation is missing required field {key!r}")
    return ShadowObservation(
        sample_id=item["sample_id"],
        predicted_probability=item["predicted_probability"],
        tree_id=item["tree_id"],
        node_id=item["node_id"],
        recorded_at=item.get("recorded_at", _utc_now_iso()),
        schema_version=item.get("schema_version", SHADOW_OBSERVATION_SCHEMA_VERSION),
        action_id=item.get("action_id"),
        outcome_label=item.get("outcome_label"),
        effective_mode=item.get("effective_mode", "shadow"),
        shadow_only=item.get("shadow_only", True),
        safety_flags=item.get("safety_flags", shadow.FIXED_SHADOW_FLAGS),
        stop_reason=item.get("stop_reason"),
        viable=item.get("viable"),
    )


def compute_shadow_obs_persistence_rate(attempted: int, persisted: int) -> float:
    """Compute shadow observation persistence rate fail-closed (no fake 100% on empty)."""
    if isinstance(attempted, bool) or not isinstance(attempted, int):
        raise ContractViolation(
            f"attempted must be an integer, got {attempted!r}"
        )
    if isinstance(persisted, bool) or not isinstance(persisted, int):
        raise ContractViolation(
            f"persisted must be an integer, got {persisted!r}"
        )
    if attempted <= 0:
        raise ContractViolation(
            "attempted shadow observations must be > 0 (fail-closed on empty sample)"
        )
    if persisted < 0 or persisted > attempted:
        raise ContractViolation(
            f"inconsistent persistence counts: persisted={persisted}, attempted={attempted}"
        )
    return float(persisted / attempted)


def validate_shadow_obs_rel_path(rel_path: Union[str, Path]) -> Path:
    """Validate a relative output path strictly inside the private overlay root."""
    clean_rel = overlay.validate_relative_private_path(rel_path)
    if clean_rel.name.endswith(".tmp"):
        raise UnsafePrivatePath(
            f"temporary suffix '.tmp' is forbidden for shadow observation target: {rel_path!r}"
        )
    return clean_rel


def serialize_shadow_observations(
    observations: Sequence[Union[ShadowObservation, Mapping[str, Any]]],
) -> Tuple[bytes, Tuple[ShadowObservation, ...]]:
    """Validate and deterministically serialize shadow observations as UTF-8 JSONL bytes."""
    if isinstance(observations, (str, bytes, bytearray, Mapping)) or not isinstance(
        observations, Sequence
    ):
        raise ContractViolation(
            "observations must be a non-empty sequence of ShadowObservation records"
        )
    if len(observations) == 0:
        raise ContractViolation(
            "observations must be non-empty (fail-closed on empty sample)"
        )
    validated: List[ShadowObservation] = []
    seen_ids: Set[str] = set()
    lines: List[str] = []
    for item in observations:
        obs = validate_shadow_observation(item)
        if obs.sample_id in seen_ids:
            raise ContractViolation(
                f"duplicate sample_id in shadow observations: {obs.sample_id!r}"
            )
        seen_ids.add(obs.sample_id)
        validated.append(obs)
        lines.append(obs.to_json_line())
    encoded = ("\n".join(lines) + "\n").encode("utf-8")
    return encoded, tuple(validated)


def extract_shadow_observations_from_result(
    result: EngineResult,
    *,
    tree_id: str,
    recorded_at: Optional[str] = None,
) -> Tuple[ShadowObservation, ...]:
    """Extract validated ShadowObservation records from a completed EngineResult."""
    if not isinstance(result, EngineResult):
        raise ContractViolation("result must be an EngineResult instance")
    safe_tree_id = overlay.validate_tree_id(tree_id)
    timestamp = _utc_now_iso() if recorded_at is None else recorded_at

    observations: List[ShadowObservation] = []
    seen_ids: Set[str] = set()
    snapshot = result.search_tree_snapshot
    if isinstance(snapshot, Mapping):
        raw_nodes = snapshot.get("nodes")
        if isinstance(raw_nodes, Sequence) and not isinstance(raw_nodes, (str, bytes)):
            for node in raw_nodes:
                if not isinstance(node, Mapping):
                    continue
                node_id = node.get("node_id")
                if not isinstance(node_id, str) or not node_id.strip():
                    continue
                raw_cands = node.get("candidate_actions")
                emitted_for_node = False
                if isinstance(raw_cands, Sequence) and not isinstance(
                    raw_cands, (str, bytes)
                ):
                    for cand in raw_cands:
                        if not isinstance(cand, Mapping):
                            continue
                        action_id = cand.get("action_id")
                        prob = cand.get("probability")
                        if (
                            isinstance(action_id, str)
                            and action_id.strip()
                            and prob is not None
                        ):
                            sid = f"{safe_tree_id}:{node_id}:{action_id}"
                            if sid in seen_ids:
                                continue
                            seen_ids.add(sid)
                            observations.append(
                                ShadowObservation(
                                    sample_id=sid,
                                    predicted_probability=prob,
                                    tree_id=safe_tree_id,
                                    node_id=node_id,
                                    action_id=action_id,
                                    recorded_at=timestamp,
                                    effective_mode=result.effective_mode,
                                    shadow_only=True,
                                    safety_flags=shadow.FIXED_SHADOW_FLAGS,
                                    stop_reason=result.stop_reason,
                                    viable=result.viable,
                                )
                            )
                            emitted_for_node = True
                if not emitted_for_node:
                    visits = node.get("visits", 0)
                    value_sum = node.get("value_sum", 0.0)
                    if (
                        not isinstance(visits, bool)
                        and isinstance(visits, int)
                        and visits > 0
                        and not isinstance(value_sum, bool)
                        and isinstance(value_sum, (int, float))
                    ):
                        mean_val = float(value_sum) / float(visits)
                        if math.isfinite(mean_val) and 0.0 <= mean_val <= 1.0:
                            sid = f"{safe_tree_id}:{node_id}"
                            if sid not in seen_ids:
                                seen_ids.add(sid)
                                observations.append(
                                    ShadowObservation(
                                        sample_id=sid,
                                        predicted_probability=mean_val,
                                        tree_id=safe_tree_id,
                                        node_id=node_id,
                                        recorded_at=timestamp,
                                        effective_mode=result.effective_mode,
                                        shadow_only=True,
                                        safety_flags=shadow.FIXED_SHADOW_FLAGS,
                                        stop_reason=result.stop_reason,
                                        viable=result.viable,
                                    )
                                )

    if not observations:
        observations.append(
            ShadowObservation(
                sample_id=f"{safe_tree_id}:root",
                predicted_probability=1.0 if result.viable else 0.0,
                tree_id=safe_tree_id,
                node_id="root",
                recorded_at=timestamp,
                effective_mode=result.effective_mode,
                shadow_only=True,
                safety_flags=shadow.FIXED_SHADOW_FLAGS,
                stop_reason=result.stop_reason,
                viable=result.viable,
            )
        )
    return tuple(observations)


@dataclass(frozen=True)
class ShadowObservationPersistenceOutcome:
    """Structured summary returned after persisting shadow observations."""

    attempted: int
    persisted: int
    shadow_obs_persistence_rate: float
    private_dir: Path
    output_path: Path
    shadow_only: bool = True

    def to_dict(self) -> Dict[str, Any]:
        """Convert persistence outcome to a plain JSON-serializable summary."""
        return {
            "attempted": self.attempted,
            "persisted": self.persisted,
            "shadow_obs_persistence_rate": self.shadow_obs_persistence_rate,
            "output_path": str(self.output_path),
            "shadow_only": self.shadow_only,
        }


def _assert_target_within_private_realpath(
    repo_root: Union[str, Path],
    private_dir: Path,
    clean_rel: Path,
) -> Path:
    resolved_target = overlay.resolve_private_file_path(private_dir, clean_rel)

    private_real = os.path.realpath(str(private_dir))
    target_real = os.path.realpath(str(resolved_target))
    try:
        common = os.path.commonpath([private_real, target_real])
    except ValueError as exc:
        raise UnsafePrivatePath(
            "shadow observation target escapes private directory root"
        ) from exc
    if common != private_real or target_real == private_real:
        raise UnsafePrivatePath(
            "shadow observation target realpath escapes private directory root"
        )

    repo_resolved = Path(repo_root).expanduser().resolve(strict=True)
    canonical_in_repo = repo_resolved / overlay.DEFAULT_PRIVATE_DIR_NAME
    if resolved_target == repo_resolved or (
        repo_resolved in resolved_target.parents
        and canonical_in_repo not in resolved_target.parents
    ):
        raise UnsafePrivatePath(
            "shadow observation target resolves inside public repository tree"
        )
    return resolved_target


def _read_existing_jsonl_non_symlink(
    target_path: Path,
    new_sample_ids: Set[str],
) -> Tuple[bytes, os.stat_result]:
    try:
        st = os.lstat(str(target_path))
    except (OSError, ValueError) as exc:
        raise UnsafePrivatePath(
            f"unable to stat existing shadow observation file: {exc}"
        ) from exc
    if stat.S_ISLNK(st.st_mode):
        raise UnsafePrivatePath(
            "existing shadow observation target must not be a symlink"
        )
    if not stat.S_ISREG(st.st_mode):
        raise UnsafePrivatePath(
            "existing shadow observation target must be a regular file"
        )

    open_flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(str(target_path), open_flags)
    except (OSError, ValueError) as exc:
        raise UnsafePrivatePath(
            f"unable to open existing shadow observation file safely: {exc}"
        ) from exc
    fd_owned = True
    try:
        fd_st = os.fstat(fd)
        if not stat.S_ISREG(fd_st.st_mode) or (
            fd_st.st_dev != st.st_dev or fd_st.st_ino != st.st_ino
        ):
            raise UnsafePrivatePath(
                "existing shadow observation file changed during open"
            )
        fd_owned = False
        with os.fdopen(fd, "rb") as fh:
            raw_bytes = fh.read()
    except BaseException:
        if fd_owned:
            try:
                os.close(fd)
            except OSError:
                pass
        raise

    try:
        raw_text = raw_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ContractViolation(
            f"existing shadow observation file is not valid UTF-8: {exc}"
        ) from exc

    for lineno, line in enumerate(raw_text.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ContractViolation(
                f"existing shadow observation file line {lineno} is invalid JSON: {exc}"
            ) from exc
        if not isinstance(row, dict):
            raise ContractViolation(
                f"existing shadow observation file line {lineno} must be a JSON object"
            )
        existing_sid = row.get("sample_id")
        if isinstance(existing_sid, str) and existing_sid in new_sample_ids:
            raise ContractViolation(
                f"duplicate sample_id when appending shadow observations: {existing_sid!r}"
            )

    if raw_bytes and not raw_bytes.endswith(b"\n"):
        raw_bytes += b"\n"
    return raw_bytes, fd_st


def _atomic_replace_existing_private_file(
    private_dir: Path,
    target_path: Path,
    expected_stat: os.stat_result,
    payload: bytes,
) -> Path:
    """Atomically replace an existing verified regular file inside private_dir."""
    parent_dir = target_path.parent
    private_real = os.path.realpath(str(private_dir))
    parent_real = os.path.realpath(str(parent_dir))
    if parent_dir.is_symlink() or (
        parent_real != private_real
        and os.path.commonpath([private_real, parent_real]) != private_real
    ):
        raise UnsafePrivatePath(
            "shadow observation parent directory escapes private root"
        )

    tmp_name = f".{target_path.name}.{os.getpid()}.{os.urandom(6).hex()}.tmp"
    tmp_path = parent_dir / tmp_name
    open_flags = (
        os.O_WRONLY
        | os.O_CREAT
        | os.O_EXCL
        | getattr(os, "O_NOFOLLOW", 0)
    )
    fd = os.open(str(tmp_path), open_flags, 0o600)
    fd_owned = True
    try:
        view = memoryview(payload)
        written = 0
        while written < len(view):
            n = os.write(fd, view[written:])
            if n <= 0:
                raise OSError("short write while persisting shadow observations")
            written += n
        os.fsync(fd)
        os.close(fd)
        fd_owned = False

        current_st = os.lstat(str(target_path))
        if stat.S_ISLNK(current_st.st_mode) or not stat.S_ISREG(current_st.st_mode):
            raise UnsafePrivatePath(
                "shadow observation target changed to non-regular file before replace"
            )
        if (
            current_st.st_dev != expected_stat.st_dev
            or current_st.st_ino != expected_stat.st_ino
        ):
            raise UnsafePrivatePath(
                "shadow observation target inode changed before replace"
            )
        os.replace(str(tmp_path), str(target_path))
        try:
            dir_fd = os.open(str(parent_dir), os.O_RDONLY)
            try:
                os.fsync(dir_fd)
            finally:
                os.close(dir_fd)
        except OSError:
            pass
    except BaseException:
        if fd_owned:
            try:
                os.close(fd)
            except OSError:
                pass
        try:
            if os.path.lexists(str(tmp_path)):
                os.unlink(str(tmp_path))
        except OSError:
            pass
        raise
    return target_path


def persist_shadow_observations(
    repo_root: Union[str, Path],
    observations: Sequence[Union[ShadowObservation, Mapping[str, Any]]],
    *,
    output_rel_path: Union[str, Path] = DEFAULT_SHADOW_OBS_REL_PATH,
    append: bool = False,
    env: Optional[Mapping[str, str]] = None,
    private_dir_env: str = overlay.PRIVATE_DIR_ENV,
    before_open_hook: Optional[Callable[[Path], None]] = None,
    before_write_hook: Optional[Callable[[Path], None]] = None,
    before_replace_hook: Optional[Callable[[Path], None]] = None,
    before_commit_hook: Optional[Callable[[Path], None]] = None,
) -> ShadowObservationPersistenceOutcome:
    """Validate and atomically persist shadow observations strictly inside .private/."""
    new_bytes, validated = serialize_shadow_observations(observations)
    attempted = len(validated)

    private_dir = overlay.require_private_dir(
        repo_root,
        env=env,
        env_var=private_dir_env,
    )
    clean_rel = validate_shadow_obs_rel_path(output_rel_path)
    resolved_target = _assert_target_within_private_realpath(
        repo_root,
        private_dir,
        clean_rel,
    )

    if os.path.lexists(str(resolved_target)):
        if not append:
            raise UnsafePrivatePath(
                f"target private file {clean_rel.as_posix()!r} already exists; refusing to overwrite existing data"
            )
        existing_bytes, existing_st = _read_existing_jsonl_non_symlink(
            resolved_target,
            {obs.sample_id for obs in validated},
        )
        final_bytes = existing_bytes + new_bytes
        output_path = _atomic_replace_existing_private_file(
            private_dir,
            resolved_target,
            existing_st,
            final_bytes,
        )
    else:
        output_path = overlay.atomic_write_private_bytes(
            private_dir,
            clean_rel,
            new_bytes,
            before_open_hook=before_open_hook,
            before_write_hook=before_write_hook,
            before_replace_hook=before_replace_hook,
            before_commit_hook=before_commit_hook,
        )

    persisted = attempted
    rate = compute_shadow_obs_persistence_rate(attempted, persisted)
    return ShadowObservationPersistenceOutcome(
        attempted=attempted,
        persisted=persisted,
        shadow_obs_persistence_rate=rate,
        private_dir=private_dir,
        output_path=output_path,
        shadow_only=True,
    )
