from __future__ import annotations

import json
import os
import sys
import unittest
from pathlib import Path
from typing import Any, List, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
SCHEMAS_DIR = REPO_ROOT / "schemas"
FIXTURES_DIR = REPO_ROOT / "fixtures"

if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from mcts_engine.config import load_config
from mcts_engine.errors import ConfigError, ContractViolation
from mcts_engine.shadow import (
    FIXED_SHADOW_FLAGS,
    MAX_ECE_CEILING,
    ShadowGate,
    ShadowSafetyFlags,
    compute_ece,
)


def _record_source(test_case: unittest.TestCase, case_id: str, detail: str) -> None:
    run_dir = os.environ.get("AC_RUN_DIR")
    if not run_dir:
        return
    tid = "::".join(test_case.id().rsplit(".", 1))
    row = {"case": case_id, "test": tid, "mode": "fake", "detail": detail}
    with (Path(run_dir) / "data-sources.jsonl").open(
        "a", encoding="utf-8", newline="\n"
    ) as fh:
        fh.write(json.dumps(row, ensure_ascii=False) + "\n")


class ShadowGateTests(unittest.TestCase):
    """Acceptance tests for MCTS_S07_4 through MCTS_S07_6."""

    def test_MCTS_S07_4_shadow_mode_locks_all_four_safety_flags(self) -> None:
        _record_source(
            self,
            "MCTS_S07_4",
            "ShadowGate initialized from valid-shadow.json, valid-l2-only.json, and valid-active.json",
        )
        shadow_cfg = load_config(
            FIXTURES_DIR / "engine-config" / "valid-shadow.json",
            schema_dir=SCHEMAS_DIR,
        )
        gate = ShadowGate.from_config(shadow_cfg)
        self.assertEqual(gate.mode, "shadow")
        self.assertEqual(
            dict(FIXED_SHADOW_FLAGS),
            {
                "shadow_only": True,
                "enables_l1_traffic": False,
                "decision_applied": False,
                "finding_c_permitted": False,
            },
        )
        with self.assertRaises(TypeError):
            FIXED_SHADOW_FLAGS["shadow_only"] = False  # type: ignore[index]

        flags = gate.safety_flags()
        # AC-ASSERT: MCTS_S07_4 ShadowGate locks all four safety flags in shadow mode and never auto-switches to active
        self.assertIsInstance(flags, ShadowSafetyFlags)
        self.assertEqual(flags.mode, "shadow")
        self.assertTrue(flags.shadow_only)
        self.assertFalse(flags.enables_l1_traffic)
        self.assertFalse(flags.decision_applied)
        self.assertFalse(flags.finding_c_permitted)
        self.assertEqual(gate.flags_dict(), dict(FIXED_SHADOW_FLAGS))
        self.assertEqual(flags.to_dict(), dict(FIXED_SHADOW_FLAGS))

        # Passing calibration + human approval recommends promotion without mutating mode or flags.
        ece = gate.compute_ece([0.9] * 10, [1] * 9 + [0])
        self.assertEqual(ece, 0.0)
        self.assertTrue(gate.can_promote(ece, human_approved=True))
        self.assertEqual(gate.mode, "shadow")
        self.assertEqual(gate.flags_dict(), dict(FIXED_SHADOW_FLAGS))

        l2_cfg = load_config(
            FIXTURES_DIR / "engine-config" / "valid-l2-only.json",
            schema_dir=SCHEMAS_DIR,
        )
        l2_flags = ShadowGate.from_config(l2_cfg).safety_flags()
        self.assertFalse(l2_flags.shadow_only)
        self.assertFalse(l2_flags.enables_l1_traffic)
        self.assertFalse(l2_flags.decision_applied)
        self.assertFalse(l2_flags.finding_c_permitted)

        active_cfg = load_config(
            FIXTURES_DIR / "engine-config" / "valid-active.json",
            schema_dir=SCHEMAS_DIR,
        )
        active_flags = ShadowGate.from_config(active_cfg).safety_flags()
        self.assertFalse(active_flags.shadow_only)
        self.assertTrue(active_flags.enables_l1_traffic)
        self.assertTrue(active_flags.decision_applied)
        self.assertFalse(active_flags.finding_c_permitted)

    def test_MCTS_S07_5_ece_computation_respects_stricter_config_and_clamps_ceiling(
        self,
    ) -> None:
        _record_source(
            self,
            "MCTS_S07_5",
            "fixed probability and label samples across strict config, clamped ceiling, and invalid inputs",
        )
        self.assertEqual(MAX_ECE_CEILING, 0.05)

        strict_gate = ShadowGate("shadow", ece_max=0.03)
        self.assertEqual(strict_gate.ece_max, 0.03)
        ece_004 = strict_gate.compute_ece([0.84] * 10, [1] * 8 + [0] * 2)

        # AC-ASSERT: MCTS_S07_5 ShadowGate computes exact binned ECE, enforces stricter ece_max=0.03, and clamps 0.10 to 0.05
        self.assertEqual(ece_004, 0.04)
        self.assertFalse(strict_gate.can_promote(ece_004, human_approved=True))

        clamped_gate = ShadowGate("shadow", ece_max=0.10)
        self.assertEqual(clamped_gate.ece_max, 0.05)
        self.assertTrue(clamped_gate.can_promote(ece_004, human_approved=True))
        self.assertFalse(clamped_gate.can_promote(0.06, human_approved=True))

        ece_boundary = clamped_gate.compute_ece([0.85] * 10, [1] * 8 + [0] * 2)
        self.assertEqual(ece_boundary, 0.05)
        self.assertTrue(clamped_gate.can_promote(ece_boundary, human_approved=True))

        ece_perfect = compute_ece([1.0, 0.0, 1.0, 0.0], [True, False, 1, 0])
        self.assertEqual(ece_perfect, 0.0)

        ece_two_bins = compute_ece(
            [0.1] * 5 + [0.9] * 5,
            [0] * 5 + [1] * 4 + [0],
        )
        self.assertEqual(ece_two_bins, 0.1)

        with self.assertRaises(ConfigError):
            ShadowGate("shadow", ece_max=-0.01)
        with self.assertRaises(ConfigError):
            ShadowGate("shadow", ece_max=float("nan"))
        with self.assertRaises(ConfigError):
            ShadowGate("shadow", ece_max=float("inf"))
        with self.assertRaises(ConfigError):
            ShadowGate("shadow", ece_max=True)  # type: ignore[arg-type]
        with self.assertRaises(ConfigError):
            ShadowGate("invalid_mode")
        with self.assertRaises(ConfigError):
            ShadowGate("shadow", num_bins=0)
        with self.assertRaises(ConfigError):
            ShadowGate("shadow", num_bins=True)  # type: ignore[arg-type]
        with self.assertRaises(ContractViolation):
            ShadowGate.from_config("not-a-config")  # type: ignore[arg-type]

        invalid_samples: List[Tuple[Any, Any]] = [
            ([], []),
            ([0.5, 0.5], [1]),
            ("0.5", [1]),
            (b"0.5", [1]),
            ([1.1], [1]),
            ([-0.1], [0]),
            ([float("nan")], [1]),
            ([float("inf")], [1]),
            ([True], [1]),
            ([0.5], [2]),
            ([0.5], [-1]),
            ([0.5], [0.5]),
            ([0.5], ["1"]),
            ([0.5], [None]),
        ]
        for probs, labels in invalid_samples:
            with self.assertRaises(ContractViolation):
                clamped_gate.compute_ece(probs, labels)
        with self.assertRaises(ConfigError):
            clamped_gate.compute_ece([0.5], [1], num_bins=0)
        with self.assertRaises(ConfigError):
            compute_ece([0.5], [1], num_bins=True)  # type: ignore[arg-type]

    def test_MCTS_S07_6_promotion_requires_both_calibrated_ece_and_human_approval(
        self,
    ) -> None:
        _record_source(
            self,
            "MCTS_S07_6",
            "valid-shadow.json calibration gate paired with human_approved positive and negative cases",
        )
        shadow_cfg = load_config(
            FIXTURES_DIR / "engine-config" / "valid-shadow.json",
            schema_dir=SCHEMAS_DIR,
        )
        gate = ShadowGate.from_config(shadow_cfg)
        self.assertEqual(gate.ece_max, 0.04)

        truth_table = [
            (0.03, True, True),
            (0.04, True, True),
            (0.03, False, False),
            (0.04, False, False),
            (0.05, True, False),
            (0.05, False, False),
        ]
        for ece_val, approved, expected in truth_table:
            # AC-ASSERT: MCTS_S07_6 can_promote enforces both ece <= ece_max and human_approved=True
            self.assertIs(gate.can_promote(ece_val, approved), expected)
            self.assertIs(
                gate.can_promote(ece_val, human_approved=approved), expected
            )

        self.assertFalse(gate.can_promote(0.01))
        self.assertEqual(gate.mode, "shadow")
        self.assertEqual(gate.flags_dict(), dict(FIXED_SHADOW_FLAGS))

        for bad_approved in (1, 0, "yes", None):
            with self.assertRaises(ContractViolation):
                gate.can_promote(0.01, human_approved=bad_approved)  # type: ignore[arg-type]

        for bad_ece in (-0.01, 1.01, float("nan"), float("inf"), True):
            with self.assertRaises(ContractViolation):
                gate.can_promote(bad_ece, human_approved=True)  # type: ignore[arg-type]
