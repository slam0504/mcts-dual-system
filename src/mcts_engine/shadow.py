from __future__ import annotations

import math
from dataclasses import dataclass
from decimal import Decimal
from types import MappingProxyType
from typing import Any, Dict, FrozenSet, Mapping, Optional, Sequence, Union

from mcts_engine.config import EngineConfig
from mcts_engine.errors import ConfigError, ContractViolation

MAX_ECE_CEILING = 0.05
_MISSING = object()
VALID_SHADOW_MODES: FrozenSet[str] = frozenset({"shadow", "active", "l2_only"})
FIXED_SHADOW_FLAGS: Mapping[str, bool] = MappingProxyType(
    {
        "shadow_only": True,
        "enables_l1_traffic": False,
        "decision_applied": False,
        "finding_c_permitted": False,
    }
)


@dataclass(frozen=True)
class ShadowSafetyFlags:
    """Immutable safety flag snapshot for an engine operating mode."""

    mode: str
    shadow_only: bool
    enables_l1_traffic: bool
    decision_applied: bool
    finding_c_permitted: bool

    def to_dict(self) -> Dict[str, bool]:
        """Return the four boolean safety flags as a plain dictionary."""
        return {
            "shadow_only": self.shadow_only,
            "enables_l1_traffic": self.enables_l1_traffic,
            "decision_applied": self.decision_applied,
            "finding_c_permitted": self.finding_c_permitted,
        }


def _safe_repr(value: Any) -> str:
    """Format value via repr(), falling back to its type name if repr() fails."""
    try:
        return repr(value)
    except Exception:
        return f"<{type(value).__name__}>"


def _validate_ece_threshold(ece_max: Any) -> float:
    if isinstance(ece_max, bool) or not isinstance(ece_max, (int, float, Decimal)):
        raise ConfigError(f"ece_max must be a finite real number, got {ece_max!r}")
    value = float(ece_max)
    if not math.isfinite(value) or value < 0.0:
        raise ConfigError(f"ece_max must be finite and >= 0.0, got {ece_max!r}")
    return min(value, MAX_ECE_CEILING)


def _validate_num_bins(num_bins: Any) -> int:
    if isinstance(num_bins, bool) or not isinstance(num_bins, int) or num_bins < 1:
        raise ConfigError(f"num_bins must be an integer >= 1, got {num_bins!r}")
    return num_bins


def _validate_probability_sequence(
    probabilities: Any,
    labels: Any,
) -> int:
    if isinstance(probabilities, (str, bytes, bytearray)) or not isinstance(
        probabilities, Sequence
    ):
        raise ContractViolation("probabilities must be a non-string Sequence")
    if isinstance(labels, (str, bytes, bytearray)) or not isinstance(labels, Sequence):
        raise ContractViolation("labels must be a non-string Sequence")
    n = len(probabilities)
    if n == 0:
        raise ContractViolation("probabilities and labels must be non-empty")
    if len(labels) != n:
        raise ContractViolation(
            f"probabilities length ({n}) must match labels length ({len(labels)})"
        )
    return n


def _validate_probability(prob: Any) -> Decimal:
    if isinstance(prob, bool) or not isinstance(prob, (int, float, Decimal)):
        raise ContractViolation(f"probability must be a finite number, got {prob!r}")
    prob_f = float(prob)
    if not math.isfinite(prob_f) or prob_f < 0.0 or prob_f > 1.0:
        raise ContractViolation(
            f"probability must be finite and within [0.0, 1.0], got {prob!r}"
        )
    if isinstance(prob, Decimal):
        return prob
    if isinstance(prob, int):
        return Decimal(prob)
    return Decimal(str(prob_f))


def _validate_binary_label(label: Any) -> int:
    if isinstance(label, bool):
        return 1 if label else 0
    if isinstance(label, int) and label in (0, 1):
        return label
    raise ContractViolation(f"label must be bool or integer 0/1, got {label!r}")


def compute_ece(
    probabilities: Sequence[float],
    labels: Sequence[Union[int, bool]],
    *,
    num_bins: int = 10,
) -> float:
    """Compute equal-width binned Expected Calibration Error over [0.0, 1.0]."""
    bins = _validate_num_bins(num_bins)
    n = _validate_probability_sequence(probabilities, labels)

    bin_counts = [0] * bins
    bin_positives = [0] * bins
    bin_conf_sums = [Decimal(0)] * bins

    for prob, label in zip(probabilities, labels):
        prob_dec = _validate_probability(prob)
        y = _validate_binary_label(label)
        bin_idx = min(bins - 1, int(prob_dec * bins))
        bin_counts[bin_idx] += 1
        bin_positives[bin_idx] += y
        bin_conf_sums[bin_idx] += prob_dec

    total_abs_diff = Decimal(0)
    for idx in range(bins):
        if bin_counts[idx] == 0:
            continue
        total_abs_diff += abs(Decimal(bin_positives[idx]) - bin_conf_sums[idx])
    return float(total_abs_diff / Decimal(n))


class ShadowGate:
    """Enforces Shadow Mode safety flags, ECE calibration gate, and promotion checks."""

    def __init__(
        self,
        mode: str = "shadow",
        *,
        ece_max: float = MAX_ECE_CEILING,
        num_bins: int = 10,
    ) -> None:
        if not isinstance(mode, str) or mode not in VALID_SHADOW_MODES:
            raise ConfigError(
                f"mode must be one of {sorted(VALID_SHADOW_MODES)}, got {mode!r}"
            )
        self._mode = mode
        self._ece_max = _validate_ece_threshold(ece_max)
        self._num_bins = _validate_num_bins(num_bins)

    @classmethod
    def from_config(
        cls,
        config: EngineConfig,
        *,
        num_bins: int = 10,
    ) -> ShadowGate:
        """Build a ShadowGate from a validated EngineConfig."""
        if not isinstance(config, EngineConfig):
            raise ContractViolation("config must be an EngineConfig instance")
        return cls(
            mode=config.shadow_mode.mode,
            ece_max=config.shadow_mode.calibration_gate.ece_max,
            num_bins=num_bins,
        )

    @property
    def mode(self) -> str:
        """Return the configured operating mode."""
        return self._mode

    @property
    def ece_max(self) -> float:
        """Return the clamped maximum ECE threshold."""
        return self._ece_max

    @property
    def num_bins(self) -> int:
        """Return the default number of equal-width calibration bins."""
        return self._num_bins

    def safety_flags(self) -> ShadowSafetyFlags:
        """Return immutable safety flags locked according to the configured mode."""
        if self._mode == "shadow":
            return ShadowSafetyFlags(
                mode="shadow",
                shadow_only=bool(FIXED_SHADOW_FLAGS["shadow_only"]),
                enables_l1_traffic=bool(FIXED_SHADOW_FLAGS["enables_l1_traffic"]),
                decision_applied=bool(FIXED_SHADOW_FLAGS["decision_applied"]),
                finding_c_permitted=bool(FIXED_SHADOW_FLAGS["finding_c_permitted"]),
            )
        if self._mode == "l2_only":
            return ShadowSafetyFlags(
                mode="l2_only",
                shadow_only=False,
                enables_l1_traffic=False,
                decision_applied=False,
                finding_c_permitted=False,
            )
        return ShadowSafetyFlags(
            mode="active",
            shadow_only=False,
            enables_l1_traffic=True,
            decision_applied=True,
            finding_c_permitted=False,
        )

    def flags_dict(self) -> Dict[str, bool]:
        """Return the four safety flags as a plain dictionary."""
        return self.safety_flags().to_dict()

    def compute_ece(
        self,
        probabilities: Sequence[float],
        labels: Sequence[Union[int, bool]],
        *,
        num_bins: Optional[int] = None,
    ) -> float:
        """Compute binned Expected Calibration Error using the gate's bin count by default."""
        bins = self._num_bins if num_bins is None else _validate_num_bins(num_bins)
        return compute_ece(probabilities, labels, num_bins=bins)

    def can_promote(
        self,
        ece: float,
        human_approved: bool = False,
    ) -> bool:
        """Recommend promotion only when ece <= ece_max and human_approved is True."""
        if isinstance(ece, bool) or not isinstance(ece, (int, float, Decimal)):
            raise ContractViolation(f"ece must be a finite number, got {_safe_repr(ece)}")
        try:
            ece_f = float(ece)
        except (OverflowError, ValueError, TypeError) as exc:
            raise ContractViolation(
                f"ece must be finite and within [0.0, 1.0], got {_safe_repr(ece)}"
            ) from exc
        if not math.isfinite(ece_f) or ece_f < 0.0 or ece_f > 1.0:
            raise ContractViolation(
                f"ece must be finite and within [0.0, 1.0], got {_safe_repr(ece)}"
            )
        if not isinstance(human_approved, bool):
            raise ContractViolation(
                f"human_approved must be a bool, got {_safe_repr(human_approved)}"
            )
        return ece_f <= self._ece_max and human_approved is True

    def assert_active_promotion(self, report: Any) -> None:
        """Fail closed unless active mode is backed by a verified promotion report."""
        if self._mode != "active":
            return
        if report is None:
            raise ContractViolation(
                "active mode requires a verified calibration promotion report"
            )

        def _read_field(name: str) -> Any:
            if isinstance(report, Mapping):
                return report[name] if name in report else _MISSING
            return getattr(report, name, _MISSING)

        sample_count = _read_field("sample_count")
        if sample_count is _MISSING:
            raise ContractViolation("promotion report is missing 'sample_count'")
        if (
            isinstance(sample_count, bool)
            or not isinstance(sample_count, int)
            or sample_count < 1
        ):
            raise ContractViolation(
                f"promotion report 'sample_count' must be an int >= 1, got {_safe_repr(sample_count)}"
            )

        human_approved = _read_field("human_approved")
        if human_approved is _MISSING:
            raise ContractViolation("promotion report is missing 'human_approved'")
        if human_approved is not True:
            raise ContractViolation(
                "promotion report 'human_approved' must be True to enter active mode"
            )

        ece = _read_field("ece")
        if ece is _MISSING:
            raise ContractViolation("promotion report is missing 'ece'")
        if not self.can_promote(ece, human_approved=True):
            raise ContractViolation(
                f"promotion report ECE {_safe_repr(ece)} exceeds gate ece_max {_safe_repr(self._ece_max)}"
            )

        can_promote_val = _read_field("can_promote")
        if can_promote_val is not _MISSING and can_promote_val is not True:
            raise ContractViolation(
                "promotion report 'can_promote' must be True when present"
            )

        recommendation_val = _read_field("recommendation")
        if recommendation_val is not _MISSING and (
            not isinstance(recommendation_val, str)
            or recommendation_val != "promote"
        ):
            raise ContractViolation(
                "promotion report 'recommendation' must be 'promote' when present"
            )
