from __future__ import annotations

import hashlib
import json
import math
import os
import re
import stat
from dataclasses import dataclass
from decimal import Decimal, localcontext
from pathlib import Path
from typing import Any, Dict, FrozenSet, List, Mapping, Optional, Sequence, Set, Tuple, Union

from mcts_engine import overlay, schema_check
from mcts_engine.errors import ContractViolation, EngineError, UnsafePrivatePath

RECORD_LEVEL_ID_ONLY = "id_only"
RECORD_LEVEL_SEARCH_TREE = "search_tree_linked"
ID_ONLY_USAGE_NOTICE = (
    "id_only records contain node/action identifiers without text state snapshots; "
    "link state context before text-level fine-tuning."
)
VALID_EXPORT_KINDS = frozenset({"expert", "dpo", "both"})
DEFAULT_VAL_RATIO = 0.2
SPLIT_HASH_MODULO = 10_000_000

EXPERT_TRAIN_FILENAME = "expert_train.jsonl"
EXPERT_VAL_FILENAME = "expert_val.jsonl"
DPO_TRAIN_FILENAME = "dpo_train.jsonl"
DPO_VAL_FILENAME = "dpo_val.jsonl"

_TASK_MAP_ITEM_KEYS = frozenset({"tree_id", "task_id"})
_RFC8259_NUMBER_RE = re.compile(
    r"\A-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?\Z"
)


@dataclass(frozen=True)
class DistillDatasetBuffers:
    """In-memory serialized Expert Iteration and DPO dataset buffers."""

    expert_train_records: Tuple[Dict[str, Any], ...]
    expert_val_records: Tuple[Dict[str, Any], ...]
    dpo_train_records: Tuple[Dict[str, Any], ...]
    dpo_val_records: Tuple[Dict[str, Any], ...]
    expert_train_bytes: bytes
    expert_val_bytes: bytes
    dpo_train_bytes: bytes
    dpo_val_bytes: bytes
    train_task_ids: FrozenSet[str]
    val_task_ids: FrozenSet[str]
    train_tree_ids: FrozenSet[str]
    val_tree_ids: FrozenSet[str]


@dataclass(frozen=True)
class DistillExportOutcome:
    """Immutable outcome of a private distillation dataset export."""

    kind: str
    output_dir: str
    written_files: Dict[str, str]
    counts: Dict[str, int]
    train_task_ids: Tuple[str, ...]
    val_task_ids: Tuple[str, ...]
    train_tree_ids: Tuple[str, ...]
    val_tree_ids: Tuple[str, ...]
    buffers: DistillDatasetBuffers


@dataclass(frozen=True)
class _IndexedSearchTree:
    tree_id: str
    root_id: str
    iteration: int
    max_iterations: int
    nodes_by_id: Dict[str, Dict[str, Any]]


def _reject_nonfinite(literal: str) -> Any:
    raise ValueError(f"non-finite JSON constant is not allowed: {literal}")


def parse_strict_json(raw_text: str, *, source_label: str = "input") -> Any:
    """Parse JSON strictly, rejecting NaN/Infinity constants and duplicate object keys."""
    if not isinstance(raw_text, str):
        raise ContractViolation(f"{source_label} must be a JSON string")
    if not isinstance(source_label, str) or not source_label.strip():
        source_label = "input"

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
            parse_int=lambda s: int(Decimal(s)),
        )
    except (json.JSONDecodeError, ValueError, ArithmeticError, RecursionError) as exc:
        raise ContractViolation(f"invalid JSON in {source_label}: {exc}") from exc

    if duplicates:
        raise ContractViolation(
            f"duplicate JSON object key(s) in {source_label}: {', '.join(sorted(set(duplicates)))}"
        )
    return parsed


def _check_non_symlink_path(path: Union[str, Path], label: str) -> Tuple[Path, os.stat_result]:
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
        raise ContractViolation(f"symlink is forbidden for {label}")
    return candidate, st


def read_strict_json_file(
    path: Union[str, Path],
    *,
    source_label: Optional[str] = None,
) -> Any:
    """Read a non-symlink UTF-8 regular file and parse it with strict JSON rules."""
    label = source_label if isinstance(source_label, str) and source_label.strip() else "json_file"
    candidate, st = _check_non_symlink_path(path, label)
    if not stat.S_ISREG(st.st_mode):
        raise ContractViolation(f"{label} must be a regular file")

    open_flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(str(candidate), open_flags)
    except OSError as exc:
        raise ContractViolation(f"unable to open {label}: {exc}") from exc

    chunks: List[bytes] = []
    try:
        fd_stat = os.fstat(fd)
        if not stat.S_ISREG(fd_stat.st_mode):
            raise ContractViolation(f"{label} must be a regular file")
        while True:
            chunk = os.read(fd, 65536)
            if not chunk:
                break
            chunks.append(chunk)
    except OSError as exc:
        raise ContractViolation(f"unable to read {label}: {exc}") from exc
    finally:
        os.close(fd)

    raw_bytes = b"".join(chunks)
    try:
        raw_text = raw_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ContractViolation(f"invalid UTF-8 in {label}: {exc}") from exc

    return parse_strict_json(raw_text, source_label=label)


def _validate_safe_tree_id(tree_id: Any) -> str:
    try:
        return overlay.validate_tree_id(tree_id)
    except UnsafePrivatePath as exc:
        raise ContractViolation(f"invalid tree_id: {exc}") from exc


def _normalize_task_id(task_id: Any) -> str:
    if not isinstance(task_id, str):
        raise ContractViolation("task_id must be a non-empty string")
    stripped = task_id.strip()
    if not stripped:
        raise ContractViolation("task_id must not be empty or whitespace")
    return stripped


def _record_task_mapping(
    normalized: Dict[str, str],
    raw_tree_id: Any,
    raw_task_id: Any,
) -> None:
    safe_tree_id = _validate_safe_tree_id(raw_tree_id)
    norm_task_id = _normalize_task_id(raw_task_id)
    if safe_tree_id in normalized and normalized[safe_tree_id] != norm_task_id:
        raise ContractViolation(
            f"contradictory task mapping for tree_id {safe_tree_id!r}"
        )
    normalized[safe_tree_id] = norm_task_id


def normalize_task_map(
    task_by_tree_id: Union[Mapping[str, Any], Sequence[Any]],
) -> Dict[str, str]:
    """Validate and normalize explicit tree_id -> task_id mappings."""
    if isinstance(task_by_tree_id, (str, bytes, bytearray)):
        raise ContractViolation("task_by_tree_id must be a mapping or sequence of pairs")

    normalized: Dict[str, str] = {}
    if isinstance(task_by_tree_id, Mapping):
        for raw_tree_id, raw_task_id in task_by_tree_id.items():
            _record_task_mapping(normalized, raw_tree_id, raw_task_id)
        return dict(sorted(normalized.items()))

    if isinstance(task_by_tree_id, Sequence):
        for item in task_by_tree_id:
            if isinstance(item, Mapping):
                if set(item.keys()) != _TASK_MAP_ITEM_KEYS:
                    raise ContractViolation(
                        "task_by_tree_id mapping entries must contain exactly 'tree_id' and 'task_id'"
                    )
                _record_task_mapping(normalized, item["tree_id"], item["task_id"])
            elif isinstance(item, Sequence) and not isinstance(item, (str, bytes, bytearray)):
                if len(item) != 2:
                    raise ContractViolation(
                        "task_by_tree_id tuple/list entries must have length 2"
                    )
                _record_task_mapping(normalized, item[0], item[1])
            else:
                raise ContractViolation(
                    "task_by_tree_id sequence items must be (tree_id, task_id) pairs or mappings"
                )
        return dict(sorted(normalized.items()))

    raise ContractViolation("task_by_tree_id must be a mapping or sequence")


def parse_task_map_json(
    raw_text: str,
    *,
    source_label: str = "task_map",
) -> Dict[str, str]:
    """Parse task map JSON strictly, rejecting duplicate keys and contradictory mappings."""
    parsed = parse_strict_json(raw_text, source_label=source_label)
    if not isinstance(parsed, (dict, list)):
        raise ContractViolation(f"{source_label} JSON root must be an object or array")
    return normalize_task_map(parsed)


def load_task_map(
    source: Union[str, Path, Mapping[str, Any], Sequence[Any]],
) -> Dict[str, str]:
    """Load and normalize task_by_tree_id from a file path, mapping, or sequence."""
    if isinstance(source, (str, Path)):
        parsed = read_strict_json_file(source, source_label="task_map")
        if not isinstance(parsed, (dict, list)):
            raise ContractViolation("task_map JSON root must be an object or array")
        return normalize_task_map(parsed)
    return normalize_task_map(source)


def _to_exact_decimal(value: Any, name: str) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
        raise ContractViolation(f"{name} must be a finite real number")
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ContractViolation(f"{name} must be finite")
        return Decimal(0) if value == 0 else value
    if isinstance(value, int):
        return Decimal(value)
    if not math.isfinite(value):
        raise ContractViolation(f"{name} must be finite")
    return Decimal(0) if value == 0.0 else Decimal(str(value))


def _exact_decimal_sub(left: Decimal, right: Decimal) -> Decimal:
    t_left = left.as_tuple()
    t_right = right.as_tuple()
    exp_left = int(t_left.exponent)
    exp_right = int(t_right.exponent)
    high = max(exp_left + len(t_left.digits), exp_right + len(t_right.digits))
    low = min(exp_left, exp_right)
    with localcontext() as ctx:
        ctx.prec = max(28, high - low + 4)
        return left - right


def _is_exact_integral_decimal(dec: Decimal) -> bool:
    if not dec.is_finite():
        return False
    tup = dec.as_tuple()
    exp = int(tup.exponent)
    if exp >= 0:
        return True
    frac_count = -exp
    digits = tup.digits
    if frac_count <= len(digits):
        return all(d == 0 for d in digits[len(digits) - frac_count :])
    return all(d == 0 for d in digits)


def _strip_trailing_fraction_zeros(dec: Decimal) -> Decimal:
    if dec == 0:
        return Decimal("0.0")
    tup = dec.as_tuple()
    exp = int(tup.exponent)
    if exp >= 0:
        return dec
    digits_list = list(tup.digits)
    while exp < 0 and len(digits_list) > 1 and digits_list[-1] == 0:
        digits_list.pop()
        exp += 1
    return Decimal((tup.sign, tuple(digits_list), exp))


def _decimal_to_record_number(
    dec: Decimal,
    *,
    prefer_int: bool = False,
) -> Union[int, float, Decimal]:
    if not dec.is_finite():
        raise ContractViolation("numeric value must be finite")
    if dec == 0:
        return 0 if prefer_int else 0.0
    if _is_exact_integral_decimal(dec):
        if prefer_int:
            return int(dec)
        try:
            f_val = float(dec)
        except OverflowError:
            f_val = float("inf")
        if math.isfinite(f_val) and Decimal(str(f_val)) == dec:
            return 0.0 if f_val == 0.0 else f_val
        return int(dec)

    stripped = _strip_trailing_fraction_zeros(dec)
    try:
        f_val = float(stripped)
    except OverflowError:
        f_val = float("inf")
    if math.isfinite(f_val) and Decimal(str(f_val)) == stripped:
        return 0.0 if f_val == 0.0 else f_val
    return stripped


def _validate_val_ratio(val_ratio: Any) -> Decimal:
    ratio_dec = _to_exact_decimal(val_ratio, "val_ratio")
    if ratio_dec < Decimal(0) or ratio_dec >= Decimal(1):
        raise ContractViolation("val_ratio must satisfy 0.0 <= val_ratio < 1.0")
    return ratio_dec


def assign_task_split(
    task_id: str,
    *,
    val_ratio: float = DEFAULT_VAL_RATIO,
) -> str:
    """Deterministically assign 'train' or 'val' using sha256(normalized_task_id)."""
    norm_task_id = _normalize_task_id(task_id)
    ratio_dec = _validate_val_ratio(val_ratio)
    digest = hashlib.sha256(norm_task_id.encode("utf-8")).digest()
    bucket = int.from_bytes(digest[:8], "big") % SPLIT_HASH_MODULO
    threshold = int((ratio_dec * Decimal(SPLIT_HASH_MODULO)).to_integral_value())
    return "val" if bucket < threshold else "train"


def _encode_canonical_json(value: Any, _seen: FrozenSet[int] = frozenset()) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        int_token = str(Decimal(int(value)))
        if _RFC8259_NUMBER_RE.match(int_token) is None:
            raise ContractViolation(
                f"integer serialized to invalid JSON number: {int_token!r}"
            )
        return int_token
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ContractViolation("non-finite float is not allowed in JSONL")
        norm_float = 0.0 if value == 0.0 else value
        return json.dumps(norm_float, allow_nan=False)
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ContractViolation("non-finite Decimal is not allowed in JSONL")
        dec_token = "0.0" if value == 0 else str(value)
        if _RFC8259_NUMBER_RE.match(dec_token) is None:
            raise ContractViolation(
                f"Decimal serialized to invalid JSON number: {dec_token!r}"
            )
        return dec_token
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False, allow_nan=False)
    if isinstance(value, (list, tuple)):
        obj_id = id(value)
        if obj_id in _seen:
            raise ContractViolation("circular reference in JSONL record")
        next_seen = _seen | {obj_id}
        return "[" + ",".join(_encode_canonical_json(item, next_seen) for item in value) + "]"
    if isinstance(value, Mapping):
        obj_id = id(value)
        if obj_id in _seen:
            raise ContractViolation("circular reference in JSONL record")
        next_seen = _seen | {obj_id}
        items: List[Tuple[str, Any]] = []
        for key, item_val in value.items():
            if not isinstance(key, str):
                raise ContractViolation(
                    f"JSON object key must be str, got {type(key).__name__}"
                )
            items.append((key, item_val))
        items.sort(key=lambda kv: kv[0])
        return (
            "{"
            + ",".join(
                json.dumps(key, ensure_ascii=False, allow_nan=False)
                + ":"
                + _encode_canonical_json(item_val, next_seen)
                for key, item_val in items
            )
            + "}"
        )
    raise ContractViolation(f"unsupported JSON value type: {type(value).__name__}")


def serialize_jsonl_records(records: Sequence[Mapping[str, Any]]) -> bytes:
    """Serialize records into deterministic UTF-8 JSONL bytes."""
    if isinstance(records, (str, bytes, bytearray)) or not isinstance(records, Sequence):
        raise ContractViolation("records must be a sequence of mappings")
    chunks: List[bytes] = []
    for idx, rec in enumerate(records):
        if not isinstance(rec, Mapping):
            raise ContractViolation(f"record at index {idx} must be a mapping")
        try:
            line = _encode_canonical_json(rec) + "\n"
            chunks.append(line.encode("utf-8"))
        except ContractViolation:
            raise
        except (
            TypeError,
            ValueError,
            ArithmeticError,
            UnicodeEncodeError,
            RecursionError,
        ) as exc:
            raise ContractViolation(f"record at index {idx} is not finite JSON: {exc}") from exc
    return b"".join(chunks)


def _assert_schema_valid(
    payload: Dict[str, Any],
    schema_name: str,
    schema_dir: Optional[Path],
) -> None:
    try:
        schema_check.assert_valid(payload, schema_name, schema_dir=schema_dir)
    except ContractViolation:
        raise
    except EngineError as exc:
        raise ContractViolation(f"schema validation error: {exc}") from exc


def _coerce_mapping_dict(item: Union[Mapping[str, Any], str, Path], label: str) -> Dict[str, Any]:
    if isinstance(item, (str, Path)):
        loaded = read_strict_json_file(item, source_label=label)
        if not isinstance(loaded, dict):
            raise ContractViolation(f"{label} JSON root must be an object")
        return loaded
    if isinstance(item, Mapping):
        return dict(item)
    raise ContractViolation(f"{label} must be a mapping or JSON file path")


def _index_search_tree(
    raw_tree: Dict[str, Any],
    *,
    expected_tree_id: Optional[str],
    schema_dir: Optional[Path],
) -> _IndexedSearchTree:
    _assert_schema_valid(raw_tree, "search-tree.schema.json", schema_dir)
    tree_id = _validate_safe_tree_id(raw_tree.get("tree_id"))
    if expected_tree_id is not None and tree_id != expected_tree_id:
        raise ContractViolation(
            f"search-tree key {expected_tree_id!r} disagrees with tree_id {tree_id!r}"
        )

    nodes_by_id: Dict[str, Dict[str, Any]] = {}
    for node in raw_tree["nodes"]:
        node_id = node["node_id"]
        if node_id in nodes_by_id:
            raise ContractViolation(
                f"duplicate node_id {node_id!r} in search-tree {tree_id!r}"
            )
        nodes_by_id[node_id] = {
            "parent_id": node["parent_id"],
            "depth": node["depth"],
            "visits": node["visits"],
            "value_sum": node["value_sum"],
            "status": node["status"],
            "candidate_actions": [dict(act) for act in node["candidate_actions"]],
        }

    root_id = raw_tree["root_id"]
    if root_id not in nodes_by_id:
        raise ContractViolation(
            f"search-tree {tree_id!r} root_id {root_id!r} missing from nodes"
        )

    return _IndexedSearchTree(
        tree_id=tree_id,
        root_id=root_id,
        iteration=raw_tree["iteration"],
        max_iterations=raw_tree["max_iterations"],
        nodes_by_id=nodes_by_id,
    )


def _load_search_trees(
    search_trees: Optional[Union[Mapping[str, Any], Sequence[Any], str, Path]],
    *,
    schema_dir: Optional[Path],
) -> Dict[str, _IndexedSearchTree]:
    if search_trees is None:
        return {}

    indexed: Dict[str, _IndexedSearchTree] = {}

    def _register(tree_obj: _IndexedSearchTree) -> None:
        if tree_obj.tree_id in indexed:
            raise ContractViolation(
                f"duplicate search-tree entry for tree_id {tree_obj.tree_id!r}"
            )
        indexed[tree_obj.tree_id] = tree_obj

    if isinstance(search_trees, (str, Path)):
        path_obj, st = _check_non_symlink_path(search_trees, "search_trees")
        if stat.S_ISDIR(st.st_mode):
            try:
                entries = sorted(path_obj.iterdir(), key=lambda p: p.name)
            except OSError as exc:
                raise ContractViolation(f"unable to list search_trees dir: {exc}") from exc
            for entry in entries:
                if entry.suffix != ".json":
                    continue
                raw_tree = _coerce_mapping_dict(entry, f"search_tree:{entry.name}")
                _register(
                    _index_search_tree(raw_tree, expected_tree_id=None, schema_dir=schema_dir)
                )
            return indexed

        loaded = read_strict_json_file(path_obj, source_label="search_trees")
        if isinstance(loaded, list):
            for idx, item in enumerate(loaded):
                raw_tree = _coerce_mapping_dict(item, f"search_trees[{idx}]")
                _register(
                    _index_search_tree(raw_tree, expected_tree_id=None, schema_dir=schema_dir)
                )
            return indexed
        if isinstance(loaded, dict):
            if "nodes" in loaded or "schema_version" in loaded:
                _register(
                    _index_search_tree(loaded, expected_tree_id=None, schema_dir=schema_dir)
                )
                return indexed
            for key_tree_id, item in loaded.items():
                expected_id = _validate_safe_tree_id(key_tree_id)
                raw_tree = _coerce_mapping_dict(item, f"search_trees[{expected_id!r}]")
                _register(
                    _index_search_tree(
                        raw_tree,
                        expected_tree_id=expected_id,
                        schema_dir=schema_dir,
                    )
                )
            return indexed
        raise ContractViolation("search_trees JSON root must be an object or array")

    if isinstance(search_trees, Mapping):
        for key_tree_id, item in search_trees.items():
            expected_id = _validate_safe_tree_id(key_tree_id)
            raw_tree = _coerce_mapping_dict(item, f"search_trees[{expected_id!r}]")
            _register(
                _index_search_tree(
                    raw_tree,
                    expected_tree_id=expected_id,
                    schema_dir=schema_dir,
                )
            )
        return indexed

    if isinstance(search_trees, Sequence) and not isinstance(search_trees, (bytes, bytearray)):
        for idx, item in enumerate(search_trees):
            raw_tree = _coerce_mapping_dict(item, f"search_trees[{idx}]")
            _register(
                _index_search_tree(raw_tree, expected_tree_id=None, schema_dir=schema_dir)
            )
        return indexed

    raise ContractViolation("search_trees must be a mapping, sequence, or path")


def _normalize_branch(branch: Mapping[str, Any]) -> Dict[str, Any]:
    raw_val = branch["value"]
    val_dec = _to_exact_decimal(raw_val, "branch.value")
    if isinstance(raw_val, int):
        normalized_val: Union[int, float, Decimal] = int(raw_val)
    elif isinstance(raw_val, Decimal):
        normalized_val = _decimal_to_record_number(
            val_dec,
            prefer_int=_is_exact_integral_decimal(val_dec),
        )
    else:
        normalized_val = 0.0 if raw_val == 0.0 else raw_val
    return {
        "node_id": branch["node_id"],
        "parent_node_id": branch["parent_node_id"],
        "action_id": branch["action_id"],
        "value": normalized_val,
    }


def _branch_sort_key(branch: Mapping[str, Any]) -> Tuple[str, str, str, Decimal]:
    return (
        branch["parent_node_id"],
        branch["node_id"],
        branch["action_id"],
        _to_exact_decimal(branch["value"], "branch.value"),
    )


def _validate_trajectory_against_tree(
    traj: Mapping[str, Any],
    tree_id: str,
    st: _IndexedSearchTree,
) -> Set[str]:
    if st.tree_id != tree_id:
        raise ContractViolation(
            f"trajectory tree_id {tree_id!r} disagrees with search-tree {st.tree_id!r}"
        )
    referenced: Set[str] = set()
    for node_id in traj["golden_trajectory"]:
        if node_id not in st.nodes_by_id:
            raise ContractViolation(
                f"golden_trajectory node {node_id!r} missing from search-tree {tree_id!r}"
            )
        referenced.add(node_id)
    for group_name in ("chosen", "rejected"):
        for branch in traj[group_name]:
            for field in ("node_id", "parent_node_id"):
                ref_id = branch[field]
                if ref_id not in st.nodes_by_id:
                    raise ContractViolation(
                        f"{group_name}.{field} {ref_id!r} missing from search-tree {tree_id!r}"
                    )
                referenced.add(ref_id)
    return referenced


def _build_tree_context(
    st: _IndexedSearchTree,
    node_ids: Set[str],
) -> Dict[str, Any]:
    selected_ids = sorted(node_ids | {st.root_id})
    return {
        "tree_id": st.tree_id,
        "root_id": st.root_id,
        "iteration": st.iteration,
        "max_iterations": st.max_iterations,
        "nodes": {
            nid: dict(st.nodes_by_id[nid])
            for nid in selected_ids
        },
    }


def _build_parent_context(st: _IndexedSearchTree, parent_node_id: str) -> Dict[str, Any]:
    node_info = dict(st.nodes_by_id[parent_node_id])
    node_info["node_id"] = parent_node_id
    return node_info


def _apply_context_fields(
    record: Dict[str, Any],
    linked_tree: Optional[_IndexedSearchTree],
    node_ids: Set[str],
    *,
    parent_node_id: Optional[str] = None,
) -> None:
    if linked_tree is None:
        record["record_level"] = RECORD_LEVEL_ID_ONLY
        record["has_state_context"] = False
        record["usage_notice"] = ID_ONLY_USAGE_NOTICE
    else:
        record["record_level"] = RECORD_LEVEL_SEARCH_TREE
        record["has_state_context"] = True
        record["tree_context"] = _build_tree_context(linked_tree, node_ids)
        if parent_node_id is not None:
            record["parent_context"] = _build_parent_context(linked_tree, parent_node_id)


def _verify_split_zero_leakage(
    train_tasks: Set[str],
    val_tasks: Set[str],
    train_trees: Set[str],
    val_trees: Set[str],
    expert_train: Sequence[Mapping[str, Any]],
    expert_val: Sequence[Mapping[str, Any]],
    dpo_train: Sequence[Mapping[str, Any]],
    dpo_val: Sequence[Mapping[str, Any]],
) -> None:
    if train_tasks & val_tasks:
        raise ContractViolation(
            f"task leakage detected between train and val splits: {sorted(train_tasks & val_tasks)}"
        )
    if train_trees & val_trees:
        raise ContractViolation(
            f"tree leakage detected between train and val splits: {sorted(train_trees & val_trees)}"
        )
    for rec in list(expert_train) + list(dpo_train):
        if rec["task_id"] in val_tasks or rec["tree_id"] in val_trees:
            raise ContractViolation("train record leaked into val identifiers")
    for rec in list(expert_val) + list(dpo_val):
        if rec["task_id"] in train_tasks or rec["tree_id"] in train_trees:
            raise ContractViolation("val record leaked into train identifiers")


def build_distill_datasets(
    trajectories: Sequence[Union[Mapping[str, Any], str, Path]],
    task_by_tree_id: Union[str, Path, Mapping[str, Any], Sequence[Any]],
    *,
    min_margin: float = 0.0,
    val_ratio: float = DEFAULT_VAL_RATIO,
    search_trees: Optional[Union[Mapping[str, Any], Sequence[Any], str, Path]] = None,
    schema_dir: Optional[Path] = None,
) -> DistillDatasetBuffers:
    """Validate trajectories, filter DPO pairs, split deterministically by task hash, and serialize."""
    min_dec = _to_exact_decimal(min_margin, "min_margin")
    if min_dec < Decimal(0):
        raise ContractViolation("min_margin must be >= 0.0")
    min_margin_out = _decimal_to_record_number(
        min_dec,
        prefer_int=isinstance(min_margin, int),
    )
    _validate_val_ratio(val_ratio)

    task_map = load_task_map(task_by_tree_id)
    if isinstance(trajectories, (str, bytes, bytearray)) or not isinstance(trajectories, Sequence):
        raise ContractViolation("trajectories must be a sequence of trajectory payloads or paths")

    trees_by_id = _load_search_trees(search_trees, schema_dir=schema_dir)

    validated_entries: List[Tuple[str, str, str, Dict[str, Any], Optional[_IndexedSearchTree], Set[str]]] = []
    seen_tree_ids: Set[str] = set()

    for idx, item in enumerate(trajectories):
        traj_dict = _coerce_mapping_dict(item, f"trajectories[{idx}]")
        _assert_schema_valid(traj_dict, "trajectory.schema.json", schema_dir)

        if "tree_id" not in traj_dict:
            raise ContractViolation(f"trajectories[{idx}] is missing required 'tree_id' for export")
        tree_id = _validate_safe_tree_id(traj_dict.get("tree_id"))
        if tree_id in seen_tree_ids:
            raise ContractViolation(f"duplicate trajectory tree_id in export batch: {tree_id!r}")
        seen_tree_ids.add(tree_id)

        if tree_id not in task_map:
            raise ContractViolation(
                f"task_by_tree_id is missing mapping for tree_id {tree_id!r}"
            )
        norm_task_id = task_map[tree_id]

        linked_tree = trees_by_id.get(tree_id)
        referenced_nodes: Set[str] = set()
        if linked_tree is not None:
            referenced_nodes = _validate_trajectory_against_tree(traj_dict, tree_id, linked_tree)

        validated_entries.append(
            (
                norm_task_id,
                tree_id,
                traj_dict["trajectory_id"],
                traj_dict,
                linked_tree,
                referenced_nodes,
            )
        )

    validated_entries.sort(key=lambda entry: (entry[0], entry[1], entry[2]))

    expert_train: List[Dict[str, Any]] = []
    expert_val: List[Dict[str, Any]] = []
    dpo_train: List[Dict[str, Any]] = []
    dpo_val: List[Dict[str, Any]] = []

    train_tasks: Set[str] = set()
    val_tasks: Set[str] = set()
    train_trees: Set[str] = set()
    val_trees: Set[str] = set()

    for norm_task_id, tree_id, traj_id, traj_dict, linked_tree, referenced_nodes in validated_entries:
        split = assign_task_split(norm_task_id, val_ratio=val_ratio)
        if split == "val":
            val_tasks.add(norm_task_id)
            val_trees.add(tree_id)
        else:
            train_tasks.add(norm_task_id)
            train_trees.add(tree_id)

        chosen_sorted = sorted(
            (_normalize_branch(b) for b in traj_dict["chosen"]),
            key=_branch_sort_key,
        )
        rejected_sorted = sorted(
            (_normalize_branch(b) for b in traj_dict["rejected"]),
            key=_branch_sort_key,
        )

        expert_record: Dict[str, Any] = {
            "record_type": "expert_iteration",
            "task_id": norm_task_id,
            "tree_id": tree_id,
            "trajectory_id": traj_id,
            "storage_mode": traj_dict["storage_mode"],
            "synthetic": traj_dict["synthetic"],
            "golden_trajectory": list(traj_dict["golden_trajectory"]),
            "chosen": [dict(b) for b in chosen_sorted],
        }
        _apply_context_fields(expert_record, linked_tree, referenced_nodes)

        if split == "val":
            expert_val.append(expert_record)
        else:
            expert_train.append(expert_record)

        pair_records: List[Tuple[Tuple[Any, ...], Dict[str, Any]]] = []
        for chosen_item in chosen_sorted:
            c_dec = _to_exact_decimal(chosen_item["value"], "chosen.value")
            for rejected_item in rejected_sorted:
                if chosen_item["parent_node_id"] != rejected_item["parent_node_id"]:
                    continue
                r_dec = _to_exact_decimal(rejected_item["value"], "rejected.value")
                margin_dec = _exact_decimal_sub(c_dec, r_dec)
                if margin_dec > min_dec:
                    parent_id = chosen_item["parent_node_id"]
                    both_int = isinstance(chosen_item["value"], int) and isinstance(
                        rejected_item["value"], int
                    )
                    margin_out = _decimal_to_record_number(
                        margin_dec,
                        prefer_int=both_int,
                    )
                    dpo_record: Dict[str, Any] = {
                        "record_type": "dpo_pair",
                        "task_id": norm_task_id,
                        "tree_id": tree_id,
                        "trajectory_id": traj_id,
                        "parent_node_id": parent_id,
                        "chosen": dict(chosen_item),
                        "rejected": dict(rejected_item),
                        "margin": margin_out,
                        "min_margin": min_margin_out,
                        "storage_mode": traj_dict["storage_mode"],
                        "synthetic": traj_dict["synthetic"],
                    }
                    pair_node_ids = {
                        parent_id,
                        chosen_item["node_id"],
                        rejected_item["node_id"],
                    }
                    _apply_context_fields(
                        dpo_record,
                        linked_tree,
                        pair_node_ids,
                        parent_node_id=parent_id,
                    )
                    sort_key = (
                        parent_id,
                        chosen_item["node_id"],
                        chosen_item["action_id"],
                        c_dec,
                        rejected_item["node_id"],
                        rejected_item["action_id"],
                        r_dec,
                    )
                    pair_records.append((sort_key, dpo_record))

        pair_records.sort(key=lambda item: item[0])
        target_dpo_list = dpo_val if split == "val" else dpo_train
        for _, pair_rec in pair_records:
            target_dpo_list.append(pair_rec)

    _verify_split_zero_leakage(
        train_tasks,
        val_tasks,
        train_trees,
        val_trees,
        expert_train,
        expert_val,
        dpo_train,
        dpo_val,
    )

    expert_train_bytes = serialize_jsonl_records(expert_train)
    expert_val_bytes = serialize_jsonl_records(expert_val)
    dpo_train_bytes = serialize_jsonl_records(dpo_train)
    dpo_val_bytes = serialize_jsonl_records(dpo_val)

    return DistillDatasetBuffers(
        expert_train_records=tuple(expert_train),
        expert_val_records=tuple(expert_val),
        dpo_train_records=tuple(dpo_train),
        dpo_val_records=tuple(dpo_val),
        expert_train_bytes=expert_train_bytes,
        expert_val_bytes=expert_val_bytes,
        dpo_train_bytes=dpo_train_bytes,
        dpo_val_bytes=dpo_val_bytes,
        train_task_ids=frozenset(train_tasks),
        val_task_ids=frozenset(val_tasks),
        train_tree_ids=frozenset(train_trees),
        val_tree_ids=frozenset(val_trees),
    )


def _target_specs_for_kind(kind: str) -> Tuple[Tuple[str, str], ...]:
    specs: List[Tuple[str, str]] = []
    if kind in ("expert", "both"):
        specs.append(("expert_train", EXPERT_TRAIN_FILENAME))
        specs.append(("expert_val", EXPERT_VAL_FILENAME))
    if kind in ("dpo", "both"):
        specs.append(("dpo_train", DPO_TRAIN_FILENAME))
        specs.append(("dpo_val", DPO_VAL_FILENAME))
    return tuple(specs)


def _buffers_for_key(
    buffers: DistillDatasetBuffers,
    key: str,
) -> Tuple[bytes, int]:
    if key == "expert_train":
        return buffers.expert_train_bytes, len(buffers.expert_train_records)
    if key == "expert_val":
        return buffers.expert_val_bytes, len(buffers.expert_val_records)
    if key == "dpo_train":
        return buffers.dpo_train_bytes, len(buffers.dpo_train_records)
    if key == "dpo_val":
        return buffers.dpo_val_bytes, len(buffers.dpo_val_records)
    raise ContractViolation(f"unknown dataset buffer key: {key!r}")


def export_distill_datasets(
    repo_root: Union[str, Path],
    trajectories: Sequence[Union[Mapping[str, Any], str, Path]],
    task_by_tree_id: Union[str, Path, Mapping[str, Any], Sequence[Any]],
    *,
    kind: str = "both",
    min_margin: float = 0.0,
    val_ratio: float = DEFAULT_VAL_RATIO,
    output_dir_rel: Union[str, Path] = "distill",
    search_trees: Optional[Union[Mapping[str, Any], Sequence[Any], str, Path]] = None,
    env: Optional[Mapping[str, str]] = None,
    private_dir_env: str = overlay.PRIVATE_DIR_ENV,
    schema_dir: Optional[Path] = None,
) -> DistillExportOutcome:
    """Validate private dir and inputs in memory, then atomically write JSONL splits to private dir."""
    private_root = overlay.require_private_dir(
        repo_root,
        env=env,
        env_var=private_dir_env,
    )

    if not isinstance(kind, str) or kind not in VALID_EXPORT_KINDS:
        raise ContractViolation(
            f"kind must be one of {sorted(VALID_EXPORT_KINDS)}, got {kind!r}"
        )

    clean_out_dir = overlay.validate_relative_private_path(output_dir_rel)
    target_specs = _target_specs_for_kind(kind)

    repo_resolved = Path(repo_root).expanduser().resolve(strict=True)
    canonical_in_repo = repo_resolved / overlay.DEFAULT_PRIVATE_DIR_NAME

    prepared_targets: List[Tuple[str, Path]] = []
    for key, filename in target_specs:
        rel_file = clean_out_dir / filename
        resolved_target = overlay.resolve_private_file_path(private_root, rel_file)
        if resolved_target == repo_resolved or (
            repo_resolved in resolved_target.parents
            and canonical_in_repo not in resolved_target.parents
        ):
            raise UnsafePrivatePath(
                "target distill dataset file resolves inside public repository tree"
            )
        if os.path.lexists(str(resolved_target)):
            raise UnsafePrivatePath(
                f"target distill dataset file already exists: {rel_file.as_posix()!r}"
            )
        prepared_targets.append((key, rel_file))

    buffers = build_distill_datasets(
        trajectories,
        task_by_tree_id,
        min_margin=min_margin,
        val_ratio=val_ratio,
        search_trees=search_trees,
        schema_dir=schema_dir,
    )

    written_files: Dict[str, str] = {}
    counts: Dict[str, int] = {}
    for key, rel_file in prepared_targets:
        payload_bytes, count = _buffers_for_key(buffers, key)
        written_path = overlay.atomic_write_private_bytes(
            private_root,
            rel_file,
            payload_bytes,
        )
        written_files[key] = str(written_path)
        counts[key] = count

    return DistillExportOutcome(
        kind=kind,
        output_dir=str((private_root / clean_out_dir).resolve()),
        written_files=written_files,
        counts=counts,
        train_task_ids=tuple(sorted(buffers.train_task_ids)),
        val_task_ids=tuple(sorted(buffers.val_task_ids)),
        train_tree_ids=tuple(sorted(buffers.train_tree_ids)),
        val_tree_ids=tuple(sorted(buffers.val_tree_ids)),
        buffers=buffers,
    )
