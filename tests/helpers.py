from __future__ import annotations

# Shared test helpers for architecture verification tests.

import shutil
import stat as stat_mod
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Dict, Optional, Sequence, Set, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
SCRATCH_ROOT = REPO_ROOT / ".scratch"
DEFAULT_COPY_EXCLUDES: Set[str] = {
    ".git",
    ".scratch",
    ".private",
    ".remember",
    "__pycache__",
}
_CREATED_SCRATCH_PARENTS: Dict[Path, Tuple[int, int]] = {}
_ACTIVE_SCRATCH_DIRS: Dict[Path, Tuple[int, int]] = {}
_CLEANED_SCRATCH_DIRS: Set[Path] = set()

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))


def make_scratch_dir(prefix: str = "mcts-test-") -> Path:
    """Create and register a temporary directory (with inode identity) inside ./.scratch/."""
    if SCRATCH_ROOT.is_symlink():
        raise AssertionError(f"Refusing to use symlink scratch root: {SCRATCH_ROOT}")
    scratch_resolved = SCRATCH_ROOT.resolve()
    created_scratch_parent = not SCRATCH_ROOT.exists()
    SCRATCH_ROOT.mkdir(parents=True, exist_ok=True)
    if created_scratch_parent:
        parent_st = SCRATCH_ROOT.stat()
        _CREATED_SCRATCH_PARENTS[scratch_resolved] = (parent_st.st_dev, parent_st.st_ino)
    created = Path(tempfile.mkdtemp(prefix=prefix, dir=str(SCRATCH_ROOT)))
    if created.is_symlink():
        raise AssertionError(f"Refusing symlink scratch dir from mkdtemp: {created}")
    created_st = created.stat()
    created_resolved = created.resolve()
    _CLEANED_SCRATCH_DIRS.discard(created_resolved)
    _ACTIVE_SCRATCH_DIRS[created_resolved] = (created_st.st_dev, created_st.st_ino)
    return created


def cleanup_scratch_dir(path: Path) -> None:
    """Remove a scratch test directory only if inside ./.scratch/ and matching original inode."""
    if SCRATCH_ROOT.is_symlink():
        raise AssertionError(f"Refusing to clean under symlink scratch root: {SCRATCH_ROOT}")
    if path.is_symlink():
        raise AssertionError(f"Refusing to delete symlink scratch path: {path}")
    scratch_resolved = SCRATCH_ROOT.resolve()
    target_resolved = path.resolve()
    if target_resolved == scratch_resolved or scratch_resolved not in target_resolved.parents:
        raise AssertionError(
            f"Refusing to delete path outside scratch root: {target_resolved}"
        )
    rel_parts = target_resolved.relative_to(scratch_resolved).parts
    probe = scratch_resolved
    for part in rel_parts:
        probe = probe / part
        if probe.is_symlink():
            raise AssertionError(f"Refusing to traverse symlink inside scratch root: {probe}")
    if target_resolved not in _ACTIVE_SCRATCH_DIRS:
        if target_resolved in _CLEANED_SCRATCH_DIRS and not path.exists() and not target_resolved.exists():
            return
        raise AssertionError(
            f"Refusing to delete unowned scratch directory: {target_resolved}"
        )
    expected_ident = _ACTIVE_SCRATCH_DIRS[target_resolved]
    if path.exists():
        current_st = path.stat()
        if not stat_mod.S_ISDIR(current_st.st_mode):
            raise AssertionError(f"Refusing to delete non-directory scratch target: {path}")
        if (current_st.st_dev, current_st.st_ino) != expected_ident:
            raise AssertionError(
                f"Refusing to delete replaced scratch directory (inode mismatch): {target_resolved}"
            )
        shutil.rmtree(target_resolved)
    del _ACTIVE_SCRATCH_DIRS[target_resolved]
    _CLEANED_SCRATCH_DIRS.add(target_resolved)
    if (
        scratch_resolved in _CREATED_SCRATCH_PARENTS
        and SCRATCH_ROOT.exists()
        and not SCRATCH_ROOT.is_symlink()
    ):
        parent_st = SCRATCH_ROOT.stat()
        if (
            (parent_st.st_dev, parent_st.st_ino) == _CREATED_SCRATCH_PARENTS[scratch_resolved]
            and not any(SCRATCH_ROOT.iterdir())
        ):
            SCRATCH_ROOT.rmdir()
            del _CREATED_SCRATCH_PARENTS[scratch_resolved]


def copy_repo_to_scratch(
    src_root: Optional[Path] = None,
    exclude_dirs: Optional[Sequence[str]] = None,
) -> Path:
    """Copy a repo tree into a fresh ./.scratch/ directory, cleaning up if copytree fails."""
    source = (src_root or REPO_ROOT).resolve()
    excludes = set(exclude_dirs) if exclude_dirs is not None else set(DEFAULT_COPY_EXCLUDES)
    scratch_dir = make_scratch_dir(prefix="repo-")

    def _ignore(_dir: str, names: Sequence[str]) -> Set[str]:
        base = Path(_dir)
        return {
            name
            for name in names
            if name in excludes or (base / name).is_symlink()
        }

    try:
        shutil.copytree(source, scratch_dir, ignore=_ignore, dirs_exist_ok=True, symlinks=True)
    except BaseException:
        cleanup_scratch_dir(scratch_dir)
        raise
    return scratch_dir


def _clean_git_env() -> dict:
    import os
    cleaned = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith("GIT_") and k != "EMAIL"
    }
    cleaned["GIT_CONFIG_NOSYSTEM"] = "1"
    cleaned["GIT_CONFIG_GLOBAL"] = os.devnull
    cleaned["GIT_AUTHOR_NAME"] = "test"
    cleaned["GIT_AUTHOR_EMAIL"] = "test@example.com"
    cleaned["GIT_COMMITTER_NAME"] = "test"
    cleaned["GIT_COMMITTER_EMAIL"] = "test@example.com"
    return cleaned


def init_temp_git_repo(repo_dir: Path, initial_commit: bool = True) -> Path:
    """Initialize a temporary git repository with generic test author metadata."""
    env = _clean_git_env()
    subprocess.run(
        ["git", "init"],
        cwd=str(repo_dir),
        env=env,
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    subprocess.run(
        ["git", "config", "user.name", "test"],
        cwd=str(repo_dir),
        env=env,
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    subprocess.run(
        ["git", "config", "user.email", "test@example.com"],
        cwd=str(repo_dir),
        env=env,
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    if initial_commit:
        subprocess.run(
            ["git", "add", "-A"],
            cwd=str(repo_dir),
            env=env,
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        subprocess.run(
            ["git", "commit", "--allow-empty", "-m", "init"],
            cwd=str(repo_dir),
            env=env,
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
    return repo_dir
