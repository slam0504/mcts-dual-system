from __future__ import annotations

# CLI entrypoint for architecture specification and boundary verification.

import argparse
import importlib
import json
import sys
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

SCRIPTS_DIR = Path(__file__).resolve().parent
DEFAULT_ROOT = SCRIPTS_DIR.parent

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from archcheck.common import Finding, git_is_dirty, is_git_repo

CHECK_ORDER: Tuple[str, ...] = ("docs", "features", "schemas", "boundary")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="verify_arch.py",
        description="Verify architecture specification pack and public boundary.",
        allow_abbrev=False,
    )
    parser.add_argument("--check-docs", action="store_true", help="Run docs checker.")
    parser.add_argument("--check-features", action="store_true", help="Run features checker.")
    parser.add_argument("--check-schemas", action="store_true", help="Run schemas checker.")
    parser.add_argument("--check-boundary", action="store_true", help="Run boundary checker.")
    parser.add_argument("--all", action="store_true", help="Run all four checkers.")
    parser.add_argument(
        "--root",
        default=str(DEFAULT_ROOT),
        help="Target repository root directory (defaults to script parent).",
    )
    parser.add_argument(
        "--require-clean-git",
        action="store_true",
        help="Fail with exit code 1 if git working tree has uncommitted changes.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="json_output",
        help="Emit machine-readable JSON output.",
    )
    return parser


def _selected_checks(args: argparse.Namespace) -> List[str]:
    if args.all:
        return list(CHECK_ORDER)
    flags: Dict[str, bool] = {
        "docs": bool(args.check_docs),
        "features": bool(args.check_features),
        "schemas": bool(args.check_schemas),
        "boundary": bool(args.check_boundary),
    }
    return [name for name in CHECK_ORDER if flags[name]]


def _is_target_module_missing(exc: ModuleNotFoundError, target_module: str) -> bool:
    return exc.name in (None, target_module, "archcheck")


def _finding_to_dict(finding: Finding) -> Dict[str, object]:
    payload: Dict[str, object] = {
        "code": finding.code,
        "path": finding.path,
        "message": finding.message,
    }
    if finding.line is not None:
        payload["line"] = finding.line
    return payload


def _escape_single_line(text: str) -> str:
    """Escape line-break, control, and lone-surrogate characters so each Finding prints on one line."""
    out: List[str] = []
    for ch in text:
        codepoint = ord(ch)
        if ch == "\\":
            out.append("\\\\")
        elif ch == "\n":
            out.append("\\n")
        elif ch == "\r":
            out.append("\\r")
        elif ch == "\t":
            out.append("\\t")
        elif 0xDC80 <= codepoint <= 0xDCFF:
            out.append(f"\\x{codepoint - 0xDC00:02x}")
        elif (
            codepoint < 0x20
            or codepoint == 0x7F
            or 0x80 <= codepoint <= 0x9F
            or ch in ("\u2028", "\u2029")
            or 0xD800 <= codepoint <= 0xDFFF
        ):
            if codepoint < 0x100:
                out.append(f"\\x{codepoint:02x}")
            else:
                out.append(f"\\u{codepoint:04x}")
        else:
            out.append(ch)
    return "".join(out)


def _escape_lone_surrogates_in_json(json_text: str) -> str:
    return "".join(
        f"\\u{ord(ch):04x}" if 0xD800 <= ord(ch) <= 0xDFFF else ch
        for ch in json_text
    )


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Run requested architecture checks and return 0 (pass), 1 (findings), or 2 (usage/setup error)."""
    parser = _build_parser()
    try:
        args = parser.parse_args(list(argv) if argv is not None else None)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else 2

    checks = _selected_checks(args)
    if not checks:
        print(
            "Error: specify at least one --check-* flag or --all.",
            file=sys.stderr,
        )
        return 2

    root = Path(args.root).resolve()
    if not root.is_dir():
        print(f"Error: --root directory does not exist: {args.root}", file=sys.stderr)
        return 2

    try:
        if args.require_clean_git and not is_git_repo(root):
            print(
                f"Error: --require-clean-git requires a git repository: {args.root}",
                file=sys.stderr,
            )
            return 2

        findings: List[Finding] = []
        for name in checks:
            module_name = f"archcheck.{name}"
            try:
                module = importlib.import_module(module_name)
            except ModuleNotFoundError as exc:
                if _is_target_module_missing(exc, module_name):
                    print(
                        f"Error: checker module '{module_name}' is not installed/implemented.",
                        file=sys.stderr,
                    )
                    return 2
                raise
            findings.extend(module.check(root))

        if args.require_clean_git and git_is_dirty(root):
            findings.append(
                Finding(
                    code="CLI-DIRTY-GIT",
                    path=".",
                    message="git working tree is not clean",
                )
            )
    except (RuntimeError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    if args.json_output:
        output_payload = {
            "status": "FAIL" if findings else "PASS",
            "count": len(findings),
            "findings": [_finding_to_dict(item) for item in findings],
        }
        serialized = _escape_lone_surrogates_in_json(
            json.dumps(output_payload, ensure_ascii=False, indent=2)
        )
        print(serialized)
    else:
        for item in findings:
            safe_code = _escape_single_line(item.code)
            safe_path = _escape_single_line(item.path)
            safe_msg = _escape_single_line(item.message)
            print(f"[{safe_code}] {safe_path}: {safe_msg}")
        if findings:
            print(f"FAIL {len(findings)} findings")
        else:
            print("PASS")

    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
