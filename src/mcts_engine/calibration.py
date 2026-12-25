from __future__ import annotations

import json
import math
import os
import stat
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from types import MappingProxyType
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Set, Tuple, Union

from mcts_engine import config as config_mod
from mcts_engine import overlay, shadow
from mcts_engine.config import EngineConfig
from mcts_engine.errors import ConfigError, ContractViolation, UnsafePrivatePath

DEFAULT_REPORT_REL_PATH = "calibration/calibration-report.json"
DEFAULT_NUM_BINS = 10
CALIBRATION_REPORT_SCHEMA_VERSION = 1

_DEC_ZERO = Decimal("0")
_DEC_ONE = Decimal("1")
_DEC_MAX_ECE = Decimal("0.05")
_MAX_INT_LITERAL_DIGITS = 32


@dataclass(frozen=True)
class CalibrationSample:
    """Validated immutable single calibration observation."""

    sample_id: str
    predicted_probability: float
    outcome_label: int


@dataclass(frozen=True)
class CalibrationReport:
    """Deterministic offline ECE calibration and promotion recommendation report."""

    schema_version: int
    sample_count: int
    num_bins: int
    ece: float
    ece_max: float
    human_approved: bool
    can_promote: bool
    recommendation: str
    safety_flags: Mapping[str, bool]

    def to_dict(self) -> Dict[str, Any]:
        """Convert report into a plain JSON-serializable dictionary."""
        return {
            "schema_version": self.schema_version,
            "sample_count": self.sample_count,
            "num_bins": self.num_bins,
            "ece": self.ece,
            "ece_max": self.ece_max,
            "human_approved": self.human_approved,
            "can_promote": self.can_promote,
            "recommendation": self.recommendation,
            "safety_flags": dict(self.safety_flags),
        }

    def to_bytes(self) -> bytes:
        """Serialize report deterministically as UTF-8 JSON bytes."""
        return (
            json.dumps(
                self.to_dict(),
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
                allow_nan=False,
            ).encode("utf-8")
            + b"\n"
        )


@dataclass(frozen=True)
class CalibrationWriteOutcome:
    """Result of evaluating and atomically writing a private calibration report."""

    report: CalibrationReport
    private_dir: Path
    output_path: Path


def _reject_nonfinite(literal: str) -> Any:
    raise ValueError(f"non-finite JSON constant is not allowed: {literal}")


def _parse_json_int(literal: str) -> Union[int, Decimal]:
    digits = literal[1:] if literal.startswith("-") else literal
    if len(digits) > _MAX_INT_LITERAL_DIGITS:
        return Decimal(literal)
    return int(literal)


def _parse_strict_json(raw_text: str, *, source_label: str) -> Any:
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
            parse_float=Decimal,
            parse_int=_parse_json_int,
        )
    except (json.JSONDecodeError, ValueError, ArithmeticError, RecursionError) as exc:
        raise ContractViolation(f"invalid JSON in {source_label}: {exc}") from exc

    if duplicates:
        dup_list = ", ".join(sorted(set(duplicates)))
        raise ContractViolation(
            f"duplicate JSON object key(s) in {source_label}: {dup_list}"
        )
    return parsed


def _read_regular_non_symlink_text(path: Union[str, Path], *, label: str) -> str:
    if not isinstance(path, (str, Path)):
        raise ContractViolation(f"{label} must be a str or Path")
    if isinstance(path, str) and not path.strip():
        raise ContractViolation(f"{label} must not be empty")
    candidate = Path(path)
    try:
        st = os.lstat(str(candidate))
    except (OSError, ValueError) as exc:
        raise ContractViolation(f"unable to access {label}: {exc}") from exc
    if stat.S_ISLNK(st.st_mode):
        raise ContractViolation(f"symlink is forbidden for {label}")
    if not stat.S_ISREG(st.st_mode):
        raise ContractViolation(f"{label} must be a regular file")

    open_flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(str(candidate), open_flags)
    except (OSError, ValueError) as exc:
        raise ContractViolation(f"unable to open {label} safely: {exc}") from exc

    chunks: List[bytes] = []
    try:
        fst = os.fstat(fd)
        if stat.S_ISLNK(fst.st_mode) or not stat.S_ISREG(fst.st_mode):
            raise ContractViolation(f"{label} changed to non-regular file")
        while True:
            block = os.read(fd, 65536)
            if not block:
                break
            chunks.append(block)
    except OSError as exc:
        raise ContractViolation(f"unable to read {label}: {exc}") from exc
    finally:
        try:
            os.close(fd)
        except OSError:
            pass

    raw_bytes = b"".join(chunks)
    try:
        raw_text = raw_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ContractViolation(f"{label} must be valid UTF-8: {exc}") from exc

    if not raw_text.strip():
        raise ContractViolation(f"{label} must not be empty")
    return raw_text


def _validate_sample_id(value: Any, *, context: str = "sample_id") -> str:
    if not isinstance(value, str) or not value or value != value.strip():
        raise ContractViolation(
            f"{context} must be a non-empty string without surrounding whitespace"
        )
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
        raise ContractViolation(f"{context} must not contain control characters")
    return value


def _validate_binary_label(value: Any, *, context: str = "outcome_label") -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value not in (0, 1):
        raise ContractViolation(
            f"{context} must be a strict integer 0 or 1, got {value!r}"
        )
    return value


def _to_exact_decimal(value: Any, *, field_name: str) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
        raise ContractViolation(
            f"{field_name} must be a finite int, float, or Decimal, got {value!r}"
        )
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ContractViolation(f"{field_name} must be finite, got {value!r}")
        return value
    if isinstance(value, int):
        return Decimal(value)
    if not math.isfinite(value):
        raise ContractViolation(f"{field_name} must be finite, got {value!r}")
    return Decimal(str(value))


def _validate_probability(value: Any, *, sample_id: str) -> Decimal:
    prob_dec = _to_exact_decimal(
        value,
        field_name=f"predicted_probability for {sample_id!r}",
    )
    if prob_dec < _DEC_ZERO or prob_dec > _DEC_ONE:
        raise ContractViolation(
            f"predicted_probability for {sample_id!r} must be within [0, 1], got {value!r}"
        )
    return prob_dec


def _validate_ece_max_value(value: Any) -> float:
    ece_dec = _to_exact_decimal(value, field_name="ece_max")
    if ece_dec < _DEC_ZERO or ece_dec > _DEC_MAX_ECE:
        raise ContractViolation(
            f"ece_max must be within [0, 0.05], got {value!r}"
        )
    return float(ece_dec)


def _resolve_effective_ece_max(
    config: Optional[Union[EngineConfig, str, Path]],
    ece_max: Optional[Union[int, float, Decimal]],
) -> float:
    if config is not None and ece_max is not None:
        raise ContractViolation("config and ece_max cannot both be specified")
    if config is not None:
        if isinstance(config, EngineConfig):
            loaded_cfg = config
        elif isinstance(config, (str, Path)):
            if isinstance(config, str) and not config.strip():
                raise ContractViolation("config path must not be empty")
            try:
                loaded_cfg = config_mod.load_config(Path(config))
            except (ConfigError, OSError, ValueError) as exc:
                raise ContractViolation(f"invalid engine config: {exc}") from exc
        else:
            raise ContractViolation(
                "config must be an EngineConfig instance or config file path"
            )

        sm = loaded_cfg.shadow_mode
        if sm.mode != "shadow":
            raise ContractViolation(
                f"calibration requires shadow_mode.mode == 'shadow', got {sm.mode!r}"
            )
        if (
            sm.shadow_only is not True
            or sm.enables_l1_traffic is not False
            or sm.decision_applied is not False
            or sm.finding_c_permitted is not False
        ):
            raise ContractViolation(
                "shadow_mode safety flags violate shadow-only invariants"
            )
        return _validate_ece_max_value(sm.calibration_gate.ece_max)

    if ece_max is not None:
        return _validate_ece_max_value(ece_max)
    return _validate_ece_max_value(shadow.MAX_ECE_CEILING)


def _parse_jsonl_dicts(raw_text: str, *, label: str) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for lineno, line in enumerate(raw_text.splitlines(), start=1):
        if not line.strip():
            continue
        item = _parse_strict_json(line, source_label=f"{label} line {lineno}")
        if not isinstance(item, dict):
            raise ContractViolation(
                f"{label} line {lineno} must be a JSON object"
            )
        rows.append(item)
    if not rows:
        raise ContractViolation(f"{label} must contain at least one JSON object")
    return rows


def load_observations_file(path: Union[str, Path]) -> List[Dict[str, Any]]:
    """Load calibration observations from a JSON array, wrapper object, or JSONL file."""
    raw_text = _read_regular_non_symlink_text(path, label="observations_file")
    non_empty_lines = [line for line in raw_text.splitlines() if line.strip()]

    try:
        parsed = _parse_strict_json(raw_text, source_label="observations_file")
    except ContractViolation:
        if raw_text.lstrip().startswith("["):
            raise
        return _parse_jsonl_dicts(raw_text, label="observations_file")

    if isinstance(parsed, list):
        if not parsed:
            raise ContractViolation("observations_file array must not be empty")
        out: List[Dict[str, Any]] = []
        for idx, item in enumerate(parsed):
            if not isinstance(item, dict):
                raise ContractViolation(
                    f"observations_file item {idx} must be a JSON object"
                )
            out.append(item)
        return out

    if isinstance(parsed, dict):
        if "observations" in parsed:
            obs_val = parsed["observations"]
            if not isinstance(obs_val, list) or not obs_val:
                raise ContractViolation(
                    "observations_file 'observations' field must be a non-empty JSON array"
                )
            out = []
            for idx, item in enumerate(obs_val):
                if not isinstance(item, dict):
                    raise ContractViolation(
                        f"observations_file item {idx} must be a JSON object"
                    )
                out.append(item)
            return out
        if len(non_empty_lines) == 1 and parsed:
            return [parsed]
        raise ContractViolation(
            "observations_file JSON object must contain a non-empty 'observations' list"
        )

    raise ContractViolation(
        "observations_file must be a JSON array, {'observations': [...]}, or JSONL objects"
    )


def _extract_label_rows(
    rows: Sequence[Mapping[str, Any]],
    *,
    label: str,
) -> Dict[str, int]:
    if not rows:
        raise ContractViolation(f"{label} must not be empty")
    result: Dict[str, int] = {}
    for idx, item in enumerate(rows):
        if not isinstance(item, Mapping):
            raise ContractViolation(f"{label} item {idx} must be a mapping")
        if "sample_id" not in item or "outcome_label" not in item:
            raise ContractViolation(
                f"{label} item {idx} must include 'sample_id' and 'outcome_label'"
            )
        sid = _validate_sample_id(item["sample_id"], context=f"{label}[{idx}].sample_id")
        if sid in result:
            raise ContractViolation(f"duplicate sample_id in {label}: {sid!r}")
        lbl = _validate_binary_label(
            item["outcome_label"],
            context=f"{label}[{idx}].outcome_label",
        )
        result[sid] = lbl
    return result


def _extract_label_mapping(
    mapping: Mapping[str, Any],
    *,
    label: str,
) -> Dict[str, int]:
    if not mapping:
        raise ContractViolation(f"{label} mapping must not be empty")
    result: Dict[str, int] = {}
    for raw_sid, raw_lbl in mapping.items():
        sid = _validate_sample_id(raw_sid, context=f"{label} key")
        if sid in result:
            raise ContractViolation(f"duplicate sample_id in {label}: {sid!r}")
        result[sid] = _validate_binary_label(
            raw_lbl,
            context=f"{label}[{sid!r}]",
        )
    return result


def load_labels_file(path: Union[str, Path]) -> Dict[str, int]:
    """Load external binary ground-truth labels from mapping, array, or JSONL file."""
    raw_text = _read_regular_non_symlink_text(path, label="labels_file")
    non_empty_lines = [line for line in raw_text.splitlines() if line.strip()]

    try:
        parsed = _parse_strict_json(raw_text, source_label="labels_file")
    except ContractViolation:
        if raw_text.lstrip().startswith("["):
            raise
        rows = _parse_jsonl_dicts(raw_text, label="labels_file")
        return _extract_label_rows(rows, label="labels_file")

    if isinstance(parsed, list):
        return _extract_label_rows(parsed, label="labels_file")

    if isinstance(parsed, dict):
        if not parsed:
            raise ContractViolation("labels_file must not be empty")
        if (
            len(non_empty_lines) == 1
            and "sample_id" in parsed
            and "outcome_label" in parsed
            and isinstance(parsed["sample_id"], str)
        ):
            return _extract_label_rows([parsed], label="labels_file")
        return _extract_label_mapping(parsed, label="labels_file")

    raise ContractViolation(
        "labels_file must be a JSON object mapping, JSON array, or JSONL records"
    )


def _normalize_observations(
    observations: Union[str, Path, Sequence[Mapping[str, Any]]],
) -> List[Mapping[str, Any]]:
    if isinstance(observations, (str, Path)):
        return load_observations_file(observations)
    if isinstance(observations, (bytes, bytearray, Mapping)) or not isinstance(
        observations, Sequence
    ):
        raise ContractViolation(
            "observations must be a file path or a non-mapping Sequence of mappings"
        )
    if not observations:
        raise ContractViolation("observations must not be empty")
    normalized: List[Mapping[str, Any]] = []
    for idx, item in enumerate(observations):
        if not isinstance(item, Mapping):
            raise ContractViolation(f"observation at index {idx} must be a mapping")
        normalized.append(item)
    return normalized


def _normalize_labels(
    labels: Optional[
        Union[str, Path, Mapping[str, Any], Sequence[Mapping[str, Any]]]
    ],
) -> Optional[Dict[str, int]]:
    if labels is None:
        return None
    if isinstance(labels, (str, Path)):
        return load_labels_file(labels)
    if isinstance(labels, Mapping):
        return _extract_label_mapping(labels, label="labels")
    if isinstance(labels, (bytes, bytearray)) or not isinstance(labels, Sequence):
        raise ContractViolation(
            "labels must be None, a file path, a mapping, or a sequence of label records"
        )
    return _extract_label_rows(labels, label="labels")


def evaluate_calibration(
    observations: Union[str, Path, Sequence[Mapping[str, Any]]],
    *,
    labels: Optional[
        Union[str, Path, Mapping[str, Any], Sequence[Mapping[str, Any]]]
    ] = None,
    config: Optional[Union[EngineConfig, str, Path]] = None,
    ece_max: Optional[Union[int, float, Decimal]] = None,
    human_approved: bool = False,
    num_bins: int = DEFAULT_NUM_BINS,
) -> CalibrationReport:
    """Evaluate offline ECE calibration and promotion recommendation fail-closed."""
    if not isinstance(human_approved, bool):
        raise ContractViolation(
            f"human_approved must be a bool, got {human_approved!r}"
        )
    if isinstance(num_bins, bool) or not isinstance(num_bins, int) or num_bins < 1:
        raise ContractViolation(
            f"num_bins must be an integer >= 1, got {num_bins!r}"
        )

    effective_ece_max = _resolve_effective_ece_max(config, ece_max)
    obs_rows = _normalize_observations(observations)
    labels_map = _normalize_labels(labels)

    seen_ids: Set[str] = set()
    validated_entries: List[Tuple[str, Decimal, int, CalibrationSample]] = []

    for idx, obs in enumerate(obs_rows):
        if "sample_id" not in obs:
            raise ContractViolation(f"observation at index {idx} is missing 'sample_id'")
        sid = _validate_sample_id(obs["sample_id"], context=f"observations[{idx}].sample_id")
        if sid in seen_ids:
            raise ContractViolation(f"duplicate sample_id in observations: {sid!r}")
        seen_ids.add(sid)

        if "predicted_probability" not in obs:
            raise ContractViolation(
                f"observation {sid!r} is missing 'predicted_probability'"
            )
        prob_dec = _validate_probability(obs["predicted_probability"], sample_id=sid)

        if labels_map is None:
            if "outcome_label" not in obs or obs["outcome_label"] is None:
                raise ContractViolation(
                    f"observation {sid!r} is missing independent 'outcome_label'"
                )
            final_label = _validate_binary_label(
                obs["outcome_label"],
                context=f"outcome_label for {sid!r}",
            )
        else:
            if sid not in labels_map:
                raise ContractViolation(
                    f"missing external ground-truth label for sample_id {sid!r}"
                )
            ext_label = labels_map[sid]
            if "outcome_label" in obs and obs["outcome_label"] is not None:
                inline_label = _validate_binary_label(
                    obs["outcome_label"],
                    context=f"outcome_label for {sid!r}",
                )
                if inline_label != ext_label:
                    raise ContractViolation(
                        f"contradictory outcome_label for sample_id {sid!r}: "
                        f"observation={inline_label}, external={ext_label}"
                    )
            final_label = ext_label

        sample = CalibrationSample(
            sample_id=sid,
            predicted_probability=float(prob_dec),
            outcome_label=final_label,
        )
        validated_entries.append((sid, prob_dec, final_label, sample))

    validated_entries.sort(key=lambda entry: entry[0])
    prob_decimals = [entry[1] for entry in validated_entries]
    int_labels = [entry[2] for entry in validated_entries]

    ece = shadow.compute_ece(prob_decimals, int_labels, num_bins=num_bins)
    gate = shadow.ShadowGate(
        mode="shadow",
        ece_max=effective_ece_max,
        num_bins=num_bins,
    )
    can_promote = gate.can_promote(ece, human_approved=human_approved)
    recommendation = "promote" if can_promote else "hold"

    return CalibrationReport(
        schema_version=CALIBRATION_REPORT_SCHEMA_VERSION,
        sample_count=len(validated_entries),
        num_bins=num_bins,
        ece=ece,
        ece_max=effective_ece_max,
        human_approved=human_approved,
        can_promote=can_promote,
        recommendation=recommendation,
        safety_flags=MappingProxyType(dict(shadow.FIXED_SHADOW_FLAGS)),
    )


def _prepare_private_target(
    repo_root: Union[str, Path],
    output_rel_path: Union[str, Path],
    *,
    env: Optional[Mapping[str, str]],
    private_dir_env: str,
) -> Tuple[Path, Path]:
    private_dir = overlay.require_private_dir(
        repo_root,
        env=env,
        env_var=private_dir_env,
    )
    clean_rel = overlay.validate_relative_private_path(output_rel_path)
    resolved_target = overlay.resolve_private_file_path(private_dir, clean_rel)
    if os.path.lexists(str(resolved_target)):
        raise UnsafePrivatePath(
            f"target private file {clean_rel.as_posix()!r} already exists; refusing to overwrite existing data"
        )
    return private_dir, clean_rel


def write_calibration_report(
    repo_root: Union[str, Path],
    report: CalibrationReport,
    *,
    output_rel_path: Union[str, Path] = DEFAULT_REPORT_REL_PATH,
    env: Optional[Mapping[str, str]] = None,
    private_dir_env: str = overlay.PRIVATE_DIR_ENV,
    before_open_hook: Optional[Callable[[Path], None]] = None,
    before_write_hook: Optional[Callable[[Path], None]] = None,
    before_replace_hook: Optional[Callable[[Path], None]] = None,
    before_commit_hook: Optional[Callable[[Path], None]] = None,
) -> CalibrationWriteOutcome:
    """Atomically write an evaluated calibration report inside the private directory."""
    private_dir, clean_rel = _prepare_private_target(
        repo_root,
        output_rel_path,
        env=env,
        private_dir_env=private_dir_env,
    )
    if not isinstance(report, CalibrationReport):
        raise ContractViolation("report must be a CalibrationReport instance")
    output_path = overlay.atomic_write_private_bytes(
        private_dir,
        clean_rel,
        report.to_bytes(),
        before_open_hook=before_open_hook,
        before_write_hook=before_write_hook,
        before_replace_hook=before_replace_hook,
        before_commit_hook=before_commit_hook,
    )
    return CalibrationWriteOutcome(
        report=report,
        private_dir=private_dir,
        output_path=output_path,
    )


def run_batch_calibration(
    repo_root: Union[str, Path],
    observations: Union[str, Path, Sequence[Mapping[str, Any]]],
    *,
    labels: Optional[
        Union[str, Path, Mapping[str, Any], Sequence[Mapping[str, Any]]]
    ] = None,
    output_rel_path: Union[str, Path] = DEFAULT_REPORT_REL_PATH,
    config: Optional[Union[EngineConfig, str, Path]] = None,
    ece_max: Optional[Union[int, float, Decimal]] = None,
    human_approved: bool = False,
    num_bins: int = DEFAULT_NUM_BINS,
    env: Optional[Mapping[str, str]] = None,
    private_dir_env: str = overlay.PRIVATE_DIR_ENV,
    before_open_hook: Optional[Callable[[Path], None]] = None,
    before_write_hook: Optional[Callable[[Path], None]] = None,
    before_replace_hook: Optional[Callable[[Path], None]] = None,
    before_commit_hook: Optional[Callable[[Path], None]] = None,
) -> CalibrationWriteOutcome:
    """Validate private overlay first, evaluate calibration in memory, and write atomically."""
    private_dir, clean_rel = _prepare_private_target(
        repo_root,
        output_rel_path,
        env=env,
        private_dir_env=private_dir_env,
    )
    report = evaluate_calibration(
        observations,
        labels=labels,
        config=config,
        ece_max=ece_max,
        human_approved=human_approved,
        num_bins=num_bins,
    )
    output_path = overlay.atomic_write_private_bytes(
        private_dir,
        clean_rel,
        report.to_bytes(),
        before_open_hook=before_open_hook,
        before_write_hook=before_write_hook,
        before_replace_hook=before_replace_hook,
        before_commit_hook=before_commit_hook,
    )
    return CalibrationWriteOutcome(
        report=report,
        private_dir=private_dir,
        output_path=output_path,
    )
