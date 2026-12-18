from __future__ import annotations

# Stdlib-only JSON Schema Draft 2020-12 subset validator.

import math
import re
from dataclasses import dataclass
from typing import Any, Dict, FrozenSet, List, Optional, Set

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
class ValidationError:
    """Immutable validation error carrying an RFC 6901 JSON Pointer path."""

    path: str
    keyword: str
    message: str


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
    if not isinstance(ref_value, str):
        return None
    if not ref_value.startswith(_DEFS_REF_PREFIX):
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
    state: Dict[str, int] = {}  # 0/absent=unvisited, 1=visiting, 2=done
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


def check_schema(schema: Any) -> List[str]:
    """Validate that schema uses only supported keywords, valid shapes, and acyclic local $refs."""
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
                        _check_node(prop_schema, f"{ptr}/properties/{_escape_ptr(prop_name)}", next_seen)

        if "required" in node:
            req_val = node["required"]
            if not isinstance(req_val, list) or not all(isinstance(item, str) for item in req_val):
                issues.append(f"keyword 'required' at {loc} must be a list of strings")

        if "additionalProperties" in node:
            add_val = node["additionalProperties"]
            if isinstance(add_val, dict):
                _check_node(add_val, f"{ptr}/additionalProperties", next_seen)
            elif not isinstance(add_val, bool):
                issues.append(
                    f"keyword 'additionalProperties' at {loc} must be a boolean or object"
                )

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
                issues.append(
                    f"unresolved $ref '{ref_val}' at {loc}: missing in root $defs"
                )

    try:
        _check_node(schema, "")
        if root_defs:
            _detect_ref_cycles(root_defs, issues)
    except RecursionError:
        issues.append("schema exceeds maximum recursion depth")
    return issues


def _validate_node(
    instance: Any,
    schema: Dict[str, Any],
    path: str,
    root_defs: Dict[str, Any],
    active_refs: FrozenSet[str],
) -> List[ValidationError]:
    errors: List[ValidationError] = []

    if "$ref" in schema:
        def_name = _parse_local_ref(schema["$ref"])
        if def_name is None or def_name not in root_defs:
            raise ValueError(f"unresolved $ref: {schema['$ref']!r}")
        if def_name in active_refs:
            raise ValueError(f"cyclic $ref encountered at runtime: {def_name!r}")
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
                ValidationError(
                    path=path,
                    keyword="type",
                    message=f"expected type {expected_type!r}",
                )
            )

    if "const" in schema:
        expected_const = schema["const"]
        if not _json_equals(instance, expected_const):
            errors.append(
                ValidationError(
                    path=path,
                    keyword="const",
                    message=f"value does not match const {expected_const!r}",
                )
            )

    if "enum" in schema:
        enum_values = schema["enum"]
        if not any(_json_equals(instance, candidate) for candidate in enum_values):
            errors.append(
                ValidationError(
                    path=path,
                    keyword="enum",
                    message=f"value not in enum {enum_values!r}",
                )
            )

    if isinstance(instance, dict):
        if "required" in schema:
            for req_key in schema["required"]:
                if req_key not in instance:
                    errors.append(
                        ValidationError(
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
                        ValidationError(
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
                ValidationError(
                    path=path,
                    keyword="minProperties",
                    message=f"object has fewer than {schema['minProperties']} properties",
                )
            )

        if "maxProperties" in schema and len(instance) > schema["maxProperties"]:
            errors.append(
                ValidationError(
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
                ValidationError(
                    path=path,
                    keyword="minItems",
                    message=f"array has fewer than {schema['minItems']} items",
                )
            )

        if "maxItems" in schema and len(instance) > schema["maxItems"]:
            errors.append(
                ValidationError(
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
                    ValidationError(
                        path=path,
                        keyword="minimum",
                        message=f"value must be >= {min_val}",
                    )
                )

        if "maximum" in schema:
            max_val = schema["maximum"]
            if not _is_finite_number(instance) or instance > max_val:
                errors.append(
                    ValidationError(
                        path=path,
                        keyword="maximum",
                        message=f"value must be <= {max_val}",
                    )
                )

    if isinstance(instance, str):
        if "minLength" in schema and len(instance) < schema["minLength"]:
            errors.append(
                ValidationError(
                    path=path,
                    keyword="minLength",
                    message=f"string length must be >= {schema['minLength']}",
                )
            )

        if "maxLength" in schema and len(instance) > schema["maxLength"]:
            errors.append(
                ValidationError(
                    path=path,
                    keyword="maxLength",
                    message=f"string length must be <= {schema['maxLength']}",
                )
            )

        if "pattern" in schema and re.search(schema["pattern"], instance) is None:
            errors.append(
                ValidationError(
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
                ValidationError(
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


def validate(instance: Any, schema: Dict[str, Any]) -> List[ValidationError]:
    """Validate instance against schema; raises ValueError if schema itself is invalid."""
    issues = check_schema(schema)
    if issues:
        raise ValueError("; ".join(issues))
    raw_defs = schema.get("$defs")
    root_defs: Dict[str, Any] = raw_defs if isinstance(raw_defs, dict) else {}
    return _validate_node(instance, schema, "", root_defs, frozenset())
