from __future__ import annotations

# Shared models, git queries, file enumeration, and JSON helpers.

import fnmatch
import json
import os
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, List, Optional, Sequence, Set, Tuple

DEFAULT_SCAN_EXCLUDE_DIRS: Tuple[str, ...] = (
    ".git",
    ".private",
    ".remember",
    ".scratch",
    "__pycache__",
)

ARTIFACT_SKIP_DIRS: Set[str] = {
    ".git",
    ".private",
    ".remember",
    ".scratch",
}
_REPO_ROOT = Path(__file__).resolve().parent.parent.parent


@dataclass(frozen=True)
class Finding:
    """Immutable verification finding emitted by checkers and CLI guards."""

    code: str
    path: str
    message: str
    line: Optional[int] = None


_GIT_ENV_STRIP_KEYS: Tuple[str, ...] = (
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_INDEX_FILE",
    "GIT_OBJECT_DIRECTORY",
    "GIT_ALTERNATE_OBJECT_DIRECTORIES",
    "GIT_COMMON_DIR",
)


def _sanitized_git_env() -> dict:
    return {k: v for k, v in os.environ.items() if k not in _GIT_ENV_STRIP_KEYS}


def _run_git_readonly(
    root: Path,
    args: Sequence[str],
    binary: bool = False,
) -> subprocess.CompletedProcess:
    cmd = ["git", "--no-optional-locks", "-C", str(root), *args]
    env = _sanitized_git_env()
    if binary:
        return subprocess.run(
            cmd,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
    return subprocess.run(
        cmd,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )


def is_git_repo(root: Path) -> bool:
    """Return True if root itself is a git repository or worktree root."""
    if not root.is_dir():
        return False
    dot_git = root / ".git"
    if not dot_git.exists() and not dot_git.is_symlink():
        return False
    try:
        proc = _run_git_readonly(root, ["rev-parse", "--is-inside-work-tree"])
    except OSError as exc:
        detail = exc.strerror or type(exc).__name__
        raise RuntimeError(f"failed to run git rev-parse: {detail}") from exc
    if proc.returncode != 0:
        stderr_msg = proc.stderr.strip()
        raise RuntimeError(
            f"git rev-parse failed with exit code {proc.returncode}: {stderr_msg}"
        )
    output = proc.stdout.strip().lower()
    if output == "true":
        return True
    if output == "false":
        return False
    raise RuntimeError(f"unexpected git rev-parse output: {proc.stdout.strip()!r}")


def git_is_dirty(root: Path) -> bool:
    """Return True if git working tree has uncommitted or untracked changes."""
    if not is_git_repo(root):
        return False
    try:
        proc = _run_git_readonly(
            root,
            ["status", "--porcelain", "--untracked-files=all"],
        )
    except OSError as exc:
        detail = exc.strerror or type(exc).__name__
        raise RuntimeError(f"failed to run git status: {detail}") from exc
    if proc.returncode != 0:
        stderr_msg = proc.stderr.strip()
        raise RuntimeError(
            f"git status failed with exit code {proc.returncode}: {stderr_msg}"
        )
    return bool(proc.stdout.strip())


def list_git_tracked_files(root: Path) -> List[str]:
    """Return sorted posix relative paths from `git ls-files` without .gitignore filtering."""
    if not is_git_repo(root):
        return []
    try:
        proc = _run_git_readonly(root, ["ls-files", "-z"], binary=True)
    except OSError as exc:
        detail = exc.strerror or type(exc).__name__
        raise RuntimeError(f"failed to run git ls-files: {detail}") from exc
    if proc.returncode != 0:
        stderr_msg = proc.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(
            f"git ls-files failed with exit code {proc.returncode}: {stderr_msg}"
        )
    raw_entries = proc.stdout.split(b"\x00")
    paths: List[str] = []
    for entry in raw_entries:
        if not entry:
            continue
        decoded = entry.decode("utf-8", errors="surrogateescape")
        paths.append(decoded)
    return sorted(set(paths))


@dataclass(frozen=True)
class _GitignoreRule:
    pattern: str
    dir_only: bool
    has_slash: bool


def _parse_gitignore(gitignore_path: Path) -> List[_GitignoreRule]:
    try:
        if gitignore_path.is_dir():
            return []
        content = gitignore_path.read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return []
    rules: List[_GitignoreRule] = []
    for raw_line in content.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or line.startswith("!"):
            continue
        dir_only = line.endswith("/")
        pattern = line.rstrip("/").lstrip("/")
        if not pattern:
            continue
        rules.append(
            _GitignoreRule(
                pattern=pattern,
                dir_only=dir_only,
                has_slash="/" in pattern,
            )
        )
    return rules


def _matches_gitignore(
    rel_posix: str,
    name: str,
    is_dir: bool,
    rules: Sequence[_GitignoreRule],
) -> bool:
    for rule in rules:
        if rule.dir_only and not is_dir:
            continue
        if rule.has_slash:
            if rel_posix == rule.pattern or fnmatch.fnmatch(rel_posix, rule.pattern):
                return True
        else:
            if fnmatch.fnmatch(name, rule.pattern) or fnmatch.fnmatch(rel_posix, rule.pattern):
                return True
    return False


def _to_rel_posix(base: Path, target: Path) -> str:
    return target.relative_to(base).as_posix()


def _raise_walk_error(exc: OSError) -> None:
    raise exc


def iter_worktree_unignored_files(
    root: Path,
    scan_exclude_dirs: Optional[Sequence[str]] = None,
) -> List[str]:
    """Walk root excluding scan_exclude_dirs and .gitignore matches, returning sorted posix paths."""
    if not root.is_dir():
        return []
    excludes = (
        set(scan_exclude_dirs)
        if scan_exclude_dirs is not None
        else set(DEFAULT_SCAN_EXCLUDE_DIRS)
    )
    rules = _parse_gitignore(root / ".gitignore")
    results: List[str] = []

    for dirpath, dirnames, filenames in os.walk(
        root, topdown=True, followlinks=False, onerror=_raise_walk_error
    ):
        current = Path(dirpath)
        kept_dirs: List[str] = []
        for dname in sorted(dirnames):
            if dname in excludes:
                continue
            rel_dir = _to_rel_posix(root, current / dname)
            if _matches_gitignore(rel_dir, dname, is_dir=True, rules=rules):
                continue
            kept_dirs.append(dname)
        dirnames[:] = kept_dirs

        for fname in sorted(filenames):
            if fname in excludes:
                continue
            rel_file = _to_rel_posix(root, current / fname)
            if _matches_gitignore(rel_file, fname, is_dir=False, rules=rules):
                continue
            results.append(rel_file)

    return sorted(results)


def iter_artifact_remnants(root: Path) -> List[str]:
    """Walk root skipping only .git/.private/.remember/.scratch to detect __pycache__, *.pyc, .DS_Store."""
    if not root.is_dir():
        return []
    remnants: List[str] = []

    for dirpath, dirnames, filenames in os.walk(
        root, topdown=True, followlinks=False, onerror=_raise_walk_error
    ):
        current = Path(dirpath)
        kept_dirs: List[str] = []
        for dname in sorted(dirnames):
            if dname in ARTIFACT_SKIP_DIRS:
                continue
            if dname == "__pycache__":
                remnants.append(_to_rel_posix(root, current / dname))
                continue
            kept_dirs.append(dname)
        dirnames[:] = kept_dirs

        for fname in sorted(filenames):
            if fname in ARTIFACT_SKIP_DIRS:
                continue
            if fname == ".DS_Store" or fnmatch.fnmatch(fname, "*.pyc"):
                remnants.append(_to_rel_posix(root, current / fname))

    return sorted(remnants)


def _safe_rel_posix(path: Path, root: Optional[Path]) -> str:
    resolved_path = path.resolve()
    candidates: List[Path] = []
    if root is not None:
        candidates.append(root.resolve())
    else:
        candidates.append(Path.cwd().resolve())
        candidates.append(_REPO_ROOT)

    for base in candidates:
        try:
            rel = resolved_path.relative_to(base).as_posix()
            if rel and rel != ".":
                return rel
        except ValueError:
            continue

    return path.name or "."


def _reject_nonfinite_json_constant(token: str) -> Any:
    raise ValueError(f"non-standard JSON constant is not allowed: {token}")


def load_json(
    path: Path,
    check_code: str,
    root: Optional[Path] = None,
) -> Tuple[Optional[Any], List[Finding]]:
    """Load a strict UTF-8 JSON file (rejecting NaN/Infinity), turning errors into Finding objects."""
    rel_path = _safe_rel_posix(path, root)

    try:
        raw_text = path.read_text(encoding="utf-8")
        data = json.loads(raw_text, parse_constant=_reject_nonfinite_json_constant)
    except (FileNotFoundError, IsADirectoryError):
        return None, [
            Finding(
                code=check_code,
                path=rel_path,
                message=f"missing JSON file: {rel_path}",
            )
        ]
    except json.JSONDecodeError as exc:
        return None, [
            Finding(
                code=check_code,
                path=rel_path,
                message=f"invalid JSON: {exc.msg}",
                line=exc.lineno,
            )
        ]
    except UnicodeDecodeError as exc:
        return None, [
            Finding(
                code=check_code,
                path=rel_path,
                message=f"failed to read JSON ({rel_path}): {exc.reason}",
            )
        ]
    except ValueError as exc:
        return None, [
            Finding(
                code=check_code,
                path=rel_path,
                message=f"invalid JSON: {exc}",
            )
        ]
    except OSError as exc:
        detail = exc.strerror or type(exc).__name__
        return None, [
            Finding(
                code=check_code,
                path=rel_path,
                message=f"failed to read JSON ({rel_path}): {detail}",
            )
        ]

    return data, []
