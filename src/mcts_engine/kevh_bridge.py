from __future__ import annotations

import importlib
import traceback
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, Optional, Tuple, Type, Union

from mcts_engine.errors import ContractViolation

_LoadedRedline = Tuple[Callable[..., Any], Optional[Type[BaseException]]]


def _is_frame_inside_kevh_package(filename: str) -> bool:
    """Return True if a traceback frame path belongs to a kevh module or package."""
    if not filename:
        return False
    path_obj = Path(filename)
    if path_obj.name == "kevh.py":
        return True
    return "kevh" in path_obj.parts[:-1]


def _is_true_top_level_missing_kevh(exc: ModuleNotFoundError) -> bool:
    """Distinguish an uninstalled top-level kevh package from an internal import failure."""
    if not isinstance(exc, ModuleNotFoundError):
        return False
    if exc.name != "kevh":
        return False
    for frame in traceback.extract_tb(exc.__traceback__):
        if _is_frame_inside_kevh_package(frame.filename):
            return False
    return True


def _load_kevh_redline(allow_unavailable: bool) -> Optional[_LoadedRedline]:
    """Dynamically load kevh.redline, failing closed on any broken installed kevh package."""
    if not isinstance(allow_unavailable, bool):
        raise ContractViolation(
            f"allow_unavailable must be a bool, got {type(allow_unavailable).__name__}"
        )

    try:
        importlib.import_module("kevh")
    except ModuleNotFoundError as exc:
        if _is_true_top_level_missing_kevh(exc):
            if allow_unavailable:
                return None
            raise ContractViolation(
                "kevh package is required (allow_unavailable=False) but not installed"
            ) from exc
        raise ContractViolation(
            f"installed kevh package failed during import: {exc}"
        ) from exc
    except Exception as exc:
        raise ContractViolation(
            f"installed kevh package failed during import: {exc}"
        ) from exc

    try:
        redline_mod = importlib.import_module("kevh.redline")
    except Exception as exc:
        raise ContractViolation(
            f"failed to import kevh.redline from installed kevh package: {exc}"
        ) from exc

    assert_l1_fn = getattr(redline_mod, "assert_l1", None)
    if not callable(assert_l1_fn):
        raise ContractViolation("kevh.redline.assert_l1 must be callable")

    redline_violation_cls = getattr(redline_mod, "RedlineViolation", None)
    if redline_violation_cls is not None and not (
        isinstance(redline_violation_cls, type)
        and issubclass(redline_violation_cls, BaseException)
    ):
        raise ContractViolation(
            "kevh.redline.RedlineViolation must be an exception class when defined"
        )

    return assert_l1_fn, redline_violation_cls


def _resolve_existing_dir(raw_path: Union[str, Path], field_name: str) -> Path:
    if not isinstance(raw_path, (str, Path)):
        raise ContractViolation(
            f"{field_name} must be a str, Path, or None, got {type(raw_path).__name__}"
        )
    if isinstance(raw_path, str) and not raw_path.strip():
        raise ContractViolation(f"{field_name} must not be empty or whitespace")
    try:
        resolved = Path(raw_path).expanduser().resolve(strict=True)
    except OSError as exc:
        raise ContractViolation(
            f"{field_name} does not resolve to an existing directory: {exc}"
        ) from exc
    if not resolved.is_dir():
        raise ContractViolation(f"{field_name} must refer to a directory: {resolved}")
    return resolved


def _resolve_existing_file(raw_path: Union[str, Path], field_name: str) -> Path:
    if not isinstance(raw_path, (str, Path)):
        raise ContractViolation(
            f"{field_name} must be a str, Path, or None, got {type(raw_path).__name__}"
        )
    if isinstance(raw_path, str) and not raw_path.strip():
        raise ContractViolation(f"{field_name} must not be empty or whitespace")
    try:
        resolved = Path(raw_path).expanduser().resolve(strict=True)
    except OSError as exc:
        raise ContractViolation(
            f"{field_name} does not resolve to an existing file: {exc}"
        ) from exc
    if not resolved.is_file():
        raise ContractViolation(f"{field_name} must refer to a regular file: {resolved}")
    return resolved


def _validate_node_id(node_id: Any) -> str:
    if not isinstance(node_id, str) or not node_id.strip() or node_id != node_id.strip():
        raise ContractViolation(
            "node_id must be a non-empty string without leading or trailing whitespace"
        )
    return node_id


@dataclass(frozen=True)
class RedlineCheckResult:
    """Immutable result produced by KevhRedlineGuard node checks."""

    node_id: str
    kevh_available: bool
    enforced: bool
    node_entry: Optional[Dict[str, Any]]


class KevhRedlineGuard:
    """Optional dynamic adapter enforcing kevh.redline.assert_l1 before execution."""

    def __init__(
        self,
        repo_root: Optional[Union[str, Path]] = None,
        *,
        allow_unavailable: bool = True,
        registry_path: Optional[Union[str, Path]] = None,
    ) -> None:
        if not isinstance(allow_unavailable, bool):
            raise ContractViolation(
                f"allow_unavailable must be a bool, got {type(allow_unavailable).__name__}"
            )
        self._repo_root: Optional[Path] = (
            _resolve_existing_dir(repo_root, "repo_root")
            if repo_root is not None
            else None
        )
        self._registry_path: Optional[Path] = (
            _resolve_existing_file(registry_path, "registry_path")
            if registry_path is not None
            else None
        )
        self._allow_unavailable: bool = allow_unavailable

    @property
    def repo_root(self) -> Optional[Path]:
        return self._repo_root

    @property
    def allow_unavailable(self) -> bool:
        return self._allow_unavailable

    @property
    def registry_path(self) -> Optional[Path]:
        return self._registry_path

    def check_node(self, node_id: str) -> RedlineCheckResult:
        """Validate node_id and enforce kevh.redline.assert_l1 when kevh is available."""
        clean_node_id = _validate_node_id(node_id)
        loaded = _load_kevh_redline(self._allow_unavailable)
        if loaded is None:
            return RedlineCheckResult(
                node_id=clean_node_id,
                kevh_available=False,
                enforced=False,
                node_entry=None,
            )

        if self._repo_root is None and self._registry_path is None:
            raise ContractViolation(
                "explicit repo_root (or registry_path) is required when kevh is active "
                "to avoid find_repo_root ambiguity"
            )

        assert_l1_fn, redline_violation_cls = loaded
        try:
            if self._registry_path is not None:
                entry = assert_l1_fn(
                    clean_node_id,
                    self._registry_path,
                    repo_root=self._repo_root,
                )
            else:
                entry = assert_l1_fn(clean_node_id, repo_root=self._repo_root)
        except ContractViolation:
            raise
        except BaseException as exc:
            if isinstance(exc, (KeyboardInterrupt, SystemExit)):
                raise
            if redline_violation_cls is not None and isinstance(
                exc, redline_violation_cls
            ):
                raise ContractViolation(
                    f"redline check rejected node {clean_node_id!r}: {exc}"
                ) from exc
            raise ContractViolation(
                f"redline check rejected node {clean_node_id!r}: {exc}"
            ) from exc

        if isinstance(entry, Mapping):
            if entry.get("tier") != "L1":
                raise ContractViolation(
                    f"redline check returned non-L1 tier {entry.get('tier')!r} "
                    f"for node {clean_node_id!r}"
                )
            normalized_entry: Optional[Dict[str, Any]] = dict(entry)
        else:
            normalized_entry = None

        return RedlineCheckResult(
            node_id=clean_node_id,
            kevh_available=True,
            enforced=True,
            node_entry=normalized_entry,
        )

    def assert_l1(self, node_id: str) -> RedlineCheckResult:
        """Alias for check_node(node_id) mirroring kevh.redline.assert_l1."""
        return self.check_node(node_id)

    def run_guarded(
        self,
        node_id: str,
        engine_or_callable: Any,
        *args: Any,
        **kwargs: Any,
    ) -> Any:
        """Check node_id via this guard before invoking engine_or_callable."""
        return run_with_redline_guard(
            self, node_id, engine_or_callable, *args, **kwargs
        )


def run_with_redline_guard(
    guard: KevhRedlineGuard,
    node_id: str,
    engine_or_callable: Any,
    *args: Any,
    **kwargs: Any,
) -> Any:
    """Enforce KevhRedlineGuard before entering DecisionEngine.run or a target callable."""
    if not isinstance(guard, KevhRedlineGuard):
        raise ContractViolation(
            f"guard must be a KevhRedlineGuard instance, got {type(guard).__name__}"
        )
    run_method = getattr(engine_or_callable, "run", None)
    if callable(run_method):
        target = run_method
    elif callable(engine_or_callable):
        target = engine_or_callable
    else:
        raise ContractViolation(
            "engine_or_callable must expose a callable 'run' method or be callable"
        )

    guard.check_node(node_id)
    return target(*args, **kwargs)
