from __future__ import annotations

import errno
import json
import os
import re
import stat
import subprocess
import sys
import uuid
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional, Tuple, Union

from mcts_engine.errors import (
    ContractViolation,
    ForcedPublicMode,
    PrivateDirUnavailable,
    UnsafePrivatePath,
)

PRIVATE_DIR_ENV = "KEV_HARNESS_PRIVATE_DIR"
DEFAULT_PRIVATE_DIR_NAME = ".private"
SAFE_TREE_ID_RE = re.compile(r"\A[A-Za-z0-9][A-Za-z0-9_-]{0,127}\Z")

_SYMLINK_ERRNOS = frozenset(
    code
    for code in (
        errno.ELOOP,
        errno.ENOTDIR,
        getattr(errno, "EMLINK", -1),
    )
    if code >= 0
)


def validate_tree_id(tree_id: str) -> str:
    """Validate that tree_id contains only safe identifier characters."""
    if not isinstance(tree_id, str):
        raise UnsafePrivatePath("tree_id must be a string")
    if not tree_id or tree_id != tree_id.strip():
        raise UnsafePrivatePath(
            "tree_id must be a non-empty string without surrounding whitespace"
        )
    if (
        tree_id.startswith((".", "~"))
        or "/" in tree_id
        or "\\" in tree_id
        or ".." in tree_id
        or "\x00" in tree_id
    ):
        raise UnsafePrivatePath(f"unsafe path characters in tree_id: {tree_id!r}")
    if SAFE_TREE_ID_RE.fullmatch(tree_id) is None:
        raise UnsafePrivatePath(f"tree_id violates safe character policy: {tree_id!r}")
    return tree_id


def validate_relative_private_path(rel_path: Union[str, Path]) -> Path:
    """Validate a relative file path inside a private overlay root."""
    if not isinstance(rel_path, (str, Path)):
        raise UnsafePrivatePath("relative private path must be a str or Path")
    if isinstance(rel_path, Path):
        if rel_path.is_absolute() or not rel_path.parts:
            raise UnsafePrivatePath(
                f"private file path must be a non-empty relative path: {rel_path!r}"
            )
        raw = rel_path.as_posix()
    else:
        raw = rel_path

    if not raw or not raw.strip() or raw != raw.strip():
        raise UnsafePrivatePath(
            f"relative private path must not be empty or whitespace-padded: {rel_path!r}"
        )
    if "\x00" in raw or "\n" in raw or "\r" in raw:
        raise UnsafePrivatePath("control characters are forbidden in private path")
    if raw.startswith(("~", "/", "\\")) or os.path.isabs(raw) or ":" in raw:
        raise UnsafePrivatePath(
            f"private file path must be strictly relative: {rel_path!r}"
        )

    normalized = raw.replace("\\", "/")
    segments = normalized.split("/")
    for seg in segments:
        if (
            not seg
            or not seg.strip()
            or seg in (".", "..")
            or seg.startswith((".", "~"))
        ):
            raise UnsafePrivatePath(
                f"unsafe or hidden segment {seg!r} in private path: {rel_path!r}"
            )

    clean_path = Path(*segments)
    if clean_path.is_absolute() or not clean_path.parts:
        raise UnsafePrivatePath(f"invalid relative private path: {rel_path!r}")
    return clean_path


def _validate_env_args(
    env: Optional[Mapping[str, str]],
    env_var: str,
) -> Mapping[str, str]:
    if not isinstance(env_var, str) or not env_var.strip():
        raise UnsafePrivatePath("env_var must be a non-empty string")
    if env is not None and not isinstance(env, Mapping):
        raise ContractViolation("env must be a mapping when provided")
    return os.environ if env is None else env


def _resolve_repo_root(repo_root: Union[str, Path]) -> Path:
    if not isinstance(repo_root, (str, Path)):
        raise PrivateDirUnavailable("repo_root must be a str or Path")
    if isinstance(repo_root, str) and not repo_root.strip():
        raise PrivateDirUnavailable("repo_root must not be empty")
    try:
        expanded = Path(repo_root).expanduser()
        resolved = expanded.resolve(strict=True)
    except (OSError, RuntimeError) as exc:
        raise PrivateDirUnavailable(f"repo_root is unavailable: {exc}") from exc
    if not resolved.is_dir():
        raise PrivateDirUnavailable("repo_root is not a directory")
    return resolved


def _anchor_leaf_path(candidate: Path) -> Path:
    """Resolve parent directory prefix while preserving leaf symlink identity."""
    leaf_name = candidate.name
    if leaf_name in ("", ".", ".."):
        return candidate
    parent = candidate.parent
    try:
        resolved_parent = parent.resolve(strict=False)
    except (OSError, RuntimeError) as exc:
        raise UnsafePrivatePath(f"unable to resolve parent directory: {exc}") from exc
    return resolved_parent / leaf_name


def is_forced_public_mode(
    env: Optional[Mapping[str, str]] = None,
    *,
    env_var: str = PRIVATE_DIR_ENV,
) -> bool:
    """Return True when env_var is explicitly set to empty or whitespace-only."""
    source_env = _validate_env_args(env, env_var)
    if env_var not in source_env:
        return False
    raw_val = source_env.get(env_var)
    if raw_val is None:
        return False
    if not isinstance(raw_val, str):
        raise UnsafePrivatePath(f"{env_var} must be a string")
    return raw_val.strip() == ""


def resolve_private_dir(
    repo_root: Union[str, Path],
    *,
    env: Optional[Mapping[str, str]] = None,
    env_var: str = PRIVATE_DIR_ENV,
    strict: bool = False,
) -> Optional[Path]:
    """Resolve the active private directory under C10 tri-state and boundary rules."""
    source_env = _validate_env_args(env, env_var)
    repo_resolved = _resolve_repo_root(repo_root)
    canonical_in_repo = repo_resolved / DEFAULT_PRIVATE_DIR_NAME

    raw_env = source_env.get(env_var) if env_var in source_env else None
    if raw_env is not None:
        if not isinstance(raw_env, str) or "\x00" in raw_env:
            raise UnsafePrivatePath(f"{env_var} must be a valid string without NUL")
        stripped = raw_env.strip()
        if stripped == "":
            if strict:
                raise ForcedPublicMode(
                    f"{env_var} is empty or whitespace; forced public mode active"
                )
            return None

        expanded = Path(stripped).expanduser()
        if str(expanded).startswith("~"):
            raise UnsafePrivatePath(f"unexpanded home prefix in {env_var}")

        if expanded.is_absolute():
            raw_candidate = expanded
        else:
            probe = repo_resolved
            for part in expanded.parts:
                if part == ".":
                    continue
                if part == "..":
                    probe = probe.parent
                    continue
                probe = probe / part
                if probe.is_symlink():
                    raise UnsafePrivatePath(
                        "symlink traversal is forbidden in private directory path"
                    )
            raw_candidate = repo_resolved / expanded

        anchor_candidate = _anchor_leaf_path(raw_candidate)
        norm_anchor = _anchor_leaf_path(Path(os.path.normpath(str(raw_candidate))))
        try:
            resolved = raw_candidate.resolve(strict=False)
        except (OSError, RuntimeError) as exc:
            raise UnsafePrivatePath(
                f"unable to resolve configured private directory: {exc}"
            ) from exc

        if resolved == repo_resolved:
            raise UnsafePrivatePath(
                "private directory must not point to repository root"
            )
        if repo_resolved in resolved.parents and resolved != canonical_in_repo:
            raise UnsafePrivatePath(
                "private directory inside repository must be strictly .private"
            )
        if (
            raw_candidate.is_symlink()
            or anchor_candidate.is_symlink()
            or norm_anchor.is_symlink()
        ):
            raise UnsafePrivatePath("private directory root must not be a symlink")

        try:
            st = os.lstat(str(anchor_candidate))
        except FileNotFoundError as exc:
            if strict:
                raise PrivateDirUnavailable(
                    f"configured private directory does not exist: {anchor_candidate.name}"
                ) from exc
            return None
        except OSError as exc:
            if exc.errno in _SYMLINK_ERRNOS:
                raise UnsafePrivatePath(
                    "symlink loop detected on configured private directory"
                ) from exc
            if strict:
                raise PrivateDirUnavailable(
                    f"configured private directory is unavailable: {exc}"
                ) from exc
            return None

        if stat.S_ISLNK(st.st_mode):
            raise UnsafePrivatePath("private directory root must not be a symlink")
        if not stat.S_ISDIR(st.st_mode):
            if strict:
                raise PrivateDirUnavailable(
                    "configured private path exists but is not a directory"
                )
            return None

        final_resolved = anchor_candidate.resolve(strict=True)
        if final_resolved == repo_resolved or (
            repo_resolved in final_resolved.parents
            and final_resolved != canonical_in_repo
        ):
            raise UnsafePrivatePath(
                "resolved private directory violates repository public boundary"
            )
        return final_resolved

    default_dir = canonical_in_repo
    if default_dir.is_symlink():
        raise UnsafePrivatePath("default .private directory must not be a symlink")
    try:
        st = os.lstat(str(default_dir))
    except FileNotFoundError as exc:
        if strict:
            raise PrivateDirUnavailable(
                "default .private directory does not exist"
            ) from exc
        return None
    except OSError as exc:
        if exc.errno in _SYMLINK_ERRNOS:
            raise UnsafePrivatePath(
                "symlink loop detected on default .private directory"
            ) from exc
        if strict:
            raise PrivateDirUnavailable(
                f"default .private directory is unavailable: {exc}"
            ) from exc
        return None

    if stat.S_ISLNK(st.st_mode):
        raise UnsafePrivatePath("default .private directory must not be a symlink")
    if not stat.S_ISDIR(st.st_mode):
        if strict:
            raise PrivateDirUnavailable(
                "default .private path exists but is not a directory"
            )
        return None

    default_resolved = default_dir.resolve(strict=True)
    if default_resolved != canonical_in_repo:
        raise UnsafePrivatePath(
            "default .private directory resolved outside canonical repository path"
        )
    return default_resolved


def require_private_dir(
    repo_root: Union[str, Path],
    *,
    env: Optional[Mapping[str, str]] = None,
    env_var: str = PRIVATE_DIR_ENV,
) -> Path:
    """Resolve and require an available private directory or fail closed."""
    resolved = resolve_private_dir(
        repo_root,
        env=env,
        env_var=env_var,
        strict=True,
    )
    if resolved is None:
        raise PrivateDirUnavailable("private directory is unavailable")
    return resolved


def is_private_mode(
    repo_root: Union[str, Path],
    *,
    env: Optional[Mapping[str, str]] = None,
    env_var: str = PRIVATE_DIR_ENV,
    strict: bool = False,
) -> bool:
    """Return True when a valid private overlay directory is resolved."""
    return (
        resolve_private_dir(
            repo_root,
            env=env,
            env_var=env_var,
            strict=strict,
        )
        is not None
    )


def _validate_private_root_dir(private_root: Union[str, Path]) -> Tuple[Path, os.stat_result]:
    if not isinstance(private_root, (str, Path)) or (
        isinstance(private_root, str) and not private_root.strip()
    ):
        raise PrivateDirUnavailable("private_root must be a non-empty str or Path")
    anchor_root = _anchor_leaf_path(Path(private_root).expanduser())
    if anchor_root.is_symlink():
        raise UnsafePrivatePath("private_root must not be a symlink")
    try:
        root_lstat = os.lstat(str(anchor_root))
    except FileNotFoundError as exc:
        raise PrivateDirUnavailable("private_root does not exist") from exc
    except OSError as exc:
        if exc.errno in _SYMLINK_ERRNOS:
            raise UnsafePrivatePath("symlink detected at private_root") from exc
        raise PrivateDirUnavailable(f"private_root is unavailable: {exc}") from exc
    if stat.S_ISLNK(root_lstat.st_mode):
        raise UnsafePrivatePath("private_root must not be a symlink")
    if not stat.S_ISDIR(root_lstat.st_mode):
        raise UnsafePrivatePath("private_root is not a directory")
    return anchor_root, root_lstat


def resolve_private_file_path(
    private_root: Union[str, Path],
    rel_path: Union[str, Path],
) -> Path:
    """Resolve and validate a relative file target strictly inside private_root."""
    anchor_root, _ = _validate_private_root_dir(private_root)
    private_resolved = anchor_root.resolve(strict=True)
    clean_rel = validate_relative_private_path(rel_path)

    probe = private_resolved
    last_idx = len(clean_rel.parts) - 1
    for idx, part in enumerate(clean_rel.parts):
        probe = probe / part
        if probe.is_symlink():
            raise UnsafePrivatePath(
                f"symlink segment {part!r} is forbidden inside private directory"
            )
        if idx < last_idx:
            if probe.exists() and not probe.is_dir():
                raise UnsafePrivatePath(
                    f"intermediate private path segment {part!r} is not a directory"
                )
        else:
            if probe.exists() and probe.is_dir():
                raise UnsafePrivatePath(
                    f"target private file path {part!r} is an existing directory"
                )

    candidate_resolved = (private_resolved / clean_rel).resolve(strict=False)
    if (
        candidate_resolved == private_resolved
        or private_resolved not in candidate_resolved.parents
    ):
        raise UnsafePrivatePath("resolved file path escapes private directory root")
    return candidate_resolved


def _supports_anchored_dir_fd() -> bool:
    return (
        os.open in os.supports_dir_fd
        and os.stat in os.supports_dir_fd
        and os.mkdir in os.supports_dir_fd
        and os.unlink in os.supports_dir_fd
        and os.link in os.supports_dir_fd
        and hasattr(os, "O_NOFOLLOW")
    )


def _write_all_bytes(fd: int, data: bytes) -> None:
    view = memoryview(data)
    total = len(data)
    written = 0
    while written < total:
        chunk = os.write(fd, view[written:])
        if chunk <= 0:
            raise OSError(errno.EIO, "short write to temporary trajectory file")
        written += chunk


def _atomic_write_with_dir_fd(
    caller_root: Path,
    anchor_root: Path,
    expected_lstat: os.stat_result,
    clean_rel: Path,
    encoded: bytes,
    before_replace_hook: Optional[Callable[[Path], None]],
    before_commit_hook: Optional[Callable[[Path], None]] = None,
    before_write_hook: Optional[Callable[[Path], None]] = None,
) -> Path:
    open_dir_flags = (
        os.O_RDONLY
        | getattr(os, "O_DIRECTORY", 0)
        | getattr(os, "O_NOFOLLOW", 0)
    )
    try:
        root_fd = os.open(str(anchor_root), open_dir_flags)
    except OSError as exc:
        raise UnsafePrivatePath(
            f"private directory failed O_NOFOLLOW verification: {exc}"
        ) from exc

    opened_fds: List[int] = [root_fd]
    seg_identities: List[Tuple[int, str, int, int]] = []
    target_dir_fd = root_fd
    tmp_fd = -1
    tmp_created = False
    tmp_ident: Optional[Tuple[int, int]] = None
    leaf_name = clean_rel.name
    tmp_name = f".tmp-{leaf_name}-{os.getpid()}-{uuid.uuid4().hex}"

    try:
        root_fstat = os.fstat(root_fd)
        if not stat.S_ISDIR(root_fstat.st_mode) or (
            root_fstat.st_dev,
            root_fstat.st_ino,
        ) != (expected_lstat.st_dev, expected_lstat.st_ino):
            raise UnsafePrivatePath(
                "private directory inode or type changed during open"
            )

        cur_fd = root_fd
        for part in clean_rel.parts[:-1]:
            try:
                sub_st = os.stat(part, dir_fd=cur_fd, follow_symlinks=False)
            except FileNotFoundError:
                try:
                    os.mkdir(part, 0o700, dir_fd=cur_fd)
                except FileExistsError:
                    pass
            else:
                if stat.S_ISLNK(sub_st.st_mode) or not stat.S_ISDIR(sub_st.st_mode):
                    raise UnsafePrivatePath(
                        f"intermediate segment {part!r} is a symlink or non-directory"
                    )

            try:
                next_fd = os.open(part, open_dir_flags, dir_fd=cur_fd)
            except OSError as exc:
                raise UnsafePrivatePath(
                    f"unable to open private subdirectory {part!r} safely: {exc}"
                ) from exc
            opened_fds.append(next_fd)

            next_fstat = os.fstat(next_fd)
            if not stat.S_ISDIR(next_fstat.st_mode):
                raise UnsafePrivatePath(
                    f"opened private subdirectory {part!r} is not a directory"
                )
            seg_identities.append(
                (cur_fd, part, next_fstat.st_dev, next_fstat.st_ino)
            )
            cur_fd = next_fd

        target_dir_fd = cur_fd
        try:
            os.stat(leaf_name, dir_fd=target_dir_fd, follow_symlinks=False)
        except FileNotFoundError:
            pass
        except OSError as exc:
            raise UnsafePrivatePath(
                f"unable to inspect target private file {leaf_name!r}: {exc}"
            ) from exc
        else:
            raise UnsafePrivatePath(
                f"target private file {leaf_name!r} already exists; refusing to overwrite existing data"
            )

        if before_write_hook is not None:
            before_write_hook(caller_root)

        tmp_flags = (
            os.O_WRONLY
            | os.O_CREAT
            | os.O_EXCL
            | getattr(os, "O_NOFOLLOW", 0)
        )
        tmp_fd = os.open(tmp_name, tmp_flags, 0o600, dir_fd=target_dir_fd)
        tmp_created = True
        tmp_fstat = os.fstat(tmp_fd)
        if not stat.S_ISREG(tmp_fstat.st_mode):
            raise UnsafePrivatePath(
                f"temporary private file {tmp_name!r} is not a regular file"
            )
        tmp_ident = (tmp_fstat.st_dev, tmp_fstat.st_ino)
        _write_all_bytes(tmp_fd, encoded)
        os.fsync(tmp_fd)
        os.close(tmp_fd)
        tmp_fd = -1

        if before_replace_hook is not None:
            before_replace_hook(caller_root)

        try:
            post_root_lstat = os.lstat(str(anchor_root))
        except OSError as exc:
            raise UnsafePrivatePath(
                f"private root became unavailable before atomic commit: {exc}"
            ) from exc

        if (
            stat.S_ISLNK(post_root_lstat.st_mode)
            or not stat.S_ISDIR(post_root_lstat.st_mode)
            or (post_root_lstat.st_dev, post_root_lstat.st_ino)
            != (root_fstat.st_dev, root_fstat.st_ino)
        ):
            raise UnsafePrivatePath(
                "private root was swapped or replaced by symlink before commit"
            )

        for parent_fd, seg_name, exp_dev, exp_ino in seg_identities:
            try:
                post_seg = os.stat(
                    seg_name,
                    dir_fd=parent_fd,
                    follow_symlinks=False,
                )
            except OSError as exc:
                raise UnsafePrivatePath(
                    f"private subdirectory {seg_name!r} vanished before commit: {exc}"
                ) from exc
            if (
                stat.S_ISLNK(post_seg.st_mode)
                or not stat.S_ISDIR(post_seg.st_mode)
                or (post_seg.st_dev, post_seg.st_ino) != (exp_dev, exp_ino)
            ):
                raise UnsafePrivatePath(
                    f"private subdirectory {seg_name!r} changed before commit"
                )

        try:
            post_tmp = os.stat(
                tmp_name,
                dir_fd=target_dir_fd,
                follow_symlinks=False,
            )
        except OSError as exc:
            raise UnsafePrivatePath(
                f"temporary private file {tmp_name!r} vanished before commit: {exc}"
            ) from exc

        if (
            stat.S_ISLNK(post_tmp.st_mode)
            or not stat.S_ISREG(post_tmp.st_mode)
            or (post_tmp.st_dev, post_tmp.st_ino) != tmp_ident
        ):
            raise UnsafePrivatePath(
                f"temporary private file {tmp_name!r} changed before commit"
            )

        if before_commit_hook is not None:
            before_commit_hook(caller_root)

        try:
            if os.link in os.supports_follow_symlinks:
                os.link(
                    tmp_name,
                    leaf_name,
                    src_dir_fd=target_dir_fd,
                    dst_dir_fd=target_dir_fd,
                    follow_symlinks=False,
                )
            else:
                os.link(
                    tmp_name,
                    leaf_name,
                    src_dir_fd=target_dir_fd,
                    dst_dir_fd=target_dir_fd,
                )
        except OSError as exc:
            raise UnsafePrivatePath(
                f"atomic non-overwriting commit failed for target private file {leaf_name!r}: {exc}"
            ) from exc

        try:
            os.unlink(tmp_name, dir_fd=target_dir_fd)
            tmp_created = False
        except FileNotFoundError:
            tmp_created = False
        except OSError:
            pass

        try:
            os.fsync(target_dir_fd)
        except OSError:
            pass

        return anchor_root.resolve(strict=False) / clean_rel
    finally:
        if tmp_fd >= 0:
            try:
                os.close(tmp_fd)
            except OSError:
                pass
        if tmp_created:
            try:
                if tmp_ident is None:
                    os.unlink(tmp_name, dir_fd=target_dir_fd)
                else:
                    cleanup_tmp = os.stat(
                        tmp_name,
                        dir_fd=target_dir_fd,
                        follow_symlinks=False,
                    )
                    if (
                        not stat.S_ISLNK(cleanup_tmp.st_mode)
                        and stat.S_ISREG(cleanup_tmp.st_mode)
                        and (cleanup_tmp.st_dev, cleanup_tmp.st_ino) == tmp_ident
                    ):
                        os.unlink(tmp_name, dir_fd=target_dir_fd)
            except OSError:
                pass
        for fd in reversed(opened_fds):
            try:
                os.close(fd)
            except OSError:
                pass


def _assert_bare_entry_name(name: str) -> str:
    if (
        not isinstance(name, str)
        or not name
        or name in (".", "..")
        or "/" in name
        or "\\" in name
        or ":" in name
        or "\x00" in name
        or os.sep in name
        or (os.altsep is not None and os.altsep in name)
    ):
        raise UnsafePrivatePath(
            f"non-bare entry name rejected in anchored fallback write: {name!r}"
        )
    return name


def _assert_safe_rel_segment(seg: str) -> str:
    _assert_bare_entry_name(seg)
    if seg != seg.strip() or seg.startswith((".", "~")):
        raise UnsafePrivatePath(
            f"unsafe relative segment rejected in anchored fallback write: {seg!r}"
        )
    return seg


def _read_exact_bytes(stream: Any, count: int) -> bytes:
    if count < 0:
        raise UnsafePrivatePath("negative payload length in fallback worker")
    chunks: List[bytes] = []
    remaining = count
    while remaining > 0:
        chunk = stream.read(remaining)
        if not chunk:
            raise UnsafePrivatePath(
                "unexpected EOF while reading fallback trajectory payload"
            )
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def _emit_worker_line(line: str) -> None:
    sys.stdout.buffer.write((line + "\n").encode("utf-8"))
    sys.stdout.buffer.flush()


def _sync_worker_hook(hook_token: str) -> None:
    _emit_worker_line(hook_token)
    ack = sys.stdin.buffer.readline()
    if ack.rstrip(b"\r\n") != b"CONT":
        raise UnsafePrivatePath(
            f"fallback worker aborted waiting for {hook_token}"
        )


def _fallback_dir_chain_intact(
    anchor_root_str: str,
    expected_dev: int,
    expected_ino: int,
    expected_realpath: str,
    seg_identities: List[Tuple[str, int, int]],
    expected_leaf_dir_ident: Tuple[int, int],
    expected_leaf_realpath: str,
) -> bool:
    try:
        post_lstat = os.lstat(anchor_root_str)
    except OSError:
        return False
    if (
        stat.S_ISLNK(post_lstat.st_mode)
        or not stat.S_ISDIR(post_lstat.st_mode)
        or (post_lstat.st_dev, post_lstat.st_ino)
        != (expected_dev, expected_ino)
        or os.path.realpath(anchor_root_str) != expected_realpath
    ):
        return False
    for seg_path_str, exp_dev, exp_ino in seg_identities:
        try:
            post_seg = os.lstat(seg_path_str)
        except OSError:
            return False
        if (
            stat.S_ISLNK(post_seg.st_mode)
            or not stat.S_ISDIR(post_seg.st_mode)
            or (post_seg.st_dev, post_seg.st_ino) != (exp_dev, exp_ino)
        ):
            return False
    try:
        dot_st = os.stat(".")
    except OSError:
        return False
    if (
        not stat.S_ISDIR(dot_st.st_mode)
        or (dot_st.st_dev, dot_st.st_ino) != expected_leaf_dir_ident
        or os.path.realpath(".") != expected_leaf_realpath
    ):
        return False
    return True


def _fallback_worker_execute(
    header: Mapping[str, Any],
    encoded: bytes,
) -> str:
    """Write and commit inside an isolated process anchored via kernel cwd vnode."""
    anchor_root_str = header.get("anchor_root")
    expected_dev = header.get("expected_dev")
    expected_ino = header.get("expected_ino")
    expected_realpath = header.get("expected_realpath")
    raw_parts = header.get("parts")
    has_before_write = bool(header.get("has_before_write", False))
    has_before_replace = bool(header.get("has_before_replace", False))
    has_before_commit = bool(header.get("has_before_commit", False))

    if (
        not isinstance(anchor_root_str, str)
        or not anchor_root_str
        or isinstance(expected_dev, bool)
        or not isinstance(expected_dev, int)
        or isinstance(expected_ino, bool)
        or not isinstance(expected_ino, int)
        or not isinstance(expected_realpath, str)
        or not expected_realpath
        or not isinstance(raw_parts, list)
        or len(raw_parts) == 0
    ):
        raise UnsafePrivatePath("invalid fallback worker header")

    parts = [_assert_safe_rel_segment(seg) for seg in raw_parts]
    leaf_name = _assert_safe_rel_segment(parts[-1])

    try:
        pre_lstat = os.lstat(anchor_root_str)
    except OSError as exc:
        raise UnsafePrivatePath(
            f"private root verification failed before chdir: {exc}"
        ) from exc

    if (
        stat.S_ISLNK(pre_lstat.st_mode)
        or not stat.S_ISDIR(pre_lstat.st_mode)
        or (pre_lstat.st_dev, pre_lstat.st_ino) != (expected_dev, expected_ino)
    ):
        raise UnsafePrivatePath("private root changed before anchoring cwd")

    try:
        os.chdir(anchor_root_str)
    except OSError as exc:
        raise UnsafePrivatePath(
            f"unable to anchor cwd to private root: {exc}"
        ) from exc

    try:
        dot_st = os.stat(".")
        post_lstat = os.lstat(anchor_root_str)
    except OSError as exc:
        raise UnsafePrivatePath(
            f"anchored private root verification failed: {exc}"
        ) from exc

    if (
        not stat.S_ISDIR(dot_st.st_mode)
        or (dot_st.st_dev, dot_st.st_ino) != (expected_dev, expected_ino)
        or stat.S_ISLNK(post_lstat.st_mode)
        or not stat.S_ISDIR(post_lstat.st_mode)
        or (post_lstat.st_dev, post_lstat.st_ino) != (expected_dev, expected_ino)
        or os.path.realpath(".") != expected_realpath
        or os.path.realpath(anchor_root_str) != expected_realpath
    ):
        raise UnsafePrivatePath(
            "private root swapped during cwd vnode anchoring"
        )

    seg_identities: List[Tuple[str, int, int]] = []
    walked: List[str] = []
    leaf_dir_ident: Tuple[int, int] = (dot_st.st_dev, dot_st.st_ino)

    for part in parts[:-1]:
        _assert_safe_rel_segment(part)
        try:
            sub_lstat = os.lstat(part)
        except FileNotFoundError:
            try:
                os.mkdir(part, 0o700)
            except FileExistsError:
                pass
            except OSError as exc:
                raise UnsafePrivatePath(
                    f"unable to create private subdirectory {part!r}: {exc}"
                ) from exc
            try:
                sub_lstat = os.lstat(part)
            except OSError as exc:
                raise UnsafePrivatePath(
                    f"unable to verify private subdirectory {part!r}: {exc}"
                ) from exc
        except OSError as exc:
            raise UnsafePrivatePath(
                f"unable to inspect private subdirectory {part!r}: {exc}"
            ) from exc

        if stat.S_ISLNK(sub_lstat.st_mode) or not stat.S_ISDIR(sub_lstat.st_mode):
            raise UnsafePrivatePath(
                f"intermediate segment {part!r} is a symlink or non-directory"
            )

        try:
            os.chdir(part)
            sub_dot = os.stat(".")
        except OSError as exc:
            raise UnsafePrivatePath(
                f"unable to anchor cwd to private subdirectory {part!r}: {exc}"
            ) from exc

        walked.append(part)
        expected_sub_realpath = os.path.join(expected_realpath, *walked)
        if (
            not stat.S_ISDIR(sub_dot.st_mode)
            or (sub_dot.st_dev, sub_dot.st_ino)
            != (sub_lstat.st_dev, sub_lstat.st_ino)
            or os.path.realpath(".") != expected_sub_realpath
        ):
            raise UnsafePrivatePath(
                f"private subdirectory {part!r} swapped during cwd anchoring"
            )

        seg_anchor_str = os.path.join(anchor_root_str, *walked)
        seg_identities.append((seg_anchor_str, sub_dot.st_dev, sub_dot.st_ino))
        leaf_dir_ident = (sub_dot.st_dev, sub_dot.st_ino)

    expected_leaf_realpath = os.path.join(expected_realpath, *walked)
    if not _fallback_dir_chain_intact(
        anchor_root_str,
        expected_dev,
        expected_ino,
        expected_realpath,
        seg_identities,
        leaf_dir_ident,
        expected_leaf_realpath,
    ):
        raise UnsafePrivatePath(
            "private directory chain changed during cwd anchoring"
        )

    if os.path.lexists(leaf_name):
        raise UnsafePrivatePath(
            f"target private file {leaf_name!r} already exists; refusing to overwrite existing data"
        )

    tmp_name = _assert_bare_entry_name(
        f".tmp-{leaf_name}-{os.getpid()}-{uuid.uuid4().hex}"
    )
    tmp_created = False
    tmp_ident: Optional[Tuple[int, int]] = None
    open_excl_flags = (
        os.O_WRONLY
        | os.O_CREAT
        | os.O_EXCL
        | getattr(os, "O_NOFOLLOW", 0)
    )

    try:
        if has_before_write:
            _sync_worker_hook("HOOK:BEFORE_WRITE")

        try:
            fd = os.open(tmp_name, open_excl_flags, 0o600)
        except OSError as exc:
            raise UnsafePrivatePath(
                f"unable to open anchored temporary private file {tmp_name!r}: {exc}"
            ) from exc
        tmp_created = True
        try:
            tmp_fstat = os.fstat(fd)
            if not stat.S_ISREG(tmp_fstat.st_mode):
                raise UnsafePrivatePath(
                    f"temporary private file {tmp_name!r} is not a regular file"
                )
            tmp_ident = (tmp_fstat.st_dev, tmp_fstat.st_ino)
            _write_all_bytes(fd, encoded)
            os.fsync(fd)
        finally:
            os.close(fd)

        if has_before_replace:
            _sync_worker_hook("HOOK:BEFORE_REPLACE")

        if not _fallback_dir_chain_intact(
            anchor_root_str,
            expected_dev,
            expected_ino,
            expected_realpath,
            seg_identities,
            leaf_dir_ident,
            expected_leaf_realpath,
        ):
            raise UnsafePrivatePath(
                "private root or intermediate directory swapped before commit"
            )

        try:
            post_tmp_lstat = os.lstat(tmp_name)
        except OSError as exc:
            raise UnsafePrivatePath(
                f"temporary private file {tmp_name!r} vanished before commit: {exc}"
            ) from exc

        if (
            stat.S_ISLNK(post_tmp_lstat.st_mode)
            or not stat.S_ISREG(post_tmp_lstat.st_mode)
            or (post_tmp_lstat.st_dev, post_tmp_lstat.st_ino) != tmp_ident
        ):
            raise UnsafePrivatePath(
                f"temporary private file {tmp_name!r} changed before commit"
            )

        if has_before_commit:
            _sync_worker_hook("HOOK:BEFORE_COMMIT")

        try:
            if os.link in os.supports_follow_symlinks:
                os.link(tmp_name, leaf_name, follow_symlinks=False)
            else:
                os.link(tmp_name, leaf_name)
        except OSError as exc:
            raise UnsafePrivatePath(
                f"atomic non-overwriting commit failed for target private file {leaf_name!r}: {exc}"
            ) from exc

        try:
            cleanup_tmp_st = os.lstat(tmp_name)
            if (
                not stat.S_ISLNK(cleanup_tmp_st.st_mode)
                and stat.S_ISREG(cleanup_tmp_st.st_mode)
                and (cleanup_tmp_st.st_dev, cleanup_tmp_st.st_ino) == tmp_ident
            ):
                os.unlink(tmp_name)
                tmp_created = False
        except FileNotFoundError:
            tmp_created = False
        except OSError:
            pass

        return os.path.join(expected_realpath, *parts)
    finally:
        if tmp_created:
            try:
                cur_dot = os.stat(".")
                if (
                    stat.S_ISDIR(cur_dot.st_mode)
                    and (cur_dot.st_dev, cur_dot.st_ino) == leaf_dir_ident
                ):
                    if tmp_ident is None:
                        os.unlink(tmp_name)
                    else:
                        tmp_st = os.lstat(tmp_name)
                        if (
                            not stat.S_ISLNK(tmp_st.st_mode)
                            and stat.S_ISREG(tmp_st.st_mode)
                            and (tmp_st.st_dev, tmp_st.st_ino) == tmp_ident
                        ):
                            os.unlink(tmp_name)
            except OSError:
                pass


def _fallback_worker_main() -> int:
    try:
        raw_header = sys.stdin.buffer.readline()
        if not raw_header:
            raise UnsafePrivatePath("missing fallback worker header")
        header_obj = json.loads(raw_header.decode("utf-8"))
        if not isinstance(header_obj, Mapping):
            raise UnsafePrivatePath("fallback worker header must be a JSON object")
        payload_len = header_obj.get("payload_len")
        if (
            isinstance(payload_len, bool)
            or not isinstance(payload_len, int)
            or payload_len < 0
        ):
            raise UnsafePrivatePath("invalid payload_len in fallback worker header")
        encoded = _read_exact_bytes(sys.stdin.buffer, payload_len)
        written_path = _fallback_worker_execute(header_obj, encoded)
    except Exception as exc:
        err_json = json.dumps({"message": str(exc)}, ensure_ascii=True)
        try:
            _emit_worker_line(f"ERR:{err_json}")
        except OSError:
            pass
        return 1

    ok_json = json.dumps({"path": written_path}, ensure_ascii=True)
    _emit_worker_line(f"OK:{ok_json}")
    return 0


def _atomic_write_fallback(
    caller_root: Path,
    anchor_root: Path,
    expected_lstat: os.stat_result,
    clean_rel: Path,
    encoded: bytes,
    before_replace_hook: Optional[Callable[[Path], None]],
    before_commit_hook: Optional[Callable[[Path], None]] = None,
    before_write_hook: Optional[Callable[[Path], None]] = None,
) -> Path:
    try:
        open_lstat = os.lstat(str(anchor_root))
    except OSError as exc:
        raise UnsafePrivatePath(f"private root verification failed: {exc}") from exc

    if (
        stat.S_ISLNK(open_lstat.st_mode)
        or not stat.S_ISDIR(open_lstat.st_mode)
        or (open_lstat.st_dev, open_lstat.st_ino)
        != (expected_lstat.st_dev, expected_lstat.st_ino)
    ):
        raise UnsafePrivatePath("private root changed before temporary write")

    expected_realpath = os.path.realpath(str(anchor_root))
    try:
        real_lstat = os.lstat(expected_realpath)
        recheck_lstat = os.lstat(str(anchor_root))
    except OSError as exc:
        raise UnsafePrivatePath(
            f"private root realpath verification failed: {exc}"
        ) from exc

    if (
        stat.S_ISLNK(real_lstat.st_mode)
        or not stat.S_ISDIR(real_lstat.st_mode)
        or (real_lstat.st_dev, real_lstat.st_ino)
        != (expected_lstat.st_dev, expected_lstat.st_ino)
        or stat.S_ISLNK(recheck_lstat.st_mode)
        or not stat.S_ISDIR(recheck_lstat.st_mode)
        or (recheck_lstat.st_dev, recheck_lstat.st_ino)
        != (expected_lstat.st_dev, expected_lstat.st_ino)
    ):
        raise UnsafePrivatePath("private root changed during realpath resolution")

    worker_script = str(Path(__file__).resolve())
    src_parent = str(Path(__file__).resolve().parents[1])
    child_env = dict(os.environ)
    child_env["PYTHONDONTWRITEBYTECODE"] = "1"
    existing_pypath = child_env.get("PYTHONPATH", "")
    if existing_pypath:
        child_env["PYTHONPATH"] = src_parent + os.pathsep + existing_pypath
    else:
        child_env["PYTHONPATH"] = src_parent

    header_payload = {
        "anchor_root": str(anchor_root),
        "expected_dev": int(expected_lstat.st_dev),
        "expected_ino": int(expected_lstat.st_ino),
        "expected_realpath": expected_realpath,
        "parts": list(clean_rel.parts),
        "payload_len": len(encoded),
        "has_before_write": before_write_hook is not None,
        "has_before_replace": before_replace_hook is not None,
        "has_before_commit": before_commit_hook is not None,
    }
    header_bytes = (
        json.dumps(header_payload, ensure_ascii=True, separators=(",", ":")) + "\n"
    ).encode("utf-8")

    try:
        proc = subprocess.Popen(
            [sys.executable, worker_script, "--fallback-worker"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=child_env,
        )
    except OSError as exc:
        raise UnsafePrivatePath(
            f"unable to start isolated fallback write worker: {exc}"
        ) from exc

    proc_stdin = proc.stdin
    proc_stdout = proc.stdout
    proc_stderr = proc.stderr
    if proc_stdin is None or proc_stdout is None or proc_stderr is None:
        proc.kill()
        proc.wait()
        raise UnsafePrivatePath("fallback worker pipes unavailable")

    hook_map: Dict[str, Optional[Callable[[Path], None]]] = {
        "HOOK:BEFORE_WRITE": before_write_hook,
        "HOOK:BEFORE_REPLACE": before_replace_hook,
        "HOOK:BEFORE_COMMIT": before_commit_hook,
    }
    result_path: Optional[Path] = None
    worker_error: Optional[str] = None
    stderr_text = ""

    try:
        try:
            proc_stdin.write(header_bytes)
            proc_stdin.write(encoded)
            proc_stdin.flush()
        except (BrokenPipeError, OSError):
            pass

        while True:
            raw_line = proc_stdout.readline()
            if not raw_line:
                break
            line = raw_line.decode("utf-8", errors="replace").rstrip("\r\n")
            if line in hook_map:
                hook_fn = hook_map[line]
                if hook_fn is not None:
                    hook_fn(caller_root)
                try:
                    proc_stdin.write(b"CONT\n")
                    proc_stdin.flush()
                except (BrokenPipeError, OSError) as exc:
                    worker_error = (
                        f"fallback worker closed stdin during {line}: {exc}"
                    )
                    break
            elif line.startswith("OK:"):
                try:
                    ok_obj = json.loads(line[3:])
                    raw_written = (
                        ok_obj.get("path")
                        if isinstance(ok_obj, Mapping)
                        else None
                    )
                except ValueError:
                    raw_written = None
                if not isinstance(raw_written, str) or not raw_written:
                    worker_error = "invalid OK payload from fallback worker"
                else:
                    result_path = Path(raw_written)
                break
            elif line.startswith("ERR:"):
                try:
                    err_obj = json.loads(line[4:])
                    msg = (
                        err_obj.get("message")
                        if isinstance(err_obj, Mapping)
                        else None
                    )
                except ValueError:
                    msg = line[4:]
                worker_error = (
                    str(msg)
                    if msg
                    else "isolated fallback atomic write worker failed"
                )
                break
            else:
                worker_error = f"unexpected fallback worker output: {line!r}"
                break
    finally:
        try:
            proc_stdin.close()
        except OSError:
            pass
        try:
            proc_stdout.read()
        except OSError:
            pass
        try:
            proc_stdout.close()
        except OSError:
            pass
        try:
            stderr_bytes = proc_stderr.read()
            stderr_text = stderr_bytes.decode("utf-8", errors="replace").strip()
        except OSError:
            pass
        try:
            proc_stderr.close()
        except OSError:
            pass
        try:
            proc.wait(timeout=5.0)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()

    if worker_error is not None:
        raise UnsafePrivatePath(worker_error)
    if proc.returncode != 0 or result_path is None:
        detail = (
            stderr_text
            or f"fallback worker exited with status {proc.returncode}"
        )
        raise UnsafePrivatePath(
            f"isolated fallback atomic write failed: {detail}"
        )
    return result_path


def atomic_write_private_bytes(
    private_root: Union[str, Path],
    rel_path: Union[str, Path],
    data: Union[bytes, bytearray, memoryview],
    *,
    before_open_hook: Optional[Callable[[Path], None]] = None,
    before_write_hook: Optional[Callable[[Path], None]] = None,
    before_replace_hook: Optional[Callable[[Path], None]] = None,
    before_commit_hook: Optional[Callable[[Path], None]] = None,
) -> Path:
    """Atomically write bytes inside private_root with symlink-swap protection."""
    clean_rel = validate_relative_private_path(rel_path)
    if not isinstance(data, (bytes, bytearray, memoryview)):
        raise ContractViolation("data must be bytes-like")
    for hook_name, hook in (
        ("before_open_hook", before_open_hook),
        ("before_write_hook", before_write_hook),
        ("before_replace_hook", before_replace_hook),
        ("before_commit_hook", before_commit_hook),
    ):
        if hook is not None and not callable(hook):
            raise ContractViolation(f"{hook_name} must be callable when provided")
    encoded = bytes(data)

    anchor_root, expected_lstat = _validate_private_root_dir(private_root)
    resolve_private_file_path(anchor_root, clean_rel)

    caller_root = Path(private_root)
    if before_open_hook is not None:
        before_open_hook(caller_root)

    if _supports_anchored_dir_fd():
        return _atomic_write_with_dir_fd(
            caller_root=caller_root,
            anchor_root=anchor_root,
            expected_lstat=expected_lstat,
            clean_rel=clean_rel,
            encoded=encoded,
            before_replace_hook=before_replace_hook,
            before_commit_hook=before_commit_hook,
            before_write_hook=before_write_hook,
        )
    return _atomic_write_fallback(
        caller_root=caller_root,
        anchor_root=anchor_root,
        expected_lstat=expected_lstat,
        clean_rel=clean_rel,
        encoded=encoded,
        before_replace_hook=before_replace_hook,
        before_commit_hook=before_commit_hook,
        before_write_hook=before_write_hook,
    )


def atomic_write_private_json(
    private_root: Union[str, Path],
    rel_path: Union[str, Path],
    payload: Mapping[str, Any],
    *,
    before_open_hook: Optional[Callable[[Path], None]] = None,
    before_write_hook: Optional[Callable[[Path], None]] = None,
    before_replace_hook: Optional[Callable[[Path], None]] = None,
    before_commit_hook: Optional[Callable[[Path], None]] = None,
) -> Path:
    """Atomically write UTF-8 JSON inside private_root with symlink-swap protection."""
    clean_rel = validate_relative_private_path(rel_path)
    if not isinstance(payload, Mapping):
        raise ContractViolation("payload must be a mapping")
    try:
        serialized = (
            json.dumps(
                dict(payload),
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
                allow_nan=False,
            )
            + "\n"
        )
    except (TypeError, ValueError) as exc:
        raise ContractViolation(f"payload is not valid finite JSON: {exc}") from exc
    encoded = serialized.encode("utf-8")
    return atomic_write_private_bytes(
        private_root,
        clean_rel,
        encoded,
        before_open_hook=before_open_hook,
        before_write_hook=before_write_hook,
        before_replace_hook=before_replace_hook,
        before_commit_hook=before_commit_hook,
    )


if __name__ == "__main__":
    if len(sys.argv) == 2 and sys.argv[1] == "--fallback-worker":
        sys.exit(_fallback_worker_main())
    sys.exit(2)
