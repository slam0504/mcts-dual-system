from __future__ import annotations

# Public boundary, artifact remnant, secret leak, absolute path, and scope checker.

import fnmatch
import json
import os
import re
import subprocess
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from archcheck.common import (
    DEFAULT_SCAN_EXCLUDE_DIRS,
    Finding,
    iter_artifact_remnants,
    iter_worktree_unignored_files,
    list_git_tracked_files,
)

_CONFIG_REL = "config/public_boundary.json"
_TERMS_REL = "config/terms.json"
_GITIGNORE_REL = ".gitignore"

_DEFAULT_ABSTRACT_TERM = "".join(("Jev", " AI"))

_REQUIRED_CONFIG_KEYS: Set[str] = {
    "schema_version",
    "forbidden_path_globs",
    "scan_exclude_dirs",
    "required_gitignore_entries",
    "jev_ai_allowed_globs",
    "abs_path_patterns",
    "secret_patterns",
}

_REQUIRED_FORBIDDEN_PATH_GLOBS: Tuple[str, ...] = (
    ".private/**",
    ".remember/**",
    ".scratch/**",
    "config/*.local.json",
    "**/__pycache__/**",
    "**/*.pyc",
    "**/.DS_Store",
)

_REQUIRED_GITIGNORE_MINIMUM: Tuple[str, ...] = (
    ".private/",
    "__pycache__/",
    "*.pyc",
    ".DS_Store",
)

_REQUIRED_GITIGNORE_ENTRIES: Tuple[str, ...] = (
    ".private/",
    ".remember/",
    ".scratch/",
    "__pycache__/",
    "*.pyc",
    ".DS_Store",
)

_GITIGNORE_PROBES: Dict[str, Tuple[str, ...]] = {
    ".private/": (".private/__probe__.txt",),
    ".remember/": (".remember/__probe__.txt",),
    ".scratch/": (".scratch/__probe__.txt",),
    "__pycache__/": (
        "__pycache__/__probe__.txt",
        "nested_pkg/__pycache__/__probe__.txt",
    ),
    "*.pyc": ("__probe__.pyc", "nested_pkg/__probe__.pyc"),
    ".DS_Store": (".DS_Store", "nested_pkg/.DS_Store"),
}

_DEFAULT_ALLOWED_JEVAI_GLOBS: Tuple[str, ...] = (
    "README.md",
    "docs/**",
    "config/terms.json",
)

_DEFAULT_ABS_PATH_PATTERNS: Tuple[str, ...] = (
    r"(?i)(?<![A-Za-z0-9_.-])[/]users(?:\\)?[/][^/\s'\"`<>]+",
    r"(?i)(?<![A-Za-z0-9_.-])[/]home(?:\\)?[/][^/\s'\"`<>]+",
    r"(?i)[A-Za-z]:[\\/]+users[\\/]+[^\\/\s'\"`<>]+",
)

_EXTRA_ABS_PATH_PATTERNS: Tuple[str, ...] = (
    r"(?i)(?<![A-Za-z0-9_.-])[/]private(?:\\)?[/](?:var|tmp|etc)(?:\\)?[/][^/\s'\"`<>]+",
)

_DEFAULT_SECRET_PATTERNS: Tuple[str, ...] = (
    r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----",
    r"A[KS]IA[0-9A-Z]{16}",
    r"AIza[A-Za-z0-9_-]{35}",
    r"ya29\.[A-Za-z0-9_-]{20,}",
    r"hf_[A-Za-z0-9]{20,}",
    r"eyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}",
    r"\b(?:gh[pousr]_[A-Za-z0-9_]{16,}|github_pat_[A-Za-z0-9_]{16,}|sk-(?:proj-|ant-)?[A-Za-z0-9_-]{16,}|xox[baprs]-[A-Za-z0-9-]{12,})",
)

_JSON_STRING_LITERAL_RE = re.compile(r'"(?:\\.|[^"\\])*"')


def _reject_nonfinite(literal: str) -> Any:
    raise ValueError("non-standard JSON constant is not allowed")


def _load_strict_json_object(
    file_path: Path,
    rel_path: str,
) -> Tuple[Optional[Dict[str, Any]], List[Finding]]:
    """Load a non-symlink UTF-8 JSON object rejecting duplicate keys and non-finite numbers."""
    if file_path.is_symlink():
        return None, [
            Finding(
                code="BND-CONFIG",
                path=rel_path,
                message=f"{rel_path} must not be a symlink",
            )
        ]

    try:
        raw_bytes = file_path.read_bytes()
    except (FileNotFoundError, IsADirectoryError):
        return None, [
            Finding(
                code="BND-CONFIG",
                path=rel_path,
                message=f"missing required JSON file: {rel_path}",
            )
        ]
    except OSError as exc:
        detail = exc.strerror or type(exc).__name__
        return None, [
            Finding(
                code="BND-CONFIG",
                path=rel_path,
                message=f"failed to read {rel_path}: {detail}",
            )
        ]

    try:
        raw_text = raw_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        return None, [
            Finding(
                code="BND-CONFIG",
                path=rel_path,
                message=f"invalid UTF-8 in {rel_path}: {exc.reason}",
            )
        ]

    duplicates: List[str] = []

    def _no_duplicate_pairs(pairs: List[Tuple[str, Any]]) -> Dict[str, Any]:
        seen: Set[str] = set()
        result: Dict[str, Any] = {}
        for k, v in pairs:
            if k in seen:
                duplicates.append(k)
            else:
                seen.add(k)
            result[k] = v
        return result

    try:
        parsed = json.loads(
            raw_text,
            object_pairs_hook=_no_duplicate_pairs,
            parse_constant=_reject_nonfinite,
        )
    except json.JSONDecodeError as exc:
        return None, [
            Finding(
                code="BND-CONFIG",
                path=rel_path,
                message=f"invalid JSON in {rel_path}: {exc.msg}",
                line=exc.lineno,
            )
        ]
    except (ValueError, RecursionError) as exc:
        return None, [
            Finding(
                code="BND-CONFIG",
                path=rel_path,
                message=f"invalid JSON in {rel_path}: {type(exc).__name__}",
            )
        ]

    if duplicates:
        return None, [
            Finding(
                code="BND-CONFIG",
                path=rel_path,
                message=f"duplicate JSON key(s) in {rel_path} ({len(set(duplicates))} key(s))",
            )
        ]

    if not isinstance(parsed, dict):
        return None, [
            Finding(
                code="BND-CONFIG",
                path=rel_path,
                message=f"{rel_path} root must be a JSON object",
            )
        ]

    return parsed, []


def _validate_nonempty_str_list(
    data: Dict[str, Any],
    key: str,
    findings: List[Finding],
) -> Optional[List[str]]:
    raw = data.get(key)
    if not isinstance(raw, list) or not raw:
        findings.append(
            Finding(
                code="BND-CONFIG",
                path=_CONFIG_REL,
                message=f"{_CONFIG_REL} field '{key}' must be a non-empty list of strings",
            )
        )
        return None
    validated: List[str] = []
    for idx, item in enumerate(raw):
        if not isinstance(item, str) or not item.strip():
            findings.append(
                Finding(
                    code="BND-CONFIG",
                    path=_CONFIG_REL,
                    message=f"{_CONFIG_REL} field '{key}[{idx}]' must be a non-empty string",
                )
            )
            continue
        validated.append(item)
    return validated


def _compile_regex_list(
    patterns: Sequence[str],
    field_name: str,
    findings: List[Finding],
) -> List[re.Pattern]:
    compiled: List[re.Pattern] = []
    for idx, pat in enumerate(patterns):
        try:
            compiled.append(re.compile(pat))
        except (re.error, OverflowError, ValueError, RuntimeError) as exc:
            findings.append(
                Finding(
                    code="BND-CONFIG",
                    path=_CONFIG_REL,
                    message=f"invalid regex in {_CONFIG_REL} '{field_name}[{idx}]': {type(exc).__name__}",
                )
            )
    return compiled


def _dedup_regexes(*regex_groups: Sequence[re.Pattern]) -> List[re.Pattern]:
    """Merge compiled regex sequences while deduplicating by (pattern, flags)."""
    merged: List[re.Pattern] = []
    seen: Set[Tuple[str, int]] = set()
    for group in regex_groups:
        for rx in group:
            key = (rx.pattern, rx.flags)
            if key not in seen:
                seen.add(key)
                merged.append(rx)
    return merged


def _load_and_validate_boundary_config(root: Path) -> Tuple[Dict[str, Any], List[Finding]]:
    """Load and validate config/public_boundary.json, returning usable defaults on error."""
    findings: List[Finding] = []
    data, load_findings = _load_strict_json_object(root / "config" / "public_boundary.json", _CONFIG_REL)
    findings.extend(load_findings)

    defaults: Dict[str, Any] = {
        "forbidden_path_globs": list(_REQUIRED_FORBIDDEN_PATH_GLOBS),
        "required_gitignore_entries": list(_REQUIRED_GITIGNORE_ENTRIES),
        "jev_ai_allowed_globs": list(_DEFAULT_ALLOWED_JEVAI_GLOBS),
        "abs_path_regexes": [
            re.compile(p) for p in (*_DEFAULT_ABS_PATH_PATTERNS, *_EXTRA_ABS_PATH_PATTERNS)
        ],
        "secret_regexes": [re.compile(p) for p in _DEFAULT_SECRET_PATTERNS],
    }
    if data is None:
        return defaults, findings

    actual_keys = set(data.keys())
    missing_keys = sorted(_REQUIRED_CONFIG_KEYS - actual_keys)
    extra_keys = sorted(actual_keys - _REQUIRED_CONFIG_KEYS)
    if missing_keys:
        findings.append(
            Finding(
                code="BND-CONFIG",
                path=_CONFIG_REL,
                message=f"{_CONFIG_REL} missing required key(s): {', '.join(missing_keys)}",
            )
        )
    if extra_keys:
        findings.append(
            Finding(
                code="BND-CONFIG",
                path=_CONFIG_REL,
                message=f"{_CONFIG_REL} contains {len(extra_keys)} unknown key(s)",
            )
        )

    schema_version = data.get("schema_version")
    if isinstance(schema_version, bool) or schema_version != 1:
        findings.append(
            Finding(
                code="BND-CONFIG",
                path=_CONFIG_REL,
                message=f"{_CONFIG_REL} schema_version must equal 1",
            )
        )

    forbidden_globs = _validate_nonempty_str_list(data, "forbidden_path_globs", findings)
    if forbidden_globs is not None:
        missing_globs = [g for g in _REQUIRED_FORBIDDEN_PATH_GLOBS if g not in forbidden_globs]
        if missing_globs:
            findings.append(
                Finding(
                    code="BND-CONFIG",
                    path=_CONFIG_REL,
                    message=f"{_CONFIG_REL} forbidden_path_globs missing required rule(s): {', '.join(missing_globs)}",
                )
            )
        if len(forbidden_globs) != len(set(forbidden_globs)):
            findings.append(
                Finding(
                    code="BND-CONFIG",
                    path=_CONFIG_REL,
                    message=f"{_CONFIG_REL} forbidden_path_globs contains duplicate rule(s)",
                )
            )
        extra_globs = set(forbidden_globs) - set(_REQUIRED_FORBIDDEN_PATH_GLOBS)
        if extra_globs:
            findings.append(
                Finding(
                    code="BND-CONFIG",
                    path=_CONFIG_REL,
                    message=f"{_CONFIG_REL} forbidden_path_globs contains {len(extra_globs)} unexpected rule(s)",
                )
            )
        defaults["forbidden_path_globs"] = list(
            dict.fromkeys((*_REQUIRED_FORBIDDEN_PATH_GLOBS, *forbidden_globs))
        )

    exclude_dirs = _validate_nonempty_str_list(data, "scan_exclude_dirs", findings)
    if exclude_dirs is not None:
        missing_dirs = [d for d in DEFAULT_SCAN_EXCLUDE_DIRS if d not in exclude_dirs]
        if missing_dirs:
            findings.append(
                Finding(
                    code="BND-CONFIG",
                    path=_CONFIG_REL,
                    message=f"{_CONFIG_REL} scan_exclude_dirs missing required dir(s): {', '.join(missing_dirs)}",
                )
            )

    gi_entries = _validate_nonempty_str_list(data, "required_gitignore_entries", findings)
    if gi_entries is not None:
        missing_gi = [e for e in _REQUIRED_GITIGNORE_MINIMUM if e not in gi_entries]
        if missing_gi:
            findings.append(
                Finding(
                    code="BND-CONFIG",
                    path=_CONFIG_REL,
                    message=f"{_CONFIG_REL} required_gitignore_entries missing required entry(s): {', '.join(missing_gi)}",
                )
            )
        defaults["required_gitignore_entries"] = list(
            dict.fromkeys((*_REQUIRED_GITIGNORE_ENTRIES, *gi_entries))
        )

    allowed_globs = _validate_nonempty_str_list(data, "jev_ai_allowed_globs", findings)
    if allowed_globs is not None:
        missing_allowed = [g for g in _DEFAULT_ALLOWED_JEVAI_GLOBS if g not in allowed_globs]
        if missing_allowed:
            findings.append(
                Finding(
                    code="BND-CONFIG",
                    path=_CONFIG_REL,
                    message=f"{_CONFIG_REL} jev_ai_allowed_globs missing required rule(s): {', '.join(missing_allowed)}",
                )
            )
        if len(allowed_globs) != len(set(allowed_globs)):
            findings.append(
                Finding(
                    code="BND-CONFIG",
                    path=_CONFIG_REL,
                    message=f"{_CONFIG_REL} jev_ai_allowed_globs contains duplicate rule(s)",
                )
            )
        extra_allowed = set(allowed_globs) - set(_DEFAULT_ALLOWED_JEVAI_GLOBS)
        if extra_allowed:
            findings.append(
                Finding(
                    code="BND-CONFIG",
                    path=_CONFIG_REL,
                    message=f"{_CONFIG_REL} jev_ai_allowed_globs contains {len(extra_allowed)} unexpected rule(s)",
                )
            )
        defaults["jev_ai_allowed_globs"] = list(_DEFAULT_ALLOWED_JEVAI_GLOBS)

    abs_patterns = _validate_nonempty_str_list(data, "abs_path_patterns", findings)
    if abs_patterns is not None:
        compiled_abs = _compile_regex_list(abs_patterns, "abs_path_patterns", findings)
        if compiled_abs:
            defaults["abs_path_regexes"] = _dedup_regexes(
                compiled_abs, defaults["abs_path_regexes"]
            )

    secret_patterns = _validate_nonempty_str_list(data, "secret_patterns", findings)
    if secret_patterns is not None:
        compiled_secrets = _compile_regex_list(
            secret_patterns, "secret_patterns", findings
        )
        if compiled_secrets:
            defaults["secret_regexes"] = _dedup_regexes(
                compiled_secrets, defaults["secret_regexes"]
            )

    return defaults, findings


def _load_abstract_terms(root: Path) -> Tuple[Optional[List[str]], List[Finding]]:
    """Load abstract model term from config/terms.json; skip if terms.json is absent."""
    terms_path = root / "config" / "terms.json"
    if not terms_path.exists() and not terms_path.is_symlink():
        return None, []

    data, findings = _load_strict_json_object(terms_path, _TERMS_REL)
    if data is None:
        return None, findings

    model_mapping = data.get("model_mapping")
    if not isinstance(model_mapping, dict):
        return None, [
            Finding(
                code="BND-CONFIG",
                path=_TERMS_REL,
                message=f"{_TERMS_REL} model_mapping must be a JSON object",
            )
        ]

    abstract_val = model_mapping.get("abstract")
    if not isinstance(abstract_val, str) or not abstract_val.strip():
        return None, [
            Finding(
                code="BND-CONFIG",
                path=_TERMS_REL,
                message=f"{_TERMS_REL} model_mapping.abstract must be a non-empty string",
            )
        ]

    cleaned = abstract_val.strip()
    terms: List[str] = [_DEFAULT_ABSTRACT_TERM]
    if cleaned not in terms:
        terms.append(cleaned)
    return terms, []


def _positive_satisfies_required(rule: str, req: str) -> bool:
    if req.endswith("/"):
        base = req[:-1]
        accepted = {
            f"{base}/",
            base,
            f"**/{base}/",
            f"**/{base}",
            f"**/{base}/**",
        }
        if base != "__pycache__":
            accepted.update({f"/{base}/", f"/{base}", f"/{base}/**", f"{base}/**"})
        return rule in accepted

    accepted = {req, f"**/{req}"}
    return rule in accepted


def _unescape_git_pattern(pat: str) -> str:
    """Strip backslash escapes before non-wildcard characters in gitignore patterns."""
    out: List[str] = []
    i = 0
    n = len(pat)
    while i < n:
        ch = pat[i]
        if ch == "\\" and i + 1 < n:
            nxt = pat[i + 1]
            if nxt in ("*", "?", "[", "]"):
                out.append("\\")
                out.append(nxt)
            else:
                out.append(nxt)
            i += 2
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def _safe_fnmatchcase(name: str, pat: str) -> bool:
    try:
        return fnmatch.fnmatchcase(name, pat)
    except re.error:
        return False


def _negation_undoes_required(neg_pat: str, req: str) -> bool:
    neg_pat = _unescape_git_pattern(neg_pat)
    dir_only = neg_pat.endswith("/")
    neg_clean = neg_pat.lstrip("/").rstrip("/")
    if not neg_clean:
        return False

    stripped = neg_clean
    while stripped.startswith("**/"):
        stripped = stripped[3:]
    if stripped in ("*", "**"):
        return req.endswith("/") or not dir_only

    if req.endswith("/"):
        base = req[:-1]
        if "/" not in stripped:
            return _safe_fnmatchcase(base, stripped)
        parts = stripped.split("/")
        if parts[0] == "**" or _safe_fnmatchcase(base, parts[0]):
            return True
        if base == "__pycache__" and any(
            p == "**" or _safe_fnmatchcase(base, p) for p in parts
        ):
            return True
        return False

    if neg_clean == req or neg_clean == "**/" + req:
        return True
    if dir_only:
        return False

    last_seg = stripped.rsplit("/", 1)[-1]
    if last_seg == "**":
        return True
    if req.startswith("*."):
        suffix = req[1:]
        if last_seg.endswith(suffix):
            return True
        if _safe_fnmatchcase("sample" + suffix, last_seg):
            return True
        if _safe_fnmatchcase(".sample" + suffix, last_seg):
            return True
        return False

    return _safe_fnmatchcase(req, last_seg)


def _check_gitignore(root: Path, required_entries: Sequence[str]) -> List[Finding]:
    gi_path = root / ".gitignore"
    if gi_path.is_symlink():
        return [
            Finding(
                code="BND-GITIGNORE",
                path=_GITIGNORE_REL,
                message=".gitignore must not be a symlink",
            )
        ]
    if not gi_path.is_file():
        return [
            Finding(
                code="BND-GITIGNORE",
                path=_GITIGNORE_REL,
                message="missing required .gitignore file",
            )
        ]

    try:
        raw_bytes = gi_path.read_bytes()
    except OSError as exc:
        detail = exc.strerror or type(exc).__name__
        return [
            Finding(
                code="BND-GITIGNORE",
                path=_GITIGNORE_REL,
                message=f"failed to read .gitignore: {detail}",
            )
        ]

    if b"\x00" in raw_bytes:
        return [
            Finding(
                code="BND-GITIGNORE",
                path=_GITIGNORE_REL,
                message="NUL byte is not allowed in .gitignore",
            )
        ]

    try:
        content = raw_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        return [
            Finding(
                code="BND-GITIGNORE",
                path=_GITIGNORE_REL,
                message=f"invalid UTF-8 in .gitignore: {exc.reason}",
            )
        ]

    # Git dir.c:skip_utf8_bom strips at most one leading UTF-8 BOM at byte 0.
    if content.startswith("\ufeff"):
        content = content[1:]

    active: Dict[str, bool] = {entry: False for entry in required_entries}
    # Git dir.c:add_patterns_from_buffer splits lines strictly on '\n' (with optional preceding '\r').
    for chunk in content.split("\n"):
        raw_line = chunk[:-1] if chunk.endswith("\r") else chunk
        if raw_line.startswith("#"):
            continue
        # Git strips only unescaped trailing spaces; leading spaces and tabs are literal filename characters.
        line = re.sub(r"((?:^|[^\\])(?:\\\\)*) +$", r"\1", raw_line)
        if not line:
            continue
        if line.startswith("!"):
            neg_pat = line[1:]
            if not neg_pat:
                continue
            for entry in required_entries:
                if _negation_undoes_required(neg_pat, entry):
                    active[entry] = False
        else:
            for entry in required_entries:
                if _positive_satisfies_required(line, entry):
                    active[entry] = True

    if (root / ".git").exists() and any(active.values()):
        probe_entries = [
            entry for entry in _GITIGNORE_PROBES if active.get(entry, False)
        ]
        if probe_entries:
            probe_paths = [
                probe_path
                for entry in probe_entries
                for probe_path in _GITIGNORE_PROBES[entry]
            ]
            cmd = [
                "git",
                "--no-optional-locks",
                "-C",
                str(root),
                "-c",
                "core.excludesFile=/dev/null",
                "check-ignore",
                "--no-index",
                "--stdin",
            ]
            git_env = {
                **os.environ,
                "GIT_CONFIG_GLOBAL": "/dev/null",
                "GIT_CONFIG_SYSTEM": "/dev/null",
            }
            for key in (
                "GIT_DIR",
                "GIT_WORK_TREE",
                "GIT_INDEX_FILE",
                "GIT_OBJECT_DIRECTORY",
                "GIT_ALTERNATE_OBJECT_DIRECTORIES",
                "GIT_COMMON_DIR",
            ):
                git_env.pop(key, None)
            try:
                proc = subprocess.run(
                    cmd,
                    input="\n".join(probe_paths) + "\n",
                    env=git_env,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    check=False,
                )
            except FileNotFoundError:
                proc = None
            if proc is not None and proc.returncode in (0, 1):
                ignored_paths = set(proc.stdout.splitlines())
                for entry in probe_entries:
                    if not all(p in ignored_paths for p in _GITIGNORE_PROBES[entry]):
                        active[entry] = False

    findings: List[Finding] = []
    for entry in required_entries:
        if not active.get(entry, False):
            display_entry = entry if entry in _REQUIRED_GITIGNORE_ENTRIES else "<custom-entry>"
            findings.append(
                Finding(
                    code="BND-GITIGNORE",
                    path=_GITIGNORE_REL,
                    message=f".gitignore missing or negated required entry: {display_entry}",
                )
            )
    return findings


def _match_glob(rel_posix: str, pattern: str) -> bool:
    """Segment-aware POSIX glob matcher supporting ** across zero or more directories."""
    norm_path = rel_posix.lstrip("./") if rel_posix.startswith("./") else rel_posix
    norm_pat = pattern.lstrip("./") if pattern.startswith("./") else pattern
    if norm_pat.endswith("/"):
        norm_pat = norm_pat + "**"

    path_parts = tuple(p for p in norm_path.split("/") if p)
    pat_parts = tuple(p for p in norm_pat.split("/") if p)
    if not path_parts or not pat_parts:
        return False

    num_pat = len(pat_parts)
    num_path = len(path_parts)

    @lru_cache(maxsize=None)
    def _match(pi: int, si: int) -> bool:
        if pi == num_pat:
            return si == num_path
        pat_seg = pat_parts[pi]
        if pat_seg == "**":
            if pi == num_pat - 1:
                return si < num_path
            if _match(pi + 1, si):
                return True
            return si < num_path and _match(pi, si + 1)
        if si == num_path:
            return False
        if _safe_fnmatchcase(path_parts[si], pat_seg):
            return _match(pi + 1, si + 1)
        return False

    return _match(0, 0)


def _decode_json_escaped_line(line: str) -> Tuple[List[str], Optional[str]]:
    """Decode JSON string literals containing backslash escapes on a single line."""
    decoded_fragments: List[str] = []
    rebuilt_parts: List[str] = []
    last_idx = 0
    changed = False

    for match in _JSON_STRING_LITERAL_RE.finditer(line):
        raw_lit = match.group(0)
        if "\\" not in raw_lit:
            continue
        try:
            decoded_val = json.loads(raw_lit)
        except (ValueError, RecursionError):
            continue
        if not isinstance(decoded_val, str):
            continue
        changed = True
        decoded_fragments.append(decoded_val)
        if "\n" not in decoded_val and "\r" not in decoded_val:
            rebuilt_parts.append(line[last_idx : match.start()])
            rebuilt_parts.append(json.dumps(decoded_val, ensure_ascii=False))
            last_idx = match.end()

    if not changed:
        return decoded_fragments, None

    rebuilt_parts.append(line[last_idx:])
    return decoded_fragments, "".join(rebuilt_parts)


def _scan_text_content(
    rel_path: str,
    full_text: str,
    abs_path_regexes: Sequence[re.Pattern],
    secret_regexes: Sequence[re.Pattern],
    abstract_regexes: Optional[Sequence[re.Pattern]],
    findings: List[Finding],
) -> None:
    for rx in secret_regexes:
        for match in rx.finditer(full_text):
            lineno = full_text.count("\n", 0, match.start()) + 1
            findings.append(
                Finding(
                    code="BND-SECRET",
                    path=rel_path,
                    message="forbidden secret or credential pattern matched",
                    line=lineno,
                )
            )

    for lineno, line in enumerate(full_text.splitlines(), start=1):
        if any(rx.search(line) is not None for rx in abs_path_regexes):
            findings.append(
                Finding(
                    code="BND-ABS-PATH",
                    path=rel_path,
                    message="forbidden local absolute path matched",
                    line=lineno,
                )
            )

        if abstract_regexes is not None and any(
            rx.search(line) is not None for rx in abstract_regexes
        ):
            findings.append(
                Finding(
                    code="BND-JEVAI-SCOPE",
                    path=rel_path,
                    message="abstract model concept term is outside allowed scope",
                    line=lineno,
                )
            )

        decoded_fragments, rebuilt_line = _decode_json_escaped_line(line)
        candidates: List[str] = []
        for frag in decoded_fragments:
            sublines = frag.splitlines()
            candidates.extend(sublines if sublines else [frag])
        if rebuilt_line is not None and rebuilt_line != line:
            candidates.append(rebuilt_line)

        for candidate in candidates:
            if any(rx.search(candidate) is not None for rx in abs_path_regexes):
                findings.append(
                    Finding(
                        code="BND-ABS-PATH",
                        path=rel_path,
                        message="forbidden local absolute path matched",
                        line=lineno,
                    )
                )
            if any(rx.search(candidate) is not None for rx in secret_regexes):
                findings.append(
                    Finding(
                        code="BND-SECRET",
                        path=rel_path,
                        message="forbidden secret or credential pattern matched",
                        line=lineno,
                    )
                )
            if abstract_regexes is not None and any(
                rx.search(candidate) is not None for rx in abstract_regexes
            ):
                findings.append(
                    Finding(
                        code="BND-JEVAI-SCOPE",
                        path=rel_path,
                        message="abstract model concept term is outside allowed scope",
                        line=lineno,
                    )
                )


def _decode_scan_bytes(raw_bytes: bytes) -> List[str]:
    """Decode raw file bytes into candidate text views across UTF-8, UTF-16, UTF-32, and NUL-stripped forms."""
    if not raw_bytes:
        return [""]

    has_nul = b"\x00" in raw_bytes
    has_utf16_32_bom = raw_bytes.startswith((b"\xff\xfe", b"\xfe\xff", b"\x00\x00\xfe\xff"))

    if not has_nul and not has_utf16_32_bom:
        try:
            return [raw_bytes.decode("utf-8-sig")]
        except UnicodeDecodeError:
            pass

    views: List[str] = []
    seen: Set[str] = set()

    def _add_view(text: str) -> None:
        if text and text not in seen:
            seen.add(text)
            views.append(text)

    if raw_bytes.startswith((b"\xff\xfe\x00\x00", b"\x00\x00\xfe\xff")):
        _add_view(raw_bytes.decode("utf-32", errors="ignore"))
    elif raw_bytes.startswith((b"\xff\xfe", b"\xfe\xff")):
        _add_view(raw_bytes.decode("utf-16", errors="ignore"))

    try:
        _add_view(raw_bytes.decode("utf-8-sig"))
    except UnicodeDecodeError:
        pass

    if has_nul:
        for enc in ("utf-16", "utf-16-le", "utf-16-be", "utf-32-le", "utf-32-be"):
            try:
                _add_view(raw_bytes.decode(enc, errors="ignore"))
            except UnicodeError:
                pass
        stripped = raw_bytes.replace(b"\x00", b"")
        if stripped:
            try:
                _add_view(stripped.decode("utf-8-sig"))
            except UnicodeDecodeError:
                _add_view(stripped.decode("utf-8", errors="replace"))
                _add_view(stripped.decode("latin-1"))
    else:
        _add_view(raw_bytes.decode("latin-1"))

    return views


def _read_scan_target_text(
    root: Path,
    rel_path: str,
) -> Tuple[List[str], Optional[Finding]]:
    """Read working-tree file views or symlink target text; deleted tracked files and unreadable symlinks yield no views."""
    file_path = root / rel_path
    if file_path.is_symlink():
        try:
            target_text = os.readlink(file_path)
        except OSError:
            return [], None
        return [target_text], None

    if not file_path.exists() or file_path.is_dir():
        return [], None

    try:
        raw_bytes = file_path.read_bytes()
    except FileNotFoundError:
        return [], None
    except OSError as exc:
        detail = exc.strerror or type(exc).__name__
        return [], Finding(
            code="BND-CONFIG",
            path=rel_path,
            message=f"failed to read {rel_path}: {detail}",
        )

    return _decode_scan_bytes(raw_bytes), None


def check(root: Path) -> List[Finding]:
    """Run public boundary, gitignore, artifact remnant, secret, and scope checks."""
    findings: List[Finding] = []

    cfg, cfg_findings = _load_and_validate_boundary_config(root)
    findings.extend(cfg_findings)

    abstract_terms, terms_findings = _load_abstract_terms(root)
    findings.extend(terms_findings)

    findings.extend(
        _check_gitignore(
            root,
            list(dict.fromkeys((*_REQUIRED_GITIGNORE_ENTRIES, *cfg["required_gitignore_entries"]))),
        )
    )

    for remnant_path in iter_artifact_remnants(root):
        findings.append(
            Finding(
                code="BND-ARTIFACT",
                path=remnant_path,
                message=f"artifact remnant found in worktree: {remnant_path}",
            )
        )

    abs_path_regexes: List[re.Pattern] = cfg["abs_path_regexes"]
    secret_regexes: List[re.Pattern] = cfg["secret_regexes"]
    forbidden_path_globs: List[str] = cfg["forbidden_path_globs"]
    allowed_jevai_globs: List[str] = list(_DEFAULT_ALLOWED_JEVAI_GLOBS)

    abstract_regexes: Optional[List[re.Pattern]] = None
    if abstract_terms is not None:
        abstract_regexes = [
            re.compile(
                r"(?<![A-Za-z0-9_])" + re.escape(term) + r"(?![A-Za-z0-9_])",
                re.IGNORECASE,
            )
            for term in abstract_terms
        ]

    tracked = set(list_git_tracked_files(root))
    unignored = set(iter_worktree_unignored_files(root))
    scan_paths = sorted(tracked | unignored)

    for rel_path in scan_paths:
        if any(_match_glob(rel_path, pat) for pat in forbidden_path_globs):
            findings.append(
                Finding(
                    code="BND-FORBIDDEN-PATH",
                    path=rel_path,
                    message=f"forbidden path present in scan set: {rel_path}",
                )
            )

        text_views, read_finding = _read_scan_target_text(root, rel_path)
        if read_finding is not None:
            findings.append(read_finding)
            continue
        if not text_views:
            continue

        scope_regexes: Optional[Sequence[re.Pattern]] = None
        if abstract_regexes is not None and not any(
            _match_glob(rel_path, pat) for pat in allowed_jevai_globs
        ):
            scope_regexes = abstract_regexes

        for text_view in text_views:
            _scan_text_content(
                rel_path=rel_path,
                full_text=text_view,
                abs_path_regexes=abs_path_regexes,
                secret_regexes=secret_regexes,
                abstract_regexes=scope_regexes,
                findings=findings,
            )

    deduped: Dict[Tuple[str, int, str, str], Finding] = {}
    for item in findings:
        key = (item.path, item.line or 0, item.code, item.message)
        if key not in deduped:
            deduped[key] = item

    return [deduped[k] for k in sorted(deduped)]
