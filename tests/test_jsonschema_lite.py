from __future__ import annotations

# Unit tests for archcheck.jsonschema_lite (TDD red-to-green suite).

import dataclasses
import unittest
from typing import Any, Dict, List

import helpers  # noqa: F401
from archcheck.jsonschema_lite import (
    METADATA_KEYWORDS,
    SUPPORTED_VALIDATION_KEYWORDS,
    ValidationError,
    check_schema,
    validate,
)


class JsonSchemaLiteTests(unittest.TestCase):
    """Comprehensive tests for the stdlib JSON Schema Draft 2020-12 subset."""

    def _assert_valid(self, instance: Any, schema: Dict[str, Any]) -> None:
        self.assertEqual(check_schema(schema), [])
        errors = validate(instance, schema)
        self.assertEqual(errors, [], msg=f"expected valid, got {errors!r}")

    def _assert_invalid(
        self,
        instance: Any,
        schema: Dict[str, Any],
        expected_keyword: str,
        expected_path: str,
    ) -> List[ValidationError]:
        self.assertEqual(check_schema(schema), [])
        errors = validate(instance, schema)
        self.assertTrue(errors, msg="expected at least one ValidationError")
        matches = [
            err
            for err in errors
            if err.keyword == expected_keyword and err.path == expected_path
        ]
        self.assertTrue(
            matches,
            msg=(
                f"expected error(keyword={expected_keyword!r}, path={expected_path!r}), "
                f"got {errors!r}"
            ),
        )
        return errors

    def test_validation_error_is_frozen_and_keyword_sets_are_complete(self) -> None:
        err = ValidationError(path="/a", keyword="type", message="wrong type")
        self.assertEqual(err.path, "/a")
        self.assertEqual(err.keyword, "type")
        self.assertEqual(err.message, "wrong type")
        with self.assertRaises(dataclasses.FrozenInstanceError):
            err.path = "/b"  # type: ignore[misc]

        expected_validation = {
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
        expected_metadata = {"$schema", "$id", "title", "description", "$defs"}
        self.assertEqual(set(SUPPORTED_VALIDATION_KEYWORDS), expected_validation)
        self.assertEqual(set(METADATA_KEYWORDS), expected_metadata)

    def test_type_single_and_union_with_bool_and_nonfinite_traps(self) -> None:
        type_cases = [
            ("object", {"k": 1}, "not-obj"),
            ("array", [1, 2], {"k": 1}),
            ("string", "hello", 123),
            ("number", 3.5, "3.5"),
            ("integer", 42, 42.5),
            ("boolean", True, 1),
            ("null", None, ""),
        ]
        for schema_type, valid_val, invalid_val in type_cases:
            schema = {"type": schema_type}
            self._assert_valid(valid_val, schema)
            self._assert_invalid(invalid_val, schema, "type", "")

        union_schema = {"type": ["string", "null"]}
        self._assert_valid("node-1", union_schema)
        self._assert_valid(None, union_schema)
        self._assert_invalid(10, union_schema, "type", "")

        # Python bool is a subclass of int; integer and number must reject bool.
        for bad_bool in (True, False):
            self._assert_invalid(bad_bool, {"type": "integer"}, "type", "")
            self._assert_invalid(bad_bool, {"type": "number"}, "type", "")

        # Non-finite floats must be rejected by number.
        for nonfinite in (float("nan"), float("inf"), float("-inf")):
            self._assert_invalid(nonfinite, {"type": "number"}, "type", "")

        # Arbitrary-precision huge JSON integers (> float max ~1.8e308) must never raise OverflowError.
        huge_int = 10**309
        self._assert_valid(huge_int, {"type": "integer"})
        self._assert_valid(huge_int, {"type": "number"})
        self._assert_valid(huge_int, {"const": 10**309})
        self._assert_invalid(huge_int, {"const": 1.5}, "const", "")
        self._assert_invalid(
            {"per_round_ms": huge_int},
            {"properties": {"per_round_ms": {"type": "integer", "maximum": 2000}}},
            "maximum",
            "/per_round_ms",
        )
        self._assert_invalid(
            -huge_int,
            {"type": "number", "minimum": -2000.5},
            "minimum",
            "",
        )

    def test_const_and_enum_strict_json_equality(self) -> None:
        self._assert_valid(1, {"const": 1})
        self._assert_valid(1.0, {"const": 1})
        self._assert_invalid(True, {"const": 1}, "const", "")
        self._assert_invalid(False, {"const": 0}, "const", "")

        self._assert_valid(True, {"const": True})
        self._assert_invalid(1, {"const": True}, "const", "")
        self._assert_invalid(0, {"const": False}, "const", "")

        enum_num_schema = {"enum": [1, 2]}
        self._assert_valid(1, enum_num_schema)
        self._assert_valid(2.0, enum_num_schema)
        self._assert_invalid(True, enum_num_schema, "enum", "")
        self._assert_invalid(3, enum_num_schema, "enum", "")

        enum_bool_schema = {"enum": [False]}
        self._assert_valid(False, enum_bool_schema)
        self._assert_invalid(0, enum_bool_schema, "enum", "")

        nested_enum_schema = {"enum": [{"flag": 1, "items": [0]}]}
        self._assert_valid({"flag": 1.0, "items": [0]}, nested_enum_schema)
        self._assert_invalid({"flag": True, "items": [0]}, nested_enum_schema, "enum", "")
        self._assert_invalid({"flag": 1, "items": [False]}, nested_enum_schema, "enum", "")

    def test_object_keywords_properties_required_additional_min_max(self) -> None:
        # properties alone does not fail when optional property is absent.
        prop_schema = {
            "type": "object",
            "properties": {
                "model_id": {"type": "string"},
                "count": {"type": "integer"},
            },
        }
        self._assert_valid({}, prop_schema)
        self._assert_valid({"model_id": "kev-0.8b"}, prop_schema)
        self._assert_invalid({"count": "two"}, prop_schema, "type", "/count")

        req_schema = {
            "type": "object",
            "required": ["model_id", "nested"],
            "properties": {
                "nested": {
                    "type": "object",
                    "required": ["probabilities"],
                    "properties": {"probabilities": {"type": "object"}},
                }
            },
        }
        self._assert_valid({"model_id": "kev-4b", "nested": {"probabilities": {}}}, req_schema)
        self._assert_invalid({"nested": {"probabilities": {}}}, req_schema, "required", "/model_id")
        self._assert_invalid({"model_id": "kev-4b", "nested": {}}, req_schema, "required", "/nested/probabilities")

        # additionalProperties: False vs True vs subschema
        closed_schema = {
            "type": "object",
            "properties": {"a": {"type": "integer"}},
            "additionalProperties": False,
        }
        self._assert_valid({"a": 1}, closed_schema)
        self._assert_invalid({"a": 1, "extra": 2}, closed_schema, "additionalProperties", "/extra")

        open_schema = {
            "type": "object",
            "properties": {"a": {"type": "integer"}},
            "additionalProperties": True,
        }
        self._assert_valid({"a": 1, "extra": "anything"}, open_schema)

        map_schema = {
            "type": "object",
            "properties": {"label": {"type": "string"}},
            "additionalProperties": {"type": "number", "minimum": 0.0, "maximum": 1.0},
        }
        self._assert_valid({"label": "ok", "c1": 0.7, "c2": 0.3}, map_schema)
        self._assert_invalid({"c1": 1.2}, map_schema, "maximum", "/c1")
        self._assert_invalid({"c1": True}, map_schema, "type", "/c1")

        # minProperties / maxProperties
        bounds_schema = {"type": "object", "minProperties": 1, "maxProperties": 2}
        self._assert_valid({"a": 1}, bounds_schema)
        self._assert_valid({"a": 1, "b": 2}, bounds_schema)
        self._assert_invalid({}, bounds_schema, "minProperties", "")
        self._assert_invalid({"a": 1, "b": 2, "c": 3}, bounds_schema, "maxProperties", "")

    def test_array_keywords_items_min_max(self) -> None:
        arr_schema = {
            "type": "array",
            "items": {"type": "string", "minLength": 2},
            "minItems": 1,
            "maxItems": 3,
        }
        self._assert_valid(["ab", "cde"], arr_schema)
        self._assert_invalid([], arr_schema, "minItems", "")
        self._assert_invalid(["ab", "cd", "ef", "gh"], arr_schema, "maxItems", "")
        self._assert_invalid(["ab", "x"], arr_schema, "minLength", "/1")
        self._assert_invalid([99], arr_schema, "type", "/0")

    def test_numeric_and_string_keywords(self) -> None:
        num_schema = {"type": "number", "minimum": 0.05, "maximum": 0.99}
        self._assert_valid(0.05, num_schema)
        self._assert_valid(0.5, num_schema)
        self._assert_valid(0.99, num_schema)
        self._assert_invalid(0.04, num_schema, "minimum", "")
        self._assert_invalid(1.0, num_schema, "maximum", "")

        # Direct minimum/maximum check against non-finite floats even without type.
        self._assert_invalid(float("nan"), {"minimum": 0}, "minimum", "")
        self._assert_invalid(float("inf"), {"maximum": 10}, "maximum", "")

        str_schema = {"type": "string", "minLength": 2, "maxLength": 5, "pattern": "^[a-z]+$"}
        self._assert_valid("abc", str_schema)
        self._assert_invalid("a", str_schema, "minLength", "")
        self._assert_invalid("abcdef", str_schema, "maxLength", "")
        self._assert_invalid("ab1", str_schema, "pattern", "")

        # pattern uses re.search (substring match when unanchored).
        search_schema = {"type": "string", "pattern": "(遵守|符合|合規)"}
        self._assert_valid("路徑必須遵守規範", search_schema)
        self._assert_invalid("路徑不確定", search_schema, "pattern", "")

    def test_not_with_pattern_and_const(self) -> None:
        viability_stmt_schema = {
            "type": "string",
            "minLength": 1,
            "pattern": "(遵守|符合|合規)",
            "not": {"pattern": "(是否違反|有無違反|是否觸犯|是否失敗|已違反)"},
        }
        self._assert_valid("此狀態是否完全遵守所有限制並可推進？", viability_stmt_schema)
        self._assert_invalid("是否違反規定但仍合規？", viability_stmt_schema, "not", "")

        not_const_schema = {
            "type": "number",
            "minimum": 0.05,
            "not": {"const": 0.05},
        }
        self._assert_valid(0.10, not_const_schema)
        self._assert_invalid(0.05, not_const_schema, "not", "")

    def test_if_then_else_and_allof_and_missing_field_semantics(self) -> None:
        branch_schema = {
            "type": "object",
            "required": ["mode"],
            "properties": {
                "mode": {"type": "string"},
                "flag": {"type": "boolean"},
            },
            "if": {
                "required": ["mode"],
                "properties": {"mode": {"const": "shadow"}},
            },
            "then": {
                "required": ["flag"],
                "properties": {"flag": {"const": False}},
            },
            "else": {
                "properties": {"flag": {"const": True}},
            },
        }
        self._assert_valid({"mode": "shadow", "flag": False}, branch_schema)
        self._assert_invalid({"mode": "shadow", "flag": True}, branch_schema, "const", "/flag")
        self._assert_valid({"mode": "active", "flag": True}, branch_schema)
        self._assert_invalid({"mode": "active", "flag": False}, branch_schema, "const", "/flag")

        # allOf with multiple if/then rules.
        allof_schema = {
            "type": "object",
            "allOf": [
                {
                    "if": {
                        "required": ["primitive"],
                        "properties": {"primitive": {"const": "noul"}},
                    },
                    "then": {"required": ["propositions"]},
                },
                {
                    "if": {
                        "required": ["primitive"],
                        "properties": {"primitive": {"const": "score"}},
                    },
                    "then": {"required": ["scale"]},
                },
            ],
        }
        self._assert_valid({"primitive": "noul", "propositions": {}}, allof_schema)
        self._assert_invalid({"primitive": "noul"}, allof_schema, "required", "/propositions")
        self._assert_valid({"primitive": "score", "scale": {}}, allof_schema)
        self._assert_invalid({"primitive": "score"}, allof_schema, "required", "/scale")

        # Standard Draft 2020-12 missing-field semantics:
        # Without `required` in `if`, missing `mode` passes `properties` -> `if` matches -> `then` fires!
        if_without_required = {
            "type": "object",
            "properties": {"mode": {"type": "string"}, "tag": {"type": "string"}},
            "if": {"properties": {"mode": {"const": "shadow"}}},
            "then": {"required": ["tag"]},
        }
        self._assert_invalid({}, if_without_required, "required", "/tag")

        # With `required` in `if`, missing `mode` fails `if` -> `then` does NOT fire.
        if_with_required = {
            "type": "object",
            "properties": {"mode": {"type": "string"}, "tag": {"type": "string"}},
            "if": {"required": ["mode"], "properties": {"mode": {"const": "shadow"}}},
            "then": {"required": ["tag"]},
        }
        self._assert_valid({}, if_with_required)

        # `then`/`else` without `if` are inert.
        orphan_then_else = {
            "type": "object",
            "then": {"required": ["missing_a"]},
            "else": {"required": ["missing_b"]},
        }
        self._assert_valid({}, orphan_then_else)

    def test_ref_pointer_escaping_siblings_and_errors(self) -> None:
        schema_with_ref = {
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "$id": "https://example.invalid/tree.schema.json",
            "title": "Ref Test",
            "description": "Tests local $defs and RFC 6901 escaping.",
            "$defs": {
                "state/node~v1": {
                    "type": "object",
                    "required": ["a/b", "c~d"],
                    "properties": {
                        "a/b": {"type": "string"},
                        "c~d": {"type": "integer", "minimum": 0},
                    },
                    "additionalProperties": False,
                }
            },
            "type": "object",
            "required": ["nodes"],
            "properties": {
                "nodes": {
                    "type": "array",
                    "minItems": 1,
                    "items": {
                        "$ref": "#/$defs/state~1node~0v1",
                        # Sibling keyword next to $ref must also be evaluated (Draft 2020-12).
                        "required": ["extra_sibling"],
                    },
                }
            },
        }
        self._assert_valid(
            {"nodes": [{"a/b": "n0", "c~d": 0}]},
            {
                "$defs": schema_with_ref["$defs"],
                "type": "object",
                "properties": {
                    "nodes": {
                        "type": "array",
                        "items": {"$ref": "#/$defs/state~1node~0v1"},
                    }
                },
            },
        )
        # Escaped pointer paths in errors (~ -> ~0, / -> ~1).
        self._assert_invalid(
            {"nodes": [{"a/b": 123}]},
            schema_with_ref,
            "type",
            "/nodes/0/a~1b",
        )
        self._assert_invalid(
            {"nodes": [{"a/b": "ok"}]},
            schema_with_ref,
            "required",
            "/nodes/0/c~0d",
        )
        self._assert_invalid(
            {"nodes": [{"a/b": "ok", "c~d": 1}]},
            schema_with_ref,
            "required",
            "/nodes/0/extra_sibling",
        )

        # Sibling keyword next to $ref: both positive (simultaneously satisfied) and negative cases.
        sibling_both_possible = {
            "$defs": {
                "base": {
                    "type": "object",
                    "required": ["id"],
                    "properties": {
                        "id": {"type": "string"},
                        "extra_sibling": {"type": "integer"},
                    },
                    "additionalProperties": False,
                }
            },
            "$ref": "#/$defs/base",
            "required": ["extra_sibling"],
        }
        self._assert_valid({"id": "n1", "extra_sibling": 7}, sibling_both_possible)
        self._assert_invalid({"id": "n1"}, sibling_both_possible, "required", "/extra_sibling")

        # Orphan `then`/`else` without `if` are inert and must not trigger false cyclic $ref errors.
        for inert_kw in ("then", "else"):
            inert_ref_schema = {
                "$defs": {"A": {"type": "object", inert_kw: {"$ref": "#/$defs/A"}}},
                "$ref": "#/$defs/A",
            }
            self._assert_valid({}, inert_ref_schema)

        # Missing $defs target
        missing_ref_schema = {
            "$defs": {"real": {"type": "string"}},
            "$ref": "#/$defs/missing",
        }
        self.assertTrue(check_schema(missing_ref_schema))
        with self.assertRaises(ValueError):
            validate("x", missing_ref_schema)

        # Malformed $ref strings
        for bad_ref in ("https://example.invalid/a", "#/properties/a", "#/$defs/", "#/$defs/a/b", "#/$defs/a~2b"):
            malformed = {"$defs": {"a": {"type": "string"}}, "$ref": bad_ref}
            self.assertTrue(check_schema(malformed), msg=f"expected check_schema failure for {bad_ref!r}")
            with self.assertRaises(ValueError):
                validate("x", malformed)

        # Direct and indirect cyclic $ref (A -> B -> A, A -> A)
        cyclic_pair = {
            "$defs": {
                "A": {"$ref": "#/$defs/B"},
                "B": {"$ref": "#/$defs/A"},
            },
            "$ref": "#/$defs/A",
        }
        self.assertTrue(check_schema(cyclic_pair))
        with self.assertRaises(ValueError):
            validate({}, cyclic_pair)

        self_cyclic = {
            "$defs": {
                "Loop": {"allOf": [{"$ref": "#/$defs/Loop"}]},
            },
            "$ref": "#/$defs/Loop",
        }
        self.assertTrue(check_schema(self_cyclic))
        with self.assertRaises(ValueError):
            validate({}, self_cyclic)

    def test_check_schema_and_validate_reject_unknown_keywords_and_invalid_shapes(self) -> None:
        unknown_schemas = [
            {"type": "string", "format": "uuid"},
            {"type": "object", "properties": {"x": {"oneOf": [{"type": "string"}]}}},
            {"$defs": {"item": {"patternProperties": {"^a": {"type": "string"}}}}},
            {"allOf": [{"unevaluatedProperties": False}]},
            {"not": {"unknownKw": True}},
            {"if": {"minContains": 1}, "then": {"type": "array"}},
            {"type": "array", "items": {"exclusiveMinimum": 0}},
            {"type": "object", "additionalProperties": {"anyOf": [{"type": "string"}]}},
        ]
        for bad_schema in unknown_schemas:
            issues = check_schema(bad_schema)
            self.assertTrue(issues, msg=f"expected check_schema issues for {bad_schema!r}")
            with self.assertRaises(ValueError):
                validate({}, bad_schema)

        # Verify specific unknown keyword name appears in check_schema output.
        issues = check_schema({"type": "object", "properties": {"x": {"uniqueItems": True}}})
        self.assertTrue(any("uniqueItems" in issue for issue in issues), msg=f"got {issues!r}")

        invalid_value_shapes = [
            "not-a-dict",
            {"type": "float"},
            {"type": []},
            {"type": ["string", "unknown"]},
            {"enum": []},
            {"enum": [float("nan")]},
            {"const": float("inf")},
            {"properties": "nope"},
            {"properties": {"a": "not-a-schema"}},
            {"required": "a"},
            {"required": [1]},
            {"additionalProperties": "false"},
            {"minProperties": -1},
            {"minProperties": True},
            {"maxProperties": 1.5},
            {"minItems": False},
            {"maxItems": -2},
            {"minLength": -1},
            {"maxLength": True},
            {"minimum": True},
            {"maximum": float("nan")},
            {"pattern": "[unclosed"},
            {"pattern": "a{4294967296}"},
            {"pattern": "(?a)(?u)x"},
            {"pattern": "(" * 600 + "x" + ")" * 600},
            {"allOf": []},
            {"allOf": ["not-a-schema"]},
            {"not": "not-a-schema"},
            {"if": []},
            {"then": 123},
            {"else": None},
            {"items": False},
            {"$defs": "not-a-dict"},
            {"$defs": {"bad": 123}},
        ]
        for malformed in invalid_value_shapes:
            issues = check_schema(malformed)  # type: ignore[arg-type]
            self.assertTrue(issues, msg=f"expected shape error for {malformed!r}")
            with self.assertRaises(ValueError):
                validate({}, malformed)  # type: ignore[arg-type]

        # Ensure regex ValueError/OverflowError/RecursionError report 'pattern' and path while preserving sibling issues.
        for bad_pat in ("[unclosed", "a{4294967296}", "(?a)(?u)x", "(" * 600 + "x" + ")" * 600):
            combined_bad = {
                "type": "object",
                "unknownRootKw": 1,
                "properties": {"p": {"type": "string", "pattern": bad_pat}},
            }
            pat_issues = check_schema(combined_bad)
            self.assertTrue(
                any("pattern" in msg and "/properties/p" in msg for msg in pat_issues),
                msg=f"expected pattern+/properties/p issue for {bad_pat[:30]!r}, got {pat_issues!r}",
            )
            self.assertTrue(
                any("unknownRootKw" in msg for msg in pat_issues),
                msg=f"expected sibling unknownRootKw preserved, got {pat_issues!r}",
            )
            with self.assertRaises(ValueError):
                validate({"p": "x"}, combined_bad)


if __name__ == "__main__":
    unittest.main()
