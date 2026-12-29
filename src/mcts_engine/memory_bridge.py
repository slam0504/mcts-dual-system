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
REQUIRED_CONSTRAINT_FIELDS = ("status", "presentation", "verification_state")
ALLOWED_VERIFICATION_STATES = frozenset({"verified", "not-applicable"})
_RAG_META_FIELDS = (
    "project",
    "doc_id",
    "status",
    "presentation",
    "verification_state",
    "superseded_by",
)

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
_PATH_PREFIX_BOUNDARY = r"(?:^|(?<=[\s'\"`(=:,;\[{<]))"
_PATH_SEGMENT_TAIL = r"(?:[^\s'\"`()\[\]{}<>:;,.]|\.(?=[^\s'\"`()\[\]{}<>:;,]))"
_WIN_DRIVE_PREFIX_RE = re.compile(r"^[A-Za-z]:[\\/]")
_POSIX_ABS_PATH_RE = re.compile(
    rf"{_PATH_PREFIX_BOUNDARY}/(?!/){_PATH_SEGMENT_TAIL}+"
)
_HOME_ABS_PATH_RE = re.compile(
    rf"{_PATH_PREFIX_BOUNDARY}~[\\/]{_PATH_SEGMENT_TAIL}+"
)
_WINDOWS_ABS_PATH_RE = re.compile(
    rf"(?<![A-Za-z0-9_.\-])[A-Za-z]:[\\/]{_PATH_SEGMENT_TAIL}*"
)
_WINDOWS_UNC_PATH_RE = re.compile(
    rf"{_PATH_PREFIX_BOUNDARY}\\\\[^\s'\"`()\[\]{{}}<>\\/:;,]+\\{_PATH_SEGMENT_TAIL}+"
)
_REDACTED_PATH_TAIL_RE = re.compile(
    rf"<path>(?:[\\/]{_PATH_SEGMENT_TAIL}*)+"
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
    rag_subcommand: str = "planner"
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
        ac_count = (
            sum(1 for item in self.snippets if item.layer == MemoryLayer.AC)
            if self.snippets
            else len(self.retrieved_data)
        )
        return {
            "order": list(self.order),
            "rag": {
                "status": self.rag_status,
                "count": len(self.constraints),
            },
            "ac": {
                "status": self.ac_status,
                "count": ac_count,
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


def _is_absolute_path_value(value: str) -> bool:
    if not value.strip("/\\"):
        return False
    if value.startswith("/") or value.startswith("\\\\"):
        return True
    if (value.startswith("~/") or value.startswith("~\\")) and len(value) > 2:
        return True
    return bool(_WIN_DRIVE_PREFIX_RE.match(value)) and len(value) > 3


def _collect_config_paths(config: MemoryConfig) -> Tuple[str, ...]:
    candidates: set[str] = set()
    for field_name in _MEMORY_PATH_FIELDS:
        raw = getattr(config, field_name)
        if not isinstance(raw, str):
            continue
        cleaned = raw.strip()
        if not cleaned or not _is_absolute_path_value(cleaned):
            continue
        variants = [cleaned]
        trimmed = cleaned.rstrip("/\\")
        if trimmed and _is_absolute_path_value(trimmed):
            variants.append(trimmed)
        if "\\" in cleaned:
            fwd = cleaned.replace("\\", "/")
            variants.append(fwd)
            fwd_trimmed = fwd.rstrip("/")
            if fwd_trimmed and _is_absolute_path_value(fwd_trimmed):
                variants.append(fwd_trimmed)
        candidates.update(variants)
    return tuple(sorted(candidates, key=len, reverse=True))


def _redact_warning_text(
    text: str,
    secrets: Sequence[str],
    config_paths: Sequence[str] = (),
) -> str:
    redacted = _INLINE_CRED_RE.sub("Bearer [REDACTED]", text)
    for path_val in config_paths:
        if path_val:
            redacted = redacted.replace(path_val, "<path>")
    redacted = _REDACTED_PATH_TAIL_RE.sub("<path>", redacted)
    redacted = _WINDOWS_ABS_PATH_RE.sub("<path>", redacted)
    redacted = _WINDOWS_UNC_PATH_RE.sub("<path>", redacted)
    redacted = _HOME_ABS_PATH_RE.sub("<path>", redacted)
    redacted = _POSIX_ABS_PATH_RE.sub("<path>", redacted)
    for sec in secrets:
        if sec:
            redacted = redacted.replace(sec, "[REDACTED]")
    return redacted


def evaluate_constraint_eligibility(item: Any) -> Tuple[bool, Optional[str]]:
    """Return (eligible, reason) for a planner constraint candidate without default-filling.

    Requires explicit status == 'approved', presentation == 'active',
    verification_state in ('verified', 'not-applicable'), and no superseded_by.
    """
    if not isinstance(item, Mapping):
        return False, "missing_fields:status,presentation,verification_state"

    missing: List[str] = []
    invalid: List[str] = []
    for field_name in REQUIRED_CONSTRAINT_FIELDS:
        if field_name not in item or item[field_name] is None:
            missing.append(field_name)
        elif not isinstance(item[field_name], str):
            invalid.append(field_name)
        elif not item[field_name].strip():
            missing.append(field_name)

    if missing:
        return False, f"missing_fields:{','.join(missing)}"
    if invalid:
        return False, f"invalid_fields:{','.join(invalid)}"

    superseded_by = item.get("superseded_by")
    if superseded_by is not None:
        if isinstance(superseded_by, str):
            if superseded_by.strip():
                return False, "superseded"
        elif isinstance(superseded_by, (list, tuple, set, frozenset)):
            if len(superseded_by) > 0:
                return False, "superseded"
        else:
            return False, "superseded"

    status = item["status"]
    presentation = item["presentation"]
    ver_state = item["verification_state"]

    if status == "superseded" or presentation == "superseded":
        return False, "superseded"
    if status != "approved" or presentation != "active":
        return False, "not_approved"
    if ver_state not in ALLOWED_VERIFICATION_STATES:
        return False, "verification_failed"
    return True, None


def _json_safe_meta_value(value: Any) -> Any:
    if value is None or isinstance(value, (str, int, bool)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else str(value)
    if isinstance(value, (list, tuple)):
        return [_json_safe_meta_value(v) for v in value]
    if isinstance(value, (set, frozenset)):
        return sorted((_json_safe_meta_value(v) for v in value), key=str)
    if isinstance(value, Mapping):
        return {str(k): _json_safe_meta_value(v) for k, v in value.items()}
    return str(value)


def _format_snippet_item(item: Any, *, include_project: bool = False) -> Optional[str]:
    if isinstance(item, str):
        cleaned = " ".join(item.split())
        return cleaned if cleaned else None
    if isinstance(item, Mapping):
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
        project_prefix = ""
        if include_project:
            raw_project = item.get("project")
            if isinstance(raw_project, str) and raw_project.strip():
                project_prefix = raw_project.strip()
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
        label = (
            f"{project_prefix}:{title_parts[0]}"
            if project_prefix and title_parts
            else (title_parts[0] if title_parts else project_prefix)
        )
        if body_text and label:
            return f"[{label}] {body_text}"
        if body_text:
            return body_text
        if label:
            return label
        serialized = json.dumps(dict(item), ensure_ascii=False, sort_keys=True)
        return serialized if serialized != "{}" else None
    return None


def _format_rag_retrieved_item(
    item: Any,
    *,
    source_section: str,
    reason: str,
) -> str:
    meta: Dict[str, Any] = {
        "source": source_section,
        "reason": reason,
    }
    if isinstance(item, Mapping):
        for field_name in _RAG_META_FIELDS:
            meta[field_name] = (
                _json_safe_meta_value(item[field_name])
                if field_name in item
                else None
            )
        text = _format_snippet_item(item, include_project=True)
    else:
        for field_name in _RAG_META_FIELDS:
            meta[field_name] = None
        text = _format_snippet_item(item)
    meta_json = json.dumps(meta, ensure_ascii=False, sort_keys=True, allow_nan=False)
    return f"{text} | meta={meta_json}" if text else f"meta={meta_json}"


def _extract_payload_object(stdout_text: str) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    try:
        data = json.loads(stdout_text)
    except (json.JSONDecodeError, ValueError) as exc:
        return None, f"invalid JSON output ({exc})"
    if not isinstance(data, dict):
        return None, "output root must be a JSON object"
    if data.get("ok") is not True:
        err = data.get("error") or data.get("message") or "ok is false"
        return None, f"query failed: {err}"
    payload = data.get("payload")
    if not isinstance(payload, dict):
        return None, "missing or invalid payload object"
    return payload, None


def _read_payload_list(
    payload: Mapping[str, Any],
    key: str,
) -> Tuple[List[Any], Optional[str]]:
    if key not in payload or payload[key] is None:
        return [], None
    raw_list = payload[key]
    if not isinstance(raw_list, list):
        return [], f"payload.{key} must be a list"
    return raw_list, None


def _explicit_reason_or(item: Any, fallback: str) -> str:
    if isinstance(item, Mapping):
        raw_reason = item.get("reason")
        if isinstance(raw_reason, str) and raw_reason.strip():
            return raw_reason.strip()
    return fallback


def _parse_layer_stdout(
    stdout_text: str,
    list_keys: Sequence[str],
) -> Tuple[Tuple[str, ...], Optional[str]]:
    payload, err = _extract_payload_object(stdout_text)
    if err is not None or payload is None:
        return (), err

    raw_items: List[Any] = []
    for key in list_keys:
        items, list_err = _read_payload_list(payload, key)
        if list_err is not None:
            return (), list_err
        raw_items.extend(items)

    formatted: List[str] = []
    for item in raw_items:
        text = _format_snippet_item(item)
        if text:
            formatted.append(text)
    return tuple(formatted), None


def _parse_rag_stdout(
    stdout_text: str,
    *,
    subcommand: str = "planner",
) -> Tuple[Tuple[Tuple[str, ...], Tuple[str, ...]], Optional[str]]:
    if subcommand not in ALLOWED_RAG_SUBCOMMANDS:
        return ((), ()), f"disallowed RAG subcommand: {subcommand!r}"
    payload, err = _extract_payload_object(stdout_text)
    if err is not None or payload is None:
        return ((), ()), err

    constraints_raw, c_err = _read_payload_list(payload, "constraints")
    if c_err is not None:
        return ((), ()), c_err
    excluded_raw, e_err = _read_payload_list(payload, "excluded")
    if e_err is not None:
        return ((), ()), e_err
    hits_raw, h_err = _read_payload_list(payload, "hits")
    if h_err is not None:
        return ((), ()), h_err

    constraints_out: List[str] = []
    retrieved_out: List[str] = []

    if subcommand == "planner":
        for item in constraints_raw:
            eligible, reason = evaluate_constraint_eligibility(item)
            if eligible:
                text = _format_snippet_item(item, include_project=True)
                if text:
                    constraints_out.append(text)
            else:
                retrieved_out.append(
                    _format_rag_retrieved_item(
                        item,
                        source_section="planner.constraints",
                        reason=reason or "ineligible",
                    )
                )
        for item in excluded_raw:
            eligible, eval_reason = evaluate_constraint_eligibility(item)
            fallback_reason = (
                eval_reason if (not eligible and eval_reason) else "excluded"
            )
            retrieved_out.append(
                _format_rag_retrieved_item(
                    item,
                    source_section="planner.excluded",
                    reason=_explicit_reason_or(item, fallback_reason),
                )
            )
        for item in hits_raw:
            retrieved_out.append(
                _format_rag_retrieved_item(
                    item,
                    source_section="planner.hits",
                    reason=_explicit_reason_or(item, "unverified_hit"),
                )
            )
    else:
        for key, raw_items in (
            ("hits", hits_raw),
            ("constraints", constraints_raw),
            ("excluded", excluded_raw),
        ):
            for item in raw_items:
                retrieved_out.append(
                    _format_rag_retrieved_item(
                        item,
                        source_section=f"explorer.{key}",
                        reason=_explicit_reason_or(item, "explorer_mode"),
                    )
                )

    return (tuple(constraints_out), tuple(retrieved_out)), None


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


def _deidentify_missing_path(filename: Any) -> Optional[str]:
    """Strip directory prefixes from missing-file paths so local paths are never leaked."""
    if not isinstance(filename, str) or not filename.strip():
        return None
    raw = filename.strip()
    if "/" not in raw and "\\" not in raw:
        return raw
    return Path(raw.replace("\\", "/")).name or "file not found"


def _run_layer(
    layer: MemoryLayer,
    argv: Tuple[str, ...],
    *,
    timeout: float,
    runner: RunnerFn,
    sub_env: Mapping[str, str],
    cwd: Optional[str],
    parser_fn: Callable[[str], Tuple[Any, Optional[str]]],
    secrets: Sequence[str],
    config_paths: Sequence[str] = (),
) -> Tuple[Any, Optional[str]]:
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
        return None, _redact_warning_text(
            f"{layer.value} degraded: timed out after {timeout}s",
            secrets,
            config_paths=config_paths,
        )
    except FileNotFoundError as exc:
        detail = (
            _deidentify_missing_path(exc.filename)
            or exc.strerror
            or "file not found"
        )
        return None, _redact_warning_text(
            f"{layer.value} degraded: missing executable or script ({detail})",
            secrets,
            config_paths=config_paths,
        )
    except OSError as exc:
        detail = exc.strerror or type(exc).__name__
        return None, _redact_warning_text(
            f"{layer.value} degraded: execution failed ({detail})",
            secrets,
            config_paths=config_paths,
        )

    if proc.returncode != 0:
        err_tail = (proc.stderr or proc.stdout or "").strip().splitlines()
        detail = err_tail[-1] if err_tail else f"exit code {proc.returncode}"
        return None, _redact_warning_text(
            f"{layer.value} degraded: exit code {proc.returncode} ({detail})",
            secrets,
            config_paths=config_paths,
        )

    parsed, parse_err = parser_fn(proc.stdout or "")
    if parse_err is not None:
        return None, _redact_warning_text(
            f"{layer.value} degraded: {parse_err}",
            secrets,
            config_paths=config_paths,
        )
    return parsed, None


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
    config_paths = _collect_config_paths(config)
    active_runner: RunnerFn = (
        _default_subprocess_runner if runner is None else runner
    )

    order: List[str] = []
    warnings: List[str] = []
    snippets: List[MemorySnippet] = []
    constraints: Tuple[str, ...] = ()
    rag_retrieved: Tuple[str, ...] = ()
    ac_retrieved: Tuple[str, ...] = ()
    rag_status = "disabled"
    ac_status = "disabled"

    # Invariant: RAG MUST execute before AC when both layers are enabled.
    if config.rag_enabled:
        order.append(MemoryLayer.RAG.value)
        rag_argv = build_rag_argv(config, query)
        rag_env = dict(base_env)
        rag_env["PYTHONDONTWRITEBYTECODE"] = "1"
        rag_parsed, rag_warn = _run_layer(
            MemoryLayer.RAG,
            rag_argv,
            timeout=config.timeout,
            runner=active_runner,
            sub_env=rag_env,
            cwd=None,
            parser_fn=lambda text: _parse_rag_stdout(
                text, subcommand=config.rag_subcommand
            ),
            secrets=secrets,
            config_paths=config_paths,
        )
        if rag_warn is not None:
            if config.require_memory:
                raise MemoryUnavailable(rag_warn)
            warnings.append(rag_warn)
            rag_status = "degraded"
        else:
            constraints, rag_retrieved = rag_parsed
            rag_status = "ok"
            snippets.extend(
                MemorySnippet(layer=MemoryLayer.RAG, text=item, source="rag")
                for item in constraints
            )
            snippets.extend(
                MemorySnippet(layer=MemoryLayer.RAG, text=item, source="rag")
                for item in rag_retrieved
            )

    if config.ac_enabled:
        order.append(MemoryLayer.AC.value)
        ac_argv = build_ac_argv(config, query)
        ac_env = _build_ac_subprocess_env(config, base_env)
        ac_cli_path = (
            Path(config.ac_root) / "src" / "agent_context" / "cli.py"
            if runner is None and config.ac_root is not None
            else None
        )
        if ac_cli_path is not None and not ac_cli_path.is_file():
            ac_items = None
            ac_warn = _redact_warning_text(
                f"{MemoryLayer.AC.value} degraded: missing executable or script (src/agent_context/cli.py)",
                secrets,
                config_paths=config_paths,
            )
        else:
            ac_items, ac_warn = _run_layer(
                MemoryLayer.AC,
                ac_argv,
                timeout=config.timeout,
                runner=active_runner,
                sub_env=ac_env,
                cwd=config.ac_cwd,
                parser_fn=_parse_ac_stdout,
                secrets=secrets,
                config_paths=config_paths,
            )
        if ac_warn is not None:
            if config.require_memory:
                raise MemoryUnavailable(ac_warn)
            warnings.append(ac_warn)
            ac_status = "degraded"
        else:
            ac_retrieved = ac_items
            ac_status = "ok"
            snippets.extend(
                MemorySnippet(layer=MemoryLayer.AC, text=item, source="ac")
                for item in ac_items
            )

    return MemoryLoadResult(
        constraints=constraints,
        retrieved_data=rag_retrieved + ac_retrieved,
        domain_rules=(),
        warnings=tuple(warnings),
        order=tuple(order),
        rag_status=rag_status,
        ac_status=ac_status,
        snippets=tuple(snippets),
    )
