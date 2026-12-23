from __future__ import annotations

import argparse
import ast
import io
import re
import sys
import tokenize
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, FrozenSet, List, Optional, Sequence, Set, Tuple, Union

_CASE_ID_RE = re.compile(r"^[A-Z][A-Z0-9]{1,5}_S\d{2}_\d+$")
_EMBEDDED_CASE_ID_RE = re.compile(r"(?<![A-Z0-9])[A-Z][A-Z0-9]{1,5}_S\d{2}_\d+(?!\d)")
_AC_ASSERT_MARKER_RE = re.compile(r"^AC-ASSERT(?:\s*:|\b)")
_AC_ASSERT_VALID_RE = re.compile(
    r"^AC-ASSERT:\s*([A-Z][A-Z0-9]{1,5}_S\d{2}_\d+)(?=\s|$)(?:\s+(.*))?$"
)
_TEST_IDENT_RE = re.compile(
    r"^([A-Za-z_][A-Za-z0-9_]*)\.([A-Za-z_][A-Za-z0-9_]*)::([A-Za-z_][A-Za-z0-9_]*)$"
)
_MD_SEP_CELL_RE = re.compile(r"^:?-+:?$")

_CORE_TAG_RE = re.compile(r"^@core:[a-z0-9]+(?:-[a-z0-9]+)*$")
_BDD_CORE_MARKER_RE = re.compile(r"^BDD-CORE-TAG(?:\s*:|\b)")
_BDD_CORE_VALID_RE = re.compile(
    r"^BDD-CORE-TAG:\s*(@core:[a-z0-9]+(?:-[a-z0-9]+)*)\s*$"
)
_GHERKIN_SCENARIO_RE = re.compile(r"^(?:Scenario Outline|Scenario):(?:\s|$)")
_GHERKIN_SECTION_BREAK_RE = re.compile(r"^(?:Feature|Background|Rule):(?:\s|$)")

_EXPECTED_FEATURE_FILE_COUNT = 5
_EXPECTED_CORE_TAG_COUNT = 9
_SCENARIO_TEST_REL = "tests/test_bdd_scenarios.py"

_AST_TRY_STAR = getattr(ast, "TryStar", None)
_AST_MATCH = getattr(ast, "Match", None)
_AST_MATCH_AS = getattr(ast, "MatchAs", None)
_AST_MATCH_STAR = getattr(ast, "MatchStar", None)
_AST_MATCH_MAPPING = getattr(ast, "MatchMapping", None)
_AST_MATCH_SEQUENCE = getattr(ast, "MatchSequence", None)
_AST_MATCH_OR = getattr(ast, "MatchOr", None)
_AST_MATCH_CLASS = getattr(ast, "MatchClass", None)
_AST_TYPE_ALIAS = getattr(ast, "TypeAlias", None)

_DYNAMIC_MUTATOR_CALL_NAMES = frozenset({"setattr", "delattr", "exec", "eval"})
_DYNAMIC_MUTATOR_ATTR_NAMES = frozenset(
    {"setattr", "delattr", "exec", "eval", "__setattr__", "__delattr__"}
)
_NAMESPACE_FUNC_NAMES = frozenset({"globals", "locals", "vars"})
_DICT_MUTATING_METHODS = frozenset(
    {
        "update",
        "pop",
        "popitem",
        "clear",
        "setdefault",
        "__setitem__",
        "__delitem__",
    }
)
_TESTCASE_RUNNER_HOOKS = frozenset(
    {
        "run",
        "debug",
        "__call__",
        "__init__",
        "__new__",
        "__init_subclass__",
        "__getattribute__",
        "__getattr__",
        "__setattr__",
        "__delattr__",
        "__dir__",
        "__abstractmethods__",
        "__module__",
        "__qualname__",
        "_callTestMethod",
        "_callSetUp",
        "_callTearDown",
        "_callCleanup",
        "runTest",
        "defaultTestResult",
        "doCleanups",
        "addCleanup",
        "addClassCleanup",
        "skipTest",
        "subTest",
        "failureException",
        "_testMethodName",
        "_outcome",
    }
)
_TESTCASE_SKIP_ATTRS = frozenset(
    {
        "__unittest_skip__",
        "__unittest_skip_why__",
        "__unittest_expecting_failure__",
    }
)
_MODULE_DISCOVERY_HOOKS = frozenset({"load_tests", "__dir__", "__getattr__"})
_MODULE_LIFECYCLE_FUNCS = frozenset({"setUpModule", "tearDownModule"})
_CLASS_LIFECYCLE_METHODS = frozenset(
    {"setUp", "tearDown", "setUpClass", "tearDownClass"}
)
_UNITTEST_SKIP_SYMBOLS = frozenset(
    {"SkipTest", "skip", "skipIf", "skipUnless", "expectedFailure"}
)
_UNITTEST_SKIP_ATTR_CALLS = frozenset(
    {"skipTest", "SkipTest", "skip", "skipIf", "skipUnless", "expectedFailure"}
)


@dataclass(frozen=True)
class Finding:
    """Single bidirectional BDD traceability verification finding."""

    code: str
    path: str
    line: int
    message: str


@dataclass(frozen=True)
class _ManifestEntry:
    case_id: str
    test_ident: str
    rel_source: str
    line: int


@dataclass(frozen=True)
class _MethodSpan:
    span_id: int
    test_ident: str
    rel_path: str
    start_line: int
    end_line: int
    is_active: bool
    dead_ranges: Tuple[Tuple[int, int], ...] = ()


@dataclass(frozen=True)
class _CoreTagComment:
    rel_path: str
    line: int
    body: str
    enclosing_ident: Optional[str]
    enclosing_span_id: Optional[int]
    enclosing_is_active: bool


@dataclass
class _ClassRecord:
    name: str
    lineno: int
    is_test_class: bool
    is_testcase_lineage: bool
    is_active: bool
    local_bases: Set[str]
    methods: List["_MethodRecord"]


@dataclass
class _MethodRecord:
    span_id: int
    method_name: str
    test_ident: str
    rel_path: str
    start_line: int
    end_line: int
    ast_lineno: int
    is_method_active: bool
    class_record: _ClassRecord
    dead_ranges: Tuple[Tuple[int, int], ...] = ()


@dataclass(frozen=True)
class _FlowOutcome:
    can_fall_through: bool
    may_raise: bool
    may_break: bool
    may_continue: bool


def _escape_single_line(text: str) -> str:
    """Escape line breaks and control characters so each finding prints on one line."""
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
        elif codepoint < 0x20 or codepoint == 0x7F or 0x80 <= codepoint <= 0x9F:
            out.append(f"\\x{codepoint:02x}")
        else:
            out.append(ch)
    return "".join(out)


def _split_md_row(line: str) -> List[str]:
    inner = line[1:]
    if inner.endswith("|"):
        inner = inner[:-1]
    return [cell.strip() for cell in inner.split("|")]


def _is_md_separator_row(cells: Sequence[str]) -> bool:
    return bool(cells) and all(
        bool(_MD_SEP_CELL_RE.match(cell.replace(" ", ""))) for cell in cells
    )


def _parse_manifest(
    root: Path,
    findings: List[Finding],
) -> Tuple[bool, List[_ManifestEntry], Dict[str, _ManifestEntry], Set[str]]:
    acc_dir = root / "docs" / "acceptance"
    manifest_files = sorted(acc_dir.glob("*.tests.md")) if acc_dir.is_dir() else []
    if len(manifest_files) == 0:
        findings.append(
            Finding(
                code="BDD-MANIFEST-MISSING",
                path="docs/acceptance",
                line=0,
                message="no *.tests.md manifest found under docs/acceptance",
            )
        )
        return False, [], {}, set()

    entries: List[_ManifestEntry] = []
    by_case: Dict[str, _ManifestEntry] = {}
    seen_idents: Set[str] = set()
    had_read_error = False

    for manifest_path in manifest_files:
        manifest_rel = manifest_path.relative_to(root).as_posix()
        if manifest_path.is_symlink() or not manifest_path.is_file():
            findings.append(
                Finding(
                    code="BDD-MANIFEST-READ-ERROR",
                    path=manifest_rel,
                    line=0,
                    message="manifest must be a regular file (symlinks and directories are rejected)",
                )
            )
            had_read_error = True
            continue
        try:
            raw_text = manifest_path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            findings.append(
                Finding(
                    code="BDD-MANIFEST-READ-ERROR",
                    path=manifest_rel,
                    line=0,
                    message=f"failed to read manifest: {exc}",
                )
            )
            had_read_error = True
            continue

        fence_marker: Optional[str] = None
        saw_header = False
        file_entries_count = 0

        for line_no, raw_line in enumerate(raw_text.splitlines(), start=1):
            stripped = raw_line.strip()
            if fence_marker is not None:
                if stripped.startswith(fence_marker):
                    fence_marker = None
                continue
            if stripped.startswith("```"):
                fence_marker = "```"
                continue
            if stripped.startswith("~~~"):
                fence_marker = "~~~"
                continue
            if not stripped.startswith("|"):
                continue

            cells = _split_md_row(stripped)
            if _is_md_separator_row(cells):
                continue
            first_clean = cells[0].strip("`").strip()
            if not saw_header and first_clean == "案例 ID":
                saw_header = True
                continue
            saw_header = True

            if len(cells) != 3:
                findings.append(
                    Finding(
                        code="BDD-MANIFEST-ROW-FORMAT",
                        path=manifest_rel,
                        line=line_no,
                        message=f"expected 3 columns in manifest row, got {len(cells)}",
                    )
                )
                continue

            case_id = cells[0].strip("`").strip()
            test_ident = cells[1].strip("`").strip()
            rel_source = cells[2].strip("`").strip()

            if not _CASE_ID_RE.match(case_id):
                findings.append(
                    Finding(
                        code="BDD-MANIFEST-CASE-ID",
                        path=manifest_rel,
                        line=line_no,
                        message=f"invalid case ID in manifest: {case_id!r}",
                    )
                )

            if case_id in by_case:
                findings.append(
                    Finding(
                        code="BDD-MANIFEST-DUP-CASE",
                        path=manifest_rel,
                        line=line_no,
                        message=f"duplicate case ID in manifest: {case_id}",
                    )
                )

            if test_ident in seen_idents:
                findings.append(
                    Finding(
                        code="BDD-MANIFEST-DUP-IDENT",
                        path=manifest_rel,
                        line=line_no,
                        message=f"duplicate test identifier {test_ident!r} for case {case_id}",
                    )
                )
            seen_idents.add(test_ident)

            ident_match = _TEST_IDENT_RE.match(test_ident)
            if not ident_match:
                findings.append(
                    Finding(
                        code="BDD-MANIFEST-IDENT-FORMAT",
                        path=manifest_rel,
                        line=line_no,
                        message=f"invalid test identifier format {test_ident!r} for case {case_id}",
                    )
                )
            else:
                mod_name = ident_match.group(1)
                expected_rel = f"tests/{mod_name}.py"
                if rel_source != expected_rel:
                    findings.append(
                        Finding(
                            code="BDD-MANIFEST-SOURCE-MISMATCH",
                            path=manifest_rel,
                            line=line_no,
                            message=(
                                f"case {case_id} source {rel_source!r} does not match "
                                f"expected {expected_rel!r}"
                            ),
                        )
                    )

            entry = _ManifestEntry(
                case_id=case_id,
                test_ident=test_ident,
                rel_source=rel_source,
                line=line_no,
            )
            entries.append(entry)
            file_entries_count += 1
            if case_id not in by_case:
                by_case[case_id] = entry

        if file_entries_count == 0:
            findings.append(
                Finding(
                    code="BDD-MANIFEST-EMPTY",
                    path=manifest_rel,
                    line=0,
                    message="no data rows found in manifest",
                )
            )

    if had_read_error:
        return False, [], {}, set()

    return True, entries, by_case, seen_idents


def _find_enclosing_method(
    spans: Sequence[_MethodSpan],
    line_no: int,
) -> Optional[_MethodSpan]:
    best: Optional[_MethodSpan] = None
    best_width: Optional[int] = None
    for span in spans:
        if span.start_line <= line_no <= span.end_line:
            width = span.end_line - span.start_line
            if best is None or best_width is None or width < best_width:
                best = span
                best_width = width
    return best


def _extract_target_name_locs(
    target: ast.AST,
    fallback_line: int,
) -> List[Tuple[str, int]]:
    if isinstance(target, ast.Name):
        return [(target.id, getattr(target, "lineno", fallback_line))]
    if isinstance(target, (ast.Tuple, ast.List)):
        out: List[Tuple[str, int]] = []
        for elt in target.elts:
            out.extend(_extract_target_name_locs(elt, fallback_line))
        return out
    if isinstance(target, ast.Starred):
        return _extract_target_name_locs(target.value, fallback_line)
    return []


def _extract_target_names(target: ast.AST) -> List[str]:
    return [
        name
        for name, _ in _extract_target_name_locs(
            target, getattr(target, "lineno", 0)
        )
    ]


def _extract_pattern_bound_names(
    pattern: ast.AST,
    fallback_line: int,
) -> List[Tuple[str, int]]:
    line_no = getattr(pattern, "lineno", fallback_line)
    out: List[Tuple[str, int]] = []
    if _AST_MATCH_AS is not None and isinstance(pattern, _AST_MATCH_AS):
        if pattern.pattern is not None:
            out.extend(_extract_pattern_bound_names(pattern.pattern, line_no))
        if pattern.name is not None:
            out.append((pattern.name, line_no))
        return out
    if _AST_MATCH_STAR is not None and isinstance(pattern, _AST_MATCH_STAR):
        if pattern.name is not None:
            out.append((pattern.name, line_no))
        return out
    if _AST_MATCH_MAPPING is not None and isinstance(pattern, _AST_MATCH_MAPPING):
        for sub_pat in pattern.patterns:
            out.extend(_extract_pattern_bound_names(sub_pat, line_no))
        if pattern.rest is not None:
            out.append((pattern.rest, line_no))
        return out
    if (
        _AST_MATCH_SEQUENCE is not None and isinstance(pattern, _AST_MATCH_SEQUENCE)
    ) or (_AST_MATCH_OR is not None and isinstance(pattern, _AST_MATCH_OR)):
        for sub_pat in pattern.patterns:
            out.extend(_extract_pattern_bound_names(sub_pat, line_no))
        return out
    if _AST_MATCH_CLASS is not None and isinstance(pattern, _AST_MATCH_CLASS):
        for sub_pat in pattern.patterns:
            out.extend(_extract_pattern_bound_names(sub_pat, line_no))
        for kw_pat in pattern.kwd_patterns:
            out.extend(_extract_pattern_bound_names(kw_pat, line_no))
        return out
    return out


def _iter_def_header_exprs(node: ast.AST) -> List[ast.AST]:
    exprs: List[ast.AST] = []
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        exprs.extend(node.decorator_list)
        exprs.extend(node.args.defaults)
        for kw_def in node.args.kw_defaults:
            if kw_def is not None:
                exprs.append(kw_def)
        all_args: List[ast.arg] = []
        all_args.extend(getattr(node.args, "posonlyargs", []))
        all_args.extend(node.args.args)
        all_args.extend(node.args.kwonlyargs)
        if node.args.vararg is not None:
            all_args.append(node.args.vararg)
        if node.args.kwarg is not None:
            all_args.append(node.args.kwarg)
        for arg_node in all_args:
            if arg_node.annotation is not None:
                exprs.append(arg_node.annotation)
        if node.returns is not None:
            exprs.append(node.returns)
    elif isinstance(node, ast.ClassDef):
        exprs.extend(node.decorator_list)
        exprs.extend(node.bases)
        for kw in node.keywords:
            exprs.append(kw.value)
    return exprs


def _collect_expr_nodes_in_scope(
    expr: Optional[ast.AST],
    out: List[ast.AST],
    *,
    enter_iife_lambda: bool = False,
) -> None:
    if expr is None:
        return
    out.append(expr)
    if isinstance(expr, ast.Lambda):
        for default_expr in expr.args.defaults:
            _collect_expr_nodes_in_scope(
                default_expr, out, enter_iife_lambda=enter_iife_lambda
            )
        for kw_default in expr.args.kw_defaults:
            if kw_default is not None:
                _collect_expr_nodes_in_scope(
                    kw_default, out, enter_iife_lambda=enter_iife_lambda
                )
        return
    if (
        enter_iife_lambda
        and isinstance(expr, ast.Call)
        and isinstance(expr.func, ast.Lambda)
    ):
        for default_expr in expr.func.args.defaults:
            _collect_expr_nodes_in_scope(
                default_expr, out, enter_iife_lambda=enter_iife_lambda
            )
        for kw_default in expr.func.args.kw_defaults:
            if kw_default is not None:
                _collect_expr_nodes_in_scope(
                    kw_default, out, enter_iife_lambda=enter_iife_lambda
                )
        _collect_expr_nodes_in_scope(
            expr.func.body, out, enter_iife_lambda=enter_iife_lambda
        )
        for call_arg in expr.args:
            _collect_expr_nodes_in_scope(
                call_arg, out, enter_iife_lambda=enter_iife_lambda
            )
        for call_kw in expr.keywords:
            _collect_expr_nodes_in_scope(
                call_kw.value, out, enter_iife_lambda=enter_iife_lambda
            )
        return
    for child in ast.iter_child_nodes(expr):
        _collect_expr_nodes_in_scope(
            child, out, enter_iife_lambda=enter_iife_lambda
        )


def _extract_walrus_from_exprs(
    exprs: Sequence[Optional[ast.AST]],
    fallback_line: int,
) -> List[Tuple[str, int]]:
    nodes: List[ast.AST] = []
    for expr in exprs:
        _collect_expr_nodes_in_scope(expr, nodes, enter_iife_lambda=False)
    bound: List[Tuple[str, int]] = []
    for node in nodes:
        if isinstance(node, ast.NamedExpr) and isinstance(node.target, ast.Name):
            line_no = getattr(
                node.target, "lineno", getattr(node, "lineno", fallback_line)
            )
            bound.append((node.target.id, line_no))
    return bound


def _extract_stmt_bound_name_locs(stmt: ast.stmt) -> List[Tuple[str, int]]:
    line_no = getattr(stmt, "lineno", 0)
    out: List[Tuple[str, int]] = []

    if isinstance(stmt, ast.Assign):
        out.extend(_extract_walrus_from_exprs([stmt.value, *stmt.targets], line_no))
        for target in stmt.targets:
            out.extend(_extract_target_name_locs(target, line_no))
        return out

    if isinstance(stmt, ast.AnnAssign):
        out.extend(
            _extract_walrus_from_exprs(
                [stmt.value, stmt.target, stmt.annotation], line_no
            )
        )
        if stmt.value is not None:
            out.extend(_extract_target_name_locs(stmt.target, line_no))
        return out

    if isinstance(stmt, ast.AugAssign):
        out.extend(_extract_walrus_from_exprs([stmt.target, stmt.value], line_no))
        out.extend(_extract_target_name_locs(stmt.target, line_no))
        return out

    if isinstance(stmt, ast.Delete):
        out.extend(_extract_walrus_from_exprs(stmt.targets, line_no))
        for target in stmt.targets:
            out.extend(_extract_target_name_locs(target, line_no))
        return out

    if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        out.extend(_extract_walrus_from_exprs(_iter_def_header_exprs(stmt), line_no))
        out.append((stmt.name, line_no))
        return out

    if _AST_TYPE_ALIAS is not None and isinstance(stmt, _AST_TYPE_ALIAS):
        alias_name = getattr(stmt, "name", None)
        if isinstance(alias_name, ast.Name):
            out.append((alias_name.id, line_no))
        return out

    if isinstance(stmt, ast.Import):
        for alias in stmt.names:
            bname = alias.asname if alias.asname else alias.name.split(".", 1)[0]
            out.append((bname, line_no))
        return out

    if isinstance(stmt, ast.ImportFrom):
        for alias in stmt.names:
            if alias.name != "*":
                bname = alias.asname if alias.asname else alias.name
                out.append((bname, line_no))
        return out

    if isinstance(stmt, ast.If):
        out.extend(_extract_walrus_from_exprs([stmt.test], line_no))
        for sub in stmt.body:
            out.extend(_extract_stmt_bound_name_locs(sub))
        for sub in stmt.orelse:
            out.extend(_extract_stmt_bound_name_locs(sub))
        return out

    if isinstance(stmt, (ast.For, ast.AsyncFor)):
        out.extend(_extract_walrus_from_exprs([stmt.iter, stmt.target], line_no))
        out.extend(_extract_target_name_locs(stmt.target, line_no))
        for sub in stmt.body:
            out.extend(_extract_stmt_bound_name_locs(sub))
        for sub in stmt.orelse:
            out.extend(_extract_stmt_bound_name_locs(sub))
        return out

    if isinstance(stmt, ast.While):
        out.extend(_extract_walrus_from_exprs([stmt.test], line_no))
        for sub in stmt.body:
            out.extend(_extract_stmt_bound_name_locs(sub))
        for sub in stmt.orelse:
            out.extend(_extract_stmt_bound_name_locs(sub))
        return out

    if isinstance(stmt, (ast.With, ast.AsyncWith)):
        for wi in stmt.items:
            out.extend(
                _extract_walrus_from_exprs(
                    [wi.context_expr, wi.optional_vars], line_no
                )
            )
            if wi.optional_vars is not None:
                out.extend(_extract_target_name_locs(wi.optional_vars, line_no))
        for sub in stmt.body:
            out.extend(_extract_stmt_bound_name_locs(sub))
        return out

    if isinstance(stmt, ast.Try) or (
        _AST_TRY_STAR is not None and isinstance(stmt, _AST_TRY_STAR)
    ):
        for sub in stmt.body:
            out.extend(_extract_stmt_bound_name_locs(sub))
        for handler in stmt.handlers:
            h_line = getattr(handler, "lineno", line_no)
            out.extend(_extract_walrus_from_exprs([handler.type], h_line))
            if handler.name:
                out.append((handler.name, h_line))
            for sub in handler.body:
                out.extend(_extract_stmt_bound_name_locs(sub))
        for sub in stmt.orelse:
            out.extend(_extract_stmt_bound_name_locs(sub))
        for sub in stmt.finalbody:
            out.extend(_extract_stmt_bound_name_locs(sub))
        return out

    if _AST_MATCH is not None and isinstance(stmt, _AST_MATCH):
        out.extend(_extract_walrus_from_exprs([stmt.subject], line_no))
        for case in stmt.cases:
            c_line = getattr(case.pattern, "lineno", line_no)
            out.extend(_extract_pattern_bound_names(case.pattern, c_line))
            out.extend(_extract_walrus_from_exprs([case.guard], c_line))
            for sub in case.body:
                out.extend(_extract_stmt_bound_name_locs(sub))
        return out

    child_exprs = [
        child for child in ast.iter_child_nodes(stmt) if isinstance(child, ast.expr)
    ]
    if child_exprs:
        out.extend(_extract_walrus_from_exprs(child_exprs, line_no))
    return out


def _extract_stmt_bound_names(stmt: ast.stmt) -> List[str]:
    return [name for name, _ in _extract_stmt_bound_name_locs(stmt)]


def _class_has_test_methods(cls_node: ast.ClassDef) -> bool:
    for sub in ast.walk(cls_node):
        if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)) and sub.name.startswith("test"):
            return True
    return False


def _collect_non_toplevel_in_subtree(
    node: ast.AST,
    mod_name: str,
    rel_path: str,
    enclosing_class_name: Optional[str],
    skip_root: bool,
    next_span_id_ref: List[int],
    extra_inactive_spans: List[_MethodSpan],
    findings: List[Finding],
) -> None:
    if not skip_root:
        if isinstance(node, ast.ClassDef):
            if not _class_has_test_methods(node):
                return
            findings.append(
                Finding(
                    code="BDD-NON-TOPLEVEL-TEST-DEF",
                    path=rel_path,
                    line=node.lineno,
                    message=f"test class {node.name} must be defined at module top level",
                )
            )
            for sub_item in node.body:
                if isinstance(sub_item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    if sub_item.name.startswith("test"):
                        start_line = min(
                            [sub_item.lineno] + [d.lineno for d in sub_item.decorator_list]
                        )
                        end_line = (
                            sub_item.end_lineno
                            if sub_item.end_lineno is not None
                            else sub_item.lineno
                        )
                        span_id = next_span_id_ref[0]
                        next_span_id_ref[0] += 1
                        extra_inactive_spans.append(
                            _MethodSpan(
                                span_id=span_id,
                                test_ident=f"{mod_name}.{node.name}::{sub_item.name}",
                                rel_path=rel_path,
                                start_line=start_line,
                                end_line=end_line,
                                is_active=False,
                            )
                        )
                    _collect_non_toplevel_in_subtree(
                        sub_item,
                        mod_name,
                        rel_path,
                        node.name,
                        True,
                        next_span_id_ref,
                        extra_inactive_spans,
                        findings,
                    )
                else:
                    _collect_non_toplevel_in_subtree(
                        sub_item,
                        mod_name,
                        rel_path,
                        node.name,
                        False,
                        next_span_id_ref,
                        extra_inactive_spans,
                        findings,
                    )
            return

        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test"):
            qual_cls = enclosing_class_name or "<non-toplevel>"
            test_ident = f"{mod_name}.{qual_cls}::{node.name}"
            findings.append(
                Finding(
                    code="BDD-NON-TOPLEVEL-TEST-DEF",
                    path=rel_path,
                    line=node.lineno,
                    message=(
                        f"test method {test_ident} must be defined directly inside "
                        f"a top-level ClassDef"
                    ),
                )
            )
            start_line = min([node.lineno] + [d.lineno for d in node.decorator_list])
            end_line = node.end_lineno if node.end_lineno is not None else node.lineno
            span_id = next_span_id_ref[0]
            next_span_id_ref[0] += 1
            extra_inactive_spans.append(
                _MethodSpan(
                    span_id=span_id,
                    test_ident=test_ident,
                    rel_path=rel_path,
                    start_line=start_line,
                    end_line=end_line,
                    is_active=False,
                )
            )
            for child in ast.iter_child_nodes(node):
                _collect_non_toplevel_in_subtree(
                    child,
                    mod_name,
                    rel_path,
                    None,
                    False,
                    next_span_id_ref,
                    extra_inactive_spans,
                    findings,
                )
            return

    next_cls = (
        None
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        else enclosing_class_name
    )
    for child in ast.iter_child_nodes(node):
        _collect_non_toplevel_in_subtree(
            child,
            mod_name,
            rel_path,
            next_cls,
            False,
            next_span_id_ref,
            extra_inactive_spans,
            findings,
        )


@dataclass
class _MutationScanContext:
    rel_path: str
    mod_name: str
    all_file_test_class_names: Set[str]
    test_class_aliases: Dict[str, Set[str]]
    test_method_aliases: Dict[str, Set[str]]
    namespace_dict_aliases: Set[str]
    ns_func_aliases: Set[str]
    mutator_call_aliases: Set[str]
    unittest_mod_aliases: Set[str]
    unittest_case_mod_aliases: Set[str]
    testcase_cls_aliases: Set[str]
    skip_symbol_aliases: Set[str]
    all_unittest_mod_names: Set[str]
    active_verified_testcase_classes: Set[str]
    local_functions: Dict[str, ast.AST]
    visited_func_ids: Set[int]
    class_records: List[_ClassRecord]
    active_test_class_by_name: Dict[str, _ClassRecord]
    findings: List[Finding]
    file_discovery_tainted: bool = False
    classmethod_rebound: bool = False


def _invalidate_unittest_alias_name(
    bname: str,
    ctx: _MutationScanContext,
) -> None:
    ctx.unittest_mod_aliases.discard(bname)
    ctx.unittest_case_mod_aliases.discard(bname)
    ctx.testcase_cls_aliases.discard(bname)
    ctx.active_verified_testcase_classes.discard(bname)
    if bname == "classmethod":
        ctx.classmethod_rebound = True


def _apply_toplevel_import_aliases(
    stmt: Union[ast.Import, ast.ImportFrom],
    ctx: _MutationScanContext,
) -> None:
    if isinstance(stmt, ast.Import):
        for alias in stmt.names:
            bname = alias.asname if alias.asname else alias.name.split(".", 1)[0]
            _invalidate_unittest_alias_name(bname, ctx)
            if alias.name == "unittest":
                ctx.unittest_mod_aliases.add(bname)
            elif alias.asname is None and alias.name.startswith("unittest."):
                ctx.unittest_mod_aliases.add("unittest")
            elif alias.name == "unittest.case" and alias.asname is not None:
                ctx.unittest_case_mod_aliases.add(bname)
        return

    has_wildcard = any(alias.name == "*" for alias in stmt.names)
    if has_wildcard and not (
        stmt.level == 0 and stmt.module in ("unittest", "unittest.case")
    ):
        ctx.unittest_mod_aliases.clear()
        ctx.unittest_case_mod_aliases.clear()
        ctx.testcase_cls_aliases.clear()
        ctx.active_verified_testcase_classes.clear()
        ctx.classmethod_rebound = True

    for alias in stmt.names:
        if alias.name == "*":
            continue
        bname = alias.asname if alias.asname else alias.name
        _invalidate_unittest_alias_name(bname, ctx)
        if stmt.level == 0 and stmt.module == "unittest" and alias.name == "case":
            ctx.unittest_case_mod_aliases.add(bname)
        elif (
            stmt.level == 0
            and stmt.module in ("unittest", "unittest.case")
            and alias.name == "TestCase"
        ):
            ctx.testcase_cls_aliases.add(bname)
        elif (
            stmt.level == 0
            and stmt.module in ("unittest", "unittest.case")
            and alias.name in _UNITTEST_SKIP_SYMBOLS
        ):
            ctx.skip_symbol_aliases.add(bname)


def _is_valid_testcase_base_expr(
    base_expr: ast.AST,
    ctx: _MutationScanContext,
) -> bool:
    if isinstance(base_expr, ast.Name):
        return (
            base_expr.id in ctx.testcase_cls_aliases
            or base_expr.id in ctx.active_verified_testcase_classes
        )
    if isinstance(base_expr, ast.Attribute) and base_expr.attr == "TestCase":
        val = base_expr.value
        if isinstance(val, ast.Name):
            return (
                val.id in ctx.unittest_mod_aliases
                or val.id in ctx.unittest_case_mod_aliases
            )
        if (
            isinstance(val, ast.Attribute)
            and val.attr == "case"
            and isinstance(val.value, ast.Name)
        ):
            return val.value.id in ctx.unittest_mod_aliases
    return False


def _expr_references_unittest_aliases(
    expr: Optional[ast.AST],
    ctx: _MutationScanContext,
) -> bool:
    if expr is None:
        return False
    watched = (
        ctx.unittest_mod_aliases
        .union(ctx.unittest_case_mod_aliases)
        .union(ctx.testcase_cls_aliases)
    )
    if not watched:
        return False
    nodes: List[ast.AST] = []
    _collect_expr_nodes_in_scope(expr, nodes, enter_iife_lambda=False)
    for sub in nodes:
        if isinstance(sub, ast.Name) and sub.id in watched:
            return True
    return False


def _referenced_test_methods_in_class(
    expr: Optional[ast.AST],
    ctx: _MutationScanContext,
) -> Set[str]:
    if expr is None:
        return set()
    matched: Set[str] = set()
    nodes: List[ast.AST] = []
    _collect_expr_nodes_in_scope(expr, nodes, enter_iife_lambda=False)
    for sub in nodes:
        if isinstance(sub, ast.Name):
            if sub.id.startswith("test"):
                matched.add(sub.id)
            if sub.id in ctx.test_method_aliases:
                matched.update(ctx.test_method_aliases[sub.id])
    return matched


def _is_skip_expr_or_call(
    node: ast.AST,
    ctx: _MutationScanContext,
) -> bool:
    if isinstance(node, ast.Attribute) and node.attr in ("skipTest", "SkipTest"):
        return True
    if isinstance(node, ast.Name) and (
        node.id in ("skipTest", "SkipTest") or node.id in ctx.skip_symbol_aliases
    ):
        return True
    if isinstance(node, ast.Call):
        fn = node.func
        if isinstance(fn, ast.Attribute):
            if fn.attr in ("skipTest", "SkipTest", "expectedFailure"):
                return True
            if fn.attr in _UNITTEST_SKIP_ATTR_CALLS:
                if isinstance(fn.value, ast.Name) and (
                    fn.value.id in ctx.all_unittest_mod_names
                    or fn.value.id in ctx.unittest_mod_aliases
                    or fn.value.id in ctx.unittest_case_mod_aliases
                ):
                    return True
                if (
                    isinstance(fn.value, ast.Attribute)
                    and fn.value.attr == "case"
                    and isinstance(fn.value.value, ast.Name)
                    and (
                        fn.value.value.id in ctx.all_unittest_mod_names
                        or fn.value.value.id in ctx.unittest_mod_aliases
                    )
                ):
                    return True
        elif isinstance(fn, ast.Name) and (
            fn.id in ("skipTest", "SkipTest") or fn.id in ctx.skip_symbol_aliases
        ):
            return True
    return False


def _referenced_test_classes(
    expr: Optional[ast.AST],
    ctx: _MutationScanContext,
) -> Set[str]:
    if expr is None:
        return set()
    matched: Set[str] = set()
    nodes: List[ast.AST] = []
    _collect_expr_nodes_in_scope(expr, nodes, enter_iife_lambda=False)
    for sub in nodes:
        if isinstance(sub, ast.Name):
            if sub.id in ctx.all_file_test_class_names:
                matched.add(sub.id)
            if sub.id in ctx.test_class_aliases:
                matched.update(ctx.test_class_aliases[sub.id])
    return matched


def _is_sys_modules_expr(expr: Optional[ast.AST]) -> bool:
    return (
        isinstance(expr, ast.Attribute)
        and expr.attr == "modules"
        and isinstance(expr.value, ast.Name)
        and expr.value.id == "sys"
    )


def _is_namespace_func_expr(
    expr: Optional[ast.AST],
    ctx: _MutationScanContext,
) -> bool:
    if isinstance(expr, ast.Name):
        return expr.id in _NAMESPACE_FUNC_NAMES or expr.id in ctx.ns_func_aliases
    if isinstance(expr, ast.Attribute):
        return expr.attr in _NAMESPACE_FUNC_NAMES
    return False


def _is_getattr_call(expr: Optional[ast.AST]) -> bool:
    if not isinstance(expr, ast.Call):
        return False
    if isinstance(expr.func, ast.Name) and expr.func.id == "getattr":
        return True
    if isinstance(expr.func, ast.Attribute) and expr.func.attr == "getattr":
        return True
    return False


def _is_namespace_dict_expr(
    expr: Optional[ast.AST],
    ctx: _MutationScanContext,
) -> bool:
    if expr is None:
        return False
    if isinstance(expr, ast.Name):
        return expr.id in ctx.namespace_dict_aliases
    if isinstance(expr, ast.Attribute) and expr.attr == "__dict__":
        return True
    if isinstance(expr, ast.Call):
        if _is_namespace_func_expr(expr.func, ctx):
            return True
        if _is_getattr_call(expr) and len(expr.args) >= 2:
            attr_arg = expr.args[1]
            if not isinstance(attr_arg, ast.Constant) or attr_arg.value == "__dict__":
                return True
    if isinstance(expr, ast.NamedExpr):
        return _is_namespace_dict_expr(expr.value, ctx)
    if isinstance(expr, ast.IfExp):
        return _is_namespace_dict_expr(
            expr.body, ctx
        ) or _is_namespace_dict_expr(expr.orelse, ctx)
    return False


def _is_builtins_or_ns_expr(
    expr: Optional[ast.AST],
    ctx: _MutationScanContext,
) -> bool:
    if isinstance(expr, ast.Name) and expr.id in ("__builtins__", "builtins"):
        return True
    return _is_namespace_dict_expr(expr, ctx)


def _is_mutator_callable_expr(
    expr: Optional[ast.AST],
    ctx: _MutationScanContext,
) -> bool:
    if expr is None:
        return False
    if isinstance(expr, ast.Name):
        return (
            expr.id in _DYNAMIC_MUTATOR_CALL_NAMES
            or expr.id in ctx.mutator_call_aliases
        )
    if isinstance(expr, ast.Attribute):
        if expr.attr in _DYNAMIC_MUTATOR_ATTR_NAMES:
            return True
        if expr.attr in _DICT_MUTATING_METHODS and (
            _is_namespace_dict_expr(expr.value, ctx)
            or _is_sys_modules_expr(expr.value)
        ):
            return True
    if _is_getattr_call(expr):
        return True
    if isinstance(expr, ast.Subscript) and _is_builtins_or_ns_expr(expr.value, ctx):
        return True
    if isinstance(expr, ast.NamedExpr):
        return _is_mutator_callable_expr(expr.value, ctx)
    if isinstance(expr, ast.IfExp):
        return _is_mutator_callable_expr(
            expr.body, ctx
        ) or _is_mutator_callable_expr(expr.orelse, ctx)
    return False


def _deactivate_class_and_descendants(
    ctx: _MutationScanContext,
    class_names: Set[str],
) -> None:
    pending = list(class_names)
    visited: Set[str] = set()
    while pending:
        cname = pending.pop()
        if cname in visited:
            continue
        visited.add(cname)
        ctx.active_test_class_by_name.pop(cname, None)
        ctx.active_verified_testcase_classes.discard(cname)
        for crec in ctx.class_records:
            if crec.name == cname:
                crec.is_active = False
            elif cname in crec.local_bases:
                crec.is_active = False
                if crec.name not in visited:
                    pending.append(crec.name)


def _deactivate_all_defined_tests(
    ctx: _MutationScanContext,
    current_cls_rec: Optional[_ClassRecord],
    current_latest_methods: Optional[Dict[str, _MethodRecord]],
) -> None:
    for crec in ctx.class_records:
        if crec.is_test_class or crec.is_testcase_lineage:
            crec.is_active = False
        for mrec in crec.methods:
            mrec.is_method_active = False
    ctx.active_test_class_by_name.clear()
    ctx.active_verified_testcase_classes.clear()
    if current_cls_rec is not None:
        current_cls_rec.is_active = False
        for mrec in current_cls_rec.methods:
            mrec.is_method_active = False
    if current_latest_methods is not None:
        current_latest_methods.clear()


def _taint_unittest_discovery(
    ctx: _MutationScanContext,
    current_cls_rec: Optional[_ClassRecord],
    current_latest_methods: Optional[Dict[str, _MethodRecord]],
) -> None:
    ctx.file_discovery_tainted = True
    ctx.unittest_mod_aliases.clear()
    ctx.unittest_case_mod_aliases.clear()
    ctx.testcase_cls_aliases.clear()
    ctx.active_verified_testcase_classes.clear()
    _deactivate_all_defined_tests(ctx, current_cls_rec, current_latest_methods)


def _deactivate_mutated_attr(
    ctx: _MutationScanContext,
    target_classes: Set[str],
    attr_name: str,
    current_cls_rec: Optional[_ClassRecord],
    current_latest_methods: Optional[Dict[str, _MethodRecord]],
) -> None:
    if target_classes:
        classes_to_deactivate: Set[str] = set()
        for tcls in target_classes:
            for crec in ctx.class_records:
                if crec.name != tcls:
                    continue
                if attr_name.startswith("test"):
                    for mrec in crec.methods:
                        if mrec.method_name == attr_name:
                            mrec.is_method_active = False
                    if (
                        current_cls_rec is crec
                        and current_latest_methods is not None
                    ):
                        current_latest_methods.pop(attr_name, None)
                    for sub_rec in ctx.class_records:
                        if tcls in sub_rec.local_bases:
                            for sub_m in sub_rec.methods:
                                if sub_m.method_name == attr_name:
                                    sub_m.is_method_active = False
                            if not any(
                                sub_m.method_name == attr_name
                                for sub_m in sub_rec.methods
                            ):
                                classes_to_deactivate.add(sub_rec.name)
                else:
                    classes_to_deactivate.add(tcls)
        if classes_to_deactivate:
            _deactivate_class_and_descendants(ctx, classes_to_deactivate)
        return

    matched_any = False
    for crec in ctx.class_records:
        for mrec in crec.methods:
            if mrec.method_name == attr_name:
                mrec.is_method_active = False
                matched_any = True
                if (
                    current_cls_rec is crec
                    and current_latest_methods is not None
                ):
                    current_latest_methods.pop(attr_name, None)
    if not matched_any:
        _deactivate_all_defined_tests(ctx, current_cls_rec, current_latest_methods)


def _record_rhs_aliases(
    target_names: Sequence[str],
    rhs: Optional[ast.AST],
    ctx: _MutationScanContext,
    *,
    in_class_scope: bool = False,
) -> None:
    if rhs is None or not target_names:
        return
    ref_tclasses = _referenced_test_classes(rhs, ctx)
    ref_tmethods = (
        _referenced_test_methods_in_class(rhs, ctx) if in_class_scope else set()
    )
    is_ns_dict = _is_namespace_dict_expr(rhs, ctx)
    is_ns_func = _is_namespace_func_expr(rhs, ctx)
    is_mut_call = _is_mutator_callable_expr(rhs, ctx)
    for tname in target_names:
        if ref_tclasses:
            ctx.test_class_aliases.setdefault(tname, set()).update(ref_tclasses)
        if ref_tmethods:
            ctx.test_method_aliases.setdefault(tname, set()).update(ref_tmethods)
        if is_ns_dict:
            ctx.namespace_dict_aliases.add(tname)
        if is_ns_func:
            ctx.ns_func_aliases.add(tname)
        if is_mut_call:
            ctx.mutator_call_aliases.add(tname)


def _scan_called_local_function(
    fn_node: ast.AST,
    ctx: _MutationScanContext,
    current_cls_rec: Optional[_ClassRecord],
    current_latest_methods: Optional[Dict[str, _MethodRecord]],
) -> None:
    if not isinstance(fn_node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        return
    for sub_node in ast.walk(fn_node):
        if isinstance(sub_node, (ast.Global, ast.Nonlocal)):
            for gname in sub_node.names:
                if (
                    gname in ctx.all_file_test_class_names
                    or gname in _MODULE_DISCOVERY_HOOKS
                    or gname in _MODULE_LIFECYCLE_FUNCS
                    or gname.startswith("test")
                    or gname in ctx.unittest_mod_aliases
                    or gname in ctx.unittest_case_mod_aliases
                    or gname in ctx.testcase_cls_aliases
                    or gname in ctx.active_verified_testcase_classes
                ):
                    ctx.findings.append(
                        Finding(
                            code="BDD-DYNAMIC-TEST-MUTATION",
                            path=ctx.rel_path,
                            line=getattr(sub_node, "lineno", fn_node.lineno),
                            message=(
                                f"called helper {fn_node.name} mutates outer test "
                                f"binding {gname!r}"
                            ),
                        )
                    )
                    _taint_unittest_discovery(
                        ctx, current_cls_rec, current_latest_methods
                    )
    for body_stmt in fn_node.body:
        _scan_stmt_mutations(
            body_stmt, ctx, current_cls_rec, current_latest_methods
        )


def _scan_exprs_mutations(
    exprs: Sequence[Optional[ast.AST]],
    ctx: _MutationScanContext,
    current_cls_rec: Optional[_ClassRecord],
    current_latest_methods: Optional[Dict[str, _MethodRecord]],
    fallback_line: int,
) -> None:
    nodes: List[ast.AST] = []
    for expr in exprs:
        _collect_expr_nodes_in_scope(expr, nodes, enter_iife_lambda=True)

    in_class_scope = current_cls_rec is not None

    for node in nodes:
        line_no = getattr(node, "lineno", fallback_line)
        if _is_skip_expr_or_call(node, ctx):
            ctx.findings.append(
                Finding(
                    code="BDD-SKIPPED-TEST-DEF",
                    path=ctx.rel_path,
                    line=line_no,
                    message="unittest skip invoked or referenced in test definition scope",
                )
            )
            if current_cls_rec is not None:
                _deactivate_class_and_descendants(ctx, {current_cls_rec.name})
                if current_latest_methods is not None:
                    current_latest_methods.clear()
            else:
                _taint_unittest_discovery(ctx, None, None)
            continue

        if isinstance(node, ast.NamedExpr) and isinstance(node.target, ast.Name):
            _record_rhs_aliases(
                [node.target.id],
                node.value,
                ctx,
                in_class_scope=in_class_scope,
            )

        elif isinstance(node, ast.Attribute) and isinstance(
            node.ctx, (ast.Store, ast.Del)
        ):
            target_classes = _referenced_test_classes(node.value, ctx)
            target_methods = (
                _referenced_test_methods_in_class(node.value, ctx)
                if in_class_scope
                else set()
            )
            touches_unittest_alias = _expr_references_unittest_aliases(
                node.value, ctx
            )

            if node.attr in _TESTCASE_SKIP_ATTRS or node.attr == "_outcome":
                ctx.findings.append(
                    Finding(
                        code="BDD-SKIPPED-TEST-DEF",
                        path=ctx.rel_path,
                        line=line_no,
                        message=(
                            f"unittest skip attribute {node.attr!r} mutated on "
                            f"test target"
                        ),
                    )
                )
                if touches_unittest_alias:
                    _taint_unittest_discovery(
                        ctx, current_cls_rec, current_latest_methods
                    )
                elif (
                    isinstance(node.value, ast.Attribute)
                    and node.value.attr.startswith("test")
                    and _referenced_test_classes(node.value.value, ctx)
                ):
                    _deactivate_mutated_attr(
                        ctx,
                        _referenced_test_classes(node.value.value, ctx),
                        node.value.attr,
                        current_cls_rec,
                        current_latest_methods,
                    )
                elif current_cls_rec is not None and target_methods:
                    for tm in target_methods:
                        for mrec in current_cls_rec.methods:
                            if mrec.method_name == tm:
                                mrec.is_method_active = False
                        if current_latest_methods is not None:
                            current_latest_methods.pop(tm, None)
                elif target_classes:
                    _deactivate_class_and_descendants(ctx, target_classes)
                elif current_cls_rec is not None:
                    _deactivate_class_and_descendants(ctx, {current_cls_rec.name})
                else:
                    _taint_unittest_discovery(ctx, None, None)
            elif touches_unittest_alias:
                ctx.findings.append(
                    Finding(
                        code="BDD-DYNAMIC-TEST-MUTATION",
                        path=ctx.rel_path,
                        line=line_no,
                        message=(
                            f"unittest or TestCase alias attribute {node.attr!r} "
                            f"mutated or deleted"
                        ),
                    )
                )
                _taint_unittest_discovery(
                    ctx, current_cls_rec, current_latest_methods
                )
            elif current_cls_rec is not None and target_methods:
                ctx.findings.append(
                    Finding(
                        code="BDD-MUTATED-TEST-ATTR",
                        path=ctx.rel_path,
                        line=line_no,
                        message=(
                            f"test method attribute {node.attr!r} mutated or "
                            f"deleted in class body"
                        ),
                    )
                )
                for tm in target_methods:
                    for mrec in current_cls_rec.methods:
                        if mrec.method_name == tm:
                            mrec.is_method_active = False
                    if current_latest_methods is not None:
                        current_latest_methods.pop(tm, None)
            elif node.attr.startswith("test") or bool(target_classes):
                ctx.findings.append(
                    Finding(
                        code="BDD-MUTATED-TEST-ATTR",
                        path=ctx.rel_path,
                        line=line_no,
                        message=(
                            f"test attribute {node.attr!r} mutated or deleted via "
                            f"attribute access"
                        ),
                    )
                )
                _deactivate_mutated_attr(
                    ctx,
                    target_classes,
                    node.attr,
                    current_cls_rec,
                    current_latest_methods,
                )

        elif isinstance(node, ast.Subscript) and isinstance(
            node.ctx, (ast.Store, ast.Del)
        ):
            if _is_namespace_dict_expr(node.value, ctx) or _is_sys_modules_expr(
                node.value
            ):
                ctx.findings.append(
                    Finding(
                        code="BDD-DYNAMIC-TEST-MUTATION",
                        path=ctx.rel_path,
                        line=line_no,
                        message="dynamic namespace dictionary subscript mutation in test scope",
                    )
                )
                if current_cls_rec is None:
                    _taint_unittest_discovery(ctx, None, None)
                else:
                    _deactivate_all_defined_tests(
                        ctx, current_cls_rec, current_latest_methods
                    )

        elif isinstance(node, ast.Call):
            if _is_mutator_callable_expr(node.func, ctx):
                ctx.findings.append(
                    Finding(
                        code="BDD-DYNAMIC-TEST-MUTATION",
                        path=ctx.rel_path,
                        line=line_no,
                        message="dynamic attribute or namespace mutation call in test scope",
                    )
                )
                if current_cls_rec is None:
                    _taint_unittest_discovery(ctx, None, None)
                else:
                    _deactivate_all_defined_tests(
                        ctx, current_cls_rec, current_latest_methods
                    )
                continue

            arg_exprs: List[ast.AST] = []
            for arg in node.args:
                arg_exprs.append(arg.value if isinstance(arg, ast.Starred) else arg)
            for kw in node.keywords:
                arg_exprs.append(kw.value)
            if any(
                _is_namespace_dict_expr(a, ctx) or _is_sys_modules_expr(a)
                for a in arg_exprs
            ):
                ctx.findings.append(
                    Finding(
                        code="BDD-DYNAMIC-TEST-MUTATION",
                        path=ctx.rel_path,
                        line=line_no,
                        message="namespace dictionary passed to call in test scope",
                    )
                )
                if current_cls_rec is None:
                    _taint_unittest_discovery(ctx, None, None)
                else:
                    _deactivate_all_defined_tests(
                        ctx, current_cls_rec, current_latest_methods
                    )
                continue

            if isinstance(node.func, ast.Name):
                local_fn = ctx.local_functions.get(node.func.id)
                if local_fn is not None and id(local_fn) not in ctx.visited_func_ids:
                    ctx.visited_func_ids.add(id(local_fn))
                    _scan_called_local_function(
                        local_fn, ctx, current_cls_rec, current_latest_methods
                    )


def _scan_stmt_mutations(
    stmt: ast.stmt,
    ctx: _MutationScanContext,
    current_cls_rec: Optional[_ClassRecord],
    current_latest_methods: Optional[Dict[str, _MethodRecord]],
) -> None:
    line_no = getattr(stmt, "lineno", 0)

    if isinstance(stmt, ast.ImportFrom):
        for alias in stmt.names:
            bname = alias.asname if alias.asname else alias.name
            if alias.name in _DYNAMIC_MUTATOR_CALL_NAMES or alias.name == "getattr":
                ctx.mutator_call_aliases.add(bname)
            elif alias.name in _NAMESPACE_FUNC_NAMES:
                ctx.ns_func_aliases.add(bname)
            elif (
                alias.name == "*"
                and current_cls_rec is None
                and ctx.active_test_class_by_name
            ):
                ctx.findings.append(
                    Finding(
                        code="BDD-DYNAMIC-TEST-MUTATION",
                        path=ctx.rel_path,
                        line=line_no,
                        message=(
                            "wildcard import after test class definition may "
                            "overwrite test classes"
                        ),
                    )
                )
                _deactivate_all_defined_tests(ctx, None, None)
        return

    if isinstance(stmt, ast.Assign):
        t_names: List[str] = []
        for tgt in stmt.targets:
            t_names.extend(_extract_target_names(tgt))
        _record_rhs_aliases(
            t_names,
            stmt.value,
            ctx,
            in_class_scope=(current_cls_rec is not None),
        )
        _scan_exprs_mutations(
            [stmt.value, *stmt.targets],
            ctx,
            current_cls_rec,
            current_latest_methods,
            line_no,
        )
        return

    if isinstance(stmt, ast.AnnAssign):
        if stmt.value is not None:
            _record_rhs_aliases(
                _extract_target_names(stmt.target),
                stmt.value,
                ctx,
                in_class_scope=(current_cls_rec is not None),
            )
            _scan_exprs_mutations(
                [stmt.value, stmt.target, stmt.annotation],
                ctx,
                current_cls_rec,
                current_latest_methods,
                line_no,
            )
        else:
            _scan_exprs_mutations(
                [stmt.annotation],
                ctx,
                current_cls_rec,
                current_latest_methods,
                line_no,
            )
        return

    if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
        ctx.local_functions[stmt.name] = stmt
        _scan_exprs_mutations(
            _iter_def_header_exprs(stmt),
            ctx,
            current_cls_rec,
            current_latest_methods,
            line_no,
        )
        return

    if isinstance(stmt, ast.ClassDef):
        _scan_exprs_mutations(
            _iter_def_header_exprs(stmt),
            ctx,
            current_cls_rec,
            current_latest_methods,
            line_no,
        )
        for sub in stmt.body:
            _scan_stmt_mutations(sub, ctx, None, None)
        return

    if isinstance(stmt, ast.If):
        _scan_exprs_mutations(
            [stmt.test], ctx, current_cls_rec, current_latest_methods, line_no
        )
        for sub in stmt.body:
            _scan_stmt_mutations(
                sub, ctx, current_cls_rec, current_latest_methods
            )
        for sub in stmt.orelse:
            _scan_stmt_mutations(
                sub, ctx, current_cls_rec, current_latest_methods
            )
        return

    if isinstance(stmt, (ast.For, ast.AsyncFor)):
        _scan_exprs_mutations(
            [stmt.iter, stmt.target],
            ctx,
            current_cls_rec,
            current_latest_methods,
            line_no,
        )
        for sub in stmt.body:
            _scan_stmt_mutations(
                sub, ctx, current_cls_rec, current_latest_methods
            )
        for sub in stmt.orelse:
            _scan_stmt_mutations(
                sub, ctx, current_cls_rec, current_latest_methods
            )
        return

    if isinstance(stmt, ast.While):
        _scan_exprs_mutations(
            [stmt.test], ctx, current_cls_rec, current_latest_methods, line_no
        )
        for sub in stmt.body:
            _scan_stmt_mutations(
                sub, ctx, current_cls_rec, current_latest_methods
            )
        for sub in stmt.orelse:
            _scan_stmt_mutations(
                sub, ctx, current_cls_rec, current_latest_methods
            )
        return

    if isinstance(stmt, (ast.With, ast.AsyncWith)):
        for wi in stmt.items:
            _scan_exprs_mutations(
                [wi.context_expr, wi.optional_vars],
                ctx,
                current_cls_rec,
                current_latest_methods,
                line_no,
            )
        for sub in stmt.body:
            _scan_stmt_mutations(
                sub, ctx, current_cls_rec, current_latest_methods
            )
        return

    if isinstance(stmt, ast.Try) or (
        _AST_TRY_STAR is not None and isinstance(stmt, _AST_TRY_STAR)
    ):
        for sub in stmt.body:
            _scan_stmt_mutations(
                sub, ctx, current_cls_rec, current_latest_methods
            )
        for handler in stmt.handlers:
            h_line = getattr(handler, "lineno", line_no)
            _scan_exprs_mutations(
                [handler.type],
                ctx,
                current_cls_rec,
                current_latest_methods,
                h_line,
            )
            for sub in handler.body:
                _scan_stmt_mutations(
                    sub, ctx, current_cls_rec, current_latest_methods
                )
        for sub in stmt.orelse:
            _scan_stmt_mutations(
                sub, ctx, current_cls_rec, current_latest_methods
            )
        for sub in stmt.finalbody:
            _scan_stmt_mutations(
                sub, ctx, current_cls_rec, current_latest_methods
            )
        return

    if _AST_MATCH is not None and isinstance(stmt, _AST_MATCH):
        _scan_exprs_mutations(
            [stmt.subject], ctx, current_cls_rec, current_latest_methods, line_no
        )
        for case in stmt.cases:
            c_line = getattr(case.pattern, "lineno", line_no)
            _scan_exprs_mutations(
                [case.guard],
                ctx,
                current_cls_rec,
                current_latest_methods,
                c_line,
            )
            for sub in case.body:
                _scan_stmt_mutations(
                    sub, ctx, current_cls_rec, current_latest_methods
                )
        return

    child_exprs = [
        child for child in ast.iter_child_nodes(stmt) if isinstance(child, ast.expr)
    ]
    if child_exprs:
        _scan_exprs_mutations(
            child_exprs, ctx, current_cls_rec, current_latest_methods, line_no
        )


def _find_own_scope_yield_line(fn_node: ast.AST) -> Optional[int]:
    def _scan_expr_for_yield(expr: Optional[ast.AST]) -> Optional[int]:
        if expr is None:
            return None
        if isinstance(expr, (ast.Yield, ast.YieldFrom)):
            return getattr(expr, "lineno", getattr(fn_node, "lineno", 0))
        if isinstance(expr, ast.Lambda):
            for d_expr in expr.args.defaults:
                hit = _scan_expr_for_yield(d_expr)
                if hit is not None:
                    return hit
            for kw_expr in expr.args.kw_defaults:
                hit = _scan_expr_for_yield(kw_expr)
                if hit is not None:
                    return hit
            return None
        if isinstance(expr, ast.GeneratorExp):
            if expr.generators:
                return _scan_expr_for_yield(expr.generators[0].iter)
            return None
        for child in ast.iter_child_nodes(expr):
            hit = _scan_expr_for_yield(child)
            if hit is not None:
                return hit
        return None

    def _scan_stmt_for_yield(stmt_node: ast.AST) -> Optional[int]:
        if isinstance(
            stmt_node,
            (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef),
        ):
            for hdr_expr in _iter_def_header_exprs(stmt_node):
                hit = _scan_expr_for_yield(hdr_expr)
                if hit is not None:
                    return hit
            return None
        if isinstance(stmt_node, ast.expr):
            return _scan_expr_for_yield(stmt_node)
        for child in ast.iter_child_nodes(stmt_node):
            hit = _scan_stmt_for_yield(child)
            if hit is not None:
                return hit
        return None

    if not isinstance(fn_node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        return None
    for body_stmt in fn_node.body:
        hit = _scan_stmt_for_yield(body_stmt)
        if hit is not None:
            return hit
    return None


def _stmt_start_line(stmt: ast.stmt) -> int:
    if isinstance(
        stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
    ) and stmt.decorator_list:
        return min([stmt.lineno] + [d.lineno for d in stmt.decorator_list])
    return stmt.lineno


def _build_kw_lines_by_col(
    tokens: Sequence[tokenize.TokenInfo],
) -> Dict[Tuple[int, str], List[int]]:
    mapping: Dict[Tuple[int, str], List[int]] = {}
    for tok in tokens:
        if tok.type == tokenize.NAME and tok.string in ("else", "finally"):
            key = (tok.start[1], tok.string)
            mapping.setdefault(key, []).append(tok.start[0])
    return mapping


def _find_clause_kw_line(
    kw_lines_by_col: Dict[Tuple[int, str], List[int]],
    col_offset: int,
    kw: str,
    min_line: int,
    max_line: int,
    fallback_line: int,
) -> int:
    for ln in kw_lines_by_col.get((col_offset, kw), ()):
        if min_line <= ln <= max_line:
            return ln
    return fallback_line


def _is_static_empty_iterable(expr: Optional[ast.AST]) -> bool:
    if expr is None:
        return False
    if isinstance(expr, (ast.Tuple, ast.List, ast.Set)):
        if not expr.elts:
            return True
        return all(
            isinstance(e, ast.Starred) and _is_static_empty_iterable(e.value)
            for e in expr.elts
        )
    if isinstance(expr, ast.Dict):
        return len(expr.keys) == 0
    if isinstance(expr, ast.Constant) and expr.value in ("", b""):
        return True
    if (
        isinstance(expr, ast.Call)
        and isinstance(expr.func, ast.Name)
        and expr.func.id == "range"
        and not expr.keywords
        and len(expr.args) == 1
        and isinstance(expr.args[0], ast.Constant)
        and type(expr.args[0].value) is int
        and expr.args[0].value <= 0
    ):
        return True
    return False


def _is_static_nonempty_iterable(expr: Optional[ast.AST]) -> bool:
    if expr is None:
        return False
    if isinstance(expr, (ast.Tuple, ast.List, ast.Set)):
        return any(
            (not isinstance(e, ast.Starred))
            or _is_static_nonempty_iterable(e.value)
            for e in expr.elts
        )
    if isinstance(expr, ast.Dict):
        return any(
            k is not None or _is_static_nonempty_iterable(v)
            for k, v in zip(expr.keys, expr.values)
        )
    if isinstance(expr, ast.Constant) and isinstance(expr.value, (str, bytes)):
        return len(expr.value) > 0
    if (
        isinstance(expr, ast.Call)
        and isinstance(expr.func, ast.Name)
        and expr.func.id == "range"
        and not expr.keywords
        and 1 <= len(expr.args) <= 3
    ):
        int_args: List[int] = []
        for a in expr.args:
            if isinstance(a, ast.Constant) and type(a.value) is int:
                int_args.append(a.value)
            else:
                return False
        if len(int_args) == 1:
            return int_args[0] > 0
        if len(int_args) == 2:
            return int_args[0] < int_args[1]
        step = int_args[2]
        if step > 0:
            return int_args[0] < int_args[1]
        if step < 0:
            return int_args[0] > int_args[1]
        return False
    return False


_HASHABLE_CONST_TYPES = (
    type(None),
    bool,
    int,
    float,
    complex,
    str,
    bytes,
    type(Ellipsis),
)

_NON_SUPPRESSING_WITH_CALL_NAMES = frozenset(
    {
        "subTest",
        "TemporaryDirectory",
        "NamedTemporaryFile",
        "SpooledTemporaryFile",
        "nullcontext",
        "closing",
        "redirect_stdout",
        "redirect_stderr",
        "open",
        "patch",
    }
)
_NON_SUPPRESSING_PATCH_SUBMETHODS = frozenset({"object", "dict", "multiple"})


def _is_hashable_const_value(val: object) -> bool:
    if isinstance(val, _HASHABLE_CONST_TYPES):
        return True
    if isinstance(val, tuple):
        return all(_is_hashable_const_value(item) for item in val)
    return False


def _eval_static_const(expr: Optional[ast.AST]) -> Tuple[bool, object]:
    if expr is None:
        return (False, None)
    if isinstance(expr, ast.Constant):
        if isinstance(expr.value, _HASHABLE_CONST_TYPES):
            return (True, expr.value)
        return (False, None)
    if isinstance(expr, ast.Tuple) and isinstance(expr.ctx, ast.Load):
        items: List[object] = []
        for elt in expr.elts:
            if isinstance(elt, ast.Starred):
                ok_s, s_val = _eval_static_const(elt.value)
                if not ok_s or not isinstance(s_val, (tuple, str, bytes)):
                    return (False, None)
                if len(items) + len(s_val) > 256:
                    return (False, None)
                items.extend(s_val)
            else:
                ok_e, e_val = _eval_static_const(elt)
                if not ok_e or len(items) >= 256:
                    return (False, None)
                items.append(e_val)
        return (True, tuple(items))
    if isinstance(expr, ast.UnaryOp):
        if isinstance(expr.op, ast.Not):
            ok_o, o_val = _eval_static_const(expr.operand)
            if ok_o:
                return (True, not bool(o_val))
            return (False, None)
        if isinstance(expr.op, (ast.UAdd, ast.USub, ast.Invert)):
            ok_o, o_val = _eval_static_const(expr.operand)
            if not ok_o:
                return (False, None)
            try:
                if isinstance(expr.op, ast.UAdd) and isinstance(
                    o_val, (int, float, complex, bool)
                ):
                    return (True, +o_val)
                if isinstance(expr.op, ast.USub) and isinstance(
                    o_val, (int, float, complex, bool)
                ):
                    return (True, -o_val)
                if isinstance(expr.op, ast.Invert) and isinstance(
                    o_val, (int, bool)
                ):
                    return (True, ~int(o_val))
            except Exception:
                return (False, None)
        return (False, None)
    if isinstance(expr, ast.BinOp):
        ok_l, lv = _eval_static_const(expr.left)
        if not ok_l:
            return (False, None)
        ok_r, rv = _eval_static_const(expr.right)
        if not ok_r:
            return (False, None)
        num_types = (int, float, complex, bool)
        real_types = (int, float, bool)
        try:
            if isinstance(expr.op, ast.Add):
                if isinstance(lv, num_types) and isinstance(rv, num_types):
                    return (True, lv + rv)  # type: ignore[operator]
                if (
                    isinstance(lv, str)
                    and isinstance(rv, str)
                    and len(lv) + len(rv) <= 4096
                ):
                    return (True, lv + rv)
                if (
                    isinstance(lv, bytes)
                    and isinstance(rv, bytes)
                    and len(lv) + len(rv) <= 4096
                ):
                    return (True, lv + rv)
                if (
                    isinstance(lv, tuple)
                    and isinstance(rv, tuple)
                    and len(lv) + len(rv) <= 256
                ):
                    return (True, lv + rv)
            elif isinstance(expr.op, ast.Sub):
                if isinstance(lv, num_types) and isinstance(rv, num_types):
                    return (True, lv - rv)  # type: ignore[operator]
            elif isinstance(expr.op, ast.Mult):
                if isinstance(lv, num_types) and isinstance(rv, num_types):
                    return (True, lv * rv)  # type: ignore[operator]
                if isinstance(lv, (str, bytes, tuple)) and isinstance(
                    rv, (int, bool)
                ):
                    limit = 256 if isinstance(lv, tuple) else 4096
                    if max(0, int(rv)) * len(lv) <= limit:
                        return (True, lv * int(rv))
                if isinstance(rv, (str, bytes, tuple)) and isinstance(
                    lv, (int, bool)
                ):
                    limit = 256 if isinstance(rv, tuple) else 4096
                    if max(0, int(lv)) * len(rv) <= limit:
                        return (True, int(lv) * rv)
            elif isinstance(expr.op, ast.Div):
                if (
                    isinstance(lv, num_types)
                    and isinstance(rv, num_types)
                    and rv != 0
                ):
                    return (True, lv / rv)  # type: ignore[operator]
            elif isinstance(expr.op, ast.FloorDiv):
                if (
                    isinstance(lv, real_types)
                    and isinstance(rv, real_types)
                    and rv != 0
                ):
                    return (True, lv // rv)
            elif isinstance(expr.op, ast.Mod):
                if (
                    isinstance(lv, real_types)
                    and isinstance(rv, real_types)
                    and rv != 0
                ):
                    return (True, lv % rv)
            elif isinstance(expr.op, ast.Pow):
                if isinstance(lv, (int, bool)) and isinstance(rv, (int, bool)):
                    iv_l = int(lv)
                    iv_r = int(rv)
                    if (
                        abs(iv_r) <= 64
                        and max(1, abs(iv_l).bit_length()) * max(1, abs(iv_r))
                        <= 1024
                        and not (iv_l == 0 and iv_r < 0)
                    ):
                        return (True, lv ** rv)
                elif isinstance(lv, num_types) and isinstance(rv, num_types):
                    return (True, lv ** rv)  # type: ignore[operator]
            elif isinstance(expr.op, ast.LShift):
                if (
                    isinstance(lv, (int, bool))
                    and isinstance(rv, (int, bool))
                    and 0 <= int(rv) <= 256
                    and abs(int(lv)).bit_length() <= 1024
                ):
                    return (True, int(lv) << int(rv))
            elif isinstance(expr.op, ast.RShift):
                if (
                    isinstance(lv, (int, bool))
                    and isinstance(rv, (int, bool))
                    and 0 <= int(rv) <= 256
                ):
                    return (True, int(lv) >> int(rv))
            elif isinstance(expr.op, ast.BitOr):
                if isinstance(lv, (int, bool)) and isinstance(rv, (int, bool)):
                    return (True, lv | rv)
            elif isinstance(expr.op, ast.BitXor):
                if isinstance(lv, (int, bool)) and isinstance(rv, (int, bool)):
                    return (True, lv ^ rv)
            elif isinstance(expr.op, ast.BitAnd):
                if isinstance(lv, (int, bool)) and isinstance(rv, (int, bool)):
                    return (True, lv & rv)
        except Exception:
            return (False, None)
        return (False, None)
    if isinstance(expr, ast.BoolOp):
        last_val: object = None
        for v in expr.values:
            ok_v, v_val = _eval_static_const(v)
            if not ok_v:
                return (False, None)
            last_val = v_val
            if isinstance(expr.op, ast.Or) and bool(v_val):
                return (True, v_val)
            if isinstance(expr.op, ast.And) and not bool(v_val):
                return (True, v_val)
        return (True, last_val) if expr.values else (False, None)
    if isinstance(expr, ast.IfExp):
        ok_t, t_val = _eval_static_const(expr.test)
        if not ok_t:
            return (False, None)
        branch = expr.body if bool(t_val) else expr.orelse
        return _eval_static_const(branch)
    if isinstance(expr, ast.Compare):
        cmp_res = _eval_static_compare(expr)
        if cmp_res is not None:
            return (True, cmp_res)
        return (False, None)
    if isinstance(expr, ast.NamedExpr):
        if isinstance(expr.target, ast.Name):
            return _eval_static_const(expr.value)
        return (False, None)
    if isinstance(expr, ast.JoinedStr):
        parts: List[str] = []
        total_len = 0
        for part in expr.values:
            if isinstance(part, ast.Constant) and isinstance(part.value, str):
                piece = part.value
            elif (
                isinstance(part, ast.FormattedValue)
                and part.format_spec is None
            ):
                ok_fv, fv_val = _eval_static_const(part.value)
                if not ok_fv:
                    return (False, None)
                try:
                    if part.conversion == 115:
                        piece = str(fv_val)
                    elif part.conversion == 114:
                        piece = repr(fv_val)
                    elif part.conversion == 97:
                        piece = ascii(fv_val)
                    elif part.conversion == -1:
                        piece = format(fv_val)
                    else:
                        return (False, None)
                except Exception:
                    return (False, None)
            else:
                return (False, None)
            total_len += len(piece)
            if total_len > 4096:
                return (False, None)
            parts.append(piece)
        return (True, "".join(parts))
    return (False, None)


def _is_hashable_nonraising_expr(expr: Optional[ast.AST]) -> bool:
    if expr is None:
        return False
    if isinstance(expr, ast.Constant):
        return isinstance(expr.value, _HASHABLE_CONST_TYPES)
    if isinstance(expr, ast.Tuple):
        return all(
            not isinstance(elt, ast.Starred)
            and _is_hashable_nonraising_expr(elt)
            for elt in expr.elts
        )
    ok, val = _eval_static_const(expr)
    return ok and _is_hashable_const_value(val)


def _expr_may_raise(expr: Optional[ast.AST]) -> bool:
    if expr is None or isinstance(expr, ast.Constant):
        return False
    if _eval_static_const(expr)[0]:
        return False
    if isinstance(expr, (ast.Tuple, ast.List)) and isinstance(
        expr.ctx, ast.Load
    ):
        for elt in expr.elts:
            if isinstance(elt, ast.Starred):
                if not _is_nonraising_sync_iterable(elt.value):
                    return True
            elif _expr_may_raise(elt):
                return True
        return False
    if isinstance(expr, ast.Set):
        if all(
            not isinstance(elt, ast.Starred)
            and _is_hashable_nonraising_expr(elt)
            for elt in expr.elts
        ):
            return False
        return True
    if isinstance(expr, ast.Dict):
        if all(
            k is not None
            and _is_hashable_nonraising_expr(k)
            and not _expr_may_raise(v)
            for k, v in zip(expr.keys, expr.values)
        ):
            return False
        return True
    if isinstance(expr, ast.Lambda):
        if any(_expr_may_raise(d) for d in expr.args.defaults):
            return True
        if any(
            d is not None and _expr_may_raise(d)
            for d in expr.args.kw_defaults
        ):
            return True
        return False
    if isinstance(expr, ast.UnaryOp):
        if isinstance(expr.op, ast.Not):
            if (
                not _expr_may_raise(expr.operand)
                and _eval_static_truthiness(expr.operand) is not None
            ):
                return False
            return True
        if (
            isinstance(expr.op, (ast.UAdd, ast.USub, ast.Invert))
            and isinstance(expr.operand, ast.Constant)
            and _eval_static_truthiness(expr) is not None
        ):
            return False
        return True
    if isinstance(expr, ast.BoolOp):
        for v in expr.values:
            if _expr_may_raise(v):
                return True
            tv = _eval_static_truthiness(v)
            if tv is None:
                return True
            if isinstance(expr.op, ast.Or) and tv is True:
                return False
            if isinstance(expr.op, ast.And) and tv is False:
                return False
        return False
    if isinstance(expr, ast.IfExp):
        if _expr_may_raise(expr.test):
            return True
        cond = _eval_static_truthiness(expr.test)
        if cond is True:
            return _expr_may_raise(expr.body)
        if cond is False:
            return _expr_may_raise(expr.orelse)
        return _expr_may_raise(expr.body) or _expr_may_raise(expr.orelse)
    if isinstance(expr, ast.Compare):
        return _eval_static_compare(expr) is None
    if isinstance(expr, ast.NamedExpr):
        if isinstance(expr.target, ast.Name):
            return _expr_may_raise(expr.value)
        return True
    if isinstance(expr, ast.JoinedStr):
        if all(
            isinstance(part, ast.Constant)
            or (
                isinstance(part, ast.FormattedValue)
                and part.format_spec is None
                and isinstance(part.value, ast.Constant)
            )
            for part in expr.values
        ):
            return False
        return True
    return True


def _is_nonraising_sync_iterable(expr: Optional[ast.AST]) -> bool:
    if isinstance(expr, ast.Constant):
        return isinstance(expr.value, (str, bytes))
    if isinstance(expr, (ast.Tuple, ast.List)) and isinstance(
        expr.ctx, ast.Load
    ):
        return not _expr_may_raise(expr)
    if isinstance(expr, (ast.Set, ast.Dict)):
        return not _expr_may_raise(expr)
    return False


def _with_item_may_suppress_on_pass(context_expr: ast.AST) -> bool:
    if isinstance(context_expr, ast.Call):
        func = context_expr.func
        if (
            isinstance(func, ast.Name)
            and func.id in _NON_SUPPRESSING_WITH_CALL_NAMES
        ):
            return False
        if isinstance(func, ast.Attribute):
            if func.attr in _NON_SUPPRESSING_WITH_CALL_NAMES:
                return False
            if func.attr in _NON_SUPPRESSING_PATCH_SUBMETHODS and (
                (isinstance(func.value, ast.Name) and func.value.id == "patch")
                or (
                    isinstance(func.value, ast.Attribute)
                    and func.value.attr == "patch"
                )
            ):
                return False
    return True


def _is_irrefutable_match_pattern(pattern: Optional[ast.AST]) -> bool:
    if pattern is None:
        return False
    if _AST_MATCH_AS is not None and isinstance(pattern, _AST_MATCH_AS):
        if pattern.pattern is None:
            return True
        return _is_irrefutable_match_pattern(pattern.pattern)
    if _AST_MATCH_OR is not None and isinstance(pattern, _AST_MATCH_OR):
        return any(_is_irrefutable_match_pattern(p) for p in pattern.patterns)
    return False


def _eval_static_compare(expr: ast.Compare) -> Optional[bool]:
    ok_l, cur_val = _eval_static_const(expr.left)
    if not ok_l:
        return None
    for op, comp in zip(expr.ops, expr.comparators):
        ok_r, nxt_val = _eval_static_const(comp)
        if not ok_r:
            return None
        try:
            if isinstance(op, ast.Eq):
                ok = bool(cur_val == nxt_val)
            elif isinstance(op, ast.NotEq):
                ok = bool(cur_val != nxt_val)
            elif isinstance(op, ast.Lt):
                ok = bool(cur_val < nxt_val)  # type: ignore[operator]
            elif isinstance(op, ast.LtE):
                ok = bool(cur_val <= nxt_val)  # type: ignore[operator]
            elif isinstance(op, ast.Gt):
                ok = bool(cur_val > nxt_val)  # type: ignore[operator]
            elif isinstance(op, ast.GtE):
                ok = bool(cur_val >= nxt_val)  # type: ignore[operator]
            elif isinstance(op, ast.Is):
                if cur_val is None or nxt_val is None or isinstance(
                    cur_val, bool
                ) or isinstance(nxt_val, bool):
                    ok = cur_val is nxt_val
                else:
                    return None
            elif isinstance(op, ast.IsNot):
                if cur_val is None or nxt_val is None or isinstance(
                    cur_val, bool
                ) or isinstance(nxt_val, bool):
                    ok = cur_val is not nxt_val
                else:
                    return None
            elif isinstance(op, ast.In):
                ok = bool(cur_val in nxt_val)  # type: ignore[operator]
            elif isinstance(op, ast.NotIn):
                ok = bool(cur_val not in nxt_val)  # type: ignore[operator]
            else:
                return None
        except Exception:
            return None
        if not ok:
            return False
        cur_val = nxt_val
    return True


def _eval_static_truthiness(expr: Optional[ast.AST]) -> Optional[bool]:
    if expr is None:
        return None
    if isinstance(expr, ast.Constant):
        return bool(expr.value)
    ok_c, c_val = _eval_static_const(expr)
    if ok_c:
        return bool(c_val)
    if isinstance(expr, ast.Lambda):
        return True
    if isinstance(expr, (ast.Tuple, ast.List, ast.Set)):
        if len(expr.elts) == 0:
            return False
        if any(not isinstance(e, ast.Starred) for e in expr.elts):
            return True
        if _is_static_empty_iterable(expr):
            return False
        if any(
            isinstance(e, ast.Starred)
            and _eval_static_truthiness(e.value) is True
            for e in expr.elts
        ):
            return True
        return None
    if isinstance(expr, ast.Dict):
        if len(expr.keys) == 0:
            return False
        if any(k is not None for k in expr.keys):
            return True
        return None
    if isinstance(expr, ast.JoinedStr):
        if any(
            isinstance(p, ast.Constant)
            and isinstance(p.value, str)
            and len(p.value) > 0
            for p in expr.values
        ):
            return True
        return None
    if isinstance(expr, ast.UnaryOp):
        if isinstance(expr.op, ast.Not):
            sub = _eval_static_truthiness(expr.operand)
            return (not sub) if sub is not None else None
        if isinstance(expr.operand, ast.Constant) and isinstance(
            expr.operand.value, (int, float, complex, bool)
        ):
            val = expr.operand.value
            try:
                if isinstance(expr.op, ast.UAdd):
                    return bool(+val)
                if isinstance(expr.op, ast.USub):
                    return bool(-val)
                if isinstance(expr.op, ast.Invert) and isinstance(
                    val, (int, bool)
                ):
                    return bool(~int(val))
            except Exception:
                return None
        return None
    if isinstance(expr, ast.BoolOp):
        vals = [_eval_static_truthiness(v) for v in expr.values]
        if isinstance(expr.op, ast.And):
            if any(v is False for v in vals):
                return False
            if all(v is True for v in vals):
                return True
            return None
        if isinstance(expr.op, ast.Or):
            if any(v is True for v in vals):
                return True
            if all(v is False for v in vals):
                return False
            return None
    if isinstance(expr, ast.NamedExpr):
        return _eval_static_truthiness(expr.value)
    if isinstance(expr, ast.IfExp):
        cond = _eval_static_truthiness(expr.test)
        if cond is True:
            return _eval_static_truthiness(expr.body)
        if cond is False:
            return _eval_static_truthiness(expr.orelse)
        b1 = _eval_static_truthiness(expr.body)
        b2 = _eval_static_truthiness(expr.orelse)
        if b1 is not None and b1 == b2:
            return b1
        return None
    if isinstance(expr, ast.Compare):
        return _eval_static_compare(expr)
    return None


def _is_nested_def_referenced_outside(
    outer_node: ast.AST,
    nested_def: Union[ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef],
) -> bool:
    target_name = nested_def.name
    nested_body_ids = {id(s) for s in nested_def.body}

    def _search(cur: ast.AST) -> bool:
        if id(cur) in nested_body_ids:
            return False
        if (
            isinstance(cur, ast.Name)
            and cur.id == target_name
            and isinstance(cur.ctx, ast.Load)
        ):
            return True
        for child in ast.iter_child_nodes(cur):
            if _search(child):
                return True
        return False

    return _search(outer_node)


def _compute_method_dead_ranges(
    fn_node: Union[ast.FunctionDef, ast.AsyncFunctionDef],
    kw_lines_by_col: Dict[Tuple[int, str], List[int]],
) -> Tuple[Tuple[int, int], ...]:
    dead_ranges: List[Tuple[int, int]] = []
    pos_params = list(getattr(fn_node.args, "posonlyargs", [])) + list(
        fn_node.args.args
    )
    has_unrebound_self = bool(pos_params and pos_params[0].arg == "self")
    if has_unrebound_self:
        fn_arg_ids = {
            id(a) for a in ast.walk(fn_node.args) if isinstance(a, ast.arg)
        }
        for sub_node in ast.walk(fn_node):
            if (
                isinstance(sub_node, ast.Name)
                and sub_node.id == "self"
                and isinstance(sub_node.ctx, (ast.Store, ast.Del))
            ):
                has_unrebound_self = False
                break
            if (
                isinstance(sub_node, ast.arg)
                and id(sub_node) not in fn_arg_ids
                and sub_node.arg == "self"
            ):
                has_unrebound_self = False
                break

    def _is_nonraising_subtest_with_item(wi: ast.withitem) -> bool:
        if not has_unrebound_self:
            return False
        if wi.optional_vars is not None and not (
            isinstance(wi.optional_vars, ast.Name)
            and wi.optional_vars.id != "self"
        ):
            return False
        call = wi.context_expr
        if not isinstance(call, ast.Call):
            return False
        func = call.func
        if not (
            isinstance(func, ast.Attribute)
            and isinstance(func.value, ast.Name)
            and func.value.id == "self"
            and func.attr == "subTest"
        ):
            return False
        if len(call.args) > 1:
            return False
        if any(
            isinstance(a, ast.Starred) or _expr_may_raise(a) for a in call.args
        ):
            return False
        kw_names: Set[str] = set()
        for kw in call.keywords:
            if kw.arg is None or _expr_may_raise(kw.value):
                return False
            if kw.arg in kw_names:
                return False
            if len(call.args) == 1 and kw.arg == "msg":
                return False
            kw_names.add(kw.arg)
        return True

    def _analyze_stmt(
        stmt: ast.stmt,
    ) -> _FlowOutcome:
        if isinstance(stmt, (ast.Pass, ast.Global, ast.Nonlocal)):
            return _FlowOutcome(True, False, False, False)
        if isinstance(stmt, ast.Return):
            return _FlowOutcome(False, _expr_may_raise(stmt.value), False, False)
        if isinstance(stmt, ast.Raise):
            return _FlowOutcome(False, True, False, False)
        if isinstance(stmt, ast.Break):
            return _FlowOutcome(False, False, True, False)
        if isinstance(stmt, ast.Continue):
            return _FlowOutcome(False, False, False, True)
        if isinstance(stmt, ast.Assert):
            cond = _eval_static_truthiness(stmt.test)
            test_raises = _expr_may_raise(stmt.test)
            if cond is False:
                return _FlowOutcome(False, True, False, False)
            if cond is True:
                return _FlowOutcome(True, test_raises, False, False)
            return _FlowOutcome(True, True, False, False)
        if isinstance(stmt, ast.Expr):
            return _FlowOutcome(True, _expr_may_raise(stmt.value), False, False)
        if isinstance(stmt, ast.Assign):
            assign_safe = all(
                isinstance(t, ast.Name) for t in stmt.targets
            ) and not _expr_may_raise(stmt.value)
            return _FlowOutcome(True, not assign_safe, False, False)
        if isinstance(stmt, ast.AnnAssign):
            ann_safe = (
                stmt.simple == 1
                and isinstance(stmt.target, ast.Name)
                and not _expr_may_raise(stmt.value)
            )
            return _FlowOutcome(True, not ann_safe, False, False)

        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            sub_start = _stmt_start_line(stmt)
            sub_end = stmt.end_lineno or stmt.lineno
            if not _is_nested_def_referenced_outside(fn_node, stmt):
                dead_ranges.append((sub_start, sub_end))
            else:
                _analyze_block(stmt.body, sub_end)
            hdr_raises = any(
                _expr_may_raise(e) for e in _iter_def_header_exprs(stmt)
            )
            return _FlowOutcome(True, hdr_raises, False, False)

        if isinstance(stmt, ast.ClassDef):
            sub_start = _stmt_start_line(stmt)
            sub_end = stmt.end_lineno or stmt.lineno
            hdr_raises = any(
                _expr_may_raise(e) for e in _iter_def_header_exprs(stmt)
            )
            cls_out = _analyze_block(stmt.body, sub_end)
            if not _is_nested_def_referenced_outside(fn_node, stmt):
                dead_ranges.append((sub_start, sub_end))
            return _FlowOutcome(
                cls_out.can_fall_through,
                hdr_raises or cls_out.may_raise,
                False,
                False,
            )

        if isinstance(stmt, ast.If):
            stmt_end = stmt.end_lineno or stmt.lineno
            body_last_end = max(
                stmt.lineno,
                (stmt.body[-1].end_lineno or stmt.body[-1].lineno)
                if stmt.body
                else stmt.lineno,
            )
            if stmt.orelse:
                orelse_first_start = _stmt_start_line(stmt.orelse[0])
                else_kw_line = _find_clause_kw_line(
                    kw_lines_by_col,
                    stmt.col_offset,
                    "else",
                    body_last_end,
                    orelse_first_start,
                    orelse_first_start,
                )
                if_body_end = max(stmt.lineno, else_kw_line - 1)
            else:
                else_kw_line = stmt_end
                if_body_end = stmt_end

            test_raises = _expr_may_raise(stmt.test)
            cond = _eval_static_truthiness(stmt.test)
            test_end = getattr(stmt.test, "end_lineno", stmt.lineno) or stmt.lineno
            if cond is False:
                dead_start = (
                    stmt.lineno
                    if (stmt.body and stmt.body[0].lineno == test_end)
                    else min(if_body_end, test_end + 1)
                )
                if stmt.body and stmt.body[0].lineno <= if_body_end:
                    dead_ranges.append((min(dead_start, stmt.lineno), if_body_end))
                else:
                    dead_ranges.append((stmt.lineno, if_body_end))
                if stmt.orelse:
                    o_out = _analyze_block(stmt.orelse, stmt_end)
                    return _FlowOutcome(
                        o_out.can_fall_through,
                        test_raises or o_out.may_raise,
                        o_out.may_break,
                        o_out.may_continue,
                    )
                return _FlowOutcome(True, test_raises, False, False)

            if cond is True:
                b_out = _analyze_block(stmt.body, if_body_end)
                if stmt.orelse:
                    dead_ranges.append((else_kw_line, stmt_end))
                return _FlowOutcome(
                    b_out.can_fall_through,
                    test_raises or b_out.may_raise,
                    b_out.may_break,
                    b_out.may_continue,
                )

            b_out = _analyze_block(stmt.body, if_body_end)
            if stmt.orelse:
                o_out = _analyze_block(stmt.orelse, stmt_end)
                return _FlowOutcome(
                    b_out.can_fall_through or o_out.can_fall_through,
                    test_raises or b_out.may_raise or o_out.may_raise,
                    b_out.may_break or o_out.may_break,
                    b_out.may_continue or o_out.may_continue,
                )
            return _FlowOutcome(
                True,
                test_raises or b_out.may_raise,
                b_out.may_break,
                b_out.may_continue,
            )

        if isinstance(stmt, ast.While):
            stmt_end = stmt.end_lineno or stmt.lineno
            body_last_end = max(
                stmt.lineno,
                (stmt.body[-1].end_lineno or stmt.body[-1].lineno)
                if stmt.body
                else stmt.lineno,
            )
            if stmt.orelse:
                orelse_first_start = _stmt_start_line(stmt.orelse[0])
                else_kw_line = _find_clause_kw_line(
                    kw_lines_by_col,
                    stmt.col_offset,
                    "else",
                    body_last_end,
                    orelse_first_start,
                    orelse_first_start,
                )
                while_body_end = max(stmt.lineno, else_kw_line - 1)
            else:
                else_kw_line = stmt_end
                while_body_end = stmt_end

            test_raises = _expr_may_raise(stmt.test)
            cond = _eval_static_truthiness(stmt.test)
            if cond is False:
                dead_ranges.append((stmt.lineno, while_body_end))
                if stmt.orelse:
                    o_out = _analyze_block(stmt.orelse, stmt_end)
                    return _FlowOutcome(
                        o_out.can_fall_through,
                        test_raises or o_out.may_raise,
                        o_out.may_break,
                        o_out.may_continue,
                    )
                return _FlowOutcome(True, test_raises, False, False)

            b_out = _analyze_block(stmt.body, while_body_end)
            if cond is True:
                if stmt.orelse:
                    dead_ranges.append((else_kw_line, stmt_end))
                return _FlowOutcome(
                    b_out.may_break,
                    test_raises or b_out.may_raise,
                    False,
                    False,
                )

            if stmt.orelse:
                o_out = _analyze_block(stmt.orelse, stmt_end)
                return _FlowOutcome(
                    b_out.may_break or o_out.can_fall_through,
                    test_raises or b_out.may_raise or o_out.may_raise,
                    o_out.may_break,
                    o_out.may_continue,
                )
            return _FlowOutcome(
                True,
                test_raises or b_out.may_raise,
                False,
                False,
            )

        if isinstance(stmt, (ast.For, ast.AsyncFor)):
            stmt_end = stmt.end_lineno or stmt.lineno
            body_last_end = max(
                stmt.lineno,
                (stmt.body[-1].end_lineno or stmt.body[-1].lineno)
                if stmt.body
                else stmt.lineno,
            )
            if stmt.orelse:
                orelse_first_start = _stmt_start_line(stmt.orelse[0])
                else_kw_line = _find_clause_kw_line(
                    kw_lines_by_col,
                    stmt.col_offset,
                    "else",
                    body_last_end,
                    orelse_first_start,
                    orelse_first_start,
                )
                for_body_end = max(stmt.lineno, else_kw_line - 1)
            else:
                else_kw_line = stmt_end
                for_body_end = stmt_end

            is_sync_for = isinstance(stmt, ast.For)
            iter_safe = is_sync_for and _is_nonraising_sync_iterable(stmt.iter)
            header_raises = not (iter_safe and isinstance(stmt.target, ast.Name))

            if is_sync_for and _is_static_empty_iterable(stmt.iter):
                dead_ranges.append((stmt.lineno, for_body_end))
                if stmt.orelse:
                    o_out = _analyze_block(stmt.orelse, stmt_end)
                    return _FlowOutcome(
                        o_out.can_fall_through,
                        (not iter_safe) or o_out.may_raise,
                        o_out.may_break,
                        o_out.may_continue,
                    )
                return _FlowOutcome(True, not iter_safe, False, False)

            b_out = _analyze_block(stmt.body, for_body_end)
            if (
                is_sync_for
                and _is_static_nonempty_iterable(stmt.iter)
                and not b_out.can_fall_through
                and not b_out.may_continue
            ):
                if stmt.orelse:
                    dead_ranges.append((else_kw_line, stmt_end))
                return _FlowOutcome(
                    b_out.may_break,
                    header_raises or b_out.may_raise,
                    False,
                    False,
                )

            if stmt.orelse:
                o_out = _analyze_block(stmt.orelse, stmt_end)
                return _FlowOutcome(
                    b_out.may_break or o_out.can_fall_through,
                    header_raises or b_out.may_raise or o_out.may_raise,
                    o_out.may_break,
                    o_out.may_continue,
                )
            return _FlowOutcome(
                True,
                header_raises or b_out.may_raise,
                False,
                False,
            )

        if isinstance(stmt, (ast.With, ast.AsyncWith)):
            stmt_end = stmt.end_lineno or stmt.lineno
            b_out = _analyze_block(stmt.body, stmt_end)
            any_cm_suppresses = any(
                _with_item_may_suppress_on_pass(wi.context_expr)
                for wi in stmt.items
            )
            can_fall_through = b_out.can_fall_through or (
                b_out.may_raise and any_cm_suppresses
            )
            header_may_raise = isinstance(stmt, ast.AsyncWith) or not all(
                _is_nonraising_subtest_with_item(wi) for wi in stmt.items
            )
            return _FlowOutcome(
                can_fall_through,
                header_may_raise or b_out.may_raise,
                b_out.may_break,
                b_out.may_continue,
            )

        if isinstance(stmt, ast.Try) or (
            _AST_TRY_STAR is not None and isinstance(stmt, _AST_TRY_STAR)
        ):
            is_try_star = (
                _AST_TRY_STAR is not None and isinstance(stmt, _AST_TRY_STAR)
            )
            stmt_end = stmt.end_lineno or stmt.lineno
            finally_kw_line: Optional[int] = None
            if stmt.finalbody:
                prev_end = stmt.lineno
                if stmt.orelse:
                    prev_end = (
                        stmt.orelse[-1].end_lineno or stmt.orelse[-1].lineno
                    )
                elif stmt.handlers:
                    prev_end = (
                        stmt.handlers[-1].end_lineno or stmt.handlers[-1].lineno
                    )
                elif stmt.body:
                    prev_end = stmt.body[-1].end_lineno or stmt.body[-1].lineno
                fin_first = _stmt_start_line(stmt.finalbody[0])
                finally_kw_line = _find_clause_kw_line(
                    kw_lines_by_col,
                    stmt.col_offset,
                    "finally",
                    prev_end,
                    fin_first,
                    fin_first,
                )

            try_else_kw_line: Optional[int] = None
            if stmt.orelse:
                prev_h_end = (
                    (stmt.handlers[-1].end_lineno or stmt.handlers[-1].lineno)
                    if stmt.handlers
                    else stmt.lineno
                )
                orelse_first = _stmt_start_line(stmt.orelse[0])
                try_else_kw_line = _find_clause_kw_line(
                    kw_lines_by_col,
                    stmt.col_offset,
                    "else",
                    prev_h_end,
                    orelse_first,
                    orelse_first,
                )

            if stmt.handlers:
                try_body_end = max(stmt.lineno, stmt.handlers[0].lineno - 1)
            elif finally_kw_line is not None:
                try_body_end = max(stmt.lineno, finally_kw_line - 1)
            else:
                try_body_end = stmt_end
            t_out = _analyze_block(stmt.body, try_body_end)

            any_handler_ft = False
            any_handler_raise = False
            any_handler_break = False
            any_handler_continue = False
            saw_bare_except = False

            for h_idx, handler in enumerate(stmt.handlers):
                if h_idx + 1 < len(stmt.handlers):
                    h_end = max(
                        handler.lineno, stmt.handlers[h_idx + 1].lineno - 1
                    )
                elif try_else_kw_line is not None:
                    h_end = max(handler.lineno, try_else_kw_line - 1)
                elif finally_kw_line is not None:
                    h_end = max(handler.lineno, finally_kw_line - 1)
                else:
                    h_end = stmt_end

                if not t_out.may_raise or saw_bare_except:
                    dead_ranges.append((handler.lineno, h_end))
                    continue

                h_out = _analyze_block(handler.body, h_end)
                if h_out.can_fall_through:
                    any_handler_ft = True
                if h_out.may_raise or _expr_may_raise(handler.type):
                    any_handler_raise = True
                if h_out.may_break:
                    any_handler_break = True
                if h_out.may_continue:
                    any_handler_continue = True
                if not is_try_star and handler.type is None:
                    saw_bare_except = True

            uncaught_try_raise = t_out.may_raise and (not saw_bare_except)

            o_raise = False
            o_break = False
            o_continue = False
            if stmt.orelse:
                else_start = (
                    try_else_kw_line
                    if try_else_kw_line is not None
                    else _stmt_start_line(stmt.orelse[0])
                )
                o_end = (
                    max(else_start, finally_kw_line - 1)
                    if finally_kw_line is not None
                    else stmt_end
                )
                if not t_out.can_fall_through:
                    dead_ranges.append((else_start, o_end))
                    normal_ft = False
                else:
                    o_out = _analyze_block(stmt.orelse, o_end)
                    normal_ft = o_out.can_fall_through
                    o_raise = o_out.may_raise
                    o_break = o_out.may_break
                    o_continue = o_out.may_continue
            else:
                normal_ft = t_out.can_fall_through

            pre_ft = normal_ft or any_handler_ft
            pre_raise = uncaught_try_raise or any_handler_raise or o_raise
            pre_break = t_out.may_break or any_handler_break or o_break
            pre_continue = (
                t_out.may_continue or any_handler_continue or o_continue
            )

            if not stmt.finalbody:
                return _FlowOutcome(pre_ft, pre_raise, pre_break, pre_continue)

            f_out = _analyze_block(stmt.finalbody, stmt_end)
            if not f_out.can_fall_through:
                return _FlowOutcome(
                    False,
                    f_out.may_raise,
                    f_out.may_break,
                    f_out.may_continue,
                )
            return _FlowOutcome(
                pre_ft,
                pre_raise or f_out.may_raise,
                pre_break or f_out.may_break,
                pre_continue or f_out.may_continue,
            )

        if _AST_MATCH is not None and isinstance(stmt, _AST_MATCH):
            stmt_end = stmt.end_lineno or stmt.lineno
            exhausted = False
            any_case_ft = False
            any_case_raise = _expr_may_raise(stmt.subject)
            any_case_break = False
            any_case_continue = False
            for m_idx, case in enumerate(stmt.cases):
                c_start = getattr(case.pattern, "lineno", stmt.lineno)
                c_end = (
                    max(
                        c_start,
                        getattr(
                            stmt.cases[m_idx + 1].pattern, "lineno", stmt_end
                        )
                        - 1,
                    )
                    if m_idx + 1 < len(stmt.cases)
                    else stmt_end
                )
                if exhausted:
                    dead_ranges.append((c_start, c_end))
                    continue
                c_out = _analyze_block(case.body, c_end)
                pat_raises = not (
                    _AST_MATCH_AS is not None
                    and isinstance(case.pattern, _AST_MATCH_AS)
                    and case.pattern.pattern is None
                )
                guard_raises = (
                    _expr_may_raise(case.guard)
                    if case.guard is not None
                    else False
                )
                if c_out.can_fall_through:
                    any_case_ft = True
                if pat_raises or guard_raises or c_out.may_raise:
                    any_case_raise = True
                if c_out.may_break:
                    any_case_break = True
                if c_out.may_continue:
                    any_case_continue = True
                if case.guard is None and _is_irrefutable_match_pattern(
                    case.pattern
                ):
                    exhausted = True
            return _FlowOutcome(
                any_case_ft if exhausted else True,
                any_case_raise,
                any_case_break,
                any_case_continue,
            )

        return _FlowOutcome(True, True, False, False)

    def _analyze_block(
        stmts: Sequence[ast.stmt],
        block_end_line: int,
    ) -> _FlowOutcome:
        acc_raise = False
        acc_break = False
        acc_continue = False
        for idx, sub_stmt in enumerate(stmts):
            out = _analyze_stmt(sub_stmt)
            if out.may_raise:
                acc_raise = True
            if out.may_break:
                acc_break = True
            if out.may_continue:
                acc_continue = True
            if not out.can_fall_through:
                s_end = sub_stmt.end_lineno or sub_stmt.lineno
                if idx + 1 < len(stmts) and stmts[idx + 1].lineno == s_end:
                    dead_start = s_end
                else:
                    dead_start = s_end + 1
                if dead_start <= block_end_line:
                    dead_ranges.append((dead_start, block_end_line))
                return _FlowOutcome(False, acc_raise, acc_break, acc_continue)
        return _FlowOutcome(True, acc_raise, acc_break, acc_continue)

    fn_end = fn_node.end_lineno or fn_node.lineno
    _analyze_block(fn_node.body, fn_end)
    return tuple(dead_ranges)


def _line_in_dead_ranges(
    line_no: int,
    dead_ranges: Sequence[Tuple[int, int]],
) -> bool:
    for d_start, d_end in dead_ranges:
        if d_start <= line_no <= d_end:
            return True
    return False


def _is_bare_classmethod_decorator(
    decorators: Sequence[ast.expr],
    ctx: _MutationScanContext,
) -> bool:
    if ctx.classmethod_rebound or len(decorators) != 1:
        return False
    dec = decorators[0]
    return isinstance(dec, ast.Name) and dec.id == "classmethod"


def _collect_lineage_helpers_for_class(
    cls_name: str,
    attr_name: str,
    class_helpers: Dict[str, Dict[str, List[ast.AST]]],
    class_local_base_names: Dict[str, Set[str]],
) -> List[ast.AST]:
    found: List[ast.AST] = []
    pending = [cls_name]
    visited: Set[str] = set()
    while pending:
        cur = pending.pop()
        if cur in visited:
            continue
        visited.add(cur)
        found.extend(class_helpers.get(cur, {}).get(attr_name, []))
        for bname in class_local_base_names.get(cur, ()):
            if bname not in visited:
                pending.append(bname)
    return found


def _scan_callable_body_for_skips_and_mutations(
    root_fn: ast.AST,
    scope_kind: str,
    enclosing_cls_rec: Optional[_ClassRecord],
    enclosing_method_rec: Optional[_MethodRecord],
    mut_ctx: _MutationScanContext,
    top_level_helpers: Dict[str, List[ast.AST]],
    class_helpers: Dict[str, Dict[str, List[ast.AST]]],
    class_local_base_names: Dict[str, Set[str]],
) -> None:
    def _record_violation(code: str, line_no: int, msg: str) -> None:
        mut_ctx.findings.append(
            Finding(
                code=code,
                path=mut_ctx.rel_path,
                line=line_no,
                message=msg,
            )
        )
        if scope_kind == "module":
            _taint_unittest_discovery(mut_ctx, None, None)
        elif scope_kind == "class":
            if enclosing_cls_rec is not None:
                _deactivate_class_and_descendants(
                    mut_ctx, {enclosing_cls_rec.name}
                )
        else:
            if enclosing_method_rec is not None:
                enclosing_method_rec.is_method_active = False

    visited_fn_ids: Set[int] = set()
    worklist: List[Tuple[ast.AST, bool]] = [
        (root_fn, scope_kind in ("class", "method"))
    ]

    while worklist:
        cur_fn, is_method_like = worklist.pop()
        if not isinstance(cur_fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if id(cur_fn) in visited_fn_ids:
            continue
        visited_fn_ids.add(id(cur_fn))

        receiver_names: Set[str] = {"self", "cls"}
        if is_method_like:
            pos_args = list(getattr(cur_fn.args, "posonlyargs", [])) + list(
                cur_fn.args.args
            )
            if pos_args:
                receiver_names.add(pos_args[0].arg)

        def _is_protected_receiver(expr: Optional[ast.AST]) -> bool:
            if expr is None:
                return False
            if isinstance(expr, ast.Name):
                return (
                    expr.id in receiver_names
                    or expr.id in mut_ctx.all_file_test_class_names
                    or expr.id in mut_ctx.test_class_aliases
                )
            if _expr_references_unittest_aliases(expr, mut_ctx):
                return True
            if _is_sys_modules_expr(expr):
                return True
            if (
                isinstance(expr, ast.Attribute)
                and expr.attr == "__class__"
                and _is_protected_receiver(expr.value)
            ):
                return True
            if isinstance(expr, ast.Call) and isinstance(expr.func, ast.Name):
                if expr.func.id == "super":
                    return True
                if (
                    expr.func.id == "type"
                    and len(expr.args) == 1
                    and _is_protected_receiver(expr.args[0])
                ):
                    return True
            return False

        def _is_class_level_receiver(expr: Optional[ast.AST]) -> bool:
            if expr is None:
                return False
            if _referenced_test_classes(expr, mut_ctx):
                return True
            if (
                isinstance(expr, ast.Attribute)
                and expr.attr == "__class__"
                and _is_protected_receiver(expr.value)
            ):
                return True
            if (
                isinstance(expr, ast.Call)
                and isinstance(expr.func, ast.Name)
                and expr.func.id == "type"
                and len(expr.args) == 1
                and _is_protected_receiver(expr.args[0])
            ):
                return True
            return False

        def _is_protected_ns_dict(expr: Optional[ast.AST]) -> bool:
            if expr is None:
                return False
            if _is_sys_modules_expr(expr):
                return True
            if (
                isinstance(expr, ast.Attribute)
                and expr.attr == "__dict__"
                and _is_protected_receiver(expr.value)
            ):
                return True
            if isinstance(expr, ast.Call) and isinstance(expr.func, ast.Name):
                if expr.func.id in ("globals", "locals"):
                    return True
                if expr.func.id == "vars":
                    return len(expr.args) == 0 or _is_protected_receiver(
                        expr.args[0]
                    )
            return False

        skip_call_func_ids = {
            id(n.func)
            for n in ast.walk(cur_fn)
            if isinstance(n, ast.Call) and _is_skip_expr_or_call(n, mut_ctx)
        }

        for sub in ast.walk(cur_fn):
            line_no = getattr(sub, "lineno", cur_fn.lineno)

            if id(sub) not in skip_call_func_ids and _is_skip_expr_or_call(
                sub, mut_ctx
            ):
                _record_violation(
                    "BDD-SKIPPED-TEST-DEF",
                    line_no,
                    f"unittest skip invoked or referenced in {cur_fn.name}",
                )
                continue

            if isinstance(sub, (ast.Global, ast.Nonlocal)):
                for gname in sub.names:
                    if (
                        gname in mut_ctx.all_file_test_class_names
                        or gname in _MODULE_DISCOVERY_HOOKS
                        or gname in _MODULE_LIFECYCLE_FUNCS
                        or gname.startswith("test")
                        or gname in mut_ctx.unittest_mod_aliases
                        or gname in mut_ctx.unittest_case_mod_aliases
                        or gname in mut_ctx.testcase_cls_aliases
                        or gname in mut_ctx.active_verified_testcase_classes
                    ):
                        _record_violation(
                            "BDD-DYNAMIC-TEST-MUTATION",
                            line_no,
                            f"{cur_fn.name} mutates outer test binding {gname!r}",
                        )
                        _taint_unittest_discovery(mut_ctx, None, None)

            elif isinstance(sub, ast.Attribute) and isinstance(
                sub.ctx, (ast.Store, ast.Del)
            ):
                if sub.attr in _TESTCASE_SKIP_ATTRS or sub.attr == "_outcome":
                    _record_violation(
                        "BDD-SKIPPED-TEST-DEF",
                        line_no,
                        f"{cur_fn.name} mutates unittest skip/outcome attribute {sub.attr!r}",
                    )
                    t_classes = _referenced_test_classes(sub.value, mut_ctx)
                    if t_classes:
                        _deactivate_class_and_descendants(mut_ctx, t_classes)
                elif _expr_references_unittest_aliases(
                    sub.value, mut_ctx
                ) or _is_sys_modules_expr(sub.value):
                    _record_violation(
                        "BDD-DYNAMIC-TEST-MUTATION",
                        line_no,
                        f"{cur_fn.name} mutates unittest or sys.modules attribute {sub.attr!r}",
                    )
                    _taint_unittest_discovery(mut_ctx, None, None)
                elif _is_class_level_receiver(sub.value):
                    _record_violation(
                        "BDD-DYNAMIC-TEST-MUTATION",
                        line_no,
                        f"{cur_fn.name} mutates test class attribute {sub.attr!r}",
                    )
                    t_classes = _referenced_test_classes(sub.value, mut_ctx)
                    if t_classes:
                        _deactivate_class_and_descendants(mut_ctx, t_classes)
                    elif enclosing_cls_rec is not None:
                        _deactivate_class_and_descendants(
                            mut_ctx, {enclosing_cls_rec.name}
                        )
                elif _is_protected_receiver(sub.value) and (
                    sub.attr.startswith("test")
                    or sub.attr in _TESTCASE_RUNNER_HOOKS
                    or sub.attr in _CLASS_LIFECYCLE_METHODS
                ):
                    _record_violation(
                        "BDD-DYNAMIC-TEST-MUTATION",
                        line_no,
                        f"{cur_fn.name} mutates TestCase attribute {sub.attr!r}",
                    )
                    if sub.attr.startswith("test") and enclosing_cls_rec is not None:
                        for mrec in enclosing_cls_rec.methods:
                            if mrec.method_name == sub.attr:
                                mrec.is_method_active = False

            elif isinstance(sub, ast.Subscript) and isinstance(
                sub.ctx, (ast.Store, ast.Del)
            ):
                if _is_protected_ns_dict(sub.value):
                    _record_violation(
                        "BDD-DYNAMIC-TEST-MUTATION",
                        line_no,
                        f"{cur_fn.name} mutates protected namespace dictionary",
                    )

            elif isinstance(sub, ast.Call):
                fn = sub.func
                fn_name: Optional[str] = None
                is_dunder_set_del = False
                if isinstance(fn, ast.Name):
                    fn_name = fn.id
                elif isinstance(fn, ast.Attribute):
                    fn_name = fn.attr
                    if fn.attr in ("__setattr__", "__delattr__"):
                        is_dunder_set_del = True

                if (
                    isinstance(fn, ast.Attribute)
                    and fn.attr in _DICT_MUTATING_METHODS
                    and _is_protected_ns_dict(fn.value)
                ):
                    _record_violation(
                        "BDD-DYNAMIC-TEST-MUTATION",
                        line_no,
                        f"{cur_fn.name} mutates protected namespace dictionary via {fn.attr}",
                    )
                    continue

                if fn_name in ("exec", "eval"):
                    _record_violation(
                        "BDD-DYNAMIC-TEST-MUTATION",
                        line_no,
                        f"{cur_fn.name} invokes dynamic {fn_name}",
                    )
                    continue

                if fn_name in ("setattr", "delattr") or is_dunder_set_del:
                    if is_dunder_set_del and isinstance(fn, ast.Attribute):
                        target_arg: Optional[ast.AST] = fn.value
                        attr_arg: Optional[ast.AST] = (
                            sub.args[0] if len(sub.args) >= 1 else None
                        )
                    else:
                        target_arg = sub.args[0] if len(sub.args) >= 1 else None
                        attr_arg = sub.args[1] if len(sub.args) >= 2 else None
                    const_attr = (
                        attr_arg.value
                        if isinstance(attr_arg, ast.Constant)
                        and isinstance(attr_arg.value, str)
                        else None
                    )
                    if const_attr in _TESTCASE_SKIP_ATTRS or const_attr == "_outcome":
                        _record_violation(
                            "BDD-SKIPPED-TEST-DEF",
                            line_no,
                            f"{cur_fn.name} mutates skip attribute {const_attr!r} via {fn_name}",
                        )
                    elif (
                        _is_protected_receiver(target_arg)
                        or const_attr is None
                        or const_attr.startswith("test")
                        or const_attr in _TESTCASE_RUNNER_HOOKS
                        or const_attr in _MODULE_DISCOVERY_HOOKS
                        or const_attr in _CLASS_LIFECYCLE_METHODS
                        or const_attr in _MODULE_LIFECYCLE_FUNCS
                        or const_attr in ("TestCase", "case")
                    ):
                        _record_violation(
                            "BDD-DYNAMIC-TEST-MUTATION",
                            line_no,
                            f"{cur_fn.name} performs dynamic test mutation via {fn_name}",
                        )
                        t_classes = _referenced_test_classes(
                            target_arg, mut_ctx
                        )
                        if t_classes:
                            _deactivate_class_and_descendants(
                                mut_ctx, t_classes
                            )
                        elif _expr_references_unittest_aliases(
                            target_arg, mut_ctx
                        ) or _is_sys_modules_expr(target_arg):
                            _taint_unittest_discovery(mut_ctx, None, None)
                    continue

                if fn_name == "getattr":
                    g_target = sub.args[0] if len(sub.args) >= 1 else None
                    g_attr = sub.args[1] if len(sub.args) >= 2 else None
                    g_const = (
                        g_attr.value
                        if isinstance(g_attr, ast.Constant)
                        and isinstance(g_attr.value, str)
                        else None
                    )
                    if (
                        g_const in _UNITTEST_SKIP_ATTR_CALLS
                        or g_const in _TESTCASE_SKIP_ATTRS
                        or g_const == "_outcome"
                    ):
                        _record_violation(
                            "BDD-SKIPPED-TEST-DEF",
                            line_no,
                            f"{cur_fn.name} accesses skip attribute {g_const!r} via getattr",
                        )
                    elif _is_protected_receiver(g_target) and g_const not in (
                        "__name__",
                        "__qualname__",
                        "id",
                    ):
                        _record_violation(
                            "BDD-DYNAMIC-TEST-MUTATION",
                            line_no,
                            f"{cur_fn.name} dynamically reflects protected test target via getattr",
                        )

            if isinstance(sub, ast.Name) and sub.id in top_level_helpers:
                for h_fn in top_level_helpers[sub.id]:
                    if id(h_fn) not in visited_fn_ids:
                        worklist.append((h_fn, False))
            elif (
                isinstance(sub, ast.Attribute)
                and enclosing_cls_rec is not None
                and _is_protected_receiver(sub.value)
            ):
                for h_fn in _collect_lineage_helpers_for_class(
                    enclosing_cls_rec.name,
                    sub.attr,
                    class_helpers,
                    class_local_base_names,
                ):
                    if id(h_fn) not in visited_fn_ids:
                        worklist.append((h_fn, True))


def _scan_test_files(
    root: Path,
    manifest_ok: bool,
    manifest_entries: Sequence[_ManifestEntry],
    by_case: Dict[str, _ManifestEntry],
    findings: List[Finding],
) -> Tuple[
    Dict[str, Tuple[str, int]],
    Dict[str, List[Tuple[int, str, str, int]]],
    List[_CoreTagComment],
]:
    tests_dir = root / "tests"
    test_files = sorted(tests_dir.glob("test_*.py")) if tests_dir.is_dir() else []
    if not test_files:
        findings.append(
            Finding(
                code="BDD-TESTS-MISSING",
                path="tests",
                line=0,
                message="no tests/test_*.py files found",
            )
        )
        return {}, {}, []

    registered_classes_by_file: Dict[str, Set[str]] = {}
    if manifest_ok:
        for entry in manifest_entries:
            ident_match = _TEST_IDENT_RE.match(entry.test_ident)
            if ident_match:
                registered_classes_by_file.setdefault(entry.rel_source, set()).add(
                    ident_match.group(2)
                )

    parsed_idents: Dict[str, Tuple[str, int]] = {}
    ac_assert_by_case: Dict[str, List[Tuple[int, str, str, int]]] = {}
    core_comments: List[_CoreTagComment] = []

    for tf in test_files:
        rel_path = tf.relative_to(root).as_posix()
        mod_name = tf.stem
        try:
            source_text = tf.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            findings.append(
                Finding(
                    code="BDD-TEST-READ-ERROR",
                    path=rel_path,
                    line=0,
                    message=f"failed to read test file: {exc}",
                )
            )
            continue

        try:
            tree = ast.parse(source_text, filename=rel_path)
        except SyntaxError as exc:
            findings.append(
                Finding(
                    code="BDD-TEST-SYNTAX-ERROR",
                    path=rel_path,
                    line=exc.lineno or 0,
                    message=f"syntax error parsing test file: {exc.msg}",
                )
            )
            continue

        try:
            tokens = list(
                tokenize.generate_tokens(io.StringIO(source_text).readline)
            )
        except (tokenize.TokenError, IndentationError) as exc:
            findings.append(
                Finding(
                    code="BDD-TEST-TOKEN-ERROR",
                    path=rel_path,
                    line=0,
                    message=f"failed to tokenize test file: {exc}",
                )
            )
            continue
        kw_lines_by_col = _build_kw_lines_by_col(tokens)

        registered_classes = registered_classes_by_file.get(rel_path, set())
        all_class_defs_by_name: Dict[str, List[ast.ClassDef]] = {}
        direct_test_class_names: Set[str] = set(registered_classes)
        tainted_local_bases: Set[str] = set()
        skipped_local_bases: Set[str] = set()
        file_skip_symbol_aliases: Set[str] = set()
        file_all_unittest_mod_names: Set[str] = set()

        for walked_node in ast.walk(tree):
            if isinstance(walked_node, ast.Import):
                for alias in walked_node.names:
                    bname = (
                        alias.asname
                        if alias.asname
                        else alias.name.split(".", 1)[0]
                    )
                    if alias.name in ("unittest", "unittest.case") or (
                        alias.asname is None
                        and alias.name.startswith("unittest.")
                    ):
                        file_all_unittest_mod_names.add(bname)
            elif isinstance(walked_node, ast.ImportFrom):
                if walked_node.level == 0 and walked_node.module in (
                    "unittest",
                    "unittest.case",
                ):
                    for alias in walked_node.names:
                        bname = alias.asname if alias.asname else alias.name
                        if alias.name in _UNITTEST_SKIP_SYMBOLS:
                            file_skip_symbol_aliases.add(bname)
                        elif (
                            walked_node.module == "unittest"
                            and alias.name == "case"
                        ):
                            file_all_unittest_mod_names.add(bname)
            elif isinstance(walked_node, ast.ClassDef):
                all_class_defs_by_name.setdefault(walked_node.name, []).append(
                    walked_node
                )
                if _class_has_test_methods(walked_node):
                    direct_test_class_names.add(walked_node.name)
                for cbody_stmt in walked_node.body:
                    for bname, _ in _extract_stmt_bound_name_locs(cbody_stmt):
                        if bname in _TESTCASE_SKIP_ATTRS:
                            skipped_local_bases.add(walked_node.name)
                        elif bname in _TESTCASE_RUNNER_HOOKS:
                            tainted_local_bases.add(walked_node.name)

        all_file_test_class_names: Set[str] = set(direct_test_class_names)
        base_worklist = list(direct_test_class_names)
        while base_worklist:
            cur_cname = base_worklist.pop()
            for cdef in all_class_defs_by_name.get(cur_cname, ()):
                for base_expr in cdef.bases:
                    for sub_n in ast.walk(base_expr):
                        if (
                            isinstance(sub_n, ast.Name)
                            and sub_n.id in all_class_defs_by_name
                            and sub_n.id not in all_file_test_class_names
                        ):
                            all_file_test_class_names.add(sub_n.id)
                            base_worklist.append(sub_n.id)

        top_level_helpers: Dict[str, List[ast.AST]] = {}
        class_helpers: Dict[str, Dict[str, List[ast.AST]]] = {}
        class_local_base_names: Dict[str, Set[str]] = {}
        for top_stmt in tree.body:
            if isinstance(top_stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                top_level_helpers.setdefault(top_stmt.name, []).append(top_stmt)
            elif isinstance(top_stmt, ast.ClassDef):
                for b_expr in top_stmt.bases:
                    if isinstance(b_expr, ast.Name):
                        class_local_base_names.setdefault(
                            top_stmt.name, set()
                        ).add(b_expr.id)
                for c_item in top_stmt.body:
                    if isinstance(
                        c_item, (ast.FunctionDef, ast.AsyncFunctionDef)
                    ):
                        class_helpers.setdefault(
                            top_stmt.name, {}
                        ).setdefault(c_item.name, []).append(c_item)

        next_span_id_ref = [1]
        class_records: List[_ClassRecord] = []
        extra_inactive_spans: List[_MethodSpan] = []
        seen_top_classes: Dict[str, List[_ClassRecord]] = {}
        active_test_class_by_name: Dict[str, _ClassRecord] = {}
        callable_scan_queue: List[
            Tuple[ast.AST, str, Optional[_ClassRecord], Optional[_MethodRecord]]
        ] = []
        mut_ctx = _MutationScanContext(
            rel_path=rel_path,
            mod_name=mod_name,
            all_file_test_class_names=all_file_test_class_names,
            test_class_aliases={},
            test_method_aliases={},
            namespace_dict_aliases=set(),
            ns_func_aliases=set(),
            mutator_call_aliases=set(),
            unittest_mod_aliases=set(),
            unittest_case_mod_aliases=set(),
            testcase_cls_aliases=set(),
            skip_symbol_aliases=set(file_skip_symbol_aliases),
            all_unittest_mod_names=set(file_all_unittest_mod_names),
            active_verified_testcase_classes=set(),
            local_functions={},
            visited_func_ids=set(),
            class_records=class_records,
            active_test_class_by_name=active_test_class_by_name,
            findings=findings,
        )

        for stmt in tree.body:
            if isinstance(stmt, ast.ClassDef):
                mut_ctx.test_method_aliases.clear()
                cls_header_exprs = _iter_def_header_exprs(stmt)
                for w_name, w_line in _extract_walrus_from_exprs(
                    cls_header_exprs, stmt.lineno
                ):
                    if w_name in active_test_class_by_name:
                        prev_cls = active_test_class_by_name[w_name]
                        _deactivate_class_and_descendants(mut_ctx, {w_name})
                        findings.append(
                            Finding(
                                code="BDD-SHADOWED-TEST-CLASS",
                                path=rel_path,
                                line=w_line,
                                message=(
                                    f"top-level test class {w_name} (defined at line "
                                    f"{prev_cls.lineno}) shadowed or deleted by subsequent "
                                    f"statement"
                                ),
                            )
                        )
                    if w_name in _MODULE_DISCOVERY_HOOKS:
                        findings.append(
                            Finding(
                                code="BDD-DYNAMIC-TEST-MUTATION",
                                path=rel_path,
                                line=w_line,
                                message=(
                                    f"module defines unittest {w_name} hook which can "
                                    f"override test discovery"
                                ),
                            )
                        )
                        _taint_unittest_discovery(mut_ctx, None, None)
                    _invalidate_unittest_alias_name(w_name, mut_ctx)

                _scan_exprs_mutations(
                    cls_header_exprs, mut_ctx, None, None, stmt.lineno
                )

                if stmt.name in _MODULE_DISCOVERY_HOOKS:
                    findings.append(
                        Finding(
                            code="BDD-DYNAMIC-TEST-MUTATION",
                            path=rel_path,
                            line=stmt.lineno,
                            message=(
                                f"module defines unittest {stmt.name} hook which can "
                                f"override test discovery"
                            ),
                        )
                    )
                    _taint_unittest_discovery(mut_ctx, None, None)

                bases_are_valid_testcase = len(stmt.bases) >= 1 and all(
                    _is_valid_testcase_base_expr(b_expr, mut_ctx)
                    for b_expr in stmt.bases
                )
                local_base_set = {
                    b_expr.id
                    for b_expr in stmt.bases
                    if isinstance(b_expr, ast.Name)
                    and b_expr.id in all_class_defs_by_name
                }

                direct_test_methods = [
                    item
                    for item in stmt.body
                    if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
                    and item.name.startswith("test")
                ]
                prev_recs = seen_top_classes.get(stmt.name, [])
                prev_is_test = any(rec.is_test_class for rec in prev_recs)
                is_test_class = (
                    bool(direct_test_methods)
                    or _class_has_test_methods(stmt)
                    or (stmt.name in registered_classes)
                    or prev_is_test
                )
                is_testcase_lineage = (
                    is_test_class
                    or bases_are_valid_testcase
                    or (stmt.name in all_file_test_class_names)
                )
                if is_testcase_lineage:
                    all_file_test_class_names.add(stmt.name)

                _invalidate_unittest_alias_name(stmt.name, mut_ctx)

                if prev_recs:
                    for prev_rec in prev_recs:
                        prev_rec.is_active = False
                    active_test_class_by_name.pop(stmt.name, None)
                    if is_test_class:
                        findings.append(
                            Finding(
                                code="BDD-DUPLICATE-TEST-CLASS",
                                path=rel_path,
                                line=stmt.lineno,
                                message=(
                                    f"duplicate top-level test class {stmt.name} "
                                    f"(previously defined at line {prev_recs[0].lineno})"
                                ),
                            )
                        )

                cls_initially_active = not mut_ctx.file_discovery_tainted
                if is_testcase_lineage and stmt.decorator_list:
                    findings.append(
                        Finding(
                            code="BDD-DECORATED-TEST-DEF",
                            path=rel_path,
                            line=stmt.decorator_list[0].lineno,
                            message=(
                                f"test class {stmt.name} must not use class decorators"
                            ),
                        )
                    )
                    cls_initially_active = False

                if is_testcase_lineage and stmt.keywords:
                    findings.append(
                        Finding(
                            code="BDD-DYNAMIC-TEST-MUTATION",
                            path=rel_path,
                            line=stmt.lineno,
                            message=(
                                f"test class {stmt.name} must not use metaclass or "
                                f"class keyword arguments"
                            ),
                        )
                    )
                    cls_initially_active = False

                if is_testcase_lineage and any(
                    isinstance(base_expr, ast.Name)
                    and base_expr.id in skipped_local_bases
                    for base_expr in stmt.bases
                ):
                    findings.append(
                        Finding(
                            code="BDD-SKIPPED-TEST-DEF",
                            path=rel_path,
                            line=stmt.lineno,
                            message=(
                                f"test class {stmt.name} inherits from skipped base class"
                            ),
                        )
                    )
                    cls_initially_active = False

                if is_testcase_lineage and any(
                    isinstance(base_expr, ast.Name)
                    and base_expr.id in tainted_local_bases
                    for base_expr in stmt.bases
                ):
                    findings.append(
                        Finding(
                            code="BDD-DYNAMIC-TEST-MUTATION",
                            path=rel_path,
                            line=stmt.lineno,
                            message=(
                                f"test class {stmt.name} inherits from base class "
                                f"overriding TestCase lifecycle hooks"
                            ),
                        )
                    )
                    cls_initially_active = False

                if is_test_class and not bases_are_valid_testcase:
                    findings.append(
                        Finding(
                            code="BDD-NON-TESTCASE-CLASS",
                            path=rel_path,
                            line=stmt.lineno,
                            message=(
                                f"test class {stmt.name} must inherit from "
                                f"unittest.TestCase"
                            ),
                        )
                    )
                    cls_initially_active = False

                cls_rec = _ClassRecord(
                    name=stmt.name,
                    lineno=stmt.lineno,
                    is_test_class=is_test_class,
                    is_testcase_lineage=is_testcase_lineage,
                    is_active=cls_initially_active,
                    local_bases=local_base_set,
                    methods=[],
                )
                class_records.append(cls_rec)
                seen_top_classes.setdefault(stmt.name, []).append(cls_rec)
                if is_test_class and cls_rec.is_active:
                    active_test_class_by_name[stmt.name] = cls_rec

                latest_method_by_name: Dict[str, _MethodRecord] = {}
                seen_method_lines: Dict[str, int] = {}

                for item in stmt.body:
                    if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        fn_header_exprs = _iter_def_header_exprs(item)
                        for w_name, w_line in _extract_walrus_from_exprs(
                            fn_header_exprs, item.lineno
                        ):
                            if w_name.startswith("test"):
                                w_ident = f"{mod_name}.{stmt.name}::{w_name}"
                                findings.append(
                                    Finding(
                                        code="BDD-REBOUND-TEST-ATTR",
                                        path=rel_path,
                                        line=w_line,
                                        message=(
                                            f"test attribute {w_ident} rebound or "
                                            f"deleted in class body"
                                        ),
                                    )
                                )
                                if w_name in latest_method_by_name:
                                    latest_method_by_name.pop(
                                        w_name
                                    ).is_method_active = False
                            elif is_testcase_lineage and w_name in _TESTCASE_SKIP_ATTRS:
                                findings.append(
                                    Finding(
                                        code="BDD-SKIPPED-TEST-DEF",
                                        path=rel_path,
                                        line=w_line,
                                        message=(
                                            f"test class {stmt.name} sets unittest "
                                            f"skip attribute {w_name}"
                                        ),
                                    )
                                )
                                cls_rec.is_active = False
                                active_test_class_by_name.pop(stmt.name, None)
                                skipped_local_bases.add(stmt.name)
                            elif is_testcase_lineage and (
                                w_name in _TESTCASE_RUNNER_HOOKS
                                or w_name in _CLASS_LIFECYCLE_METHODS
                            ):
                                findings.append(
                                    Finding(
                                        code="BDD-DYNAMIC-TEST-MUTATION",
                                        path=rel_path,
                                        line=w_line,
                                        message=(
                                            f"test class {stmt.name} rebinds TestCase "
                                            f"hook {w_name}"
                                        ),
                                    )
                                )
                                cls_rec.is_active = False
                                active_test_class_by_name.pop(stmt.name, None)
                                tainted_local_bases.add(stmt.name)

                        _scan_exprs_mutations(
                            fn_header_exprs,
                            mut_ctx,
                            cls_rec,
                            latest_method_by_name,
                            item.lineno,
                        )

                        _collect_non_toplevel_in_subtree(
                            item,
                            mod_name,
                            rel_path,
                            stmt.name,
                            True,
                            next_span_id_ref,
                            extra_inactive_spans,
                            findings,
                        )
                        if not item.name.startswith("test"):
                            if is_testcase_lineage:
                                if item.name in _TESTCASE_SKIP_ATTRS:
                                    findings.append(
                                        Finding(
                                            code="BDD-SKIPPED-TEST-DEF",
                                            path=rel_path,
                                            line=item.lineno,
                                            message=(
                                                f"test class {stmt.name} defines "
                                                f"unittest skip attribute {item.name}"
                                            ),
                                        )
                                    )
                                    cls_rec.is_active = False
                                    active_test_class_by_name.pop(stmt.name, None)
                                    skipped_local_bases.add(stmt.name)
                                elif item.name in _TESTCASE_RUNNER_HOOKS:
                                    findings.append(
                                        Finding(
                                            code="BDD-DYNAMIC-TEST-MUTATION",
                                            path=rel_path,
                                            line=item.lineno,
                                            message=(
                                                f"test class {stmt.name} must not override "
                                                f"TestCase hook {item.name}"
                                            ),
                                        )
                                    )
                                    cls_rec.is_active = False
                                    active_test_class_by_name.pop(stmt.name, None)
                                    tainted_local_bases.add(stmt.name)
                                elif item.name in _CLASS_LIFECYCLE_METHODS:
                                    if isinstance(item, ast.AsyncFunctionDef):
                                        findings.append(
                                            Finding(
                                                code="BDD-ASYNC-TEST-METHOD",
                                                path=rel_path,
                                                line=item.lineno,
                                                message=(
                                                    f"lifecycle method {stmt.name}.{item.name} "
                                                    f"must not be async def"
                                                ),
                                            )
                                        )
                                        cls_rec.is_active = False
                                        active_test_class_by_name.pop(
                                            stmt.name, None
                                        )
                                        tainted_local_bases.add(stmt.name)
                                    yield_ln = _find_own_scope_yield_line(item)
                                    if yield_ln is not None:
                                        findings.append(
                                            Finding(
                                                code="BDD-GENERATOR-TEST-METHOD",
                                                path=rel_path,
                                                line=yield_ln,
                                                message=(
                                                    f"lifecycle method {stmt.name}.{item.name} "
                                                    f"must not be a generator"
                                                ),
                                            )
                                        )
                                        cls_rec.is_active = False
                                        active_test_class_by_name.pop(
                                            stmt.name, None
                                        )
                                        tainted_local_bases.add(stmt.name)
                                    if item.decorator_list:
                                        allow_cm = item.name in (
                                            "setUpClass",
                                            "tearDownClass",
                                        ) and _is_bare_classmethod_decorator(
                                            item.decorator_list, mut_ctx
                                        )
                                        if not allow_cm:
                                            findings.append(
                                                Finding(
                                                    code="BDD-DECORATED-TEST-DEF",
                                                    path=rel_path,
                                                    line=item.decorator_list[
                                                        0
                                                    ].lineno,
                                                    message=(
                                                        f"lifecycle method "
                                                        f"{stmt.name}.{item.name} must not "
                                                        f"use decorators"
                                                    ),
                                                )
                                            )
                                            cls_rec.is_active = False
                                            active_test_class_by_name.pop(
                                                stmt.name, None
                                            )
                                            tainted_local_bases.add(stmt.name)
                                    callable_scan_queue.append(
                                        (item, "class", cls_rec, None)
                                    )
                            continue

                        start_line = min(
                            [item.lineno] + [d.lineno for d in item.decorator_list]
                        )
                        end_line = (
                            item.end_lineno
                            if item.end_lineno is not None
                            else item.lineno
                        )
                        test_ident = f"{mod_name}.{stmt.name}::{item.name}"

                        if item.name in seen_method_lines:
                            findings.append(
                                Finding(
                                    code="BDD-DUPLICATE-TEST-METHOD",
                                    path=rel_path,
                                    line=item.lineno,
                                    message=(
                                        f"duplicate test method {test_ident} at line "
                                        f"{item.lineno} (previously defined at line "
                                        f"{seen_method_lines[item.name]})"
                                    ),
                                )
                            )
                            if item.name in latest_method_by_name:
                                latest_method_by_name.pop(
                                    item.name
                                ).is_method_active = False
                        else:
                            seen_method_lines[item.name] = start_line

                        method_active = True
                        if item.decorator_list:
                            findings.append(
                                Finding(
                                    code="BDD-DECORATED-TEST-DEF",
                                    path=rel_path,
                                    line=item.decorator_list[0].lineno,
                                    message=(
                                        f"test method {test_ident} must not use "
                                        f"decorators"
                                    ),
                                )
                            )
                            method_active = False

                        if isinstance(item, ast.AsyncFunctionDef):
                            findings.append(
                                Finding(
                                    code="BDD-ASYNC-TEST-METHOD",
                                    path=rel_path,
                                    line=item.lineno,
                                    message=(
                                        f"test method {test_ident} must not be "
                                        f"async def under unittest.TestCase"
                                    ),
                                )
                            )
                            method_active = False

                        yield_line = _find_own_scope_yield_line(item)
                        if yield_line is not None:
                            findings.append(
                                Finding(
                                    code="BDD-GENERATOR-TEST-METHOD",
                                    path=rel_path,
                                    line=yield_line,
                                    message=(
                                        f"test method {test_ident} must not be "
                                        f"a generator function"
                                    ),
                                )
                            )
                            method_active = False

                        dead_ranges = _compute_method_dead_ranges(
                            item, kw_lines_by_col
                        )
                        span_id = next_span_id_ref[0]
                        next_span_id_ref[0] += 1
                        m_rec = _MethodRecord(
                            span_id=span_id,
                            method_name=item.name,
                            test_ident=test_ident,
                            rel_path=rel_path,
                            start_line=start_line,
                            end_line=end_line,
                            ast_lineno=item.lineno,
                            is_method_active=method_active,
                            class_record=cls_rec,
                            dead_ranges=dead_ranges,
                        )
                        cls_rec.methods.append(m_rec)
                        if method_active:
                            latest_method_by_name[item.name] = m_rec
                        callable_scan_queue.append(
                            (item, "method", cls_rec, m_rec)
                        )

                        if manifest_ok:
                            for eid in _EMBEDDED_CASE_ID_RE.findall(item.name):
                                if eid not in by_case:
                                    findings.append(
                                        Finding(
                                            code="BDD-UNREGISTERED-TEST-METHOD",
                                            path=rel_path,
                                            line=item.lineno,
                                            message=(
                                                f"test method {test_ident} embeds unregistered "
                                                f"case ID {eid}"
                                            ),
                                        )
                                    )
                                else:
                                    expected = by_case[eid]
                                    if (
                                        expected.test_ident != test_ident
                                        or expected.rel_source != rel_path
                                    ):
                                        findings.append(
                                            Finding(
                                                code="BDD-TEST-METHOD-MISMATCH",
                                                path=rel_path,
                                                line=item.lineno,
                                                message=(
                                                    f"test method {test_ident} embeds case ID "
                                                    f"{eid} registered as {expected.test_ident}"
                                                ),
                                            )
                                        )
                    else:
                        for attr_name, bound_line in _extract_stmt_bound_name_locs(
                            item
                        ):
                            if attr_name.startswith("test"):
                                test_ident = f"{mod_name}.{stmt.name}::{attr_name}"
                                findings.append(
                                    Finding(
                                        code="BDD-REBOUND-TEST-ATTR",
                                        path=rel_path,
                                        line=bound_line,
                                        message=(
                                            f"test attribute {test_ident} rebound or "
                                            f"deleted in class body"
                                        ),
                                    )
                                )
                                if attr_name in latest_method_by_name:
                                    latest_method_by_name.pop(
                                        attr_name
                                    ).is_method_active = False
                            elif (
                                is_testcase_lineage
                                and attr_name in _TESTCASE_SKIP_ATTRS
                            ):
                                findings.append(
                                    Finding(
                                        code="BDD-SKIPPED-TEST-DEF",
                                        path=rel_path,
                                        line=bound_line,
                                        message=(
                                            f"test class {stmt.name} sets unittest "
                                            f"skip attribute {attr_name}"
                                        ),
                                    )
                                )
                                cls_rec.is_active = False
                                active_test_class_by_name.pop(stmt.name, None)
                                skipped_local_bases.add(stmt.name)
                            elif is_testcase_lineage and (
                                attr_name in _TESTCASE_RUNNER_HOOKS
                                or attr_name in _CLASS_LIFECYCLE_METHODS
                            ):
                                findings.append(
                                    Finding(
                                        code="BDD-DYNAMIC-TEST-MUTATION",
                                        path=rel_path,
                                        line=bound_line,
                                        message=(
                                            f"test class {stmt.name} rebinds TestCase "
                                            f"hook {attr_name}"
                                        ),
                                    )
                                )
                                cls_rec.is_active = False
                                active_test_class_by_name.pop(stmt.name, None)
                                tainted_local_bases.add(stmt.name)

                        _scan_stmt_mutations(
                            item, mut_ctx, cls_rec, latest_method_by_name
                        )

                        _collect_non_toplevel_in_subtree(
                            item,
                            mod_name,
                            rel_path,
                            stmt.name,
                            False,
                            next_span_id_ref,
                            extra_inactive_spans,
                            findings,
                        )

                if (
                    bases_are_valid_testcase
                    and not stmt.decorator_list
                    and not stmt.keywords
                    and stmt.name not in tainted_local_bases
                    and stmt.name not in skipped_local_bases
                    and cls_rec.is_active
                    and not mut_ctx.file_discovery_tainted
                ):
                    mut_ctx.active_verified_testcase_classes.add(stmt.name)
            else:
                for bound_name, bound_line in _extract_stmt_bound_name_locs(stmt):
                    if bound_name in active_test_class_by_name:
                        prev_cls = active_test_class_by_name[bound_name]
                        _deactivate_class_and_descendants(
                            mut_ctx, {bound_name}
                        )
                        findings.append(
                            Finding(
                                code="BDD-SHADOWED-TEST-CLASS",
                                path=rel_path,
                                line=bound_line,
                                message=(
                                    f"top-level test class {bound_name} (defined at line "
                                    f"{prev_cls.lineno}) shadowed or deleted by subsequent "
                                    f"statement"
                                ),
                            )
                        )
                    if bound_name in _MODULE_DISCOVERY_HOOKS:
                        findings.append(
                            Finding(
                                code="BDD-DYNAMIC-TEST-MUTATION",
                                path=rel_path,
                                line=bound_line,
                                message=(
                                    f"module defines unittest {bound_name} hook which can "
                                    f"override test discovery"
                                ),
                            )
                        )
                        _taint_unittest_discovery(mut_ctx, None, None)
                    if not isinstance(stmt, (ast.Import, ast.ImportFrom)):
                        _invalidate_unittest_alias_name(bound_name, mut_ctx)
                        if (
                            bound_name in _MODULE_LIFECYCLE_FUNCS
                            and not isinstance(
                                stmt, (ast.FunctionDef, ast.AsyncFunctionDef)
                            )
                        ):
                            findings.append(
                                Finding(
                                    code="BDD-DYNAMIC-TEST-MUTATION",
                                    path=rel_path,
                                    line=bound_line,
                                    message=(
                                        f"module rebinds lifecycle hook {bound_name}"
                                    ),
                                )
                            )
                            _taint_unittest_discovery(mut_ctx, None, None)

                if isinstance(stmt, (ast.Import, ast.ImportFrom)):
                    _apply_toplevel_import_aliases(stmt, mut_ctx)

                if (
                    isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef))
                    and stmt.name in _MODULE_LIFECYCLE_FUNCS
                ):
                    if isinstance(stmt, ast.AsyncFunctionDef):
                        findings.append(
                            Finding(
                                code="BDD-ASYNC-TEST-METHOD",
                                path=rel_path,
                                line=stmt.lineno,
                                message=(
                                    f"module lifecycle function {stmt.name} must not "
                                    f"be async def"
                                ),
                            )
                        )
                        _taint_unittest_discovery(mut_ctx, None, None)
                    mod_yield_ln = _find_own_scope_yield_line(stmt)
                    if mod_yield_ln is not None:
                        findings.append(
                            Finding(
                                code="BDD-GENERATOR-TEST-METHOD",
                                path=rel_path,
                                line=mod_yield_ln,
                                message=(
                                    f"module lifecycle function {stmt.name} must not "
                                    f"be a generator"
                                ),
                            )
                        )
                        _taint_unittest_discovery(mut_ctx, None, None)
                    if stmt.decorator_list:
                        findings.append(
                            Finding(
                                code="BDD-DECORATED-TEST-DEF",
                                path=rel_path,
                                line=stmt.decorator_list[0].lineno,
                                message=(
                                    f"module lifecycle function {stmt.name} must not "
                                    f"use decorators"
                                ),
                            )
                        )
                        _taint_unittest_discovery(mut_ctx, None, None)
                    callable_scan_queue.append((stmt, "module", None, None))

                _scan_stmt_mutations(stmt, mut_ctx, None, None)

                _collect_non_toplevel_in_subtree(
                    stmt,
                    mod_name,
                    rel_path,
                    None,
                    False,
                    next_span_id_ref,
                    extra_inactive_spans,
                    findings,
                )

        for q_fn, q_scope, q_cls, q_m in callable_scan_queue:
            _scan_callable_body_for_skips_and_mutations(
                q_fn,
                q_scope,
                q_cls,
                q_m,
                mut_ctx,
                top_level_helpers,
                class_helpers,
                class_local_base_names,
            )

        spans: List[_MethodSpan] = []
        for cls_rec in class_records:
            for m_rec in cls_rec.methods:
                is_active = cls_rec.is_active and m_rec.is_method_active
                spans.append(
                    _MethodSpan(
                        span_id=m_rec.span_id,
                        test_ident=m_rec.test_ident,
                        rel_path=rel_path,
                        start_line=m_rec.start_line,
                        end_line=m_rec.end_line,
                        is_active=is_active,
                        dead_ranges=m_rec.dead_ranges,
                    )
                )
                if is_active:
                    parsed_idents[m_rec.test_ident] = (rel_path, m_rec.start_line)
        spans.extend(extra_inactive_spans)

        for tok in tokens:
            if tok.type != tokenize.COMMENT:
                continue
            line_no = tok.start[0]
            comment_body = tok.string[1:].strip()

            if _AC_ASSERT_MARKER_RE.match(comment_body):
                match = _AC_ASSERT_VALID_RE.match(comment_body)
                if not match:
                    findings.append(
                        Finding(
                            code="BDD-AC-ASSERT-MALFORMED",
                            path=rel_path,
                            line=line_no,
                            message=f"malformed AC-ASSERT comment: {comment_body!r}",
                        )
                    )
                else:
                    case_id = match.group(1)
                    enclosing = _find_enclosing_method(spans, line_no)
                    if enclosing is None:
                        findings.append(
                            Finding(
                                code="BDD-AC-ASSERT-ORPHAN",
                                path=rel_path,
                                line=line_no,
                                message=(
                                    f"AC-ASSERT for {case_id} is outside any "
                                    f"ClassDef test* method"
                                ),
                            )
                        )
                    elif not enclosing.is_active or _line_in_dead_ranges(
                        line_no, enclosing.dead_ranges
                    ):
                        findings.append(
                            Finding(
                                code="BDD-SHADOWED-AC-ASSERT",
                                path=rel_path,
                                line=line_no,
                                message=(
                                    f"AC-ASSERT for {case_id} is inside shadowed, "
                                    f"unreachable, or non-toplevel test method "
                                    f"{enclosing.test_ident}"
                                ),
                            )
                        )
                    else:
                        ac_assert_by_case.setdefault(case_id, []).append(
                            (enclosing.span_id, rel_path, enclosing.test_ident, line_no)
                        )

            if _BDD_CORE_MARKER_RE.match(comment_body):
                enclosing = _find_enclosing_method(spans, line_no)
                enclosing_reachable = (
                    enclosing.is_active
                    and not _line_in_dead_ranges(line_no, enclosing.dead_ranges)
                    if enclosing is not None
                    else False
                )
                core_comments.append(
                    _CoreTagComment(
                        rel_path=rel_path,
                        line=line_no,
                        body=comment_body,
                        enclosing_ident=(
                            enclosing.test_ident if enclosing is not None else None
                        ),
                        enclosing_span_id=(
                            enclosing.span_id if enclosing is not None else None
                        ),
                        enclosing_is_active=enclosing_reachable,
                    )
                )

    return parsed_idents, ac_assert_by_case, core_comments


def _cross_check_manifest_and_asserts(
    manifest_entries: Sequence[_ManifestEntry],
    by_case: Dict[str, _ManifestEntry],
    parsed_idents: Dict[str, Tuple[str, int]],
    ac_assert_by_case: Dict[str, List[Tuple[int, str, str, int]]],
    findings: List[Finding],
) -> None:
    for entry in manifest_entries:
        found_target = parsed_idents.get(entry.test_ident)
        if found_target is None or found_target[0] != entry.rel_source:
            findings.append(
                Finding(
                    code="BDD-MANIFEST-TARGET-MISSING",
                    path=entry.rel_source,
                    line=entry.line,
                    message=(
                        f"manifest case {entry.case_id} target {entry.test_ident} "
                        f"not found in {entry.rel_source}"
                    ),
                )
            )

        occs = ac_assert_by_case.get(entry.case_id, [])
        if not occs:
            findings.append(
                Finding(
                    code="BDD-MISSING-AC-ASSERT",
                    path=entry.rel_source,
                    line=entry.line,
                    message=(
                        f"missing AC-ASSERT comment for case {entry.case_id} "
                        f"({entry.test_ident})"
                    ),
                )
            )
            continue

        for _, occ_rel, occ_ident, occ_line in occs:
            if occ_ident != entry.test_ident or occ_rel != entry.rel_source:
                findings.append(
                    Finding(
                        code="BDD-AC-ASSERT-WRONG-METHOD",
                        path=occ_rel,
                        line=occ_line,
                        message=(
                            f"AC-ASSERT for case {entry.case_id} is in {occ_ident}, "
                            f"expected {entry.test_ident}"
                        ),
                    )
                )

    for case_id, occs in sorted(ac_assert_by_case.items()):
        if case_id not in by_case:
            for _, occ_rel, occ_ident, occ_line in occs:
                findings.append(
                    Finding(
                        code="BDD-UNREGISTERED-AC-ASSERT",
                        path=occ_rel,
                        line=occ_line,
                        message=(
                            f"AC-ASSERT references unregistered case ID {case_id} "
                            f"in {occ_ident}"
                        ),
                    )
                )

        distinct_spans = sorted({(span_id, rpath) for span_id, rpath, _, _ in occs})
        if len(distinct_spans) > 1:
            distinct_labels: List[str] = []
            seen_span_keys: Set[Tuple[int, str]] = set()
            for span_id, rpath, ident, _ in occs:
                key = (span_id, rpath)
                if key not in seen_span_keys:
                    seen_span_keys.add(key)
                    distinct_labels.append(ident)
            methods_str = ", ".join(sorted(distinct_labels))
            _, first_rel, _, first_line = occs[0]
            findings.append(
                Finding(
                    code="BDD-DUPLICATE-AC-ASSERT",
                    path=first_rel,
                    line=first_line,
                    message=(
                        f"AC-ASSERT for case {case_id} appears across multiple "
                        f"test methods: {methods_str}"
                    ),
                )
            )


def _parse_feature_core_tags(
    root: Path,
    findings: List[Finding],
) -> Dict[str, Tuple[str, int]]:
    features_dir = root / "features"
    feature_files = sorted(features_dir.glob("*.feature")) if features_dir.is_dir() else []
    if len(feature_files) != _EXPECTED_FEATURE_FILE_COUNT:
        findings.append(
            Finding(
                code="BDD-FEATURE-COUNT",
                path="features",
                line=0,
                message=(
                    f"expected {_EXPECTED_FEATURE_FILE_COUNT} .feature files under "
                    f"features/, found {len(feature_files)}"
                ),
            )
        )

    feature_core_tags: Dict[str, Tuple[str, int]] = {}
    for ff in feature_files:
        rel_feat = ff.relative_to(root).as_posix()
        try:
            raw_text = ff.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            findings.append(
                Finding(
                    code="BDD-FEATURE-READ-ERROR",
                    path=rel_feat,
                    line=0,
                    message=f"failed to read feature file: {exc}",
                )
            )
            continue

        in_docstring: Optional[str] = None
        pending_tags: List[Tuple[str, int]] = []

        for line_no, raw_line in enumerate(raw_text.splitlines(), start=1):
            stripped = raw_line.strip()
            if in_docstring is not None:
                if stripped.startswith(in_docstring):
                    in_docstring = None
                continue
            if stripped.startswith('"""'):
                if not (len(stripped) >= 6 and stripped.endswith('"""')):
                    in_docstring = '"""'
                continue
            if stripped.startswith("'''"):
                if not (len(stripped) >= 6 and stripped.endswith("'''")):
                    in_docstring = "'''"
                continue
            if not stripped or stripped.startswith("#"):
                continue

            if _GHERKIN_SCENARIO_RE.match(stripped):
                pending_tags.clear()
                continue

            section_match = _GHERKIN_SECTION_BREAK_RE.match(stripped)
            if section_match:
                for ptag, pline in pending_tags:
                    findings.append(
                        Finding(
                            code="BDD-CORE-TAG-NO-SCENARIO",
                            path=rel_feat,
                            line=pline,
                            message=(
                                f"{ptag} is not followed by Scenario or Scenario Outline "
                                f"before {stripped.split(':', 1)[0]}:"
                            ),
                        )
                    )
                pending_tags.clear()
                continue

            if stripped.startswith("@"):
                for tok in stripped.split():
                    if tok == "@core" or tok.startswith("@core:"):
                        if not _CORE_TAG_RE.match(tok):
                            findings.append(
                                Finding(
                                    code="BDD-CORE-TAG-INVALID",
                                    path=rel_feat,
                                    line=line_no,
                                    message=f"invalid core tag format: {tok!r}",
                                )
                            )
                        else:
                            if tok in feature_core_tags:
                                prev_file, prev_line = feature_core_tags[tok]
                                findings.append(
                                    Finding(
                                        code="BDD-CORE-TAG-DUPLICATE",
                                        path=rel_feat,
                                        line=line_no,
                                        message=(
                                            f"duplicate core tag {tok} "
                                            f"(previously at {prev_file}:{prev_line})"
                                        ),
                                    )
                                )
                            else:
                                feature_core_tags[tok] = (rel_feat, line_no)
                            pending_tags.append((tok, line_no))
                continue

            if pending_tags:
                for ptag, pline in pending_tags:
                    findings.append(
                        Finding(
                            code="BDD-CORE-TAG-NO-SCENARIO",
                            path=rel_feat,
                            line=pline,
                            message=f"{ptag} is not followed by Scenario or Scenario Outline",
                        )
                    )
                pending_tags.clear()

        for ptag, pline in pending_tags:
            findings.append(
                Finding(
                    code="BDD-CORE-TAG-NO-SCENARIO",
                    path=rel_feat,
                    line=pline,
                    message=f"{ptag} reaches EOF without Scenario or Scenario Outline",
                )
            )

    if len(feature_core_tags) != _EXPECTED_CORE_TAG_COUNT:
        findings.append(
            Finding(
                code="BDD-CORE-TAG-COUNT",
                path="features",
                line=0,
                message=(
                    f"expected {_EXPECTED_CORE_TAG_COUNT} unique @core:* tags across "
                    f"features/, found {len(feature_core_tags)}"
                ),
            )
        )

    return feature_core_tags


def _cross_check_core_tags(
    root: Path,
    feature_core_tags: Dict[str, Tuple[str, int]],
    core_comments: Sequence[_CoreTagComment],
    manifest_ok: bool,
    manifest_idents: Set[str],
    findings: List[Finding],
) -> None:
    if not (root / _SCENARIO_TEST_REL).is_file():
        findings.append(
            Finding(
                code="BDD-SCENARIO-FILE-MISSING",
                path=_SCENARIO_TEST_REL,
                line=0,
                message=f"missing {_SCENARIO_TEST_REL}",
            )
        )

    method_core_tags: Dict[Tuple[int, str], List[Tuple[str, int]]] = {}
    test_core_tags: Dict[str, List[Tuple[str, int, int]]] = {}

    for marker in core_comments:
        if marker.rel_path != _SCENARIO_TEST_REL:
            findings.append(
                Finding(
                    code="BDD-CORE-TAG-WRONG-FILE",
                    path=marker.rel_path,
                    line=marker.line,
                    message=f"BDD-CORE-TAG comment is only allowed in {_SCENARIO_TEST_REL}",
                )
            )
            continue

        match = _BDD_CORE_VALID_RE.match(marker.body)
        if not match:
            findings.append(
                Finding(
                    code="BDD-CORE-TAG-MALFORMED",
                    path=marker.rel_path,
                    line=marker.line,
                    message=f"malformed BDD-CORE-TAG comment: {marker.body!r}",
                )
            )
            continue

        tag = match.group(1)
        if marker.enclosing_ident is None or marker.enclosing_span_id is None:
            findings.append(
                Finding(
                    code="BDD-CORE-TAG-ORPHAN",
                    path=marker.rel_path,
                    line=marker.line,
                    message=f"BDD-CORE-TAG {tag} is outside any ClassDef test* method",
                )
            )
            continue

        if not marker.enclosing_is_active:
            findings.append(
                Finding(
                    code="BDD-SHADOWED-CORE-TAG",
                    path=marker.rel_path,
                    line=marker.line,
                    message=(
                        f"BDD-CORE-TAG {tag} is inside shadowed or non-toplevel "
                        f"test method {marker.enclosing_ident}"
                    ),
                )
            )
            continue

        if manifest_ok and marker.enclosing_ident not in manifest_idents:
            findings.append(
                Finding(
                    code="BDD-CORE-TAG-UNREGISTERED-METHOD",
                    path=marker.rel_path,
                    line=marker.line,
                    message=(
                        f"BDD-CORE-TAG {tag} is inside unregistered test method "
                        f"{marker.enclosing_ident}"
                    ),
                )
            )

        method_core_tags.setdefault(
            (marker.enclosing_span_id, marker.enclosing_ident), []
        ).append((tag, marker.line))
        test_core_tags.setdefault(tag, []).append(
            (marker.enclosing_ident, marker.enclosing_span_id, marker.line)
        )

    for (_, method_ident), tag_list in sorted(method_core_tags.items()):
        if len(tag_list) > 1:
            tags_str = ", ".join(tag for tag, _ in tag_list)
            findings.append(
                Finding(
                    code="BDD-CORE-TAG-MULTIPLE-IN-METHOD",
                    path=_SCENARIO_TEST_REL,
                    line=tag_list[0][1],
                    message=(
                        f"test method {method_ident} defines multiple "
                        f"BDD-CORE-TAG markers: {tags_str}"
                    ),
                )
            )

    for tag, occs in sorted(test_core_tags.items()):
        if len(occs) > 1:
            findings.append(
                Finding(
                    code="BDD-CORE-TAG-DUPLICATE-IN-TESTS",
                    path=_SCENARIO_TEST_REL,
                    line=occs[1][2],
                    message=f"duplicate BDD-CORE-TAG {tag} in {_SCENARIO_TEST_REL}",
                )
            )

    feature_tag_set = set(feature_core_tags.keys())
    test_tag_set = set(test_core_tags.keys())

    for missing_tag in sorted(feature_tag_set - test_tag_set):
        feat_rel, feat_line = feature_core_tags[missing_tag]
        findings.append(
            Finding(
                code="BDD-CORE-TAG-MISSING-IN-TESTS",
                path=feat_rel,
                line=feat_line,
                message=(
                    f"core feature tag {missing_tag} has no matching "
                    f"BDD-CORE-TAG in {_SCENARIO_TEST_REL}"
                ),
            )
        )

    for drifted_tag in sorted(test_tag_set - feature_tag_set):
        method_ident, _, test_line = test_core_tags[drifted_tag][0]
        findings.append(
            Finding(
                code="BDD-CORE-TAG-DRIFTED",
                path=_SCENARIO_TEST_REL,
                line=test_line,
                message=(
                    f"BDD-CORE-TAG {drifted_tag} in {method_ident} does not match "
                    f"any @core:* tag in features/*.feature"
                ),
            )
        )


def verify_bdd_trace(root: Path) -> List[Finding]:
    """Verify bidirectional traceability across .tests.md, AC-ASSERT comments, and .feature @core tags."""
    resolved_root = Path(root).resolve()
    findings: List[Finding] = []

    manifest_ok, manifest_entries, by_case, manifest_idents = _parse_manifest(
        resolved_root, findings
    )
    parsed_idents, ac_assert_by_case, core_comments = _scan_test_files(
        resolved_root, manifest_ok, manifest_entries, by_case, findings
    )
    if manifest_ok:
        _cross_check_manifest_and_asserts(
            manifest_entries,
            by_case,
            parsed_idents,
            ac_assert_by_case,
            findings,
        )

    feature_core_tags = _parse_feature_core_tags(resolved_root, findings)
    _cross_check_core_tags(
        resolved_root,
        feature_core_tags,
        core_comments,
        manifest_ok,
        manifest_idents,
        findings,
    )
    return findings


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="verify_bdd_trace.py",
        description="Verify bidirectional BDD traceability across manifest, tests, and features.",
        allow_abbrev=False,
    )
    parser.add_argument(
        "--root",
        default=".",
        help="Target repository root directory (defaults to current working directory).",
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    """CLI entrypoint for bidirectional BDD traceability verification."""
    parser = _build_parser()
    try:
        args = parser.parse_args(list(argv) if argv is not None else None)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else 2

    root = Path(args.root)
    if not root.exists() or not root.is_dir():
        print(
            f"Error: --root directory does not exist: {args.root}",
            file=sys.stderr,
        )
        return 2

    try:
        findings = verify_bdd_trace(root)
    except OSError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    if not findings:
        print("PASS: verify_bdd_trace (0 findings)")
        return 0

    for item in findings:
        safe_code = _escape_single_line(item.code)
        safe_path = _escape_single_line(item.path)
        safe_msg = _escape_single_line(item.message)
        print(f"[FAIL] {safe_code} {safe_path}:{item.line} {safe_msg}")
    print(f"FAIL: verify_bdd_trace ({len(findings)} findings)")
    return 1


if __name__ == "__main__":
    sys.exit(main())
