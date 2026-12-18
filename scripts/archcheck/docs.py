from __future__ import annotations

# Documentation, ubiquitous language, ADR, link, and Mermaid checker.

import json
import posixpath
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from archcheck.common import (
    Finding,
    iter_worktree_unignored_files,
    list_git_tracked_files,
    load_json,
)

REQUIRED_DOC_FILES: Tuple[str, ...] = (
    "README.md",
    "docs/glossary.md",
    "docs/architecture.md",
    "docs/overlay-and-rollback.md",
)

REQUIRED_ADR_SECTIONS: Tuple[str, ...] = (
    "狀態",
    "背景",
    "決策",
    "後果",
    "替代方案",
)

REQUIRED_CONCRETE_MODELS: Tuple[str, ...] = (
    "kev-0.8b",
    "kev-4b",
    "laya-multilingual",
)

REQUIRED_CANONICAL_TERMS: Tuple[Tuple[str, str, str], ...] = (
    ("Decision Engine", "決策引擎", "actor_component"),
    ("Context Assembler", "上下文組裝器", "actor_component"),
    ("Policy Generator", "策略生成器", "actor_component"),
    ("Fast Evaluator", "快思考評估器", "actor_component"),
    ("Final Executor", "最終執行器", "actor_component"),
    ("Search Tree", "搜尋樹", "tree_state_entity"),
    ("State Node", "狀態節點", "tree_state_entity"),
    ("Candidate Action", "候選行動", "tree_state_entity"),
    ("Golden Trajectory", "黃金軌跡", "tree_state_entity"),
    ("Node Selection", "節點選擇", "action_primitive"),
    ("Action Expansion", "行動擴展", "action_primitive"),
    ("Dynamic Pruning", "動態剪枝", "action_primitive"),
    ("Early Stopping", "早停檢查", "action_primitive"),
    ("Value Scoring", "價值打分", "action_primitive"),
    ("Backpropagation", "反向傳播", "action_primitive"),
)

REQUIRED_PRIMITIVE_LABELS: Dict[str, str] = {
    "Dynamic Pruning": "Choice",
    "Early Stopping": "Noul",
    "Value Scoring": "Score",
}

REQUIRED_ACTION_PRIMITIVES: Tuple[str, ...] = (
    "Node Selection",
    "Action Expansion",
    "Dynamic Pruning",
    "Early Stopping",
    "Value Scoring",
    "Backpropagation",
)

ALLOWED_DIAGRAM_KINDS: Set[str] = {
    "flowchart",
    "sequenceDiagram",
    "stateDiagram-v2",
    "erDiagram",
}

REQUIRED_ARCH_DIAGRAM_KINDS: Tuple[str, ...] = (
    "flowchart",
    "sequenceDiagram",
    "stateDiagram-v2",
)

FLOWCHART_DIRECTIONS: Set[str] = {"TB", "TD", "BT", "RL", "LR"}

LINK_CHECK_EXACT_TARGETS: Set[str] = {"README.md", "docs", "schemas", "config"}
LINK_CHECK_PREFIXES: Tuple[str, ...] = ("docs/", "schemas/", "config/")

ADR_FILENAME_RE = re.compile(r"^ADR-(\d{3})-([a-z0-9-]+)\.md$")
HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*#*$")
HEADING_PREFIX_RE = re.compile(r"^(?:\d+(?:\.\d+)*[.、):：]?\s*|[(（]\d+[)）]\s*)")
FENCE_OPEN_RE = re.compile(r"^(`{3,}|~{3,})(.*)$")
MERMAID_OPEN_RE = re.compile(r"^(`{3,}|~{3,})\s*mermaid(?:\s+.*)?$", re.IGNORECASE)
INLINE_CODE_RE = re.compile(r"`[^`]*`")
MD_LINK_RE = re.compile(r"(?<!!)\[[^\]]*\]\(([^)]+)\)")
MD_REF_DEF_RE = re.compile(r"^\s{0,3}\[([^\]]+)\]:\s*(.+?)\s*$")
MD_REF_LINK_RE = re.compile(r"(?<!!)\[([^\]]+)\]\[([^\]]*)\]")
MD_SHORTCUT_REF_RE = re.compile(r"(?<!!)\[([^\]]+)\](?![(\[:])")
WIN_DRIVE_RE = re.compile(r"^[A-Za-z]:[/\\]")

SEQ_BLOCK_OPEN_RE = re.compile(r"^\s*(?:alt|opt|loop|par|critical|break|rect|box)\b")
SEQ_BRANCH_RE = re.compile(r"^\s*(?:else|and|option)\b")
BLOCK_END_RE = re.compile(r"^\s*end\s*$")
SUBGRAPH_LINE_RE = re.compile(r"^\s*subgraph(?:\s+(.*))?$")
SUBGRAPH_ID_LABEL_RE = re.compile(r"^([A-Za-z0-9_.-]+)\s*\[(.*)\]$")

FLOWCHART_DIRECTIVE_PATTERNS: Tuple[re.Pattern[str], ...] = (
    re.compile(r"^\s*direction\s+(?:TB|TD|BT|RL|LR)\s*$"),
    re.compile(r"^\s*classDef\s+[A-Za-z0-9_-]+\s+\S.*$"),
    re.compile(r"^\s*class\s+[A-Za-z0-9_,-]+\s+[A-Za-z0-9_,-]+\s*$"),
    re.compile(r"^\s*style\s+[A-Za-z0-9_,-]+\s+\S.*$"),
    re.compile(r"^\s*linkStyle\s+(?:default|\d+(?:\s*,\s*\d+)*)\s+\S.*$"),
    re.compile(r"^\s*click\s+[A-Za-z0-9_.-]+\s+\S.*$"),
    re.compile(r"^\s*(?:accTitle|accDescr)\s*:\s*\S.*$"),
)
FLOWCHART_DIRECT_EDGE_RE = re.compile(
    r"^(?:"
    r"<-\.+->|-\.+->|-\.+-|"
    r"<={2,}>|={2,}>|={3,}|"
    r"~{3,}|"
    r"x-{2,}x(?=$|\s|\|)|o-{2,}o(?=$|\s|\|)|"
    r"-{2,}[xo](?=$|\s|\|)|"
    r"<-{2,}>|-{2,}>|-{3,}"
    r")(?![-=.~<>+!])"
)
FLOWCHART_BIDIR_EDGE_START_RE = re.compile(r"^[xo]-{2,}[xo](?=$|\s|\|)")
FLOWCHART_CLASS_SUFFIX_RE = re.compile(r"^:::[A-Za-z_][A-Za-z0-9_-]*")
SEQ_BAD_ARROW_RE = re.compile(r"<-->|==>|=>|~~>|(?<!<)<--(?![>])")
SEQ_CONTROL_OR_DECL_RE = re.compile(
    r"^\s*(?:participant|actor|autonumber|title|accTitle|accDescr|Note|alt|else|opt|loop|par|and|critical|option|break|rect|box|end|activate|deactivate|link|links|properties|details|create|destroy)\b",
    re.IGNORECASE,
)
SEQ_PARTICIPANT_AS_RE = re.compile(
    r'^\s*(?:create\s+)?(?:participant|actor)\s+("[^"]+"|[^\s]+)(?:\s+as\s+(.+?))?\s*$',
    re.IGNORECASE,
)
SEQ_MESSAGE_RE = re.compile(
    r'^\s*(?:"[^"]+"|[A-Za-z0-9_.-]+)\s*(?:<<-->>|<<->>|-->>|->>|-->|->|--x|-x|--\)|-\))[+-]?\s*(?:"[^"]+"|[A-Za-z0-9_.-]+)\s*:.*$'
)
STATE_BAD_ARROW_RE = re.compile(
    r"(?<![-.=])->>?|-->>|<--(?![>])|<-(?!-)|<->|<-->|(?<!=)=>(?!>)|==>|~~>"
)
STATE_NON_TRANSITION_RE = re.compile(
    r"^\s*(?:state|note|end\s+note|direction|classDef|class|style|accTitle|accDescr)\b",
    re.IGNORECASE,
)
STATE_AS_LABEL_RE = re.compile(
    r"^\s*state\s+(.+?)\s+as\s+[A-Za-z0-9_.-]+(?:\s*\{)?\s*$"
)
ER_ATTR_BLOCK_OPEN_RE = re.compile(r'^\s*(?:"[^"]+"|[A-Za-z0-9_.-]+)\s*\{\s*$')
ER_ATTR_BLOCK_CLOSE_RE = re.compile(r"^\s*\}\s*$")
ER_ENTITY_ONLY_RE = re.compile(r'^\s*(?:"[^"]+"|[A-Za-z0-9_.-]+)\s*$')
ER_VALID_REL_RE = re.compile(
    r'^\s*(?:"[^"]+"|[A-Za-z0-9_.-]+)\s+(?:[|}]o|[|}][|])(?:--|\.\.)(?:o[|{]|[|][|{])\s+(?:"[^"]+"|[A-Za-z0-9_.-]+)\s*:\s*\S.*$'
)
ER_ATTR_LINE_RE = re.compile(
    r'^\s*[A-Za-z0-9_.\[\]()-]+\s+[A-Za-z0-9_.-]+(?:\s+(?:PK|FK|UK)(?:\s*,\s*(?:PK|FK|UK))*)?(?:\s+"[^"]*")?\s*$'
)

FLOWCHART_DIRECTIVE_RE = re.compile(
    r"^\s*(?:classDef|class|style|linkStyle|click|direction|accTitle|accDescr)\b"
)
NODE_SHAPES: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    ("(((", (")))",)),
    ("((", ("))",)),
    ("([", ("])",)),
    ("[(", (")]",)),
    ("[[", ("]]",)),
    ("{{", ("}}",)),
    ("[/", ("/]", "\\]")),
    ("[\\", ("\\]", "/]")),
    ("[", ("]",)),
    ("(", (")",)),
    ("{", ("}",)),
    (">", ("]",)),
)
SPECIAL_LABEL_CHARS: Set[str] = set("()/\\:[]{}<>")


def _default_abstract_term() -> str:
    return "".join(("Jev", " AI"))


def _read_utf8_file(
    path: Path,
    rel_path: str,
    check_code: str,
) -> Tuple[Optional[str], List[Finding]]:
    try:
        if path.is_symlink():
            return None, [
                Finding(
                    code=check_code,
                    path=rel_path,
                    message=f"symlink file is not allowed: {rel_path}",
                )
            ]
        raw = path.read_bytes()
    except (FileNotFoundError, IsADirectoryError):
        return None, [
            Finding(
                code=check_code,
                path=rel_path,
                message=f"missing file: {rel_path}",
            )
        ]
    except OSError as exc:
        detail = exc.strerror or type(exc).__name__
        return None, [
            Finding(
                code=check_code,
                path=rel_path,
                message=f"failed to read {rel_path}: {detail}",
            )
        ]

    try:
        return raw.decode("utf-8"), []
    except UnicodeDecodeError as exc:
        return None, [
            Finding(
                code=check_code,
                path=rel_path,
                message=f"invalid UTF-8 in {rel_path}: {exc.reason}",
            )
        ]


def _validate_terms_config(
    root: Path,
    findings: List[Finding],
) -> Optional[Dict[str, Any]]:
    terms_rel = "config/terms.json"
    data, load_findings = load_json(root / "config" / "terms.json", "DOC-TERMS", root=root)
    if load_findings:
        findings.extend(load_findings)
        return None
    if not isinstance(data, dict):
        findings.append(
            Finding(code="DOC-TERMS", path=terms_rel, message="terms.json must be a JSON object")
        )
        return None

    schema_version = data.get("schema_version")
    if isinstance(schema_version, bool) or schema_version != 1:
        findings.append(
            Finding(
                code="DOC-TERMS",
                path=terms_rel,
                message="schema_version must equal 1",
            )
        )

    canonical_terms = data.get("canonical_terms")
    valid_terms = True
    seen_en: Set[str] = set()
    seen_zh: Set[str] = set()
    seen_pairs: Set[Tuple[str, str, str]] = set()
    category_counts: Dict[str, int] = {
        "actor_component": 0,
        "tree_state_entity": 0,
        "action_primitive": 0,
    }
    action_primitives_seen: Set[str] = set()
    primitive_map: Dict[str, str] = {}

    if not isinstance(canonical_terms, list):
        findings.append(
            Finding(
                code="DOC-TERMS",
                path=terms_rel,
                message="canonical_terms must be a list",
            )
        )
        valid_terms = False
    else:
        for idx, item in enumerate(canonical_terms):
            if not isinstance(item, dict):
                findings.append(
                    Finding(
                        code="DOC-TERMS",
                        path=terms_rel,
                        message=f"canonical_terms[{idx}] must be an object",
                    )
                )
                valid_terms = False
                continue
            en_val = item.get("en")
            zh_val = item.get("zh")
            cat_val = item.get("category")
            if (
                not isinstance(en_val, str)
                or not en_val.strip()
                or not isinstance(zh_val, str)
                or not zh_val.strip()
                or not isinstance(cat_val, str)
                or cat_val not in category_counts
            ):
                findings.append(
                    Finding(
                        code="DOC-TERMS",
                        path=terms_rel,
                        message=f"canonical_terms[{idx}] has invalid en/zh/category",
                    )
                )
                valid_terms = False
                continue
            if en_val in seen_en or zh_val in seen_zh:
                findings.append(
                    Finding(
                        code="DOC-TERMS",
                        path=terms_rel,
                        message=f"duplicate canonical term: {en_val} / {zh_val}",
                    )
                )
                valid_terms = False
            seen_en.add(en_val)
            seen_zh.add(zh_val)
            seen_pairs.add((en_val, zh_val, cat_val))
            category_counts[cat_val] += 1
            if cat_val == "action_primitive":
                action_primitives_seen.add(en_val)
                prim_val = item.get("primitive")
                if isinstance(prim_val, str) and prim_val.strip():
                    primitive_map[en_val] = prim_val

        if len(canonical_terms) != 15:
            findings.append(
                Finding(
                    code="DOC-TERMS",
                    path=terms_rel,
                    message=f"canonical_terms must have 15 entries, got {len(canonical_terms)}",
                )
            )
            valid_terms = False
        if (
            category_counts["actor_component"] != 5
            or category_counts["tree_state_entity"] != 4
            or category_counts["action_primitive"] != 6
        ):
            findings.append(
                Finding(
                    code="DOC-TERMS",
                    path=terms_rel,
                    message="canonical_terms category counts must be 5/4/6",
                )
            )
            valid_terms = False
        missing_prims = [
            term for term in REQUIRED_ACTION_PRIMITIVES if term not in action_primitives_seen
        ]
        if missing_prims:
            findings.append(
                Finding(
                    code="DOC-TERMS",
                    path=terms_rel,
                    message=f"missing action_primitive terms: {', '.join(missing_prims)}",
                )
            )
            valid_terms = False
        if seen_pairs != set(REQUIRED_CANONICAL_TERMS):
            findings.append(
                Finding(
                    code="DOC-TERMS",
                    path=terms_rel,
                    message="canonical_terms must exactly match the 15 required (en, zh, category) entries",
                )
            )
            valid_terms = False
        for en_name, expected_prim in REQUIRED_PRIMITIVE_LABELS.items():
            if primitive_map.get(en_name) != expected_prim:
                findings.append(
                    Finding(
                        code="DOC-TERMS",
                        path=terms_rel,
                        message=f"{en_name} must specify primitive={expected_prim!r}",
                    )
                )
                valid_terms = False

    model_mapping = data.get("model_mapping")
    if not isinstance(model_mapping, dict):
        findings.append(
            Finding(
                code="DOC-TERMS",
                path=terms_rel,
                message="model_mapping must be an object",
            )
        )
        valid_terms = False
    else:
        abstract_val = model_mapping.get("abstract")
        concrete_val = model_mapping.get("concrete")
        if not isinstance(abstract_val, str) or abstract_val != _default_abstract_term():
            findings.append(
                Finding(
                    code="DOC-TERMS",
                    path=terms_rel,
                    message="model_mapping.abstract must match the required abstract model name",
                )
            )
            valid_terms = False
        if (
            not isinstance(concrete_val, list)
            or not all(isinstance(m, str) and m.strip() for m in concrete_val)
            or len(concrete_val) != len(REQUIRED_CONCRETE_MODELS)
            or set(concrete_val) != set(REQUIRED_CONCRETE_MODELS)
        ):
            findings.append(
                Finding(
                    code="DOC-TERMS",
                    path=terms_rel,
                    message=(
                        "model_mapping.concrete must match "
                        + ", ".join(REQUIRED_CONCRETE_MODELS)
                    ),
                )
            )
            valid_terms = False

    forbidden_synonyms = data.get("forbidden_synonyms")
    canonical_name_set = {en_n for en_n, _zh_n, _c in REQUIRED_CANONICAL_TERMS} | {
        zh_n for _en_n, zh_n, _c in REQUIRED_CANONICAL_TERMS
    }
    if (
        not isinstance(forbidden_synonyms, dict)
        or not forbidden_synonyms
        or not all(
            isinstance(k, str) and k.strip() and isinstance(v, str) and v.strip()
            for k, v in forbidden_synonyms.items()
        )
    ):
        findings.append(
            Finding(
                code="DOC-TERMS",
                path=terms_rel,
                message="forbidden_synonyms must be a non-empty string mapping",
            )
        )
        valid_terms = False
    else:
        unknown_targets = sorted(
            {
                v.strip()
                for v in forbidden_synonyms.values()
                if v.strip() not in canonical_name_set
            }
        )
        if unknown_targets:
            findings.append(
                Finding(
                    code="DOC-TERMS",
                    path=terms_rel,
                    message="forbidden_synonyms target must be a canonical term: "
                    + ", ".join(unknown_targets),
                )
            )
            valid_terms = False

    return data if valid_terms else None


def _check_required_docs(root: Path, findings: List[Finding]) -> Dict[str, str]:
    loaded: Dict[str, str] = {}
    for rel_path in REQUIRED_DOC_FILES:
        file_path = root / rel_path
        if file_path.is_symlink():
            findings.append(
                Finding(
                    code="DOC-MISSING",
                    path=rel_path,
                    message=f"symlink documentation file is not allowed: {rel_path}",
                )
            )
            continue
        if not file_path.exists() or not file_path.is_file():
            findings.append(
                Finding(
                    code="DOC-MISSING",
                    path=rel_path,
                    message=f"missing required documentation file: {rel_path}",
                )
            )
            continue
        text, read_findings = _read_utf8_file(file_path, rel_path, "DOC-MISSING")
        if read_findings or text is None:
            findings.extend(read_findings)
            continue
        if not text.strip():
            findings.append(
                Finding(
                    code="DOC-MISSING",
                    path=rel_path,
                    message=f"required documentation file is empty: {rel_path}",
                )
            )
            continue
        loaded[rel_path] = text
    return loaded


def _normalize_heading_title(raw_title: str) -> str:
    stripped = HEADING_PREFIX_RE.sub("", raw_title.strip())
    return stripped.strip()


def _matches_adr_section(normalized_title: str, section_name: str) -> bool:
    if normalized_title == section_name:
        return True
    if not normalized_title.startswith(section_name):
        return False
    next_char = normalized_title[len(section_name)]
    return next_char in (" ", "\t", "(", "（", ":", "：", "-", "—", "/")


def _mask_html_comments_outside_fences(text: str) -> str:
    """Replace HTML comments outside fenced/inline code with spaces, preserving line numbers."""
    out_lines: List[str] = []
    fence_marker: Optional[str] = None
    in_html_comment = False

    for raw_line in text.splitlines():
        if in_html_comment:
            close_idx = raw_line.find("-->")
            if close_idx == -1:
                out_lines.append(" " * len(raw_line))
                continue
            raw_line = (" " * (close_idx + 3)) + raw_line[close_idx + 3 :]
            in_html_comment = False

        stripped = raw_line.strip()
        fence_match = FENCE_OPEN_RE.match(stripped)
        if fence_match:
            marker = fence_match.group(1)
            if fence_marker is None:
                fence_marker = marker
                out_lines.append(raw_line)
                continue
            if (
                marker[0] == fence_marker[0]
                and len(marker) >= len(fence_marker)
                and not fence_match.group(2).strip()
            ):
                fence_marker = None
                out_lines.append(raw_line)
                continue

        if fence_marker is not None:
            out_lines.append(raw_line)
            continue

        chars: List[str] = []
        i = 0
        n = len(raw_line)
        in_inline_code = False
        tick_len = 0
        while i < n:
            if in_html_comment:
                end_pos = raw_line.find("-->", i)
                if end_pos == -1:
                    chars.append(" " * (n - i))
                    i = n
                    break
                chars.append(" " * (end_pos + 3 - i))
                i = end_pos + 3
                in_html_comment = False
                continue

            if in_inline_code:
                if raw_line.startswith("`" * tick_len, i) and (
                    i + tick_len == n or raw_line[i + tick_len] != "`"
                ):
                    chars.append("`" * tick_len)
                    i += tick_len
                    in_inline_code = False
                    continue
                chars.append(raw_line[i])
                i += 1
                continue

            if raw_line[i] == "`":
                j = i
                while j < n and raw_line[j] == "`":
                    j += 1
                run = j - i
                if ("`" * run) in raw_line[j:]:
                    in_inline_code = True
                    tick_len = run
                    chars.append("`" * run)
                    i = j
                    continue

            if raw_line.startswith("<!--", i):
                in_html_comment = True
                chars.append("    ")
                i += 4
                continue

            chars.append(raw_line[i])
            i += 1

        out_lines.append("".join(chars))

    return "\n".join(out_lines)


_ADR_REJECTED_STATUS_RE = re.compile(
    r"(?:已否決|否決|已廢棄|廢棄|已拒絕|不採用|\brejected\b|\bdeprecated\b|\bsuperseded\b)",
    re.IGNORECASE,
)
_ADR_INLINE_REJECTED_OPTION_RE = re.compile(
    r"(?:[(（\[]\s*(?:已否決|否決|不採用|未採用|已放棄|rejected)\s*[)）\]]|^\s*[-*0-9.)]+\s*[^：\n]{0,30}(?:已否決|否決方案|不採用|未採用)\s*[：:]?)",
    re.IGNORECASE,
)
_REJECTED_SUBHEADING_RE = re.compile(
    r"(?:已否決|否決方案|不採用|未採用|放棄方案|淘汰方案|替代方案|\brejected\b|\bdiscarded\b|\bnot\s+adopted\b)",
    re.IGNORECASE,
)


def _filter_adopted_markdown_lines(lines_slice: Sequence[str]) -> List[str]:
    adopted: List[str] = []
    fence_marker: Optional[str] = None
    rejected_sub_level: Optional[int] = None
    skip_rejected_indent: Optional[int] = None

    for raw_ln in lines_slice:
        stripped = raw_ln.strip()
        fence_match = FENCE_OPEN_RE.match(stripped)
        if fence_match:
            marker = fence_match.group(1)
            if fence_marker is None:
                fence_marker = marker
            elif (
                stripped.startswith(fence_marker[0] * len(fence_marker))
                and not fence_match.group(2).strip()
            ):
                fence_marker = None
            if rejected_sub_level is None and skip_rejected_indent is None:
                adopted.append(raw_ln)
            continue

        if fence_marker is not None:
            if rejected_sub_level is None and skip_rejected_indent is None:
                adopted.append(raw_ln)
            continue

        h_match = HEADING_RE.match(stripped)
        if h_match:
            lvl = len(h_match.group(1))
            title = _normalize_heading_title(h_match.group(2))
            skip_rejected_indent = None
            if rejected_sub_level is not None and lvl <= rejected_sub_level:
                rejected_sub_level = None
            if rejected_sub_level is None and _REJECTED_SUBHEADING_RE.search(title):
                rejected_sub_level = lvl
                continue
            if rejected_sub_level is not None:
                continue
            adopted.append(raw_ln)
            continue

        if rejected_sub_level is not None:
            continue

        indent = len(raw_ln) - len(raw_ln.lstrip(" \t"))
        if skip_rejected_indent is not None:
            if not stripped or indent > skip_rejected_indent:
                continue
            skip_rejected_indent = None

        if _ADR_INLINE_REJECTED_OPTION_RE.search(raw_ln):
            skip_rejected_indent = indent
            continue

        adopted.append(raw_ln)

    return adopted


def _extract_adr_sections(
    text: str,
) -> Tuple[List[str], Dict[str, Tuple[int, int, int]]]:
    visible_text = _mask_html_comments_outside_fences(text)
    lines = visible_text.splitlines()
    headings: List[Tuple[int, int, str]] = []
    fence_marker: Optional[str] = None

    for idx, line in enumerate(lines, start=1):
        fence_match = FENCE_OPEN_RE.match(line.strip())
        if fence_match:
            marker = fence_match.group(1)
            if fence_marker is None:
                fence_marker = marker
            elif (
                line.strip().startswith(fence_marker[0] * len(fence_marker))
                and not fence_match.group(2).strip()
            ):
                fence_marker = None
            continue
        if fence_marker is not None:
            continue

        h_match = HEADING_RE.match(line.strip())
        if h_match:
            level = len(h_match.group(1))
            title = _normalize_heading_title(h_match.group(2))
            headings.append((idx, level, title))

    matched_sections: Dict[str, Tuple[int, int, int]] = {}
    for h_idx, (lineno, level, title) in enumerate(headings):
        for sec in REQUIRED_ADR_SECTIONS:
            if sec not in matched_sections and _matches_adr_section(title, sec):
                end_line = len(lines)
                for next_lineno, next_level, _next_title in headings[h_idx + 1 :]:
                    if next_level <= level:
                        end_line = next_lineno - 1
                        break
                matched_sections[sec] = (lineno, end_line, level)
    return lines, matched_sections


def _check_adr_sections(
    rel_path: str,
    text: str,
    findings: List[Finding],
) -> None:
    lines, matched_sections = _extract_adr_sections(text)

    for sec in REQUIRED_ADR_SECTIONS:
        if sec not in matched_sections:
            findings.append(
                Finding(
                    code="DOC-ADR-SECTION",
                    path=rel_path,
                    message=f"missing required ADR section: {sec}",
                )
            )
            continue
        start_line, end_line, _level = matched_sections[sec]
        body_lines = lines[start_line:end_line]
        has_substance = False
        substance_lines: List[str] = []
        in_html_comment = False
        for raw_body_line in body_lines:
            stripped = raw_body_line.strip()
            if not stripped:
                continue
            if stripped.startswith("<!--"):
                if "-->" not in stripped:
                    in_html_comment = True
                continue
            if in_html_comment:
                if "-->" in stripped:
                    in_html_comment = False
                continue
            if re.match(r"^[-*_]{3,}$", stripped):
                continue
            if HEADING_RE.match(stripped):
                continue
            has_substance = True
            substance_lines.append(stripped)
        if not has_substance:
            findings.append(
                Finding(
                    code="DOC-ADR-SECTION",
                    path=rel_path,
                    message=f"empty content in ADR section: {sec}",
                    line=start_line,
                )
            )
        elif sec == "狀態" and _ADR_REJECTED_STATUS_RE.search("\n".join(substance_lines)):
            findings.append(
                Finding(
                    code="DOC-ADR-SECTION",
                    path=rel_path,
                    message="ADR status must be active/accepted, not rejected or deprecated",
                    line=start_line,
                )
            )


def _check_adrs(
    root: Path,
    findings: List[Finding],
) -> Tuple[Dict[str, str], Dict[int, List[str]]]:
    adr_dir = root / "docs" / "adr"
    adr_texts: Dict[str, str] = {}
    by_number: Dict[int, List[str]] = {n: [] for n in range(1, 11)}

    if not adr_dir.exists() or not adr_dir.is_dir():
        findings.append(
            Finding(
                code="DOC-ADR-COUNT",
                path="docs/adr",
                message="missing docs/adr directory",
            )
        )
        return adr_texts, by_number

    try:
        entries = sorted(adr_dir.iterdir(), key=lambda p: p.name)
    except OSError as exc:
        detail = exc.strerror or type(exc).__name__
        findings.append(
            Finding(
                code="DOC-ADR-COUNT",
                path="docs/adr",
                message=f"failed to list docs/adr: {detail}",
            )
        )
        return adr_texts, by_number

    for entry in entries:
        rel_path = f"docs/adr/{entry.name}"
        if entry.is_dir():
            findings.append(
                Finding(
                    code="DOC-ADR-COUNT",
                    path=rel_path,
                    message=f"unexpected directory in docs/adr: {entry.name}",
                )
            )
            continue
        if not entry.name.endswith(".md"):
            findings.append(
                Finding(
                    code="DOC-ADR-COUNT",
                    path=rel_path,
                    message=f"unexpected non-markdown file in docs/adr: {entry.name}",
                )
            )
            continue
        match = ADR_FILENAME_RE.match(entry.name)
        if not match:
            findings.append(
                Finding(
                    code="DOC-ADR-COUNT",
                    path=rel_path,
                    message=f"invalid ADR filename (expected ADR-0NN-<slug>.md): {entry.name}",
                )
            )
            continue
        num = int(match.group(1))
        slug = match.group(2)
        if num < 1 or num > 10 or not any(ch.isalnum() for ch in slug):
            findings.append(
                Finding(
                    code="DOC-ADR-COUNT",
                    path=rel_path,
                    message=f"ADR number must be 001..010 with non-empty slug: {entry.name}",
                )
            )
            continue

        by_number[num].append(rel_path)
        text, read_findings = _read_utf8_file(entry, rel_path, "DOC-ADR-SECTION")
        if read_findings or text is None:
            findings.extend(read_findings)
            continue
        adr_texts[rel_path] = text
        _check_adr_sections(rel_path, text, findings)

    for num in range(1, 11):
        matches = by_number[num]
        if not matches:
            findings.append(
                Finding(
                    code="DOC-ADR-COUNT",
                    path="docs/adr",
                    message=f"missing ADR-{num:03d}-<slug>.md",
                )
            )
        elif len(matches) > 1:
            for dup_path in matches:
                findings.append(
                    Finding(
                        code="DOC-ADR-COUNT",
                        path=dup_path,
                        message=f"duplicate ADR number {num:03d}: {dup_path}",
                    )
                )

    return adr_texts, by_number


_NEGATION_PREFIX_RE = re.compile(
    r"(?:禁止|不得|不可(?!用)|拒絕|尚未|暫不|暫未|未採用|未支援|未提供|未注入|未完整注入|未紀錄|未記錄|未實作|已移除|已廢棄|不供|不用於|不使用|不採用|不採|不將|不把|不進行|不注入|不完整注入|不執行|不紀錄|不記錄|不儲存|不寫入|不保存|不保留|不作為|不支援|不允許|不透過|不經由|不對應|不映射|不屬於|非屬|並非|非無狀態|無須|不必|免除|跳過|略過|排除|放棄|捨棄|禁用|勿)"
)
_DOUBLE_NEGATION_RE = re.compile(
    r"(?:禁止|不得|不可(?!用)|不允許|嚴禁|切勿|不)\s*(?:拒絕|禁止|阻擋|攔截|停用|停止|不落盤|不寫入)"
)
_EXCLUSIVE_ONLY_RECORD_RE = re.compile(
    r"(?:只|僅)\s*(?:紀錄|記錄|儲存|寫入|保存|保留)"
)
_DISJUNCTIVE_BRANCH_RE = re.compile(
    r"(?:其中一個|其中之一|擇一|二選一|任一分支|\beither\b|\bxor\b|\bChosen\s*(?:或|或者|\bor\b)\s*Rejected\b|\bRejected\s*(?:或|或者|\bor\b)\s*Chosen\b)",
    re.IGNORECASE,
)
_CONJUNCTIVE_CHOSEN_REJECTED_RE = re.compile(
    r"(?:\bChosen\b[^。；;\n]{0,24}(?:與|及|以及|和|並|且|連同|/|／|、|\band\b)[^。；;\n]{0,24}\bRejected\b|\bRejected\b[^。；;\n]{0,24}(?:與|及|以及|和|並|且|連同|/|／|、|\band\b)[^。；;\n]{0,24}\bChosen\b)",
    re.IGNORECASE,
)
_L1_EXCLUSION_RE = re.compile(
    r"(?:不含|不包含|不包括|不帶|不附帶|不納入|不注入|不載入|不提供|不傳入|免注入|除外|排除|省略|略去|捨去|捨棄|丟棄|忽略|無視|跳過|略過|遺漏|漏掉|缺少|缺乏|\bwithout\b|\bexclud(?:e|ed|ing)\b|\bomit(?:ted|ting)?\b|\bignor(?:e|ed|ing)\b|\bdrop(?:ped|ping)?\b)",
    re.IGNORECASE,
)
_NEGATED_L1_EXCLUSION_SPAN_RE = re.compile(
    r"(?:不得|禁止|不可(?!用)|嚴禁|切勿|絕不|絕不可|不允許|不會|未|不)"
    r"\s*(?:任意|隨意|自行|部分)?"
    r"\s*(?:排除|省略|略去|捨去|捨棄|丟棄|忽略|無視|跳過|略過|遺漏|漏掉|缺少)"
    r"|\b(?:must\s+not|shall\s+not|cannot|can\s*not|do\s+not|does\s+not|never|no)\s+"
    r"(?:exclud(?:e|ing)|omit(?:ting)?|ignor(?:e|ing)|drop(?:ping)?|skip(?:ping)?)\b",
    re.IGNORECASE,
)
_L1_STATEFUL_DEPENDENCY_RE = re.compile(
    r"(?:(?:依賴|仰賴|保留|維持|共享|沿用)[^，,。；;\n]{0,24}(?:跨請求|跨呼叫|跨輪|隱式狀態|對話狀態|session\s*state)|\bstateful\b)",
    re.IGNORECASE,
)
_L1_STATEFUL_NEGATED_RE = re.compile(
    r"(?:不依賴|不仰賴|不保留|不維持|不共享|不沿用|無跨請求|零隱式狀態|\bnot\s+stateful\b)",
    re.IGNORECASE,
)
_L1_REQUIRED_CONTEXT_ITEM_RE = re.compile(
    r"(?:領域規則|外部規則|約束條件|限制條件|檢索資料|檢索內容|歷史路徑|原始目標|任務目標)"
)
_FAIL_OPEN_RE = re.compile(r"\bfail[-_]open\b", re.IGNORECASE)
_FAIL_OPEN_REJECTED_RE = re.compile(
    r"(?:已否決|否決|不採(?:用)?|禁止|不得|不可(?!用)|拒絕採納|\brejected\b)",
    re.IGNORECASE,
)
_PRIVATE_UNAVAIL_COND_RE = re.compile(
    r"(?:不可用|未掛載|不存在|無法存取|無法寫入|未設定|為空|強制公開|KEV_HARNESS_PRIVATE_DIR\s*=\s*\"\")"
)
_PRIVATE_AVAIL_ONLY_COND_RE = re.compile(
    r"(?:(?<![不未非])可用(?:\s*時)?|已掛載(?:\s*時)?|正常掛載(?:\s*時)?)"
)
_PUBLIC_DIRECT_WRITE_OR_PURPOSE_VERB_RE = re.compile(
    r"(?:寫入|落盤|儲存|保存|輸出|紀錄|記錄|供|用於|作為|存放|收錄|接受|開放|承載)"
)
_SYNTHETIC_EXCLUSIVE_MARKER_RE = re.compile(
    r"(?<![不非無])(?:僅|只|專供|僅限|只限|限於|限|唯獨)|\bonly\b",
    re.IGNORECASE,
)
_SYNTHETIC_NOUN_RE = re.compile(
    r"(?:合成(?:軌跡)?(?:範例|資料|樣本)|\bsynthetic\s+(?:trajectory\s+)?samples?\b)",
    re.IGNORECASE,
)
_POSITIVE_MANUAL_DEID_RE = re.compile(
    r"(?:人工[^，,。；;\n]{0,8}去識別化|\bmanually\s+(?:de[-_]?identified|anonymized)\b)",
    re.IGNORECASE,
)
_NEGATED_DEIDENTIFIED_RE = re.compile(
    r"(?:未經?|未曾|非|無|不經|不作|不做|免|跳過|略過|缺乏|缺少)\s*(?:人工\s*)?去識別化"
    r"|人工\s*(?:未|不)\s*去識別化"
    r"|\b(?:un|non[-_]?|not\s+|without\s+)(?:manually\s+)?(?:de[-_]?identified|anonymized|sanitized)\b",
    re.IGNORECASE,
)
_SYNTHETIC_DISQUALIFIER_RE = re.compile(
    r"(?:真實|線上|正式|執行期|runtime|live|降級|回退|自動|皆可|均可|亦可|也可|不只|不僅|不限|不止)",
    re.IGNORECASE,
)
_SHADOW_GATE_SUBJECT_RE = re.compile(
    r"(?:Shadow(?:\s*Mode|\s*態)?|校準(?:\s*閘門|\s*門檻)?|放行(?:\s*閘門|\s*條件|\s*門檻)?|晉升(?:\s*閘門|\s*條件|\s*門檻)?|\bcalibration\s+gate\b|\bshadow\s+mode\b)",
    re.IGNORECASE,
)
_SHADOW_NO_GATE_RE = re.compile(
    r"(?:不設|無須|不必|免除|取消|停用|關閉|無|沒有|跳過|略過)\s*[^，,。；;\n]{0,12}(?:放行閘門|校準閘門|晉升閘門|ECE\s*閘門|ECE\s*門檻|Shadow(?:\s*Mode)?\s*閘門)"
    r"|(?:放行閘門|校準閘門|晉升閘門|Shadow(?:\s*Mode)?\s*閘門)\s*(?:不適用|已取消|已停用|可略過|無須設定)",
    re.IGNORECASE,
)
_UNRELATED_ECE_SUBJECT_RE = re.compile(
    r"(?:離線報表|單純統計|歷史報表|僅供觀測|不作為閘門|與放行無關|非放行條件)"
)
_MODEL_MAPPING_NEG_RE = re.compile(
    r"(?:不屬於|不對應|不映射|不納入|不支援|非屬|排除|除外|不列入|不列為|並非\s*(?:實體|落地|映射)|不是\s*(?:實體|落地|映射)|\bnot\s+(?:mapped|part\s+of|included|supported)\b|\bexclud(?:e|ed|ing)\b)",
    re.IGNORECASE,
)
_MODEL_EXCLUSIVE_MAP_RE = re.compile(
    r"(?:(?<![不非無])(?:僅|只|唯獨)\s*(?:對應|映射|包含|包括|支援|指涉|涵蓋)|\bonly\s+(?:maps?\s+to|includes?|supports?)\b)",
    re.IGNORECASE,
)
_SHADOW_TRAFFIC_CONTEXT_RE = re.compile(
    r"(?:\bECE\b|Shadow(?:\s*Mode|\s*態)?|校準|晉升|達標(?:後)?|通過(?:閘門|校準|後)|門檻達標|放行(?:\s*(?:L1\s*)?流量)?|流量\s*放行|正式流量|線上流量|enables_l1_traffic|L1\s*流量|\brelease\s+traffic\b|\benable\s+l1\s+traffic\b)",
    re.IGNORECASE,
)
_VALID_AUTO_FALLBACK_SPAN_RE = re.compile(
    r"(?:(?:自動|立即|直接)\s*(?:降級|回退|回滾|切換|退回|轉為|啟用|套用)(?:\s*(?:至|為|到|成|回))?\s*"
    r"(?:`?Heuristic\s+Rules`?|heuristic_rules|啟發式規則(?:評分)?|本地端輕量模型|輕量級本地端模型|local_lightweight_model|`?l2_only`?|純\s*L2|備援(?:策略|模式)?|降級(?:策略|模式))"
    r"|\b(?:auto(?:matically)?|immediately|directly)\s*(?:degrade|fallback|fall\s+back|switch|revert)\s*(?:to)?\s*"
    r"(?:`?Heuristic\s+Rules`?|heuristic_rules|local_lightweight_model|`?l2_only`?|fallback)\b)",
    re.IGNORECASE,
)
_BAD_SHADOW_TRUE_FLAG_RE = re.compile(
    r'[`"\']*\b(?:enables_l1_traffic|decision_applied|finding_c_permitted)\b[`"\']*\s*(?:==?|:|為|設為)\s*[`"\']*(?:true|1|開啟|啟用)\b[`"\']*',
    re.IGNORECASE,
)
_BAD_SHADOW_ONLY_FALSE_RE = re.compile(
    r'[`"\']*\bshadow_only\b[`"\']*\s*(?:==?|:|為|設為)\s*[`"\']*(?:false|0|關閉|停用)\b[`"\']*',
    re.IGNORECASE,
)
_ACTIVE_MODE_SWITCH_RE = re.compile(
    r'(?:[`"\']*\bmode\b[`"\']*\s*(?:==?|:|為|切換至|轉為)\s*[`"\']*active\b[`"\']*|(?:切換|晉升|轉)(?:至|為)\s*[`"\']*active[`"\']*(?:\s*模式)?)',
    re.IGNORECASE,
)
_IN_SHADOW_MODE_SPAN_RE = re.compile(
    r'(?:Shadow(?:\s*Mode|\s*態)?|[`"\']*\bmode\b[`"\']*\s*(?:==?|:|為)\s*[`"\']*shadow\b[`"\']*)',
    re.IGNORECASE,
)
_MANUAL_PROMOTION_GUARD_RE = re.compile(
    r"(?:人工|手動|審核確認|\bmanual(?:ly)?\b)",
    re.IGNORECASE,
)
_TRAFFIC_RELEASE_ACTION_RE = re.compile(
    r"(?:(?:放行|導流|啟用|開啟)[^，,。；;\n]{0,16}(?:正式|線上|全部|L1\s*)?流量|(?:正式|線上|全部|L1\s*)流量[^，,。；;\n]{0,12}(?:放行|導流|啟用))",
    re.IGNORECASE,
)
_EXCLUSIVE_PURPOSE_RE = re.compile(
    r"(?:僅|只|單獨|唯獨)\s*(?:供|用於|作為|支援)"
)
_DISJUNCTIVE_PURPOSE_RE = re.compile(
    r"(?:擇一|二選一|任選其一|其中之一|而非|而不是|取代|\beither\b|\bxor\b|Expert\s+Iteration\s*(?:或|或者|\bor\b)\s*DPO|\bDPO\s*(?:或|或者|\bor\b)\s*Expert\s+Iteration)",
    re.IGNORECASE,
)
_CONJUNCTIVE_DUAL_PURPOSE_RE = re.compile(
    r"(?:Expert\s+Iteration[^。；;\n]{0,24}(?:與|及|以及|和|並|且|同時|/|／|、|\band\b)[^。；;\n]{0,24}\bDPO\b|\bDPO\b[^。；;\n]{0,24}(?:與|及|以及|和|並|且|同時|/|／|、|\band\b)[^。；;\n]{0,24}Expert\s+Iteration)",
    re.IGNORECASE,
)
_WRONG_DPO_PARENT_RE = re.compile(
    r"(?:(?:不同|跨|非同一|無須同一|不必同一|任意)\s*父節點[^。；;\n]{0,30}(?:配對|DPO|Chosen|Rejected)|\bDPO\b[^。；;\n]{0,35}(?:不同|跨|非同一|無須同一|不必同一|任意)\s*父節點)"
)
_OTHER_DATA_SOURCE_RE = re.compile(
    r"(?:其他資料|別的資料|外部資料|其他來源|非本軌跡|無關資料)"
)
_PUBLIC_TARGET_RE = re.compile(
    r"(?:公開目錄|公開路徑|公開區|公開倉|公開模式|public_sample|版控)"
)
_PUBLIC_WRITE_ALLOW_RE = re.compile(
    r"(?:允許|可以|可自動|自動|直接|改為|改|回退)\s*(?:降級)?\s*(?:寫入|落盤|儲存|輸出)"
)
_PUBLIC_WRITE_EXPLICIT_BAN_RE = re.compile(
    r"(?:禁止|不得|不可(?!用)|嚴禁|拒絕)\s*(?:將[^，,。；;\n]{0,25})?(?:自動\s*)?(?:降級|回退)?\s*(?:寫入|落盤|儲存|輸出)[^，,。；;\n]{0,25}(?:`?public_sample`?|公開目錄|公開路徑)"
)
_FAIL_CLOSED_NEG_RE = re.compile(
    r"(?:(?:不採(?:用)?|不使用|不執行|不啟用|並非|非|停用|關閉|放棄|取消|禁止|不得|不可(?!用)|\bnot\b|\bno\b|\bnever\b|\bdisable[ds]?\b)\s*(?:採(?:用)?\s*)?`?fail[-_]closed`?|`?fail[-_]closed`?\s*(?:停用|關閉|不適用))",
    re.IGNORECASE,
)
_BINARY_SNAPSHOT_RE = re.compile(r"(?:二進位|binary)", re.IGNORECASE)
_RESTRICTED_INJECT_FREQ_RE = re.compile(
    r"(?:(?:僅|只|唯獨)\s*(?:在|於)?\s*(?:首次|第一次|初次|第一個|首個|第一筆|首筆|啟動時|初始化時|第一輪|首輪)|(?:第一個|首個|第一筆|首筆)\s*(?:請求|呼叫|推論)|只注入一次|僅注入一次|first\s+(?:call|request)|only\s+once)",
    re.IGNORECASE,
)
_POST_CALL_INJECT_RE = re.compile(
    r"(?:(?:呼叫|推論|請求|評估|執行|回應)\s*(?:完成|結束)?\s*(?:之)?後|\bafter\s+(?:each\s+|every\s+)?(?:inference\s+)?(?:call|request)\b)",
    re.IGNORECASE,
)
_PRE_EACH_CALL_INJECT_RE = re.compile(
    r"(?:(?:每次|每筆|每個)\s*(?:System\s*[12]\s*|模型\s*|推論\s*)?(?:呼叫|推論|請求)(?:推論|呼叫|請求)?\s*(?:之)?前|\bbefore\s+(?:each|every)\s+(?:inference\s+)?(?:call|request)\b)",
    re.IGNORECASE,
)
_AUTO_TRAFFIC_RELEASE_RE = re.compile(
    r"(?:(?:自動|立即|直接|無須人工|免人工)\s*(?:放行|切換|啟用|導流|套用|晉升)(?:\s*[^，,。；;\n]{0,12}(?:流量|L1|active))?|\b(?:auto(?:matically)?|immediately|directly)\s*(?:enable|release|route|switch|promote)\s*(?:l1\s*)?(?:traffic)?\b)",
    re.IGNORECASE,
)
_NEGATED_AUTO_TRAFFIC_SPAN_RE = re.compile(
    r"(?:不代表|不得|禁止|不可(?!用)|不會|並非|不)\s*[^，,。；;但卻仍\n]{0,12}?(?:(?:自動|立即|直接|無須人工|免人工)\s*(?:放行|切換|啟用|導流|套用|晉升)(?:\s*[^，,。；;\n]{0,12}(?:流量|L1|active))?|\b(?:auto(?:matically)?|immediately|directly)\s*(?:enable|release|route|switch|promote)\s*(?:l1\s*)?(?:traffic)?\b)",
    re.IGNORECASE,
)
_L4_RECORD_VERB_RE = re.compile(
    r"(?:紀錄|記錄|儲存|寫入|保存|落盤|結構化)"
)
_L4_PURPOSE_VERB_RE = re.compile(
    r"(?:供|用於|作為|支援|進行|執行|微調|蒸餾|優化|訓練)"
)
_CONDITIONAL_IF_RE = re.compile(
    r"(?:若|如果|當|一旦|倘若|\bif\b|\bwhen\b)",
    re.IGNORECASE,
)
_TIMEOUT_OR_REJECT_CONTEXT_RE = re.compile(
    r"(?:超時|逾時|降級|失敗|拒絕|禁止|不得|不可|阻擋|不晉升|不放行|不切換|告警|異常|timeout|fallback|reject|block|deny|fail)",
    re.IGNORECASE,
)
_ECE_REJECT_CONTEXT_RE = re.compile(
    r"(?:拒絕|禁止|不得|不可|失敗|阻擋|不晉升|不放行|不切換|reject|block|deny|fail)",
    re.IGNORECASE,
)
_DURATION_TOKEN_RE = re.compile(
    r"(?<![0-9.])(\d+(?:\.\d+)?)\s*(ms|毫秒|秒|seconds?|secs?|s(?![A-Za-z0-9_]))",
    re.IGNORECASE,
)
_SINGLE_ROUND_SUBJ_RE = re.compile(
    r"(?:單輪|單次\s*(?:MCTS\s*)?迭代|每輪(?:迭代)?|per[-_ ]round)",
    re.IGNORECASE,
)
_OTHER_NON_SINGLE_SUBJ_RE = re.compile(
    r"(?:30\s*(?:輪|次迭代|rounds?)|總決策時間|總預算|full_run|回滾|rollback|KEVH_L1_ENABLED|健康檢查|health\s*check|連線逾時|connection\s*timeout)",
    re.IGNORECASE,
)
_TOTAL_BUDGET_SUBJ_RE = re.compile(
    r"(?:30\s*(?:輪|次迭代|rounds?)|總決策時間|總預算|full_run_max_seconds)",
    re.IGNORECASE,
)
_OTHER_NON_TOTAL_SUBJ_RE = re.compile(
    r"(?:單輪|單次\s*(?:MCTS\s*)?迭代|每輪|per[-_ ]round|回滾|rollback|KEVH_L1_ENABLED|健康檢查|health\s*check|連線逾時|connection\s*timeout)",
    re.IGNORECASE,
)
_ROLLBACK_SUBJ_RE = re.compile(
    r"(?:回滾|rollback|KEVH_L1_ENABLED(?:\s*=\s*0)?|max_effect_seconds)",
    re.IGNORECASE,
)
_OTHER_NON_ROLLBACK_SUBJ_RE = re.compile(
    r"(?:單輪|單次\s*(?:MCTS\s*)?迭代|每輪|30\s*(?:輪|次迭代|rounds?)|總決策時間|總預算|健康檢查|health\s*check|連線逾時|connection\s*timeout)",
    re.IGNORECASE,
)
_KEVH_300S_CONTRAST_RE = re.compile(
    r"(?:ROLLBACK_SLA_SECONDS|300(?:\.0+)?|5\s*分鐘|人工維運)"
)

_REV_GT_OP_PAT = r"(?:>=|≥|(?<!-)>(?!=)|(?<![不未勿無非])(?:超過|大於))"

_SINGLE_ROUND_VAL_PAT = (
    r"(?<![0-9.])(?:2(?:\.0+)?\s*(?:秒|s(?![A-Za-z0-9_]))|2000\s*ms(?![A-Za-z0-9_]))"
)
_SINGLE_ROUND_POS_RE = re.compile(
    r"(?:(?:<=|≤|<|上限(?:為|[:：])?|不超過|不大於|控制在|within|at\s+most|max(?:imum)?(?:\s*[:=])?)\s*[^0-9。\n]{0,15}"
    + _SINGLE_ROUND_VAL_PAT
    + r"|"
    + _SINGLE_ROUND_VAL_PAT
    + r"\s*(?:以內|內|以下|上限))",
    re.IGNORECASE,
)
_SINGLE_ROUND_REV_RE = re.compile(
    _REV_GT_OP_PAT + r"\s*" + _SINGLE_ROUND_VAL_PAT,
    re.IGNORECASE,
)

_ROUND30_RE = re.compile(
    r"(?<![0-9.])30\s*(?:輪|次迭代|rounds?)(?![A-Za-z0-9_])",
    re.IGNORECASE,
)
_TOTAL_BUDGET_POS_RE = re.compile(
    r"(?<![0-9.])(?:45\s*[–—\-~至到]\s*60\s*(?:秒|s(?![A-Za-z0-9_]))|(?:<=|≤|<|上限(?:為|[:：])?|不超過|不大於|控制在)[^0-9。\n]{0,20}(?<![0-9.])60(?:\.0+)?\s*(?:秒|s(?![A-Za-z0-9_]))|(?<![0-9.])60(?:\.0+)?\s*(?:秒|s(?![A-Za-z0-9_]))\s*(?:以內|內|以下|上限))",
    re.IGNORECASE,
)
_TOTAL_BUDGET_REV_RE = re.compile(
    _REV_GT_OP_PAT + r"\s*(?<![0-9.])60(?:\.0+)?\s*(?:秒|s(?![A-Za-z0-9_]))",
    re.IGNORECASE,
)

_ECE_POS_RE = re.compile(
    r"\bECE\b[^。\n]{0,30}(?:<=|≤|<|上限(?:為|[:：])?|不超過|不大於|at\s+most|max(?:imum)?(?:\s*[:=])?)\s*(?<![0-9.])0\.05(?![0-9])"
)
_ECE_REV_RE = re.compile(
    r"\bECE\b[^。\n]{0,15}" + _REV_GT_OP_PAT + r"\s*(?<![0-9.])0\.05(?![0-9])"
)

_ROLLBACK_ENV_RE = re.compile(
    r"(?<![A-Za-z0-9_])KEVH_L1_ENABLED\s*=\s*0(?![0-9A-Za-z_.])"
)
_ROLLBACK_5S_VAL_PAT = r"(?<![0-9.])5(?:\.0+)?\s*(?:秒|s(?![A-Za-z0-9_]))"
_ROLLBACK_5S_POS_RE = re.compile(
    r"(?:(?:<=|≤|<|上限(?:為|[:：])?|不超過|不大於|控制在|於|within|at\s+most)\s*[^0-9。\n]{0,10}"
    + _ROLLBACK_5S_VAL_PAT
    + r"|"
    + _ROLLBACK_5S_VAL_PAT
    + r"\s*(?:以內|內|以下|上限))",
    re.IGNORECASE,
)
_ROLLBACK_5S_REV_RE = re.compile(
    _REV_GT_OP_PAT + r"\s*" + _ROLLBACK_5S_VAL_PAT,
    re.IGNORECASE,
)


def _check_glossary(
    glossary_text: Optional[str],
    terms_data: Optional[Dict[str, Any]],
    findings: List[Finding],
) -> None:
    if glossary_text is None:
        return
    visible_glossary = _mask_html_comments_outside_fences(glossary_text)
    glossary_rel = "docs/glossary.md"
    lines = visible_glossary.splitlines()

    for en_val, zh_val, _cat in REQUIRED_CANONICAL_TERMS:
        en_rx = re.compile(
            r"(?<![A-Za-z0-9_-])" + re.escape(en_val) + r"(?![A-Za-z0-9_-])"
        )
        paired = any(en_rx.search(line) and zh_val in line for line in lines)
        if not paired:
            if en_rx.search(visible_glossary):
                msg = f"glossary term {en_val!r} must be paired with {zh_val!r} on the same row"
            else:
                msg = f"glossary missing canonical English term: {en_val}"
            findings.append(Finding(code="DOC-GLOSSARY", path=glossary_rel, message=msg))

    abstract_term = _default_abstract_term()
    abs_rx = re.compile(
        r"(?<![A-Za-z0-9_.-])" + re.escape(abstract_term) + r"(?![A-Za-z0-9_.-])"
    )
    if not abs_rx.search(visible_glossary):
        findings.append(
            Finding(
                code="DOC-GLOSSARY",
                path=glossary_rel,
                message="glossary missing abstract model concept term",
            )
        )

    concrete_models: Sequence[str] = REQUIRED_CONCRETE_MODELS
    if (
        terms_data
        and isinstance(terms_data.get("model_mapping"), dict)
        and isinstance(terms_data["model_mapping"].get("concrete"), list)
    ):
        concrete_models = [
            m
            for m in terms_data["model_mapping"]["concrete"]
            if isinstance(m, str) and m.strip()
        ]
    model_regexes: Dict[str, re.Pattern[str]] = {
        model_name: re.compile(
            r"(?<![A-Za-z0-9_.-])" + re.escape(model_name) + r"(?![A-Za-z0-9_.-])"
        )
        for model_name in concrete_models
    }
    all_models_present = True
    for model_name, model_rx in model_regexes.items():
        if not model_rx.search(visible_glossary):
            all_models_present = False
            findings.append(
                Finding(
                    code="DOC-GLOSSARY",
                    path=glossary_rel,
                    message=f"glossary missing concrete model name: {model_name}",
                )
            )

    glossary_prose = _strip_fenced_blocks(visible_glossary)
    for seg in list(glossary_prose.splitlines()) + _split_sentences(glossary_prose):
        seg_models = [m for m, rx in model_regexes.items() if rx.search(seg)]
        if not seg_models:
            continue
        if _MODEL_EXCLUSIVE_MAP_RE.search(seg) and len(seg_models) < len(model_regexes):
            findings.append(
                Finding(
                    code="DOC-GLOSSARY",
                    path=glossary_rel,
                    message="glossary model mapping exclusively restricts to a subset of concrete models",
                )
            )
            break
    for clause in _split_clauses(glossary_prose):
        for model_name, model_rx in model_regexes.items():
            if model_rx.search(clause) and _MODEL_MAPPING_NEG_RE.search(clause):
                findings.append(
                    Finding(
                        code="DOC-GLOSSARY",
                        path=glossary_rel,
                        message=f"glossary negates or excludes concrete model mapping for {model_name}",
                    )
                )
                break

    if all_models_present and abs_rx.search(visible_glossary):
        # Verify each concrete model is positively bound to abstract_term, not to another model concept.
        other_ai_rx = re.compile(
            r"\b(?!" + re.escape(abstract_term) + r"\b)[A-Z][A-Za-z0-9_-]*\s+AI\b"
        )
        table_sep_rx = re.compile(r"^\|\s*[:\-]+(?:\s*\|\s*[:\-]+)*\s*\|?$")

        sections: List[List[str]] = []
        curr_sec_lines: List[str] = []
        for raw_line in glossary_prose.splitlines():
            if HEADING_RE.match(raw_line.strip()) and curr_sec_lines:
                sections.append(curr_sec_lines)
                curr_sec_lines = [raw_line]
            else:
                curr_sec_lines.append(raw_line)
        if curr_sec_lines:
            sections.append(curr_sec_lines)

        bound_models: Set[str] = set()
        for sec_lines in sections:
            sec_text = "\n".join(sec_lines)
            if not abs_rx.search(sec_text):
                continue

            # Parse contiguous Markdown tables vs non-table lines in this section.
            idx_line = 0
            non_empty_prose_lines: List[str] = []
            while idx_line < len(sec_lines):
                s_line = sec_lines[idx_line].strip()
                if s_line.startswith("|"):
                    tbl_lines: List[str] = []
                    while idx_line < len(sec_lines) and sec_lines[idx_line].strip().startswith("|"):
                        t_str = sec_lines[idx_line].strip()
                        if not table_sep_rx.match(t_str):
                            tbl_lines.append(t_str)
                        idx_line += 1
                    data_rows = tbl_lines[1:] if len(tbl_lines) > 1 else tbl_lines
                    any_row_has_abs = any(abs_rx.search(r) for r in data_rows)
                    any_row_has_other_ai = any(other_ai_rx.search(r) for r in data_rows)
                    if any_row_has_abs:
                        # Table carries abstract concept column: only rows mentioning abstract_term (and no other AI) bind.
                        for r in data_rows:
                            if (
                                abs_rx.search(r)
                                and not other_ai_rx.search(r)
                                and not _MODEL_MAPPING_NEG_RE.search(r)
                            ):
                                for m_name, m_rx in model_regexes.items():
                                    if m_rx.search(r):
                                        bound_models.add(m_name)
                    elif not any_row_has_other_ai and not other_ai_rx.search(
                        "\n".join(non_empty_prose_lines)
                    ):
                        # Dedicated concrete-model table under an abstract_term section intro.
                        intro_text = "\n".join(non_empty_prose_lines)
                        intro_has_abs = bool(abs_rx.search(intro_text))
                        intro_models = [
                            m_name
                            for m_name, m_rx in model_regexes.items()
                            if m_rx.search(intro_text)
                        ]
                        if intro_has_abs and not intro_models:
                            for r in data_rows:
                                if not _MODEL_MAPPING_NEG_RE.search(r):
                                    for m_name, m_rx in model_regexes.items():
                                        if m_rx.search(r):
                                            bound_models.add(m_name)
                    continue

                if s_line:
                    non_empty_prose_lines.append(s_line)
                idx_line += 1

            # Non-table prose: check clause-tracked direct mapping and adjacent key-value bullet pair.
            competing_subj_map_rx = re.compile(
                r"`?[A-Za-z][A-Za-z0-9_-]{1,}`?\s*(?:則|另)?\s*(?:對應|映射|包含|包括|指涉|\bmaps?\s+to\b)",
                re.IGNORECASE,
            )
            prose_only = "\n".join(non_empty_prose_lines)
            for sent in _split_sentences(prose_only):
                if other_ai_rx.search(sent) or _MODEL_MAPPING_NEG_RE.search(sent):
                    continue
                active_abs = False
                for cl in _split_clauses(sent):
                    if abs_rx.search(cl):
                        active_abs = True
                    elif competing_subj_map_rx.search(cl):
                        active_abs = False
                    if active_abs:
                        for m_name, m_rx in model_regexes.items():
                            if m_rx.search(cl):
                                bound_models.add(m_name)

            for k in range(len(non_empty_prose_lines) - 1):
                line_a = non_empty_prose_lines[k]
                line_b = non_empty_prose_lines[k + 1]
                a_has_model = any(m_rx.search(line_a) for m_rx in model_regexes.values())
                if (
                    abs_rx.search(line_a)
                    and not other_ai_rx.search(line_a)
                    and not a_has_model
                    and re.search(r"(?:實體模型|落地模型|對應模型|\bconcrete\b)", line_b, re.IGNORECASE)
                    and not other_ai_rx.search(line_b)
                    and not _MODEL_MAPPING_NEG_RE.search(line_b)
                ):
                    for m_name, m_rx in model_regexes.items():
                        if m_rx.search(line_b):
                            bound_models.add(m_name)

        unbound = [m for m in model_regexes if m not in bound_models]
        if unbound:
            findings.append(
                Finding(
                    code="DOC-GLOSSARY",
                    path=glossary_rel,
                    message=f"glossary must positively map {abstract_term} to all concrete models (unbound: {', '.join(unbound)})",
                )
            )


def _strip_fenced_blocks(text: str) -> str:
    visible = _mask_html_comments_outside_fences(text)
    out_lines: List[str] = []
    fence_marker: Optional[str] = None
    for raw_line in visible.splitlines():
        stripped = raw_line.strip()
        fence_match = FENCE_OPEN_RE.match(stripped)
        if fence_match:
            marker = fence_match.group(1)
            if fence_marker is None:
                fence_marker = marker
            elif (
                marker[0] == fence_marker[0]
                and len(marker) >= len(fence_marker)
                and not fence_match.group(2).strip()
            ):
                fence_marker = None
            continue
        if fence_marker is None:
            out_lines.append(raw_line)
    return "\n".join(out_lines)


def _split_clauses(text: str) -> List[str]:
    return [c.strip() for c in re.split(r"[\r\n。；;，,]+", text) if c.strip()]


def _split_sentences(text: str) -> List[str]:
    return [s.strip() for s in re.split(r"[\r\n。；;]+", text) if s.strip()]


def _clause_has_negation(clause: str) -> bool:
    return bool(_NEGATION_PREFIX_RE.search(clause))


def _has_positive_term(text: str, pattern: re.Pattern) -> bool:
    prose = _strip_fenced_blocks(text)
    for clause in _split_clauses(prose):
        if pattern.search(clause) and not _clause_has_negation(clause):
            return True
    return False


def _has_stateless_snapshot(text: str) -> bool:
    prose = _strip_fenced_blocks(text)
    found_positive = False
    for clause in _split_clauses(prose):
        if "快照" in clause and _BINARY_SNAPSHOT_RE.search(clause):
            return False
        if _L1_STATEFUL_DEPENDENCY_RE.search(clause) and not (
            _clause_has_negation(clause) or _L1_STATEFUL_NEGATED_RE.search(clause)
        ):
            return False
        if "無狀態" in clause and "快照" in clause and _clause_has_negation(clause):
            return False
        if _clause_has_negation(clause):
            continue
        if "無狀態" in clause and "文字" in clause and "快照" in clause:
            found_positive = True
    return found_positive


def _has_full_rules_injection(text: str) -> bool:
    prose = _strip_fenced_blocks(text)
    found_positive = False
    for sentence in _split_sentences(prose):
        clauses = _split_clauses(sentence)
        for clause in clauses:
            if _DOUBLE_NEGATION_RE.search(clause) and (
                "注入" in clause or _L1_REQUIRED_CONTEXT_ITEM_RE.search(clause)
            ):
                return False
            cleaned_clause = _NEGATED_L1_EXCLUSION_SPAN_RE.sub("", clause)
            if _L1_REQUIRED_CONTEXT_ITEM_RE.search(cleaned_clause) and _L1_EXCLUSION_RE.search(
                cleaned_clause
            ):
                return False
            if "注入" in cleaned_clause and (
                "規則" in cleaned_clause
                or "約束" in cleaned_clause
                or "檢索" in cleaned_clause
                or "快照" in cleaned_clause
            ):
                if (
                    _clause_has_negation(cleaned_clause)
                    or _L1_EXCLUSION_RE.search(cleaned_clause)
                    or _RESTRICTED_INJECT_FREQ_RE.search(cleaned_clause)
                    or _POST_CALL_INJECT_RE.search(cleaned_clause)
                ):
                    return False
        if "注入" in sentence and (
            _RESTRICTED_INJECT_FREQ_RE.search(sentence)
            or _POST_CALL_INJECT_RE.search(sentence)
        ):
            return False
        if not _PRE_EACH_CALL_INJECT_RE.search(sentence):
            continue
        for clause in clauses:
            cleaned_clause = _NEGATED_L1_EXCLUSION_SPAN_RE.sub("", clause)
            if (
                _clause_has_negation(cleaned_clause)
                or _L1_EXCLUSION_RE.search(cleaned_clause)
                or _POST_CALL_INJECT_RE.search(cleaned_clause)
            ):
                continue
            if "領域規則" in cleaned_clause and (
                "完整注入" in cleaned_clause
                or re.search(r"完整[^，,。；;\n]{0,12}注入", cleaned_clause) is not None
            ):
                found_positive = True
    return found_positive


def _is_valid_synthetic_only_clause(clause: str) -> bool:
    if "public_sample" not in clause:
        return False
    if _DOUBLE_NEGATION_RE.search(clause) or _NEGATED_DEIDENTIFIED_RE.search(clause):
        return False
    if _PRIVATE_UNAVAIL_COND_RE.search(clause) or _SYNTHETIC_DISQUALIFIER_RE.search(clause):
        return False
    return bool(
        _SYNTHETIC_EXCLUSIVE_MARKER_RE.search(clause)
        and _SYNTHETIC_NOUN_RE.search(clause)
        and _POSITIVE_MANUAL_DEID_RE.search(clause)
    )


def _is_public_write_prohibition_clause(clause: str) -> bool:
    if _DOUBLE_NEGATION_RE.search(clause):
        return False
    return bool(_PUBLIC_TARGET_RE.search(clause) and _clause_has_negation(clause))


def _has_unnegated_public_write_permission(prose: str) -> bool:
    for sentence in _split_sentences(prose):
        for clause in _split_clauses(sentence):
            if _DOUBLE_NEGATION_RE.search(clause) and (
                _PUBLIC_TARGET_RE.search(clause) or _PUBLIC_TARGET_RE.search(sentence)
            ):
                return True
            if _is_valid_synthetic_only_clause(clause):
                continue
            if "public_sample" in clause and not _clause_has_negation(clause):
                if "真實" in clause or _NEGATED_DEIDENTIFIED_RE.search(clause):
                    return True
            if _PUBLIC_TARGET_RE.search(clause) or _PUBLIC_TARGET_RE.search(sentence):
                if _PUBLIC_WRITE_ALLOW_RE.search(clause) and not _clause_has_negation(clause):
                    return True
            if _PUBLIC_TARGET_RE.search(clause) and _PUBLIC_DIRECT_WRITE_OR_PURPOSE_VERB_RE.search(
                clause
            ):
                if _clause_has_negation(clause) and not _DOUBLE_NEGATION_RE.search(clause):
                    continue
                return True
    return False


def _has_positive_fail_closed(text: str) -> bool:
    prose = _strip_fenced_blocks(text)
    for clause in _split_clauses(prose):
        if _FAIL_OPEN_RE.search(clause) and not _FAIL_OPEN_REJECTED_RE.search(clause):
            return False
        if re.search(r"fail[-_]closed", clause, re.IGNORECASE):
            if _FAIL_CLOSED_NEG_RE.search(clause) or _DOUBLE_NEGATION_RE.search(clause):
                return False
            if _PRIVATE_AVAIL_ONLY_COND_RE.search(clause) and not _PRIVATE_UNAVAIL_COND_RE.search(clause):
                return False

    bound_to_private_unavail = False
    for sentence in _split_sentences(prose):
        clauses = _split_clauses(sentence)
        active_private_cond = False
        for clause in clauses:
            if _PRIVATE_UNAVAIL_COND_RE.search(clause):
                active_private_cond = True
            elif _PRIVATE_AVAIL_ONLY_COND_RE.search(clause) or re.search(
                r"(?:其他錯誤|其他情況|一般錯誤|網路錯誤)", clause
            ):
                active_private_cond = False
            if active_private_cond and re.search(r"fail[-_]open", clause, re.IGNORECASE):
                if not _FAIL_OPEN_REJECTED_RE.search(clause):
                    return False
            if (
                active_private_cond
                and re.search(r"fail[-_]closed", clause, re.IGNORECASE)
                and not _FAIL_CLOSED_NEG_RE.search(clause)
                and not _DOUBLE_NEGATION_RE.search(clause)
            ):
                bound_to_private_unavail = True
    return bound_to_private_unavail


def _is_wrong_dpo_parent_prohibition_clause(clause: str) -> bool:
    return bool(
        _WRONG_DPO_PARENT_RE.search(clause)
        and _clause_has_negation(clause)
        and not _DOUBLE_NEGATION_RE.search(clause)
    )


def _has_valid_l4_trajectory_contract(
    text: str,
    actor_rx: re.Pattern,
) -> bool:
    prose = _strip_fenced_blocks(text)
    chosen_rx = re.compile(r"\bChosen\b")
    rejected_rx = re.compile(r"\bRejected\b")
    expert_rx = re.compile(r"Expert Iteration")
    dpo_rx = re.compile(r"\bDPO\b")

    if _has_unnegated_public_write_permission(prose):
        return False
    for clause in _split_clauses(prose):
        if _WRONG_DPO_PARENT_RE.search(clause):
            if not _is_wrong_dpo_parent_prohibition_clause(clause):
                return False

    if not _has_positive_term(prose, actor_rx):
        return False

    non_public_ban_clauses = [
        c
        for c in _split_clauses(prose)
        if not (
            _is_public_write_prohibition_clause(c)
            or _is_wrong_dpo_parent_prohibition_clause(c)
        )
    ]
    chosen_clauses = [c for c in non_public_ban_clauses if chosen_rx.search(c)]
    rejected_clauses = [c for c in non_public_ban_clauses if rejected_rx.search(c)]
    if not chosen_clauses or not rejected_clauses:
        return False
    for c in chosen_clauses:
        if (
            _clause_has_negation(c)
            or _DOUBLE_NEGATION_RE.search(c)
            or _DISJUNCTIVE_BRANCH_RE.search(c)
        ):
            return False
        if _EXCLUSIVE_ONLY_RECORD_RE.search(c) and (
            not rejected_rx.search(c) or _DISJUNCTIVE_BRANCH_RE.search(c)
        ):
            return False
    for c in rejected_clauses:
        if (
            _clause_has_negation(c)
            or _DOUBLE_NEGATION_RE.search(c)
            or _DISJUNCTIVE_BRANCH_RE.search(c)
        ):
            return False
        if _EXCLUSIVE_ONLY_RECORD_RE.search(c) and (
            not chosen_rx.search(c) or _DISJUNCTIVE_BRANCH_RE.search(c)
        ):
            return False

    has_record_sentence = False
    for s in _split_sentences(prose):
        s_non_pub = [
            c for c in _split_clauses(s) if not _is_public_write_prohibition_clause(c)
        ]
        s_clean = "，".join(s_non_pub)
        if _DISJUNCTIVE_BRANCH_RE.search(s_clean):
            return False
        if (
            _L4_RECORD_VERB_RE.search(s_clean)
            and _CONJUNCTIVE_CHOSEN_REJECTED_RE.search(s_clean) is not None
        ):
            has_record_sentence = True
            break
    if not has_record_sentence:
        return False

    expert_clauses = [c for c in non_public_ban_clauses if expert_rx.search(c)]
    dpo_clauses = [c for c in non_public_ban_clauses if dpo_rx.search(c)]
    if not expert_clauses or not dpo_clauses:
        return False
    for c in expert_clauses:
        if (
            _clause_has_negation(c)
            or _DOUBLE_NEGATION_RE.search(c)
            or _OTHER_DATA_SOURCE_RE.search(c)
            or _DISJUNCTIVE_PURPOSE_RE.search(c)
        ):
            return False
        if _EXCLUSIVE_PURPOSE_RE.search(c) and not dpo_rx.search(c):
            return False
    for c in dpo_clauses:
        if (
            _clause_has_negation(c)
            or _DOUBLE_NEGATION_RE.search(c)
            or _OTHER_DATA_SOURCE_RE.search(c)
            or _DISJUNCTIVE_PURPOSE_RE.search(c)
        ):
            return False
        if _EXCLUSIVE_PURPOSE_RE.search(c) and not expert_rx.search(c):
            return False

    sentences = _split_sentences(prose)
    for s in sentences:
        if expert_rx.search(s) or dpo_rx.search(s):
            if _OTHER_DATA_SOURCE_RE.search(s) or _DISJUNCTIVE_PURPOSE_RE.search(s):
                return False

    if not any(_L4_PURPOSE_VERB_RE.search(s) and expert_rx.search(s) for s in sentences):
        return False
    if not any(_L4_PURPOSE_VERB_RE.search(s) and dpo_rx.search(s) for s in sentences):
        return False

    has_joint_purpose_sentence = any(
        _L4_PURPOSE_VERB_RE.search(s)
        and _CONJUNCTIVE_DUAL_PURPOSE_RE.search(s) is not None
        and not _DISJUNCTIVE_PURPOSE_RE.search(s)
        for s in sentences
    )
    has_structured_dual_purpose = (
        bool(re.search(r"(?:同時供|雙用途|兩種用途)", prose))
        and not _DISJUNCTIVE_PURPOSE_RE.search(prose)
        and any(
            expert_rx.search(s)
            and (
                chosen_rx.search(s)
                or "Golden Trajectory" in s
                or "黃金軌跡" in s
                or "軌跡" in s
            )
            for s in sentences
        )
        and any(
            dpo_rx.search(s)
            and (
                (chosen_rx.search(s) and rejected_rx.search(s))
                or "parent_node_id" in s
                or "同一父節點" in s
                or "共同父節點" in s
            )
            for s in sentences
        )
    )
    if not (has_joint_purpose_sentence or has_structured_dual_purpose):
        return False

    return True


def _extract_subject_clauses(
    prose: str,
    subject_rx: re.Pattern,
    other_subject_rx: re.Pattern,
) -> List[str]:
    matched: List[str] = []
    for sentence in _split_sentences(prose):
        active = False
        for clause in _split_clauses(sentence):
            if subject_rx.search(clause):
                active = True
            elif other_subject_rx.search(clause):
                active = False
            if active:
                matched.append(clause)
    return matched


def _clause_durations_in_seconds(clause: str) -> List[float]:
    out: List[float] = []
    for m in _DURATION_TOKEN_RE.finditer(clause):
        val = float(m.group(1))
        unit = m.group(2).lower()
        if unit in ("ms", "毫秒"):
            out.append(val / 1000.0)
        else:
            out.append(val)
    return out


def _has_unguarded_clause_reverse(
    prose: str,
    rev_pattern: re.Pattern,
    guard_pattern: re.Pattern,
) -> bool:
    for sentence in _split_sentences(prose):
        clauses = _split_clauses(sentence)
        for idx, clause in enumerate(clauses):
            if not rev_pattern.search(clause):
                continue
            if guard_pattern.search(clause):
                continue
            if (
                _CONDITIONAL_IF_RE.search(clause)
                and idx + 1 < len(clauses)
                and guard_pattern.search(clauses[idx + 1])
            ):
                continue
            return True
    return False


def _has_valid_single_round_budget(text: str) -> bool:
    prose = _strip_fenced_blocks(text)
    subj_clauses = _extract_subject_clauses(
        prose, _SINGLE_ROUND_SUBJ_RE, _OTHER_NON_SINGLE_SUBJ_RE
    )
    if not subj_clauses:
        return False
    has_pos = False
    for clause in subj_clauses:
        if _SINGLE_ROUND_POS_RE.search(clause) and not _ECE_REJECT_CONTEXT_RE.search(clause):
            has_pos = True
        if not _TIMEOUT_OR_REJECT_CONTEXT_RE.search(clause):
            for sec in _clause_durations_in_seconds(clause):
                if sec > 2.0:
                    return False
    if not has_pos:
        return False
    return not _has_unguarded_clause_reverse(
        prose, _SINGLE_ROUND_REV_RE, _TIMEOUT_OR_REJECT_CONTEXT_RE
    )


def _has_valid_total_budget(text: str) -> bool:
    prose = _strip_fenced_blocks(text)
    if not _ROUND30_RE.search(prose):
        return False
    subj_clauses = _extract_subject_clauses(
        prose, _TOTAL_BUDGET_SUBJ_RE, _OTHER_NON_TOTAL_SUBJ_RE
    )
    if not subj_clauses:
        return False
    has_pos = False
    for clause in subj_clauses:
        if _TOTAL_BUDGET_POS_RE.search(clause) and not _ECE_REJECT_CONTEXT_RE.search(clause):
            has_pos = True
        if not _TIMEOUT_OR_REJECT_CONTEXT_RE.search(clause):
            for sec in _clause_durations_in_seconds(clause):
                if sec > 60.0:
                    return False
    if not has_pos:
        return False
    return not _has_unguarded_clause_reverse(
        prose, _TOTAL_BUDGET_REV_RE, _TIMEOUT_OR_REJECT_CONTEXT_RE
    )


def _has_invalid_shadow_json_config(visible_text: str) -> bool:
    decoder = json.JSONDecoder(object_pairs_hook=lambda pairs: ("__json_obj__", pairs))

    def _inspect_json_node(node: Any) -> bool:
        if isinstance(node, tuple) and len(node) == 2 and node[0] == "__json_obj__":
            pairs: List[Tuple[str, Any]] = node[1]
            modes = [
                v.strip().lower()
                for k, v in pairs
                if k == "mode" and isinstance(v, str)
            ]
            if "shadow" in modes:
                for k, v in pairs:
                    if k in (
                        "enables_l1_traffic",
                        "decision_applied",
                        "finding_c_permitted",
                    ) and v is not False:
                        return True
                    if k == "shadow_only" and v is not True:
                        return True
                    if k == "ece_max" and (
                        isinstance(v, bool)
                        or not isinstance(v, (int, float))
                        or v > 0.05
                    ):
                        return True
            if "l2_only" in modes:
                for k, v in pairs:
                    if k in ("enables_l1_traffic", "decision_applied") and v is not False:
                        return True
            for k, v in pairs:
                if k == "calibration_gate" and (
                    isinstance(v, tuple) and len(v) == 2 and v[0] == "__json_obj__"
                ):
                    for gk, gv in v[1]:
                        if gk == "ece_max" and (
                            isinstance(gv, bool)
                            or not isinstance(gv, (int, float))
                            or gv > 0.05
                        ):
                            return True
                if _inspect_json_node(v):
                    return True
            return False
        if isinstance(node, list):
            return any(_inspect_json_node(elem) for elem in node)
        return False

    idx = 0
    length = len(visible_text)
    while idx < length:
        brace_pos = visible_text.find("{", idx)
        if brace_pos == -1:
            break
        try:
            parsed, end_pos = decoder.raw_decode(visible_text, brace_pos)
        except (json.JSONDecodeError, ValueError, RecursionError):
            idx = brace_pos + 1
            continue
        if _inspect_json_node(parsed):
            return True
        idx = max(end_pos, brace_pos + 1)
    return False


def _has_valid_ece_gate(text: str) -> bool:
    # Inspect all JSON objects (including fenced JSON examples) regardless of key order or nested objects.
    visible = _mask_html_comments_outside_fences(text)
    if _has_invalid_shadow_json_config(visible):
        return False

    prose = _strip_fenced_blocks(text)
    if _SHADOW_NO_GATE_RE.search(prose):
        return False
    has_positive_gate = False
    for line in prose.splitlines():
        prev_sentence_shadow_ctx = False
        for sentence in _split_sentences(line):
            if _SHADOW_NO_GATE_RE.search(sentence):
                return False
            curr_has_shadow = bool(_SHADOW_TRAFFIC_CONTEXT_RE.search(sentence))
            sentence_has_gate_subj = bool(_SHADOW_GATE_SUBJECT_RE.search(sentence))
            sentence_has_unrelated_ece = bool(_UNRELATED_ECE_SUBJECT_RE.search(sentence))
            sentence_has_manual_guard = bool(
                _MANUAL_PROMOTION_GUARD_RE.search(sentence)
                or _ACTIVE_MODE_SWITCH_RE.search(sentence)
            )
            sentence_is_shadow_ctx = curr_has_shadow or prev_sentence_shadow_ctx

            active_shadow_span = False
            active_l2_only_span = False
            for clause in _split_clauses(sentence):
                if _DOUBLE_NEGATION_RE.search(clause) and (
                    "ECE" in clause or "Shadow" in clause or "放行" in clause
                ):
                    return False
                clause_switches_active = bool(_ACTIVE_MODE_SWITCH_RE.search(clause))
                if clause_switches_active:
                    active_shadow_span = False
                    active_l2_only_span = False
                if _IN_SHADOW_MODE_SPAN_RE.search(clause) and not clause_switches_active:
                    active_shadow_span = True
                if re.search(r"\bl2_only\b", clause, re.IGNORECASE):
                    active_l2_only_span = True

                if not _clause_has_negation(clause):
                    if (
                        active_shadow_span or active_l2_only_span
                    ) and _BAD_SHADOW_TRUE_FLAG_RE.search(clause):
                        return False
                    if active_shadow_span and _BAD_SHADOW_ONLY_FALSE_RE.search(clause):
                        return False
                    if _TRAFFIC_RELEASE_ACTION_RE.search(clause):
                        if active_shadow_span and not clause_switches_active:
                            return False
                        if not sentence_has_manual_guard:
                            return False

                cleaned_clause = _NEGATED_AUTO_TRAFFIC_SPAN_RE.sub("", clause)
                cleaned_clause = _VALID_AUTO_FALLBACK_SPAN_RE.sub("", cleaned_clause)
                if _AUTO_TRAFFIC_RELEASE_RE.search(cleaned_clause) and (
                    sentence_is_shadow_ctx
                    or _SHADOW_TRAFFIC_CONTEXT_RE.search(cleaned_clause)
                    or re.search(
                        r"(?:放行|導流|晉升|流量|\brelease\b|\broute\b|\bpromote\b|\btraffic\b)",
                        cleaned_clause,
                        re.IGNORECASE,
                    )
                ):
                    return False
                if _ECE_POS_RE.search(cleaned_clause):
                    if _ECE_REJECT_CONTEXT_RE.search(cleaned_clause):
                        return False
                    if sentence_has_gate_subj and not sentence_has_unrelated_ece:
                        has_positive_gate = True
            prev_sentence_shadow_ctx = sentence_is_shadow_ctx
    if not has_positive_gate:
        return False
    return not _has_unguarded_clause_reverse(
        prose, _ECE_REV_RE, _ECE_REJECT_CONTEXT_RE
    )


def _has_positive_fallback_strategies(text: str) -> bool:
    prose = _strip_fenced_blocks(text)
    heur_rx = re.compile(r"(?:Heuristic\s+Rules|\bheuristic_rules\b)")
    local_rx = re.compile(
        r"(?:本地端輕量模型|輕量級本地端模型|\blocal_lightweight_model\b)"
    )
    fallback_ctx_rx = re.compile(
        r"(?:降級|備援|容錯|回退|逾時|超時|故障|不可用|異常|\bfallback\b|\bdegrad\w*\b)",
        re.IGNORECASE,
    )
    # Note: bare "降級" / "切換" / "回退" without target preposition ("至/為/到/成") is excluded so noun headings like "降級策略" cannot fake adoption.
    fallback_adopt_rx = re.compile(
        r"(?<![不未無非免尚暫待])(?:支援|採用|切換(?:至|為|到|成)|降級(?:至|為|到|成)|回退(?:至|為|到|成)|退回(?:至|為|到)?|改採|改用|使用|啟用|套用|提供|備有|具備|涵蓋|包含|包括|\bsupports?\b|\buses?\b|\bfalls?\s+back\s+to\b|\bdegrades?\s+to\b|\bswitches?\s+to\b|\bincludes?\b)",
        re.IGNORECASE,
    )
    fallback_reject_or_remove_rx = re.compile(
        r"(?:尚未|暫不|暫未|未(?:支援|提供|採用|使用|啟用|實作|納入|具備|包含)|待(?:支援|實作|補)|不納入|不支援|不提供|不採用|不使用|不啟用|不切換|不降級|不回退|不含|不包含|不包括|不具備|沒有|禁止|不得|不可(?!用)|禁用|排除|捨棄|放棄|移除|已移除|刪除|已刪除|廢棄|已廢棄|取消|已取消|停用|已停用|關閉|\bnot\s+(?:yet\s+)?(?:support|provide|use|adopt|enable|include|implement)\w*\b|\bunimplemented\b|\bunsupported\b|\bremov(?:e|ed)\b|\bdeprecated\b|\bdisabled\b|\bforbid(?:den)?\b|\bprohibit(?:ed)?\b)",
        re.IGNORECASE,
    )

    pos_heur = False
    pos_local = False
    for sentence in _split_sentences(prose):
        has_fb_ctx = bool(fallback_ctx_rx.search(sentence))
        sent_has_adopt = bool(fallback_adopt_rx.search(sentence)) and not bool(
            fallback_reject_or_remove_rx.search(sentence)
        )
        for clause in _split_clauses(sentence):
            mentions_heur = bool(heur_rx.search(clause))
            mentions_local = bool(local_rx.search(clause))
            if not (mentions_heur or mentions_local):
                continue
            if (
                _clause_has_negation(clause)
                or _DOUBLE_NEGATION_RE.search(clause)
                or fallback_reject_or_remove_rx.search(clause)
            ):
                return False
            clause_has_adopt = bool(fallback_adopt_rx.search(clause)) or sent_has_adopt
            if has_fb_ctx and clause_has_adopt:
                if mentions_heur:
                    pos_heur = True
                if mentions_local:
                    pos_local = True
    return pos_heur and pos_local


def _has_valid_rollback_contract(text: str) -> bool:
    prose = _strip_fenced_blocks(text)
    if not _ROLLBACK_ENV_RE.search(prose):
        return False
    subj_clauses = _extract_subject_clauses(
        prose, _ROLLBACK_SUBJ_RE, _OTHER_NON_ROLLBACK_SUBJ_RE
    )
    if not subj_clauses:
        return False
    has_pos = False
    for clause in subj_clauses:
        if _KEVH_300S_CONTRAST_RE.search(clause):
            continue
        if _ROLLBACK_5S_POS_RE.search(clause) and not _ECE_REJECT_CONTEXT_RE.search(clause):
            has_pos = True
        if not _TIMEOUT_OR_REJECT_CONTEXT_RE.search(clause):
            for sec in _clause_durations_in_seconds(clause):
                if sec > 5.0:
                    return False
    if not has_pos:
        return False
    return not _has_unguarded_clause_reverse(
        prose, _ROLLBACK_5S_REV_RE, _TIMEOUT_OR_REJECT_CONTEXT_RE
    )


def _check_arch_and_key_adr_content(
    arch_text: Optional[str],
    adr_texts: Dict[str, str],
    by_number: Dict[int, List[str]],
    findings: List[Finding],
) -> None:
    expert_iter_rx = re.compile(r"Expert Iteration")
    dpo_rx = re.compile(r"\bDPO\b")
    chosen_rx = re.compile(r"\bChosen\b")
    rejected_rx = re.compile(r"\bRejected\b")
    traj_logger_rx = re.compile(r"Trajectory Logger")
    traj_store_or_logger_rx = re.compile(r"Trajectory (?:Store|Logger)")

    if arch_text is not None:
        arch_rel = "docs/architecture.md"
        arch_prose = _strip_fenced_blocks(arch_text)
        layer_role_patterns: Tuple[Tuple[str, re.Pattern], ...] = (
            (
                "L1",
                re.compile(
                    r"\bL1\b[^\n]*(?:介面|上下文|Context Assembler|State Builder)"
                ),
            ),
            (
                "L2",
                re.compile(
                    r"\bL2\b[^\n]*(?:搜尋控制|Decision Engine|Tree Manager|MCTS)"
                ),
            ),
            (
                "L3",
                re.compile(
                    r"\bL3\b[^\n]*(?:雙系統|推論|System\s*[12]|Fast Evaluator|Policy Generator)"
                ),
            ),
            (
                "L4",
                re.compile(
                    r"\bL4\b[^\n]*(?:軌跡|演進|訓練|蒸餾|Trajectory Logger|Trajectory Store)"
                ),
            ),
        )
        for layer, layer_rx in layer_role_patterns:
            if not layer_rx.search(arch_prose):
                findings.append(
                    Finding(
                        code="DOC-ARCH-CONTENT",
                        path=arch_rel,
                        message=f"architecture.md prose must describe {layer} and its architectural role",
                    )
                )

        if not _has_valid_single_round_budget(arch_text):
            findings.append(
                Finding(
                    code="DOC-ARCH-CONTENT",
                    path=arch_rel,
                    message="architecture.md must specify single-round <= 2s / 2000ms latency budget",
                )
            )
        if not _has_valid_total_budget(arch_text):
            findings.append(
                Finding(
                    code="DOC-ARCH-CONTENT",
                    path=arch_rel,
                    message="architecture.md must specify 30-round 45-60s (<= 60s) latency budget",
                )
            )

        if not _has_valid_ece_gate(arch_text):
            findings.append(
                Finding(
                    code="DOC-ARCH-CONTENT",
                    path=arch_rel,
                    message="architecture.md must specify Shadow Mode calibration gate ECE <= 0.05",
                )
            )

        if not _has_valid_rollback_contract(arch_text):
            findings.append(
                Finding(
                    code="DOC-ARCH-CONTENT",
                    path=arch_rel,
                    message="architecture.md must specify KEVH_L1_ENABLED=0 and <= 5s rollback",
                )
            )

        if not (
            _has_positive_term(arch_text, re.compile(r"\.private/"))
            and _has_positive_term(arch_text, re.compile(r"\bKEV_HARNESS_PRIVATE_DIR\b"))
        ):
            findings.append(
                Finding(
                    code="DOC-ARCH-CONTENT",
                    path=arch_rel,
                    message="architecture.md must specify .private/ and KEV_HARNESS_PRIVATE_DIR",
                )
            )

        if not _has_positive_fallback_strategies(arch_text):
            findings.append(
                Finding(
                    code="DOC-ARCH-CONTENT",
                    path=arch_rel,
                    message="architecture.md must positively cover fallback strategies (Heuristic Rules and local lightweight model)",
                )
            )

        kev_adapter_rx = re.compile(r"\b(?:KevClient|system_one)\b")
        kev_ban_hits = any(
            kev_adapter_rx.search(c)
            and (_clause_has_negation(c) or _DOUBLE_NEGATION_RE.search(c))
            for c in _split_clauses(arch_prose)
        )
        if not _has_positive_term(arch_text, kev_adapter_rx) or kev_ban_hits:
            findings.append(
                Finding(
                    code="DOC-ARCH-CONTENT",
                    path=arch_rel,
                    message="architecture.md must positively cover System 1 Adapter bidirectional mapping (KevClient / system_one)",
                )
            )

        if not ("State Builder" in arch_prose and _has_stateless_snapshot(arch_text)):
            findings.append(
                Finding(
                    code="DOC-ARCH-CONTENT",
                    path=arch_rel,
                    message="architecture.md must cover L1 State Builder stateless text snapshot",
                )
            )

        if not _has_full_rules_injection(arch_text):
            findings.append(
                Finding(
                    code="DOC-ARCH-CONTENT",
                    path=arch_rel,
                    message="architecture.md must cover L1 full domain-rule injection",
                )
            )

        if not _has_valid_l4_trajectory_contract(arch_text, traj_logger_rx):
            findings.append(
                Finding(
                    code="DOC-ARCH-CONTENT",
                    path=arch_rel,
                    message="architecture.md must cover L4 Trajectory Logger recording Chosen/Rejected for both Expert Iteration and DPO",
                )
            )

    def _slice_adr_decision_and_non_alt(raw_adr: str) -> Tuple[str, str, bool]:
        adr_lines, sec_map = _extract_adr_sections(raw_adr)
        status_rejected = False
        if "狀態" in sec_map:
            st_s, st_e, _st_lvl = sec_map["狀態"]
            if _ADR_REJECTED_STATUS_RE.search("\n".join(adr_lines[st_s:st_e])):
                status_rejected = True
        if "決策" not in sec_map:
            return "", "", status_rejected
        dec_s, dec_e, _dec_lvl = sec_map["決策"]
        adopted_lines = _filter_adopted_markdown_lines(adr_lines[dec_s:dec_e])
        decision_only = "\n".join(adopted_lines)

        non_alt_chunks: List[str] = []
        for s_name in ("狀態", "背景", "決策", "後果"):
            if s_name in sec_map:
                s_start, s_end, _s_lvl = sec_map[s_name]
                chunk_lines = adr_lines[s_start:s_end]
                if s_name == "決策":
                    chunk_lines = adopted_lines
                non_alt_chunks.append("\n".join(chunk_lines))
        return decision_only, "\n".join(non_alt_chunks), status_rejected

    for adr2_path in by_number.get(2, []):
        adr2_text = adr_texts.get(adr2_path)
        if adr2_text is None:
            continue
        adr2_dec, adr2_non_alt, adr2_rej = _slice_adr_decision_and_non_alt(adr2_text)
        if (
            adr2_rej
            or not _has_stateless_snapshot(adr2_dec)
            or not _has_stateless_snapshot(adr2_non_alt)
        ):
            findings.append(
                Finding(
                    code="DOC-ARCH-CONTENT",
                    path=adr2_path,
                    message="ADR-002 Decision section must positively adopt L1 stateless text snapshot",
                )
            )
        if (
            adr2_rej
            or not _has_full_rules_injection(adr2_dec)
            or not _has_full_rules_injection(adr2_non_alt)
        ):
            findings.append(
                Finding(
                    code="DOC-ARCH-CONTENT",
                    path=adr2_path,
                    message="ADR-002 Decision section must positively adopt L1 full domain-rule injection",
                )
            )

    for adr8_path in by_number.get(8, []):
        adr8_text = adr_texts.get(adr8_path)
        if adr8_text is None:
            continue
        adr8_dec, adr8_non_alt, adr8_rej = _slice_adr_decision_and_non_alt(adr8_text)
        if (
            adr8_rej
            or not _has_valid_l4_trajectory_contract(adr8_dec, traj_store_or_logger_rx)
            or not _has_valid_l4_trajectory_contract(adr8_non_alt, traj_store_or_logger_rx)
        ):
            findings.append(
                Finding(
                    code="DOC-ARCH-CONTENT",
                    path=adr8_path,
                    message="ADR-008 Decision section must positively cover Trajectory Store/Logger recording Chosen and Rejected for Expert Iteration and DPO",
                )
            )
        if (
            adr8_rej
            or not _has_positive_fail_closed(adr8_dec)
            or not _has_positive_fail_closed(adr8_non_alt)
        ):
            findings.append(
                Finding(
                    code="DOC-ARCH-CONTENT",
                    path=adr8_path,
                    message="ADR-008 Decision section must positively specify fail-closed policy when private directory is unavailable",
                )
            )
        adr8_dec_prose = _strip_fenced_blocks(adr8_dec)
        adr8_non_alt_prose = _strip_fenced_blocks(adr8_non_alt)
        has_private_ref = (
            _has_positive_term(adr8_dec, re.compile(r"\.private/"))
            or _has_positive_term(adr8_dec, re.compile(r"\bKEV_HARNESS_PRIVATE_DIR\b"))
        )
        has_public_fallback_ban = any(
            _PUBLIC_WRITE_EXPLICIT_BAN_RE.search(c) is not None
            and not _DOUBLE_NEGATION_RE.search(c)
            and "public_sample" in c
            for c in _split_clauses(adr8_dec_prose)
        )
        if (
            adr8_rej
            or not has_private_ref
            or not has_public_fallback_ban
            or _has_unnegated_public_write_permission(adr8_dec_prose)
            or _has_unnegated_public_write_permission(adr8_non_alt_prose)
        ):
            findings.append(
                Finding(
                    code="DOC-ARCH-CONTENT",
                    path=adr8_path,
                    message="ADR-008 Decision section must cover private overlay directory and prohibit fallback writes to public_sample",
                )
            )


def _collect_markdown_docs(
    root: Path,
    prefetched: Dict[str, str],
    findings: List[Finding],
) -> List[Tuple[str, str]]:
    docs_map: Dict[str, str] = dict(prefetched)
    docs_dir = root / "docs"
    if docs_dir.is_dir():
        for md_path in sorted(docs_dir.rglob("*.md")):
            rel_path = md_path.relative_to(root).as_posix()
            if rel_path in docs_map:
                continue
            if md_path.is_symlink():
                findings.append(
                    Finding(
                        code="DOC-MISSING",
                        path=rel_path,
                        message=f"symlink markdown file is not allowed: {rel_path}",
                    )
                )
                continue
            if not md_path.is_file():
                continue
            text, read_findings = _read_utf8_file(md_path, rel_path, "DOC-MISSING")
            if read_findings:
                findings.extend(read_findings)
                continue
            if text is not None:
                docs_map[rel_path] = text
    return sorted(docs_map.items(), key=lambda pair: pair[0])


def _check_forbidden_synonyms(
    md_docs: Sequence[Tuple[str, str]],
    terms_data: Optional[Dict[str, Any]],
    findings: List[Finding],
) -> None:
    if not terms_data:
        return
    forbidden = terms_data.get("forbidden_synonyms")
    if not isinstance(forbidden, dict):
        return

    compiled_rules: List[Tuple[str, str, Optional[re.Pattern]]] = []
    for syn, canonical in forbidden.items():
        if not isinstance(syn, str) or not syn.strip() or not isinstance(canonical, str):
            continue
        if syn.isascii():
            pattern = re.compile(
                r"(?<![A-Za-z0-9_])" + re.escape(syn) + r"(?![A-Za-z0-9_])",
                re.IGNORECASE,
            )
            compiled_rules.append((syn, canonical, pattern))
        else:
            compiled_rules.append((syn, canonical, None))

    for rel_path, text in md_docs:
        for lineno, line in enumerate(text.splitlines(), start=1):
            for syn, canonical, pattern in compiled_rules:
                matched = bool(pattern.search(line)) if pattern is not None else (syn in line)
                if matched:
                    findings.append(
                        Finding(
                            code="DOC-SYNONYM",
                            path=rel_path,
                            message=f"forbidden synonym {syn!r}; use {canonical!r}",
                            line=lineno,
                        )
                    )


def _is_abstract_term_allowed_path(rel_path: str) -> bool:
    return (
        rel_path == "README.md"
        or rel_path == "config/terms.json"
        or rel_path.startswith("docs/")
    )


def _check_abstract_term_scope(
    root: Path,
    terms_data: Optional[Dict[str, Any]],
    findings: List[Finding],
) -> None:
    terms_to_scan: List[str] = [_default_abstract_term()]
    if terms_data and isinstance(terms_data.get("model_mapping"), dict):
        raw_abstract = terms_data["model_mapping"].get("abstract")
        if isinstance(raw_abstract, str) and raw_abstract.strip():
            cleaned = raw_abstract.strip()
            if cleaned not in terms_to_scan:
                terms_to_scan.append(cleaned)

    term_regexes = [
        re.compile(
            r"(?<![A-Za-z0-9_])" + re.escape(term) + r"(?![A-Za-z0-9_])",
            re.IGNORECASE,
        )
        for term in terms_to_scan
    ]

    candidate_paths = sorted(
        set(list_git_tracked_files(root)) | set(iter_worktree_unignored_files(root))
    )
    for rel_path in candidate_paths:
        if _is_abstract_term_allowed_path(rel_path):
            continue
        file_path = root / rel_path
        if file_path.is_symlink() or not file_path.is_file():
            continue
        try:
            raw = file_path.read_bytes()
        except OSError as exc:
            detail = exc.strerror or type(exc).__name__
            findings.append(
                Finding(
                    code="DOC-JEVAI-SCOPE",
                    path=rel_path,
                    message=f"failed to read {rel_path} for scope scan: {detail}",
                )
            )
            continue
        if b"\x00" in raw:
            continue
        text = raw.decode("utf-8", errors="replace")
        for lineno, line in enumerate(text.splitlines(), start=1):
            if any(rx.search(line) for rx in term_regexes):
                findings.append(
                    Finding(
                        code="DOC-JEVAI-SCOPE",
                        path=rel_path,
                        message="abstract model concept term is only allowed in README.md, docs/**, and config/terms.json",
                        line=lineno,
                    )
                )


def _strip_optional_link_title(raw_target: str) -> str:
    cleaned = raw_target.strip()
    if cleaned.startswith("<") and ">" in cleaned:
        end_angle = cleaned.index(">")
        return cleaned[1:end_angle].strip()
    parts = cleaned.split()
    return parts[0] if parts else ""


def _iter_non_fenced_lines(text: str) -> List[Tuple[int, str]]:
    result: List[Tuple[int, str]] = []
    fence_marker: Optional[str] = None
    for lineno, line in enumerate(text.splitlines(), start=1):
        stripped = line.strip()
        fence_match = FENCE_OPEN_RE.match(stripped)
        if fence_match:
            marker = fence_match.group(1)
            if fence_marker is None:
                fence_marker = marker
            elif (
                stripped.startswith(marker[0] * len(fence_marker))
                and marker[0] == fence_marker[0]
                and len(marker) >= len(fence_marker)
                and not fence_match.group(2).strip()
            ):
                fence_marker = None
            continue
        if fence_marker is not None:
            continue
        result.append((lineno, line))
    return result


def _validate_link_target(
    root: Path,
    resolved_root: Path,
    rel_path: str,
    md_rel_dir: str,
    lineno: int,
    raw_target: str,
    findings: List[Finding],
) -> None:
    target = _strip_optional_link_title(raw_target)
    if not target or target.startswith("#"):
        return
    lower_target = target.lower()
    if (
        lower_target.startswith("http://")
        or lower_target.startswith("https://")
        or lower_target.startswith("mailto:")
        or target.startswith("@kev-harness/")
    ):
        return
    if (
        lower_target.startswith("file://")
        or target.startswith("/")
        or WIN_DRIVE_RE.match(target)
    ):
        findings.append(
            Finding(
                code="DOC-LINK",
                path=rel_path,
                message=f"forbidden absolute or file:// link target: {target}",
                line=lineno,
            )
        )
        return

    path_part = target.split("#", 1)[0].split("?", 1)[0]
    if not path_part:
        return

    joined = path_part if md_rel_dir == "." else f"{md_rel_dir}/{path_part}"
    norm_rel = posixpath.normpath(joined)
    if norm_rel == ".." or norm_rel.startswith("../"):
        findings.append(
            Finding(
                code="DOC-LINK",
                path=rel_path,
                message=f"relative link escapes repository root: {target}",
                line=lineno,
            )
        )
        return

    if not (
        norm_rel in LINK_CHECK_EXACT_TARGETS
        or norm_rel.startswith(LINK_CHECK_PREFIXES)
    ):
        return

    target_abs = root / norm_rel
    try:
        resolved_target = target_abs.resolve()
        is_inside = (
            resolved_target == resolved_root
            or resolved_root in resolved_target.parents
        )
    except OSError:
        is_inside = False

    if not is_inside:
        findings.append(
            Finding(
                code="DOC-LINK",
                path=rel_path,
                message=f"link resolves outside repository root: {target}",
                line=lineno,
            )
        )
        return

    if not target_abs.exists():
        findings.append(
            Finding(
                code="DOC-LINK",
                path=rel_path,
                message=f"broken relative link target: {target}",
                line=lineno,
            )
        )


def _check_markdown_links(
    root: Path,
    md_docs: Sequence[Tuple[str, str]],
    findings: List[Finding],
) -> None:
    resolved_root = root.resolve()

    for rel_path, text in md_docs:
        md_rel_dir = Path(rel_path).parent.as_posix()
        non_fenced = _iter_non_fenced_lines(text)

        ref_defs: Dict[str, Tuple[str, int]] = {}
        for lineno, line in non_fenced:
            def_match = MD_REF_DEF_RE.match(line)
            if def_match:
                ref_id = def_match.group(1).strip().lower()
                if ref_id and ref_id not in ref_defs:
                    ref_defs[ref_id] = (def_match.group(2), lineno)

        checked_refs: Set[str] = set()
        for lineno, line in non_fenced:
            if MD_REF_DEF_RE.match(line):
                continue
            scrubbed = INLINE_CODE_RE.sub("", line)
            for match in MD_LINK_RE.finditer(scrubbed):
                _validate_link_target(
                    root, resolved_root, rel_path, md_rel_dir, lineno, match.group(1), findings
                )
            for match in MD_REF_LINK_RE.finditer(scrubbed):
                ref_key = (match.group(2) or match.group(1)).strip().lower()
                if ref_key in ref_defs:
                    checked_refs.add(ref_key)
                    _validate_link_target(
                        root,
                        resolved_root,
                        rel_path,
                        md_rel_dir,
                        lineno,
                        ref_defs[ref_key][0],
                        findings,
                    )
            scrubbed_shortcut = MD_REF_LINK_RE.sub("", MD_LINK_RE.sub("", scrubbed))
            for match in MD_SHORTCUT_REF_RE.finditer(scrubbed_shortcut):
                ref_key = match.group(1).strip().lower()
                if ref_key in ref_defs:
                    checked_refs.add(ref_key)
                    _validate_link_target(
                        root,
                        resolved_root,
                        rel_path,
                        md_rel_dir,
                        lineno,
                        ref_defs[ref_key][0],
                        findings,
                    )

        for ref_id, (raw_target, def_lineno) in ref_defs.items():
            if ref_id not in checked_refs:
                _validate_link_target(
                    root, resolved_root, rel_path, md_rel_dir, def_lineno, raw_target, findings
                )


def _strip_mermaid_inline_comment(line: str) -> str:
    in_quotes = False
    i = 0
    length = len(line)
    while i < length:
        ch = line[i]
        if ch == '"':
            in_quotes = not in_quotes
        elif not in_quotes and ch == "%" and i + 1 < length and line[i + 1] == "%":
            return line[:i].rstrip()
        i += 1
    return line


def _mask_quoted_strings(line: str) -> str:
    out: List[str] = []
    in_quotes = False
    for ch in line:
        if ch == '"':
            in_quotes = not in_quotes
            out.append('"')
        elif in_quotes:
            out.append(" ")
        else:
            out.append(ch)
    return "".join(out)


def _has_balanced_double_quotes(line: str) -> bool:
    return line.count('"') % 2 == 0


def _is_single_quoted(label: str) -> bool:
    if len(label) < 2 or label[0] != '"' or label[-1] != '"':
        return False
    return '"' not in label[1:-1]


def _check_label_text(
    rel_path: str,
    lineno: int,
    raw_label: str,
    findings: List[Finding],
    reject_whitespace: bool = False,
) -> None:
    trimmed = raw_label.strip()
    if _is_single_quoted(trimmed):
        return
    if any(ch in SPECIAL_LABEL_CHARS for ch in trimmed):
        findings.append(
            Finding(
                code="DOC-MERMAID",
                path=rel_path,
                message=f"Mermaid node label with special characters must be double-quoted: {trimmed}",
                line=lineno,
            )
        )
        return
    if reject_whitespace and any(ch.isspace() for ch in trimmed):
        findings.append(
            Finding(
                code="DOC-MERMAID",
                path=rel_path,
                message=f"Mermaid state label with whitespace must be double-quoted: {trimmed}",
                line=lineno,
            )
        )


def _find_matching_shape_close(
    stmt: str,
    content_start: int,
    opener: str,
    closers: Tuple[str, ...],
) -> Optional[Tuple[int, int]]:
    length = len(stmt)
    in_quotes = False
    i = content_start
    single_bracket_depth = 1 if len(opener) == 1 and opener in ("[", "(", "{") else 0
    close_char = closers[0] if single_bracket_depth else ""

    while i < length:
        ch = stmt[i]
        if ch == '"':
            in_quotes = not in_quotes
            i += 1
            continue
        if in_quotes:
            i += 1
            continue

        if single_bracket_depth:
            if ch == opener:
                single_bracket_depth += 1
            elif ch == close_char:
                single_bracket_depth -= 1
                if single_bracket_depth == 0:
                    return i, i + 1
            i += 1
            continue

        for closer in closers:
            if stmt.startswith(closer, i):
                return i, i + len(closer)
        i += 1

    return None


def _skip_flowchart_ws(stmt: str, idx: int) -> int:
    length = len(stmt)
    while idx < length and stmt[idx] in (" ", "\t"):
        idx += 1
    return idx


def _parse_flowchart_node_atom(
    stmt: str,
    idx: int,
    rel_path: str,
    lineno: int,
    findings: List[Finding],
) -> Tuple[Optional[int], Optional[str]]:
    i = _skip_flowchart_ws(stmt, idx)
    length = len(stmt)
    if i >= length:
        return None, "incomplete or missing arrow endpoint in flowchart"
    if FLOWCHART_BIDIR_EDGE_START_RE.match(stmt[i:]):
        return None, "missing source node before arrow in flowchart"
    first = stmt[i]
    if not (first.isalnum() or first == "_"):
        return None, "invalid or missing node endpoint in flowchart"

    ident_end = i + 1
    while ident_end < length:
        ch = stmt[ident_end]
        if ch.isalnum() or ch == "_":
            ident_end += 1
        elif (
            ch in ".-"
            and ident_end + 1 < length
            and (stmt[ident_end + 1].isalnum() or stmt[ident_end + 1] == "_")
        ):
            ident_end += 1
        else:
            break

    for opener, closers in NODE_SHAPES:
        if stmt.startswith(opener, ident_end):
            content_start = ident_end + len(opener)
            close_span = _find_matching_shape_close(stmt, content_start, opener, closers)
            if close_span is None:
                return None, f"unclosed node shape {opener!r} in flowchart"
            close_start, close_end = close_span
            inner_label = stmt[content_start:close_start]
            if not inner_label.strip():
                return None, f"empty node label in shape {opener!r} in flowchart"
            _check_label_text(rel_path, lineno, inner_label, findings)
            ident_end = close_end
            break

    cls_match = FLOWCHART_CLASS_SUFFIX_RE.match(stmt[ident_end:])
    if cls_match:
        ident_end += cls_match.end()

    return ident_end, None


def _parse_flowchart_node_group(
    stmt: str,
    idx: int,
    rel_path: str,
    lineno: int,
    findings: List[Finding],
) -> Tuple[Optional[int], Optional[str]]:
    pos, err = _parse_flowchart_node_atom(stmt, idx, rel_path, lineno, findings)
    if err is not None or pos is None:
        return None, err
    length = len(stmt)
    while True:
        probe = _skip_flowchart_ws(stmt, pos)
        if probe < length and stmt[probe] == "&":
            pos, err = _parse_flowchart_node_atom(
                stmt, probe + 1, rel_path, lineno, findings
            )
            if err is not None or pos is None:
                return None, "missing or invalid node after '&' in flowchart"
        else:
            break
    return pos, None


def _parse_flowchart_inline_edge(
    stmt: str,
    idx: int,
    rel_path: str,
    lineno: int,
    findings: List[Finding],
) -> Optional[int]:
    length = len(stmt)
    if idx + 3 >= length:
        return None
    prefix = stmt[idx : idx + 2]
    if prefix not in ("--", "-.", "==") or stmt[idx + 2] not in (" ", "\t"):
        return None

    text_start = _skip_flowchart_ws(stmt, idx + 2)
    if text_start >= length:
        return None
    first_ch = stmt[text_start]
    if not (first_ch == '"' or first_ch.isalnum() or first_ch == "_"):
        return None

    if prefix == "--":
        close_rx = re.compile(
            r"^(?:-->|---|--[xo](?=$|\s))(?![-=.~<>+!])"
        )
    elif prefix == "-.":
        close_rx = re.compile(r"^(?:\.+->|\.+-(?![-=.~<>+!]))")
    else:
        close_rx = re.compile(r"^(?:={2,}>|={3,})(?![-=.~<>+!])")

    in_quotes = False
    cursor = text_start
    while cursor < length:
        ch = stmt[cursor]
        if ch == '"':
            in_quotes = not in_quotes
            cursor += 1
            continue
        if in_quotes:
            cursor += 1
            continue
        if cursor > text_start and stmt[cursor - 1] in (" ", "\t"):
            m_close = close_rx.match(stmt[cursor:])
            if m_close:
                raw_label = stmt[text_start:cursor].strip()
                if not raw_label:
                    return None
                _check_label_text(rel_path, lineno, raw_label, findings)
                return cursor + m_close.end()
        if ch in ("|", "<", ">", ";"):
            return None
        if stmt.startswith("->", cursor) or stmt.startswith("=>", cursor):
            return None
        cursor += 1
    return None


def _parse_flowchart_edge_op(
    stmt: str,
    idx: int,
    rel_path: str,
    lineno: int,
    findings: List[Finding],
) -> Tuple[Optional[int], Optional[str]]:
    i = _skip_flowchart_ws(stmt, idx)
    length = len(stmt)
    if i >= length:
        return None, "missing arrow operator in flowchart"

    inline_end = _parse_flowchart_inline_edge(stmt, i, rel_path, lineno, findings)
    if inline_end is not None:
        return inline_end, None

    direct_match = FLOWCHART_DIRECT_EDGE_RE.match(stmt[i:])
    if direct_match is None:
        return None, "invalid arrow syntax in flowchart"

    j = i + direct_match.end()
    probe = _skip_flowchart_ws(stmt, j)
    if probe < length and stmt[probe] == "|":
        in_quotes = False
        p_cur = probe + 1
        end_pipe: Optional[int] = None
        while p_cur < length:
            ch = stmt[p_cur]
            if ch == '"':
                in_quotes = not in_quotes
            elif not in_quotes and ch == "|":
                end_pipe = p_cur
                break
            p_cur += 1
        if end_pipe is None:
            return None, "unclosed edge label pipe '|' in flowchart"
        pipe_label = stmt[probe + 1 : end_pipe].strip()
        if not pipe_label:
            return None, "empty edge label pipe '||' in flowchart"
        _check_label_text(rel_path, lineno, pipe_label, findings)
        j = end_pipe + 1

    return j, None


def _validate_flowchart_substmt(
    rel_path: str,
    lineno: int,
    sub_s: str,
    findings: List[Finding],
) -> None:
    if not _has_balanced_double_quotes(sub_s):
        return
    if re.match(
        r"^\s*(?:classDef|class|style|linkStyle|click|direction|accTitle|accDescr)\b",
        sub_s,
    ):
        if not any(pat.match(sub_s) for pat in FLOWCHART_DIRECTIVE_PATTERNS):
            findings.append(
                Finding(
                    code="DOC-MERMAID",
                    path=rel_path,
                    message="invalid directive syntax in flowchart",
                    line=lineno,
                )
            )
        return

    pos, err = _parse_flowchart_node_group(sub_s, 0, rel_path, lineno, findings)
    if err is not None or pos is None:
        findings.append(
            Finding(
                code="DOC-MERMAID",
                path=rel_path,
                message=err or "invalid node syntax in flowchart",
                line=lineno,
            )
        )
        return

    length = len(sub_s)
    while True:
        pos = _skip_flowchart_ws(sub_s, pos)
        if pos >= length:
            break
        pos, err = _parse_flowchart_edge_op(sub_s, pos, rel_path, lineno, findings)
        if err is not None or pos is None:
            findings.append(
                Finding(
                    code="DOC-MERMAID",
                    path=rel_path,
                    message=err or "invalid arrow syntax in flowchart",
                    line=lineno,
                )
            )
            return
        pos, err = _parse_flowchart_node_group(sub_s, pos, rel_path, lineno, findings)
        if err is not None or pos is None:
            findings.append(
                Finding(
                    code="DOC-MERMAID",
                    path=rel_path,
                    message=err or "incomplete or malformed arrow endpoint in flowchart",
                    line=lineno,
                )
            )
            return


def _split_top_level_mermaid_semicolons(stmt: str) -> Tuple[List[str], bool]:
    """Split a Mermaid statement on top-level unquoted/unbracketed semicolons."""
    parts: List[str] = []
    buf: List[str] = []
    in_quotes = False
    in_pipes = False
    bracket_depth = 0
    saw_semicolon = False

    for ch in stmt:
        if ch == '"':
            in_quotes = not in_quotes
            buf.append(ch)
            continue
        if in_quotes:
            buf.append(ch)
            continue
        if ch in "([{":
            bracket_depth += 1
            buf.append(ch)
            continue
        if ch in ")]}" and bracket_depth > 0:
            bracket_depth -= 1
            buf.append(ch)
            continue
        if ch == "|" and bracket_depth == 0:
            in_pipes = not in_pipes
            buf.append(ch)
            continue
        if ch == ";" and bracket_depth == 0 and not in_pipes:
            saw_semicolon = True
            parts.append("".join(buf))
            buf = []
            continue
        buf.append(ch)
    parts.append("".join(buf))
    return parts, saw_semicolon


def _extract_mermaid_blocks(
    rel_path: str,
    text: str,
    findings: List[Finding],
) -> List[Tuple[int, List[Tuple[int, str]]]]:
    blocks: List[Tuple[int, List[Tuple[int, str]]]] = []
    visible_text = _mask_html_comments_outside_fences(text)
    lines = visible_text.splitlines()
    other_fence: Optional[str] = None
    mermaid_fence: Optional[str] = None
    mermaid_start = 0
    current_lines: List[Tuple[int, str]] = []

    for lineno, raw_line in enumerate(lines, start=1):
        stripped = raw_line.strip()
        if mermaid_fence is not None:
            fence_char = mermaid_fence[0]
            if (
                stripped.startswith(fence_char)
                and set(stripped) == {fence_char}
                and len(stripped) >= len(mermaid_fence)
            ):
                blocks.append((mermaid_start, current_lines))
                mermaid_fence = None
                current_lines = []
            else:
                current_lines.append((lineno, raw_line))
            continue

        if other_fence is not None:
            if (
                stripped.startswith(other_fence[0])
                and set(stripped) == {other_fence[0]}
                and len(stripped) >= len(other_fence)
            ):
                other_fence = None
            continue

        mermaid_match = MERMAID_OPEN_RE.match(stripped)
        if mermaid_match:
            mermaid_fence = mermaid_match.group(1)
            mermaid_start = lineno
            current_lines = []
            continue

        fence_match = FENCE_OPEN_RE.match(stripped)
        if fence_match:
            other_fence = fence_match.group(1)

    if mermaid_fence is not None:
        findings.append(
            Finding(
                code="DOC-MERMAID",
                path=rel_path,
                message="unclosed mermaid code fence",
                line=mermaid_start,
            )
        )

    return blocks


def _validate_arch_single_round_sequence(
    body_stmts: Sequence[Tuple[int, str]],
) -> bool:
    id_l = r"(?<![A-Za-z0-9_])"
    id_r = r"(?![A-Za-z0-9_])"
    action_neg_rx = re.compile(
        rf"(?:{id_l}(?:skip(?:ped|ping)?|omit(?:ted|ting)?|bypass(?:ed|ing)?|disable(?:d|s|ing)?|no\s+(?:choice|noul|score|top[-_ ]?k)|not\s+(?:call|run|execute|invoke|use|retain|keep)){id_r}|跳過|略過|不執行|不呼叫|不得|禁止|停用|關閉|取消)",
        re.IGNORECASE,
    )
    sequential_rx = re.compile(
        rf"(?:{id_l}(?:sequential(?:ly)?|serial(?:ly)?){id_r}|循序|串列|逐一串行|串行)",
        re.IGNORECASE,
    )
    parallel_rx = re.compile(rf"(?:{id_l}parallel(?:ly)?{id_r}|平行)", re.IGNORECASE)
    choice_prim_rx = re.compile(rf"{id_l}Choice{id_r}")
    choice_mention_rx = re.compile(
        rf"(?:{id_l}(?:Choice|Dynamic\s+Pruning){id_r}|動態剪枝)"
    )
    noul_prim_rx = re.compile(rf"{id_l}Noul{id_r}")
    noul_mention_rx = re.compile(
        rf"(?:{id_l}(?:Noul|Early\s+Stopping){id_r}|早停檢查)"
    )
    topk_rx = re.compile(rf"{id_l}top[-_ ]?k{id_r}", re.IGNORECASE)
    score_rx = re.compile(
        rf"(?:{id_l}(?:Score|Value\s+Scoring){id_r}|價值打分|價值評分)",
        re.IGNORECASE,
    )
    early_stop_false_rx = re.compile(
        rf"(?:!\s*early[-_\s]?stop{id_r}|{id_l}not\s+early[-_\s]?stop{id_r}|{id_l}early[-_\s]?stop\s*(?:==?|:|為|is)\s*(?:false|0){id_r})",
        re.IGNORECASE,
    )
    negated_continue_rx = re.compile(
        rf"(?:!\s*continue{id_r}|{id_l}not\s+continue{id_r}|{id_l}outcome\s*!=\s*\"?continue\"?|{id_l}continue\s*(?:==?|:)\s*(?:false|0){id_r})",
        re.IGNORECASE,
    )
    survival_neg_rx = re.compile(
        rf"(?:{id_l}(?:no|none|zero)\s+(?:surviv\w*|nodes?|candidates?|children){id_r}|{id_l}not\s+surviv\w*{id_r}|{id_l}non[-_\s]?surviv\w*{id_r}|{id_l}all\s+(?:terminated|stopped|pruned|failed){id_r}|{id_l}outcome\s*(?:==?|:)\s*\"?(?:constraint_violated|goal_reached)\"?|(?<!not\s)(?<!non-)(?<!non\s)(?<!no\s){id_l}(?:terminated|early[-_\s]?stop(?:ped)?){id_r}|無存活|未存活|不存活|無子節點|全部終止|皆已終止|均已終止|(?<![未不非無])(?:已終止|觸發終止|觸發早停))",
        re.IGNORECASE,
    )
    selected_choice_only_retention_rx = re.compile(
        rf"(?:{id_l}(?:only|just|solely)\s+(?:retain(?:ed|s|ing)?|keep(?:s|ing)?|kept|select(?:ed|s|ing)?)\s+selected_choice{id_r}"
        rf"|{id_l}(?:retain(?:ed|s|ing)?|keep(?:s|ing)?|kept|select(?:ed|s|ing)?)\s+(?:only\s+)?selected_choice(?:\s*[\(\[（【][^)\]）】]{{0,36}}[\)\]）】])?\s*(?:only)?{id_r}"
        r"|(?:僅|只)\s*(?:保留|留存|選取)\s*selected_choice)",
        re.IGNORECASE,
    )
    selected_choice_diag_rx = re.compile(
        rf"(?:(?:{id_l}and{id_r}|&|[,，;；])\s*)?(?:(?:{id_l}(?:log|record|save|emit|track)(?:ging|ed|s)?{id_r}|記錄|紀錄)\s+)?{id_l}selected_choice{id_r}(?:\s*[\(\[（【][^)\]）】]{{0,36}}{id_l}top[-_ ]?1{id_r}[^)\]）】]{{0,36}}[\)\]）】]|\s*(?:is|=|==|:|為)\s*{id_l}top[-_ ]?1(?:\s+string|\s*字串)?{id_r})?",
        re.IGNORECASE,
    )
    non_exec_telemetry_rx = re.compile(
        rf"(?:{id_l}(?:log(?:ging|ged|s)?|audit(?:ing)?|trace|tracing|print(?:ing)?|dump(?:ing)?|dry[-_\s]?run|mock(?:ed|ing)?|simulat(?:e|ed|ing)|noop|no[-_\s]?op){id_r}"
        rf"|{id_l}field\s+names?{id_r}"
        rf"|{id_l}request\s+only{id_r}"
        rf"|{id_l}metadata\s+only{id_r}"
        rf"|{id_l}schema\s+only{id_r}"
        r"|(?:僅|只)\s*(?:記錄|紀錄|寫入日誌|印出|模擬)"
        r"|(?:欄位名稱|純紀錄|純記錄|僅請求))",
        re.IGNORECASE,
    )
    node_subset_rx = re.compile(
        rf"(?:{id_l}(?:first\s+(?:node|candidate|child|action|branch)|single\s+(?:node|candidate|child|action|branch)|subset|partial|sample\w*|sampling|random){id_r}"
        r"|(?:只|僅)\s*(?:保留|取|處理|評估|檢查|打分|執行)?\s*(?:第一(?:個|名)|首(?:個|名)|單一|部分)"
        r"|(?:僅首個|單一節點|首個節點|第一個節點|部分節點|抽樣))",
        re.IGNORECASE,
    )
    discard_candidates_rx = re.compile(
        rf"(?:{id_l}(?:discard|drop|clear|empty|flush|abandon|ignore)\s+(?:all\s+|retained\s+|remaining\s+)?(?:top[-_ ]?k|candidates?|children|nodes?|results?|scores?){id_r}"
        rf"|{id_l}(?:retain|keep|select)\s+(?:0|zero|no|none){id_r}"
        r"|(?:捨棄|丟棄|清空|放棄|忽略)\s*(?:所有|全部|保留的?|剩餘的?)?\s*(?:Top[-_ ]?K|候選|子節點|節點|結果|分數))",
        re.IGNORECASE,
    )
    stale_data_rx = re.compile(
        rf"(?:{id_l}(?:previous|prior\s+round|last\s+round|stale|hardcoded|dummy|fake){id_r}|先前|上一輪|前一輪|舊有|假造)",
        re.IGNORECASE,
    )
    mode_filter_rx = re.compile(
        rf"(?:{id_l}(?:debug|cache|miss|hit){id_r}|除錯|快取)",
        re.IGNORECASE,
    )
    restrictive_filter_rx = re.compile(
        rf"(?:{node_subset_rx.pattern}|{mode_filter_rx.pattern})",
        re.IGNORECASE,
    )
    zero_iter_rx = re.compile(
        rf"(?:^\s*loop\s+0\s*$|{id_l}(?:0\s*(?:times|iterations?|rounds?)|false|never){id_r}|(?<![0-9.])0\s*(?:次|輪)|零\s*(?:次|輪)|永不執行)",
        re.IGNORECASE,
    )

    def _has_survival_neg(hdr_text: str) -> bool:
        if negated_continue_rx.search(hdr_text):
            return True
        cleaned = early_stop_false_rx.sub("", hdr_text)
        return bool(survival_neg_rx.search(cleaned))

    # 4-state Boolean lattice over (viable, goal_reached):
    # (T, F) -> survived; (T, T) -> goal_reached; (F, F) -> violated; (F, T) -> violated.
    vec_all: Tuple[bool, bool, bool, bool] = (True, True, True, True)
    vec_surv: Tuple[bool, bool, bool, bool] = (True, False, False, False)
    vec_viable: Tuple[bool, bool, bool, bool] = (True, True, False, False)
    vec_not_goal: Tuple[bool, bool, bool, bool] = (True, False, True, False)
    vec_term: Tuple[bool, bool, bool, bool] = (False, True, True, True)
    vec_goal: Tuple[bool, bool, bool, bool] = (False, True, False, False)
    vec_goal_raw: Tuple[bool, bool, bool, bool] = (False, True, False, True)
    vec_viol: Tuple[bool, bool, bool, bool] = (False, False, True, True)

    surv_atom_eq_outcome_rx = re.compile(
        r'^outcome\s*(?:==?|:|is|為)\s*[`"\']*continue[`"\']*$',
        re.IGNORECASE,
    )
    surv_atom_neq_outcome_rx = re.compile(
        r'^outcome\s*!=\s*[`"\']*continue[`"\']*$',
        re.IGNORECASE,
    )
    surv_atom_eq_goal_outcome_rx = re.compile(
        r'^outcome\s*(?:==?|:|is|為)\s*[`"\']*goal_reached[`"\']*$',
        re.IGNORECASE,
    )
    surv_atom_eq_viol_outcome_rx = re.compile(
        r'^outcome\s*(?:==?|:|is|為)\s*[`"\']*constraint_violated[`"\']*$',
        re.IGNORECASE,
    )
    surv_atom_eq_early_rx = re.compile(
        r'^(?:!\s*early[-_\s]?stop|not\s+early[-_\s]?stop|early[-_\s]?stop\s*(?:==?|:|is|為)\s*[`"\']*(?:false|0)[`"\']*)$',
        re.IGNORECASE,
    )
    surv_atom_eq_early_true_rx = re.compile(
        r'^early[-_\s]?stop\s*(?:==?|:|is|為)\s*[`"\']*(?:true|1)[`"\']*$',
        re.IGNORECASE,
    )
    surv_atom_viable_cmp_rx = re.compile(
        r'^(?:(?:path_)?viability(?:_probability)?\s*>\s*(?:applied_thresholds\.)?viability_fail_threshold|(?:applied_thresholds\.)?viability_fail_threshold\s*<\s*(?:path_)?viability(?:_probability)?)$',
        re.IGNORECASE,
    )
    surv_atom_viol_cmp_rx = re.compile(
        r'^(?:(?:path_)?viability(?:_probability)?\s*<=\s*(?:applied_thresholds\.)?viability_fail_threshold|(?:applied_thresholds\.)?viability_fail_threshold\s*>=\s*(?:path_)?viability(?:_probability)?)$',
        re.IGNORECASE,
    )
    surv_atom_not_goal_cmp_rx = re.compile(
        r'^(?:goal(?:_probability|_completion)?\s*<\s*(?:applied_thresholds\.)?goal_reached_threshold|(?:applied_thresholds\.)?goal_reached_threshold\s*>\s*goal(?:_probability|_completion)?)$',
        re.IGNORECASE,
    )
    surv_atom_goal_cmp_rx = re.compile(
        r'^(?:goal(?:_probability|_completion)?\s*>=\s*(?:applied_thresholds\.)?goal_reached_threshold|(?:applied_thresholds\.)?goal_reached_threshold\s*<=\s*goal(?:_probability|_completion)?)$',
        re.IGNORECASE,
    )
    surv_atom_en_benign_rx = re.compile(
        rf"{id_l}(?:all|each|every|remaining|retained|top[-_ ]?k|child(?:ren)?|candidate[s]?|state|node[s]?|branch(?:es)?|path[s]?|parallel(?:ly)?|for){id_r}",
        re.IGNORECASE,
    )
    surv_atom_zh_benign_rx = re.compile(
        r"(?:所有|全部|其餘|保留的?|Top[-_ ]?K|子節點|狀態節點|候選節點|候選分支|候選|節點|分支|路徑|平行(?:評估|打分|執行)?|的|之)",
        re.IGNORECASE,
    )
    surv_core_en_rx = re.compile(
        r"^(?:(?:surviv(?:ed|ing)|continue|not\s+terminated|non[-_\s]*terminated|not\s+early[-_\s]*stopped)(?:\s+(?:surviv(?:ed|ing)|continue|not\s+terminated|non[-_\s]*terminated|not\s+early[-_\s]*stopped))*)$",
        re.IGNORECASE,
    )
    surv_zh_tok_rx = re.compile(
        r"(未觸發(?:終止|早停)|未(?:終止|早停)|尚未達標|未達標|合規可行|不合規|不可行|合規|可行|存活|繼續(?:探索|評估|執行)?|無效終止|違規終止|違反限制|違規|目標已達成|目標達成|已達標|達標終止|達標|早停終止|觸發(?:終止|早停)|已終止|終止)"
    )
    surv_cond_lexer_rx = re.compile(
        rf"([()（）\[\]]|{id_l}or{id_r}|\|\||或|[/／]|{id_l}and{id_r}|&&|&|[,，;；]|且|並且|同時|{id_l}when{id_r}|{id_l}if{id_r}|{id_l}where{id_r}|僅當)",
        re.IGNORECASE,
    )

    def _vec_and(
        a: Tuple[bool, bool, bool, bool],
        b: Tuple[bool, bool, bool, bool],
    ) -> Tuple[bool, bool, bool, bool]:
        return (a[0] and b[0], a[1] and b[1], a[2] and b[2], a[3] and b[3])

    def _vec_or(
        a: Tuple[bool, bool, bool, bool],
        b: Tuple[bool, bool, bool, bool],
    ) -> Tuple[bool, bool, bool, bool]:
        return (a[0] or b[0], a[1] or b[1], a[2] or b[2], a[3] or b[3])

    def _vec_not(
        a: Tuple[bool, bool, bool, bool],
    ) -> Tuple[bool, bool, bool, bool]:
        return (not a[0], not a[1], not a[2], not a[3])

    def _eval_post_noul_atom_4state(
        raw_atom: str,
    ) -> Optional[Tuple[bool, bool, bool, bool]]:
        atom = raw_atom.strip().strip('`"\' ')
        if not atom:
            return None
        if (
            action_neg_rx.search(atom)
            or sequential_rx.search(atom)
            or restrictive_filter_rx.search(atom)
        ):
            return None
        if surv_atom_eq_outcome_rx.match(atom) or surv_atom_eq_early_rx.match(atom):
            return vec_surv
        if surv_atom_neq_outcome_rx.match(atom) or surv_atom_eq_early_true_rx.match(atom):
            return vec_term
        if surv_atom_eq_goal_outcome_rx.match(atom):
            return vec_goal
        if surv_atom_eq_viol_outcome_rx.match(atom):
            return vec_viol
        if surv_atom_viable_cmp_rx.match(atom):
            return vec_viable
        if surv_atom_viol_cmp_rx.match(atom):
            return vec_viol
        if surv_atom_not_goal_cmp_rx.match(atom):
            return vec_not_goal
        if surv_atom_goal_cmp_rx.match(atom):
            return vec_goal_raw
        stripped = surv_atom_en_benign_rx.sub(" ", atom)
        stripped = surv_atom_zh_benign_rx.sub("", stripped)
        core = re.sub(r"\s+", " ", stripped).strip()
        if not core:
            return None
        if surv_core_en_rx.match(core):
            return vec_surv
        if re.match(r"^viable$", core, re.IGNORECASE):
            return vec_viable
        if re.match(
            r"^(?:not\s+viable|inviable|constraint[-_\s]+violated|violated)$",
            core,
            re.IGNORECASE,
        ):
            return vec_viol
        if re.match(
            r"^(?:not\s+goal(?:[-_\s]*reached)?|goal\s+not\s+reached)$",
            core,
            re.IGNORECASE,
        ):
            return vec_not_goal
        if re.match(r"^goal[-_\s]+reached$", core, re.IGNORECASE):
            return vec_goal
        if re.match(
            r"^(?:terminated|early[-_\s]*stop(?:ped)?)$", core, re.IGNORECASE
        ):
            return vec_term

        zh_nospace = core.replace(" ", "")
        zh_tokens = surv_zh_tok_rx.findall(zh_nospace)
        if not zh_tokens or "".join(zh_tokens) != zh_nospace:
            return None
        acc: Tuple[bool, bool, bool, bool] = vec_all
        for zt in zh_tokens:
            if zt in ("合規可行", "合規", "可行"):
                acc = _vec_and(acc, vec_viable)
            elif zt in ("未達標", "尚未達標"):
                acc = _vec_and(acc, vec_not_goal)
            elif zt in ("不合規", "不可行", "無效終止", "違規終止", "違反限制", "違規"):
                acc = _vec_and(acc, vec_viol)
            elif zt in ("目標已達成", "目標達成", "已達標", "達標終止", "達標"):
                acc = _vec_and(acc, vec_goal)
            elif zt in ("早停終止", "觸發終止", "觸發早停", "已終止", "終止"):
                acc = _vec_and(acc, vec_term)
            else:
                acc = _vec_and(acc, vec_surv)
        return acc

    def _eval_post_noul_header_4state(
        hdr_text: str,
        *,
        allow_bare_else: bool = False,
    ) -> Optional[Tuple[bool, bool, bool, bool]]:
        if (
            action_neg_rx.search(hdr_text)
            or sequential_rx.search(hdr_text)
            or restrictive_filter_rx.search(hdr_text)
        ):
            return None
        cond_body = re.sub(
            rf"^\s*(?:opt|alt|else){id_r}\s*", "", hdr_text, flags=re.IGNORECASE
        ).strip()
        if not cond_body:
            return vec_all if allow_bare_else else None

        raw_parts = surv_cond_lexer_rx.split(cond_body)
        tokens: List[Tuple[str, str]] = []
        for idx_p, part in enumerate(raw_parts):
            p_str = part.strip()
            if not p_str:
                continue
            if idx_p % 2 == 1:
                low = p_str.lower()
                if p_str in ("(", "（", "["):
                    if tokens and tokens[-1][0] in ("ATOM", "RPAREN"):
                        tokens.append(("AND", "&&"))
                    tokens.append(("LPAREN", p_str))
                elif p_str in (")", "）", "]"):
                    tokens.append(("RPAREN", p_str))
                elif low in ("or", "||", "或", "/", "／"):
                    tokens.append(("OR", p_str))
                else:
                    tokens.append(("AND", p_str))
            else:
                if tokens and tokens[-1][0] == "RPAREN":
                    tokens.append(("AND", "&&"))
                tokens.append(("ATOM", p_str))

        if not tokens:
            return None

        cursor = 0

        def _parse_or() -> Optional[Tuple[bool, bool, bool, bool]]:
            nonlocal cursor
            left = _parse_and()
            if left is None:
                return None
            while cursor < len(tokens) and tokens[cursor][0] == "OR":
                cursor += 1
                right = _parse_and()
                if right is None:
                    return None
                left = _vec_or(left, right)
            return left

        def _parse_and() -> Optional[Tuple[bool, bool, bool, bool]]:
            nonlocal cursor
            left = _parse_factor()
            if left is None:
                return None
            while cursor < len(tokens) and tokens[cursor][0] == "AND":
                cursor += 1
                right = _parse_factor()
                if right is None:
                    return None
                left = _vec_and(left, right)
            return left

        def _parse_factor() -> Optional[Tuple[bool, bool, bool, bool]]:
            nonlocal cursor
            if cursor >= len(tokens):
                return None
            tk_kind, tk_val = tokens[cursor]
            if tk_kind == "LPAREN":
                cursor += 1
                inner = _parse_or()
                if inner is None or cursor >= len(tokens) or tokens[cursor][0] != "RPAREN":
                    return None
                cursor += 1
                return inner
            if tk_kind == "ATOM":
                cursor += 1
                return _eval_post_noul_atom_4state(tk_val)
            return None

        evaluated = _parse_or()
        if evaluated is None or cursor != len(tokens):
            return None
        return evaluated

    def _eval_post_noul_branch_4state(
        blk: Dict[str, Any],
        br_idx: int,
    ) -> Optional[Tuple[bool, bool, bool, bool]]:
        avail = vec_all
        for prev_i in range(br_idx):
            prev_hdr = str(blk["branches"][prev_i]["header"])
            prev_v = _eval_post_noul_header_4state(prev_hdr, allow_bare_else=False)
            if prev_v is None:
                return None
            avail = _vec_and(avail, _vec_not(prev_v))
        curr_hdr = str(blk["branches"][br_idx]["header"])
        allow_bare = str(blk["kind"]) == "alt" and br_idx > 0
        curr_v = _eval_post_noul_header_4state(curr_hdr, allow_bare_else=allow_bare)
        if curr_v is None:
            return None
        return _vec_and(avail, curr_v)

    topk_guard_cmp_rx = re.compile(
        rf"(?:{id_l}(?:top[-_ ]?k|k|retained|remaining|candidates?|children|nodes?|count)\s*(?:>\s*0|>=\s*1|!=\s*0)|數量\s*(?:>\s*0|>=\s*1|!=\s*0))",
        re.IGNORECASE,
    )
    topk_guard_en_tok_rx = re.compile(
        rf"{id_l}(?:top[-_ ]?k|retained|remaining|remains?|kept|selected|after\s+pruning|non[-_ ]?empty|exists?|has|have|any|all|each|every|candidate|candidates|action|actions|child|children|state|node|nodes|branch|branches|for|if|when){id_r}",
        re.IGNORECASE,
    )
    topk_guard_zh_tok_rx = re.compile(
        r"(?:保留(?:的)?|剩餘(?:的)?|留存(?:的)?|剪枝後|有|存在|非空|所有|全部|每個|各|候選(?:行動|節點|子節點|分支)?|子節點|狀態節點|節點|分支|的|之)"
    )
    topk_guard_noun_rx = re.compile(
        rf"(?:{id_l}(?:top[-_ ]?k|candidates?|actions?|child(?:ren)?|nodes?|branch(?:es)?){id_r}|候選|子節點|節點|分支)",
        re.IGNORECASE,
    )
    topk_guard_exist_rx = re.compile(
        rf"(?:{id_l}(?:top[-_ ]?k|retained|remaining|remains?|kept|selected|non[-_ ]?empty|exists?|has|have){id_r}|>\s*0|>=\s*1|!=\s*0|保留|剩餘|留存|有|存在|非空)",
        re.IGNORECASE,
    )

    def _is_unrestricted_topk_guard_branch(blk: Dict[str, Any], br_idx: int) -> bool:
        if br_idx != 0:
            return False
        hdr_text = str(blk["branches"][0]["header"])
        if (
            _has_survival_neg(hdr_text)
            or action_neg_rx.search(hdr_text)
            or sequential_rx.search(hdr_text)
            or restrictive_filter_rx.search(hdr_text)
        ):
            return False
        cond_body = re.sub(
            rf"^\s*(?:opt|alt){id_r}\s*", "", hdr_text, flags=re.IGNORECASE
        ).strip()
        if not cond_body:
            return False
        if not topk_guard_noun_rx.search(cond_body) or not topk_guard_exist_rx.search(
            cond_body
        ):
            return False
        rem = topk_guard_cmp_rx.sub(" ", cond_body)
        rem = topk_guard_en_tok_rx.sub(" ", rem)
        rem = topk_guard_zh_tok_rx.sub(" ", rem)
        rem = re.sub(r"[\s,，()（）:：`\"']+", "", rem)
        return rem == ""

    seq_decl_only_rx = re.compile(
        rf"^\s*(?:participant|actor|autonumber|title|accTitle|accDescr|activate|deactivate|link|links|properties|details|create|destroy){id_r}",
        re.IGNORECASE,
    )

    seq_part_decl_rx = re.compile(
        rf'^\s*(?:create\s+)?(?:participant|actor){id_r}\s+("[^"]+"|[A-Za-z0-9_.-]+)(?:\s+as\s+(.+?))?\s*$',
        re.IGNORECASE,
    )
    logger_role_rx = re.compile(
        rf"(?:{id_l}(?:trajectory\s*(?:logger|store)|logger|log|telemetry|audit(?:\s*log)?|log\s*sink){id_r}|軌跡(?:紀錄器|記錄器|儲存庫)?|日誌)",
        re.IGNORECASE,
    )
    sys2_role_rx = re.compile(
        rf"(?:{id_l}(?:policy\s*generator|final\s*executor|system\s*(?:2|two)|sys[-_ ]?2|llm(?:\s*gateway)?){id_r}|策略生成器|最終執行器|慢思考)",
        re.IGNORECASE,
    )
    ctx_role_rx = re.compile(
        rf"(?:{id_l}(?:context\s*assembler|state\s*builder){id_r}|上下文組裝器|狀態建構器)",
        re.IGNORECASE,
    )
    engine_role_rx = re.compile(
        rf"(?:{id_l}(?:decision\s*engine|tree\s*manager|search\s*tree|orchestrator){id_r}|決策引擎|樹管理器|搜尋樹)",
        re.IGNORECASE,
    )
    abs_sys1_escaped = re.escape(_default_abstract_term())
    sys1_role_rx = re.compile(
        rf"(?:{id_l}(?:fast[\s/_-]*evaluator|system\s*(?:1|one)|sys[-_ ]?1|kev(?:[-_ ]?client)?|system_one|kev-(?:0\.8b|4b)|laya-multilingual){id_r}|{abs_sys1_escaped}|快思考評估器|快思考)",
        re.IGNORECASE,
    )

    def _classify_role_text(desc: str) -> str:
        if logger_role_rx.search(desc):
            return "logger"
        if sys2_role_rx.search(desc):
            return "sys2"
        if ctx_role_rx.search(desc):
            return "ctx"
        if engine_role_rx.search(desc):
            return "engine"
        if sys1_role_rx.search(desc):
            return "sys1"
        return "other"

    participant_roles: Dict[str, str] = {}
    for _ln_p, st_p in body_stmts:
        m_pd = seq_part_decl_rx.match(st_p)
        if m_pd:
            p_id_val = m_pd.group(1).strip().strip('"').strip()
            p_alias_val = (m_pd.group(2) or "").strip().strip('"').strip()
            # When an explicit `as <role>` alias is declared, determine role strictly from `<role>`
            # so a participant ID like `Sys1` can never mask a non-evaluator role (`Log`, `Tree Manager`, etc.).
            resolved_role = (
                _classify_role_text(p_alias_val)
                if p_alias_val
                else _classify_role_text(p_id_val)
            )
            if (
                p_id_val in participant_roles
                and participant_roles[p_id_val] != resolved_role
            ):
                participant_roles[p_id_val] = "conflict"
            else:
                participant_roles[p_id_val] = resolved_role

    def _participant_role(pid: str) -> str:
        if pid in participant_roles:
            return participant_roles[pid]
        return _classify_role_text(pid)

    seq_msg_endpoints_rx = re.compile(
        r'^\s*("[^"]+"|[A-Za-z0-9_.-]+?)\s*(?:<<-->>|<<->>|-->>|->>|-->|->|--x|-x|--\)|-\))[+-]?\s*("[^"]+"|[A-Za-z0-9_.-]+?)\s*:(.*)$'
    )

    def _seq_msg_endpoints(stmt_text: str) -> Optional[Tuple[str, str, str]]:
        m_ep = seq_msg_endpoints_rx.match(stmt_text)
        if not m_ep:
            return None
        snd = m_ep.group(1).strip().strip('"').strip()
        rcv = m_ep.group(2).strip().strip('"').strip()
        return (snd, rcv, m_ep.group(3))

    def _is_sys1_evaluator_msg(stmt_text: str) -> bool:
        ep = _seq_msg_endpoints(stmt_text)
        if ep is None or ep[0] == ep[1]:
            return False
        roles = (_participant_role(ep[0]), _participant_role(ep[1]))
        if "sys1" not in roles or "logger" in roles:
            return False
        if non_exec_telemetry_rx.search(selected_choice_diag_rx.sub(" ", ep[2])):
            return False
        return True

    def _seq_msg_payload(stmt_text: str) -> Optional[str]:
        if not SEQ_MESSAGE_RE.match(stmt_text):
            return None
        return stmt_text.split(":", 1)[1]

    def _seq_semantic_text(stmt_text: str) -> str:
        msg_pl = _seq_msg_payload(stmt_text)
        if msg_pl is not None:
            return msg_pl
        if seq_decl_only_rx.match(stmt_text):
            return ""
        if re.match(rf"^\s*Note{id_r}", stmt_text, re.IGNORECASE):
            return stmt_text.split(":", 1)[1] if ":" in stmt_text else ""
        return stmt_text

    def _clean_diag_sem(text_val: str) -> str:
        return selected_choice_diag_rx.sub(" ", text_val)

    int_tok = rf"(?<![0-9.])(\d+|{id_l}one{id_r}|一)(?![A-Za-z0-9_%])(?!\.\d)"
    digits_tok = r"(?<![0-9.])(\d+)(?![A-Za-z0-9_%])(?!\.\d)"
    k_bind_rx = re.compile(
        rf"(?:{id_l}(?:top[-_ ]?)?k\s*(?:=|==|:|為)\s*{digits_tok}|top[-_ ]?k\s*[\(\[（]\s*{digits_tok}\s*[\)\]）])",
        re.IGNORECASE,
    )
    m_bind_rx = re.compile(
        rf"(?:{id_l}m\s*(?:=|==|:|為)\s*{digits_tok}|(?:generate[ds]?|expand(?:ed|s)?|produce[ds]?|產出|生成)\s*{digits_tok}\s*(?:個\s*)?(?:candidate|action|候選))",
        re.IGNORECASE,
    )
    fixed_top_n_rx = re.compile(rf"{id_l}top[-_ ]?{digits_tok}", re.IGNORECASE)
    fixed_retain_n_rx = re.compile(
        rf"(?:{id_l}(?:retain(?:ed|s|ing)?|keep(?:s|ing)?|kept|select(?:ed|s|ing)?|prun(?:e|ed|ing)\s+to){id_r}|保留|留存|選取)\s*(?:only\s+|at\s+most\s+|up\s+to\s+|first\s+|top[-_ ]?|僅\s*|只\s*|最多\s*|前\s*)?{int_tok}",
        re.IGNORECASE,
    )
    fixed_only_n_cand_rx = re.compile(
        rf"(?:{id_l}only{id_r}|僅|只)\s*{int_tok}\s*(?:個|名|筆|條)?\s*(?:{id_l}(?:candidates?|actions?|child(?:ren)?|nodes?|branch(?:es)?){id_r}|候選|子節點|節點)",
        re.IGNORECASE,
    )
    lt_topk_rx = re.compile(
        rf"(?:(?:{id_l}(?:retain(?:ed|s|ing)?(?:_count)?|keep(?:s|ing)?|kept|select(?:ed|s|ing)?|prun(?:e|ed|ing)\s+to){id_r}|保留(?:數|數量)?|留存(?:數|數量)?|選取(?:數|數量)?)\s*(?:{id_l}(?:less|fewer)\s+than{id_r}|<|少於|小於|不足)\s*(?:top[-_ ]?k|{id_l}k{id_r}|min\s*\(\s*m\s*,\s*k\s*\)|K\s*個))",
        re.IGNORECASE,
    )

    bad_non_pos_int_retention_rx = re.compile(
        rf"(?:{id_l}top(?:[-_ ]+-\s*\d+(?:\.\d+)?|[-_ ]*\d+\.\d+)"
        rf"|(?:{id_l}(?:retain(?:ed|s|ing)?|keep(?:s|ing)?|kept|select(?:ed|s|ing)?|prun(?:e|ed|ing)\s+to){id_r}|保留|留存|選取)\s*(?:only\s+|at\s+most\s+|up\s+to\s+|first\s+|top[-_ ]+|僅\s*|只\s*|最多\s*|前\s*)?(?:-\s*\d+(?:\.\d+)?|\d+\.\d+)"
        rf"|(?:{id_l}only{id_r}|僅|只)\s*(?:-\s*\d+(?:\.\d+)?|\d+\.\d+)\s*(?:個|名|筆|條)?\s*(?:{id_l}(?:candidates?|actions?|child(?:ren)?|nodes?|branch(?:es)?){id_r}|候選|子節點|節點)"
        rf"|{id_l}(?:(?:top[-_ ]?)?k|m)\s*(?:=|==|:|為)\s*(?:-\s*\d+(?:\.\d+)?|\d+\.\d+))",
        re.IGNORECASE,
    )

    def _parse_count_tok(raw_tok: str) -> int:
        low_tok = raw_tok.strip().lower()
        if low_tok in ("one", "一"):
            return 1
        return int(low_tok)

    def _has_invalid_retention_count() -> bool:
        k_vals: Set[int] = set()
        m_vals: Set[int] = set()
        cleaned_sems: List[str] = []
        for _ln_r, s_r in body_stmts:
            raw_sem = _seq_semantic_text(s_r)
            if not raw_sem:
                continue
            if selected_choice_only_retention_rx.search(raw_sem):
                return True
            c_sem = _clean_diag_sem(raw_sem)
            if lt_topk_rx.search(c_sem) or bad_non_pos_int_retention_rx.search(c_sem):
                return True
            cleaned_sems.append(c_sem)
            for mk in k_bind_rx.finditer(c_sem):
                kv = int(mk.group(1) or mk.group(2))
                k_vals.add(kv)
            for mm in m_bind_rx.finditer(c_sem):
                mv = int(mm.group(1) or mm.group(2))
                m_vals.add(mv)
        if any(kv <= 0 for kv in k_vals) or any(mv <= 0 for mv in m_vals):
            return True
        if len(k_vals) > 1 or len(m_vals) > 1:
            return True
        diag_k = next(iter(k_vals)) if len(k_vals) == 1 else None
        diag_m = next(iter(m_vals)) if len(m_vals) == 1 else None

        for c_sem in cleaned_sems:
            found_counts: List[int] = []
            for m1 in fixed_top_n_rx.finditer(c_sem):
                found_counts.append(_parse_count_tok(m1.group(1)))
            for m2 in fixed_retain_n_rx.finditer(c_sem):
                found_counts.append(_parse_count_tok(m2.group(1)))
            for m3 in fixed_only_n_cand_rx.finditer(c_sem):
                found_counts.append(_parse_count_tok(m3.group(1)))
            for r_num in found_counts:
                if r_num <= 0:
                    return True
                if diag_k is not None and diag_m is not None:
                    if r_num != min(diag_m, diag_k):
                        return True
                elif diag_k is not None:
                    if r_num != diag_k:
                        return True
                else:
                    return True
        return False

    if _has_invalid_retention_count():
        return False

    # Disallow node-subset restrictions (after stripping diagnostic selected_choice), candidate discarding,
    # or negated/serialized/restricted Choice, Top-K, Noul, or Score anywhere in the diagram.
    if any(
        node_subset_rx.search(_clean_diag_sem(_seq_semantic_text(s)))
        or discard_candidates_rx.search(_clean_diag_sem(_seq_semantic_text(s)))
        for _ln, s in body_stmts
    ):
        return False
    if any(
        choice_mention_rx.search(_seq_semantic_text(s))
        and (
            action_neg_rx.search(_seq_semantic_text(s))
            or sequential_rx.search(_seq_semantic_text(s))
            or restrictive_filter_rx.search(_clean_diag_sem(_seq_semantic_text(s)))
        )
        for _ln, s in body_stmts
    ):
        return False
    if any(
        topk_rx.search(_seq_semantic_text(s))
        and (
            action_neg_rx.search(_seq_semantic_text(s))
            or node_subset_rx.search(_clean_diag_sem(_seq_semantic_text(s)))
        )
        for _ln, s in body_stmts
    ):
        return False
    if any(
        noul_mention_rx.search(_seq_semantic_text(s))
        and (
            action_neg_rx.search(_seq_semantic_text(s))
            or sequential_rx.search(_seq_semantic_text(s))
            or node_subset_rx.search(_clean_diag_sem(_seq_semantic_text(s)))
        )
        for _ln, s in body_stmts
    ):
        return False
    if any(
        score_rx.search(_seq_semantic_text(s))
        and (
            action_neg_rx.search(_seq_semantic_text(s))
            or sequential_rx.search(_seq_semantic_text(s))
            or node_subset_rx.search(_clean_diag_sem(_seq_semantic_text(s)))
        )
        for _ln, s in body_stmts
    ):
        return False

    # Build true AST block-ancestry tree for sequenceDiagram using monotonic seq_idx.
    next_blk_id = 1
    root_blk: Dict[str, Any] = {
        "id": 0,
        "kind": "root",
        "parent": None,
        "pos_in_parent": 0,
        "start_seq": -1,
        "end_seq": 10**9,
        "branches": [
            {
                "idx": 0,
                "header_seq": -1,
                "header": "root",
                "children": [],
            }
        ],
    }
    blocks_by_id: Dict[int, Dict[str, Any]] = {0: root_blk}
    stack: List[Dict[str, Any]] = [root_blk]
    stmt_coords: List[Tuple[int, str, Tuple[Tuple[int, int], ...], int]] = []

    def _current_branch_path() -> Tuple[Tuple[int, int], ...]:
        return tuple((int(b["id"]), int(b["branches"][-1]["idx"])) for b in stack)

    for seq_idx, (_lineno, stmt) in enumerate(body_stmts):
        open_match = SEQ_BLOCK_OPEN_RE.match(stmt)
        if open_match:
            kind = open_match.group(0).strip().lower()
            parent_blk = stack[-1]
            parent_br = parent_blk["branches"][-1]
            pos = len(parent_br["children"])
            new_blk: Dict[str, Any] = {
                "id": next_blk_id,
                "kind": kind,
                "parent": (int(parent_blk["id"]), int(parent_br["idx"])),
                "pos_in_parent": pos,
                "start_seq": seq_idx,
                "end_seq": seq_idx,
                "branches": [
                    {
                        "idx": 0,
                        "header_seq": seq_idx,
                        "header": stmt,
                        "children": [],
                    }
                ],
            }
            next_blk_id += 1
            blocks_by_id[int(new_blk["id"])] = new_blk
            parent_br["children"].append({"type": "block", "block": new_blk, "pos": pos})
            stack.append(new_blk)
            continue

        if SEQ_BRANCH_RE.match(stmt) and len(stack) > 1:
            curr_blk = stack[-1]
            new_idx = len(curr_blk["branches"])
            curr_blk["branches"].append(
                {
                    "idx": new_idx,
                    "header_seq": seq_idx,
                    "header": stmt,
                    "children": [],
                }
            )
            continue

        if BLOCK_END_RE.match(stmt):
            if len(stack) > 1:
                closed = stack.pop()
                closed["end_seq"] = seq_idx
            continue

        curr_br = stack[-1]["branches"][-1]
        pos = len(curr_br["children"])
        b_path = _current_branch_path()
        curr_br["children"].append(
            {"type": "stmt", "seq": seq_idx, "text": stmt, "pos": pos, "path": b_path}
        )
        stmt_coords.append((seq_idx, stmt, b_path, pos))

    if len(stack) != 1:
        return False

    def _block_parent_coords(blk: Dict[str, Any]) -> Tuple[Tuple[Tuple[int, int], ...], int]:
        # Trace upward from blk["parent"] to root.
        chain: List[Tuple[int, int]] = []
        ptr: Optional[Tuple[int, int]] = blk["parent"]
        while ptr is not None:
            chain.append(ptr)
            p_blk = blocks_by_id[ptr[0]]
            ptr = p_blk["parent"]
        chain.reverse()
        return tuple(chain), int(blk["pos_in_parent"])

    def _collect_subtree_stmts(blk: Dict[str, Any]) -> List[Tuple[int, str]]:
        acc: List[Tuple[int, str]] = []
        for br in blk["branches"]:
            acc.append((int(br["header_seq"]), str(br["header"])))
            for ch in br["children"]:
                if ch["type"] == "stmt":
                    acc.append((int(ch["seq"]), str(ch["text"])))
                else:
                    acc.extend(_collect_subtree_stmts(ch["block"]))
        return acc

    def _strictly_precedes_on_same_path(
        path_a: Tuple[Tuple[int, int], ...],
        pos_a: int,
        path_b: Tuple[Tuple[int, int], ...],
        pos_b: int,
    ) -> bool:
        if len(path_a) > len(path_b):
            return False
        if path_b[: len(path_a)] != path_a:
            return False
        if len(path_a) == len(path_b):
            return pos_a < pos_b
        next_blk_id = path_b[len(path_a)][0]
        next_blk_pos = int(blocks_by_id[next_blk_id]["pos_in_parent"])
        return pos_a < next_blk_pos

    def _is_clean_structural_wrapper(blk: Dict[str, Any], br_idx: int) -> bool:
        if blk["kind"] not in ("rect", "box", "critical", "loop"):
            return False
        if blk["kind"] == "critical" and len(blk["branches"]) > 1:
            return False
        hdr = str(blk["branches"][br_idx]["header"])
        if (
            action_neg_rx.search(hdr)
            or sequential_rx.search(hdr)
            or _has_survival_neg(hdr)
            or restrictive_filter_rx.search(hdr)
            or zero_iter_rx.search(hdr)
            or re.search(r"[<>!=]", hdr)
        ):
            return False
        return True

    def _subtree_has_executable_break(node_blk: Dict[str, Any]) -> bool:
        k_kind = str(node_blk["kind"])
        if k_kind == "break":
            return True
        if k_kind == "loop" and node_blk["branches"]:
            if zero_iter_rx.search(str(node_blk["branches"][0]["header"])):
                return False
        for br_item in node_blk["branches"]:
            for ch_item in br_item["children"]:
                if ch_item["type"] == "block" and _subtree_has_executable_break(
                    ch_item["block"]
                ):
                    return True
        return False

    def _possible_break_states_4state(
        node_blk: Dict[str, Any],
        inh_mask: Tuple[bool, bool, bool, bool],
    ) -> Tuple[bool, bool, bool, bool]:
        vec_none: Tuple[bool, bool, bool, bool] = (False, False, False, False)
        if inh_mask == vec_none or not _subtree_has_executable_break(node_blk):
            return vec_none
        k_kind = str(node_blk["kind"])
        if k_kind == "break":
            raw_b_hdr = str(node_blk["branches"][0]["header"])
            norm_b_hdr = re.sub(
                rf"^\s*break{id_r}", "opt", raw_b_hdr, flags=re.IGNORECASE
            )
            b_vec = _eval_post_noul_header_4state(norm_b_hdr, allow_bare_else=False)
            if b_vec is None:
                return inh_mask
            return _vec_and(inh_mask, b_vec)
        if k_kind in ("opt", "alt"):
            acc_b = vec_none
            for br_i, br_obj in enumerate(node_blk["branches"]):
                br_v = _eval_post_noul_branch_4state(node_blk, br_i)
                br_mask = inh_mask if br_v is None else _vec_and(inh_mask, br_v)
                for ch_item in br_obj["children"]:
                    if ch_item["type"] == "block":
                        acc_b = _vec_or(
                            acc_b,
                            _possible_break_states_4state(ch_item["block"], br_mask),
                        )
            return acc_b
        acc_other = vec_none
        for br_obj in node_blk["branches"]:
            for ch_item in br_obj["children"]:
                if ch_item["type"] == "block":
                    acc_other = _vec_or(
                        acc_other,
                        _possible_break_states_4state(ch_item["block"], inh_mask),
                    )
        return acc_other

    def _path_has_preceding_executable_break(
        parent_path: Tuple[Tuple[int, int], ...],
        child_pos: int,
    ) -> bool:
        if not parent_path:
            return False
        p_id, p_br_idx = parent_path[-1]
        p_children = blocks_by_id[p_id]["branches"][p_br_idx]["children"]
        for ch_item in p_children[:child_pos]:
            if ch_item["type"] == "block" and _subtree_has_executable_break(
                ch_item["block"]
            ):
                return True
        if p_id == 0:
            return False
        anc_blk = blocks_by_id[p_id]
        return _path_has_preceding_executable_break(
            parent_path[:-1], int(anc_blk["pos_in_parent"])
        )

    def _subpath_has_preceding_executable_break(
        base_path: Tuple[Tuple[int, int], ...],
        full_path: Tuple[Tuple[int, int], ...],
        leaf_pos: int,
    ) -> bool:
        curr_path = full_path
        curr_pos = leaf_pos
        while len(curr_path) >= len(base_path) and curr_path:
            p_id, p_br_idx = curr_path[-1]
            p_children = blocks_by_id[p_id]["branches"][p_br_idx]["children"]
            for ch_item in p_children[:curr_pos]:
                if (
                    ch_item["type"] == "block"
                    and _possible_break_states_4state(ch_item["block"], vec_surv)[0]
                ):
                    return True
            if len(curr_path) == len(base_path):
                break
            anc_blk = blocks_by_id[p_id]
            curr_path = curr_path[:-1]
            curr_pos = int(anc_blk["pos_in_parent"])
        return False

    def _is_valid_pre_choice_path(path: Tuple[Tuple[int, int], ...]) -> bool:
        for blk_id, br_idx in path:
            if blk_id == 0:
                continue
            if not _is_clean_structural_wrapper(blocks_by_id[blk_id], br_idx):
                return False
        return True

    def _is_valid_choice_to_noul_segment(
        segment: Tuple[Tuple[int, int], ...],
    ) -> bool:
        for blk_id, br_idx in segment:
            if blk_id == 0:
                continue
            anc_blk = blocks_by_id[blk_id]
            if anc_blk["kind"] in ("rect", "box", "critical", "loop"):
                if not _is_clean_structural_wrapper(anc_blk, br_idx):
                    return False
            elif anc_blk["kind"] in ("opt", "alt"):
                if not _is_unrestricted_topk_guard_branch(anc_blk, br_idx):
                    return False
            else:
                return False
        return True

    # 1. Identify positive System 1 Fast Evaluator Choice message call(s) (never participant names, Notes, self-messages, or Logger calls).
    choice_candidates = []
    for sq, s, b_path, pos in stmt_coords:
        pl = _seq_msg_payload(s)
        if (
            pl is not None
            and _is_sys1_evaluator_msg(s)
            and choice_prim_rx.search(pl)
            and not action_neg_rx.search(pl)
            and not sequential_rx.search(pl)
            and not restrictive_filter_rx.search(_clean_diag_sem(pl))
            and not stale_data_rx.search(pl)
            and _is_valid_pre_choice_path(b_path)
            and not _path_has_preceding_executable_break(b_path, pos)
        ):
            choice_candidates.append((sq, s, b_path, pos))

    if not choice_candidates:
        return False

    viability_rx = re.compile(
        rf"(?:{id_l}(?:viability|path_viability|viability_probability|q_viability){id_r}(?!\s*(?:fail\s+)?threshold{id_r})"
        r"|合規(?:可行(?:性)?)?(?:機率)?(?!\s*(?:可行|機率|門檻|閾值|上限|下限|設定))"
        r"|可行性(?:機率)?(?!\s*(?:機率|門檻|閾值|上限|下限|設定)))",
        re.IGNORECASE,
    )
    goal_rx = re.compile(
        rf"(?:{id_l}(?:goal_completion|goal_probability|q_goal|goal){id_r}(?!\s*(?:reached\s+)?threshold{id_r})"
        r"|(?:目標達成|達標)(?:機率)?(?!\s*(?:機率|門檻|閾值|上限|下限|設定)))",
        re.IGNORECASE,
    )
    prop_neg_prefix_rx = re.compile(
        rf"(?:{id_l}(?:no|not|without|skip(?:ped|ping)?|omit(?:ted|ting)?|exclud(?:e|ed|ing)?|missing){id_r}|無|不含|不包含|不檢查|不評估|不回傳|跳過|略過|省略|排除)\s*[^,，;；&/\n]{{0,12}}$",
        re.IGNORECASE,
    )
    prop_neg_suffix_rx = re.compile(
        rf"^\s*(?:(?:is|are|was|were|be)\s+)?{id_l}(?:not|never|omitted|skipped|excluded|ignored|disabled){id_r}"
        r"|^\s*(?:被跳過|被省略|被排除|未評估|未檢查|不評估|不檢查|不執行|不回傳|省略|排除|略過|跳過)",
        re.IGNORECASE,
    )

    def _prop_status(text_seg: str, prop_rx: re.Pattern) -> Tuple[bool, bool]:
        """Return (has_positive_occurrence, has_negated_occurrence) of prop_rx in text_seg."""
        payload = text_seg.split(":", 1)[1] if SEQ_MESSAGE_RE.match(text_seg) else text_seg
        has_pos = False
        has_neg = False
        for m in prop_rx.finditer(payload):
            before = payload[: m.start()]
            after = payload[m.end() :]
            if prop_neg_prefix_rx.search(before) or prop_neg_suffix_rx.search(after):
                has_neg = True
            else:
                has_pos = True
        return has_pos, has_neg

    def _eval_noul_subtree(
        node_blk: Dict[str, Any],
        inh_noul_hdr: bool = False,
    ) -> Tuple[bool, bool, bool, bool]:
        """Return (has_ext_msg, has_viability, has_goal, has_noul) on EVERY executable path."""
        kind = str(node_blk["kind"])
        branches = node_blk["branches"]
        if not branches or kind not in ("par", "alt", "critical", "loop", "rect", "box"):
            return (False, False, False, False)
        if kind == "alt" and len(branches) < 2:
            return (False, False, False, False)

        branch_results: List[Tuple[bool, bool, bool, bool]] = []
        for br in branches:
            hdr = str(br["header"])
            if (
                action_neg_rx.search(hdr)
                or sequential_rx.search(hdr)
                or zero_iter_rx.search(hdr)
                or _has_survival_neg(hdr)
                or node_subset_rx.search(hdr)
                or stale_data_rx.search(hdr)
                or (kind != "alt" and mode_filter_rx.search(hdr))
                or (
                    kind in ("loop", "rect", "box", "critical")
                    and re.search(r"[<>!=]", hdr)
                )
            ):
                return (False, False, False, False)
            _hdr_v_pos, hdr_v_neg = _prop_status(hdr, viability_rx)
            _hdr_g_pos, hdr_g_neg = _prop_status(hdr, goal_rx)
            if hdr_v_neg or hdr_g_neg:
                return (False, False, False, False)
            br_noul_ctx = inh_noul_hdr or bool(noul_prim_rx.search(hdr))
            b_m = False
            b_v = False
            b_g = False
            b_noul = False
            for ch in br["children"]:
                if ch["type"] == "stmt":
                    st = str(ch["text"])
                    st_sem = _seq_semantic_text(st)
                    st_clean = _clean_diag_sem(st_sem)
                    ep = _seq_msg_endpoints(st)
                    is_msg = ep is not None
                    is_sys1_msg = _is_sys1_evaluator_msg(st)
                    if (
                        action_neg_rx.search(st_sem)
                        or sequential_rx.search(st_sem)
                        or node_subset_rx.search(st_clean)
                        or stale_data_rx.search(st_sem)
                        or (is_msg and mode_filter_rx.search(st_clean))
                    ):
                        return (False, False, False, False)
                    st_v_pos, st_v_neg = _prop_status(st, viability_rx)
                    st_g_pos, st_g_neg = _prop_status(st, goal_rx)
                    if st_v_neg or st_g_neg:
                        return (False, False, False, False)
                    if is_sys1_msg and ep is not None:
                        b_m = True
                        if br_noul_ctx or bool(noul_prim_rx.search(ep[2])):
                            b_noul = True
                        if st_v_pos:
                            b_v = True
                        if st_g_pos:
                            b_g = True
                else:
                    child_blk = ch["block"]
                    if not (
                        b_m and b_v and b_g and b_noul
                    ) and _subtree_has_executable_break(child_blk):
                        return (False, False, False, False)
                    if child_blk["kind"] in ("break", "opt"):
                        continue
                    c_m, c_v, c_g, c_noul = _eval_noul_subtree(child_blk, br_noul_ctx)
                    b_m = b_m or c_m
                    b_v = b_v or c_v
                    b_g = b_g or c_g
                    b_noul = b_noul or c_noul
            branch_results.append((b_m, b_v, b_g, b_noul))

        if kind == "par":
            return (
                any(r[0] for r in branch_results),
                any(r[1] for r in branch_results),
                any(r[2] for r in branch_results),
                any(r[3] for r in branch_results),
            )
        if kind in ("alt", "critical"):
            return (
                all(r[0] for r in branch_results),
                all(r[1] for r in branch_results),
                all(r[2] for r in branch_results),
                all(r[3] for r in branch_results),
            )
        return branch_results[0]

    # 2. Identify candidate `par` Noul blocks (Noul call & dual propositions unified on executable paths).
    noul_par_candidates: List[
        Tuple[Dict[str, Any], Tuple[Tuple[int, int], ...], int]
    ] = []
    for blk_id, blk in blocks_by_id.items():
        if blk_id == 0 or blk["kind"] != "par":
            continue
        p_path, p_pos = _block_parent_coords(blk)
        if _path_has_preceding_executable_break(p_path, p_pos):
            continue
        sub_stmts = _collect_subtree_stmts(blk)
        if any(
            action_neg_rx.search(_seq_semantic_text(s))
            or sequential_rx.search(_seq_semantic_text(s))
            or node_subset_rx.search(_seq_semantic_text(s))
            or stale_data_rx.search(_seq_semantic_text(s))
            or score_rx.search(_seq_semantic_text(s))
            or _prop_status(s, viability_rx)[1]
            or _prop_status(s, goal_rx)[1]
            for _sq, s in sub_stmts
        ):
            continue
        guar_msg, guar_viability, guar_goal, guar_noul = _eval_noul_subtree(blk, False)
        if guar_noul and guar_msg and guar_viability and guar_goal:
            noul_par_candidates.append((blk, p_path, p_pos))

    if not noul_par_candidates:
        return False

    # 3. Match a sequential execution chain: Choice -> Noul_par -> Survival_branch -> parallel Score.
    valid_score_msg_seqs: Set[int] = set()
    valid_score_ancestors: Set[Tuple[int, int]] = set()
    matched_choice_seqs: Set[int] = set()
    matched_noul_ranges: List[Tuple[int, int]] = []
    matched_chain = False

    def _has_associated_topk_evidence(
        c_seq_val: int,
        c_stmt_val: str,
        c_path_val: Tuple[Tuple[int, int], ...],
        n_path_val: Tuple[Tuple[int, int], ...],
        noul_start_val: int,
    ) -> bool:
        # Never accept Note as Top-K evidence: Top-K must come from the Choice message itself,
        # an intermediate message on c_path before Noul, or a validated Top-K guard block header enclosing Noul.
        c_pl_val = _seq_msg_payload(c_stmt_val)
        if c_pl_val is not None and topk_rx.search(c_pl_val):
            return True
        for anc_id, anc_br in n_path_val[len(c_path_val) :]:
            anc_blk = blocks_by_id[anc_id]
            if anc_blk["kind"] in ("opt", "alt") and _is_unrestricted_topk_guard_branch(
                anc_blk, anc_br
            ):
                anc_hdr = str(anc_blk["branches"][anc_br]["header"])
                if topk_rx.search(anc_hdr):
                    return True
        for m_sq, m_s, m_path, _m_pos in stmt_coords:
            if not (c_seq_val < m_sq < noul_start_val) or m_path != c_path_val:
                continue
            m_pl = _seq_msg_payload(m_s)
            if (
                m_pl is not None
                and not non_exec_telemetry_rx.search(_clean_diag_sem(m_pl))
                and topk_rx.search(m_pl)
                and not action_neg_rx.search(m_pl)
                and not sequential_rx.search(m_pl)
                and not restrictive_filter_rx.search(_clean_diag_sem(m_pl))
            ):
                return True
        return False

    def _has_contradictory_choice_to_noul_stmt(
        c_seq_val: int,
        c_path_val: Tuple[Tuple[int, int], ...],
        n_path_val: Tuple[Tuple[int, int], ...],
        noul_start_val: int,
    ) -> bool:
        for m_sq, m_s, m_path, _m_pos in stmt_coords:
            if not (c_seq_val < m_sq < noul_start_val):
                continue
            if len(m_path) < len(c_path_val) or m_path[: len(c_path_val)] != c_path_val:
                continue
            if len(m_path) <= len(n_path_val) and n_path_val[: len(m_path)] == m_path:
                m_sem = _seq_semantic_text(m_s)
                m_clean = _clean_diag_sem(m_sem)
                if (
                    action_neg_rx.search(m_sem)
                    or sequential_rx.search(m_sem)
                    or restrictive_filter_rx.search(m_clean)
                    or discard_candidates_rx.search(m_clean)
                    or _has_survival_neg(m_sem)
                ):
                    return True
        return False

    def _eval_post_noul_chain_4state(
        noul_block_obj: Dict[str, Any],
        n_parent_branch: Tuple[int, int],
        n_pos_val: int,
        post_chain: Tuple[Tuple[int, int], ...],
    ) -> Optional[Tuple[bool, bool, bool, bool]]:
        if not post_chain:
            return None
        noul_internal_broken = _possible_break_states_4state(noul_block_obj, vec_all)
        cum_vec: Tuple[bool, bool, bool, bool] = _vec_and(
            vec_all, _vec_not(noul_internal_broken)
        )
        saw_opt_or_alt = False
        curr_parent = n_parent_branch
        start_child_idx = n_pos_val + 1
        for anc_id, anc_br in post_chain:
            p_blk = blocks_by_id[anc_id]
            end_child_idx = int(p_blk["pos_in_parent"])
            sib_children = blocks_by_id[curr_parent[0]]["branches"][curr_parent[1]][
                "children"
            ]
            for sib in sib_children[start_child_idx:end_child_idx]:
                if sib["type"] == "block":
                    broken = _possible_break_states_4state(sib["block"], cum_vec)
                    cum_vec = _vec_and(cum_vec, _vec_not(broken))
            k_kind = str(p_blk["kind"])
            if k_kind in ("rect", "box", "critical", "loop"):
                if not _is_clean_structural_wrapper(p_blk, anc_br):
                    return None
            elif k_kind in ("opt", "alt"):
                saw_opt_or_alt = True
                br_vec = _eval_post_noul_branch_4state(p_blk, anc_br)
                if br_vec is None:
                    return None
                cum_vec = _vec_and(cum_vec, br_vec)
            else:
                return None
            curr_parent = (anc_id, anc_br)
            start_child_idx = 0
        if not saw_opt_or_alt:
            return None
        return cum_vec

    for c_seq, c_s, c_path, c_pos in choice_candidates:
        for noul_blk, n_path, n_pos in noul_par_candidates:
            if not _strictly_precedes_on_same_path(c_path, c_pos, n_path, n_pos):
                continue
            if not _is_valid_choice_to_noul_segment(n_path[len(c_path) :]):
                continue
            noul_start_seq = int(noul_blk["start_seq"])
            noul_done_seq = int(noul_blk["end_seq"])
            if _has_contradictory_choice_to_noul_stmt(
                c_seq, c_path, n_path, noul_start_seq
            ):
                continue
            if not _has_associated_topk_evidence(
                c_seq, c_s, c_path, n_path, noul_start_seq
            ):
                continue

            # Find survival-gated opt/alt branches strictly succeeding Noul_par on the SAME execution path.
            for surv_blk_id, surv_blk in blocks_by_id.items():
                if surv_blk_id == 0 or surv_blk["kind"] not in ("opt", "alt"):
                    continue
                s_path, s_pos = _block_parent_coords(surv_blk)
                if not _strictly_precedes_on_same_path(n_path, n_pos, s_path, s_pos):
                    continue
                # No preceding executable break before Noul is allowed; breaks inside/after Noul are modeled in 4-state lattice.
                if _path_has_preceding_executable_break(n_path, n_pos):
                    continue

                for br in surv_blk["branches"]:
                    b_hdr = str(br["header"])
                    surv_br_path = s_path + ((int(surv_blk["id"]), int(br["idx"])),)
                    chain_vec = _eval_post_noul_chain_4state(
                        noul_blk,
                        n_path[-1],
                        n_pos,
                        surv_br_path[len(n_path) :],
                    )
                    if chain_vec != vec_surv:
                        continue

                    # Collect all statements inside this survival branch.
                    br_stmts: List[
                        Tuple[int, str, Tuple[Tuple[int, int], ...], int]
                    ] = [
                        (sq, s, b_p, st_pos)
                        for sq, s, b_p, st_pos in stmt_coords
                        if len(b_p) >= len(surv_br_path)
                        and b_p[: len(surv_br_path)] == surv_br_path
                    ]
                    if any(
                        score_rx.search(_seq_semantic_text(s))
                        and (
                            action_neg_rx.search(_seq_semantic_text(s))
                            or sequential_rx.search(_seq_semantic_text(s))
                            or restrictive_filter_rx.search(_seq_semantic_text(s))
                        )
                        for _sq, s, _bp, _stp in br_stmts
                    ):
                        return False

                    def _node_guarantees_parallel_score(
                        node_blk: Dict[str, Any],
                        inh_par: bool,
                    ) -> bool:
                        k_kind = str(node_blk["kind"])
                        sub_brs = node_blk["branches"]
                        if not sub_brs or k_kind not in (
                            "par",
                            "alt",
                            "critical",
                            "loop",
                            "rect",
                            "box",
                        ):
                            return False
                        if k_kind == "alt" and len(sub_brs) < 2:
                            return False
                        for sb in sub_brs:
                            sh = str(sb["header"])
                            if (
                                _has_survival_neg(sh)
                                or action_neg_rx.search(sh)
                                or sequential_rx.search(sh)
                                or zero_iter_rx.search(sh)
                                or node_subset_rx.search(sh)
                                or (k_kind != "alt" and mode_filter_rx.search(sh))
                                or (
                                    k_kind in ("loop", "rect", "box", "critical")
                                    and re.search(r"[<>!=]", sh)
                                )
                            ):
                                return False
                        if k_kind == "par":
                            if _possible_break_states_4state(node_blk, vec_surv)[0]:
                                return False
                            par_all = _collect_subtree_stmts(node_blk)
                            if any(
                                action_neg_rx.search(_seq_semantic_text(ps))
                                or sequential_rx.search(_seq_semantic_text(ps))
                                or node_subset_rx.search(_seq_semantic_text(ps))
                                for _psq, ps in par_all
                            ):
                                return False
                            return any(
                                _children_guarantee_parallel_score(sb["children"], True)
                                for sb in sub_brs
                            )
                        if k_kind in ("alt", "critical"):
                            return all(
                                _children_guarantee_parallel_score(
                                    sb["children"],
                                    inh_par or bool(parallel_rx.search(str(sb["header"]))),
                                )
                                for sb in sub_brs
                            )
                        h0 = str(sub_brs[0]["header"])
                        return _children_guarantee_parallel_score(
                            sub_brs[0]["children"],
                            inh_par or bool(parallel_rx.search(h0)),
                        )

                    def _children_guarantee_parallel_score(
                        ch_list: Sequence[Dict[str, Any]],
                        inh_par: bool,
                    ) -> bool:
                        guar = False
                        for item in ch_list:
                            if item["type"] == "stmt":
                                sq_i = int(item["seq"])
                                st_i = str(item["text"])
                                pl_i = _seq_msg_payload(st_i)
                                if (
                                    sq_i > noul_done_seq
                                    and pl_i is not None
                                    and _is_sys1_evaluator_msg(st_i)
                                    and score_rx.search(pl_i)
                                ):
                                    if (
                                        action_neg_rx.search(pl_i)
                                        or sequential_rx.search(pl_i)
                                        or restrictive_filter_rx.search(
                                            _clean_diag_sem(pl_i)
                                        )
                                        or stale_data_rx.search(pl_i)
                                    ):
                                        return False
                                    if inh_par or bool(parallel_rx.search(pl_i)):
                                        guar = True
                            else:
                                c_blk = item["block"]
                                if (
                                    not guar
                                    and _possible_break_states_4state(c_blk, vec_surv)[
                                        0
                                    ]
                                ):
                                    return False
                                if _node_guarantees_parallel_score(c_blk, inh_par):
                                    guar = True
                        return guar

                    branch_has_parallel_kw = bool(parallel_rx.search(b_hdr))
                    if not _children_guarantee_parallel_score(
                        br["children"], branch_has_parallel_kw
                    ):
                        continue

                    branch_score_seqs: Set[int] = set()
                    branch_score_ancs: Set[Tuple[int, int]] = set()
                    for sq, s, b_p, st_pos in br_stmts:
                        pl = _seq_msg_payload(s)
                        if sq <= noul_done_seq or pl is None:
                            continue
                        if not score_rx.search(pl):
                            continue
                        if not _is_sys1_evaluator_msg(s):
                            continue
                        if (
                            action_neg_rx.search(pl)
                            or sequential_rx.search(pl)
                            or restrictive_filter_rx.search(_clean_diag_sem(pl))
                            or stale_data_rx.search(pl)
                        ):
                            return False
                        if _subpath_has_preceding_executable_break(
                            surv_br_path, b_p, st_pos
                        ):
                            continue
                        # Check intermediate blocks between surv_br_path and Score statement:
                        # none may be optional (`opt`/`break`), contradict survival, or negate/serialize/restrict Score.
                        in_valid_par = False
                        contradicted_inner = False
                        for anc_blk_id, anc_br_idx in b_p[len(surv_br_path) :]:
                            anc_blk = blocks_by_id[anc_blk_id]
                            if anc_blk["kind"] not in (
                                "par",
                                "alt",
                                "critical",
                                "loop",
                                "rect",
                                "box",
                            ):
                                contradicted_inner = True
                                break
                            inner_hdr = str(anc_blk["branches"][anc_br_idx]["header"])
                            if (
                                _has_survival_neg(inner_hdr)
                                or action_neg_rx.search(inner_hdr)
                                or sequential_rx.search(inner_hdr)
                                or zero_iter_rx.search(inner_hdr)
                                or node_subset_rx.search(inner_hdr)
                                or (
                                    anc_blk["kind"] != "alt"
                                    and mode_filter_rx.search(inner_hdr)
                                )
                            ):
                                contradicted_inner = True
                                break
                            if anc_blk["kind"] == "par":
                                if _possible_break_states_4state(anc_blk, vec_surv)[0]:
                                    contradicted_inner = True
                                    break
                                par_sub = _collect_subtree_stmts(anc_blk)
                                if not any(
                                    action_neg_rx.search(_seq_semantic_text(ps))
                                    or sequential_rx.search(_seq_semantic_text(ps))
                                    or node_subset_rx.search(_seq_semantic_text(ps))
                                    for _psq, ps in par_sub
                                ):
                                    in_valid_par = True
                        if contradicted_inner:
                            continue
                        if (
                            in_valid_par
                            or branch_has_parallel_kw
                            or bool(parallel_rx.search(pl))
                        ):
                            branch_score_seqs.add(sq)
                            branch_score_ancs.update(b_p)

                    if branch_score_seqs:
                        valid_score_msg_seqs.update(branch_score_seqs)
                        valid_score_ancestors.update(branch_score_ancs)
                        matched_choice_seqs.add(c_seq)
                        matched_noul_ranges.append((noul_start_seq, noul_done_seq))
                        matched_chain = True

    if not matched_chain or not valid_score_msg_seqs:
        return False

    # 4. Global ordering & coverage check across ALL statements and block headers:
    # - No Noul / Early Stopping mention may appear at or before the earliest matched Choice,
    # - Every Noul message call must reside inside a matched parallel Noul block,
    # - No Score / Value Scoring mention may appear at or before the earliest matched Noul block completion,
    # - Every Score message call and Score block header must belong to a validated survival-gated parallel Score path.
    earliest_choice_seq = min(matched_choice_seqs)
    earliest_noul_done_seq = min(end_sq for _st_sq, end_sq in matched_noul_ranges)
    for sq, (_ln, s) in enumerate(body_stmts):
        sem = _seq_semantic_text(s)
        if sem:
            if noul_mention_rx.search(sem) and sq <= earliest_choice_seq:
                return False
            if score_rx.search(sem) and sq <= earliest_noul_done_seq:
                return False
        pl = _seq_msg_payload(s)
        if pl is not None:
            if noul_mention_rx.search(pl):
                if (
                    action_neg_rx.search(pl)
                    or sequential_rx.search(pl)
                    or restrictive_filter_rx.search(_clean_diag_sem(pl))
                ):
                    return False
                if not any(st_sq < sq < end_sq for st_sq, end_sq in matched_noul_ranges):
                    return False
            if score_rx.search(pl):
                if (
                    action_neg_rx.search(pl)
                    or sequential_rx.search(pl)
                    or restrictive_filter_rx.search(_clean_diag_sem(pl))
                ):
                    return False
                if sq not in valid_score_msg_seqs:
                    return False

    for blk_id, blk in blocks_by_id.items():
        if blk_id == 0:
            continue
        for br in blk["branches"]:
            b_hdr = str(br["header"])
            if (
                score_rx.search(b_hdr)
                and (int(blk_id), int(br["idx"])) not in valid_score_ancestors
            ):
                return False

    return True


def _validate_mermaid_block(
    rel_path: str,
    block_start: int,
    block_lines: Sequence[Tuple[int, str]],
    findings: List[Finding],
) -> Tuple[Optional[str], List[Tuple[int, str]]]:
    header_idx: Optional[int] = None
    header_line = ""
    header_lineno = block_start

    for idx, (lineno, raw_line) in enumerate(block_lines):
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("%%"):
            continue
        header_idx = idx
        header_line = stripped
        header_lineno = lineno
        break

    if header_idx is None:
        findings.append(
            Finding(
                code="DOC-MERMAID",
                path=rel_path,
                message="empty mermaid diagram block",
                line=block_start,
            )
        )
        return None, []

    parts = header_line.split()
    head_word = parts[0]
    if head_word not in ALLOWED_DIAGRAM_KINDS:
        findings.append(
            Finding(
                code="DOC-MERMAID",
                path=rel_path,
                message=f"disallowed mermaid diagram type: {head_word}",
                line=header_lineno,
            )
        )
        return None, []

    if head_word == "flowchart":
        if len(parts) > 2 or (len(parts) == 2 and parts[1] not in FLOWCHART_DIRECTIONS):
            findings.append(
                Finding(
                    code="DOC-MERMAID",
                    path=rel_path,
                    message=f"invalid flowchart direction in header: {header_line}",
                    line=header_lineno,
                )
            )
    elif len(parts) != 1:
        findings.append(
            Finding(
                code="DOC-MERMAID",
                path=rel_path,
                message=f"unexpected header arguments for {head_word}: {header_line}",
                line=header_lineno,
            )
        )

    body_stmts: List[Tuple[int, str]] = []
    for lineno, raw_line in block_lines[header_idx + 1 :]:
        without_comment = _strip_mermaid_inline_comment(raw_line).strip()
        if not without_comment:
            continue
        if head_word == "sequenceDiagram" and _has_balanced_double_quotes(without_comment):
            seq_subs, saw_seq_semi = _split_top_level_mermaid_semicolons(without_comment)
            non_empty_seq = [s.strip() for s in seq_subs if s.strip()]
            if saw_seq_semi and not non_empty_seq:
                findings.append(
                    Finding(
                        code="DOC-MERMAID",
                        path=rel_path,
                        message="empty semicolon statement in sequenceDiagram",
                        line=lineno,
                    )
                )
                continue
            for seq_sub in non_empty_seq:
                body_stmts.append((lineno, seq_sub))
        else:
            body_stmts.append((lineno, without_comment))

    if not body_stmts:
        findings.append(
            Finding(
                code="DOC-MERMAID",
                path=rel_path,
                message=f"mermaid {head_word} diagram has empty body",
                line=header_lineno,
            )
        )
        return head_word, body_stmts

    block_stack: List[int] = []
    brace_stack: List[int] = []
    state_note_start: Optional[int] = None

    for lineno, stmt in body_stmts:
        if not _has_balanced_double_quotes(stmt):
            findings.append(
                Finding(
                    code="DOC-MERMAID",
                    path=rel_path,
                    message="unclosed double quote in mermaid statement",
                    line=lineno,
                )
            )
        masked = _mask_quoted_strings(stmt)

        if head_word == "flowchart":
            sub_stmts, saw_semi = _split_top_level_mermaid_semicolons(stmt)
            non_empty_subs = [s.strip() for s in sub_stmts if s.strip()]
            if saw_semi and not non_empty_subs:
                findings.append(
                    Finding(
                        code="DOC-MERMAID",
                        path=rel_path,
                        message="empty semicolon statement in flowchart",
                        line=lineno,
                    )
                )
                continue
            for sub_s in non_empty_subs:
                sub_match = SUBGRAPH_LINE_RE.match(sub_s)
                if sub_match:
                    block_stack.append(lineno)
                    rest = (sub_match.group(1) or "").strip()
                    if rest:
                        id_label_match = SUBGRAPH_ID_LABEL_RE.match(rest)
                        if id_label_match:
                            _check_label_text(
                                rel_path, lineno, id_label_match.group(2), findings
                            )
                        else:
                            _check_label_text(rel_path, lineno, rest, findings)
                    continue
                if BLOCK_END_RE.match(sub_s):
                    if not block_stack:
                        findings.append(
                            Finding(
                                code="DOC-MERMAID",
                                path=rel_path,
                                message="unexpected 'end' without matching 'subgraph' in flowchart",
                                line=lineno,
                            )
                        )
                    else:
                        block_stack.pop()
                    continue
                _validate_flowchart_substmt(rel_path, lineno, sub_s, findings)

        elif head_word == "sequenceDiagram":
            if SEQ_BLOCK_OPEN_RE.match(stmt):
                block_stack.append(lineno)
            elif BLOCK_END_RE.match(stmt):
                if not block_stack:
                    findings.append(
                        Finding(
                            code="DOC-MERMAID",
                            path=rel_path,
                            message="unexpected 'end' without matching block in sequenceDiagram",
                            line=lineno,
                        )
                    )
                else:
                    block_stack.pop()
            elif not SEQ_CONTROL_OR_DECL_RE.match(stmt):
                before_colon = masked.split(":", 1)[0]
                if SEQ_BAD_ARROW_RE.search(before_colon) or not SEQ_MESSAGE_RE.match(stmt):
                    findings.append(
                        Finding(
                            code="DOC-MERMAID",
                            path=rel_path,
                            message="invalid arrow or message syntax in sequenceDiagram",
                            line=lineno,
                        )
                    )
            else:
                part_match = SEQ_PARTICIPANT_AS_RE.match(stmt)
                if part_match:
                    _check_label_text(rel_path, lineno, part_match.group(1), findings)
                    if part_match.group(2):
                        _check_label_text(rel_path, lineno, part_match.group(2), findings)

        elif head_word == "stateDiagram-v2":
            if state_note_start is not None:
                if re.match(r"^\s*end\s+note\b", stmt, re.IGNORECASE):
                    state_note_start = None
                continue
            if re.match(r"^\s*note\b", stmt, re.IGNORECASE) and ":" not in masked:
                state_note_start = lineno
                continue

            sub_state_stmts, saw_state_semi = _split_top_level_mermaid_semicolons(stmt)
            non_empty_state_subs = [s.strip() for s in sub_state_stmts if s.strip()]
            if saw_state_semi and not non_empty_state_subs:
                findings.append(
                    Finding(
                        code="DOC-MERMAID",
                        path=rel_path,
                        message="empty semicolon statement in stateDiagram-v2",
                        line=lineno,
                    )
                )
                continue
            for sub_st in non_empty_state_subs:
                sub_st_masked = _mask_quoted_strings(sub_st)
                before_colon = sub_st_masked.split(":", 1)[0]
                has_bad_arrow = bool(STATE_BAD_ARROW_RE.search(before_colon))
                is_non_transition = bool(STATE_NON_TRANSITION_RE.match(sub_st)) or (
                    sub_st_masked.strip() in {"{", "}", "--", "||"}
                )
                incomplete_state_arrow = False
                if not is_non_transition:
                    if "-->" not in before_colon:
                        incomplete_state_arrow = True
                    else:
                        state_parts = before_colon.split("-->")
                        if any(
                            not sp.strip()
                            or re.search(r"[-<>]", sp.strip().replace("[*]", "STAR"))
                            is not None
                            for sp in state_parts
                        ):
                            incomplete_state_arrow = True
                if has_bad_arrow or incomplete_state_arrow:
                    findings.append(
                        Finding(
                            code="DOC-MERMAID",
                            path=rel_path,
                            message="invalid arrow syntax in stateDiagram-v2",
                            line=lineno,
                        )
                    )
                as_match = STATE_AS_LABEL_RE.match(sub_st)
                if as_match:
                    _check_label_text(
                        rel_path,
                        lineno,
                        as_match.group(1),
                        findings,
                        reject_whitespace=True,
                    )
            for ch in masked:
                if ch == "{":
                    brace_stack.append(lineno)
                elif ch == "}":
                    if not brace_stack:
                        findings.append(
                            Finding(
                                code="DOC-MERMAID",
                                path=rel_path,
                                message="unexpected '}' without matching '{' in stateDiagram-v2",
                                line=lineno,
                            )
                        )
                    else:
                        brace_stack.pop()

        elif head_word == "erDiagram":
            if not brace_stack:
                if ER_ATTR_BLOCK_OPEN_RE.match(stmt):
                    brace_stack.append(lineno)
                elif ER_ATTR_BLOCK_CLOSE_RE.match(stmt):
                    findings.append(
                        Finding(
                            code="DOC-MERMAID",
                            path=rel_path,
                            message="unexpected '}' without matching '{' in erDiagram",
                            line=lineno,
                        )
                    )
                elif not (
                    ER_VALID_REL_RE.match(stmt) or ER_ENTITY_ONLY_RE.match(stmt)
                ):
                    findings.append(
                        Finding(
                            code="DOC-MERMAID",
                            path=rel_path,
                            message="invalid relationship or arrow syntax in erDiagram",
                            line=lineno,
                        )
                    )
            else:
                if ER_ATTR_BLOCK_CLOSE_RE.match(stmt):
                    brace_stack.pop()
                elif not ER_ATTR_LINE_RE.match(stmt):
                    findings.append(
                        Finding(
                            code="DOC-MERMAID",
                            path=rel_path,
                            message="invalid entity attribute syntax in erDiagram",
                            line=lineno,
                        )
                    )

    if block_stack:
        findings.append(
            Finding(
                code="DOC-MERMAID",
                path=rel_path,
                message=f"unclosed {head_word} block starting at line {block_stack[-1]}",
                line=block_stack[-1],
            )
        )
    if brace_stack:
        findings.append(
            Finding(
                code="DOC-MERMAID",
                path=rel_path,
                message=f"unclosed '{{' block in {head_word} starting at line {brace_stack[-1]}",
                line=brace_stack[-1],
            )
        )
    if state_note_start is not None:
        findings.append(
            Finding(
                code="DOC-MERMAID",
                path=rel_path,
                message=f"unclosed 'note' block in stateDiagram-v2 starting at line {state_note_start}",
                line=state_note_start,
            )
        )

    return head_word, body_stmts


def _check_mermaid(
    md_docs: Sequence[Tuple[str, str]],
    has_arch_doc: bool,
    findings: List[Finding],
) -> None:
    arch_rel = "docs/architecture.md"
    arch_diagram_count = 0
    arch_diagram_kinds: Set[str] = set()
    arch_seq_bodies: List[List[Tuple[int, str]]] = []

    for rel_path, text in md_docs:
        blocks = _extract_mermaid_blocks(rel_path, text, findings)
        for block_start, block_lines in blocks:
            kind, body_stmts = _validate_mermaid_block(
                rel_path, block_start, block_lines, findings
            )
            if rel_path == arch_rel:
                arch_diagram_count += 1
                if kind is not None:
                    arch_diagram_kinds.add(kind)
                    if kind == "sequenceDiagram" and body_stmts:
                        arch_seq_bodies.append(list(body_stmts))

    if has_arch_doc:
        if arch_diagram_count < 3:
            findings.append(
                Finding(
                    code="DOC-MERMAID",
                    path=arch_rel,
                    message=f"architecture.md must contain at least 3 Mermaid diagrams, found {arch_diagram_count}",
                )
            )
        missing_kinds = [
            kind for kind in REQUIRED_ARCH_DIAGRAM_KINDS if kind not in arch_diagram_kinds
        ]
        if missing_kinds:
            findings.append(
                Finding(
                    code="DOC-MERMAID",
                    path=arch_rel,
                    message=f"architecture.md missing required Mermaid diagram kinds: {', '.join(missing_kinds)}",
                )
            )
        if "sequenceDiagram" in arch_diagram_kinds and not any(
            _validate_arch_single_round_sequence(stmts) for stmts in arch_seq_bodies
        ):
            findings.append(
                Finding(
                    code="DOC-MERMAID",
                    path=arch_rel,
                    message=(
                        "architecture.md sequenceDiagram must include Choice(Top-K) -> "
                        "parallel Noul (viability & goal) -> conditional Score on surviving nodes"
                    ),
                )
            )


def check(root: Path) -> List[Finding]:
    """Validate terms config, required docs, ADRs, synonyms, scope, links, and Mermaid diagrams."""
    findings: List[Finding] = []
    terms_data = _validate_terms_config(root, findings)
    prefetched_docs = _check_required_docs(root, findings)
    adr_texts, by_number = _check_adrs(root, findings)

    _check_glossary(
        prefetched_docs.get("docs/glossary.md"),
        terms_data,
        findings,
    )
    _check_arch_and_key_adr_content(
        prefetched_docs.get("docs/architecture.md"),
        adr_texts,
        by_number,
        findings,
    )

    md_docs = _collect_markdown_docs(root, prefetched_docs, findings)
    _check_forbidden_synonyms(md_docs, terms_data, findings)
    _check_abstract_term_scope(root, terms_data, findings)
    _check_markdown_links(root, md_docs, findings)
    _check_mermaid(
        md_docs,
        has_arch_doc="docs/architecture.md" in prefetched_docs,
        findings=findings,
    )

    return findings
