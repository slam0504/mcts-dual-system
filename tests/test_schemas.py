from __future__ import annotations

# Contract and mutation tests for JSON Schemas, fixtures, manifest, and archcheck.schemas.

import json
import re
import unittest
from pathlib import Path
from typing import Any, Dict, List

import helpers
from archcheck import schemas


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, data: Any) -> None:
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def _find_primitive_then(schema_doc: Dict[str, Any], primitive_name: str) -> Dict[str, Any]:
    for item in schema_doc["allOf"]:
        if (
            item.get("if", {})
            .get("properties", {})
            .get("primitive", {})
            .get("const")
            == primitive_name
        ):
            return item["then"]
    raise AssertionError(f"missing primitive branch: {primitive_name}")


def _find_outcome_then(noul_result_schema: Dict[str, Any], outcome_name: str) -> Dict[str, Any]:
    for item in noul_result_schema["allOf"]:
        if (
            item.get("if", {})
            .get("properties", {})
            .get("outcome", {})
            .get("const")
            == outcome_name
        ):
            return item["then"]
    raise AssertionError(f"missing outcome branch: {outcome_name}")


class SchemaCheckerTests(unittest.TestCase):
    """Verify real repo schemas pass and single-point mutations fail as expected."""

    def setUp(self) -> None:
        self.scratch_dirs: List[Path] = []

    def tearDown(self) -> None:
        for directory in reversed(self.scratch_dirs):
            helpers.cleanup_scratch_dir(directory)

    def _copy_repo(self) -> Path:
        root = helpers.copy_repo_to_scratch()
        self.scratch_dirs.append(root)
        return root

    def test_real_repo_schemas_pass_zero_findings(self) -> None:
        findings = schemas.check(helpers.REPO_ROOT)
        self.assertEqual(findings, [])

    def test_mutation_remove_choice_probabilities_min_properties(self) -> None:
        root = self._copy_repo()
        schema_path = root / "schemas" / "system1-response.schema.json"
        doc = _read_json(schema_path)
        choice_then = _find_primitive_then(doc, "choice")
        probs = choice_then["properties"]["result"]["properties"]["probabilities"]
        del probs["minProperties"]
        _write_json(schema_path, doc)

        findings = schemas.check(root)
        self.assertTrue(
            any(
                f.code == "SCH-INVALID-UNEXPECTED"
                and f.path == "fixtures/system1-response/invalid-choice-empty-probs.json"
                for f in findings
            ),
            msg=f"expected SCH-INVALID-UNEXPECTED, got {findings}",
        )

    def test_mutation_remove_choice_probabilities_minimum(self) -> None:
        root = self._copy_repo()
        schema_path = root / "schemas" / "system1-response.schema.json"
        doc = _read_json(schema_path)
        choice_then = _find_primitive_then(doc, "choice")
        add_props = choice_then["properties"]["result"]["properties"]["probabilities"][
            "additionalProperties"
        ]
        del add_props["minimum"]
        _write_json(schema_path, doc)

        findings = schemas.check(root)
        self.assertTrue(
            any(
                f.code == "SCH-INVALID-UNEXPECTED"
                and f.path == "fixtures/system1-response/invalid-choice-prob-lt0.json"
                for f in findings
            ),
            msg=f"expected SCH-INVALID-UNEXPECTED, got {findings}",
        )

    def test_mutation_remove_choice_probabilities_maximum(self) -> None:
        root = self._copy_repo()
        schema_path = root / "schemas" / "system1-response.schema.json"
        doc = _read_json(schema_path)
        choice_then = _find_primitive_then(doc, "choice")
        add_props = choice_then["properties"]["result"]["properties"]["probabilities"][
            "additionalProperties"
        ]
        del add_props["maximum"]
        _write_json(schema_path, doc)

        findings = schemas.check(root)
        self.assertTrue(
            any(
                f.code == "SCH-INVALID-UNEXPECTED"
                and f.path == "fixtures/system1-response/invalid-choice-prob-gt1.json"
                for f in findings
            ),
            msg=f"expected SCH-INVALID-UNEXPECTED, got {findings}",
        )

    def test_mutation_remove_noul_tri_state_allof(self) -> None:
        root = self._copy_repo()
        schema_path = root / "schemas" / "system1-response.schema.json"
        doc = _read_json(schema_path)
        noul_then = _find_primitive_then(doc, "noul")
        del noul_then["properties"]["result"]["allOf"]
        _write_json(schema_path, doc)

        findings = schemas.check(root)
        failed_paths = {f.path for f in findings if f.code == "SCH-INVALID-UNEXPECTED"}
        self.assertIn(
            "fixtures/system1-response/invalid-noul-violated-high-viability.json",
            failed_paths,
        )
        self.assertIn(
            "fixtures/system1-response/invalid-noul-continue-early-stop.json",
            failed_paths,
        )

    def test_mutation_remove_noul_strict_endpoint_not_005(self) -> None:
        root = self._copy_repo()
        schema_path = root / "schemas" / "system1-response.schema.json"
        doc = _read_json(schema_path)
        noul_result = _find_primitive_then(doc, "noul")["properties"]["result"]
        goal_then = _find_outcome_then(noul_result, "goal_reached")
        del goal_then["properties"]["viability_probability"]["not"]
        _write_json(schema_path, doc)

        findings = schemas.check(root)
        self.assertTrue(
            any(
                f.code == "SCH-INVALID-UNEXPECTED"
                and f.path
                == "fixtures/system1-response/invalid-noul-endpoint-goal-reached-min-viability.json"
                for f in findings
            ),
            msg=f"expected SCH-INVALID-UNEXPECTED, got {findings}",
        )

    def test_mutation_remove_noul_strict_endpoint_not_099(self) -> None:
        root = self._copy_repo()
        schema_path = root / "schemas" / "system1-response.schema.json"
        doc = _read_json(schema_path)
        noul_result = _find_primitive_then(doc, "noul")["properties"]["result"]
        continue_then = _find_outcome_then(noul_result, "continue")
        del continue_then["properties"]["goal_probability"]["not"]
        _write_json(schema_path, doc)

        findings = schemas.check(root)
        self.assertTrue(
            any(
                f.code == "SCH-INVALID-UNEXPECTED"
                and f.path
                == "fixtures/system1-response/invalid-noul-endpoint-continue-max-goal.json"
                for f in findings
            ),
            msg=f"expected SCH-INVALID-UNEXPECTED, got {findings}",
        )

    def test_mutation_remove_request_viability_not(self) -> None:
        root = self._copy_repo()
        schema_path = root / "schemas" / "system1-request.schema.json"
        doc = _read_json(schema_path)
        del doc["properties"]["propositions"]["properties"]["viability"]["properties"][
            "statement"
        ]["not"]
        _write_json(schema_path, doc)

        findings = schemas.check(root)
        self.assertTrue(
            any(
                f.code == "SCH-INVALID-UNEXPECTED"
                and f.path == "fixtures/system1-request/invalid-noul-negative-viability.json"
                for f in findings
            ),
            msg=f"expected SCH-INVALID-UNEXPECTED, got {findings}",
        )

    def test_mutation_remove_request_goal_completion_not(self) -> None:
        root = self._copy_repo()
        schema_path = root / "schemas" / "system1-request.schema.json"
        doc = _read_json(schema_path)
        del doc["properties"]["propositions"]["properties"]["goal_completion"][
            "properties"
        ]["statement"]["not"]
        _write_json(schema_path, doc)

        findings = schemas.check(root)
        self.assertTrue(
            any(
                f.code == "SCH-INVALID-UNEXPECTED"
                and f.path == "fixtures/system1-request/invalid-noul-negative-goal.json"
                for f in findings
            ),
            msg=f"expected SCH-INVALID-UNEXPECTED, got {findings}",
        )

    def test_mutation_remove_request_viability_const(self) -> None:
        root = self._copy_repo()
        schema_path = root / "schemas" / "system1-request.schema.json"
        doc = _read_json(schema_path)
        del doc["properties"]["propositions"]["properties"]["viability"]["properties"][
            "statement"
        ]["const"]
        _write_json(schema_path, doc)

        findings = schemas.check(root)
        self.assertTrue(
            any(
                f.code == "SCH-INVALID-UNEXPECTED"
                and f.path == "fixtures/system1-request/invalid-noul-compound-bypass.json"
                for f in findings
            ),
            msg=f"expected SCH-INVALID-UNEXPECTED, got {findings}",
        )

    def test_mutation_remove_request_goal_completion_const(self) -> None:
        root = self._copy_repo()
        schema_path = root / "schemas" / "system1-request.schema.json"
        doc = _read_json(schema_path)
        del doc["properties"]["propositions"]["properties"]["goal_completion"][
            "properties"
        ]["statement"]["const"]
        _write_json(schema_path, doc)

        findings = schemas.check(root)
        self.assertTrue(
            any(
                f.code == "SCH-INVALID-UNEXPECTED"
                and f.path
                == "fixtures/system1-request/invalid-noul-goal-compound-bypass.json"
                for f in findings
            ),
            msg=f"expected SCH-INVALID-UNEXPECTED, got {findings}",
        )

    def test_mutation_delete_registered_fixture(self) -> None:
        root = self._copy_repo()
        target = root / "fixtures" / "search-tree" / "valid-initial.json"
        target.unlink()

        findings = schemas.check(root)
        self.assertTrue(
            any(
                f.code == "SCH-MISSING-FIXTURE"
                and f.path == "fixtures/search-tree/valid-initial.json"
                for f in findings
            ),
            msg=f"expected SCH-MISSING-FIXTURE, got {findings}",
        )

    def test_mutation_add_unregistered_orphan_fixture(self) -> None:
        root = self._copy_repo()
        orphan = root / "fixtures" / "search-tree" / "orphan.json"
        _write_json(orphan, {"hello": "world"})

        findings = schemas.check(root)
        self.assertTrue(
            any(
                f.code == "SCH-UNREGISTERED-FIXTURE"
                and f.path == "fixtures/search-tree/orphan.json"
                for f in findings
            ),
            msg=f"expected SCH-UNREGISTERED-FIXTURE, got {findings}",
        )

    def test_mutation_wrong_expected_keyword_in_manifest(self) -> None:
        root = self._copy_repo()
        manifest_path = root / "fixtures" / "manifest.json"
        manifest = _read_json(manifest_path)
        target_path = "system1-response/invalid-score-out-of-range.json"
        for entry in manifest["entries"]:
            if entry["path"] == target_path:
                entry["expected_keyword"] = "minimum"
                break
        _write_json(manifest_path, manifest)

        findings = schemas.check(root)
        self.assertTrue(
            any(
                f.code == "SCH-INVALID-UNEXPECTED"
                and f.path == f"fixtures/{target_path}"
                for f in findings
            ),
            msg=f"expected SCH-INVALID-UNEXPECTED, got {findings}",
        )

    def test_mutation_wrong_expected_path_in_manifest(self) -> None:
        root = self._copy_repo()
        manifest_path = root / "fixtures" / "manifest.json"
        manifest = _read_json(manifest_path)
        target_path = "system1-response/invalid-score-out-of-range.json"
        for entry in manifest["entries"]:
            if entry["path"] == target_path:
                entry["expected_path"] = "/result/scale"
                break
        _write_json(manifest_path, manifest)

        findings = schemas.check(root)
        self.assertTrue(
            any(
                f.code == "SCH-INVALID-UNEXPECTED"
                and f.path == f"fixtures/{target_path}"
                for f in findings
            ),
            msg=f"expected SCH-INVALID-UNEXPECTED, got {findings}",
        )

    def test_mutation_implant_forbidden_concept_name_in_fixture(self) -> None:
        root = self._copy_repo()
        fixture_path = root / "fixtures" / "system1-request" / "valid-choice.json"
        doc = _read_json(fixture_path)
        forbidden = "".join(("Jev", " AI"))
        doc["state_text"] = f"leaked {forbidden} reference"
        _write_json(fixture_path, doc)

        findings = schemas.check(root)
        self.assertTrue(
            any(
                f.code == "SCH-JEVAI"
                and f.path == "fixtures/system1-request/valid-choice.json"
                for f in findings
            ),
            msg=f"expected SCH-JEVAI, got {findings}",
        )

    def test_mutation_implant_abs_path_in_fixture(self) -> None:
        root = self._copy_repo()
        fixture_path = root / "fixtures" / "system1-request" / "valid-choice.json"
        doc = _read_json(fixture_path)
        doc["state_text"] = "/" + "Users/leak/a"
        _write_json(fixture_path, doc)

        findings = schemas.check(root)
        self.assertTrue(
            any(
                f.code == "SCH-BOUNDARY"
                and f.path == "fixtures/system1-request/valid-choice.json"
                for f in findings
            ),
            msg=f"expected SCH-BOUNDARY, got {findings}",
        )

    def test_choice_duplicate_ranked_top_k_and_manifest_extra_key_rejected(self) -> None:
        root = self._copy_repo()
        choice_path = root / "fixtures" / "system1-response" / "valid-choice.json"
        doc = _read_json(choice_path)
        doc["result"]["ranked_top_k"] = [
            doc["result"]["ranked_top_k"][0],
            doc["result"]["ranked_top_k"][0],
        ]
        _write_json(choice_path, doc)

        findings = schemas.check(root)
        self.assertTrue(
            any(
                f.code == "SCH-VALID-FAILED"
                and f.path == "fixtures/system1-response/valid-choice.json"
                for f in findings
            ),
            msg=f"expected SCH-VALID-FAILED on duplicate ranked_top_k, got {findings}",
        )

        root2 = self._copy_repo()
        manifest_path = root2 / "fixtures" / "manifest.json"
        manifest = _read_json(manifest_path)
        manifest["entries"][0]["expected_keyword"] = "const"
        _write_json(manifest_path, manifest)

        findings2 = schemas.check(root2)
        self.assertTrue(
            any(
                f.code == "SCH-MANIFEST"
                and f.path == "fixtures/system1-request/valid-choice.json"
                for f in findings2
            ),
            msg=f"expected SCH-MANIFEST on disallowed key with path, got {findings2}",
        )

    def test_choice_under_retained_topk_and_unmatched_request_id_rejected(self) -> None:
        root = self._copy_repo()
        choice_path = root / "fixtures" / "system1-response" / "valid-choice.json"
        doc = _read_json(choice_path)
        doc["result"]["ranked_top_k"] = ["action-a"]
        _write_json(choice_path, doc)

        findings = schemas.check(root)
        self.assertTrue(
            any(
                f.code == "SCH-VALID-FAILED"
                and f.path == "fixtures/system1-response/valid-choice.json"
                for f in findings
            ),
            msg=f"expected SCH-VALID-FAILED on under-retained ranked_top_k, got {findings}",
        )

        root_orphan = self._copy_repo()
        orphan_choice_path = (
            root_orphan / "fixtures" / "system1-response" / "valid-choice.json"
        )
        doc_orphan = _read_json(orphan_choice_path)
        doc_orphan["request_id"] = "req-choice-unmatched"
        _write_json(orphan_choice_path, doc_orphan)

        findings_orphan = schemas.check(root_orphan)
        self.assertTrue(
            any(
                f.code == "SCH-VALID-FAILED"
                and f.path == "fixtures/system1-response/valid-choice.json"
                for f in findings_orphan
            ),
            msg=f"expected SCH-VALID-FAILED on unmatched choice request_id, got {findings_orphan}",
        )

    def test_manifest_null_expected_path_and_disjoint_trajectory_parents_rejected(
        self,
    ) -> None:
        root = self._copy_repo()
        manifest_path = root / "fixtures" / "manifest.json"
        manifest = _read_json(manifest_path)
        target_rel = "system1-request/invalid-unknown-model.json"
        for entry in manifest["entries"]:
            if entry["path"] == target_rel:
                entry["expected_path"] = None
                break
        _write_json(manifest_path, manifest)

        findings = schemas.check(root)
        self.assertTrue(
            any(
                f.code == "SCH-MANIFEST" and f.path == f"fixtures/{target_rel}"
                for f in findings
            ),
            msg=f"expected SCH-MANIFEST on null expected_path, got {findings}",
        )

        root_traj = self._copy_repo()
        traj_path = root_traj / "fixtures" / "trajectory" / "valid-private.json"
        traj_doc = _read_json(traj_path)
        traj_doc["rejected"][0]["parent_node_id"] = "disjoint-parent-node"
        _write_json(traj_path, traj_doc)

        findings_traj = schemas.check(root_traj)
        self.assertTrue(
            any(
                f.code == "SCH-VALID-FAILED"
                and f.path == "fixtures/trajectory/valid-private.json"
                for f in findings_traj
            ),
            msg=f"expected SCH-VALID-FAILED on disjoint trajectory parent_node_id, got {findings_traj}",
        )

        # Partially unpaired second rejected branch must also fail.
        root_traj2 = self._copy_repo()
        traj_path2 = root_traj2 / "fixtures" / "trajectory" / "valid-private.json"
        traj_doc2 = _read_json(traj_path2)
        traj_doc2["rejected"].append(
            {
                "node_id": "node-99",
                "parent_node_id": "unpaired-parent",
                "action_id": "act-99",
                "value": 0.1,
            }
        )
        _write_json(traj_path2, traj_doc2)
        findings_traj2 = schemas.check(root_traj2)
        self.assertTrue(
            any(
                f.code == "SCH-VALID-FAILED"
                and f.path == "fixtures/trajectory/valid-private.json"
                for f in findings_traj2
            ),
            msg=f"expected SCH-VALID-FAILED on partially unpaired rejected branch, got {findings_traj2}",
        )

    def test_unicode_escape_boundary_bypasses_and_null_byte_manifest_path_rejected(
        self,
    ) -> None:
        rel_target = "fixtures/system1-request/valid-choice.json"

        # 1. \u002f escaped absolute user path must be caught as SCH-BOUNDARY.
        root_abs = self._copy_repo()
        f_abs = root_abs / rel_target
        raw_abs = f_abs.read_text(encoding="utf-8")
        f_abs.write_text(
            raw_abs.replace(
                "目前節點為第 1 層規劃狀態",
                "leaked \\u002f" + "Users\\u002fleak\\u002fa",
            ),
            encoding="utf-8",
        )
        findings_abs = schemas.check(root_abs)
        self.assertTrue(
            any(f.code == "SCH-BOUNDARY" and f.path == rel_target for f in findings_abs),
            msg=f"expected SCH-BOUNDARY on \\u002f escaped abs path, got {findings_abs}",
        )

        # 2. \u004a escaped abstract model name must be caught as SCH-JEVAI.
        root_jev = self._copy_repo()
        f_jev = root_jev / rel_target
        raw_jev = f_jev.read_text(encoding="utf-8")
        f_jev.write_text(
            raw_jev.replace(
                "目前節點為第 1 層規劃狀態",
                "leaked \\u004a" + "ev AI name",
            ),
            encoding="utf-8",
        )
        findings_jev = schemas.check(root_jev)
        self.assertTrue(
            any(f.code == "SCH-JEVAI" and f.path == rel_target for f in findings_jev),
            msg=f"expected SCH-JEVAI on \\u004a escaped model name, got {findings_jev}",
        )

        # 3. \u0041 escaped credential token must be caught as SCH-BOUNDARY.
        root_sec = self._copy_repo()
        f_sec = root_sec / rel_target
        raw_sec = f_sec.read_text(encoding="utf-8")
        f_sec.write_text(
            raw_sec.replace(
                "目前節點為第 1 層規劃狀態",
                "token \\u0041" + "KIA" + ("12345678" * 2),
            ),
            encoding="utf-8",
        )
        findings_sec = schemas.check(root_sec)
        self.assertTrue(
            any(f.code == "SCH-BOUNDARY" and f.path == rel_target for f in findings_sec),
            msg=f"expected SCH-BOUNDARY on \\u0041 escaped secret, got {findings_sec}",
        )

        # 4. Null byte (\u0000) in manifest entry path must return SCH-MANIFEST on fixtures/manifest.json.
        root_nul = self._copy_repo()
        manifest_path = root_nul / "fixtures" / "manifest.json"
        manifest_doc = _read_json(manifest_path)
        manifest_doc["entries"][3]["path"] = (
            manifest_doc["entries"][3]["path"] + "\x00"
        )
        _write_json(manifest_path, manifest_doc)
        findings_nul = schemas.check(root_nul)
        self.assertTrue(
            any(
                f.code == "SCH-MANIFEST" and f.path == "fixtures/manifest.json"
                for f in findings_nul
            ),
            msg=f"expected SCH-MANIFEST at fixtures/manifest.json on null byte path, got {findings_nul}",
        )

        # 5. Duplicate JSON keys placing \uXXXX escaped leaks in the first key must still be caught.
        dup_cases = (
            (
                "dup_abs_path",
                '"state_text": "\\u002f' + 'Users\\u002fleak\\u002fa",\n  "state_text": "safe",',
                "SCH-BOUNDARY",
            ),
            (
                "dup_jev_ai",
                '"state_text": "\\u004a' + 'ev AI hidden",\n  "state_text": "safe",',
                "SCH-JEVAI",
            ),
            (
                "dup_secret",
                '"state_text": "\\u0041' + 'KIA' + ("12345678" * 2) + '",\n  "state_text": "safe",',
                "SCH-BOUNDARY",
            ),
        )
        for case_name, replacement_pair, expected_code in dup_cases:
            with self.subTest(dup_key_case=case_name):
                root_dup = self._copy_repo()
                f_dup = root_dup / rel_target
                orig = f_dup.read_text(encoding="utf-8")
                mutated = re.sub(
                    r'"state_text":\s*"[^"]*",',
                    lambda _m: replacement_pair,
                    orig,
                    count=1,
                )
                self.assertNotEqual(orig, mutated)
                f_dup.write_text(mutated, encoding="utf-8")
                findings_dup = schemas.check(root_dup)
                self.assertTrue(
                    any(
                        f.code == expected_code and f.path == rel_target
                        for f in findings_dup
                    ),
                    msg=f"expected {expected_code} at {rel_target}, got {findings_dup}",
                )
                self.assertTrue(
                    any(
                        f.code == "SCH-FIXTURE-JSON" and f.path == rel_target
                        for f in findings_dup
                    ),
                    msg=f"expected SCH-FIXTURE-JSON duplicate-key rejection at {rel_target}, got {findings_dup}",
                )

    def test_m3_files_comply_with_future_annotations_and_public_boundary(self) -> None:
        boundary = _read_json(helpers.REPO_ROOT / "config" / "public_boundary.json")
        patterns = [
            re.compile(pat)
            for pat in (boundary["abs_path_patterns"] + boundary["secret_patterns"])
        ]
        forbidden = "".join(("Jev", " AI"))

        py_files = [
            helpers.REPO_ROOT / "scripts" / "archcheck" / "schemas.py",
            helpers.REPO_ROOT / "tests" / "test_schemas.py",
        ]
        for py_path in py_files:
            content = py_path.read_text(encoding="utf-8")
            self.assertTrue(
                content.startswith("from __future__ import annotations\n"),
                msg=f"missing future annotations header in {py_path.name}",
            )

        m3_paths: List[Path] = list(py_files)
        m3_paths.extend(sorted((helpers.REPO_ROOT / "schemas").glob("*.json")))
        m3_paths.extend(sorted((helpers.REPO_ROOT / "fixtures").rglob("*.json")))

        for path in m3_paths:
            text = path.read_text(encoding="utf-8")
            rel = path.relative_to(helpers.REPO_ROOT).as_posix()
            self.assertNotIn(forbidden, text, msg=f"forbidden name in {rel}")
            for rx in patterns:
                self.assertIsNone(
                    rx.search(text),
                    msg=f"boundary pattern {rx.pattern} matched in {rel}",
                )
