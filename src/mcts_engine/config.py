from __future__ import annotations

import ast
import builtins
import collections
import dataclasses
import enum
import functools
import importlib
import importlib.util
import io
import json
import math
import os
import sys
import sysconfig
import tokenize
import types
import typing
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import (
    Any,
    Callable,
    Dict,
    FrozenSet,
    Iterable,
    Iterator,
    List,
    Optional,
    Set,
    Tuple,
    Union,
)

from mcts_engine import schema_check
from mcts_engine.errors import ConfigError, ContractViolation

MAX_ECE_THRESHOLD = 0.05
MAX_PER_ROUND_MS = 2000
MAX_FULL_RUN_SECONDS = 60.0
MAX_ROLLBACK_EFFECT_SECONDS = 5.0

_DEC_ZERO = Decimal("0")
_DEC_ONE = Decimal("1")
_DEC_MAX_ECE = Decimal("0.05")
_DEC_MAX_PER_ROUND_MS = Decimal("2000")
_DEC_MAX_FULL_RUN_SECONDS = Decimal("60")
_DEC_MAX_ROLLBACK_EFFECT_SECONDS = Decimal("5")
_DEC_MIN_VIABILITY_FAIL = Decimal("0.05")
_DEC_MAX_VIABILITY_FAIL = Decimal("0.49")
_DEC_MIN_GOAL_REACHED = Decimal("0.51")
_DEC_MAX_GOAL_REACHED = Decimal("0.99")

_UNSET = object()

_STDLIB_IMPORT_DENYLIST: FrozenSet[str] = frozenset(
    {
        "antigravity",
        "this",
        "webbrowser",
        "tkinter",
        "turtle",
        "turtledemo",
        "idlelib",
        "curses",
        "pty",
        "tty",
        "test",
        "__main__",
    }
)
_TYPING_LIKE_MODULES: FrozenSet[str] = frozenset(
    {"typing", "typing_extensions", "types", "collections.abc"}
)
_TYPING_FACTORY_NAMES: FrozenSet[str] = frozenset(
    {"TypeVar", "NewType", "ParamSpec", "TypeVarTuple", "TypedDict", "NamedTuple"}
)
_TYPING_HELPER_FUNCTIONS: FrozenSet[str] = frozenset(
    {
        "abstractmethod",
        "assert_never",
        "assert_type",
        "cast",
        "clear_overloads",
        "dataclass_transform",
        "deprecated",
        "evaluate_forward_ref",
        "final",
        "get_args",
        "get_origin",
        "get_overloads",
        "get_protocol_members",
        "get_type_hints",
        "is_protocol",
        "is_typeddict",
        "no_type_check",
        "no_type_check_decorator",
        "overload",
        "override",
        "reveal_type",
        "runtime_checkable",
    }
)
_TYPING_NON_TYPE_CONSTS: FrozenSet[str] = frozenset(
    {"TYPE_CHECKING", "EXCLUDED_ATTRIBUTES"}
)
_PY310_TYPES_NAMES: FrozenSet[str] = frozenset(
    {"UnionType", "NoneType", "EllipsisType", "NotImplementedType"}
)


@dataclass(frozen=True)
class SearchConfig:
    """Search algorithm hyperparameters."""

    max_iterations: int
    ucb1_c: float
    top_k: int


@dataclass(frozen=True)
class EarlyStoppingConfig:
    """Noul early-stopping probability thresholds."""

    viability_fail_threshold: float
    goal_reached_threshold: float


@dataclass(frozen=True)
class System1Config:
    """System 1 model selection configuration."""

    model_id: str


@dataclass(frozen=True)
class LatencyBudgetConfig:
    """Per-round and full-run latency budgets."""

    per_round_ms: int
    full_run_max_seconds: float


@dataclass(frozen=True)
class FallbackConfig:
    """Fallback evaluator strategy configuration."""

    strategy: str


@dataclass(frozen=True)
class RollbackConfig:
    """Kill-switch rollback configuration."""

    env_var: str
    check_before_each_iteration: bool
    max_effect_seconds: float


@dataclass(frozen=True)
class CalibrationGateConfig:
    """Calibration gate threshold configuration."""

    ece_max: float


@dataclass(frozen=True)
class ShadowModeConfig:
    """Shadow mode operational flags and calibration gate."""

    mode: str
    shadow_only: bool
    enables_l1_traffic: bool
    decision_applied: bool
    finding_c_permitted: bool
    calibration_gate: CalibrationGateConfig


@dataclass(frozen=True)
class OverlayConfig:
    """Private trajectory overlay configuration."""

    private_dir_env: str
    on_unavailable: str


@dataclass(frozen=True)
class EngineConfig:
    """Immutable validated configuration matching engine-config.schema.json."""

    schema_version: int
    search: SearchConfig
    early_stopping: EarlyStoppingConfig
    system1: System1Config
    latency_budget: LatencyBudgetConfig
    fallback: FallbackConfig
    rollback: RollbackConfig
    shadow_mode: ShadowModeConfig
    overlay: OverlayConfig

    def to_dict(self) -> Dict[str, Any]:
        """Serialize configuration back into a nested JSON-compatible dictionary."""
        return {
            "schema_version": self.schema_version,
            "search": {
                "max_iterations": self.search.max_iterations,
                "ucb1_c": self.search.ucb1_c,
                "top_k": self.search.top_k,
            },
            "early_stopping": {
                "viability_fail_threshold": self.early_stopping.viability_fail_threshold,
                "goal_reached_threshold": self.early_stopping.goal_reached_threshold,
            },
            "system1": {
                "model_id": self.system1.model_id,
            },
            "latency_budget": {
                "per_round_ms": self.latency_budget.per_round_ms,
                "full_run_max_seconds": self.latency_budget.full_run_max_seconds,
            },
            "fallback": {
                "strategy": self.fallback.strategy,
            },
            "rollback": {
                "env_var": self.rollback.env_var,
                "check_before_each_iteration": self.rollback.check_before_each_iteration,
                "max_effect_seconds": self.rollback.max_effect_seconds,
            },
            "shadow_mode": {
                "mode": self.shadow_mode.mode,
                "shadow_only": self.shadow_mode.shadow_only,
                "enables_l1_traffic": self.shadow_mode.enables_l1_traffic,
                "decision_applied": self.shadow_mode.decision_applied,
                "finding_c_permitted": self.shadow_mode.finding_c_permitted,
                "calibration_gate": {
                    "ece_max": self.shadow_mode.calibration_gate.ece_max,
                },
            },
            "overlay": {
                "private_dir_env": self.overlay.private_dir_env,
                "on_unavailable": self.overlay.on_unavailable,
            },
        }


def _reject_nonfinite(literal: str) -> Any:
    raise ValueError(f"non-finite JSON constant is not allowed: {literal}")


def _get_nested(doc: Any, keys: Tuple[str, ...]) -> Tuple[bool, Any]:
    cur = doc
    for key in keys:
        if not isinstance(cur, dict) or key not in cur:
            return False, None
        cur = cur[key]
    return True, cur


def _check_decimal_range(
    decimal_doc: Dict[str, Any],
    keys: Tuple[str, ...],
    min_val: Optional[Decimal],
    max_val: Optional[Decimal],
    field_name: str,
) -> Optional[Decimal]:
    found, val = _get_nested(decimal_doc, keys)
    if not found or isinstance(val, bool) or not isinstance(val, Decimal):
        return None
    if not val.is_finite():
        raise ConfigError(f"{field_name} must be a finite number")
    if min_val is not None and val < min_val:
        raise ConfigError(f"{field_name} must be >= {min_val}, got {val}")
    if max_val is not None and val > max_val:
        raise ConfigError(f"{field_name} must be <= {max_val}, got {val}")
    return val


def _check_decimal_int_token(
    decimal_doc: Dict[str, Any],
    float_doc: Dict[str, Any],
    keys: Tuple[str, ...],
    min_val: Optional[Decimal],
    max_val: Optional[Decimal],
    field_name: str,
) -> None:
    found_f, f_val = _get_nested(float_doc, keys)
    found_d, d_val = _get_nested(decimal_doc, keys)
    if not found_d or isinstance(d_val, bool) or not isinstance(d_val, Decimal):
        return
    if found_f and (isinstance(f_val, bool) or not isinstance(f_val, int)):
        raise ConfigError(f"{field_name} must be an integer token, got {d_val}")
    _check_decimal_range(decimal_doc, keys, min_val, max_val, field_name)


def _validate_json_decimal_bounds(
    decimal_doc: Dict[str, Any],
    float_doc: Dict[str, Any],
) -> None:
    """Validate exact numeric bounds with Decimal before float conversion loses precision."""
    _check_decimal_int_token(
        decimal_doc, float_doc, ("schema_version",), _DEC_ONE, _DEC_ONE, "schema_version"
    )
    _check_decimal_range(
        decimal_doc,
        ("shadow_mode", "calibration_gate", "ece_max"),
        _DEC_ZERO,
        _DEC_MAX_ECE,
        "shadow_mode.calibration_gate.ece_max",
    )
    _check_decimal_int_token(
        decimal_doc,
        float_doc,
        ("latency_budget", "per_round_ms"),
        _DEC_ONE,
        _DEC_MAX_PER_ROUND_MS,
        "latency_budget.per_round_ms",
    )
    _check_decimal_range(
        decimal_doc,
        ("latency_budget", "full_run_max_seconds"),
        _DEC_ONE,
        _DEC_MAX_FULL_RUN_SECONDS,
        "latency_budget.full_run_max_seconds",
    )
    _check_decimal_range(
        decimal_doc,
        ("rollback", "max_effect_seconds"),
        _DEC_ZERO,
        _DEC_MAX_ROLLBACK_EFFECT_SECONDS,
        "rollback.max_effect_seconds",
    )
    v_fail = _check_decimal_range(
        decimal_doc,
        ("early_stopping", "viability_fail_threshold"),
        _DEC_MIN_VIABILITY_FAIL,
        _DEC_MAX_VIABILITY_FAIL,
        "early_stopping.viability_fail_threshold",
    )
    g_reach = _check_decimal_range(
        decimal_doc,
        ("early_stopping", "goal_reached_threshold"),
        _DEC_MIN_GOAL_REACHED,
        _DEC_MAX_GOAL_REACHED,
        "early_stopping.goal_reached_threshold",
    )
    if v_fail is not None and g_reach is not None and v_fail >= g_reach:
        raise ConfigError(
            "early_stopping.viability_fail_threshold must be strictly less than "
            "early_stopping.goal_reached_threshold"
        )
    _check_decimal_int_token(
        decimal_doc, float_doc, ("search", "max_iterations"), _DEC_ONE, None, "search.max_iterations"
    )
    _check_decimal_int_token(
        decimal_doc, float_doc, ("search", "top_k"), _DEC_ONE, None, "search.top_k"
    )
    _check_decimal_range(
        decimal_doc, ("search", "ucb1_c"), _DEC_ZERO, None, "search.ucb1_c"
    )


def _read_config_json(path: Path) -> Dict[str, Any]:
    if path.is_symlink() or not path.is_file():
        raise ConfigError(f"engine config file is unavailable: {path.name}")
    try:
        raw_text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise ConfigError(f"failed to read engine config {path.name}: {exc}") from exc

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
        decimal_parsed = json.loads(
            raw_text,
            parse_float=Decimal,
            parse_int=Decimal,
            parse_constant=_reject_nonfinite,
        )
    except (json.JSONDecodeError, ValueError, RecursionError, InvalidOperation) as exc:
        raise ConfigError(f"invalid JSON in engine config {path.name}: {exc}") from exc

    if duplicates:
        raise ConfigError(
            f"duplicate JSON object key(s) in engine config {path.name}: "
            + ", ".join(sorted(set(duplicates)))
        )
    if not isinstance(parsed, dict) or not isinstance(decimal_parsed, dict):
        raise ConfigError(f"engine config root must be a JSON object: {path.name}")
    _validate_json_decimal_bounds(decimal_parsed, parsed)
    return parsed


def _is_finite_real(value: Any) -> bool:
    return (
        not isinstance(value, bool)
        and isinstance(value, (int, float))
        and math.isfinite(float(value))
    )


def _as_float(value: Any, field_name: str) -> float:
    if not _is_finite_real(value):
        raise ConfigError(f"{field_name} must be a finite number")
    return float(value)


def _preserve_num(value: Any) -> Union[int, float]:
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    return float(value)


def load_config(
    source: Union[Dict[str, Any], str, Path],
    schema_dir: Optional[Path] = None,
) -> EngineConfig:
    """Load, schema-validate, and bound-check an engine configuration."""
    if isinstance(source, (str, Path)):
        raw = _read_config_json(Path(source))
    elif isinstance(source, dict):
        raw = source
    else:
        raise ConfigError(
            f"config source must be dict, str, or Path, got {type(source).__name__}"
        )

    try:
        errors = schema_check.validate_instance(
            raw,
            "engine-config",
            schema_dir=schema_dir,
            include_semantics=True,
        )
    except ContractViolation as exc:
        raise ConfigError(str(exc)) from exc

    if errors:
        first = errors[0]
        raise ConfigError(
            f"engine-config validation failed ({first.keyword} at {first.path or '/'}): "
            f"{first.message}"
        )

    ece_max = _as_float(
        raw["shadow_mode"]["calibration_gate"]["ece_max"],
        "shadow_mode.calibration_gate.ece_max",
    )
    if ece_max < 0.0 or ece_max > MAX_ECE_THRESHOLD:
        raise ConfigError(
            f"shadow_mode.calibration_gate.ece_max must be in [0.0, {MAX_ECE_THRESHOLD}], got {ece_max}"
        )

    per_round_ms = raw["latency_budget"]["per_round_ms"]
    if (
        isinstance(per_round_ms, bool)
        or not isinstance(per_round_ms, int)
        or per_round_ms < 1
        or per_round_ms > MAX_PER_ROUND_MS
    ):
        raise ConfigError(
            f"latency_budget.per_round_ms must be an integer in [1, {MAX_PER_ROUND_MS}], got {per_round_ms!r}"
        )

    full_run_max_seconds = _as_float(
        raw["latency_budget"]["full_run_max_seconds"],
        "latency_budget.full_run_max_seconds",
    )
    if full_run_max_seconds < 1.0 or full_run_max_seconds > MAX_FULL_RUN_SECONDS:
        raise ConfigError(
            f"latency_budget.full_run_max_seconds must be in [1.0, {MAX_FULL_RUN_SECONDS}], "
            f"got {full_run_max_seconds}"
        )

    max_effect_seconds = _as_float(
        raw["rollback"]["max_effect_seconds"],
        "rollback.max_effect_seconds",
    )
    if max_effect_seconds < 0.0 or max_effect_seconds > MAX_ROLLBACK_EFFECT_SECONDS:
        raise ConfigError(
            f"rollback.max_effect_seconds must be in [0.0, {MAX_ROLLBACK_EFFECT_SECONDS}], "
            f"got {max_effect_seconds}"
        )

    v_fail = _as_float(
        raw["early_stopping"]["viability_fail_threshold"],
        "early_stopping.viability_fail_threshold",
    )
    g_reach = _as_float(
        raw["early_stopping"]["goal_reached_threshold"],
        "early_stopping.goal_reached_threshold",
    )
    if v_fail >= g_reach:
        raise ConfigError(
            "early_stopping.viability_fail_threshold must be strictly less than "
            "early_stopping.goal_reached_threshold"
        )

    search_raw = raw["search"]
    es_raw = raw["early_stopping"]
    sys1_raw = raw["system1"]
    lat_raw = raw["latency_budget"]
    fb_raw = raw["fallback"]
    rb_raw = raw["rollback"]
    sm_raw = raw["shadow_mode"]
    ov_raw = raw["overlay"]

    return EngineConfig(
        schema_version=int(raw["schema_version"]),
        search=SearchConfig(
            max_iterations=int(search_raw["max_iterations"]),
            ucb1_c=_preserve_num(search_raw["ucb1_c"]),
            top_k=int(search_raw["top_k"]),
        ),
        early_stopping=EarlyStoppingConfig(
            viability_fail_threshold=_preserve_num(es_raw["viability_fail_threshold"]),
            goal_reached_threshold=_preserve_num(es_raw["goal_reached_threshold"]),
        ),
        system1=System1Config(
            model_id=str(sys1_raw["model_id"]),
        ),
        latency_budget=LatencyBudgetConfig(
            per_round_ms=per_round_ms,
            full_run_max_seconds=_preserve_num(lat_raw["full_run_max_seconds"]),
        ),
        fallback=FallbackConfig(
            strategy=str(fb_raw["strategy"]),
        ),
        rollback=RollbackConfig(
            env_var=str(rb_raw["env_var"]),
            check_before_each_iteration=bool(rb_raw["check_before_each_iteration"]),
            max_effect_seconds=_preserve_num(rb_raw["max_effect_seconds"]),
        ),
        shadow_mode=ShadowModeConfig(
            mode=str(sm_raw["mode"]),
            shadow_only=bool(sm_raw["shadow_only"]),
            enables_l1_traffic=bool(sm_raw["enables_l1_traffic"]),
            decision_applied=bool(sm_raw["decision_applied"]),
            finding_c_permitted=bool(sm_raw["finding_c_permitted"]),
            calibration_gate=CalibrationGateConfig(
                ece_max=_preserve_num(sm_raw["calibration_gate"]["ece_max"]),
            ),
        ),
        overlay=OverlayConfig(
            private_dir_env=str(ov_raw["private_dir_env"]),
            on_unavailable=str(ov_raw["on_unavailable"]),
        ),
    )


def _flatten_bitor(node: ast.AST) -> List[ast.AST]:
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
        return _flatten_bitor(node.left) + _flatten_bitor(node.right)
    return [node]


def _is_pascal_case(name: str) -> bool:
    return bool(name) and name[0].isupper() and not name.isupper()


def _unwrap_subscript_slice(slice_node: ast.AST) -> ast.AST:
    if type(slice_node).__name__ == "Index":
        inner = getattr(slice_node, "value", None)
        if isinstance(inner, ast.AST):
            return inner
    return slice_node


_MAX_STATIC_STR_LEN = 256


class _DictBox:
    """Mutable tracked dictionary key box distinguishing must-alias sharing from may-alias peers."""

    def __init__(self, keys: Optional[Iterable[str]] = None) -> None:
        self.keys: Set[str] = set(keys) if keys is not None else set()
        self.may_peers: Set[_DictBox] = set()

    def __iter__(self) -> Iterator[str]:
        return iter(self.keys)

    def __contains__(self, item: object) -> bool:
        return item in self.keys

    def __len__(self) -> int:
        return len(self.keys)

    def __bool__(self) -> bool:
        return bool(self.keys)

    def add_key(self, key: str) -> None:
        self.keys.add(key)
        for peer in tuple(self.may_peers):
            peer.keys.add(key)

    def add_keys(self, ks: Iterable[str]) -> None:
        key_set = set(ks)
        if not key_set:
            return
        self.keys.update(key_set)
        for peer in tuple(self.may_peers):
            peer.keys.update(key_set)

    def discard_key(self, key: str) -> None:
        self.keys.discard(key)

    def clear_keys(self) -> None:
        self.keys.clear()


@dataclass(frozen=True, eq=False)
class _SymbolInfo:
    """Static provenance metadata for an AST symbol or expression."""

    is_type: bool = False
    is_enum_class: bool = False
    is_type_factory: bool = False
    is_type_alias: bool = False
    is_literal_form: bool = False
    call_guard: Optional[str] = None
    module_name: Optional[str] = None
    is_unknown_ext_module: bool = False
    local_class_path: Optional[Tuple[str, ...]] = None
    const_str: Optional[str] = None
    const_bool: Optional[bool] = None
    dict_box: Optional[_DictBox] = None
    local_func: Optional[
        Union[ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda]
    ] = None
    lexical_scopes: Optional[
        Tuple[Tuple[bool, Dict[str, _SymbolInfo]], ...]
    ] = None
    runtime_obj: Any = _UNSET

    @property
    def dict_keys(self) -> FrozenSet[str]:
        """Return an immutable snapshot of currently tracked dictionary keys."""
        return frozenset(self.dict_box.keys) if self.dict_box is not None else frozenset()


_EMPTY_SYMBOL = _SymbolInfo()


def _is_non_empty_symbol(info: _SymbolInfo) -> bool:
    return (
        info.is_type
        or info.is_type_factory
        or info.is_type_alias
        or info.is_literal_form
        or info.call_guard is not None
        or info.module_name is not None
        or info.local_class_path is not None
        or info.const_str is not None
        or info.const_bool is not None
        or info.dict_box is not None
        or info.local_func is not None
    )


def _compute_stdlib_roots() -> FrozenSet[Path]:
    roots: Set[Path] = set()
    os_file = getattr(os, "__file__", None)
    if isinstance(os_file, str) and os_file:
        try:
            roots.add(Path(os_file).resolve().parent)
        except OSError:
            pass
    try:
        cfg_paths = sysconfig.get_paths()
    except Exception:
        cfg_paths = {}
    for key in ("stdlib", "platstdlib"):
        raw_p = cfg_paths.get(key)
        if isinstance(raw_p, str) and raw_p:
            try:
                roots.add(Path(raw_p).resolve())
            except OSError:
                pass
    return frozenset(roots)


_STDLIB_ROOTS: Optional[FrozenSet[Path]] = None
_REPO_ROOT: Optional[Path] = None
_REPO_SEARCH_ROOTS: Optional[Tuple[Path, ...]] = None
_BUILTIN_SCOPE: Optional[Dict[str, _SymbolInfo]] = None
_STDLIB_CHECK_CACHE: Dict[str, bool] = {}
_STDLIB_MODULE_CACHE: Dict[str, Optional[types.ModuleType]] = {}
_REPO_AST_CACHE: Dict[Path, Dict[str, _SymbolInfo]] = {}


def _get_stdlib_roots() -> FrozenSet[Path]:
    global _STDLIB_ROOTS
    if _STDLIB_ROOTS is None:
        _STDLIB_ROOTS = _compute_stdlib_roots()
    return _STDLIB_ROOTS


def _get_repo_root() -> Path:
    global _REPO_ROOT
    if _REPO_ROOT is None:
        _REPO_ROOT = Path(__file__).resolve().parents[2]
    return _REPO_ROOT


def _get_repo_search_roots() -> Tuple[Path, ...]:
    global _REPO_SEARCH_ROOTS
    if _REPO_SEARCH_ROOTS is None:
        root = _get_repo_root()
        _REPO_SEARCH_ROOTS = (
            root / "src",
            root / "scripts",
            root / "tests",
            root,
        )
    return _REPO_SEARCH_ROOTS


def _is_path_within_stdlib(raw_origin: str) -> bool:
    try:
        origin_path = Path(raw_origin).resolve()
    except OSError:
        return False
    if "site-packages" in origin_path.parts or "dist-packages" in origin_path.parts:
        return False
    return any(
        origin_path == root or root in origin_path.parents
        for root in _get_stdlib_roots()
    )


def _is_safe_stdlib_top(top_name: str) -> bool:
    if not top_name or not top_name.isidentifier() or top_name in _STDLIB_IMPORT_DENYLIST:
        return False
    cached = _STDLIB_CHECK_CACHE.get(top_name)
    if cached is not None:
        return cached

    is_std = False
    if top_name in sys.builtin_module_names:
        is_std = True
    else:
        try:
            spec = importlib.util.find_spec(top_name)
        except Exception:
            spec = None
        if spec is not None:
            if spec.origin in ("built-in", "frozen"):
                is_std = True
            elif isinstance(spec.origin, str) and spec.origin:
                is_std = _is_path_within_stdlib(spec.origin)
            elif spec.origin is None and spec.submodule_search_locations:
                locs = list(spec.submodule_search_locations)
                is_std = bool(locs) and all(_is_path_within_stdlib(loc) for loc in locs)

    _STDLIB_CHECK_CACHE[top_name] = is_std
    return is_std


def _safe_import_stdlib(mod_name: str) -> Optional[types.ModuleType]:
    if not mod_name:
        return None
    if mod_name in _STDLIB_MODULE_CACHE:
        return _STDLIB_MODULE_CACHE[mod_name]

    parts = mod_name.split(".")
    if any(not p.isidentifier() or p in _STDLIB_IMPORT_DENYLIST for p in parts):
        _STDLIB_MODULE_CACHE[mod_name] = None
        return None
    if not _is_safe_stdlib_top(parts[0]):
        _STDLIB_MODULE_CACHE[mod_name] = None
        return None

    try:
        spec = importlib.util.find_spec(mod_name)
    except Exception:
        spec = None
    if spec is None:
        _STDLIB_MODULE_CACHE[mod_name] = None
        return None
    if spec.origin not in ("built-in", "frozen", None):
        if not isinstance(spec.origin, str) or not _is_path_within_stdlib(spec.origin):
            _STDLIB_MODULE_CACHE[mod_name] = None
            return None

    try:
        mod = importlib.import_module(mod_name)
    except Exception:
        mod = None
    _STDLIB_MODULE_CACHE[mod_name] = mod
    return mod


def _classify_runtime_object(obj: Any) -> _SymbolInfo:
    if isinstance(obj, types.ModuleType):
        return _SymbolInfo(module_name=obj.__name__, runtime_obj=obj)

    obj_is_type = isinstance(obj, type)
    try:
        obj_is_enum = obj_is_type and issubclass(obj, enum.Enum)
    except TypeError:
        obj_is_enum = False
    try:
        obj_is_metaclass = obj_is_type and issubclass(obj, type)
    except TypeError:
        obj_is_metaclass = False

    if obj is dataclasses.dataclass:
        return _SymbolInfo(
            is_type=obj_is_type,
            is_enum_class=obj_is_enum,
            call_guard="dataclass",
            runtime_obj=obj,
        )
    if obj is dataclasses.make_dataclass:
        return _SymbolInfo(
            is_type=obj_is_type,
            is_enum_class=obj_is_enum,
            is_type_factory=True,
            call_guard="dataclass",
            runtime_obj=obj,
        )
    if obj is builtins.zip:
        return _SymbolInfo(
            is_type=obj_is_type,
            is_enum_class=obj_is_enum,
            call_guard="zip",
            runtime_obj=obj,
        )
    if obj is builtins.isinstance or obj is builtins.issubclass:
        return _SymbolInfo(
            is_type=obj_is_type,
            is_enum_class=obj_is_enum,
            call_guard="isinstance",
            runtime_obj=obj,
        )
    if obj is builtins.type:
        return _SymbolInfo(
            is_type=True,
            is_enum_class=obj_is_enum,
            is_type_factory=True,
            runtime_obj=obj,
        )
    if obj is functools.partial:
        return _SymbolInfo(
            is_type=obj_is_type,
            is_enum_class=obj_is_enum,
            call_guard="partial",
            runtime_obj=obj,
        )
    if obj in (collections.namedtuple, types.new_class):
        return _SymbolInfo(
            is_type=obj_is_type,
            is_enum_class=obj_is_enum,
            is_type_factory=True,
            runtime_obj=obj,
        )

    literal_obj = getattr(typing, "Literal", _UNSET)
    obj_name = getattr(obj, "__name__", None) or getattr(obj, "_name", "") or ""
    obj_mod = getattr(obj, "__module__", "")
    if (literal_obj is not _UNSET and obj is literal_obj) or (
        obj_mod in ("typing", "typing_extensions") and obj_name == "Literal"
    ):
        return _SymbolInfo(
            is_type=True,
            is_literal_form=True,
            runtime_obj=obj,
        )
    if obj_name == "cast" and obj_mod in ("typing", "typing_extensions"):
        return _SymbolInfo(
            is_type=obj_is_type,
            is_enum_class=obj_is_enum,
            call_guard="cast",
            runtime_obj=obj,
        )

    type_alias_obj = getattr(typing, "TypeAlias", _UNSET)
    if (type_alias_obj is not _UNSET and obj is type_alias_obj) or (
        obj_mod in ("typing", "typing_extensions") and obj_name == "TypeAlias"
    ):
        return _SymbolInfo(
            is_type=obj_is_type,
            is_enum_class=obj_is_enum,
            is_type_alias=True,
            runtime_obj=obj,
        )

    if obj in (
        typing.TypeVar,
        typing.NewType,
        typing.TypedDict,
        typing.NamedTuple,
        getattr(typing, "ParamSpec", _UNSET),
        getattr(typing, "TypeVarTuple", _UNSET),
    ):
        return _SymbolInfo(
            is_type=True,
            is_enum_class=obj_is_enum,
            is_type_factory=True,
            runtime_obj=obj,
        )

    if obj_is_type:
        return _SymbolInfo(
            is_type=True,
            is_enum_class=obj_is_enum,
            is_type_factory=obj_is_metaclass,
            runtime_obj=obj,
        )

    obj_type_mod = getattr(type(obj), "__module__", "")
    if obj_type_mod in _TYPING_LIKE_MODULES and not isinstance(
        obj, (types.FunctionType, types.BuiltinFunctionType, types.ModuleType)
    ):
        return _SymbolInfo(is_type=True, runtime_obj=obj)

    return _SymbolInfo(runtime_obj=obj)


def _resolve_typing_or_stdlib_member(mod_name: str, attr: str) -> Optional[_SymbolInfo]:
    if mod_name in ("typing", "typing_extensions"):
        if attr == "TypeAlias":
            return _SymbolInfo(is_type_alias=True)
        if attr == "Literal":
            return _SymbolInfo(
                is_type=True,
                is_literal_form=True,
                runtime_obj=getattr(typing, "Literal", _UNSET),
            )
        if attr == "cast":
            return _SymbolInfo(call_guard="cast")
        if attr in _TYPING_FACTORY_NAMES:
            return _SymbolInfo(is_type=True, is_type_factory=True)
        if attr in _TYPING_HELPER_FUNCTIONS or attr in _TYPING_NON_TYPE_CONSTS:
            return _EMPTY_SYMBOL
        if hasattr(typing, attr):
            return _classify_runtime_object(getattr(typing, attr))
        if _is_pascal_case(attr):
            return _SymbolInfo(is_type=True)
        return _EMPTY_SYMBOL

    if mod_name == "types" and attr in _PY310_TYPES_NAMES and not hasattr(types, attr):
        return _SymbolInfo(is_type=True)

    mod = _safe_import_stdlib(mod_name)
    if mod is None:
        return None
    try:
        if hasattr(mod, attr):
            return _classify_runtime_object(getattr(mod, attr))
    except Exception:
        return _EMPTY_SYMBOL
    submod = _safe_import_stdlib(f"{mod_name}.{attr}")
    if submod is not None:
        return _SymbolInfo(module_name=f"{mod_name}.{attr}", runtime_obj=submod)
    return _EMPTY_SYMBOL


def _find_repo_module_file(mod_name: str) -> Optional[Path]:
    if not mod_name:
        return None
    parts = mod_name.split(".")
    if any(not p.isidentifier() for p in parts):
        return None
    rel = Path(*parts)
    for base in _get_repo_search_roots():
        init_py = base / rel / "__init__.py"
        if init_py.is_file():
            return init_py
        mod_py = base / rel.with_suffix(".py")
        if mod_py.is_file():
            return mod_py
    return None


def _has_repo_package_dir(mod_name: str) -> bool:
    if not mod_name:
        return False
    parts = mod_name.split(".")
    if any(not p.isidentifier() for p in parts):
        return False
    rel = Path(*parts)
    return any((base / rel).is_dir() for base in _get_repo_search_roots())


def _resolve_relative_module_name(
    rel_path: str,
    module: Optional[str],
    level: int,
) -> Optional[str]:
    if level <= 0:
        return module
    if not rel_path or rel_path.startswith("<"):
        return None
    norm = rel_path.replace("\\", "/").lstrip("/")
    for prefix in ("src/", "scripts/", "tests/"):
        if norm.startswith(prefix):
            norm = norm[len(prefix) :]
            break
    parts = [p for p in norm.split("/") if p]
    if not parts:
        return None
    pkg_parts = parts[:-1]
    ascend = level - 1
    if ascend > len(pkg_parts):
        return None
    base_parts = pkg_parts[: len(pkg_parts) - ascend]
    if module:
        base_parts = base_parts + module.split(".")
    return ".".join(base_parts) if base_parts else None


def _resolve_module_binding(mod_name: str) -> _SymbolInfo:
    if mod_name == "typing_extensions":
        return _SymbolInfo(module_name="typing_extensions")
    mod = _safe_import_stdlib(mod_name)
    if mod is not None:
        return _SymbolInfo(module_name=mod_name, runtime_obj=mod)
    if _find_repo_module_file(mod_name) is not None or _has_repo_package_dir(mod_name):
        return _SymbolInfo(module_name=mod_name)
    return _SymbolInfo(module_name=mod_name, is_unknown_ext_module=True)


def _extract_repo_file_symbols(
    py_path: Path,
    _visiting: Optional[Set[Path]] = None,
) -> Dict[str, _SymbolInfo]:
    if _visiting is None and py_path in _REPO_AST_CACHE:
        return _REPO_AST_CACHE[py_path]
    visiting = set(_visiting or ())
    if py_path in visiting or len(visiting) > 6:
        return {}
    visiting.add(py_path)

    try:
        raw_text = py_path.read_text(encoding="utf-8")
        tree = ast.parse(raw_text, filename=str(py_path))
    except (OSError, UnicodeDecodeError, SyntaxError):
        return {}

    try:
        rel_str = py_path.resolve().relative_to(_get_repo_root()).as_posix()
    except ValueError:
        rel_str = py_path.name

    symbols: Dict[str, _SymbolInfo] = {}
    for stmt in tree.body:
        if isinstance(stmt, ast.ClassDef):
            symbols[stmt.name] = _SymbolInfo(is_type=True)
        elif isinstance(stmt, ast.FunctionDef) or isinstance(stmt, ast.AsyncFunctionDef):
            symbols[stmt.name] = _EMPTY_SYMBOL
        elif isinstance(stmt, ast.Import):
            for alias in stmt.names:
                if alias.asname:
                    symbols[alias.asname] = _resolve_module_binding(alias.name)
                else:
                    top = alias.name.split(".")[0]
                    symbols[top] = _resolve_module_binding(top)
        elif isinstance(stmt, ast.ImportFrom):
            if stmt.module == "__future__":
                continue
            target_mod = (
                _resolve_relative_module_name(rel_str, stmt.module, stmt.level)
                if stmt.level > 0
                else stmt.module
            )
            for alias in stmt.names:
                if alias.name == "*":
                    continue
                bound = alias.asname or alias.name
                symbols[bound] = _resolve_imported_symbol(
                    target_mod, alias.name, _visiting=visiting
                )
        elif isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
            if isinstance(stmt.annotation, ast.Name) and (
                stmt.annotation.id == "TypeAlias"
                or symbols.get(stmt.annotation.id, _EMPTY_SYMBOL).is_type_alias
            ):
                symbols[stmt.target.id] = _SymbolInfo(is_type=True)
        elif isinstance(stmt, ast.Assign):
            is_rhs_type = False
            if isinstance(stmt.value, ast.Name):
                val_sym = symbols.get(stmt.value.id)
                if val_sym is not None and val_sym.is_type:
                    is_rhs_type = True
                elif isinstance(getattr(builtins, stmt.value.id, None), type):
                    is_rhs_type = True
            elif isinstance(stmt.value, ast.Subscript) and isinstance(
                stmt.value.value, ast.Name
            ):
                base_sym = symbols.get(stmt.value.value.id)
                if base_sym is not None and base_sym.is_type:
                    is_rhs_type = True
            elif isinstance(stmt.value, ast.Call) and isinstance(
                stmt.value.func, ast.Name
            ):
                fn_sym = symbols.get(stmt.value.func.id)
                if fn_sym is not None and fn_sym.is_type_factory:
                    is_rhs_type = True
            for tgt in stmt.targets:
                if isinstance(tgt, ast.Name):
                    symbols[tgt.id] = (
                        _SymbolInfo(is_type=True) if is_rhs_type else _EMPTY_SYMBOL
                    )

    if _visiting is None:
        _REPO_AST_CACHE[py_path] = symbols
    return symbols


def _resolve_repo_module_attr(
    mod_name: str,
    attr: str,
    _visiting: Optional[Set[Path]] = None,
) -> Optional[_SymbolInfo]:
    py_file = _find_repo_module_file(mod_name)
    sub_mod_name = f"{mod_name}.{attr}"
    sub_file = _find_repo_module_file(sub_mod_name)
    if py_file is None and sub_file is None and not _has_repo_package_dir(mod_name):
        return None
    if py_file is not None:
        table = _extract_repo_file_symbols(py_file, _visiting=_visiting)
        if attr in table:
            return table[attr]
    if sub_file is not None or _has_repo_package_dir(sub_mod_name):
        return _SymbolInfo(module_name=sub_mod_name)
    return _EMPTY_SYMBOL


def _resolve_imported_symbol(
    resolved_mod: Optional[str],
    attr_name: str,
    _visiting: Optional[Set[Path]] = None,
) -> _SymbolInfo:
    if not resolved_mod:
        if _find_repo_module_file(attr_name) is not None or _has_repo_package_dir(
            attr_name
        ):
            return _SymbolInfo(module_name=attr_name)
        if _is_pascal_case(attr_name):
            return _SymbolInfo(is_type=True)
        return _EMPTY_SYMBOL

    std_info = _resolve_typing_or_stdlib_member(resolved_mod, attr_name)
    if std_info is not None:
        return std_info

    repo_info = _resolve_repo_module_attr(resolved_mod, attr_name, _visiting=_visiting)
    if repo_info is not None:
        return repo_info

    if _is_pascal_case(attr_name):
        return _SymbolInfo(is_type=True)
    if attr_name and not attr_name[0].isupper() and not attr_name.isupper():
        return _SymbolInfo(
            module_name=f"{resolved_mod}.{attr_name}",
            is_unknown_ext_module=True,
        )
    return _EMPTY_SYMBOL


def _resolve_star_import(resolved_mod: Optional[str]) -> Dict[str, _SymbolInfo]:
    if not resolved_mod:
        return {}
    if resolved_mod in ("typing", "typing_extensions"):
        names = [n for n in dir(typing) if not n.startswith("_")]
        return {
            n: (_resolve_typing_or_stdlib_member(resolved_mod, n) or _EMPTY_SYMBOL)
            for n in names
        }
    mod = _safe_import_stdlib(resolved_mod)
    if mod is not None:
        raw_all = getattr(mod, "__all__", None)
        if isinstance(raw_all, (list, tuple)) and all(isinstance(x, str) for x in raw_all):
            export_names = list(raw_all)
        else:
            export_names = [n for n in dir(mod) if not n.startswith("_")]
        out: Dict[str, _SymbolInfo] = {}
        for name in export_names:
            info = _resolve_typing_or_stdlib_member(resolved_mod, name)
            if info is not None:
                out[name] = info
        return out
    py_file = _find_repo_module_file(resolved_mod)
    if py_file is not None:
        return {
            k: v
            for k, v in _extract_repo_file_symbols(py_file).items()
            if not k.startswith("_")
        }
    return {}


def _build_builtin_scope() -> Dict[str, _SymbolInfo]:
    scope: Dict[str, _SymbolInfo] = {}
    for name, val in vars(builtins).items():
        info = _classify_runtime_object(val)
        if _is_non_empty_symbol(info) or val in (
            builtins.getattr,
            builtins.__import__,
        ):
            scope[name] = info
    return scope


def _get_builtin_scope() -> Dict[str, _SymbolInfo]:
    global _BUILTIN_SCOPE
    if _BUILTIN_SCOPE is None:
        _BUILTIN_SCOPE = _build_builtin_scope()
    return _BUILTIN_SCOPE


def _check_parenthesized_with(normalized: str, rel_path: str) -> List[str]:
    """Detect Python 3.10+ parenthesized multi-item or aliased 'with (...)' statements."""
    violations: List[str] = []
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(normalized).readline))
    except (tokenize.TokenError, IndentationError):
        return violations

    skip_types = {tokenize.NL, tokenize.COMMENT}
    total = len(tokens)
    for idx, tok in enumerate(tokens):
        if tok.type != tokenize.NAME or tok.string != "with":
            continue
        look = idx + 1
        while look < total and tokens[look].type in skip_types:
            look += 1
        if look >= total or tokens[look].type != tokenize.OP or tokens[look].string != "(":
            continue

        depth = 1
        cur = look + 1
        found_forbidden = False
        while cur < total and depth > 0:
            inner = tokens[cur]
            if inner.type == tokenize.OP and inner.string in ("(", "[", "{"):
                depth += 1
            elif inner.type == tokenize.OP and inner.string in (")", "]", "}"):
                depth -= 1
                if depth == 0:
                    break
            elif depth == 1:
                if (inner.type == tokenize.OP and inner.string == ",") or (
                    inner.type == tokenize.NAME and inner.string == "as"
                ):
                    found_forbidden = True
                    break
            cur += 1
        if found_forbidden:
            violations.append(
                f"{rel_path}:{tok.start[0]}: parenthesized context managers in 'with' require Python 3.10+ and are forbidden"
            )
    return violations


_ScopeFrame = Tuple[bool, Dict[str, _SymbolInfo]]
_VisitorState = Tuple[List[_ScopeFrame], Dict[Tuple[str, ...], _SymbolInfo]]
_CloneBoxMemo = Dict[int, Tuple[_DictBox, _DictBox]]
_MergeBoxMemo = Dict[
    Tuple[int, int],
    Tuple[_DictBox, Optional[_DictBox], Optional[_DictBox]],
]
_LOOP_SCOPE_BOUNDARIES = (
    ast.For,
    ast.AsyncFor,
    ast.While,
    ast.FunctionDef,
    ast.AsyncFunctionDef,
    ast.ClassDef,
)
_BUILTIN_SEQ_WRAPPERS = (
    builtins.list,
    builtins.tuple,
    builtins.set,
    builtins.frozenset,
)
_BUILTIN_EMPTY_CALLABLES = _BUILTIN_SEQ_WRAPPERS + (
    builtins.bool,
    builtins.int,
    builtins.float,
    builtins.str,
    builtins.bytes,
    builtins.bytearray,
    builtins.dict,
)


class _Py39RuntimeVisitor(ast.NodeVisitor):
    """AST visitor detecting Python 3.10+ runtime constructs via symbol provenance and safe stdlib introspection."""

    def __init__(self, tree: ast.AST, rel_path: str) -> None:
        self.rel_path = rel_path
        self.violations: List[str] = []
        self._seen_violations: Set[str] = set()
        self._unconditional_type_depth: int = 0
        self._call_replay_depth: int = 0
        self._resolve_call_depth: int = 0
        self._replayed_calls: Set[Any] = set()
        self._class_stack: List[str] = []
        self._loop_exit_stack: List[
            Tuple[List[_VisitorState], List[_VisitorState]]
        ] = []
        self._try_stack: List[
            Tuple[List[_VisitorState], List[_VisitorState], int]
        ] = []
        self.class_members: Dict[Tuple[str, ...], _SymbolInfo] = {}
        module_scope: Dict[str, _SymbolInfo] = {}
        self.scopes: List[Tuple[bool, Dict[str, _SymbolInfo]]] = [
            (False, dict(_get_builtin_scope())),
            (False, module_scope),
        ]
        if isinstance(tree, ast.Module):
            self._preseed_block_definitions(tree.body, module_scope, ())

    def _preseed_block_definitions(
        self,
        stmts: List[ast.stmt],
        target_scope: Dict[str, _SymbolInfo],
        parent_class_path: Tuple[str, ...],
    ) -> None:
        for stmt in stmts:
            if isinstance(stmt, ast.ClassDef):
                cls_path = parent_class_path + (stmt.name,)
                cls_info = _SymbolInfo(is_type=True, local_class_path=cls_path)
                target_scope[stmt.name] = cls_info
                if parent_class_path:
                    self.class_members[cls_path] = cls_info
                nested_dummy: Dict[str, _SymbolInfo] = {}
                self._preseed_block_definitions(stmt.body, nested_dummy, cls_path)
            elif not parent_class_path and isinstance(
                stmt, (ast.FunctionDef, ast.AsyncFunctionDef)
            ):
                if stmt.name not in target_scope:
                    target_scope[stmt.name] = _SymbolInfo(local_func=stmt)
            elif not parent_class_path and isinstance(stmt, ast.Import):
                for alias in stmt.names:
                    if alias.asname:
                        target_scope[alias.asname] = _resolve_module_binding(alias.name)
                    else:
                        top = alias.name.split(".")[0]
                        target_scope[top] = _resolve_module_binding(top)
            elif not parent_class_path and isinstance(stmt, ast.ImportFrom):
                if stmt.module == "__future__":
                    continue
                resolved_mod = (
                    _resolve_relative_module_name(self.rel_path, stmt.module, stmt.level)
                    if stmt.level > 0
                    else stmt.module
                )
                for alias in stmt.names:
                    if alias.name == "*":
                        target_scope.update(_resolve_star_import(resolved_mod))
                    else:
                        bound = alias.asname or alias.name
                        target_scope[bound] = _resolve_imported_symbol(
                            resolved_mod, alias.name
                        )

    def _add_violation(self, lineno: int, message: str) -> None:
        formatted = f"{self.rel_path}:{lineno}: {message}"
        if formatted not in self._seen_violations:
            self._seen_violations.add(formatted)
            self.violations.append(formatted)

    def _current_scope(self) -> Dict[str, _SymbolInfo]:
        return self.scopes[-1][1]

    def _is_in_class_body(self) -> bool:
        return self.scopes[-1][0]

    def _set_symbol(self, name: str, info: _SymbolInfo) -> None:
        self._current_scope()[name] = info
        if self._is_in_class_body() and self._class_stack:
            self.class_members[tuple(self._class_stack) + (name,)] = info

    def _lookup_symbol(self, name: str) -> Optional[_SymbolInfo]:
        top_idx = len(self.scopes) - 1
        for idx in range(top_idx, -1, -1):
            is_cls_scope, frame = self.scopes[idx]
            if idx < top_idx and is_cls_scope:
                continue
            if name in frame:
                return frame[name]
        return None

    @staticmethod
    def _clone_symbol_boxes(
        info: _SymbolInfo,
        box_memo: _CloneBoxMemo,
    ) -> _SymbolInfo:
        if info.dict_box is None:
            return info
        orig_box = info.dict_box
        bid = id(orig_box)
        entry = box_memo.get(bid)
        if entry is None:
            cloned_box = _DictBox(orig_box.keys)
            box_memo[bid] = (orig_box, cloned_box)
        else:
            cloned_box = entry[1]
        return dataclasses.replace(info, dict_box=cloned_box)

    @staticmethod
    def _relink_cloned_box_peers(box_memo: _CloneBoxMemo) -> None:
        for orig_box, cloned_box in box_memo.values():
            for orig_peer in orig_box.may_peers:
                peer_entry = box_memo.get(id(orig_peer))
                if peer_entry is not None and peer_entry[1] is not cloned_box:
                    cloned_box.may_peers.add(peer_entry[1])

    def _clone_frame_boxes(
        self,
        frame: Dict[str, _SymbolInfo],
        box_memo: _CloneBoxMemo,
    ) -> Dict[str, _SymbolInfo]:
        return {
            k: self._clone_symbol_boxes(v, box_memo)
            for k, v in frame.items()
        }

    def _clone_state_from(
        self,
        frames: List[_ScopeFrame],
        cls_members: Dict[Tuple[str, ...], _SymbolInfo],
    ) -> _VisitorState:
        box_memo: _CloneBoxMemo = {}
        cloned_frames = [
            (is_cls, self._clone_frame_boxes(frame, box_memo))
            for is_cls, frame in frames
        ]
        cloned_members = {
            k: self._clone_symbol_boxes(v, box_memo)
            for k, v in cls_members.items()
        }
        self._relink_cloned_box_peers(box_memo)
        return cloned_frames, cloned_members

    def _snapshot_state(self) -> _VisitorState:
        return self._clone_state_from(self.scopes[1:], self.class_members)

    def _apply_state(self, state: _VisitorState) -> None:
        frames, cls_members = state
        self.scopes = [self.scopes[0]] + frames
        self.class_members = cls_members

    def _run_in_isolated_scopes(
        self,
        fn: Callable[[], None],
        extra_top_frame: Optional[_ScopeFrame] = None,
    ) -> None:
        saved_scopes = self.scopes
        saved_class_members = self.class_members
        saved_class_stack = list(self._class_stack)
        saved_loop_exits = self._loop_exit_stack
        saved_try_stack = self._try_stack
        box_memo: _CloneBoxMemo = {}
        isolated_scopes = [saved_scopes[0]] + [
            (is_cls, self._clone_frame_boxes(frame, box_memo))
            for is_cls, frame in saved_scopes[1:]
        ]
        if extra_top_frame is not None:
            ext_is_cls, ext_frame = extra_top_frame
            isolated_scopes.append(
                (ext_is_cls, self._clone_frame_boxes(ext_frame, box_memo))
            )
        isolated_members = {
            k: self._clone_symbol_boxes(v, box_memo)
            for k, v in saved_class_members.items()
        }
        self._relink_cloned_box_peers(box_memo)
        try:
            self.scopes = isolated_scopes
            self.class_members = isolated_members
            self._loop_exit_stack = []
            self._try_stack = []
            fn()
        finally:
            self.scopes = saved_scopes
            self.class_members = saved_class_members
            self._class_stack = saved_class_stack
            self._loop_exit_stack = saved_loop_exits
            self._try_stack = saved_try_stack

    def _merge_symbol_maps(
        self,
        map_a: Dict[Any, _SymbolInfo],
        map_b: Dict[Any, _SymbolInfo],
        merge_box_memo: _MergeBoxMemo,
    ) -> Dict[Any, _SymbolInfo]:
        merged: Dict[Any, _SymbolInfo] = {}
        for key in set(map_a.keys()) | set(map_b.keys()):
            a_val = map_a.get(key)
            b_val = map_b.get(key)
            chosen = self._merge_symbol_infos(
                [v for v in (a_val, b_val) if v is not None]
            )
            if not chosen.is_type:
                a_box = a_val.dict_box if a_val is not None else None
                b_box = b_val.dict_box if b_val is not None else None
                if a_box is not None or b_box is not None:
                    pair_key = (
                        id(a_box) if a_box is not None else 0,
                        id(b_box) if b_box is not None else 0,
                    )
                    entry = merge_box_memo.get(pair_key)
                    if entry is None:
                        shared_box = _DictBox(
                            (set(a_box.keys) if a_box is not None else set())
                            | (set(b_box.keys) if b_box is not None else set())
                        )
                        merge_box_memo[pair_key] = (shared_box, a_box, b_box)
                    else:
                        shared_box = entry[0]
                    chosen = dataclasses.replace(chosen, dict_box=shared_box)
            merged[key] = chosen if _is_non_empty_symbol(chosen) else _EMPTY_SYMBOL
        return merged

    @staticmethod
    def _link_merged_box_peers(merge_box_memo: _MergeBoxMemo) -> None:
        entries = list(merge_box_memo.values())
        total = len(entries)
        for idx_i in range(total):
            m1, a1, b1 = entries[idx_i]
            for idx_j in range(idx_i + 1, total):
                m2, a2, b2 = entries[idx_j]
                if m1 is m2:
                    continue
                may_a = (
                    a1 is not None
                    and a2 is not None
                    and (a1 is a2 or a2 in a1.may_peers)
                )
                may_b = (
                    b1 is not None
                    and b2 is not None
                    and (b1 is b2 or b2 in b1.may_peers)
                )
                if may_a or may_b:
                    m1.may_peers.add(m2)
                    m2.may_peers.add(m1)

    def _merge_frame_lists(
        self,
        frames_a: List[_ScopeFrame],
        frames_b: List[_ScopeFrame],
        merge_box_memo: Optional[_MergeBoxMemo] = None,
    ) -> List[_ScopeFrame]:
        owns_memo = merge_box_memo is None
        memo: _MergeBoxMemo = merge_box_memo if merge_box_memo is not None else {}
        merged_frames = [
            (is_cls, self._merge_symbol_maps(a_frame, b_frame, memo))
            for (is_cls, a_frame), (_, b_frame) in zip(frames_a, frames_b)
        ]
        if owns_memo:
            self._link_merged_box_peers(memo)
        return merged_frames

    def _merge_states(
        self, state_a: _VisitorState, state_b: _VisitorState
    ) -> _VisitorState:
        memo: _MergeBoxMemo = {}
        merged_frames = self._merge_frame_lists(state_a[0], state_b[0], memo)
        merged_members = self._merge_symbol_maps(state_a[1], state_b[1], memo)
        self._link_merged_box_peers(memo)
        return merged_frames, merged_members

    def _merge_state_list(self, states: List[_VisitorState]) -> _VisitorState:
        merged = states[0]
        for st in states[1:]:
            merged = self._merge_states(merged, st)
        return merged

    def _run_maybe_branch(self, fn: Callable[[], None]) -> None:
        before = self._snapshot_state()
        fn()
        self._apply_state(
            self._merge_states(before, (self.scopes[1:], self.class_members))
        )

    def _run_two_branches(
        self,
        truth: Optional[bool],
        fn_true: Callable[[], None],
        fn_false: Callable[[], None],
        *,
        true_terminates: bool = False,
        false_terminates: bool = False,
    ) -> None:
        if truth is True:
            fn_true()
            self._run_in_isolated_scopes(fn_false)
            return
        if truth is False:
            self._run_in_isolated_scopes(fn_true)
            fn_false()
            return
        before = self._snapshot_state()
        fn_true()
        true_state = self._snapshot_state()
        self._apply_state(before)
        fn_false()
        false_state = self._snapshot_state()
        if true_terminates and not false_terminates:
            self._apply_state(false_state)
        elif false_terminates and not true_terminates:
            self._apply_state(true_state)
        else:
            self._apply_state(self._merge_states(true_state, false_state))

    @staticmethod
    def _static_int_value(node: ast.AST) -> Optional[int]:
        if (
            isinstance(node, ast.Constant)
            and isinstance(node.value, int)
            and not isinstance(node.value, bool)
        ):
            return node.value
        if isinstance(node, ast.UnaryOp) and isinstance(
            node.op, (ast.UAdd, ast.USub)
        ):
            inner = _Py39RuntimeVisitor._static_int_value(node.operand)
            if inner is not None:
                return -inner if isinstance(node.op, ast.USub) else inner
        return None

    def _static_iterable_state(self, expr: ast.AST) -> Optional[bool]:
        if isinstance(expr, ast.NamedExpr):
            return self._static_iterable_state(expr.value)
        if isinstance(expr, ast.Constant):
            return len(expr.value) > 0 if isinstance(expr.value, (str, bytes)) else None
        if isinstance(expr, (ast.List, ast.Tuple, ast.Set)):
            if not expr.elts:
                return False
            if any(not isinstance(e, ast.Starred) for e in expr.elts):
                return True
            star_states = [
                self._static_iterable_state(e.value)
                for e in expr.elts
                if isinstance(e, ast.Starred)
            ]
            if any(s is True for s in star_states):
                return True
            return False if all(s is False for s in star_states) else None
        if isinstance(expr, ast.Dict):
            if not expr.keys:
                return False
            return True if any(k is not None for k in expr.keys) else None
        if isinstance(expr, ast.Call):
            func_obj = self._resolve_expr(expr.func).runtime_obj
            if func_obj in _BUILTIN_EMPTY_CALLABLES:
                if not expr.args and not expr.keywords:
                    return False
                if (
                    len(expr.args) == 1
                    and not expr.keywords
                    and not isinstance(expr.args[0], ast.Starred)
                    and func_obj in _BUILTIN_SEQ_WRAPPERS
                ):
                    return self._static_iterable_state(expr.args[0])
            if (
                func_obj is builtins.range
                and not expr.keywords
                and 1 <= len(expr.args) <= 3
                and not any(isinstance(a, ast.Starred) for a in expr.args)
            ):
                int_args = [self._static_int_value(a) for a in expr.args]
                if all(v is not None for v in int_args):
                    if len(int_args) == 1:
                        return int_args[0] > 0  # type: ignore[operator]
                    start, stop = int_args[0], int_args[1]
                    step = int_args[2] if len(int_args) == 3 else 1
                    assert start is not None and stop is not None and step is not None
                    return None if step == 0 else bool(range(start, stop, step))
        c_str = self._resolve_expr(expr).const_str
        return (len(c_str) > 0) if c_str is not None else None

    def _static_truthiness(self, expr: ast.AST) -> Optional[bool]:
        if isinstance(expr, ast.NamedExpr):
            return self._static_truthiness(expr.value)
        if isinstance(expr, ast.Constant):
            return bool(expr.value)
        if isinstance(expr, ast.UnaryOp) and isinstance(expr.op, ast.Not):
            inner = self._static_truthiness(expr.operand)
            return (not inner) if inner is not None else None
        if isinstance(expr, ast.BoolOp):
            vals = [self._static_truthiness(v) for v in expr.values]
            short_v = False if isinstance(expr.op, ast.And) else True
            if any(v is short_v for v in vals):
                return short_v
            return (not short_v) if all(v is (not short_v) for v in vals) else None
        if isinstance(expr, ast.IfExp):
            cond = self._static_truthiness(expr.test)
            if cond is not None:
                return self._static_truthiness(expr.body if cond else expr.orelse)
            b_t = self._static_truthiness(expr.body)
            return b_t if (b_t is not None and b_t == self._static_truthiness(expr.orelse)) else None
        if isinstance(expr, (ast.List, ast.Tuple, ast.Set, ast.Dict)):
            return self._static_iterable_state(expr)
        if isinstance(expr, ast.Call):
            func_obj = self._resolve_expr(expr.func).runtime_obj
            if not expr.args and not expr.keywords and func_obj in _BUILTIN_EMPTY_CALLABLES:
                return False
            if func_obj is builtins.range:
                return self._static_iterable_state(expr)
        resolved = self._resolve_expr(expr)
        if resolved.const_bool is not None:
            return resolved.const_bool
        if resolved.const_str is not None:
            return bool(resolved.const_str)
        return None

    def _stmt_always_terminates(self, stmt: ast.stmt) -> bool:
        if isinstance(stmt, (ast.Return, ast.Raise, ast.Break, ast.Continue)):
            return True
        if isinstance(stmt, ast.If):
            truth = self._static_truthiness(stmt.test)
            if truth is not None:
                branch = stmt.body if truth else stmt.orelse
                return any(self._stmt_always_terminates(s) for s in branch)
            return (
                bool(stmt.orelse)
                and any(self._stmt_always_terminates(s) for s in stmt.body)
                and any(self._stmt_always_terminates(s) for s in stmt.orelse)
            )
        if isinstance(stmt, ast.Try):
            if any(self._stmt_always_terminates(s) for s in stmt.finalbody):
                return True
            body_or_else_term = any(
                self._stmt_always_terminates(s) for s in stmt.body
            ) or any(self._stmt_always_terminates(s) for s in stmt.orelse)
            if not stmt.handlers:
                return body_or_else_term
            return body_or_else_term and all(
                any(self._stmt_always_terminates(s) for s in h.body)
                for h in stmt.handlers
            )
        return False

    def _visit_stmt_block(self, stmts: List[ast.stmt]) -> None:
        for idx, stmt in enumerate(stmts):
            self.visit(stmt)
            if self._stmt_always_terminates(stmt):
                remaining = stmts[idx + 1 :]
                if remaining:
                    self._run_in_isolated_scopes(
                        lambda: self._visit_stmt_block(remaining)
                    )
                break

    def _has_loop_jump_in_block(
        self, stmts: List[ast.stmt], *, break_only: bool = False
    ) -> bool:
        jump_types = (ast.Break,) if break_only else (ast.Break, ast.Continue)
        for stmt in stmts:
            if isinstance(stmt, jump_types):
                return True
            if isinstance(stmt, _LOOP_SCOPE_BOUNDARIES):
                continue
            if isinstance(stmt, ast.If):
                truth = self._static_truthiness(stmt.test)
                blocks = (
                    [stmt.body if truth else stmt.orelse]
                    if truth is not None
                    else [stmt.body, stmt.orelse]
                )
                if any(self._has_loop_jump_in_block(b, break_only=break_only) for b in blocks):
                    return True
            elif isinstance(stmt, (ast.With, ast.AsyncWith)):
                if self._has_loop_jump_in_block(stmt.body, break_only=break_only):
                    return True
            elif isinstance(stmt, ast.Try):
                blocks = [stmt.body, stmt.orelse, stmt.finalbody] + [h.body for h in stmt.handlers]
                if any(self._has_loop_jump_in_block(b, break_only=break_only) for b in blocks):
                    return True
            if self._stmt_always_terminates(stmt):
                break
        return False

    def _has_conditional_loop_jump(self, stmts: List[ast.stmt]) -> bool:
        for stmt in stmts:
            if isinstance(stmt, (ast.Break, ast.Continue, ast.Return, ast.Raise)):
                return False
            if isinstance(stmt, _LOOP_SCOPE_BOUNDARIES):
                continue
            if isinstance(stmt, ast.If):
                truth = self._static_truthiness(stmt.test)
                if truth is not None:
                    branch = stmt.body if truth else stmt.orelse
                    if self._has_conditional_loop_jump(branch):
                        return True
                    if any(self._stmt_always_terminates(s) for s in branch):
                        return False
                elif self._has_loop_jump_in_block(stmt.body) or self._has_loop_jump_in_block(stmt.orelse):
                    return True
                elif self._stmt_always_terminates(stmt):
                    return False
            elif isinstance(stmt, (ast.With, ast.AsyncWith)):
                if self._has_conditional_loop_jump(stmt.body):
                    return True
            elif isinstance(stmt, ast.Try):
                blocks = [stmt.body, stmt.orelse, stmt.finalbody] + [h.body for h in stmt.handlers]
                if any(self._has_loop_jump_in_block(b) for b in blocks):
                    return True
        return False

    def _apply_delete_target(self, target: ast.AST) -> None:
        if isinstance(target, (ast.Tuple, ast.List)):
            for elt in target.elts:
                self._apply_delete_target(elt)
        elif isinstance(target, ast.Subscript):
            k_str = self._resolve_static_str(target.slice)
            if k_str is not None:
                base_info = self._resolve_expr(target.value)
                if base_info.dict_box is not None:
                    base_info.dict_box.discard_key(k_str)
        elif isinstance(target, ast.Name):
            self._set_symbol(target.id, _EMPTY_SYMBOL)

    def _ensure_symbol_dict_box(self, name: str, added_keys: Set[str]) -> None:
        if not added_keys:
            return
        top_idx = len(self.scopes) - 1
        for idx in range(top_idx, 0, -1):
            is_cls_scope, frame = self.scopes[idx]
            if idx < top_idx and is_cls_scope:
                continue
            if name in frame:
                cur_info = frame[name]
                if not cur_info.is_type:
                    if cur_info.dict_box is not None:
                        cur_info.dict_box.add_keys(added_keys)
                    else:
                        updated = dataclasses.replace(
                            cur_info,
                            dict_box=_DictBox(added_keys),
                        )
                        frame[name] = updated
                        if (
                            idx == top_idx
                            and self._is_in_class_body()
                            and self._class_stack
                        ):
                            self.class_members[tuple(self._class_stack) + (name,)] = updated
                return

    def _resolve_static_str(self, node: Optional[ast.AST]) -> Optional[str]:
        if node is None:
            return None
        inner = _unwrap_subscript_slice(node)
        return self._resolve_expr(inner).const_str

    def _has_kwarg(self, node: ast.Call, target_kw: str) -> bool:
        for kw in node.keywords:
            if kw.arg == target_kw:
                return True
            if kw.arg is None:
                kw_box = self._resolve_expr(kw.value).dict_box
                if kw_box is not None and target_kw in kw_box:
                    return True
        return False

    def _is_none_annotation(self, ann_node: ast.AST) -> bool:
        if isinstance(ann_node, ast.Constant) and ann_node.value is None:
            return True
        return self._resolve_expr(ann_node).runtime_obj is type(None)

    def _annotation_denotes_type_object(
        self,
        ann_node: Optional[ast.AST],
        *,
        allow_optional: bool = True,
        _depth: int = 0,
    ) -> bool:
        if ann_node is None or _depth > 6:
            return False
        if (
            _depth == 0
            and isinstance(ann_node, ast.Constant)
            and isinstance(ann_node.value, str)
        ):
            try:
                parsed_ann = ast.parse(ann_node.value, mode="eval").body
            except SyntaxError:
                return False
            return self._annotation_denotes_type_object(
                parsed_ann,
                allow_optional=allow_optional,
                _depth=_depth + 1,
            )

        if isinstance(ann_node, ast.BinOp) and isinstance(ann_node.op, ast.BitOr):
            branches = _flatten_bitor(ann_node)
            if not allow_optional and any(
                self._is_none_annotation(b) for b in branches
            ):
                return False
            non_none = [b for b in branches if not self._is_none_annotation(b)]
            return bool(non_none) and all(
                self._annotation_denotes_type_object(
                    b,
                    allow_optional=allow_optional,
                    _depth=_depth + 1,
                )
                for b in non_none
            )

        if isinstance(ann_node, ast.Subscript):
            base_obj = self._resolve_expr(ann_node.value).runtime_obj
            if base_obj is builtins.type or base_obj is typing.Type:
                return True
            inner = _unwrap_subscript_slice(ann_node.slice)
            annotated_obj = getattr(typing, "Annotated", _UNSET)
            if annotated_obj is not _UNSET and base_obj is annotated_obj:
                first_elt = (
                    inner.elts[0]
                    if isinstance(inner, ast.Tuple) and inner.elts
                    else inner
                )
                return self._annotation_denotes_type_object(
                    first_elt,
                    allow_optional=allow_optional,
                    _depth=_depth + 1,
                )
            if base_obj is typing.Optional:
                if not allow_optional:
                    return False
                return self._annotation_denotes_type_object(
                    inner,
                    allow_optional=True,
                    _depth=_depth + 1,
                )
            if base_obj is typing.Union:
                elts = list(inner.elts) if isinstance(inner, ast.Tuple) else [inner]
                if not allow_optional and any(
                    self._is_none_annotation(e) for e in elts
                ):
                    return False
                non_none = [e for e in elts if not self._is_none_annotation(e)]
                return bool(non_none) and all(
                    self._annotation_denotes_type_object(
                        e,
                        allow_optional=allow_optional,
                        _depth=_depth + 1,
                    )
                    for e in non_none
                )
            return False

        resolved_obj = self._resolve_expr(ann_node).runtime_obj
        return resolved_obj is builtins.type or resolved_obj is typing.Type

    @staticmethod
    def _is_literal_none_expr(expr: Optional[ast.AST]) -> bool:
        if expr is None:
            return False
        if isinstance(expr, ast.Constant) and expr.value is None:
            return True
        return (
            isinstance(expr, ast.NamedExpr)
            and isinstance(expr.value, ast.Constant)
            and expr.value.value is None
        )

    def _arg_symbol_from_expr(self, expr: ast.AST) -> _SymbolInfo:
        if self._is_literal_none_expr(expr):
            return _EMPTY_SYMBOL
        return self._resolve_expr(expr)

    def _merge_symbol_infos(
        self,
        infos: List[_SymbolInfo],
        *,
        link_may_peers: bool = False,
    ) -> _SymbolInfo:
        if not infos:
            return _EMPTY_SYMBOL
        if len(infos) == 1:
            return infos[0] if _is_non_empty_symbol(infos[0]) else _EMPTY_SYMBOL

        any_type = any(i.is_type for i in infos)
        all_enum = any_type and all(i.is_enum_class for i in infos if i.is_type)
        any_factory = any(i.is_type_factory for i in infos)
        all_alias = all(i.is_type_alias for i in infos)
        all_literal = all(i.is_literal_form for i in infos)

        guards = [i.call_guard for i in infos if i.call_guard is not None]
        merged_guard = guards[0] if guards else None

        first_str = infos[0].const_str
        merged_str = (
            first_str
            if first_str is not None and all(i.const_str == first_str for i in infos)
            else None
        )

        first_bool = infos[0].const_bool
        merged_bool = (
            first_bool
            if first_bool is not None and all(i.const_bool is first_bool for i in infos)
            else None
        )

        merged_box: Optional[_DictBox] = None
        if not any_type and any(i.dict_box is not None for i in infos):
            non_none_boxes = [i.dict_box for i in infos if i.dict_box is not None]
            if (
                len(non_none_boxes) == len(infos)
                and len({id(b) for b in non_none_boxes}) == 1
            ):
                merged_box = non_none_boxes[0]
            else:
                union_keys: Set[str] = set()
                for b in non_none_boxes:
                    union_keys.update(b.keys)
                merged_box = _DictBox(union_keys)
                if link_may_peers:
                    for b in non_none_boxes:
                        if b is not merged_box:
                            merged_box.may_peers.add(b)
                            b.may_peers.add(merged_box)
                        for peer in tuple(b.may_peers):
                            if peer is not merged_box:
                                merged_box.may_peers.add(peer)
                                peer.may_peers.add(merged_box)

        first_mod = infos[0].module_name
        same_mod = first_mod is not None and all(
            i.module_name == first_mod
            and i.is_unknown_ext_module == infos[0].is_unknown_ext_module
            for i in infos
        )
        first_cls = infos[0].local_class_path
        same_cls = first_cls is not None and all(
            i.local_class_path == first_cls for i in infos
        )
        first_obj = infos[0].runtime_obj
        same_obj = first_obj is not _UNSET and all(
            i.runtime_obj is first_obj for i in infos
        )
        funcs = [i for i in infos if i.local_func is not None]
        same_func = (
            funcs[0]
            if funcs and all(i.local_func is funcs[0].local_func for i in funcs)
            else None
        )

        merged = _SymbolInfo(
            is_type=any_type,
            is_enum_class=all_enum,
            is_type_factory=any_factory,
            is_type_alias=all_alias,
            is_literal_form=all_literal,
            call_guard=merged_guard,
            module_name=first_mod if same_mod else None,
            is_unknown_ext_module=infos[0].is_unknown_ext_module if same_mod else False,
            local_class_path=first_cls if same_cls else None,
            const_str=merged_str,
            const_bool=merged_bool,
            dict_box=merged_box,
            local_func=same_func.local_func if same_func is not None else None,
            lexical_scopes=same_func.lexical_scopes if same_func is not None else None,
            runtime_obj=first_obj if same_obj else _UNSET,
        )
        return merged if _is_non_empty_symbol(merged) else _EMPTY_SYMBOL

    def _extract_pair_seq_keys(self, seq_node: ast.AST) -> Set[str]:
        keys: Set[str] = set()
        if isinstance(seq_node, (ast.List, ast.Tuple, ast.Set)):
            for elt in seq_node.elts:
                if isinstance(elt, (ast.Tuple, ast.List)) and len(elt.elts) == 2:
                    k_str = self._resolve_static_str(elt.elts[0])
                    if k_str is not None:
                        keys.add(k_str)
        return keys

    def _resolve_attribute(self, base_node: ast.AST, attr: str) -> _SymbolInfo:
        if attr == "__class__":
            return _SymbolInfo(is_type=True)
        base_info = self._resolve_expr(base_node)
        if base_info.module_name is not None:
            if not base_info.is_unknown_ext_module:
                std_info = _resolve_typing_or_stdlib_member(base_info.module_name, attr)
                if std_info is not None:
                    return std_info
                repo_info = _resolve_repo_module_attr(base_info.module_name, attr)
                if repo_info is not None:
                    return repo_info
                return _EMPTY_SYMBOL
            if _is_pascal_case(attr):
                return _SymbolInfo(is_type=True)
            if attr and not attr[0].isupper() and not attr.isupper():
                return _SymbolInfo(
                    module_name=f"{base_info.module_name}.{attr}",
                    is_unknown_ext_module=True,
                )
            return _EMPTY_SYMBOL

        if base_info.local_class_path is not None:
            return self.class_members.get(
                base_info.local_class_path + (attr,), _EMPTY_SYMBOL
            )

        if base_info.runtime_obj is not _UNSET and isinstance(
            base_info.runtime_obj, type
        ):
            try:
                if hasattr(base_info.runtime_obj, attr):
                    return _classify_runtime_object(getattr(base_info.runtime_obj, attr))
            except Exception:
                return _EMPTY_SYMBOL
            return _EMPTY_SYMBOL

        return _EMPTY_SYMBOL

    def _resolve_expr(self, node: ast.AST) -> _SymbolInfo:
        if isinstance(node, ast.Constant):
            if node.value is None:
                return _SymbolInfo(is_type=True)
            if isinstance(node.value, bool):
                return _SymbolInfo(const_bool=node.value)
            if isinstance(node.value, str) and len(node.value) <= _MAX_STATIC_STR_LEN:
                return _SymbolInfo(const_str=node.value)
            return _EMPTY_SYMBOL
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            inner_t = self._static_truthiness(node.operand)
            if inner_t is not None:
                return _SymbolInfo(const_bool=(not inner_t))
            return _EMPTY_SYMBOL
        if isinstance(node, ast.BoolOp):
            short_val = False if isinstance(node.op, ast.And) else True
            all_const_bool = True
            for v_node in node.values:
                v_info = self._resolve_expr(v_node)
                if v_info.const_bool is short_val:
                    return _SymbolInfo(const_bool=short_val)
                if v_info.const_bool is None:
                    all_const_bool = False
                    break
            if all_const_bool and node.values:
                return _SymbolInfo(const_bool=(not short_val))
            return _EMPTY_SYMBOL
        if isinstance(node, ast.JoinedStr):
            parts: List[str] = []
            total_len = 0
            for val in node.values:
                if isinstance(val, ast.Constant) and isinstance(val.value, str):
                    piece = val.value
                elif (
                    isinstance(val, ast.FormattedValue)
                    and val.format_spec is None
                    and val.conversion in (-1, 115)
                ):
                    inner_str = self._resolve_expr(val.value).const_str
                    if inner_str is None:
                        return _EMPTY_SYMBOL
                    piece = inner_str
                else:
                    return _EMPTY_SYMBOL
                total_len += len(piece)
                if total_len > _MAX_STATIC_STR_LEN:
                    return _EMPTY_SYMBOL
                parts.append(piece)
            return _SymbolInfo(const_str="".join(parts))
        if isinstance(node, ast.Name):
            found = self._lookup_symbol(node.id)
            return found if found is not None else _EMPTY_SYMBOL
        if isinstance(node, ast.Attribute):
            return self._resolve_attribute(node.value, node.attr)
        if isinstance(node, ast.Dict):
            keys: Set[str] = set()
            for k_node, v_node in zip(node.keys, node.values):
                if k_node is None:
                    v_box = self._resolve_expr(v_node).dict_box
                    if v_box is not None:
                        keys.update(v_box.keys)
                else:
                    k_str = self._resolve_static_str(k_node)
                    if k_str is not None:
                        keys.add(k_str)
            return _SymbolInfo(dict_box=_DictBox(keys))
        if isinstance(node, ast.IfExp):
            truth = self._static_truthiness(node.test)
            if truth is not None:
                branch = node.body if truth else node.orelse
                return self._resolve_expr(branch)
            if self._is_literal_none_expr(node.body) and self._is_literal_none_expr(
                node.orelse
            ):
                return _SymbolInfo(is_type=True)
            b_info = self._arg_symbol_from_expr(node.body)
            e_info = self._arg_symbol_from_expr(node.orelse)
            return self._merge_symbol_infos([b_info, e_info], link_may_peers=True)
        if isinstance(node, ast.Lambda):
            enclosing = tuple(
                (is_cls, frame) for is_cls, frame in self.scopes if not is_cls
            )
            return _SymbolInfo(local_func=node, lexical_scopes=enclosing)
        if isinstance(node, ast.Subscript):
            val_info = self._resolve_expr(node.value)
            if val_info.is_type and not val_info.is_enum_class:
                return _SymbolInfo(is_type=True)
            return _EMPTY_SYMBOL
        if isinstance(node, ast.Call):
            func_info = self._resolve_expr(node.func)
            if func_info.runtime_obj is builtins.getattr and len(node.args) >= 2:
                attr_str = self._resolve_static_str(node.args[1])
                if attr_str is not None:
                    return self._resolve_attribute(node.args[0], attr_str)
            if (
                func_info.runtime_obj in (importlib.import_module, builtins.__import__)
                and len(node.args) >= 1
            ):
                mod_str = self._resolve_static_str(node.args[0])
                if mod_str is not None:
                    return _resolve_module_binding(mod_str)
            if func_info.runtime_obj is builtins.bool and not node.keywords:
                if not node.args:
                    return _SymbolInfo(const_bool=False)
                if len(node.args) == 1 and not isinstance(
                    node.args[0], ast.Starred
                ):
                    arg_t = self._static_truthiness(node.args[0])
                    if arg_t is not None:
                        return _SymbolInfo(const_bool=arg_t)
            if func_info.runtime_obj is builtins.dict:
                d_keys: Set[str] = set()
                if node.args:
                    first_arg = node.args[0]
                    first_box = self._resolve_expr(first_arg).dict_box
                    if first_box is not None:
                        d_keys.update(first_box.keys)
                    d_keys.update(self._extract_pair_seq_keys(first_arg))
                for kw in node.keywords:
                    if kw.arg is not None:
                        d_keys.add(kw.arg)
                    else:
                        kw_box = self._resolve_expr(kw.value).dict_box
                        if kw_box is not None:
                            d_keys.update(kw_box.keys)
                return _SymbolInfo(dict_box=_DictBox(d_keys))
            if (
                isinstance(node.func, ast.Attribute)
                and node.func.attr == "fromkeys"
                and node.args
                and self._resolve_expr(node.func.value).runtime_obj is builtins.dict
            ):
                fk_keys: Set[str] = set()
                if isinstance(node.args[0], (ast.List, ast.Tuple, ast.Set)):
                    for elt in node.args[0].elts:
                        k_str = self._resolve_static_str(elt)
                        if k_str is not None:
                            fk_keys.add(k_str)
                return _SymbolInfo(dict_box=_DictBox(fk_keys))
            if (
                isinstance(node.func, ast.Attribute)
                and node.func.attr == "copy"
                and not node.args
                and not node.keywords
            ):
                base_box = self._resolve_expr(node.func.value).dict_box
                if base_box is not None:
                    return _SymbolInfo(dict_box=_DictBox(base_box.keys))
            if (
                node.args
                and getattr(func_info.runtime_obj, "__module__", "") == "copy"
                and getattr(func_info.runtime_obj, "__name__", "")
                in ("copy", "deepcopy")
            ):
                arg_info = self._resolve_expr(node.args[0])
                if arg_info.dict_box is not None:
                    return dataclasses.replace(
                        arg_info, dict_box=_DictBox(arg_info.dict_box.keys)
                    )
                return arg_info
            if func_info.call_guard == "partial" and node.args:
                target_info = self._resolve_expr(node.args[0])
                if target_info.call_guard is not None or target_info.is_type_factory:
                    return _SymbolInfo(
                        is_type_factory=target_info.is_type_factory,
                        call_guard=target_info.call_guard,
                    )
            if func_info.runtime_obj is dataclasses.dataclass:
                if node.args or self._has_kwarg(node, "cls"):
                    return _SymbolInfo(is_type=True)
                return _SymbolInfo(is_type_factory=True)
            if func_info.is_enum_class:
                if len(node.args) >= 2 or self._has_kwarg(node, "names"):
                    return _SymbolInfo(is_type=True, is_enum_class=True)
                return _EMPTY_SYMBOL
            if func_info.is_type_factory:
                return _SymbolInfo(is_type=True)
            if func_info.local_func is not None and self._resolve_call_depth < 2:
                return self._resolve_local_call_return(func_info, node)
            return _EMPTY_SYMBOL
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            l_str = self._resolve_expr(node.left).const_str
            r_str = self._resolve_expr(node.right).const_str
            if (
                l_str is not None
                and r_str is not None
                and len(l_str) + len(r_str) <= _MAX_STATIC_STR_LEN
            ):
                return _SymbolInfo(const_str=l_str + r_str)
            return _EMPTY_SYMBOL
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
            leaf_infos = [self._resolve_expr(leaf) for leaf in _flatten_bitor(node)]
            if any(info.is_type for info in leaf_infos):
                return _SymbolInfo(is_type=True)
            if any(info.dict_box is not None for info in leaf_infos):
                merged_keys: Set[str] = set()
                for info in leaf_infos:
                    if info.dict_box is not None:
                        merged_keys.update(info.dict_box.keys)
                return _SymbolInfo(dict_box=_DictBox(merged_keys))
            return _EMPTY_SYMBOL
        if isinstance(node, ast.NamedExpr):
            return self._resolve_expr(node.value)
        return _EMPTY_SYMBOL

    def _build_call_fn_scope(
        self,
        func_node: Union[ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda],
        call_node: ast.Call,
    ) -> Tuple[Dict[str, _SymbolInfo], bool]:
        pos_params = list(func_node.args.posonlyargs) + list(func_node.args.args)
        kwonly_params = list(func_node.args.kwonlyargs)
        posonly_names = {p.arg for p in func_node.args.posonlyargs}
        formal_names = {p.arg for p in pos_params} | {p.arg for p in kwonly_params}

        fn_scope: Dict[str, _SymbolInfo] = {}
        for p in pos_params + kwonly_params:
            if self._annotation_denotes_type_object(p.annotation, allow_optional=True):
                fn_scope[p.arg] = _SymbolInfo(is_type=True)
            else:
                fn_scope[p.arg] = _EMPTY_SYMBOL
        if func_node.args.vararg is not None:
            fn_scope[func_node.args.vararg.arg] = _EMPTY_SYMBOL
        if func_node.args.kwarg is not None:
            fn_scope[func_node.args.kwarg.arg] = _EMPTY_SYMBOL

        has_interesting = False
        num_pos_defaults = len(func_node.args.defaults)
        if num_pos_defaults:
            for p, d_node in zip(
                pos_params[-num_pos_defaults:], func_node.args.defaults
            ):
                d_info = self._arg_symbol_from_expr(d_node)
                if _is_non_empty_symbol(d_info):
                    fn_scope[p.arg] = d_info
                    has_interesting = True
        for p, kd_node in zip(kwonly_params, func_node.args.kw_defaults):
            if kd_node is not None:
                kd_info = self._arg_symbol_from_expr(kd_node)
                if _is_non_empty_symbol(kd_info):
                    fn_scope[p.arg] = kd_info
                    has_interesting = True

        if (
            isinstance(func_node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and pos_params
            and any(
                isinstance(d, ast.Name) and d.id == "classmethod"
                for d in func_node.decorator_list
            )
        ):
            fn_scope[pos_params[0].arg] = _SymbolInfo(is_type=True)
            pos_params = pos_params[1:]

        for idx, arg_node in enumerate(call_node.args):
            if isinstance(arg_node, ast.Starred):
                break
            arg_info = self._arg_symbol_from_expr(arg_node)
            if (
                arg_info.is_type
                or arg_info.is_type_factory
                or arg_info.call_guard is not None
                or arg_info.const_str is not None
                or arg_info.const_bool is not None
                or arg_info.dict_box is not None
                or arg_info.local_func is not None
            ):
                has_interesting = True
            if idx < len(pos_params):
                fn_scope[pos_params[idx].arg] = (
                    arg_info if _is_non_empty_symbol(arg_info) else _EMPTY_SYMBOL
                )

        extra_kw_keys: Set[str] = set()
        for kw in call_node.keywords:
            if kw.arg is not None:
                kw_info = self._arg_symbol_from_expr(kw.value)
                if (
                    kw_info.is_type
                    or kw_info.is_type_factory
                    or kw_info.call_guard is not None
                    or kw_info.const_str is not None
                    or kw_info.const_bool is not None
                    or kw_info.dict_box is not None
                    or kw_info.local_func is not None
                ):
                    has_interesting = True
                if kw.arg in formal_names and kw.arg not in posonly_names:
                    fn_scope[kw.arg] = (
                        kw_info if _is_non_empty_symbol(kw_info) else _EMPTY_SYMBOL
                    )
                else:
                    extra_kw_keys.add(kw.arg)
            else:
                spread_info = self._resolve_expr(kw.value)
                for k in spread_info.dict_keys:
                    if k not in formal_names or k in posonly_names:
                        extra_kw_keys.add(k)
                if isinstance(kw.value, ast.Dict):
                    for k_node, v_node in zip(kw.value.keys, kw.value.values):
                        k_str = self._resolve_static_str(k_node)
                        if (
                            k_str is not None
                            and k_str in formal_names
                            and k_str not in posonly_names
                        ):
                            v_info = self._arg_symbol_from_expr(v_node)
                            if _is_non_empty_symbol(v_info):
                                fn_scope[k_str] = v_info
                                has_interesting = True

        if func_node.args.kwarg is not None and extra_kw_keys:
            fn_scope[func_node.args.kwarg.arg] = _SymbolInfo(
                dict_box=_DictBox(extra_kw_keys)
            )
            has_interesting = True

        return fn_scope, has_interesting

    def _collect_return_infos(
        self,
        stmts: List[ast.stmt],
        out: List[_SymbolInfo],
    ) -> None:
        for stmt in stmts:
            if isinstance(
                stmt,
                (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef),
            ):
                continue
            if isinstance(stmt, ast.Assign):
                if isinstance(stmt.value, ast.Call):
                    self._apply_call_dict_mutation(stmt.value)
                val_info = self._resolve_expr(stmt.value)
                for tgt in stmt.targets:
                    self._bind_target(tgt, stmt.value, val_info)
            elif isinstance(stmt, ast.AnnAssign) and stmt.value is not None:
                if isinstance(stmt.value, ast.Call):
                    self._apply_call_dict_mutation(stmt.value)
                self._bind_target(
                    stmt.target, stmt.value, self._resolve_expr(stmt.value)
                )
            elif isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call):
                self._apply_call_dict_mutation(stmt.value)
            elif isinstance(stmt, ast.Delete):
                for target in stmt.targets:
                    self._apply_delete_target(target)
            elif isinstance(stmt, ast.Return):
                if stmt.value is None:
                    out.append(_EMPTY_SYMBOL)
                else:
                    ret_info = self._arg_symbol_from_expr(stmt.value)
                    if ret_info.dict_box is not None:
                        ret_info = dataclasses.replace(
                            ret_info, dict_box=_DictBox(ret_info.dict_box.keys)
                        )
                    out.append(ret_info)
                break
            elif isinstance(stmt, (ast.Raise, ast.Break, ast.Continue)):
                break
            elif isinstance(stmt, (ast.For, ast.AsyncFor)):
                iter_state = self._static_iterable_state(stmt.iter)
                if iter_state is False:
                    self._collect_return_infos(stmt.orelse, out)
                elif iter_state is None or self._has_conditional_loop_jump(stmt.body):
                    def _collect_for() -> None:
                        self._bind_target_from_iter(stmt.target, stmt.iter)
                        self._collect_return_infos(stmt.body, out)
                    self._run_maybe_branch(_collect_for)
                    self._collect_return_infos(stmt.orelse, out)
                else:
                    self._bind_target_from_iter(stmt.target, stmt.iter)
                    self._collect_return_infos(stmt.body, out)
                    if not self._has_loop_jump_in_block(stmt.body, break_only=True):
                        self._collect_return_infos(stmt.orelse, out)
            elif isinstance(stmt, ast.If):
                truth = self._static_truthiness(stmt.test)
                if truth is not None:
                    branch = stmt.body if truth else stmt.orelse
                    self._collect_return_infos(branch, out)
                else:
                    self._run_two_branches(
                        None,
                        lambda: self._collect_return_infos(stmt.body, out),
                        lambda: self._collect_return_infos(stmt.orelse, out),
                        true_terminates=any(
                            self._stmt_always_terminates(s) for s in stmt.body
                        ),
                        false_terminates=any(
                            self._stmt_always_terminates(s) for s in stmt.orelse
                        ),
                    )
                if self._stmt_always_terminates(stmt):
                    break
            elif isinstance(stmt, ast.While):
                truth = self._static_truthiness(stmt.test)
                if truth is False:
                    self._collect_return_infos(stmt.orelse, out)
                elif truth is None or self._has_conditional_loop_jump(stmt.body):
                    self._run_maybe_branch(
                        lambda: self._collect_return_infos(stmt.body, out)
                    )
                    self._collect_return_infos(stmt.orelse, out)
                else:
                    self._collect_return_infos(stmt.body, out)
            elif isinstance(stmt, (ast.With, ast.AsyncWith)):
                self._collect_return_infos(stmt.body, out)
            elif isinstance(stmt, ast.Try):
                if not stmt.handlers:
                    self._collect_return_infos(stmt.body, out)
                    self._collect_return_infos(stmt.orelse, out)
                    self._collect_return_infos(stmt.finalbody, out)
                else:
                    before = self._snapshot_state()
                    self._collect_return_infos(stmt.body, out)
                    try_body_state = self._snapshot_state()
                    handler_entry = self._merge_states(before, try_body_state)
                    body_term = any(
                        self._stmt_always_terminates(s) for s in stmt.body
                    )
                    if not body_term:
                        self._collect_return_infos(stmt.orelse, out)
                    normal_term = body_term or any(
                        self._stmt_always_terminates(s) for s in stmt.orelse
                    )
                    normal_state = self._snapshot_state()
                    non_term: List[_VisitorState] = (
                        [] if normal_term else [normal_state]
                    )
                    all_st: List[_VisitorState] = [handler_entry, normal_state]
                    for handler in stmt.handlers:
                        self._apply_state(self._clone_state_from(*handler_entry))
                        if handler.name:
                            self._set_symbol(handler.name, _EMPTY_SYMBOL)
                        self._collect_return_infos(handler.body, out)
                        h_st = self._snapshot_state()
                        all_st.append(h_st)
                        if not any(
                            self._stmt_always_terminates(s) for s in handler.body
                        ):
                            non_term.append(h_st)
                    chosen = non_term if non_term else all_st
                    self._apply_state(
                        self._clone_state_from(*self._merge_state_list(chosen))
                    )
                    self._collect_return_infos(stmt.finalbody, out)

    def _resolve_local_call_return(
        self,
        func_info: _SymbolInfo,
        call_node: ast.Call,
    ) -> _SymbolInfo:
        func_node = func_info.local_func
        if func_node is None:
            return _EMPTY_SYMBOL
        fn_scope, _ = self._build_call_fn_scope(func_node, call_node)
        base_frames = (
            (self.scopes[0], self.scopes[1]) + tuple(func_info.lexical_scopes[2:])
            if func_info.lexical_scopes and len(self.scopes) >= 2
            else tuple(self.scopes[:2])
        )
        box_memo: _CloneBoxMemo = {}
        cloned_fn_scope = self._clone_frame_boxes(fn_scope, box_memo)
        saved_scopes = self.scopes
        saved_class_stack = self._class_stack
        saved_class_members = self.class_members
        saved_loop_exits = self._loop_exit_stack
        saved_try_stack = self._try_stack
        self._resolve_call_depth += 1
        try:
            self.scopes = [
                (is_cls, self._clone_frame_boxes(frame, box_memo))
                for is_cls, frame in base_frames
            ] + [(False, cloned_fn_scope)]
            self.class_members = {
                k: self._clone_symbol_boxes(v, box_memo)
                for k, v in saved_class_members.items()
            }
            self._relink_cloned_box_peers(box_memo)
            self._class_stack = []
            self._loop_exit_stack = []
            self._try_stack = []
            if isinstance(func_node, ast.Lambda):
                return self._arg_symbol_from_expr(func_node.body)
            self._preseed_block_definitions(
                func_node.body,
                cloned_fn_scope,
                (f"<fn:{func_node.name}>",),
            )
            ret_infos: List[_SymbolInfo] = []
            self._collect_return_infos(func_node.body, ret_infos)
        finally:
            self._resolve_call_depth -= 1
            self.class_members = saved_class_members
            self._class_stack = saved_class_stack
            self._loop_exit_stack = saved_loop_exits
            self._try_stack = saved_try_stack
            self.scopes = saved_scopes

        if not ret_infos:
            return _EMPTY_SYMBOL
        if len(ret_infos) == 1:
            return ret_infos[0]
        all_type = all(r.is_type for r in ret_infos)
        all_enum = all_type and all(r.is_enum_class for r in ret_infos)
        all_factory = all(r.is_type_factory for r in ret_infos)
        guards = {r.call_guard for r in ret_infos}
        shared_guard = next(iter(guards)) if len(guards) == 1 else None
        first_str = ret_infos[0].const_str
        shared_str = (
            first_str
            if first_str is not None and all(r.const_str == first_str for r in ret_infos)
            else None
        )
        first_bool = ret_infos[0].const_bool
        shared_bool = (
            first_bool
            if first_bool is not None and all(r.const_bool is first_bool for r in ret_infos)
            else None
        )
        common_box: Optional[_DictBox] = None
        if not all_type and any(r.dict_box is not None for r in ret_infos):
            common_keys = set(ret_infos[0].dict_keys)
            for r in ret_infos[1:]:
                common_keys.intersection_update(r.dict_keys)
            if common_keys:
                common_box = _DictBox(common_keys)
        res = _SymbolInfo(
            is_type=all_type,
            is_enum_class=all_enum,
            is_type_factory=all_factory,
            call_guard=shared_guard,
            const_str=shared_str,
            const_bool=shared_bool,
            dict_box=common_box,
        )
        return res if _is_non_empty_symbol(res) else _EMPTY_SYMBOL

    def _replay_local_call(
        self,
        func_info: _SymbolInfo,
        call_node: ast.Call,
    ) -> None:
        func_node = func_info.local_func
        if func_node is None or self._call_replay_depth >= 2:
            return
        fn_scope, has_interesting = self._build_call_fn_scope(func_node, call_node)
        if not has_interesting:
            return
        sig = (
            id(func_node),
            tuple(
                sorted(
                    (
                        k,
                        v.is_type,
                        v.is_enum_class,
                        v.is_type_factory,
                        v.is_literal_form,
                        v.call_guard,
                        v.const_str,
                        v.const_bool,
                        tuple(sorted(v.dict_keys)),
                        v.dict_box is not None,
                        id(v.local_func) if v.local_func is not None else 0,
                        id(v.runtime_obj) if v.runtime_obj is not _UNSET else 0,
                    )
                    for k, v in fn_scope.items()
                    if _is_non_empty_symbol(v)
                )
            ),
        )
        if sig in self._replayed_calls:
            return
        self._replayed_calls.add(sig)

        base_frames = (
            (self.scopes[0], self.scopes[1]) + tuple(func_info.lexical_scopes[2:])
            if func_info.lexical_scopes and len(self.scopes) >= 2
            else tuple(self.scopes[:2])
        )
        box_memo: _CloneBoxMemo = {}
        cloned_fn_scope = self._clone_frame_boxes(fn_scope, box_memo)
        saved_scopes = self.scopes
        saved_class_stack = self._class_stack
        saved_class_members = self.class_members
        saved_type_depth = self._unconditional_type_depth
        saved_loop_exits = self._loop_exit_stack
        saved_try_stack = self._try_stack
        self._call_replay_depth += 1
        try:
            self.scopes = [
                (is_cls, self._clone_frame_boxes(frame, box_memo))
                for is_cls, frame in base_frames
            ] + [(False, cloned_fn_scope)]
            self.class_members = {
                k: self._clone_symbol_boxes(v, box_memo)
                for k, v in saved_class_members.items()
            }
            self._relink_cloned_box_peers(box_memo)
            self._class_stack = []
            self._unconditional_type_depth = 0
            self._loop_exit_stack = []
            self._try_stack = []
            if isinstance(func_node, ast.Lambda):
                self.visit(func_node.body)
            else:
                self._preseed_block_definitions(
                    func_node.body,
                    cloned_fn_scope,
                    (f"<fn:{func_node.name}>",),
                )
                self._visit_stmt_block(func_node.body)
        finally:
            self._call_replay_depth -= 1
            self._unconditional_type_depth = saved_type_depth
            self.class_members = saved_class_members
            self._class_stack = saved_class_stack
            self._loop_exit_stack = saved_loop_exits
            self._try_stack = saved_try_stack
            self.scopes = saved_scopes

    def _is_type_operand(self, node: ast.AST) -> bool:
        return self._resolve_expr(node).is_type

    def _is_type_alias_annotation(self, annotation: ast.AST) -> bool:
        ann_info = self._resolve_expr(annotation)
        if ann_info.is_type_alias:
            return True
        if isinstance(annotation, ast.Name) and annotation.id == "TypeAlias":
            return self._lookup_symbol("TypeAlias") is None
        return False

    def _bind_target(
        self,
        target: ast.AST,
        value_node: Optional[ast.AST],
        val_info: _SymbolInfo,
    ) -> None:
        if isinstance(target, ast.Name):
            self._set_symbol(
                target.id,
                val_info if _is_non_empty_symbol(val_info) else _EMPTY_SYMBOL,
            )
            return
        if isinstance(target, (ast.Tuple, ast.List)):
            if (
                value_node is not None
                and isinstance(value_node, (ast.Tuple, ast.List))
                and len(target.elts) == len(value_node.elts)
            ):
                for tgt_elt, val_elt in zip(target.elts, value_node.elts):
                    self._bind_target(tgt_elt, val_elt, self._resolve_expr(val_elt))
            else:
                for tgt_elt in target.elts:
                    self._bind_target(tgt_elt, None, _EMPTY_SYMBOL)
            return
        if isinstance(target, ast.Starred):
            self._bind_target(target.value, None, _EMPTY_SYMBOL)
            return
        if isinstance(target, ast.Subscript):
            str_key = self._resolve_static_str(target.slice)
            if str_key is not None:
                base_info = self._resolve_expr(target.value)
                if base_info.dict_box is not None:
                    base_info.dict_box.add_key(str_key)
                elif isinstance(target.value, ast.Name):
                    self._ensure_symbol_dict_box(target.value.id, {str_key})

    def _collect_iter_target_bindings(
        self,
        target: ast.AST,
        elts: List[Optional[ast.AST]],
        out: Dict[str, List[_SymbolInfo]],
    ) -> None:
        if isinstance(target, ast.Name):
            non_null_elts = [e for e in elts if e is not None]
            all_none = bool(non_null_elts) and len(non_null_elts) == len(elts) and all(
                self._is_literal_none_expr(e) for e in non_null_elts
            )
            infos: List[_SymbolInfo] = []
            for elt in elts:
                if elt is None:
                    infos.append(_EMPTY_SYMBOL)
                elif all_none:
                    infos.append(self._resolve_expr(elt))
                else:
                    infos.append(self._arg_symbol_from_expr(elt))
            out.setdefault(target.id, []).extend(infos or [_EMPTY_SYMBOL])
            return
        if isinstance(target, (ast.Tuple, ast.List)):
            star_indices = [
                idx
                for idx, sub in enumerate(target.elts)
                if isinstance(sub, ast.Starred)
            ]
            if not star_indices:
                n = len(target.elts)
                for idx, sub_tgt in enumerate(target.elts):
                    sub_elts: List[Optional[ast.AST]] = []
                    for elt in elts:
                        if (
                            isinstance(elt, (ast.Tuple, ast.List))
                            and not any(isinstance(x, ast.Starred) for x in elt.elts)
                            and len(elt.elts) == n
                        ):
                            sub_elts.append(elt.elts[idx])
                        else:
                            sub_elts.append(None)
                    self._collect_iter_target_bindings(sub_tgt, sub_elts, out)
            elif len(star_indices) == 1:
                s_idx = star_indices[0]
                prefix_len = s_idx
                suffix_len = len(target.elts) - s_idx - 1
                for idx, sub_tgt in enumerate(target.elts):
                    if idx == s_idx and isinstance(sub_tgt, ast.Starred):
                        self._collect_iter_target_bindings(sub_tgt.value, [None], out)
                        continue
                    sub_elts = []
                    for elt in elts:
                        if (
                            isinstance(elt, (ast.Tuple, ast.List))
                            and not any(isinstance(x, ast.Starred) for x in elt.elts)
                            and len(elt.elts) >= prefix_len + suffix_len
                        ):
                            if idx < prefix_len:
                                sub_elts.append(elt.elts[idx])
                            else:
                                offset = len(target.elts) - idx
                                sub_elts.append(elt.elts[len(elt.elts) - offset])
                        else:
                            sub_elts.append(None)
                    self._collect_iter_target_bindings(sub_tgt, sub_elts, out)
            else:
                for sub_tgt in target.elts:
                    inner = (
                        sub_tgt.value if isinstance(sub_tgt, ast.Starred) else sub_tgt
                    )
                    self._collect_iter_target_bindings(inner, [None], out)
            return
        if isinstance(target, ast.Starred):
            self._collect_iter_target_bindings(target.value, [None], out)

    def _bind_target_from_iter(self, target: ast.AST, iter_node: ast.AST) -> None:
        if isinstance(iter_node, (ast.List, ast.Tuple, ast.Set)) and iter_node.elts:
            flat_elts: List[Optional[ast.AST]] = []
            for elt in iter_node.elts:
                if isinstance(elt, ast.Starred):
                    if isinstance(elt.value, (ast.List, ast.Tuple, ast.Set)):
                        for sub in elt.value.elts:
                            flat_elts.append(
                                None if isinstance(sub, ast.Starred) else sub
                            )
                    else:
                        flat_elts.append(None)
                else:
                    flat_elts.append(elt)
            if flat_elts:
                collected: Dict[str, List[_SymbolInfo]] = {}
                self._collect_iter_target_bindings(target, flat_elts, collected)
                if collected:
                    for name, infos in collected.items():
                        self._set_symbol(
                            name,
                            self._merge_symbol_infos(
                                infos, link_may_peers=True
                            ),
                        )
                    return
        self._bind_target(target, None, _EMPTY_SYMBOL)

    def visit_Subscript(self, node: ast.Subscript) -> None:
        self.visit(node.value)
        if self._resolve_expr(node.value).is_literal_form:
            saved = self._unconditional_type_depth
            self._unconditional_type_depth = 0
            try:
                self.visit(node.slice)
            finally:
                self._unconditional_type_depth = saved
        else:
            self.visit(node.slice)

    def _visit_type_value_expr(self, expr: ast.AST) -> None:
        self._unconditional_type_depth += 1
        try:
            self.visit(expr)
        finally:
            self._unconditional_type_depth -= 1

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            if alias.asname:
                self._set_symbol(alias.asname, _resolve_module_binding(alias.name))
            else:
                top = alias.name.split(".")[0]
                self._set_symbol(top, _resolve_module_binding(top))

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        if node.module == "__future__":
            return
        resolved_mod = (
            _resolve_relative_module_name(self.rel_path, node.module, node.level)
            if node.level > 0
            else node.module
        )
        for alias in node.names:
            if alias.name == "*":
                for name, info in _resolve_star_import(resolved_mod).items():
                    self._set_symbol(name, info)
            else:
                bound = alias.asname or alias.name
                self._set_symbol(
                    bound, _resolve_imported_symbol(resolved_mod, alias.name)
                )

    def visit_Module(self, node: ast.Module) -> None:
        self._visit_stmt_block(node.body)

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        for dec in node.decorator_list:
            self.visit(dec)
        for base in node.bases:
            self.visit(base)
        for kw in node.keywords:
            self.visit(kw.value)

        cls_path = tuple(self._class_stack) + (node.name,)
        is_enum = any(self._resolve_expr(base).is_enum_class for base in node.bases)
        cls_info = _SymbolInfo(
            is_type=True,
            is_enum_class=is_enum,
            local_class_path=cls_path,
        )
        self._set_symbol(node.name, cls_info)

        class_scope: Dict[str, _SymbolInfo] = {}
        self._preseed_block_definitions(node.body, class_scope, cls_path)
        self._class_stack.append(node.name)
        self.scopes.append((True, class_scope))
        try:
            self._visit_stmt_block(node.body)
        finally:
            self.scopes.pop()
            self._class_stack.pop()

    def _visit_function_like(
        self,
        node: Union[ast.FunctionDef, ast.AsyncFunctionDef],
    ) -> None:
        for dec in node.decorator_list:
            self.visit(dec)
        for default in node.args.defaults:
            self.visit(default)
        for kw_default in node.args.kw_defaults:
            if kw_default is not None:
                self.visit(kw_default)

        ret_is_factory = node.returns is not None and self._annotation_denotes_type_object(
            node.returns, allow_optional=False
        )
        enclosing = tuple(
            (is_cls, frame) for is_cls, frame in self.scopes if not is_cls
        )
        self._set_symbol(
            node.name,
            _SymbolInfo(
                is_type_factory=ret_is_factory,
                local_func=node,
                lexical_scopes=enclosing,
            ),
        )
        fn_scope: Dict[str, _SymbolInfo] = {}
        for arg in (
            list(node.args.posonlyargs)
            + list(node.args.args)
            + list(node.args.kwonlyargs)
        ):
            if self._annotation_denotes_type_object(
                arg.annotation, allow_optional=True
            ):
                fn_scope[arg.arg] = _SymbolInfo(is_type=True)
            else:
                fn_scope[arg.arg] = _EMPTY_SYMBOL
        if node.args.vararg is not None:
            fn_scope[node.args.vararg.arg] = _EMPTY_SYMBOL
        if node.args.kwarg is not None:
            fn_scope[node.args.kwarg.arg] = _EMPTY_SYMBOL
        self._preseed_block_definitions(
            node.body,
            fn_scope,
            tuple(self._class_stack) + (f"<fn:{node.name}>",),
        )

        self._run_in_isolated_scopes(
            lambda: self._visit_stmt_block(node.body),
            extra_top_frame=(False, fn_scope),
        )

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._visit_function_like(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._visit_function_like(node)

    def visit_Lambda(self, node: ast.Lambda) -> None:
        for default in node.args.defaults:
            self.visit(default)
        for kw_default in node.args.kw_defaults:
            if kw_default is not None:
                self.visit(kw_default)
        lam_scope: Dict[str, _SymbolInfo] = {}
        for arg in (
            list(node.args.posonlyargs)
            + list(node.args.args)
            + list(node.args.kwonlyargs)
        ):
            if self._annotation_denotes_type_object(
                arg.annotation, allow_optional=True
            ):
                lam_scope[arg.arg] = _SymbolInfo(is_type=True)
            else:
                lam_scope[arg.arg] = _EMPTY_SYMBOL
        if node.args.vararg is not None:
            lam_scope[node.args.vararg.arg] = _EMPTY_SYMBOL
        if node.args.kwarg is not None:
            lam_scope[node.args.kwarg.arg] = _EMPTY_SYMBOL
        saved_depth = self._unconditional_type_depth
        self._unconditional_type_depth = 0
        try:
            self._run_in_isolated_scopes(
                lambda: self.visit(node.body),
                extra_top_frame=(False, lam_scope),
            )
        finally:
            self._unconditional_type_depth = saved_depth

    def _visit_boolop_values(
        self,
        is_and: bool,
        values: List[ast.AST],
    ) -> None:
        if not values:
            return
        head = values[0]
        self.visit(head)
        tail = values[1:]
        if not tail:
            return
        truth = self._static_truthiness(head)
        short_val = False if is_and else True
        if truth is short_val:
            def _visit_short_circuited() -> None:
                for expr in tail:
                    self.visit(expr)
            self._run_in_isolated_scopes(_visit_short_circuited)
            return
        if truth is not None:
            self._visit_boolop_values(is_and, tail)
            return
        self._run_maybe_branch(lambda: self._visit_boolop_values(is_and, tail))

    def visit_BoolOp(self, node: ast.BoolOp) -> None:
        self._visit_boolop_values(isinstance(node.op, ast.And), node.values)

    def _visit_comprehension_ifs(
        self,
        generators: List[ast.comprehension],
        body_nodes: List[ast.AST],
        gen_idx: int,
        if_idx: int,
    ) -> None:
        gen = generators[gen_idx]
        if if_idx >= len(gen.ifs):
            if gen_idx + 1 < len(generators):
                self._visit_comprehension_gen(
                    generators, body_nodes, gen_idx + 1, iter_visited=False
                )
            else:
                for bnode in body_nodes:
                    self.visit(bnode)
            return

        cond = gen.ifs[if_idx]
        self.visit(cond)
        c_truth = self._static_truthiness(cond)

        def _continue_after_if() -> None:
            self._visit_comprehension_ifs(
                generators, body_nodes, gen_idx, if_idx + 1
            )

        if c_truth is False:
            self._run_in_isolated_scopes(_continue_after_if)
            return
        if c_truth is None:
            self._run_maybe_branch(_continue_after_if)
            return
        _continue_after_if()

    def _visit_comprehension_gen(
        self,
        generators: List[ast.comprehension],
        body_nodes: List[ast.AST],
        gen_idx: int,
        *,
        iter_visited: bool = False,
    ) -> None:
        gen = generators[gen_idx]
        if not iter_visited:
            self.visit(gen.iter)
        it_state = self._static_iterable_state(gen.iter)

        def _bind_and_continue() -> None:
            self.visit(gen.target)
            self._bind_target_from_iter(gen.target, gen.iter)
            self._visit_comprehension_ifs(generators, body_nodes, gen_idx, 0)

        if it_state is False:
            self._run_in_isolated_scopes(_bind_and_continue)
            return
        if it_state is None:
            self._run_maybe_branch(_bind_and_continue)
            return
        _bind_and_continue()

    def _visit_comprehension_like(
        self,
        generators: List[ast.comprehension],
        body_nodes: List[ast.AST],
        *,
        lazy: bool = False,
    ) -> None:
        if not generators:
            for bnode in body_nodes:
                self.visit(bnode)
            return
        self.visit(generators[0].iter)
        if lazy:
            self._run_in_isolated_scopes(
                lambda: self._visit_comprehension_gen(
                    generators, body_nodes, 0, iter_visited=True
                ),
                extra_top_frame=(False, {}),
            )
            return

        self.scopes.append((False, {}))
        try:
            self._visit_comprehension_gen(
                generators, body_nodes, 0, iter_visited=True
            )
        finally:
            self.scopes.pop()

    def visit_ListComp(self, node: ast.ListComp) -> None:
        self._visit_comprehension_like(node.generators, [node.elt])

    def visit_SetComp(self, node: ast.SetComp) -> None:
        self._visit_comprehension_like(node.generators, [node.elt])

    def visit_GeneratorExp(self, node: ast.GeneratorExp) -> None:
        self._visit_comprehension_like(
            node.generators, [node.elt], lazy=True
        )

    def visit_DictComp(self, node: ast.DictComp) -> None:
        self._visit_comprehension_like(node.generators, [node.key, node.value])

    def visit_IfExp(self, node: ast.IfExp) -> None:
        saved = self._unconditional_type_depth
        self._unconditional_type_depth = 0
        try:
            self.visit(node.test)
        finally:
            self._unconditional_type_depth = saved
        self._run_two_branches(
            self._static_truthiness(node.test),
            lambda: self.visit(node.body),
            lambda: self.visit(node.orelse),
        )

    def visit_If(self, node: ast.If) -> None:
        self.visit(node.test)
        self._run_two_branches(
            self._static_truthiness(node.test),
            lambda: self._visit_stmt_block(node.body),
            lambda: self._visit_stmt_block(node.orelse),
            true_terminates=any(
                self._stmt_always_terminates(s) for s in node.body
            ),
            false_terminates=any(
                self._stmt_always_terminates(s) for s in node.orelse
            ),
        )

    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        self.visit(node.target)
        if node.value is not None:
            if self._is_type_alias_annotation(node.annotation):
                self._visit_type_value_expr(node.value)
                self._bind_target(node.target, node.value, _SymbolInfo(is_type=True))
            else:
                self.visit(node.value)
                self._bind_target(
                    node.target, node.value, self._resolve_expr(node.value)
                )

    def visit_Assign(self, node: ast.Assign) -> None:
        for target in node.targets:
            self.visit(target)
        self.visit(node.value)
        val_info = self._resolve_expr(node.value)
        for target in node.targets:
            self._bind_target(target, node.value, val_info)

    def visit_AugAssign(self, node: ast.AugAssign) -> None:
        self.visit(node.target)
        self.visit(node.value)
        if isinstance(node.op, ast.BitOr):
            is_union = (
                self._unconditional_type_depth > 0
                or self._is_type_operand(node.target)
                or self._is_type_operand(node.value)
            )
            if is_union:
                self._add_violation(
                    node.lineno,
                    "runtime type union 'X | Y' requires Python 3.10+",
                )
                self._bind_target(node.target, None, _SymbolInfo(is_type=True))
            else:
                target_info = self._resolve_expr(node.target)
                rhs_info = self._resolve_expr(node.value)
                rhs_keys = (
                    set(rhs_info.dict_box.keys)
                    if rhs_info.dict_box is not None
                    else self._extract_pair_seq_keys(node.value)
                )
                if target_info.dict_box is not None:
                    target_info.dict_box.add_keys(rhs_keys)
                elif rhs_info.dict_box is not None or rhs_keys:
                    self._bind_target(
                        node.target,
                        None,
                        _SymbolInfo(dict_box=_DictBox(rhs_keys)),
                    )
                else:
                    self._bind_target(node.target, None, _EMPTY_SYMBOL)
        elif isinstance(node.op, ast.Add) and isinstance(node.target, ast.Name):
            lhs_str = (self._lookup_symbol(node.target.id) or _EMPTY_SYMBOL).const_str
            rhs_str = self._resolve_expr(node.value).const_str
            if (
                lhs_str is not None
                and rhs_str is not None
                and len(lhs_str) + len(rhs_str) <= _MAX_STATIC_STR_LEN
            ):
                self._bind_target(
                    node.target,
                    None,
                    _SymbolInfo(const_str=lhs_str + rhs_str),
                )
            else:
                self._bind_target(node.target, None, _EMPTY_SYMBOL)
        else:
            self._bind_target(node.target, None, _EMPTY_SYMBOL)

    def visit_Delete(self, node: ast.Delete) -> None:
        for target in node.targets:
            self.visit(target)
            self._apply_delete_target(target)

    def visit_NamedExpr(self, node: ast.NamedExpr) -> None:
        self.visit(node.target)
        self.visit(node.value)
        self._bind_target(node.target, node.value, self._resolve_expr(node.value))

    def visit_Return(self, node: ast.Return) -> None:
        self.generic_visit(node)
        if self._try_stack:
            self._try_stack[-1][1].append(self._snapshot_state())

    def visit_Raise(self, node: ast.Raise) -> None:
        self.generic_visit(node)
        if self._try_stack:
            self._try_stack[-1][0].append(self._snapshot_state())

    def visit_Break(self, node: ast.Break) -> None:
        if self._loop_exit_stack:
            self._loop_exit_stack[-1][0].append(self._snapshot_state())

    def visit_Continue(self, node: ast.Continue) -> None:
        if self._loop_exit_stack:
            self._loop_exit_stack[-1][1].append(self._snapshot_state())

    def _visit_for_like(self, node: Union[ast.For, ast.AsyncFor]) -> None:
        self.visit(node.iter)
        iter_state = self._static_iterable_state(node.iter)

        def _visit_iter_body() -> None:
            self.visit(node.target)
            self._bind_target_from_iter(node.target, node.iter)
            self._visit_stmt_block(node.body)

        if iter_state is False:
            self._run_in_isolated_scopes(_visit_iter_body)
            self._visit_stmt_block(node.orelse)
            return

        before = self._snapshot_state() if iter_state is None else None
        break_states: List[_VisitorState] = []
        continue_states: List[_VisitorState] = []
        self._loop_exit_stack.append((break_states, continue_states))
        try:
            _visit_iter_body()
        finally:
            self._loop_exit_stack.pop()

        body_always_terms = any(
            self._stmt_always_terminates(s) for s in node.body
        )
        normal_exits: List[_VisitorState] = []
        if before is not None:
            normal_exits.append(before)
        if not body_always_terms:
            normal_exits.append(self._snapshot_state())
        normal_exits.extend(continue_states)

        if not normal_exits:
            if node.orelse:
                self._run_in_isolated_scopes(
                    lambda: self._visit_stmt_block(node.orelse)
                )
            if break_states:
                self._apply_state(
                    self._clone_state_from(*self._merge_state_list(break_states))
                )
            return

        self._apply_state(
            self._clone_state_from(*self._merge_state_list(normal_exits))
        )
        self._visit_stmt_block(node.orelse)
        orelse_terms = any(self._stmt_always_terminates(s) for s in node.orelse)
        after_orelse = self._snapshot_state()
        final_states = ([] if orelse_terms else [after_orelse]) + break_states
        if final_states:
            self._apply_state(
                self._clone_state_from(*self._merge_state_list(final_states))
            )

    def visit_For(self, node: ast.For) -> None:
        self._visit_for_like(node)

    def visit_AsyncFor(self, node: ast.AsyncFor) -> None:
        self._visit_for_like(node)

    def visit_While(self, node: ast.While) -> None:
        self.visit(node.test)
        truth = self._static_truthiness(node.test)
        if truth is False:
            if node.body:
                self._run_in_isolated_scopes(
                    lambda: self._visit_stmt_block(node.body)
                )
            self._visit_stmt_block(node.orelse)
            return

        before = self._snapshot_state() if truth is None else None
        break_states: List[_VisitorState] = []
        continue_states: List[_VisitorState] = []
        self._loop_exit_stack.append((break_states, continue_states))
        try:
            self._visit_stmt_block(node.body)
        finally:
            self._loop_exit_stack.pop()

        body_always_terms = any(
            self._stmt_always_terminates(s) for s in node.body
        )
        normal_exits: List[_VisitorState] = []
        if before is not None:
            normal_exits.append(before)
        if not body_always_terms:
            normal_exits.append(self._snapshot_state())
        normal_exits.extend(continue_states)

        if not normal_exits:
            if node.orelse:
                self._run_in_isolated_scopes(
                    lambda: self._visit_stmt_block(node.orelse)
                )
            if break_states:
                self._apply_state(
                    self._clone_state_from(*self._merge_state_list(break_states))
                )
            return

        merged_normal = self._merge_state_list(normal_exits)
        self._apply_state(self._clone_state_from(*merged_normal))
        post_truth = self._static_truthiness(node.test)
        if post_truth is True:
            if node.orelse:
                self._run_in_isolated_scopes(
                    lambda: self._visit_stmt_block(node.orelse)
                )
            final_states = (
                (normal_exits + break_states) if break_states else normal_exits
            )
            self._apply_state(
                self._clone_state_from(*self._merge_state_list(final_states))
            )
            return

        self._visit_stmt_block(node.orelse)
        orelse_terms = any(self._stmt_always_terminates(s) for s in node.orelse)
        after_orelse = self._snapshot_state()
        final_states = ([] if orelse_terms else [after_orelse]) + break_states
        if final_states:
            self._apply_state(
                self._clone_state_from(*self._merge_state_list(final_states))
            )

    def visit_With(self, node: ast.With) -> None:
        for item in node.items:
            self.visit(item.context_expr)
            if item.optional_vars is not None:
                self.visit(item.optional_vars)
                self._bind_target(item.optional_vars, None, _EMPTY_SYMBOL)
        self._visit_stmt_block(node.body)

    def visit_AsyncWith(self, node: ast.AsyncWith) -> None:
        for item in node.items:
            self.visit(item.context_expr)
            if item.optional_vars is not None:
                self.visit(item.optional_vars)
                self._bind_target(item.optional_vars, None, _EMPTY_SYMBOL)
        self._visit_stmt_block(node.body)

    def _run_try_finalbody(
        self,
        finalbody: List[ast.stmt],
        *,
        has_normal_exit: bool,
        normal_exit_state: _VisitorState,
        loop_exits: Optional[Tuple[List[_VisitorState], List[_VisitorState]]],
        prev_break_len: int,
        prev_cont_len: int,
        abrupt_non_jump_states: List[_VisitorState],
        uncaught_raise_states: List[_VisitorState],
    ) -> None:
        if not finalbody:
            self._apply_state(self._clone_state_from(*normal_exit_state))
            if self._try_stack:
                if uncaught_raise_states:
                    self._try_stack[-1][0].extend(uncaught_raise_states)
                if abrupt_non_jump_states:
                    self._try_stack[-1][1].extend(abrupt_non_jump_states)
            return

        added_breaks: List[_VisitorState] = []
        added_conts: List[_VisitorState] = []
        if loop_exits is not None:
            cur_breaks, cur_conts = loop_exits
            added_breaks = cur_breaks[prev_break_len:]
            added_conts = cur_conts[prev_cont_len:]
            del cur_breaks[prev_break_len:]
            del cur_conts[prev_cont_len:]
            if len(added_breaks) > 8:
                added_breaks = [self._merge_state_list(added_breaks)]
            if len(added_conts) > 8:
                added_conts = [self._merge_state_list(added_conts)]

        final_terms = any(self._stmt_always_terminates(s) for s in finalbody)
        if final_terms:
            entry_states: List[_VisitorState] = []
            if has_normal_exit:
                entry_states.append(normal_exit_state)
            entry_states.extend(added_breaks)
            entry_states.extend(added_conts)
            entry_states.extend(abrupt_non_jump_states)
            entry_states.extend(uncaught_raise_states)
            if not entry_states:
                entry_states.append(normal_exit_state)
            merged_entry = self._merge_state_list(entry_states)
            self._apply_state(self._clone_state_from(*merged_entry))
            self._visit_stmt_block(finalbody)
            return

        post_exit_states: List[_VisitorState] = []
        if loop_exits is not None:
            cur_breaks, cur_conts = loop_exits
            for b_snap in added_breaks:
                self._apply_state(self._clone_state_from(*b_snap))
                self._visit_stmt_block(finalbody)
                updated_b = self._snapshot_state()
                cur_breaks.append(updated_b)
                post_exit_states.append(updated_b)
            for c_snap in added_conts:
                self._apply_state(self._clone_state_from(*c_snap))
                self._visit_stmt_block(finalbody)
                updated_c = self._snapshot_state()
                cur_conts.append(updated_c)
                post_exit_states.append(updated_c)

        if uncaught_raise_states:
            raise_merged = self._merge_state_list(uncaught_raise_states)
            self._apply_state(self._clone_state_from(*raise_merged))
            self._visit_stmt_block(finalbody)
            updated_raise = self._snapshot_state()
            post_exit_states.append(updated_raise)
            if self._try_stack:
                self._try_stack[-1][0].append(updated_raise)

        if abrupt_non_jump_states:
            abrupt_merged = self._merge_state_list(abrupt_non_jump_states)
            self._apply_state(self._clone_state_from(*abrupt_merged))
            self._visit_stmt_block(finalbody)
            updated_abrupt = self._snapshot_state()
            post_exit_states.append(updated_abrupt)
            if self._try_stack:
                self._try_stack[-1][1].append(updated_abrupt)

        if has_normal_exit:
            self._apply_state(self._clone_state_from(*normal_exit_state))
            self._visit_stmt_block(finalbody)
        elif post_exit_states:
            self._apply_state(
                self._clone_state_from(*self._merge_state_list(post_exit_states))
            )
        else:
            self._apply_state(self._clone_state_from(*normal_exit_state))
            self._run_in_isolated_scopes(lambda: self._visit_stmt_block(finalbody))

    def visit_Try(self, node: ast.Try) -> None:
        loop_exits = self._loop_exit_stack[-1] if self._loop_exit_stack else None
        prev_break_len = len(loop_exits[0]) if loop_exits is not None else 0
        prev_cont_len = len(loop_exits[1]) if loop_exits is not None else 0
        raise_states: List[_VisitorState] = []
        abrupt_states: List[_VisitorState] = []

        if not node.handlers:
            self._try_stack.append(
                (raise_states, abrupt_states, len(self._loop_exit_stack))
            )
            try:
                self._visit_stmt_block(node.body)
                body_terminates = any(
                    self._stmt_always_terminates(s) for s in node.body
                )
                if body_terminates:
                    if node.orelse:
                        self._run_in_isolated_scopes(
                            lambda: self._visit_stmt_block(node.orelse)
                        )
                    has_normal_exit = False
                else:
                    self._visit_stmt_block(node.orelse)
                    has_normal_exit = not any(
                        self._stmt_always_terminates(s) for s in node.orelse
                    )
            finally:
                self._try_stack.pop()

            normal_exit_state = self._snapshot_state()
            self._run_try_finalbody(
                node.finalbody,
                has_normal_exit=has_normal_exit,
                normal_exit_state=normal_exit_state,
                loop_exits=loop_exits,
                prev_break_len=prev_break_len,
                prev_cont_len=prev_cont_len,
                abrupt_non_jump_states=abrupt_states,
                uncaught_raise_states=raise_states,
            )
            return

        before = self._snapshot_state()
        self._try_stack.append(
            (raise_states, abrupt_states, len(self._loop_exit_stack))
        )
        try:
            self._visit_stmt_block(node.body)
        finally:
            self._try_stack.pop()
        try_body_state = self._snapshot_state()
        handler_entry_base = self._merge_state_list(
            [before, try_body_state] + raise_states
        )

        post_raise_states: List[_VisitorState] = []
        post_abrupt_states: List[_VisitorState] = []
        self._try_stack.append(
            (post_raise_states, post_abrupt_states, len(self._loop_exit_stack))
        )
        try:
            body_terminates = any(
                self._stmt_always_terminates(s) for s in node.body
            )
            if body_terminates:
                if node.orelse:
                    self._run_in_isolated_scopes(
                        lambda: self._visit_stmt_block(node.orelse)
                    )
                normal_terminates = True
            else:
                self._visit_stmt_block(node.orelse)
                normal_terminates = any(
                    self._stmt_always_terminates(s) for s in node.orelse
                )
            normal_state = self._snapshot_state()

            non_term_states: List[_VisitorState] = []
            all_states: List[_VisitorState] = (
                [handler_entry_base, normal_state] + abrupt_states
            )
            if not normal_terminates:
                non_term_states.append(normal_state)

            for handler in node.handlers:
                self._apply_state(self._clone_state_from(*handler_entry_base))
                self.visit(handler)
                h_state = self._snapshot_state()
                all_states.append(h_state)
                if not any(self._stmt_always_terminates(s) for s in handler.body):
                    non_term_states.append(h_state)
            all_states.extend(post_abrupt_states)
        finally:
            self._try_stack.pop()

        chosen_states = non_term_states if non_term_states else all_states
        normal_exit_state = self._merge_state_list(chosen_states)
        self._run_try_finalbody(
            node.finalbody,
            has_normal_exit=bool(non_term_states),
            normal_exit_state=normal_exit_state,
            loop_exits=loop_exits,
            prev_break_len=prev_break_len,
            prev_cont_len=prev_cont_len,
            abrupt_non_jump_states=abrupt_states + post_abrupt_states,
            uncaught_raise_states=post_raise_states,
        )

    def visit_ExceptHandler(self, node: ast.ExceptHandler) -> None:
        if node.type is not None:
            self.visit(node.type)
        if node.name:
            self._set_symbol(node.name, _EMPTY_SYMBOL)
        self._visit_stmt_block(node.body)

    def visit_BinOp(self, node: ast.BinOp) -> None:
        if isinstance(node.op, ast.BitOr):
            leaves = _flatten_bitor(node)
            if self._unconditional_type_depth > 0 or any(
                self._is_type_operand(leaf) for leaf in leaves
            ):
                self._add_violation(
                    node.lineno,
                    "runtime type union 'X | Y' requires Python 3.10+",
                )
            for leaf in leaves:
                self.visit(leaf)
            return
        self.visit(node.left)
        self.visit(node.right)

    def _apply_call_dict_mutation(self, node: ast.Call) -> None:
        if not isinstance(node.func, ast.Attribute):
            return
        base_expr = node.func.value
        base_info = self._resolve_expr(base_expr)
        attr_name = node.func.attr
        if attr_name == "update":
            upd_keys: Set[str] = set()
            if node.args:
                arg0_box = self._resolve_expr(node.args[0]).dict_box
                if arg0_box is not None:
                    upd_keys.update(arg0_box.keys)
                upd_keys.update(self._extract_pair_seq_keys(node.args[0]))
            for kw in node.keywords:
                if kw.arg is not None:
                    upd_keys.add(kw.arg)
                else:
                    kw_box = self._resolve_expr(kw.value).dict_box
                    if kw_box is not None:
                        upd_keys.update(kw_box.keys)
            if base_info.dict_box is not None:
                base_info.dict_box.add_keys(upd_keys)
            elif upd_keys and isinstance(base_expr, ast.Name):
                self._ensure_symbol_dict_box(base_expr.id, upd_keys)
        elif attr_name == "setdefault" and node.args:
            k_str = self._resolve_static_str(node.args[0])
            if k_str is not None:
                if base_info.dict_box is not None:
                    base_info.dict_box.add_key(k_str)
                elif isinstance(base_expr, ast.Name):
                    self._ensure_symbol_dict_box(base_expr.id, {k_str})
        elif attr_name == "pop" and 1 <= len(node.args) <= 2 and not node.keywords:
            if base_info.dict_box is not None:
                k_str = self._resolve_static_str(node.args[0])
                if k_str is not None:
                    base_info.dict_box.discard_key(k_str)
        elif attr_name == "clear" and not node.args and not node.keywords:
            if base_info.dict_box is not None:
                base_info.dict_box.clear_keys()

    def visit_Call(self, node: ast.Call) -> None:
        self.visit(node.func)
        func_info = self._resolve_expr(node.func)
        guard = func_info.call_guard

        if guard == "isinstance" and len(node.args) >= 2:
            self.visit(node.args[0])
            self._visit_type_value_expr(node.args[1])
            for arg in node.args[2:]:
                self.visit(arg)
            for kw in node.keywords:
                self.visit(kw.value)
            return
        if guard == "cast":
            if node.args:
                self._visit_type_value_expr(node.args[0])
                for arg in node.args[1:]:
                    self.visit(arg)
            for kw in node.keywords:
                if kw.arg == "typ":
                    self._visit_type_value_expr(kw.value)
                else:
                    self.visit(kw.value)
            return

        inner_guard: Optional[str] = None
        for idx, arg in enumerate(node.args):
            self.visit(arg)
            if idx == 0 and guard == "partial":
                inner_guard = self._resolve_expr(arg).call_guard

        effective_kw_keys: Set[str] = set()
        for kw in node.keywords:
            self.visit(kw.value)
            if kw.arg is not None:
                effective_kw_keys.add(kw.arg)
            else:
                kw_box = self._resolve_expr(kw.value).dict_box
                if kw_box is not None:
                    effective_kw_keys.update(kw_box.keys)

        if guard == "dataclass" and "slots" in effective_kw_keys:
            self._add_violation(
                node.lineno,
                "dataclass(slots=...) requires Python 3.10+ and is forbidden",
            )
        elif guard == "zip" and "strict" in effective_kw_keys:
            self._add_violation(
                node.lineno,
                "zip(strict=...) requires Python 3.10+ and is forbidden",
            )
        elif guard == "partial" and node.args:
            if inner_guard == "dataclass" and "slots" in effective_kw_keys:
                self._add_violation(
                    node.lineno,
                    "dataclass(slots=...) requires Python 3.10+ and is forbidden",
                )
            elif inner_guard == "zip" and "strict" in effective_kw_keys:
                self._add_violation(
                    node.lineno,
                    "zip(strict=...) requires Python 3.10+ and is forbidden",
                )

        self._apply_call_dict_mutation(node)

        if func_info.local_func is not None and self._call_replay_depth < 2:
            self._replay_local_call(func_info, node)


def _deduplicate_preserving_order(items: List[str]) -> List[str]:
    seen: Set[str] = set()
    out: List[str] = []
    for item in items:
        if item not in seen:
            seen.add(item)
            out.append(item)
    return out


def check_py39_source_compatibility(
    source_text: str,
    rel_path: str = "<string>",
) -> List[str]:
    """Check Python 3.9 compatibility within the closed static AST boundary of docs/plans/mcts-engine-p2.md.

    Closed static commitment (5 items under '共用規範'):
      1. First line equals 'from __future__ import annotations'.
      2. Python 3.9 AST parse via ast.parse(..., feature_version=(3, 9)) (rejects match/case, etc.).
      3. Tokenized depth-1 parenthesized 'with (...)' containing ',' or 'as'.
      4. Non-deferred runtime 'X | Y' type unions across direct/aliased builtins and stdlib types,
         local and repo ClassDef definitions, known class factories (namedtuple, make_dataclass,
         types.new_class, functional Enum), parameters annotated as type / Type[...], conditional
         expressions (IfExp), and static literal sequence 'for' target destructuring.
      5. Forbidden Python 3.10+ keyword arguments dataclass(slots=...) and zip(..., strict=...) via
         call-site direct keywords and call-site inline dictionary literal unpacking
         (**{"slots": ...}, **{"strict": ...}, including static string constants and constant
         string concatenations as keys).

    Tracking of mutable dictionary variables (**opts) is a best-effort auxiliary check only, with
    no completeness guarantee across control flow (branches, loop jumps, try-finally), variable
    aliasing, or call-argument evaluation order and side effects. Turing-complete arbitrary dynamic
    Python evaluation, cross-module runtime execution, and multi-hop runtime indirection outside
    this 5-item closed static boundary are enforced by running the test suite under the Python 3.9
    interpreter defense line.
    """
    violations: List[str] = []
    normalized = source_text[1:] if source_text.startswith("\ufeff") else source_text
    lines = normalized.splitlines()
    if not lines or lines[0] != "from __future__ import annotations":
        violations.append(
            f"{rel_path}:1: first line must be 'from __future__ import annotations'"
        )

    violations.extend(_check_parenthesized_with(normalized, rel_path))

    try:
        tree = ast.parse(normalized, filename=rel_path, feature_version=(3, 9))
    except SyntaxError as exc:
        lineno = exc.lineno or 1
        violations.append(f"{rel_path}:{lineno}: Python 3.9 SyntaxError: {exc.msg}")
        return _deduplicate_preserving_order(violations)

    visitor = _Py39RuntimeVisitor(tree, rel_path)
    visitor.visit(tree)
    violations.extend(visitor.violations)
    return _deduplicate_preserving_order(violations)
