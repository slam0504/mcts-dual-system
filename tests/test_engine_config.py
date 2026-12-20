from __future__ import annotations

import copy
import json
import os
import re
import sys
import tempfile
import unittest
from dataclasses import FrozenInstanceError
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
SCRIPTS_DIR = REPO_ROOT / "scripts"
SCHEMAS_DIR = REPO_ROOT / "schemas"
FIXTURES_DIR = REPO_ROOT / "fixtures"

if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from archcheck import jsonschema_lite, schemas as arch_schemas
from mcts_engine import schema_check
from mcts_engine.config import EngineConfig, load_config
from mcts_engine.errors import ConfigError


def _record_source(test_case: unittest.TestCase, case_id: str, detail: str) -> None:
    run_dir = os.environ.get("AC_RUN_DIR")
    if not run_dir:
        return
    tid = "::".join(test_case.id().rsplit(".", 1))
    row = {"case": case_id, "test": tid, "mode": "fake", "detail": detail}
    with (Path(run_dir) / "data-sources.jsonl").open("a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(row, ensure_ascii=False) + "\n")


def _valid_config_dict() -> Dict[str, Any]:
    return {
        "schema_version": 1,
        "search": {
            "max_iterations": 30,
            "ucb1_c": 1.414,
            "top_k": 3,
        },
        "early_stopping": {
            "viability_fail_threshold": 0.1,
            "goal_reached_threshold": 0.95,
        },
        "system1": {
            "model_id": "kev-0.8b",
        },
        "latency_budget": {
            "per_round_ms": 2000,
            "full_run_max_seconds": 60,
        },
        "fallback": {
            "strategy": "heuristic_rules",
        },
        "rollback": {
            "env_var": "KEVH_L1_ENABLED",
            "check_before_each_iteration": True,
            "max_effect_seconds": 5,
        },
        "shadow_mode": {
            "mode": "shadow",
            "shadow_only": True,
            "enables_l1_traffic": False,
            "decision_applied": False,
            "finding_c_permitted": False,
            "calibration_gate": {
                "ece_max": 0.04,
            },
        },
        "overlay": {
            "private_dir_env": "KEV_HARNESS_PRIVATE_DIR",
            "on_unavailable": "fail_closed",
        },
    }


def _parse_pyproject_toml(text: str) -> Dict[str, Dict[str, Any]]:
    """Minimal stdlib-only TOML parser for pyproject.toml verification on Python 3.9+."""
    parsed: Dict[str, Dict[str, Any]] = {}
    current_section: Optional[str] = None
    lines = text.splitlines()
    idx = 0
    while idx < len(lines):
        raw_line = lines[idx].strip()
        idx += 1
        if not raw_line or raw_line.startswith("#"):
            continue
        section_match = re.fullmatch(r"\[([A-Za-z0-9_.-]+)\]", raw_line)
        if section_match:
            current_section = section_match.group(1)
            parsed.setdefault(current_section, {})
            continue
        if current_section is None or "=" not in raw_line:
            continue
        key_part, val_part = raw_line.split("=", 1)
        key = key_part.strip()
        val_raw = val_part.strip()
        while val_raw.startswith("[") and not val_raw.endswith("]") and idx < len(lines):
            val_raw = f"{val_raw} {lines[idx].strip()}"
            idx += 1
        parsed[current_section][key] = json.loads(val_raw)
    return parsed


class EngineConfigTests(unittest.TestCase):
    """Acceptance tests for MCTS_S01_1 through MCTS_S01_4."""

    def test_MCTS_S01_1_loads_valid_engine_config(self) -> None:
        _record_source(self, "MCTS_S01_1", "in-memory valid config and valid-shadow.json fixture")
        raw = _valid_config_dict()
        cfg = load_config(raw, schema_dir=SCHEMAS_DIR)
        fixture_cfg = load_config(
            FIXTURES_DIR / "engine-config" / "valid-shadow.json",
            schema_dir=SCHEMAS_DIR,
        )

        # AC-ASSERT: MCTS_S01_1 load_config returns immutable EngineConfig matching engine-config.schema.json
        self.assertIsInstance(cfg, EngineConfig)
        self.assertEqual(cfg.schema_version, 1)
        self.assertEqual(cfg.search.max_iterations, 30)
        self.assertAlmostEqual(cfg.search.ucb1_c, 1.414)
        self.assertEqual(cfg.search.top_k, 3)
        self.assertAlmostEqual(cfg.early_stopping.viability_fail_threshold, 0.1)
        self.assertAlmostEqual(cfg.early_stopping.goal_reached_threshold, 0.95)
        self.assertEqual(cfg.system1.model_id, "kev-0.8b")
        self.assertEqual(cfg.latency_budget.per_round_ms, 2000)
        self.assertEqual(cfg.latency_budget.full_run_max_seconds, 60)
        self.assertEqual(cfg.fallback.strategy, "heuristic_rules")
        self.assertEqual(cfg.rollback.env_var, "KEVH_L1_ENABLED")
        self.assertTrue(cfg.rollback.check_before_each_iteration)
        self.assertEqual(cfg.rollback.max_effect_seconds, 5)
        self.assertEqual(cfg.shadow_mode.mode, "shadow")
        self.assertTrue(cfg.shadow_mode.shadow_only)
        self.assertFalse(cfg.shadow_mode.enables_l1_traffic)
        self.assertFalse(cfg.shadow_mode.decision_applied)
        self.assertFalse(cfg.shadow_mode.finding_c_permitted)
        self.assertAlmostEqual(cfg.shadow_mode.calibration_gate.ece_max, 0.04)
        self.assertEqual(cfg.overlay.private_dir_env, "KEV_HARNESS_PRIVATE_DIR")
        self.assertEqual(cfg.overlay.on_unavailable, "fail_closed")
        self.assertEqual(cfg.to_dict(), raw)
        self.assertEqual(fixture_cfg.to_dict(), raw)
        with self.assertRaises(FrozenInstanceError):
            cfg.schema_version = 2  # type: ignore[misc]

    def test_MCTS_S01_2_rejects_out_of_bounds_ece_and_budgets(self) -> None:
        _record_source(self, "MCTS_S01_2", "boundary out-of-bounds ece_max and budget mutations")

        invalid_cases: List[Tuple[str, Any]] = []

        over_ece = _valid_config_dict()
        over_ece["shadow_mode"]["calibration_gate"]["ece_max"] = 0.051
        invalid_cases.append(("ece_max > 0.05", over_ece))

        neg_ece = _valid_config_dict()
        neg_ece["shadow_mode"]["calibration_gate"]["ece_max"] = -0.001
        invalid_cases.append(("ece_max < 0", neg_ece))

        over_round_ms = _valid_config_dict()
        over_round_ms["latency_budget"]["per_round_ms"] = 2001
        invalid_cases.append(("per_round_ms > 2000", over_round_ms))

        over_full_run = _valid_config_dict()
        over_full_run["latency_budget"]["full_run_max_seconds"] = 60.1
        invalid_cases.append(("full_run_max_seconds > 60", over_full_run))

        over_rollback = _valid_config_dict()
        over_rollback["rollback"]["max_effect_seconds"] = 5.1
        invalid_cases.append(("max_effect_seconds > 5", over_rollback))

        inverted_thresholds = _valid_config_dict()
        inverted_thresholds["early_stopping"]["viability_fail_threshold"] = 0.49
        inverted_thresholds["early_stopping"]["goal_reached_threshold"] = 0.51
        # Valid when viability < goal; now make viability >= goal within schema or cross-field
        inverted_thresholds_eq = copy.deepcopy(inverted_thresholds)
        inverted_thresholds_eq["early_stopping"]["viability_fail_threshold"] = 0.51
        invalid_cases.append(("viability_fail_threshold >= goal_reached_threshold", inverted_thresholds_eq))

        # AC-ASSERT: MCTS_S01_2 load_config rejects out-of-bounds ece_max and latency budgets with ConfigError
        for label, payload in invalid_cases:
            with self.subTest(case=label):
                with self.assertRaises(ConfigError):
                    load_config(payload, schema_dir=SCHEMAS_DIR)

        boundary_ok = _valid_config_dict()
        boundary_ok["shadow_mode"]["calibration_gate"]["ece_max"] = 0.05
        boundary_ok["latency_budget"]["per_round_ms"] = 2000
        boundary_ok["latency_budget"]["full_run_max_seconds"] = 60.0
        loaded_ok = load_config(boundary_ok, schema_dir=SCHEMAS_DIR)
        self.assertAlmostEqual(loaded_ok.shadow_mode.calibration_gate.ece_max, 0.05)

        shadow_decision_applied = _valid_config_dict()
        shadow_decision_applied["shadow_mode"]["decision_applied"] = True
        with self.assertRaises(ConfigError):
            load_config(shadow_decision_applied, schema_dir=SCHEMAS_DIR)

        extra_field_cfg = _valid_config_dict()
        extra_field_cfg["unexpected_extra"] = True
        with self.assertRaises(ConfigError):
            load_config(extra_field_cfg, schema_dir=SCHEMAS_DIR)

        bad_key_cfg: Dict[Any, Any] = _valid_config_dict()
        bad_key_cfg[42] = 1
        with self.assertRaises(ConfigError):
            load_config(bad_key_cfg, schema_dir=SCHEMAS_DIR)

        decimal_ece_cfg = _valid_config_dict()
        decimal_ece_cfg["shadow_mode"]["calibration_gate"]["ece_max"] = Decimal(
            "0.050000000000000001"
        )
        with self.assertRaises(ConfigError):
            load_config(decimal_ece_cfg, schema_dir=SCHEMAS_DIR)

        base_json_text = json.dumps(_valid_config_dict(), indent=2)
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            file_invalid_replacements = [
                ("json_ece_over_precision", '"ece_max": 0.04', '"ece_max": 0.050000000000000001'),
                ("json_ece_neg_underflow", '"ece_max": 0.04', '"ece_max": -1e-400'),
                (
                    "json_full_run_over_precision",
                    '"full_run_max_seconds": 60',
                    '"full_run_max_seconds": 60.000000000000001',
                ),
                (
                    "json_full_run_under_precision",
                    '"full_run_max_seconds": 60',
                    '"full_run_max_seconds": 0.999999999999999999',
                ),
                (
                    "json_rollback_over_precision",
                    '"max_effect_seconds": 5',
                    '"max_effect_seconds": 5.00000000000000001',
                ),
                (
                    "json_per_round_float_token",
                    '"per_round_ms": 2000',
                    '"per_round_ms": 2000.0',
                ),
            ]
            for label, old_tok, new_tok in file_invalid_replacements:
                mutated_text = base_json_text.replace(old_tok, new_tok, 1)
                self.assertNotEqual(mutated_text, base_json_text)
                cfg_file = tmp_path / f"{label}.json"
                cfg_file.write_text(mutated_text, encoding="utf-8")
                with self.subTest(file_case=label):
                    with self.assertRaises(ConfigError):
                        load_config(cfg_file, schema_dir=SCHEMAS_DIR)

            file_valid_replacements = [
                ("json_ece_zero", '"ece_max": 0.04', '"ece_max": 0', 0),
                ("json_ece_max", '"ece_max": 0.04', '"ece_max": 0.05', 0.05),
                (
                    "json_full_run_60",
                    '"full_run_max_seconds": 60',
                    '"full_run_max_seconds": 60',
                    60,
                ),
            ]
            for label, old_tok, new_tok, expected_val in file_valid_replacements:
                cfg_text = base_json_text.replace(old_tok, new_tok, 1)
                cfg_file = tmp_path / f"{label}.json"
                cfg_file.write_text(cfg_text, encoding="utf-8")
                with self.subTest(file_case=label):
                    loaded_file_cfg = load_config(cfg_file, schema_dir=SCHEMAS_DIR)
                    if "ece" in label:
                        self.assertAlmostEqual(
                            loaded_file_cfg.shadow_mode.calibration_gate.ece_max,
                            expected_val,
                        )
                    else:
                        self.assertEqual(
                            loaded_file_cfg.latency_budget.full_run_max_seconds,
                            expected_val,
                        )

    def test_MCTS_S01_3_schema_check_matches_manifest_fixtures(self) -> None:
        _record_source(self, "MCTS_S01_3", "fixtures/manifest.json all 45 positive/negative fixtures")
        manifest_path = FIXTURES_DIR / "manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        entries = manifest["entries"]
        self.assertEqual(len(entries), 45)

        loaded_arch_schemas: Dict[str, Dict[str, Any]] = {}
        for name in arch_schemas.REQUIRED_SCHEMAS:
            loaded_arch_schemas[name] = json.loads(
                (SCHEMAS_DIR / f"{name}.schema.json").read_text(encoding="utf-8")
            )

        valid_choice_requests: Dict[str, Tuple[List[str], int]] = {}
        prepared: List[Tuple[Dict[str, Any], Any]] = []
        for entry in entries:
            doc = json.loads((FIXTURES_DIR / entry["path"]).read_text(encoding="utf-8"))
            prepared.append((entry, doc))
            if entry["valid"] and entry["schema"] == "system1-request" and doc.get("primitive") == "choice":
                req_id = doc.get("request_id")
                opts = doc.get("options", {})
                if isinstance(req_id, str) and isinstance(opts, dict):
                    valid_choice_requests[req_id] = (list(opts["candidates"]), int(opts["top_k"]))

        # AC-ASSERT: MCTS_S01_3 schema_check matches jsonschema_lite and manifest expectations on all 45 fixtures
        saw_ranked_topk_reject = False
        saw_applied_thresholds_reject = False
        for entry, doc in prepared:
            schema_name = entry["schema"]
            expected_valid = bool(entry["valid"])

            actual_errors = schema_check.validate_instance(
                doc,
                schema_name,
                schema_dir=SCHEMAS_DIR,
                include_semantics=True,
                choice_requests=valid_choice_requests,
                require_choice_request_match=expected_valid,
            )

            ref_errors = jsonschema_lite.validate(doc, loaded_arch_schemas[schema_name])
            if schema_name == "system1-request":
                ref_errors.extend(arch_schemas._check_system1_request_semantics(doc))
            elif schema_name == "system1-response":
                ref_errors.extend(
                    arch_schemas._check_system1_response_semantics(
                        doc,
                        choice_requests=valid_choice_requests,
                        require_choice_request_match=expected_valid,
                    )
                )
            elif schema_name == "trajectory":
                ref_errors.extend(arch_schemas._check_trajectory_semantics(doc))

            with self.subTest(fixture=entry["path"]):
                self.assertEqual(len(actual_errors) == 0, expected_valid)
                self.assertEqual(len(actual_errors) == 0, len(ref_errors) == 0)
                if not expected_valid:
                    expected_kw = entry["expected_keyword"]
                    self.assertIn(expected_kw, [err.keyword for err in actual_errors])
                    if expected_kw == "ranked_top_k":
                        saw_ranked_topk_reject = True
                    if expected_kw == "applied_thresholds":
                        saw_applied_thresholds_reject = True

        self.assertTrue(saw_ranked_topk_reject)
        self.assertTrue(saw_applied_thresholds_reject)

    def test_MCTS_S01_4_pyproject_declares_zero_runtime_dependencies(self) -> None:
        _record_source(self, "MCTS_S01_4", "pyproject.toml static TOML parsing")
        pyproject_path = REPO_ROOT / "pyproject.toml"
        self.assertTrue(pyproject_path.is_file(), "pyproject.toml must exist at repository root")
        parsed = _parse_pyproject_toml(pyproject_path.read_text(encoding="utf-8"))

        # AC-ASSERT: MCTS_S01_4 pyproject.toml declares requires-python >=3.9, dependencies = [], and src layout
        project = parsed.get("project", {})
        self.assertEqual(project.get("requires-python"), ">=3.9")
        self.assertEqual(project.get("dependencies"), [])
        pkg_find = parsed.get("tool.setuptools.packages.find", {})
        self.assertEqual(pkg_find.get("where"), ["src"])


if __name__ == "__main__":
    unittest.main()
