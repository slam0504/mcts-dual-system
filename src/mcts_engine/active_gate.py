from __future__ import annotations

import decimal
import hashlib
import json
import math
from dataclasses import dataclass
from decimal import ROUND_HALF_EVEN, Decimal, InvalidOperation
from fractions import Fraction
from typing import Any, Dict, List, Mapping, Optional, Tuple

from mcts_engine.config import MAX_ECE_THRESHOLD, EngineConfig
from mcts_engine.errors import ContractViolation

MAX_ACTIVE_ECE: float = MAX_ECE_THRESHOLD
MAX_ACTIVE_ABSTAIN_RATE: float = 0.35
REQUIRED_POST_FALLBACK_CALLS: int = 0
VERSION_TUPLE_FIELDS: Tuple[str, str, str] = (
    "model_version",
    "config_fingerprint",
    "dataset_fingerprint",
)

_DEC_ZERO = Decimal("0")
_DEC_ONE = Decimal("1")
_DEC_MAX_ECE = Decimal(str(MAX_ECE_THRESHOLD))
_DEC_MAX_ABSTAIN = Decimal(str(MAX_ACTIVE_ABSTAIN_RATE))
_DEC_QUANT = Decimal("1e-12")
_RATIO_TOLERANCE = Fraction(1, 1_000_000)
_MISSING = object()
_SCALAR_OR_SEQ_TYPES = (
    bool,
    int,
    float,
    Decimal,
    complex,
    str,
    bytes,
    bytearray,
    list,
    tuple,
    set,
    frozenset,
)


@dataclass(frozen=True)
class RuntimeVersionTuple:
    """Immutable three-part version binding for active-mode promotion checks."""

    model_version: str
    config_fingerprint: str
    dataset_fingerprint: str

    def as_tuple(self) -> Tuple[str, str, str]:
        """Return the raw three-string tuple for exact equality comparisons."""
        return (self.model_version, self.config_fingerprint, self.dataset_fingerprint)

    def to_dict(self) -> Dict[str, str]:
        """Return a JSON-serializable dictionary representation."""
        return {
            "model_version": self.model_version,
            "config_fingerprint": self.config_fingerprint,
            "dataset_fingerprint": self.dataset_fingerprint,
        }


@dataclass(frozen=True)
class ActiveGateDecision:
    """Structured pure-function decision returned by evaluate_active_gate."""

    allowed: bool
    reasons: Tuple[str, ...]
    current_tuple: Optional[RuntimeVersionTuple] = None
    ece: Optional[float] = None
    abstain_rate: Optional[float] = None
    post_fallback_calls: Optional[int] = None
    sample_count: Optional[int] = None


def _is_supported_container(obj: Any) -> bool:
    if obj is None:
        return False
    if isinstance(obj, Mapping):
        return True
    return not isinstance(obj, _SCALAR_OR_SEQ_TYPES)


def _read_field(obj: Any, name: str) -> Any:
    if isinstance(obj, Mapping):
        return obj[name] if name in obj else _MISSING
    return getattr(obj, name, _MISSING)


def _is_valid_token_str(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    if not value.strip() or value != value.strip():
        return False
    return not any(ord(ch) < 32 or ord(ch) == 127 for ch in value)


def _is_strict_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _parse_unit_interval_decimal(value: Any) -> Tuple[Optional[Decimal], Optional[str]]:
    """Parse a finite real number strictly in [0, 1] without float overflow or sNaN errors."""
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
        return None, "invalid_type"
    if isinstance(value, int):
        if value < 0 or value > 1:
            return None, "out_of_range"
        return Decimal(value), None
    if isinstance(value, float):
        if not math.isfinite(value):
            return None, "non_finite"
        try:
            dec = Decimal(str(value))
        except (InvalidOperation, ValueError, ArithmeticError, OverflowError):
            return None, "invalid_type"
    else:
        try:
            if value.is_snan() or not value.is_finite():
                return None, "non_finite"
            dec = value
        except (InvalidOperation, ValueError, ArithmeticError, OverflowError):
            return None, "non_finite"

    try:
        if not dec.is_finite():
            return None, "non_finite"
        if dec < _DEC_ZERO or dec > _DEC_ONE:
            return None, "out_of_range"
    except (InvalidOperation, ValueError, ArithmeticError, OverflowError):
        return None, "non_finite"
    return dec, None


def _decimal_to_bounded_float(value: Decimal) -> Optional[float]:
    try:
        if value == _DEC_ZERO:
            return 0.0
        result = float(value)
    except (OverflowError, ValueError, InvalidOperation):
        return None
    if not math.isfinite(result):
        return None
    return result


def _decimal_to_bounded_fraction(value: Decimal) -> Fraction:
    """Convert a unit-interval Decimal into a bounded-denominator Fraction safely."""
    if value == _DEC_ZERO:
        return Fraction(0)
    try:
        if value.adjusted() < -12:
            return Fraction(0)
        with decimal.localcontext() as ctx:
            ctx.prec = 40
            quantized = value.quantize(_DEC_QUANT, rounding=ROUND_HALF_EVEN)
        return Fraction(quantized)
    except (InvalidOperation, ValueError, ArithmeticError, OverflowError):
        return Fraction(0)


def compute_config_fingerprint(config: EngineConfig) -> str:
    """Compute a deterministic SHA-256 hex digest over canonical EngineConfig fields."""
    if not isinstance(config, EngineConfig):
        raise ContractViolation("config must be an EngineConfig instance")
    try:
        canonical = json.dumps(
            config.to_dict(),
            ensure_ascii=True,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise ContractViolation("engine config cannot be canonically hashed") from exc
    return hashlib.sha256(canonical).hexdigest()


def extract_version_tuple(
    obj: Any,
    label: str,
) -> Tuple[Optional[RuntimeVersionTuple], List[str]]:
    """Extract and validate a (model_version, config_fingerprint, dataset_fingerprint) triple."""
    if not _is_supported_container(obj):
        return None, [f"{label}_missing_or_invalid_type"]

    flat_values: Dict[str, Any] = {
        field: _read_field(obj, field) for field in VERSION_TUPLE_FIELDS
    }
    nested = _read_field(obj, "version_tuple")
    reasons: List[str] = []

    if nested is not _MISSING:
        if not _is_supported_container(nested):
            return None, [f"{label}_version_tuple_invalid_type"]
        nested_vals: Dict[str, str] = {}
        for field in VERSION_TUPLE_FIELDS:
            raw_nested = _read_field(nested, field)
            if not _is_valid_token_str(raw_nested):
                reasons.append(f"{label}_version_tuple_invalid_{field}")
            else:
                nested_vals[field] = raw_nested
            raw_flat = flat_values[field]
            if raw_flat is not _MISSING:
                if not _is_valid_token_str(raw_flat):
                    reasons.append(f"{label}_invalid_{field}")
                elif field in nested_vals and raw_flat != nested_vals[field]:
                    reasons.append(f"{label}_version_tuple_conflict_{field}")
        if reasons:
            return None, reasons
        return (
            RuntimeVersionTuple(
                model_version=nested_vals["model_version"],
                config_fingerprint=nested_vals["config_fingerprint"],
                dataset_fingerprint=nested_vals["dataset_fingerprint"],
            ),
            [],
        )

    validated_flat: Dict[str, str] = {}
    for field in VERSION_TUPLE_FIELDS:
        raw_val = flat_values[field]
        if raw_val is _MISSING:
            reasons.append(f"{label}_missing_{field}")
        elif not _is_valid_token_str(raw_val):
            reasons.append(f"{label}_invalid_{field}")
        else:
            validated_flat[field] = raw_val
    if reasons:
        return None, reasons
    return (
        RuntimeVersionTuple(
            model_version=validated_flat["model_version"],
            config_fingerprint=validated_flat["config_fingerprint"],
            dataset_fingerprint=validated_flat["dataset_fingerprint"],
        ),
        [],
    )


def _validate_abstain_fields(
    report: Any,
    effective_max_abstain: Optional[Decimal],
) -> Tuple[Optional[float], List[str]]:
    reasons: List[str] = []
    raw_rate = _read_field(report, "abstain_rate")
    raw_count = _read_field(report, "abstain_count")
    raw_denom = _read_field(report, "abstain_denominator")
    raw_total = _read_field(report, "abstain_total")

    rate_dec: Optional[Decimal] = None
    if raw_rate is not _MISSING:
        rate_dec, rate_err = _parse_unit_interval_decimal(raw_rate)
        if rate_err is not None:
            reasons.append(f"report_abstain_rate_{rate_err}")
        elif effective_max_abstain is not None and rate_dec is not None and rate_dec > effective_max_abstain:
            reasons.append("report_abstain_rate_exceeds_threshold")

    has_fraction_fields = (
        raw_count is not _MISSING
        or raw_denom is not _MISSING
        or raw_total is not _MISSING
    )
    resolved_count: Optional[int] = None
    resolved_denom: Optional[int] = None

    if has_fraction_fields:
        if raw_count is _MISSING:
            reasons.append("report_abstain_count_missing")
        elif not _is_strict_int(raw_count) or raw_count < 0:
            reasons.append("report_abstain_count_invalid")
        else:
            resolved_count = raw_count

        denom_candidates: List[int] = []
        if raw_denom is not _MISSING:
            if not _is_strict_int(raw_denom) or raw_denom <= 0:
                reasons.append("report_abstain_denominator_invalid")
            else:
                denom_candidates.append(raw_denom)
        if raw_total is not _MISSING:
            if not _is_strict_int(raw_total) or raw_total <= 0:
                reasons.append("report_abstain_total_invalid")
            else:
                denom_candidates.append(raw_total)

        if not denom_candidates and (raw_denom is _MISSING and raw_total is _MISSING):
            reasons.append("report_abstain_denominator_missing")
        elif len(denom_candidates) == 2 and denom_candidates[0] != denom_candidates[1]:
            reasons.append("report_abstain_denominator_conflict")
        elif denom_candidates:
            resolved_denom = denom_candidates[0]

        if resolved_count is not None and resolved_denom is not None:
            if resolved_count > resolved_denom:
                reasons.append("report_abstain_count_exceeds_denominator")
            else:
                ratio = Fraction(resolved_count, resolved_denom)
                if effective_max_abstain is not None and ratio > Fraction(effective_max_abstain):
                    reasons.append("report_abstain_ratio_exceeds_threshold")
                if rate_dec is not None:
                    rate_frac = _decimal_to_bounded_fraction(rate_dec)
                    if abs(rate_frac - ratio) > _RATIO_TOLERANCE:
                        reasons.append("report_abstain_rate_mismatch")
                elif raw_rate is _MISSING:
                    abstain_float = float(ratio) if math.isfinite(float(ratio)) else None
                    if not reasons:
                        return abstain_float, []

    if raw_rate is _MISSING and not has_fraction_fields:
        reasons.append("report_abstain_rate_missing")

    resolved_float = _decimal_to_bounded_float(rate_dec) if rate_dec is not None else None
    return resolved_float, reasons


def _validate_post_fallback_calls(report: Any) -> Tuple[Optional[int], List[str]]:
    reasons: List[str] = []
    raw_primary = _read_field(report, "post_fallback_calls")
    raw_alias = _read_field(report, "system1_calls_after_rollback")

    if raw_primary is _MISSING and raw_alias is _MISSING:
        return None, ["report_post_fallback_calls_missing"]

    values: List[int] = []
    for field_label, raw_val in (
        ("post_fallback_calls", raw_primary),
        ("system1_calls_after_rollback", raw_alias),
    ):
        if raw_val is _MISSING:
            continue
        if not _is_strict_int(raw_val):
            reasons.append(f"report_{field_label}_invalid_type")
        elif raw_val != REQUIRED_POST_FALLBACK_CALLS:
            reasons.append(f"report_{field_label}_nonzero")
        else:
            values.append(raw_val)

    return (0 if not reasons and values else None), reasons


def evaluate_active_gate(
    calibration_report: Any,
    approval_record: Any,
    current_tuple: Any,
    *,
    ece_max: Any = MAX_ACTIVE_ECE,
    max_abstain_rate: Any = MAX_ACTIVE_ABSTAIN_RATE,
) -> ActiveGateDecision:
    """Evaluate Contract C4 active-mode promotion eligibility as a pure function."""
    reasons: List[str] = []

    ece_limit_dec, ece_limit_err = _parse_unit_interval_decimal(ece_max)
    effective_ece_max: Optional[Decimal] = None
    if ece_limit_err is not None or ece_limit_dec is None:
        reasons.append(f"gate_ece_max_{ece_limit_err or 'invalid'}")
    else:
        effective_ece_max = min(ece_limit_dec, _DEC_MAX_ECE)

    abstain_limit_dec, abstain_limit_err = _parse_unit_interval_decimal(max_abstain_rate)
    effective_max_abstain: Optional[Decimal] = None
    if abstain_limit_err is not None or abstain_limit_dec is None:
        reasons.append(f"gate_max_abstain_rate_{abstain_limit_err or 'invalid'}")
    else:
        effective_max_abstain = min(abstain_limit_dec, _DEC_MAX_ABSTAIN)

    report_tuple: Optional[RuntimeVersionTuple] = None
    approval_tuple: Optional[RuntimeVersionTuple] = None
    resolved_current_tuple: Optional[RuntimeVersionTuple] = None

    if calibration_report is None:
        reasons.append("report_missing")
    elif not _is_supported_container(calibration_report):
        reasons.append("report_invalid_type")
    else:
        report_tuple, rep_vt_reasons = extract_version_tuple(calibration_report, "report")
        reasons.extend(rep_vt_reasons)

    if approval_record is None:
        reasons.append("approval_missing")
    elif not _is_supported_container(approval_record):
        reasons.append("approval_invalid_type")
    else:
        approval_tuple, app_vt_reasons = extract_version_tuple(approval_record, "approval")
        reasons.extend(app_vt_reasons)

    if current_tuple is None:
        reasons.append("current_tuple_missing")
    elif not _is_supported_container(current_tuple):
        reasons.append("current_tuple_invalid_type")
    else:
        resolved_current_tuple, cur_vt_reasons = extract_version_tuple(
            current_tuple, "current_tuple"
        )
        reasons.extend(cur_vt_reasons)

    if report_tuple is not None and approval_tuple is not None:
        if report_tuple.as_tuple() != approval_tuple.as_tuple():
            reasons.append("version_mismatch:report_vs_approval")
    if approval_tuple is not None and resolved_current_tuple is not None:
        if approval_tuple.as_tuple() != resolved_current_tuple.as_tuple():
            reasons.append("version_mismatch:approval_vs_current")
    if report_tuple is not None and resolved_current_tuple is not None:
        if report_tuple.as_tuple() != resolved_current_tuple.as_tuple():
            reasons.append("version_mismatch:report_vs_current")

    resolved_ece: Optional[float] = None
    resolved_abstain: Optional[float] = None
    resolved_post_fallback: Optional[int] = None
    resolved_sample_count: Optional[int] = None

    if _is_supported_container(calibration_report):
        raw_sample_count = _read_field(calibration_report, "sample_count")
        if raw_sample_count is _MISSING:
            reasons.append("report_sample_count_missing")
        elif not _is_strict_int(raw_sample_count) or raw_sample_count <= 0:
            reasons.append("report_sample_count_invalid")
        else:
            resolved_sample_count = raw_sample_count

        raw_ece = _read_field(calibration_report, "ece")
        if raw_ece is _MISSING:
            reasons.append("report_ece_missing")
        else:
            ece_dec, ece_err = _parse_unit_interval_decimal(raw_ece)
            if ece_err is not None or ece_dec is None:
                reasons.append(f"report_ece_{ece_err or 'invalid'}")
            else:
                resolved_ece = _decimal_to_bounded_float(ece_dec)
                if effective_ece_max is not None and ece_dec > effective_ece_max:
                    reasons.append("report_ece_exceeds_threshold")

        resolved_abstain, abstain_reasons = _validate_abstain_fields(
            calibration_report, effective_max_abstain
        )
        reasons.extend(abstain_reasons)

        resolved_post_fallback, post_fb_reasons = _validate_post_fallback_calls(
            calibration_report
        )
        reasons.extend(post_fb_reasons)

        raw_can_promote = _read_field(calibration_report, "can_promote")
        if raw_can_promote is not _MISSING and raw_can_promote is not True:
            reasons.append("report_can_promote_not_true")

        raw_recommendation = _read_field(calibration_report, "recommendation")
        if raw_recommendation is not _MISSING and (
            not isinstance(raw_recommendation, str) or raw_recommendation != "promote"
        ):
            reasons.append("report_recommendation_not_promote")

        raw_human_approved = _read_field(calibration_report, "human_approved")
        if raw_human_approved is not _MISSING and raw_human_approved is not True:
            reasons.append("report_human_approved_not_true")

    if _is_supported_container(approval_record):
        raw_approved = _read_field(approval_record, "approved")
        if raw_approved is _MISSING:
            reasons.append("approval_approved_missing")
        elif raw_approved is not True:
            reasons.append("approval_approved_not_true")

        raw_approved_by = _read_field(approval_record, "approved_by")
        if raw_approved_by is _MISSING:
            reasons.append("approval_approved_by_missing")
        elif not _is_valid_token_str(raw_approved_by):
            reasons.append("approval_approved_by_invalid")

        raw_approval_ref = _read_field(approval_record, "approval_ref")
        if raw_approval_ref is not _MISSING and not _is_valid_token_str(raw_approval_ref):
            reasons.append("approval_ref_invalid")

    return ActiveGateDecision(
        allowed=(len(reasons) == 0),
        reasons=tuple(reasons),
        current_tuple=resolved_current_tuple,
        ece=resolved_ece,
        abstain_rate=resolved_abstain,
        post_fallback_calls=resolved_post_fallback,
        sample_count=resolved_sample_count,
    )


def assert_active_gate(
    calibration_report: Any,
    approval_record: Any,
    current_tuple: Any,
    *,
    ece_max: Any = MAX_ACTIVE_ECE,
    max_abstain_rate: Any = MAX_ACTIVE_ABSTAIN_RATE,
) -> ActiveGateDecision:
    """Fail closed with ContractViolation unless active-mode gate checks all pass."""
    decision = evaluate_active_gate(
        calibration_report,
        approval_record,
        current_tuple,
        ece_max=ece_max,
        max_abstain_rate=max_abstain_rate,
    )
    if not decision.allowed:
        joined = ", ".join(decision.reasons)
        raise ContractViolation(f"active mode gate rejected: {joined}")
    return decision
