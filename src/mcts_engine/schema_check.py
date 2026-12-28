from __future__ import annotations

import importlib.resources as importlib_resources
import json
import math
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, FrozenSet, List, Optional, Set, Tuple

from mcts_engine.errors import ContractViolation

REQUIRED_SCHEMAS: Tuple[str, ...] = (
    "system1-request",
    "system1-response",
    "search-tree",
    "trajectory",
    "engine-config",
)

BRIDGE_SCHEMAS: Tuple[str, ...] = ("distill_bridge",)

ALL_PACKAGED_SCHEMAS: Tuple[str, ...] = REQUIRED_SCHEMAS + BRIDGE_SCHEMAS

SUPPORTED_VALIDATION_KEYWORDS: FrozenSet[str] = frozenset(
    {
        "type",
        "enum",
        "const",
        "properties",
        "required",
        "additionalProperties",
        "minProperties",
        "maxProperties",
        "items",
        "minItems",
        "maxItems",
        "minimum",
        "maximum",
        "minLength",
        "maxLength",
        "pattern",
        "allOf",
        "not",
        "if",
        "then",
        "else",
        "$ref",
    }
)

METADATA_KEYWORDS: FrozenSet[str] = frozenset(
    {
        "$schema",
        "$id",
        "title",
        "description",
        "$defs",
    }
)

_ALL_ALLOWED_KEYWORDS: FrozenSet[str] = SUPPORTED_VALIDATION_KEYWORDS | METADATA_KEYWORDS

_VALID_TYPES: FrozenSet[str] = frozenset(
    {
        "object",
        "array",
        "string",
        "number",
        "integer",
        "boolean",
        "null",
    }
)

_DEFS_REF_PREFIX = "#/$defs/"


@dataclass(frozen=True)
class SchemaValidationError:
    """Immutable runtime schema validation error carrying an RFC 6901 JSON Pointer path."""

    path: str
    keyword: str
    message: str


def default_schema_dir() -> Path:
    """Return the default repository schemas directory inferred from package layout."""
    return Path(__file__).resolve().parent.parent.parent / "schemas"


def _escape_ptr(part: str) -> str:
    return part.replace("~", "~0").replace("/", "~1")


def _unescape_ptr(part: str) -> Optional[str]:
    idx = 0
    length = len(part)
    out: List[str] = []
    while idx < length:
        ch = part[idx]
        if ch == "~":
            if idx + 1 >= length:
                return None
            nxt = part[idx + 1]
            if nxt == "0":
                out.append("~")
            elif nxt == "1":
                out.append("/")
            else:
                return None
            idx += 2
        else:
            out.append(ch)
            idx += 1
    return "".join(out)


def _parse_local_ref(ref_value: Any) -> Optional[str]:
    if not isinstance(ref_value, str) or not ref_value.startswith(_DEFS_REF_PREFIX):
        return None
    raw_name = ref_value[len(_DEFS_REF_PREFIX) :]
    if not raw_name or "/" in raw_name:
        return None
    return _unescape_ptr(raw_name)


def _is_non_bool_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_finite_number(value: Any) -> bool:
    if isinstance(value, bool):
        return False
    if isinstance(value, int):
        return True
    if isinstance(value, float):
        return math.isfinite(value)
    return False


def _is_valid_json_value(value: Any, _seen: FrozenSet[int] = frozenset()) -> bool:
    if value is None or isinstance(value, (bool, str)):
        return True
    if isinstance(value, (int, float)):
        return _is_finite_number(value)
    if isinstance(value, list):
        obj_id = id(value)
        if obj_id in _seen:
            return False
        next_seen = _seen | {obj_id}
        return all(_is_valid_json_value(item, next_seen) for item in value)
    if isinstance(value, dict):
        obj_id = id(value)
        if obj_id in _seen:
            return False
        next_seen = _seen | {obj_id}
        return all(
            isinstance(k, str) and _is_valid_json_value(v, next_seen)
            for k, v in value.items()
        )
    return False


def _json_equals(left: Any, right: Any) -> bool:
    if isinstance(left, bool) or isinstance(right, bool):
        return isinstance(left, bool) and isinstance(right, bool) and left is right
    if left is None or right is None:
        return left is None and right is None
    if isinstance(left, (int, float)) or isinstance(right, (int, float)):
        if not (_is_finite_number(left) and _is_finite_number(right)):
            return False
        return left == right
    if isinstance(left, str) or isinstance(right, str):
        return isinstance(left, str) and isinstance(right, str) and left == right
    if isinstance(left, list) or isinstance(right, list):
        if not (isinstance(left, list) and isinstance(right, list)):
            return False
        if len(left) != len(right):
            return False
        return all(_json_equals(a, b) for a, b in zip(left, right))
    if isinstance(left, dict) or isinstance(right, dict):
        if not (isinstance(left, dict) and isinstance(right, dict)):
            return False
        if left.keys() != right.keys():
            return False
        return all(_json_equals(left[k], right[k]) for k in left)
    return False


def _matches_type(instance: Any, expected_type: str) -> bool:
    if expected_type == "null":
        return instance is None
    if expected_type == "boolean":
        return isinstance(instance, bool)
    if expected_type == "integer":
        return _is_non_bool_int(instance)
    if expected_type == "number":
        return _is_finite_number(instance)
    if expected_type == "string":
        return isinstance(instance, str)
    if expected_type == "array":
        return isinstance(instance, list)
    if expected_type == "object":
        return isinstance(instance, dict)
    return False


def _collect_same_instance_refs(node: Any) -> List[str]:
    if not isinstance(node, dict):
        return []
    refs: List[str] = []
    if "$ref" in node:
        target = _parse_local_ref(node["$ref"])
        if target is not None:
            refs.append(target)
    all_of = node.get("allOf")
    if isinstance(all_of, list):
        for sub in all_of:
            refs.extend(_collect_same_instance_refs(sub))
    if "not" in node:
        refs.extend(_collect_same_instance_refs(node["not"]))
    if "if" in node:
        for key in ("if", "then", "else"):
            if key in node:
                refs.extend(_collect_same_instance_refs(node[key]))
    return refs


def _detect_ref_cycles(root_defs: Dict[str, Any], issues: List[str]) -> None:
    state: Dict[str, int] = {}
    reported: Set[str] = set()

    def _dfs(def_name: str, stack: List[str]) -> None:
        current_state = state.get(def_name, 0)
        if current_state == 2:
            return
        if current_state == 1:
            if def_name not in reported:
                reported.add(def_name)
                cycle_start = stack.index(def_name)
                cycle_chain = " -> ".join([*stack[cycle_start:], def_name])
                issues.append(f"cyclic $ref detected: {cycle_chain}")
            return
        target_schema = root_defs.get(def_name)
        if not isinstance(target_schema, dict):
            return
        state[def_name] = 1
        stack.append(def_name)
        for next_name in _collect_same_instance_refs(target_schema):
            if next_name in root_defs:
                _dfs(next_name, stack)
        stack.pop()
        state[def_name] = 2

    for def_name in sorted(root_defs.keys()):
        if isinstance(def_name, str):
            _dfs(def_name, [])


def check_schema_definition(schema: Any) -> List[str]:
    """Check that a parsed schema object uses only supported Draft 2020-12 subset keywords."""
    issues: List[str] = []
    if not isinstance(schema, dict):
        return ["root schema must be a JSON object"]

    raw_defs = schema.get("$defs")
    root_defs: Dict[str, Any] = raw_defs if isinstance(raw_defs, dict) else {}

    def _check_node(node: Any, ptr: str, seen_nodes: FrozenSet[int] = frozenset()) -> None:
        loc = ptr or "/"
        if not isinstance(node, dict):
            issues.append(f"schema at {loc} must be a JSON object")
            return
        node_id = id(node)
        if node_id in seen_nodes:
            issues.append(f"cyclic in-memory schema object at {loc}")
            return
        next_seen = seen_nodes | {node_id}

        for key in sorted(node.keys()):
            if key not in _ALL_ALLOWED_KEYWORDS:
                issues.append(f"unsupported keyword '{key}' at {loc}")

        for meta_key in ("$schema", "$id", "title", "description"):
            if meta_key in node and not isinstance(node[meta_key], str):
                issues.append(f"keyword '{meta_key}' at {loc} must be a string")

        if "$defs" in node:
            defs_val = node["$defs"]
            if not isinstance(defs_val, dict):
                issues.append(f"keyword '$defs' at {loc} must be an object")
            else:
                for def_key, def_schema in defs_val.items():
                    if not isinstance(def_key, str):
                        issues.append(f"$defs key at {loc} must be a string")
                    else:
                        _check_node(def_schema, f"{ptr}/$defs/{_escape_ptr(def_key)}", next_seen)

        if "type" in node:
            type_val = node["type"]
            if isinstance(type_val, str):
                if type_val not in _VALID_TYPES:
                    issues.append(f"unsupported type '{type_val}' at {loc}")
            elif isinstance(type_val, list) and len(type_val) > 0:
                for idx, item in enumerate(type_val):
                    if not isinstance(item, str) or item not in _VALID_TYPES:
                        issues.append(f"invalid type entry at {loc}/type/{idx}")
            else:
                issues.append(f"keyword 'type' at {loc} must be a type name or non-empty list")

        if "const" in node and not _is_valid_json_value(node["const"]):
            issues.append(f"keyword 'const' at {loc} must be a valid finite JSON value")

        if "enum" in node:
            enum_val = node["enum"]
            if not isinstance(enum_val, list) or len(enum_val) == 0:
                issues.append(f"keyword 'enum' at {loc} must be a non-empty list")
            elif not all(_is_valid_json_value(item) for item in enum_val):
                issues.append(
                    f"keyword 'enum' at {loc} must contain only valid finite JSON values"
                )

        if "properties" in node:
            props_val = node["properties"]
            if not isinstance(props_val, dict):
                issues.append(f"keyword 'properties' at {loc} must be an object")
            else:
                for prop_name, prop_schema in props_val.items():
                    if not isinstance(prop_name, str):
                        issues.append(f"property name in 'properties' at {loc} must be a string")
                    else:
                        _check_node(
                            prop_schema,
                            f"{ptr}/properties/{_escape_ptr(prop_name)}",
                            next_seen,
                        )

        if "required" in node:
            req_val = node["required"]
            if not isinstance(req_val, list) or not all(isinstance(item, str) for item in req_val):
                issues.append(f"keyword 'required' at {loc} must be a list of strings")

        if "additionalProperties" in node:
            add_val = node["additionalProperties"]
            if isinstance(add_val, dict):
                _check_node(add_val, f"{ptr}/additionalProperties", next_seen)
            elif not isinstance(add_val, bool):
                issues.append(f"keyword 'additionalProperties' at {loc} must be a boolean or object")

        for count_kw in (
            "minProperties",
            "maxProperties",
            "minItems",
            "maxItems",
            "minLength",
            "maxLength",
        ):
            if count_kw in node:
                count_val = node[count_kw]
                if not _is_non_bool_int(count_val) or count_val < 0:
                    issues.append(
                        f"keyword '{count_kw}' at {loc} must be a non-negative integer"
                    )

        for bound_kw in ("minimum", "maximum"):
            if bound_kw in node:
                bound_val = node[bound_kw]
                if not _is_finite_number(bound_val):
                    issues.append(f"keyword '{bound_kw}' at {loc} must be a finite number")

        if "pattern" in node:
            pat_val = node["pattern"]
            if not isinstance(pat_val, str):
                issues.append(f"keyword 'pattern' at {loc} must be a string")
            else:
                try:
                    re.compile(pat_val)
                except (re.error, OverflowError, ValueError, RecursionError) as exc:
                    issues.append(f"invalid regex in 'pattern' at {loc}: {exc}")

        if "allOf" in node:
            all_of_val = node["allOf"]
            if not isinstance(all_of_val, list) or len(all_of_val) == 0:
                issues.append(f"keyword 'allOf' at {loc} must be a non-empty list")
            else:
                for idx, sub_schema in enumerate(all_of_val):
                    _check_node(sub_schema, f"{ptr}/allOf/{idx}", next_seen)

        for sub_kw in ("items", "not", "if", "then", "else"):
            if sub_kw in node:
                _check_node(node[sub_kw], f"{ptr}/{sub_kw}", next_seen)

        if "$ref" in node:
            ref_val = node["$ref"]
            def_name = _parse_local_ref(ref_val)
            if def_name is None:
                issues.append(
                    f"keyword '$ref' at {loc} must be a local '#/$defs/<name>' reference"
                )
            elif def_name not in root_defs:
                issues.append(f"unresolved $ref '{ref_val}' at {loc}: missing in root $defs")

    try:
        _check_node(schema, "")
        if root_defs:
            _detect_ref_cycles(root_defs, issues)
    except RecursionError:
        issues.append("schema exceeds maximum recursion depth")
    return issues


def _reject_nonfinite(literal: str) -> Any:
    raise ValueError(f"non-finite JSON constant is not allowed: {literal}")


def _strict_json_loads(raw_text: str, source_label: str) -> Any:
    duplicates: List[str] = []

    def _no_duplicate_pairs(pairs: List[Tuple[str, Any]]) -> Dict[str, Any]:
        seen: Set[str] = set()
        out: Dict[str, Any] = {}
        for k, v in pairs:
            if k in seen:
                duplicates.append(k)
            else:
                seen.add(k)
            out[k] = v
        return out

    try:
        parsed = json.loads(
            raw_text,
            object_pairs_hook=_no_duplicate_pairs,
            parse_constant=_reject_nonfinite,
        )
    except (json.JSONDecodeError, ValueError, RecursionError) as exc:
        raise ContractViolation(f"invalid JSON in {source_label}: {exc}") from exc

    if duplicates:
        raise ContractViolation(
            f"duplicate JSON object key(s) in {source_label}: {', '.join(sorted(set(duplicates)))}"
        )
    return parsed


def _is_symlink_resource(resource: Any) -> bool:
    try:
        fs_path = Path(os.fspath(resource))
    except TypeError:
        return False
    return fs_path.is_symlink()


def _read_packaged_schema_text(filename: str) -> str:
    try:
        pkg_files = importlib_resources.files("mcts_engine.schemas")
        resource = pkg_files.joinpath(filename)
    except (FileNotFoundError, ModuleNotFoundError, TypeError, AttributeError, OSError) as exc:
        raise ContractViolation(f"schema file unavailable: {filename}") from exc

    if _is_symlink_resource(pkg_files) or _is_symlink_resource(resource):
        raise ContractViolation(f"schema file unavailable: {filename}")

    try:
        if not resource.is_file():
            raise ContractViolation(f"schema file unavailable: {filename}")
        return resource.read_text(encoding="utf-8")
    except ContractViolation:
        raise
    except (FileNotFoundError, ModuleNotFoundError, TypeError, OSError, UnicodeDecodeError) as exc:
        raise ContractViolation(f"failed to read schema {filename}: {exc}") from exc


def load_schema(schema_name: str, schema_dir: Optional[Path] = None) -> Dict[str, Any]:
    """Load and validate a named JSON Schema from schema_dir (or packaged resources)."""
    if not isinstance(schema_name, str) or not schema_name.strip():
        raise ContractViolation("schema_name must be a non-empty string")
    clean_name = schema_name[:-12] if schema_name.endswith(".schema.json") else schema_name
    if "/" in clean_name or "\\" in clean_name or ".." in clean_name:
        raise ContractViolation(f"invalid schema name: {schema_name!r}")

    filename = f"{clean_name}.schema.json"
    if schema_dir is not None:
        schema_path = schema_dir / filename
        if schema_path.is_symlink() or not schema_path.is_file():
            raise ContractViolation(f"schema file unavailable: {schema_path.name}")
        try:
            raw_text = schema_path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            raise ContractViolation(f"failed to read schema {schema_path.name}: {exc}") from exc
    else:
        raw_text = _read_packaged_schema_text(filename)

    parsed = _strict_json_loads(raw_text, filename)
    if not isinstance(parsed, dict):
        raise ContractViolation(f"schema root must be a JSON object: {filename}")

    issues = check_schema_definition(parsed)
    if issues:
        raise ContractViolation(f"invalid schema {filename}: {'; '.join(issues)}")
    return parsed


def _validate_node(
    instance: Any,
    schema: Dict[str, Any],
    path: str,
    root_defs: Dict[str, Any],
    active_refs: FrozenSet[str],
) -> List[SchemaValidationError]:
    errors: List[SchemaValidationError] = []

    if "$ref" in schema:
        def_name = _parse_local_ref(schema["$ref"])
        if def_name is None or def_name not in root_defs:
            raise ContractViolation(f"unresolved $ref: {schema['$ref']!r}")
        if def_name in active_refs:
            raise ContractViolation(f"cyclic $ref encountered at runtime: {def_name!r}")
        target = root_defs[def_name]
        errors.extend(
            _validate_node(instance, target, path, root_defs, active_refs | {def_name})
        )

    if "type" in schema:
        expected_type = schema["type"]
        if isinstance(expected_type, str):
            matched = _matches_type(instance, expected_type)
        else:
            matched = any(_matches_type(instance, item) for item in expected_type)
        if not matched:
            errors.append(
                SchemaValidationError(
                    path=path,
                    keyword="type",
                    message=f"expected type {expected_type!r}",
                )
            )

    if "const" in schema:
        expected_const = schema["const"]
        if not _json_equals(instance, expected_const):
            errors.append(
                SchemaValidationError(
                    path=path,
                    keyword="const",
                    message=f"value does not match const {expected_const!r}",
                )
            )

    if "enum" in schema:
        enum_values = schema["enum"]
        if not any(_json_equals(instance, candidate) for candidate in enum_values):
            errors.append(
                SchemaValidationError(
                    path=path,
                    keyword="enum",
                    message=f"value not in enum {enum_values!r}",
                )
            )

    if isinstance(instance, dict):
        if not all(isinstance(k, str) for k in instance.keys()):
            errors.append(
                SchemaValidationError(
                    path=path,
                    keyword="type",
                    message="object keys must all be strings",
                )
            )
        else:
            if "required" in schema:
                for req_key in schema["required"]:
                    if req_key not in instance:
                        errors.append(
                            SchemaValidationError(
                                path=f"{path}/{_escape_ptr(req_key)}",
                                keyword="required",
                                message=f"missing required property '{req_key}'",
                            )
                        )

            props = schema.get("properties")
            if isinstance(props, dict):
                for prop_name, prop_schema in props.items():
                    if prop_name in instance:
                        errors.extend(
                            _validate_node(
                                instance[prop_name],
                                prop_schema,
                                f"{path}/{_escape_ptr(prop_name)}",
                                root_defs,
                                frozenset(),
                            )
                        )

            if "additionalProperties" in schema:
                add_prop = schema["additionalProperties"]
                declared_props = props if isinstance(props, dict) else {}
                for key, val in instance.items():
                    if key in declared_props:
                        continue
                    child_path = f"{path}/{_escape_ptr(key)}"
                    if add_prop is False:
                        errors.append(
                            SchemaValidationError(
                                path=child_path,
                                keyword="additionalProperties",
                                message=f"additional property '{key}' is not allowed",
                            )
                        )
                    elif isinstance(add_prop, dict):
                        errors.extend(
                            _validate_node(
                                val,
                                add_prop,
                                child_path,
                                root_defs,
                                frozenset(),
                            )
                        )

            if "minProperties" in schema and len(instance) < schema["minProperties"]:
                errors.append(
                    SchemaValidationError(
                        path=path,
                        keyword="minProperties",
                        message=f"object has fewer than {schema['minProperties']} properties",
                    )
                )

            if "maxProperties" in schema and len(instance) > schema["maxProperties"]:
                errors.append(
                    SchemaValidationError(
                        path=path,
                        keyword="maxProperties",
                        message=f"object has more than {schema['maxProperties']} properties",
                    )
                )

    if isinstance(instance, list):
        if "items" in schema:
            item_schema = schema["items"]
            for idx, item in enumerate(instance):
                errors.extend(
                    _validate_node(
                        item,
                        item_schema,
                        f"{path}/{idx}",
                        root_defs,
                        frozenset(),
                    )
                )

        if "minItems" in schema and len(instance) < schema["minItems"]:
            errors.append(
                SchemaValidationError(
                    path=path,
                    keyword="minItems",
                    message=f"array has fewer than {schema['minItems']} items",
                )
            )

        if "maxItems" in schema and len(instance) > schema["maxItems"]:
            errors.append(
                SchemaValidationError(
                    path=path,
                    keyword="maxItems",
                    message=f"array has more than {schema['maxItems']} items",
                )
            )

    if isinstance(instance, (int, float)) and not isinstance(instance, bool):
        if "minimum" in schema:
            min_val = schema["minimum"]
            if not _is_finite_number(instance) or instance < min_val:
                errors.append(
                    SchemaValidationError(
                        path=path,
                        keyword="minimum",
                        message=f"value must be >= {min_val}",
                    )
                )

        if "maximum" in schema:
            max_val = schema["maximum"]
            if not _is_finite_number(instance) or instance > max_val:
                errors.append(
                    SchemaValidationError(
                        path=path,
                        keyword="maximum",
                        message=f"value must be <= {max_val}",
                    )
                )

    if isinstance(instance, str):
        if "minLength" in schema and len(instance) < schema["minLength"]:
            errors.append(
                SchemaValidationError(
                    path=path,
                    keyword="minLength",
                    message=f"string length must be >= {schema['minLength']}",
                )
            )

        if "maxLength" in schema and len(instance) > schema["maxLength"]:
            errors.append(
                SchemaValidationError(
                    path=path,
                    keyword="maxLength",
                    message=f"string length must be <= {schema['maxLength']}",
                )
            )

        if "pattern" in schema and re.search(schema["pattern"], instance) is None:
            errors.append(
                SchemaValidationError(
                    path=path,
                    keyword="pattern",
                    message=f"string does not match pattern {schema['pattern']!r}",
                )
            )

    if "allOf" in schema:
        for sub_schema in schema["allOf"]:
            errors.extend(
                _validate_node(instance, sub_schema, path, root_defs, active_refs)
            )

    if "not" in schema:
        not_errors = _validate_node(
            instance, schema["not"], path, root_defs, active_refs
        )
        if not not_errors:
            errors.append(
                SchemaValidationError(
                    path=path,
                    keyword="not",
                    message="instance must not match 'not' subschema",
                )
            )

    if "if" in schema:
        if_errors = _validate_node(
            instance, schema["if"], path, root_defs, active_refs
        )
        if not if_errors:
            if "then" in schema:
                errors.extend(
                    _validate_node(
                        instance, schema["then"], path, root_defs, active_refs
                    )
                )
        else:
            if "else" in schema:
                errors.extend(
                    _validate_node(
                        instance, schema["else"], path, root_defs, active_refs
                    )
                )

    return errors


def _infer_schema_name(schema: Dict[str, Any], explicit_name: Optional[str]) -> Optional[str]:
    if explicit_name:
        return explicit_name[:-12] if explicit_name.endswith(".schema.json") else explicit_name
    schema_id = schema.get("$id")
    if isinstance(schema_id, str):
        for candidate in REQUIRED_SCHEMAS:
            if schema_id.endswith(f"/{candidate}.schema.json"):
                return candidate
    return None


def _check_system1_request_semantics(doc: Any) -> List[SchemaValidationError]:
    errors: List[SchemaValidationError] = []
    if not isinstance(doc, dict):
        return errors
    if doc.get("primitive") == "choice":
        options = doc.get("options")
        if isinstance(options, dict):
            candidates = options.get("candidates")
            if (
                isinstance(candidates, list)
                and len(candidates) > 0
                and all(isinstance(c, str) for c in candidates)
                and len(set(candidates)) != len(candidates)
            ):
                errors.append(
                    SchemaValidationError(
                        path="/options/candidates",
                        keyword="candidates",
                        message="choice options.candidates must not contain duplicate candidate IDs",
                    )
                )
    return errors


def _check_system1_response_semantics(
    doc: Any,
    choice_requests: Optional[Dict[str, Tuple[List[str], int]]] = None,
    require_choice_request_match: bool = False,
) -> List[SchemaValidationError]:
    errors: List[SchemaValidationError] = []
    if not isinstance(doc, dict):
        return errors
    primitive = doc.get("primitive")
    result = doc.get("result")
    if not isinstance(result, dict):
        return errors

    if primitive == "noul":
        v = result.get("viability_probability")
        g = result.get("goal_probability")
        outcome = result.get("outcome")
        early_stop = result.get("early_stop")
        thresholds = result.get("applied_thresholds")
        if (
            _is_finite_number(v)
            and _is_finite_number(g)
            and isinstance(outcome, str)
            and isinstance(early_stop, bool)
            and isinstance(thresholds, dict)
        ):
            v_fail = thresholds.get("viability_fail_threshold")
            g_reach = thresholds.get("goal_reached_threshold")
            if _is_finite_number(v_fail) and _is_finite_number(g_reach):
                if v <= v_fail:
                    expected_outcome = "constraint_violated"
                    expected_early_stop = True
                elif g >= g_reach:
                    expected_outcome = "goal_reached"
                    expected_early_stop = True
                else:
                    expected_outcome = "continue"
                    expected_early_stop = False

                if outcome != expected_outcome or early_stop != expected_early_stop:
                    errors.append(
                        SchemaValidationError(
                            path="/result/outcome",
                            keyword="applied_thresholds",
                            message=(
                                f"noul outcome={outcome!r}, early_stop={early_stop!r} "
                                f"disagrees with applied_thresholds recomputation "
                                f"({expected_outcome!r}, {expected_early_stop!r})"
                            ),
                        )
                    )

    elif primitive == "choice":
        probs = result.get("probabilities")
        ranked = result.get("ranked_top_k")
        selected = result.get("selected_choice")
        if (
            isinstance(probs, dict)
            and len(probs) > 0
            and all(isinstance(k, str) and _is_finite_number(val) for k, val in probs.items())
            and isinstance(ranked, list)
            and len(ranked) > 0
            and all(isinstance(item, str) for item in ranked)
            and isinstance(selected, str)
        ):
            if len(set(ranked)) != len(ranked):
                errors.append(
                    SchemaValidationError(
                        path="/result/ranked_top_k",
                        keyword="ranked_top_k",
                        message="ranked_top_k must not contain duplicate candidates",
                    )
                )
            elif any(item not in probs for item in ranked):
                errors.append(
                    SchemaValidationError(
                        path="/result/ranked_top_k",
                        keyword="ranked_top_k",
                        message="ranked_top_k contains candidate missing from probabilities",
                    )
                )
            else:
                if selected != ranked[0]:
                    errors.append(
                        SchemaValidationError(
                            path="/result/selected_choice",
                            keyword="selected_choice",
                            message="selected_choice must match ranked_top_k[0]",
                        )
                    )
                for idx in range(len(ranked) - 1):
                    if probs[ranked[idx]] < probs[ranked[idx + 1]]:
                        errors.append(
                            SchemaValidationError(
                                path="/result/ranked_top_k",
                                keyword="ranked_top_k",
                                message="ranked_top_k must be ordered by descending probability",
                            )
                        )
                        break
                ranked_set = set(ranked)
                min_ranked_prob = min(probs[item] for item in ranked)
                for cand, prob in probs.items():
                    if cand not in ranked_set and prob > min_ranked_prob:
                        errors.append(
                            SchemaValidationError(
                                path="/result/ranked_top_k",
                                keyword="ranked_top_k",
                                message="ranked_top_k omitted a higher-probability candidate",
                            )
                        )
                        break

                req_id = doc.get("request_id")
                if (
                    choice_requests is not None
                    and isinstance(req_id, str)
                    and req_id in choice_requests
                ):
                    req_candidates, req_top_k = choice_requests[req_id]
                    expected_keep = min(len(req_candidates), req_top_k)
                    if set(probs.keys()) != set(req_candidates):
                        errors.append(
                            SchemaValidationError(
                                path="/result/probabilities",
                                keyword="probabilities",
                                message="choice response probabilities keys must match request options.candidates",
                            )
                        )
                    elif len(ranked) != expected_keep:
                        errors.append(
                            SchemaValidationError(
                                path="/result/ranked_top_k",
                                keyword="ranked_top_k",
                                message=(
                                    f"ranked_top_k must retain min(M={len(req_candidates)}, "
                                    f"K={req_top_k})={expected_keep} candidates, got {len(ranked)}"
                                ),
                            )
                        )
                    else:
                        index_map = {cand: i for i, cand in enumerate(req_candidates)}
                        expected_order = sorted(
                            req_candidates,
                            key=lambda cand: (-probs[cand], index_map[cand]),
                        )[:expected_keep]
                        if ranked != expected_order:
                            errors.append(
                                SchemaValidationError(
                                    path="/result/ranked_top_k",
                                    keyword="ranked_top_k",
                                    message=(
                                        f"ranked_top_k {ranked!r} violates min(M,K) or "
                                        f"candidate-index tie-breaking order {expected_order!r}"
                                    ),
                                )
                            )
                elif require_choice_request_match:
                    errors.append(
                        SchemaValidationError(
                            path="/request_id",
                            keyword="request_id",
                            message=(
                                "choice response must match a choice request by request_id "
                                "to verify min(M, K)"
                            ),
                        )
                    )

    return errors


def _check_trajectory_semantics(doc: Any) -> List[SchemaValidationError]:
    errors: List[SchemaValidationError] = []
    if not isinstance(doc, dict):
        return errors
    chosen = doc.get("chosen")
    rejected = doc.get("rejected")
    if not (isinstance(chosen, list) and chosen and isinstance(rejected, list) and rejected):
        return errors
    chosen_parents = {
        item.get("parent_node_id")
        for item in chosen
        if isinstance(item, dict)
        and isinstance(item.get("parent_node_id"), str)
        and item.get("parent_node_id")
    }
    rejected_parents = [
        item.get("parent_node_id")
        for item in rejected
        if isinstance(item, dict)
        and isinstance(item.get("parent_node_id"), str)
        and item.get("parent_node_id")
    ]
    if chosen_parents and len(rejected_parents) == len(rejected):
        unpaired = sorted(set(rejected_parents) - chosen_parents)
        if unpaired:
            errors.append(
                SchemaValidationError(
                    path="/rejected",
                    keyword="parent_node_id",
                    message=(
                        "every trajectory rejected branch must share a parent_node_id "
                        f"with a chosen branch; unpaired: {unpaired}"
                    ),
                )
            )
    return errors


def validate_against_schema(
    instance: Any,
    schema: Dict[str, Any],
    *,
    schema_name: Optional[str] = None,
    include_semantics: bool = True,
    choice_requests: Optional[Dict[str, Tuple[List[str], int]]] = None,
    require_choice_request_match: bool = False,
) -> List[SchemaValidationError]:
    """Validate an instance against a loaded JSON Schema and optional cross-field semantics."""
    issues = check_schema_definition(schema)
    if issues:
        raise ContractViolation("; ".join(issues))
    raw_defs = schema.get("$defs")
    root_defs: Dict[str, Any] = raw_defs if isinstance(raw_defs, dict) else {}
    errors = _validate_node(instance, schema, "", root_defs, frozenset())

    if include_semantics:
        resolved_name = _infer_schema_name(schema, schema_name)
        if resolved_name == "system1-request":
            errors.extend(_check_system1_request_semantics(instance))
        elif resolved_name == "system1-response":
            errors.extend(
                _check_system1_response_semantics(
                    instance,
                    choice_requests=choice_requests,
                    require_choice_request_match=require_choice_request_match,
                )
            )
        elif resolved_name == "trajectory":
            errors.extend(_check_trajectory_semantics(instance))

    return errors


def validate_instance(
    instance: Any,
    schema_name: str,
    schema_dir: Optional[Path] = None,
    *,
    include_semantics: bool = True,
    choice_requests: Optional[Dict[str, Tuple[List[str], int]]] = None,
    require_choice_request_match: bool = False,
) -> List[SchemaValidationError]:
    """Load schema_name and validate instance against it."""
    schema = load_schema(schema_name, schema_dir=schema_dir)
    return validate_against_schema(
        instance,
        schema,
        schema_name=schema_name,
        include_semantics=include_semantics,
        choice_requests=choice_requests,
        require_choice_request_match=require_choice_request_match,
    )


def assert_valid(
    instance: Any,
    schema_name: str,
    schema_dir: Optional[Path] = None,
    *,
    include_semantics: bool = True,
) -> None:
    """Validate instance against schema_name and raise ContractViolation on any error."""
    errors = validate_instance(
        instance,
        schema_name,
        schema_dir=schema_dir,
        include_semantics=include_semantics,
    )
    if errors:
        first = errors[0]
        raise ContractViolation(
            f"schema {schema_name!r} validation failed ({first.keyword} at "
            f"{first.path or '/'}): {first.message}"
        )
