from __future__ import annotations

import math
import os
import re
import subprocess
import sys
import json
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from mcts_engine.errors import ConfigError, ContractViolation, MemoryUnavailable

DEFAULT_MEMORY_TIMEOUT_SECONDS = 10.0

ENV_RAG_ROOT = "WORKFLOW_RAG_HARNESS_ROOT"
ENV_RAG_DB = "WORKFLOW_RAG_DB"
ENV_AC_ROOT = "WORKFLOW_AC_ROOT"
ENV_AC_PYTHON = "WORKFLOW_AC_PYTHON"
ENV_AC_CONFIG_DIR = "WORKFLOW_AC_CONFIG_DIR"
ENV_AC_LOCAL_CONFIG = "WORKFLOW_AC_LOCAL_CONFIG"

FORBIDDEN_WRITE_TOKENS = frozenset(
    {"rebuild", "reconcile", "index", "worker", "stage", "promote"}
)
ALLOWED_RAG_SUBCOMMANDS = frozenset({"explorer", "planner"})
ALLOWED_AC_SUBCOMMANDS = frozenset({"explorer", "planner"})

_PATH_SPLIT_RE = re.compile(r"[/\\]+")
_FORBIDDEN_AC_ROOT_CHARS = frozenset({os.pathsep, ":", ";", "\x00"})
_MEMORY_PATH_FIELDS = (
    "rag_root",
    "rag_db",
    "ac_root",
    "ac_python",
    "ac_config_dir",
    "ac_local_config",
    "ac_cwd",
)
_SENSITIVE_ENV_NAME_RE = re.compile(
    r"(?:KEY|TOKEN|SECRET|PASSWORD|PASSWD|PASSPHRASE|CREDENTIAL)", re.IGNORECASE
)
_INLINE_CRED_RE = re.compile(
    r"(?i)\bBearer\s+[A-Za-z0-9_.\-+/=]{6,}"
)

RunnerFn = Callable[..., subprocess.CompletedProcess]


class MemoryLayer(str, Enum):
    """Supported read-only external memory layers in fixed execution order."""

    RAG = "rag"
    AC = "ac"


@dataclass(frozen=True)
class MemorySnippet:
    """Single immutable snippet loaded from a read-only memory layer."""

    layer: MemoryLayer
    text: str
    source: str = ""


def _validate_timeout(value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ConfigError(
            f"memory timeout must be a positive finite number, got {type(value).__name__}"
        )
    timeout = float(value)
    if not math.isfinite(timeout) or timeout <= 0.0:
        raise ConfigError(f"memory timeout must be positive and finite, got {value!r}")
    return timeout


def _validate_optional_cli_str(value: Any, field_name: str) -> Optional[str]:
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(f"{field_name} must be a non-empty string when provided")
    return value.strip()


def _clean_env_str(environ: Mapping[str, str], key: str) -> Optional[str]:
    raw = environ.get(key)
    if isinstance(raw, str) and raw.strip():
        return raw.strip()
    return None


@dataclass(frozen=True)
class MemoryConfig:
    """Immutable configuration for dual-layer read-only memory loading."""

    rag_root: Optional[str] = None
    rag_db: Optional[str] = None
    rag_project: Optional[str] = None
    ac_root: Optional[str] = None
    ac_python: Optional[str] = None
    ac_config_dir: Optional[str] = None
    ac_local_config: Optional[str] = None
    ac_cwd: Optional[str] = None
    timeout: float = DEFAULT_MEMORY_TIMEOUT_SECONDS
    require_memory: bool = False
    rag_enabled: bool = False
    ac_enabled: bool = False
    rag_subcommand: str = "explorer"
    ac_subcommand: str = "explorer"

    def __post_init__(self) -> None:
        validated_timeout = _validate_timeout(self.timeout)
        object.__setattr__(self, "timeout", validated_timeout)
        for flag_name in ("require_memory", "rag_enabled", "ac_enabled"):
            val = getattr(self, flag_name)
            if not isinstance(val, bool):
                raise ConfigError(f"{flag_name} must be a bool")
        if self.rag_subcommand not in ALLOWED_RAG_SUBCOMMANDS:
            raise ContractViolation(
                f"disallowed RAG subcommand: {self.rag_subcommand!r}"
            )
        if self.ac_subcommand not in ALLOWED_AC_SUBCOMMANDS:
            raise ContractViolation(
                f"disallowed AC subcommand: {self.ac_subcommand!r}"
            )

    @property
    def any_enabled(self) -> bool:
        """Return True if at least one memory layer is enabled."""
        return self.rag_enabled or self.ac_enabled

    @classmethod
    def from_args_env(
        cls,
        args: Any,
        environ: Optional[Mapping[str, str]] = None,
    ) -> "MemoryConfig":
        """Build MemoryConfig where CLI args or non-empty env vars enable layers, with CLI overriding env."""
        env_map: Mapping[str, str] = os.environ if environ is None else environ

        arg_rag_root = _validate_optional_cli_str(
            getattr(args, "rag_root", None), "rag_root"
        )
        arg_rag_db = _validate_optional_cli_str(
            getattr(args, "rag_db", None), "rag_db"
        )
        arg_rag_project = _validate_optional_cli_str(
            getattr(args, "rag_project", None), "rag_project"
        )

        arg_ac_root = _validate_optional_cli_str(
            getattr(args, "ac_root", None), "ac_root"
        )
        arg_ac_python = _validate_optional_cli_str(
            getattr(args, "ac_python", None), "ac_python"
        )
        arg_ac_config_dir = _validate_optional_cli_str(
            getattr(args, "ac_config_dir", None), "ac_config_dir"
        )
        arg_ac_local_config = _validate_optional_cli_str(
            getattr(args, "ac_local_config", None), "ac_local_config"
        )
        arg_ac_cwd = _validate_optional_cli_str(
            getattr(args, "ac_cwd", None), "ac_cwd"
        )

        env_rag_root = _clean_env_str(env_map, ENV_RAG_ROOT)
        env_rag_db = _clean_env_str(env_map, ENV_RAG_DB)
        env_ac_root = _clean_env_str(env_map, ENV_AC_ROOT)
        env_ac_python = _clean_env_str(env_map, ENV_AC_PYTHON)
        env_ac_config_dir = _clean_env_str(env_map, ENV_AC_CONFIG_DIR)
        env_ac_local_config = _clean_env_str(env_map, ENV_AC_LOCAL_CONFIG)

        rag_enabled = bool(getattr(args, "memory_rag", False)) or any(
            v is not None
            for v in (
                arg_rag_root,
                arg_rag_db,
                arg_rag_project,
                env_rag_root,
                env_rag_db,
            )
        )
        ac_enabled = bool(getattr(args, "memory_ac", False)) or any(
            v is not None
            for v in (
                arg_ac_root,
                arg_ac_python,
                arg_ac_config_dir,
                arg_ac_local_config,
                arg_ac_cwd,
                env_ac_root,
                env_ac_python,
                env_ac_config_dir,
                env_ac_local_config,
            )
        )

        raw_timeout = getattr(args, "memory_timeout", None)
        timeout = (
            DEFAULT_MEMORY_TIMEOUT_SECONDS
            if raw_timeout is None
            else _validate_timeout(raw_timeout)
        )

        return cls(
            rag_root=arg_rag_root or env_rag_root,
            rag_db=arg_rag_db or env_rag_db,
            rag_project=arg_rag_project,
            ac_root=arg_ac_root or env_ac_root,
            ac_python=arg_ac_python or env_ac_python,
            ac_config_dir=arg_ac_config_dir or env_ac_config_dir,
            ac_local_config=arg_ac_local_config or env_ac_local_config,
            ac_cwd=arg_ac_cwd,
            timeout=timeout,
            require_memory=bool(getattr(args, "require_memory", False)),
            rag_enabled=rag_enabled,
            ac_enabled=ac_enabled,
        )


@dataclass(frozen=True)
class MemoryLoadResult:
    """Immutable result from read-only dual-memory loading."""

    constraints: Tuple[str, ...] = ()
    retrieved_data: Tuple[str, ...] = ()
    domain_rules: Tuple[str, ...] = ()
    warnings: Tuple[str, ...] = ()
    order: Tuple[str, ...] = ()
    rag_status: str = "disabled"
    ac_status: str = "disabled"
    snippets: Tuple[MemorySnippet, ...] = ()

    def to_summary(self) -> Dict[str, Any]:
        """Return a JSON-serializable summary suitable for CLI memory_context."""
        return {
            "order": list(self.order),
            "rag": {
                "status": self.rag_status,
                "count": len(self.constraints),
            },
            "ac": {
                "status": self.ac_status,
                "count": len(self.retrieved_data),
            },
            "count": {
                "constraints": len(self.constraints),
                "retrieved_data": len(self.retrieved_data),
                "total": len(self.constraints) + len(self.retrieved_data),
            },
            "warnings": list(self.warnings),
        }


def _has_parent_traversal(token: str) -> bool:
    parts_to_check = [token]
    if "=" in token:
        _, rhs = token.split("=", 1)
        parts_to_check.append(rhs)
    for part in parts_to_check:
        segments = _PATH_SPLIT_RE.split(part)
        if any(seg.strip() == ".." for seg in segments):
            return True
    return False


def _validate_config_paths(config: MemoryConfig) -> None:
    """Reject '..' path traversal and separator injection across MemoryConfig path fields."""
    for field_name in _MEMORY_PATH_FIELDS:
        value = getattr(config, field_name)
        if value is None:
            continue
        if not isinstance(value, str) or not value.strip():
            raise ContractViolation(
                f"memory {field_name} must be a non-empty string when provided"
            )
        if "\x00" in value:
            raise ContractViolation(
                f"null byte is forbidden in memory {field_name}"
            )
        if field_name == "ac_root" and any(
            ch in value for ch in _FORBIDDEN_AC_ROOT_CHARS
        ):
            raise ContractViolation(
                "path separator characters are forbidden in memory ac_root"
            )
        if _has_parent_traversal(value):
            raise ContractViolation(
                f"path traversal '..' is forbidden in memory {field_name}"
            )


def _has_forbidden_write_token(token: str) -> bool:
    candidates = [token.strip().lower()]
    if token.startswith("-"):
        stripped = token.lstrip("-").lower()
        candidates.append(stripped)
    if "=" in token:
        lhs, rhs = token.split("=", 1)
        candidates.append(lhs.lstrip("-").strip().lower())
        candidates.append(rhs.strip().lower())
    return any(cand in FORBIDDEN_WRITE_TOKENS for cand in candidates)


def _looks_like_python_exe(token: str) -> bool:
    name = Path(token).name.lower()
    return name == "python" or name.startswith("python3") or name.startswith("python2")


def validate_readonly_argv(argv: Sequence[str]) -> Tuple[str, ...]:
    """Enforce three-layer read-only guardrails on subprocess argv.

    1. Reject forbidden write keywords (case-insensitive token match).
    2. Reject any token containing '..' path segments.
    3. Allow only whitelisted read-only subcommands for tw_adapter.py or agent_context.cli.
    """
    if isinstance(argv, (str, bytes, bytearray)) or not isinstance(argv, Sequence):
        raise ContractViolation("argv must be a sequence of non-empty strings")
    if len(argv) == 0:
        raise ContractViolation("argv must not be empty")

    normalized: List[str] = []
    for idx, item in enumerate(argv):
        if not isinstance(item, str) or not item.strip():
            raise ContractViolation(f"argv[{idx}] must be a non-empty string")
        if _has_parent_traversal(item):
            raise ContractViolation(
                f"path traversal '..' is forbidden in memory argv[{idx}]"
            )
        if _has_forbidden_write_token(item):
            raise ContractViolation(
                f"forbidden write keyword in memory argv[{idx}]: {item!r}"
            )
        normalized.append(item)

    idx = 0
    if _looks_like_python_exe(normalized[0]):
        idx = 1
        while idx < len(normalized) and normalized[idx] == "-B":
            idx += 1

    if idx >= len(normalized):
        raise ContractViolation("memory argv missing target entrypoint")

    if Path(normalized[idx]).name == "tw_adapter.py":
        sub_idx = idx + 1
        if (
            sub_idx >= len(normalized)
            or normalized[sub_idx] not in ALLOWED_RAG_SUBCOMMANDS
        ):
            raise ContractViolation(
                "RAG argv only permits 'explorer' or 'planner' subcommand immediately after tw_adapter.py"
            )
        return tuple(normalized)

    if (
        normalized[idx] == "-m"
        and idx + 1 < len(normalized)
        and normalized[idx + 1] == "agent_context.cli"
    ):
        wf_idx = idx + 2
        sub_idx = idx + 3
        if (
            sub_idx >= len(normalized)
            or normalized[wf_idx] != "workflow"
            or normalized[sub_idx] not in ALLOWED_AC_SUBCOMMANDS
        ):
            raise ContractViolation(
                "AC argv only permits 'workflow explorer' or 'workflow planner'"
            )
        return tuple(normalized)

    if normalized[idx] == "agent_context.cli":
        wf_idx = idx + 1
        sub_idx = idx + 2
        if (
            sub_idx >= len(normalized)
            or normalized[wf_idx] != "workflow"
            or normalized[sub_idx] not in ALLOWED_AC_SUBCOMMANDS
        ):
            raise ContractViolation(
                "AC argv only permits 'workflow explorer' or 'workflow planner'"
            )
        return tuple(normalized)

    raise ContractViolation(
        "memory argv target must be tw_adapter.py or agent_context.cli"
    )


def _resolve_rag_script(rag_root: Optional[str]) -> str:
    if rag_root is None:
        return "tw_adapter.py"
    root_path = Path(rag_root)
    candidates = (
        root_path / "setup" / "rag-lib" / "teamwork" / "tw_adapter.py",
        root_path / "tw_adapter.py",
        root_path / "scripts" / "tw_adapter.py",
    )
    for candidate in candidates:
        if candidate.exists():
            return str(candidate)
    return str(candidates[0])


def build_rag_argv(config: MemoryConfig, query: str) -> Tuple[str, ...]:
    """Construct and validate read-only argv for the RAG adapter."""
    if not isinstance(query, str) or not query.strip():
        raise ConfigError("memory query must be a non-empty string")
    _validate_config_paths(config)
    script_path = _resolve_rag_script(config.rag_root)
    argv: List[str] = [
        sys.executable,
        "-B",
        script_path,
        config.rag_subcommand,
        "--text",
        query.strip(),
    ]
    if config.rag_db is not None:
        argv.extend(["--db", config.rag_db])
    if config.rag_project is not None:
        argv.extend(["--project", config.rag_project])
    return validate_readonly_argv(argv)


def build_ac_argv(config: MemoryConfig, query: str) -> Tuple[str, ...]:
    """Construct and validate read-only argv for the Agent Context CLI."""
    if not isinstance(query, str) or not query.strip():
        raise ConfigError("memory query must be a non-empty string")
    _validate_config_paths(config)
    python_exe = config.ac_python if config.ac_python is not None else sys.executable
    argv: List[str] = [
        python_exe,
        "-B",
        "-m",
        "agent_context.cli",
        "workflow",
        config.ac_subcommand,
        "--text",
        query.strip(),
    ]
    if config.ac_config_dir is not None:
        argv.extend(["--config-dir", config.ac_config_dir])
    if config.ac_local_config is not None:
        argv.extend(["--local-config", config.ac_local_config])
    return validate_readonly_argv(argv)


def _collect_sensitive_values(environ: Mapping[str, str]) -> Tuple[str, ...]:
    values: List[str] = []
    for key, val in environ.items():
        if (
            isinstance(key, str)
            and isinstance(val, str)
            and len(val.strip()) >= 4
            and _SENSITIVE_ENV_NAME_RE.search(key)
        ):
            values.append(val.strip())
    values.sort(key=len, reverse=True)
    return tuple(values)


def _redact_warning_text(text: str, secrets: Sequence[str]) -> str:
    redacted = _INLINE_CRED_RE.sub("Bearer [REDACTED]", text)
    for sec in secrets:
        if sec:
            redacted = redacted.replace(sec, "[REDACTED]")
    return redacted


def _format_snippet_item(item: Any) -> Optional[str]:
    if isinstance(item, str):
        cleaned = " ".join(item.split())
        return cleaned if cleaned else None
    if isinstance(item, dict):
        title_parts: List[str] = []
        for label_key in (
            "id",
            "doc_id",
            "rule_id",
            "title",
            "name",
            "relative_path",
            "source",
            "path",
        ):
            val = item.get(label_key)
            if isinstance(val, str) and val.strip():
                title_parts.append(val.strip())
                break
        body_text = None
        for body_key in (
            "constraint",
            "rule",
            "summary",
            "content",
            "text",
            "snippet",
            "description",
            "message",
        ):
            val = item.get(body_key)
            if isinstance(val, str) and val.strip():
                body_text = " ".join(val.split())
                break
        if body_text and title_parts:
            return f"[{title_parts[0]}] {body_text}"
        if body_text:
            return body_text
        if title_parts:
            return title_parts[0]
        serialized = json.dumps(item, ensure_ascii=False, sort_keys=True)
        return serialized if serialized != "{}" else None
    return None


def _parse_layer_stdout(
    stdout_text: str,
    list_keys: Sequence[str],
) -> Tuple[Tuple[str, ...], Optional[str]]:
    try:
        data = json.loads(stdout_text)
    except (json.JSONDecodeError, ValueError) as exc:
        return (), f"invalid JSON output ({exc})"
    if not isinstance(data, dict):
        return (), "output root must be a JSON object"
    if data.get("ok") is not True:
        err = data.get("error") or data.get("message") or "ok is false"
        return (), f"query failed: {err}"
    payload = data.get("payload")
    if not isinstance(payload, dict):
        return (), "missing or invalid payload object"

    raw_items: List[Any] = []
    for key in list_keys:
        if key in payload and payload[key] is not None:
            if not isinstance(payload[key], list):
                return (), f"payload.{key} must be a list"
            raw_items.extend(payload[key])

    formatted: List[str] = []
    for item in raw_items:
        text = _format_snippet_item(item)
        if text:
            formatted.append(text)
    return tuple(formatted), None


def _parse_rag_stdout(stdout_text: str) -> Tuple[Tuple[str, ...], Optional[str]]:
    return _parse_layer_stdout(stdout_text, ("constraints", "hits"))


def _parse_ac_stdout(stdout_text: str) -> Tuple[Tuple[str, ...], Optional[str]]:
    return _parse_layer_stdout(stdout_text, ("hits", "constraints", "results"))


def _default_subprocess_runner(
    argv: Sequence[str],
    *,
    timeout: float,
    env: Optional[Mapping[str, str]] = None,
    cwd: Optional[str] = None,
) -> subprocess.CompletedProcess:
    return subprocess.run(
        list(argv),
        shell=False,
        timeout=timeout,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=dict(env) if env is not None else None,
        cwd=cwd,
        check=False,
    )


def _build_ac_subprocess_env(
    config: MemoryConfig,
    base_env: Mapping[str, str],
) -> Dict[str, str]:
    _validate_config_paths(config)
    sub_env = dict(base_env)
    sub_env["PYTHONDONTWRITEBYTECODE"] = "1"
    if config.ac_root is not None:
        if any(ch in config.ac_root for ch in _FORBIDDEN_AC_ROOT_CHARS):
            raise ContractViolation(
                "path separator characters are forbidden in memory ac_root"
            )
        ac_src = str(Path(config.ac_root) / "src")
        if any(ch in ac_src for ch in _FORBIDDEN_AC_ROOT_CHARS):
            raise ContractViolation(
                "path separator characters are forbidden in computed PYTHONPATH entry"
            )
        existing_pp = sub_env.get("PYTHONPATH", "")
        sub_env["PYTHONPATH"] = (
            f"{ac_src}{os.pathsep}{existing_pp}" if existing_pp else ac_src
        )
    return sub_env


def _run_layer(
    layer: MemoryLayer,
    argv: Tuple[str, ...],
    *,
    timeout: float,
    runner: RunnerFn,
    sub_env: Mapping[str, str],
    cwd: Optional[str],
    parser_fn: Callable[[str], Tuple[Tuple[str, ...], Optional[str]]],
    secrets: Sequence[str],
) -> Tuple[Tuple[str, ...], Optional[str]]:
    validated_argv = validate_readonly_argv(argv)
    if cwd is not None and _has_parent_traversal(cwd):
        raise ContractViolation("path traversal '..' is forbidden in memory cwd")
    try:
        proc = runner(
            validated_argv,
            timeout=timeout,
            env=sub_env,
            cwd=cwd,
        )
    except subprocess.TimeoutExpired:
        return (), _redact_warning_text(
            f"{layer.value} degraded: timed out after {timeout}s", secrets
        )
    except FileNotFoundError as exc:
        detail = exc.filename or exc.strerror or "file not found"
        return (), _redact_warning_text(
            f"{layer.value} degraded: missing executable or script ({detail})",
            secrets,
        )
    except OSError as exc:
        detail = exc.strerror or type(exc).__name__
        return (), _redact_warning_text(
            f"{layer.value} degraded: execution failed ({detail})", secrets
        )

    if proc.returncode != 0:
        err_tail = (proc.stderr or proc.stdout or "").strip().splitlines()
        detail = err_tail[-1] if err_tail else f"exit code {proc.returncode}"
        return (), _redact_warning_text(
            f"{layer.value} degraded: exit code {proc.returncode} ({detail})",
            secrets,
        )

    items, parse_err = parser_fn(proc.stdout or "")
    if parse_err is not None:
        return (), _redact_warning_text(
            f"{layer.value} degraded: {parse_err}", secrets
        )
    return items, None


def load_dual_memory(
    config: MemoryConfig,
    query: str,
    runner: Optional[RunnerFn] = None,
    *,
    environ: Optional[Mapping[str, str]] = None,
) -> MemoryLoadResult:
    """Load read-only memory in fixed order (RAG before AC) with fault tolerance."""
    _validate_config_paths(config)
    if not config.any_enabled:
        return MemoryLoadResult()

    if not isinstance(query, str) or not query.strip():
        raise ConfigError("memory query must be a non-empty string")

    base_env: Mapping[str, str] = os.environ if environ is None else environ
    secrets = _collect_sensitive_values(base_env)
    active_runner: RunnerFn = (
        _default_subprocess_runner if runner is None else runner
    )

    order: List[str] = []
    warnings: List[str] = []
    snippets: List[MemorySnippet] = []
    constraints: Tuple[str, ...] = ()
    retrieved_data: Tuple[str, ...] = ()
    rag_status = "disabled"
    ac_status = "disabled"

    # Invariant: RAG MUST execute before AC when both layers are enabled.
    if config.rag_enabled:
        order.append(MemoryLayer.RAG.value)
        rag_argv = build_rag_argv(config, query)
        rag_env = dict(base_env)
        rag_env["PYTHONDONTWRITEBYTECODE"] = "1"
        rag_items, rag_warn = _run_layer(
            MemoryLayer.RAG,
            rag_argv,
            timeout=config.timeout,
            runner=active_runner,
            sub_env=rag_env,
            cwd=None,
            parser_fn=_parse_rag_stdout,
            secrets=secrets,
        )
        if rag_warn is not None:
            if config.require_memory:
                raise MemoryUnavailable(rag_warn)
            warnings.append(rag_warn)
            rag_status = "degraded"
        else:
            constraints = rag_items
            rag_status = "ok"
            snippets.extend(
                MemorySnippet(layer=MemoryLayer.RAG, text=item, source="rag")
                for item in rag_items
            )

    if config.ac_enabled:
        order.append(MemoryLayer.AC.value)
        ac_argv = build_ac_argv(config, query)
        ac_env = _build_ac_subprocess_env(config, base_env)
        ac_items, ac_warn = _run_layer(
            MemoryLayer.AC,
            ac_argv,
            timeout=config.timeout,
            runner=active_runner,
            sub_env=ac_env,
            cwd=config.ac_cwd,
            parser_fn=_parse_ac_stdout,
            secrets=secrets,
        )
        if ac_warn is not None:
            if config.require_memory:
                raise MemoryUnavailable(ac_warn)
            warnings.append(ac_warn)
            ac_status = "degraded"
        else:
            retrieved_data = ac_items
            ac_status = "ok"
            snippets.extend(
                MemorySnippet(layer=MemoryLayer.AC, text=item, source="ac")
                for item in ac_items
            )

    return MemoryLoadResult(
        constraints=constraints,
        retrieved_data=retrieved_data,
        domain_rules=(),
        warnings=tuple(warnings),
        order=tuple(order),
        rag_status=rag_status,
        ac_status=ac_status,
        snippets=tuple(snippets),
    )
