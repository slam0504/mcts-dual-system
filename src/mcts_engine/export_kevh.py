from __future__ import annotations

# DistillBridge export domain, schema validation, KevhRedlineGuard integration, and CLI.

import argparse
import contextlib
import importlib.util
import json
import math
import os
import re
import stat
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import (
    Any,
    Callable,
    Dict,
    FrozenSet,
    Iterator,
    List,
    Mapping,
    Optional,
    Sequence,
    Set,
    TextIO,
    Tuple,
    Union,
)

from mcts_engine import overlay, schema_check
from mcts_engine.errors import ContractViolation, EngineError, UnsafePrivatePath
from mcts_engine.kevh_bridge import KevhRedlineGuard

BRIDGE_SCHEMA_VERSION = "distill-bridge/1"
DEFAULT_SOURCE_REPO = "mcts-dual-system"

ORDERED_L1_NODE_IDS: Tuple[str, ...] = (
    "WF-01",
    "WF-03",
    "WF-08",
    "WF-12",
    "WF-15",
)
L1_NODE_ALLOWLIST: FrozenSet[str] = frozenset(ORDERED_L1_NODE_IDS)

BRIDGE_TOP_LEVEL_FIELDS: FrozenSet[str] = frozenset(
    {
        "schema_version",
        "bridge_metadata",
        "records",
    }
)
BRIDGE_METADATA_FIELDS: FrozenSet[str] = frozenset(
    {
        "exported_at",
        "source_repo",
        "shadow_only",
        "kevh_guard_enforced",
        "record_count",
    }
)
BRIDGE_RECORD_REQUIRED_FIELDS: FrozenSet[str] = frozenset(
    {
        "sample_id",
        "group_id",
        "node_id",
        "task_type",
        "input_prompt",
        "target_action",
        "target_probability",
        "shadow_only",
        "source_trajectory_id",
    }
)

_SENSITIVE_LOCAL_PATH_PATTERNS: Tuple[re.Pattern[str], ...] = (
    re.compile(r"(?i)(?<![A-Za-z0-9_.-])[/]users(?:\\)?[/][^/\s'\"`<>]+"),
    re.compile(r"(?i)(?<![A-Za-z0-9_.-])[/]home(?:\\)?[/][^/\s'\"`<>]+"),
    re.compile(r"(?i)[A-Za-z]:[\\/]+users[\\/]+[^\\/\s'\"`<>]+"),
    re.compile(r"(?i)(?<![A-Za-z0-9_.-])[/]private(?:\\)?[/](?:var|tmp|etc)(?:$|[/\\][^/\s'\"`<>]*)"),
    re.compile(r"(?i)(?<![A-Za-z0-9_.-])[/]tmp(?:$|[/\\][^/\s'\"`<>]*)"),
)

_TOKEN_CONTROL_CHAR_RE = re.compile(r"[\x00-\x1f\x7f]")
_TEXT_DISALLOWED_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _assert_no_local_path_leak(value: str, *, field_name: str) -> None:
    for pattern in _SENSITIVE_LOCAL_PATH_PATTERNS:
        if pattern.search(value) is not None:
            raise ContractViolation(
                f"{field_name} contains a forbidden local path pattern"
            )


def _validate_token_string(value: Any, *, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        raise ContractViolation(
            f"{field_name} must be a non-empty string without surrounding whitespace"
        )
    if _TOKEN_CONTROL_CHAR_RE.search(value) is not None:
        raise ContractViolation(
            f"{field_name} must not contain control characters"
        )
    _assert_no_local_path_leak(value, field_name=field_name)
    return value


def _validate_text_string(value: Any, *, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ContractViolation(f"{field_name} must be a non-empty string")
    if _TEXT_DISALLOWED_CONTROL_RE.search(value) is not None:
        raise ContractViolation(
            f"{field_name} must not contain disallowed control characters"
        )
    _assert_no_local_path_leak(value, field_name=field_name)
    return value


def _validate_l1_node_id(value: Any, *, field_name: str = "node_id") -> str:
    clean = _validate_token_string(value, field_name=field_name)
    if clean not in L1_NODE_ALLOWLIST:
        raise ContractViolation(
            f"{field_name} {clean!r} is outside the L1 allowlist {list(ORDERED_L1_NODE_IDS)}"
        )
    return clean


def _validate_probability(value: Any, *, field_name: str = "target_probability") -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
        raise ContractViolation(
            f"{field_name} must be a finite real number in [0.0, 1.0], got {value!r}"
        )
    prob = float(value)
    if not math.isfinite(prob) or prob < 0.0 or prob > 1.0:
        raise ContractViolation(
            f"{field_name} must be finite and within [0.0, 1.0], got {value!r}"
        )
    return 0.0 if prob == 0.0 else prob


def _validate_shadow_only_true(value: Any, *, field_name: str = "shadow_only") -> bool:
    if not isinstance(value, bool) or value is not True:
        raise ContractViolation(f"{field_name} must be strictly True")
    return True


def _assert_no_nonfinite_numbers(node: Any, path: str = "/", _seen: FrozenSet[int] = frozenset()) -> None:
    if node is None or isinstance(node, (bool, str)):
        return
    if isinstance(node, int):
        return
    if isinstance(node, float):
        if not math.isfinite(node):
            raise ContractViolation(
                f"non-finite numeric value at {path}: {node!r}"
            )
        return
    if isinstance(node, list):
        obj_id = id(node)
        if obj_id in _seen:
            raise ContractViolation(f"cyclic list at {path}")
        next_seen = _seen | {obj_id}
        for idx, item in enumerate(node):
            _assert_no_nonfinite_numbers(item, f"{path.rstrip('/')}/{idx}", next_seen)
        return
    if isinstance(node, Mapping):
        obj_id = id(node)
        if obj_id in _seen:
            raise ContractViolation(f"cyclic mapping at {path}")
        next_seen = _seen | {obj_id}
        for key, val in node.items():
            if not isinstance(key, str):
                raise ContractViolation(f"non-string object key at {path}: {key!r}")
            _assert_no_nonfinite_numbers(val, f"{path.rstrip('/')}/{key}", next_seen)
        return
    raise ContractViolation(
        f"unsupported value type at {path}: {type(node).__name__}"
    )


@dataclass(frozen=True)
class DistillBridgeRecord:
    """Immutable validated DistillBridge record for L1 shadow distillation."""

    sample_id: str
    group_id: str
    node_id: str
    task_type: str
    input_prompt: str
    target_action: str
    target_probability: float
    shadow_only: bool
    source_trajectory_id: str

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "sample_id",
            _validate_token_string(self.sample_id, field_name="sample_id"),
        )
        object.__setattr__(
            self,
            "group_id",
            _validate_token_string(self.group_id, field_name="group_id"),
        )
        object.__setattr__(
            self,
            "node_id",
            _validate_l1_node_id(self.node_id, field_name="node_id"),
        )
        object.__setattr__(
            self,
            "task_type",
            _validate_token_string(self.task_type, field_name="task_type"),
        )
        object.__setattr__(
            self,
            "input_prompt",
            _validate_text_string(self.input_prompt, field_name="input_prompt"),
        )
        object.__setattr__(
            self,
            "target_action",
            _validate_text_string(self.target_action, field_name="target_action"),
        )
        object.__setattr__(
            self,
            "target_probability",
            _validate_probability(self.target_probability, field_name="target_probability"),
        )
        object.__setattr__(
            self,
            "shadow_only",
            _validate_shadow_only_true(self.shadow_only, field_name="shadow_only"),
        )
        object.__setattr__(
            self,
            "source_trajectory_id",
            _validate_token_string(
                self.source_trajectory_id,
                field_name="source_trajectory_id",
            ),
        )

    def to_dict(self) -> Dict[str, Any]:
        """Serialize record into a JSON-compatible dictionary."""
        return {
            "sample_id": self.sample_id,
            "group_id": self.group_id,
            "node_id": self.node_id,
            "task_type": self.task_type,
            "input_prompt": self.input_prompt,
            "target_action": self.target_action,
            "target_probability": self.target_probability,
            "shadow_only": True,
            "source_trajectory_id": self.source_trajectory_id,
        }


@dataclass(frozen=True)
class DistillBridgeMetadata:
    """Immutable metadata block for a DistillBridge export bundle."""

    exported_at: str
    source_repo: str
    shadow_only: bool
    kevh_guard_enforced: bool
    record_count: int

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "exported_at",
            _validate_token_string(self.exported_at, field_name="exported_at"),
        )
        object.__setattr__(
            self,
            "source_repo",
            _validate_token_string(self.source_repo, field_name="source_repo"),
        )
        object.__setattr__(
            self,
            "shadow_only",
            _validate_shadow_only_true(self.shadow_only, field_name="bridge_metadata.shadow_only"),
        )
        if not isinstance(self.kevh_guard_enforced, bool):
            raise ContractViolation(
                f"kevh_guard_enforced must be a bool, got {self.kevh_guard_enforced!r}"
            )
        if isinstance(self.record_count, bool) or not isinstance(self.record_count, int):
            raise ContractViolation(
                f"record_count must be an integer, got {self.record_count!r}"
            )
        if self.record_count < 1:
            raise ContractViolation(
                f"record_count must be >= 1, got {self.record_count!r}"
            )

    def to_dict(self) -> Dict[str, Any]:
        """Serialize metadata into a JSON-compatible dictionary."""
        return {
            "exported_at": self.exported_at,
            "source_repo": self.source_repo,
            "shadow_only": True,
            "kevh_guard_enforced": self.kevh_guard_enforced,
            "record_count": self.record_count,
        }


@dataclass(frozen=True)
class DistillBridgeBundle:
    """Immutable validated DistillBridge bundle ready for schema validation and export."""

    schema_version: str
    bridge_metadata: DistillBridgeMetadata
    records: Tuple[DistillBridgeRecord, ...]

    def __post_init__(self) -> None:
        if self.schema_version != BRIDGE_SCHEMA_VERSION:
            raise ContractViolation(
                f"schema_version must be {BRIDGE_SCHEMA_VERSION!r}, got {self.schema_version!r}"
            )
        if not isinstance(self.bridge_metadata, DistillBridgeMetadata):
            raise ContractViolation(
                "bridge_metadata must be a DistillBridgeMetadata instance"
            )
        if isinstance(self.records, (str, bytes, bytearray)) or not isinstance(
            self.records, Sequence
        ):
            raise ContractViolation("records must be a non-empty sequence of DistillBridgeRecord")
        if len(self.records) == 0:
            raise ContractViolation("records must not be empty (fail-closed on empty sample)")
        normalized_records: List[DistillBridgeRecord] = []
        seen_ids: Set[str] = set()
        for idx, rec in enumerate(self.records):
            if not isinstance(rec, DistillBridgeRecord):
                raise ContractViolation(
                    f"records[{idx}] must be a DistillBridgeRecord instance"
                )
            if rec.sample_id in seen_ids:
                raise ContractViolation(
                    f"duplicate sample_id in DistillBridgeBundle: {rec.sample_id!r}"
                )
            seen_ids.add(rec.sample_id)
            normalized_records.append(rec)
        object.__setattr__(self, "records", tuple(normalized_records))
        if self.bridge_metadata.record_count != len(self.records):
            raise ContractViolation(
                f"bridge_metadata.record_count ({self.bridge_metadata.record_count}) "
                f"does not match records length ({len(self.records)})"
            )

    def to_dict(self) -> Dict[str, Any]:
        """Serialize bundle into the canonical JSON payload matching distill_bridge.schema.json."""
        return {
            "schema_version": self.schema_version,
            "bridge_metadata": self.bridge_metadata.to_dict(),
            "records": [rec.to_dict() for rec in self.records],
        }


@dataclass(frozen=True)
class BridgeValidationResult:
    """Structured result of validating a DistillBridge payload against schema and domain rules."""

    valid: bool
    errors: Tuple[str, ...]
    record_count: int
    schema_passed_count: int
    schema_version: str
    distill_bridge_schema_pass_rate: float


@dataclass(frozen=True)
class BridgeExportOutcome:
    """Immutable summary of a completed DistillBridge export."""

    ok: bool
    output_path: str
    record_count: int
    schema_passed_count: int
    distill_bridge_schema_pass_rate: float
    schema_version: str
    kevh_guard_enforced: bool
    shadow_only: bool
    bundle: DistillBridgeBundle

    def to_summary_dict(self) -> Dict[str, Any]:
        """Return CLI-friendly JSON summary dictionary."""
        return {
            "ok": self.ok,
            "output_path": self.output_path,
            "record_count": self.record_count,
            "schema_passed_count": self.schema_passed_count,
            "distill_bridge_schema_pass_rate": self.distill_bridge_schema_pass_rate,
            "schema_version": self.schema_version,
            "kevh_guard_enforced": self.kevh_guard_enforced,
            "shadow_only": self.shadow_only,
        }


def compute_distill_bridge_schema_pass_rate(total: int, passed: int) -> float:
    """Compute DistillBridge schema pass rate fail-closed (no fake 100% on empty sample)."""
    if isinstance(total, bool) or not isinstance(total, int):
        raise ContractViolation(f"total must be an integer, got {total!r}")
    if isinstance(passed, bool) or not isinstance(passed, int):
        raise ContractViolation(f"passed must be an integer, got {passed!r}")
    if total <= 0:
        raise ContractViolation(
            "total records must be > 0 (fail-closed on empty sample)"
        )
    if passed < 0 or passed > total:
        raise ContractViolation(
            f"inconsistent schema pass counts: passed={passed}, total={total}"
        )
    return float(passed / total)


def _coerce_record_from_raw(raw: Any, index: int) -> DistillBridgeRecord:
    if isinstance(raw, DistillBridgeRecord):
        return raw
    if not isinstance(raw, Mapping):
        raise ContractViolation(
            f"records[{index}] must be a mapping or DistillBridgeRecord"
        )
    raw_keys = set(raw.keys())
    missing = sorted(BRIDGE_RECORD_REQUIRED_FIELDS - raw_keys)
    if missing:
        raise ContractViolation(
            f"records[{index}] missing required field(s): {', '.join(missing)}"
        )
    extra = sorted(raw_keys - BRIDGE_RECORD_REQUIRED_FIELDS)
    if extra:
        raise ContractViolation(
            f"records[{index}] contains unknown extra field(s): {', '.join(extra)}"
        )
    return DistillBridgeRecord(
        sample_id=raw["sample_id"],
        group_id=raw["group_id"],
        node_id=raw["node_id"],
        task_type=raw["task_type"],
        input_prompt=raw["input_prompt"],
        target_action=raw["target_action"],
        target_probability=raw["target_probability"],
        shadow_only=raw["shadow_only"],
        source_trajectory_id=raw["source_trajectory_id"],
    )


def build_distill_bridge_bundle(
    raw_records: Sequence[Union[DistillBridgeRecord, Mapping[str, Any]]],
    *,
    exported_at: Optional[str] = None,
    source_repo: str = DEFAULT_SOURCE_REPO,
    shadow_only: bool = True,
    kevh_guard_enforced: bool = False,
) -> DistillBridgeBundle:
    """Build a validated DistillBridgeBundle from raw records, failing closed on any violation."""
    _validate_shadow_only_true(shadow_only, field_name="shadow_only")
    if not isinstance(kevh_guard_enforced, bool):
        raise ContractViolation(
            f"kevh_guard_enforced must be a bool, got {kevh_guard_enforced!r}"
        )
    if isinstance(raw_records, (str, bytes, bytearray, Mapping)) or not isinstance(
        raw_records, Sequence
    ):
        raise ContractViolation(
            "raw_records must be a non-empty sequence of bridge record mappings"
        )
    if len(raw_records) == 0:
        raise ContractViolation(
            "raw_records must not be empty (fail-closed on empty sample)"
        )

    validated_records: List[DistillBridgeRecord] = []
    seen_sample_ids: Set[str] = set()
    for idx, item in enumerate(raw_records):
        rec = _coerce_record_from_raw(item, idx)
        if rec.sample_id in seen_sample_ids:
            raise ContractViolation(
                f"duplicate sample_id at records[{idx}]: {rec.sample_id!r}"
            )
        seen_sample_ids.add(rec.sample_id)
        validated_records.append(rec)

    resolved_exported_at = _utc_now_iso() if exported_at is None else exported_at
    metadata = DistillBridgeMetadata(
        exported_at=resolved_exported_at,
        source_repo=source_repo,
        shadow_only=True,
        kevh_guard_enforced=kevh_guard_enforced,
        record_count=len(validated_records),
    )
    return DistillBridgeBundle(
        schema_version=BRIDGE_SCHEMA_VERSION,
        bridge_metadata=metadata,
        records=tuple(validated_records),
    )


def _to_plain_json_dict(value: Mapping[str, Any]) -> Dict[str, Any]:
    if isinstance(value, dict):
        return value
    return dict(value)


def validate_bridge_payload(
    payload: Any,
    schema: Mapping[str, Any],
    *,
    raise_on_error: bool = True,
) -> BridgeValidationResult:
    """Strictly validate a DistillBridge payload against JSON Schema and domain invariants."""
    if not isinstance(schema, Mapping):
        raise ContractViolation("schema must be a JSON object mapping")
    schema_dict = _to_plain_json_dict(schema)
    schema_issues = schema_check.check_schema_definition(schema_dict)
    if schema_issues:
        raise ContractViolation("; ".join(schema_issues))

    if not isinstance(payload, Mapping):
        msg = f"DistillBridge payload must be a JSON object, got {type(payload).__name__}"
        if raise_on_error:
            raise ContractViolation(msg)
        return BridgeValidationResult(
            valid=False,
            errors=(msg,),
            record_count=0,
            schema_passed_count=0,
            schema_version="",
            distill_bridge_schema_pass_rate=0.0,
        )

    payload_dict = _to_plain_json_dict(payload)
    errors: List[str] = []

    try:
        _assert_no_nonfinite_numbers(payload_dict)
    except ContractViolation as exc:
        if raise_on_error:
            raise
        errors.append(str(exc))
        return BridgeValidationResult(
            valid=False,
            errors=tuple(errors),
            record_count=0,
            schema_passed_count=0,
            schema_version=str(payload_dict.get("schema_version", "")),
            distill_bridge_schema_pass_rate=0.0,
        )

    schema_errors = schema_check.validate_against_schema(
        payload_dict,
        schema_dict,
        include_semantics=False,
    )
    for err in schema_errors:
        errors.append(f"{err.path or '/'} ({err.keyword}): {err.message}")

    raw_records = payload_dict.get("records")
    record_count = len(raw_records) if isinstance(raw_records, list) else 0

    raw_meta = payload_dict.get("bridge_metadata")
    if isinstance(raw_meta, Mapping):
        for meta_field in ("exported_at", "source_repo"):
            if meta_field in raw_meta:
                try:
                    _validate_token_string(
                        raw_meta[meta_field],
                        field_name=f"bridge_metadata.{meta_field}",
                    )
                except ContractViolation as exc:
                    errors.append(str(exc))
        if "record_count" in raw_meta:
            rc = raw_meta["record_count"]
            if not isinstance(rc, bool) and isinstance(rc, int) and isinstance(raw_records, list):
                if rc != len(raw_records):
                    errors.append(
                        f"bridge_metadata.record_count ({rc}) does not match len(records) ({len(raw_records)})"
                    )

    passed_records = 0
    if isinstance(raw_records, list):
        seen_ids: Set[str] = set()
        for idx, item in enumerate(raw_records):
            record_ok = True
            if not isinstance(item, Mapping):
                errors.append(f"/records/{idx}: record must be a JSON object")
                continue
            try:
                rec = _coerce_record_from_raw(item, idx)
                if rec.sample_id in seen_ids:
                    raise ContractViolation(
                        f"duplicate sample_id at /records/{idx}: {rec.sample_id!r}"
                    )
                seen_ids.add(rec.sample_id)
            except ContractViolation as exc:
                record_ok = False
                errors.append(str(exc))
            if record_ok:
                passed_records += 1

    schema_version = payload_dict.get("schema_version")
    version_str = schema_version if isinstance(schema_version, str) else ""

    if errors:
        if raise_on_error:
            raise ContractViolation("; ".join(errors))
        pass_rate = (
            compute_distill_bridge_schema_pass_rate(record_count, passed_records)
            if record_count > 0
            else 0.0
        )
        return BridgeValidationResult(
            valid=False,
            errors=tuple(errors),
            record_count=record_count,
            schema_passed_count=passed_records,
            schema_version=version_str,
            distill_bridge_schema_pass_rate=pass_rate,
        )

    pass_rate = compute_distill_bridge_schema_pass_rate(record_count, passed_records)
    return BridgeValidationResult(
        valid=True,
        errors=(),
        record_count=record_count,
        schema_passed_count=passed_records,
        schema_version=version_str,
        distill_bridge_schema_pass_rate=pass_rate,
    )


# ---------------------------------------------------------------------------
# Use Case / I/O & CLI layer
# ---------------------------------------------------------------------------


def _reject_nonfinite(literal: str) -> Any:
    raise ValueError(f"non-finite JSON constant is not allowed: {literal}")


def _parse_strict_json(raw_text: str, *, source_label: str) -> Any:
    if not isinstance(raw_text, str):
        raise ContractViolation(f"{source_label} must be a JSON string")
    duplicates: List[str] = []

    def _no_duplicate_pairs(pairs: List[Tuple[str, Any]]) -> Dict[str, Any]:
        seen: Set[str] = set()
        out: Dict[str, Any] = {}
        for key, val in pairs:
            if key in seen:
                duplicates.append(key)
            else:
                seen.add(key)
            out[key] = val
        return out

    try:
        parsed = json.loads(
            raw_text,
            object_pairs_hook=_no_duplicate_pairs,
            parse_constant=_reject_nonfinite,
        )
    except (json.JSONDecodeError, ValueError, ArithmeticError, RecursionError) as exc:
        raise ContractViolation(f"invalid JSON in {source_label}: {exc}") from exc

    if duplicates:
        raise ContractViolation(
            f"duplicate JSON object key(s) in {source_label}: {', '.join(sorted(set(duplicates)))}"
        )
    return parsed


def _read_regular_non_symlink_text(path: Union[str, Path], *, label: str) -> Tuple[Path, str]:
    if not isinstance(path, (str, Path)):
        raise ContractViolation(f"{label} must be a str or Path")
    if isinstance(path, str) and not path.strip():
        raise ContractViolation(f"{label} must not be empty")
    candidate = Path(path)
    try:
        st = os.lstat(str(candidate))
    except OSError as exc:
        raise ContractViolation(f"unable to access {label}: {exc}") from exc
    if stat.S_ISLNK(st.st_mode):
        raise ContractViolation(f"symlink is forbidden for {label}: {candidate}")
    if not stat.S_ISREG(st.st_mode):
        raise ContractViolation(f"{label} must be a regular file: {candidate}")

    open_flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(str(candidate), open_flags)
    except OSError as exc:
        raise ContractViolation(f"unable to open {label}: {exc}") from exc

    chunks: List[bytes] = []
    try:
        fd_st = os.fstat(fd)
        if not stat.S_ISREG(fd_st.st_mode):
            raise ContractViolation(f"{label} must be a regular file: {candidate}")
        while True:
            chunk = os.read(fd, 65536)
            if not chunk:
                break
            chunks.append(chunk)
    except OSError as exc:
        raise ContractViolation(f"unable to read {label}: {exc}") from exc
    finally:
        os.close(fd)

    try:
        return candidate, b"".join(chunks).decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ContractViolation(f"invalid UTF-8 in {label}: {exc}") from exc


def load_distill_bridge_schema(
    schema_path: Optional[Union[str, Path]] = None,
) -> Dict[str, Any]:
    """Load and validate distill_bridge.schema.json from packaged resources or an explicit path."""
    if schema_path is None:
        return schema_check.load_schema("distill_bridge", schema_dir=None)
    _, raw_text = _read_regular_non_symlink_text(Path(schema_path), label="bridge_schema")
    parsed = _parse_strict_json(raw_text, source_label="bridge_schema")
    if not isinstance(parsed, dict):
        raise ContractViolation("bridge_schema root must be a JSON object")
    issues = schema_check.check_schema_definition(parsed)
    if issues:
        raise ContractViolation("; ".join(issues))
    return parsed


def load_bridge_records(input_path: Union[str, Path]) -> List[Dict[str, Any]]:
    """Load DistillBridge input records from a non-symlink JSON or JSONL file."""
    candidate, raw_text = _read_regular_non_symlink_text(input_path, label="input_path")
    if not raw_text.strip():
        raise ContractViolation("input_path is empty (fail-closed on empty sample)")

    if candidate.suffix.lower() == ".jsonl":
        records: List[Dict[str, Any]] = []
        for line_no, raw_line in enumerate(raw_text.splitlines(), start=1):
            stripped = raw_line.strip()
            if not stripped:
                continue
            item = _parse_strict_json(
                stripped,
                source_label=f"input_path:{line_no}",
            )
            if not isinstance(item, dict):
                raise ContractViolation(
                    f"input_path line {line_no} must be a JSON object"
                )
            records.append(item)
        if not records:
            raise ContractViolation(
                "input_path contains no records (fail-closed on empty sample)"
            )
        return records

    parsed = _parse_strict_json(raw_text, source_label="input_path")
    if isinstance(parsed, list):
        if not parsed:
            raise ContractViolation("input_path list is empty (fail-closed on empty sample)")
        for idx, item in enumerate(parsed):
            if not isinstance(item, dict):
                raise ContractViolation(f"input_path[{idx}] must be a JSON object")
        return parsed

    if isinstance(parsed, dict):
        extra_top = sorted(set(parsed.keys()) - BRIDGE_TOP_LEVEL_FIELDS)
        if extra_top:
            raise ContractViolation(
                f"input_path contains unknown top-level field(s): {', '.join(extra_top)}"
            )
        if "schema_version" in parsed and parsed["schema_version"] != BRIDGE_SCHEMA_VERSION:
            raise ContractViolation(
                f"input_path schema_version must be {BRIDGE_SCHEMA_VERSION!r}, "
                f"got {parsed['schema_version']!r}"
            )
        if "bridge_metadata" in parsed:
            meta = parsed["bridge_metadata"]
            if not isinstance(meta, dict):
                raise ContractViolation("input_path bridge_metadata must be a JSON object")
            if "shadow_only" in meta:
                _validate_shadow_only_true(
                    meta["shadow_only"],
                    field_name="input_path.bridge_metadata.shadow_only",
                )
        raw_records = parsed.get("records")
        if not isinstance(raw_records, list) or not raw_records:
            raise ContractViolation(
                "input_path object must contain a non-empty 'records' array"
            )
        for idx, item in enumerate(raw_records):
            if not isinstance(item, dict):
                raise ContractViolation(
                    f"input_path.records[{idx}] must be a JSON object"
                )
        return raw_records

    raise ContractViolation("input_path JSON root must be an array or bundle object")


_FORBIDDEN_PUBLIC_TOP_LEVEL_DIRS: FrozenSet[str] = frozenset(
    {
        "public",
        "public_sample",
        "src",
        "docs",
        "tests",
        "schemas",
        "scripts",
        "features",
        "config",
        "fixtures",
    }
)


def _is_forbidden_tmp_posix(posix_path: str) -> bool:
    lowered = posix_path.rstrip("/") or "/"
    tmp_root = "/" + "tmp"
    private_tmp_root = "/" + "private/" + "tmp"
    return (
        lowered == tmp_root
        or lowered.startswith(tmp_root + "/")
        or lowered == private_tmp_root
        or lowered.startswith(private_tmp_root + "/")
    )


def _resolve_private_bridge_target(
    output_path: Union[str, Path],
    *,
    repo_root: Optional[Union[str, Path]] = None,
    env: Optional[Mapping[str, str]] = None,
    private_dir_env: str = overlay.PRIVATE_DIR_ENV,
) -> Tuple[Path, Path, Path]:
    """Resolve and verify output_path strictly inside the active Local Overlay private directory."""
    if not isinstance(output_path, (str, Path)):
        raise ContractViolation("output_path must be a str or Path")
    raw_str = output_path.as_posix() if isinstance(output_path, Path) else output_path
    if not raw_str or not raw_str.strip() or raw_str != raw_str.strip():
        raise ContractViolation("output_path must not be empty or whitespace-padded")
    if "\x00" in raw_str or "\n" in raw_str or "\r" in raw_str:
        raise ContractViolation("control characters are forbidden in output_path")
    if raw_str.startswith("~"):
        raise UnsafePrivatePath(
            f"home-relative output_path is forbidden: {output_path!r}"
        )

    candidate = Path(output_path)
    if candidate.name in ("", ".", ".."):
        raise ContractViolation(f"output_path must name a target file: {output_path!r}")
    if candidate.name.endswith(".tmp"):
        raise ContractViolation(
            f"temporary suffix '.tmp' is forbidden for output_path: {output_path!r}"
        )

    lexical_abs = Path(os.path.abspath(str(candidate)))
    for check_posix in (candidate.as_posix(), lexical_abs.as_posix()):
        if _is_forbidden_tmp_posix(check_posix):
            raise ContractViolation(
                f"writing DistillBridge output inside temporary root is forbidden: {output_path!r}"
            )

    effective_repo_root = Path.cwd() if repo_root is None else Path(repo_root)
    private_root = overlay.require_private_dir(
        effective_repo_root,
        env=env,
        env_var=private_dir_env,
    )
    if _is_forbidden_tmp_posix(private_root.as_posix()):
        raise UnsafePrivatePath(
            f"private directory inside temporary root is forbidden: {private_root}"
        )
    repo_resolved = effective_repo_root.expanduser().resolve(strict=True)
    canonical_in_repo = repo_resolved / overlay.DEFAULT_PRIVATE_DIR_NAME

    if candidate.is_absolute():
        probe_chain = [candidate, *candidate.parents]
        for node in probe_chain:
            if str(node) in ("", ".", "/"):
                continue
            if os.path.lexists(str(node)):
                st = os.lstat(str(node))
                if stat.S_ISLNK(st.st_mode):
                    raise UnsafePrivatePath(
                        f"symlink is forbidden in output_path: {node}"
                    )
        if os.path.lexists(str(candidate)):
            st = os.lstat(str(candidate))
            if stat.S_ISLNK(st.st_mode):
                raise UnsafePrivatePath(
                    f"output_path target must not be a symlink: {candidate}"
                )
            if not stat.S_ISREG(st.st_mode):
                raise UnsafePrivatePath(
                    f"output_path target is not a regular file: {candidate}"
                )
        resolved_parent = candidate.parent.resolve(strict=False)
        resolved_candidate = resolved_parent / candidate.name
        if _is_forbidden_tmp_posix(resolved_candidate.as_posix()):
            raise ContractViolation(
                f"resolved output_path escapes into temporary root: {resolved_candidate}"
            )
        if (
            resolved_candidate == private_root
            or private_root not in resolved_candidate.parents
        ):
            raise UnsafePrivatePath(
                f"output_path must reside strictly inside private directory: {output_path!r}"
            )
        rel_candidate = resolved_candidate.relative_to(private_root)
        clean_rel = overlay.validate_relative_private_path(rel_candidate)
    else:
        clean_rel = overlay.validate_relative_private_path(candidate)
        top_segment = clean_rel.parts[0]
        if (
            top_segment in _FORBIDDEN_PUBLIC_TOP_LEVEL_DIRS
            or os.path.lexists(str(repo_resolved / top_segment))
            or os.path.lexists(str(repo_resolved / clean_rel))
        ):
            raise UnsafePrivatePath(
                f"relative output_path targets public repository path: {output_path!r}"
            )

    resolved_target = overlay.resolve_private_file_path(private_root, clean_rel)
    if _is_forbidden_tmp_posix(resolved_target.as_posix()):
        raise ContractViolation(
            f"resolved output_path escapes into temporary root: {resolved_target}"
        )
    private_real = Path(os.path.realpath(str(private_root)))
    target_real = Path(os.path.realpath(str(resolved_target)))
    if target_real == private_real or private_real not in target_real.parents:
        raise UnsafePrivatePath(
            "resolved output_path realpath escapes private directory root"
        )
    if resolved_target == repo_resolved or (
        repo_resolved in resolved_target.parents
        and canonical_in_repo not in resolved_target.parents
    ):
        raise UnsafePrivatePath(
            "target DistillBridge file resolves inside public repository tree"
        )
    if os.path.lexists(str(resolved_target)):
        raise UnsafePrivatePath(
            f"target DistillBridge file already exists: {clean_rel.as_posix()!r}"
        )
    return private_root, clean_rel, resolved_target


def validate_bridge_output_path(
    output_path: Union[str, Path],
    *,
    repo_root: Optional[Union[str, Path]] = None,
    env: Optional[Mapping[str, str]] = None,
    private_dir_env: str = overlay.PRIVATE_DIR_ENV,
) -> Path:
    """Validate output_path strictly inside the Local Overlay private directory."""
    _, _, resolved_target = _resolve_private_bridge_target(
        output_path,
        repo_root=repo_root,
        env=env,
        private_dir_env=private_dir_env,
    )
    return resolved_target


@contextlib.contextmanager
def _temporary_kevh_src_path(kevh_root: Optional[Union[str, Path]]) -> Iterator[None]:
    if kevh_root is None:
        yield
        return
    if "kevh" in sys.modules or importlib.util.find_spec("kevh") is not None:
        yield
        return
    try:
        resolved_root = Path(kevh_root).expanduser().resolve(strict=True)
    except OSError:
        yield
        return
    candidate_src = resolved_root / "src"
    if not (candidate_src / "kevh" / "redline.py").is_file():
        yield
        return
    src_str = str(candidate_src)
    inserted = False
    if src_str not in sys.path:
        sys.path.insert(0, src_str)
        inserted = True
        importlib.invalidate_caches()
    try:
        yield
    finally:
        if inserted and src_str in sys.path:
            sys.path.remove(src_str)
            importlib.invalidate_caches()


def enforce_kevh_redline(
    bundle: DistillBridgeBundle,
    *,
    require_kevh: bool = False,
    kevh_root: Optional[Union[str, Path]] = None,
    registry_path: Optional[Union[str, Path]] = None,
) -> bool:
    """Run KevhRedlineGuard across all unique node_ids in bundle, failing closed when required."""
    if not isinstance(require_kevh, bool):
        raise ContractViolation(
            f"require_kevh must be a bool, got {type(require_kevh).__name__}"
        )
    if not require_kevh and kevh_root is None and registry_path is None:
        return False

    unique_nodes = sorted({rec.node_id for rec in bundle.records})
    with _temporary_kevh_src_path(kevh_root):
        guard = KevhRedlineGuard(
            repo_root=kevh_root,
            allow_unavailable=not require_kevh,
            registry_path=registry_path,
        )
        enforced_flags: List[bool] = []
        for node_id in unique_nodes:
            result = guard.check_node(node_id)
            if require_kevh and (not result.kevh_available or not result.enforced):
                raise ContractViolation(
                    f"kevh redline enforcement unavailable for node {node_id!r}"
                )
            enforced_flags.append(result.enforced)
    return bool(enforced_flags) and all(enforced_flags)


def atomic_write_bridge_json(
    output_path: Union[str, Path],
    payload: Mapping[str, Any],
    *,
    repo_root: Optional[Union[str, Path]] = None,
    env: Optional[Mapping[str, str]] = None,
    private_dir_env: str = overlay.PRIVATE_DIR_ENV,
    before_open_hook: Optional[Callable[[Path], None]] = None,
    before_write_hook: Optional[Callable[[Path], None]] = None,
    before_replace_hook: Optional[Callable[[Path], None]] = None,
    before_commit_hook: Optional[Callable[[Path], None]] = None,
) -> Path:
    """Atomically write validated DistillBridge JSON inside the Local Overlay private directory."""
    private_root, clean_rel, _ = _resolve_private_bridge_target(
        output_path,
        repo_root=repo_root,
        env=env,
        private_dir_env=private_dir_env,
    )
    serialized = (
        json.dumps(
            _to_plain_json_dict(payload),
            ensure_ascii=False,
            indent=2,
            sort_keys=False,
            allow_nan=False,
        )
        + "\n"
    ).encode("utf-8")
    return overlay.atomic_write_private_bytes(
        private_root,
        clean_rel,
        serialized,
        before_open_hook=before_open_hook,
        before_write_hook=before_write_hook,
        before_replace_hook=before_replace_hook,
        before_commit_hook=before_commit_hook,
    )


def export_kevh_bridge(
    input_path: Union[str, Path],
    output_path: Union[str, Path],
    *,
    repo_root: Optional[Union[str, Path]] = None,
    env: Optional[Mapping[str, str]] = None,
    private_dir_env: str = overlay.PRIVATE_DIR_ENV,
    schema_path: Optional[Union[str, Path]] = None,
    exported_at: Optional[str] = None,
    source_repo: str = DEFAULT_SOURCE_REPO,
    require_kevh: bool = False,
    kevh_root: Optional[Union[str, Path]] = None,
    registry_path: Optional[Union[str, Path]] = None,
    before_open_hook: Optional[Callable[[Path], None]] = None,
    before_write_hook: Optional[Callable[[Path], None]] = None,
    before_replace_hook: Optional[Callable[[Path], None]] = None,
    before_commit_hook: Optional[Callable[[Path], None]] = None,
) -> BridgeExportOutcome:
    """End-to-end Use Case: enforce private overlay, redline & schema, and write output atomically."""
    _resolve_private_bridge_target(
        output_path,
        repo_root=repo_root,
        env=env,
        private_dir_env=private_dir_env,
    )
    schema = load_distill_bridge_schema(schema_path)
    raw_records = load_bridge_records(input_path)

    preliminary = build_distill_bridge_bundle(
        raw_records,
        exported_at=exported_at,
        source_repo=source_repo,
        shadow_only=True,
        kevh_guard_enforced=False,
    )
    kevh_enforced = enforce_kevh_redline(
        preliminary,
        require_kevh=require_kevh,
        kevh_root=kevh_root,
        registry_path=registry_path,
    )
    bundle = build_distill_bridge_bundle(
        preliminary.records,
        exported_at=preliminary.bridge_metadata.exported_at,
        source_repo=preliminary.bridge_metadata.source_repo,
        shadow_only=True,
        kevh_guard_enforced=kevh_enforced,
    )

    payload = bundle.to_dict()
    validation = validate_bridge_payload(payload, schema, raise_on_error=True)
    if validation.distill_bridge_schema_pass_rate != 1.0:
        raise ContractViolation(
            f"unexpected schema pass rate {validation.distill_bridge_schema_pass_rate!r}"
        )

    written_path = atomic_write_bridge_json(
        output_path,
        payload,
        repo_root=repo_root,
        env=env,
        private_dir_env=private_dir_env,
        before_open_hook=before_open_hook,
        before_write_hook=before_write_hook,
        before_replace_hook=before_replace_hook,
        before_commit_hook=before_commit_hook,
    )
    return BridgeExportOutcome(
        ok=True,
        output_path=str(written_path),
        record_count=validation.record_count,
        schema_passed_count=validation.schema_passed_count,
        distill_bridge_schema_pass_rate=validation.distill_bridge_schema_pass_rate,
        schema_version=validation.schema_version,
        kevh_guard_enforced=kevh_enforced,
        shadow_only=True,
        bundle=bundle,
    )


def build_parser() -> argparse.ArgumentParser:
    """Build argument parser for python3 -m mcts_engine.export_kevh."""
    parser = argparse.ArgumentParser(
        prog="python3 -m mcts_engine.export_kevh",
        description="Export validated DistillBridge JSON for kev-harness System 1 distillation.",
        allow_abbrev=False,
    )
    parser.add_argument(
        "--input",
        required=True,
        help="Input JSON or JSONL file containing DistillBridge records.",
    )
    parser.add_argument(
        "--output",
        required=True,
        help="Destination JSON path inside the Local Overlay private directory (relative to .private/ or absolute inside it).",
    )
    parser.add_argument(
        "--repo-root",
        default=".",
        help="Repository root used to resolve the Local Overlay private directory.",
    )
    parser.add_argument(
        "--schema",
        default=None,
        help="Optional override path to distill_bridge.schema.json.",
    )
    parser.add_argument(
        "--source-repo",
        default=DEFAULT_SOURCE_REPO,
        help="Source repository identifier recorded in bridge_metadata.",
    )
    parser.add_argument(
        "--exported-at",
        default=None,
        help="Optional ISO-8601 UTC timestamp override for bridge_metadata.exported_at.",
    )
    parser.add_argument(
        "--require-kevh",
        action="store_true",
        help="Enforce KevhRedlineGuard with allow_unavailable=False (fail-closed if unavailable).",
    )
    parser.add_argument(
        "--kevh-root",
        default=None,
        help="Path to kev-harness repository root used by KevhRedlineGuard.",
    )
    return parser


def main(
    argv: Optional[Sequence[str]] = None,
    *,
    stdout: Optional[TextIO] = None,
    stderr: Optional[TextIO] = None,
    env: Optional[Mapping[str, str]] = None,
) -> int:
    """CLI entrypoint returning 0 on success, 1 on fail-closed contract/runtime error, 2 on usage error."""
    out_stream = sys.stdout if stdout is None else stdout
    err_stream = sys.stderr if stderr is None else stderr

    parser = build_parser()
    try:
        with contextlib.redirect_stdout(out_stream), contextlib.redirect_stderr(err_stream):
            args = parser.parse_args(list(argv) if argv is not None else None)
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else 2
        return code

    try:
        outcome = export_kevh_bridge(
            args.input,
            args.output,
            repo_root=args.repo_root,
            env=env,
            schema_path=args.schema,
            exported_at=args.exported_at,
            source_repo=args.source_repo,
            require_kevh=bool(args.require_kevh),
            kevh_root=args.kevh_root,
        )
        out_stream.write(
            json.dumps(
                outcome.to_summary_dict(),
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
                allow_nan=False,
            )
            + "\n"
        )
        return 0
    except (EngineError, OSError, ValueError, RuntimeError) as exc:
        err_stream.write(f"Error ({type(exc).__name__}): {exc}\n")
        return 1
    except Exception as exc:
        err_stream.write(f"Error ({type(exc).__name__}): {exc}\n")
        return 1


if __name__ == "__main__":
    sys.exit(main())
