from __future__ import annotations

# Checker for JSON Schema contracts, positive/negative fixtures, and manifest integrity.

import json
import math
import os
import re
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Sequence, Set, Tuple

from archcheck import jsonschema_lite
from archcheck.common import Finding, load_json
from archcheck.jsonschema_lite import ValidationError

REQUIRED_SCHEMAS: Tuple[str, ...] = (
    "system1-request",
    "system1-response",
    "search-tree",
    "trajectory",
    "engine-config",
)

EXPECTED_PRIMITIVES: Set[str] = {"choice", "noul", "score"}
EXPECTED_MODELS: Set[str] = {"kev-0.8b", "kev-4b", "laya-multilingual"}

MIN_VALID_PER_SCHEMA = 2
MIN_INVALID_PER_SCHEMA = 3

_FORBIDDEN_CONCEPT_NAME = "".join(("Jev", " AI"))


def _is_finite_number(value: Any) -> bool:
    if isinstance(value, bool):
        return False
    if isinstance(value, int):
        return True
    if isinstance(value, float):
        return math.isfinite(value)
    return False


def _compile_boundary_patterns(
    root: Path,
) -> Tuple[List[re.Pattern], List[Finding]]:
    config_path = root / "config" / "public_boundary.json"
    data, findings = load_json(config_path, "SCH-BOUNDARY", root=root)
    if findings:
        return [], findings
    if not isinstance(data, dict):
        return [], [
            Finding(
                code="SCH-BOUNDARY",
                path="config/public_boundary.json",
                message="public_boundary.json root must be a JSON object",
            )
        ]

    compiled: List[re.Pattern] = []
    out_findings: List[Finding] = []
    for key in ("abs_path_patterns", "secret_patterns"):
        raw_list = data.get(key)
        if not isinstance(raw_list, list):
            out_findings.append(
                Finding(
                    code="SCH-BOUNDARY",
                    path="config/public_boundary.json",
                    message=f"public_boundary.json '{key}' must be a list",
                )
            )
            continue
        for idx, pat in enumerate(raw_list):
            if not isinstance(pat, str):
                out_findings.append(
                    Finding(
                        code="SCH-BOUNDARY",
                        path="config/public_boundary.json",
                        message=f"public_boundary.json '{key}[{idx}]' must be a string",
                    )
                )
                continue
            try:
                compiled.append(re.compile(pat))
            except re.error as exc:
                out_findings.append(
                    Finding(
                        code="SCH-BOUNDARY",
                        path="config/public_boundary.json",
                        message=f"invalid regex in '{key}[{idx}]': {exc}",
                    )
                )
    return compiled, out_findings


_JSON_STRING_LITERAL_RE = re.compile(r'"(?:\\.|[^"\\])*"')


class _JsonPairsNode:
    """Preserves all JSON object key-value pairs including duplicate keys."""

    def __init__(self, pairs: List[Tuple[str, Any]]) -> None:
        self.pairs = pairs


def _pairs_to_lines(node: Any) -> List[str]:
    lines: List[str] = []
    stack: List[Any] = [node]
    while stack:
        curr = stack.pop()
        if isinstance(curr, str):
            lines.extend(curr.splitlines())
        elif isinstance(curr, _JsonPairsNode):
            for k, v in curr.pairs:
                if isinstance(k, str):
                    lines.extend(k.splitlines())
                    if isinstance(v, str):
                        lines.append(
                            f"{json.dumps(k, ensure_ascii=False)}: {json.dumps(v, ensure_ascii=False)}"
                        )
                stack.append(v)
        elif isinstance(curr, list):
            for item in curr:
                stack.append(item)
    return lines


def _find_duplicate_json_keys(raw_text: str) -> List[str]:
    duplicates: List[str] = []

    def _hook(pairs: List[Tuple[str, Any]]) -> Dict[str, Any]:
        seen: Set[str] = set()
        out: Dict[str, Any] = {}
        for k, v in pairs:
            if k in seen:
                duplicates.append(k)
            else:
                seen.add(k)
            out[k] = v
        return out

    try:
        json.loads(raw_text, object_pairs_hook=_hook)
    except (ValueError, RecursionError):
        return []
    return duplicates


def _load_json_strict(
    path: Path,
    check_code: str,
    root: Path,
) -> Tuple[Optional[Any], List[Finding]]:
    data, findings = load_json(path, check_code, root=root)
    if findings:
        return data, findings
    rel_posix = path.relative_to(root).as_posix()
    try:
        raw_text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return data, findings
    dups = _find_duplicate_json_keys(raw_text)
    if dups:
        dup_list = ", ".join(sorted(set(dups)))
        return None, [
            Finding(
                code=check_code,
                path=rel_posix,
                message=f"duplicate JSON object key(s) are not allowed: {dup_list}",
            )
        ]
    return data, findings


def _iter_decoded_json_strings(obj: Any) -> Iterator[str]:
    stack: List[Any] = [obj]
    seen_ids: Set[int] = set()
    while stack:
        current = stack.pop()
        if isinstance(current, str):
            yield current
        elif isinstance(current, dict):
            obj_id = id(current)
            if obj_id in seen_ids:
                continue
            seen_ids.add(obj_id)
            for k, v in current.items():
                if isinstance(k, str):
                    yield k
                stack.append(v)
        elif isinstance(current, list):
            obj_id = id(current)
            if obj_id in seen_ids:
                continue
            seen_ids.add(obj_id)
            for item in current:
                stack.append(item)


def _scan_text_lines_for_boundary(
    rel_posix: str,
    lines: Sequence[str],
    boundary_patterns: Sequence[re.Pattern],
    include_lineno: bool = True,
) -> List[Finding]:
    out: List[Finding] = []
    for lineno, line in enumerate(lines, start=1):
        line_num: Optional[int] = lineno if include_lineno else None
        if _FORBIDDEN_CONCEPT_NAME in line:
            out.append(
                Finding(
                    code="SCH-JEVAI",
                    path=rel_posix,
                    message="forbidden abstract model name found in schemas/fixtures",
                    line=line_num,
                )
            )
        for rx in boundary_patterns:
            if rx.search(line) is not None:
                out.append(
                    Finding(
                        code="SCH-BOUNDARY",
                        path=rel_posix,
                        message=f"public boundary pattern matched: {rx.pattern}",
                        line=line_num,
                    )
                )
    return out


def _scan_decoded_json_value(
    rel_posix: str,
    parsed: Any,
    boundary_patterns: Sequence[re.Pattern],
    already_flagged_codes: Set[Tuple[str, str]],
) -> List[Finding]:
    out: List[Finding] = []
    candidate_lines: List[str] = []
    try:
        unescaped_dump = json.dumps(parsed, ensure_ascii=False, indent=2)
        candidate_lines.extend(unescaped_dump.splitlines())
    except (TypeError, ValueError):
        pass
    for decoded_str in _iter_decoded_json_strings(parsed):
        candidate_lines.extend(decoded_str.splitlines())

    for f in _scan_text_lines_for_boundary(
        rel_posix, candidate_lines, boundary_patterns, include_lineno=False
    ):
        sig = (f.code, f.message)
        if sig not in already_flagged_codes:
            already_flagged_codes.add(sig)
            out.append(f)
    return out


def _scan_dir_content(
    root: Path,
    subdir_name: str,
    boundary_patterns: Sequence[re.Pattern],
) -> List[Finding]:
    findings: List[Finding] = []
    target_dir = root / subdir_name
    if target_dir.is_symlink():
        findings.append(
            Finding(
                code="SCH-BOUNDARY",
                path=subdir_name,
                message="symlink directory is not allowed for schemas or fixtures",
            )
        )
        return findings
    if not target_dir.is_dir():
        return findings

    def _on_walk_err(err: OSError) -> None:
        err_path = getattr(err, "filename", None)
        rel_err = subdir_name
        if isinstance(err_path, str):
            try:
                rel_err = Path(err_path).relative_to(root).as_posix()
            except ValueError:
                rel_err = subdir_name
        findings.append(
            Finding(
                code="SCH-BOUNDARY",
                path=rel_err,
                message=f"failed to traverse directory: {err.strerror or 'os error'}",
            )
        )

    for dirpath, dirnames, filenames in os.walk(
        target_dir, topdown=True, onerror=_on_walk_err, followlinks=False
    ):
        kept_dirs: List[str] = []
        current = Path(dirpath)
        for dname in sorted(dirnames):
            dpath = current / dname
            if dpath.is_symlink():
                findings.append(
                    Finding(
                        code="SCH-BOUNDARY",
                        path=dpath.relative_to(root).as_posix(),
                        message="symlink directory is not allowed inside schemas or fixtures",
                    )
                )
                continue
            kept_dirs.append(dname)
        dirnames[:] = kept_dirs
        for fname in sorted(filenames):
            fpath = current / fname
            rel_posix = fpath.relative_to(root).as_posix()
            if fpath.is_symlink():
                findings.append(
                    Finding(
                        code="SCH-BOUNDARY",
                        path=rel_posix,
                        message="symlink is not allowed inside schemas or fixtures",
                    )
                )
                continue
            try:
                raw_text = fpath.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError) as exc:
                findings.append(
                    Finding(
                        code="SCH-BOUNDARY",
                        path=rel_posix,
                        message=f"failed to read file for boundary scan: {exc}",
                    )
                )
                continue

            raw_hits = _scan_text_lines_for_boundary(
                rel_posix, raw_text.splitlines(), boundary_patterns, include_lineno=True
            )
            findings.extend(raw_hits)
            flagged_sigs: Set[Tuple[str, str]] = {(f.code, f.message) for f in raw_hits}

            # Decode every JSON string token directly AND parse with object_pairs_hook
            # so duplicate keys cannot overwrite and hide \uXXXX escaped leaks.
            extra_decoded_lines: List[str] = []
            for str_match in _JSON_STRING_LITERAL_RE.finditer(raw_text):
                try:
                    decoded_tok = json.loads(str_match.group(0))
                except ValueError:
                    continue
                if isinstance(decoded_tok, str):
                    extra_decoded_lines.extend(decoded_tok.splitlines())

            try:
                pairs_tree = json.loads(
                    raw_text, object_pairs_hook=lambda p: _JsonPairsNode(list(p))
                )
            except (ValueError, RecursionError):
                pairs_tree = None
            if pairs_tree is not None:
                extra_decoded_lines.extend(_pairs_to_lines(pairs_tree))

            for f in _scan_text_lines_for_boundary(
                rel_posix, extra_decoded_lines, boundary_patterns, include_lineno=False
            ):
                sig = (f.code, f.message)
                if sig not in flagged_sigs:
                    flagged_sigs.add(sig)
                    findings.append(f)
    return findings


def _load_schemas(root: Path) -> Tuple[Dict[str, Dict[str, Any]], List[Finding]]:
    loaded: Dict[str, Dict[str, Any]] = {}
    findings: List[Finding] = []
    for name in REQUIRED_SCHEMAS:
        rel_path = f"schemas/{name}.schema.json"
        schema_path = root / rel_path
        if schema_path.is_symlink():
            findings.append(
                Finding(
                    code="SCH-SCHEMA",
                    path=rel_path,
                    message="schema file must not be a symlink",
                )
            )
            continue
        data, load_findings = _load_json_strict(schema_path, "SCH-SCHEMA", root=root)
        if load_findings:
            findings.extend(load_findings)
            continue
        if not isinstance(data, dict):
            findings.append(
                Finding(
                    code="SCH-SCHEMA",
                    path=rel_path,
                    message="schema root must be a JSON object",
                )
            )
            continue
        issues = jsonschema_lite.check_schema(data)
        if issues:
            for issue in issues:
                findings.append(
                    Finding(
                        code="SCH-SCHEMA",
                        path=rel_path,
                        message=f"invalid schema: {issue}",
                    )
                )
            continue
        loaded[name] = data
    return loaded, findings


def _resolve_fixture_path(
    fixtures_dir: Path,
    rel_entry: str,
) -> Optional[Path]:
    if (
        not rel_entry
        or "\x00" in rel_entry
        or rel_entry.startswith("/")
        or "\\" in rel_entry
    ):
        return None
    parts = rel_entry.split("/")
    if any(part in ("", ".", "..") for part in parts):
        return None

    try:
        probe = fixtures_dir
        for part in parts:
            probe = probe / part
            if probe.is_symlink():
                return None

        resolved_base = fixtures_dir.resolve()
        resolved_target = probe.resolve()
        if resolved_base not in resolved_target.parents:
            return None
        return probe
    except (OSError, ValueError):
        return None


def _list_actual_fixture_paths(fixtures_dir: Path) -> Tuple[Set[str], List[Finding]]:
    actual: Set[str] = set()
    findings: List[Finding] = []
    if fixtures_dir.is_symlink():
        findings.append(
            Finding(
                code="SCH-UNREGISTERED-FIXTURE",
                path="fixtures",
                message="fixtures root directory must not be a symlink",
            )
        )
        return actual, findings
    if not fixtures_dir.is_dir():
        return actual, findings

    def _on_walk_err(err: OSError) -> None:
        err_path = getattr(err, "filename", None)
        rel_err = "fixtures"
        if isinstance(err_path, str):
            try:
                rel_err = f"fixtures/{Path(err_path).relative_to(fixtures_dir).as_posix()}"
            except ValueError:
                rel_err = "fixtures"
        findings.append(
            Finding(
                code="SCH-MANIFEST",
                path=rel_err,
                message=f"failed to traverse fixtures directory: {err.strerror or 'os error'}",
            )
        )

    for dirpath, dirnames, filenames in os.walk(
        fixtures_dir, topdown=True, onerror=_on_walk_err, followlinks=False
    ):
        kept_dirs: List[str] = []
        current = Path(dirpath)
        for dname in sorted(dirnames):
            dpath = current / dname
            if dpath.is_symlink():
                rel = f"fixtures/{dpath.relative_to(fixtures_dir).as_posix()}"
                findings.append(
                    Finding(
                        code="SCH-UNREGISTERED-FIXTURE",
                        path=rel,
                        message="symlink directory is not allowed in fixtures",
                    )
                )
                continue
            kept_dirs.append(dname)
        dirnames[:] = kept_dirs

        for fname in sorted(filenames):
            fpath = current / fname
            rel_inside = fpath.relative_to(fixtures_dir).as_posix()
            if rel_inside == "manifest.json":
                continue
            actual.add(rel_inside)
    return actual, findings


def _check_system1_request_semantics(doc: Any) -> List[ValidationError]:
    errors: List[ValidationError] = []
    if not isinstance(doc, dict):
        return errors
    if doc.get("primitive") == "choice":
        options = doc.get("options")
        if isinstance(options, dict):
            candidates = options.get("candidates")
            if (
                isinstance(candidates, list)
                and len(candidates) > 0
                and all(isinstance(c, str) for c in candidates)
                and len(set(candidates)) != len(candidates)
            ):
                errors.append(
                    ValidationError(
                        path="/options/candidates",
                        keyword="candidates",
                        message="choice options.candidates must not contain duplicate candidate IDs",
                    )
                )
    return errors


def _check_trajectory_semantics(doc: Any) -> List[ValidationError]:
    errors: List[ValidationError] = []
    if not isinstance(doc, dict):
        return errors
    chosen = doc.get("chosen")
    rejected = doc.get("rejected")
    if not (isinstance(chosen, list) and chosen and isinstance(rejected, list) and rejected):
        return errors
    chosen_parents = {
        item.get("parent_node_id")
        for item in chosen
        if isinstance(item, dict) and isinstance(item.get("parent_node_id"), str) and item.get("parent_node_id")
    }
    rejected_parents = [
        item.get("parent_node_id")
        for item in rejected
        if isinstance(item, dict) and isinstance(item.get("parent_node_id"), str) and item.get("parent_node_id")
    ]
    if chosen_parents and len(rejected_parents) == len(rejected):
        unpaired = sorted(set(rejected_parents) - chosen_parents)
        if unpaired:
            errors.append(
                ValidationError(
                    path="/rejected",
                    keyword="parent_node_id",
                    message=(
                        "every trajectory rejected branch must share a parent_node_id "
                        f"with a chosen branch for DPO pairing; unpaired: {unpaired}"
                    ),
                )
            )
    return errors


def _check_system1_response_semantics(
    doc: Any,
    choice_requests: Optional[Dict[str, Tuple[List[str], int]]] = None,
    require_choice_request_match: bool = False,
) -> List[ValidationError]:
    errors: List[ValidationError] = []
    if not isinstance(doc, dict):
        return errors
    primitive = doc.get("primitive")
    result = doc.get("result")
    if not isinstance(result, dict):
        return errors

    if primitive == "noul":
        v = result.get("viability_probability")
        g = result.get("goal_probability")
        outcome = result.get("outcome")
        early_stop = result.get("early_stop")
        thresholds = result.get("applied_thresholds")
        if (
            _is_finite_number(v)
            and _is_finite_number(g)
            and isinstance(outcome, str)
            and isinstance(early_stop, bool)
            and isinstance(thresholds, dict)
        ):
            v_fail = thresholds.get("viability_fail_threshold")
            g_reach = thresholds.get("goal_reached_threshold")
            if _is_finite_number(v_fail) and _is_finite_number(g_reach):
                if v <= v_fail:
                    expected_outcome = "constraint_violated"
                    expected_early_stop = True
                elif g >= g_reach:
                    expected_outcome = "goal_reached"
                    expected_early_stop = True
                else:
                    expected_outcome = "continue"
                    expected_early_stop = False

                if outcome != expected_outcome or early_stop != expected_early_stop:
                    errors.append(
                        ValidationError(
                            path="/result/outcome",
                            keyword="applied_thresholds",
                            message=(
                                f"noul outcome={outcome!r}, early_stop={early_stop!r} "
                                f"disagrees with applied_thresholds recomputation "
                                f"({expected_outcome!r}, {expected_early_stop!r})"
                            ),
                        )
                    )

    elif primitive == "choice":
        probs = result.get("probabilities")
        ranked = result.get("ranked_top_k")
        selected = result.get("selected_choice")
        if (
            isinstance(probs, dict)
            and len(probs) > 0
            and all(isinstance(k, str) and _is_finite_number(val) for k, val in probs.items())
            and isinstance(ranked, list)
            and len(ranked) > 0
            and all(isinstance(item, str) for item in ranked)
            and isinstance(selected, str)
        ):
            if len(set(ranked)) != len(ranked):
                errors.append(
                    ValidationError(
                        path="/result/ranked_top_k",
                        keyword="ranked_top_k",
                        message="ranked_top_k must not contain duplicate candidates",
                    )
                )
            elif any(item not in probs for item in ranked):
                errors.append(
                    ValidationError(
                        path="/result/ranked_top_k",
                        keyword="ranked_top_k",
                        message="ranked_top_k contains candidate missing from probabilities",
                    )
                )
            else:
                if selected != ranked[0]:
                    errors.append(
                        ValidationError(
                            path="/result/selected_choice",
                            keyword="selected_choice",
                            message="selected_choice must match ranked_top_k[0]",
                        )
                    )
                for idx in range(len(ranked) - 1):
                    if probs[ranked[idx]] < probs[ranked[idx + 1]]:
                        errors.append(
                            ValidationError(
                                path="/result/ranked_top_k",
                                keyword="ranked_top_k",
                                message="ranked_top_k must be ordered by descending probability",
                            )
                        )
                        break
                ranked_set = set(ranked)
                min_ranked_prob = min(probs[item] for item in ranked)
                for cand, prob in probs.items():
                    if cand not in ranked_set and prob > min_ranked_prob:
                        errors.append(
                            ValidationError(
                                path="/result/ranked_top_k",
                                keyword="ranked_top_k",
                                message="ranked_top_k omitted a higher-probability candidate",
                            )
                        )
                        break

                req_id = doc.get("request_id")
                if (
                    choice_requests is not None
                    and isinstance(req_id, str)
                    and req_id in choice_requests
                ):
                    req_candidates, req_top_k = choice_requests[req_id]
                    expected_keep = min(len(req_candidates), req_top_k)
                    if set(probs.keys()) != set(req_candidates):
                        errors.append(
                            ValidationError(
                                path="/result/probabilities",
                                keyword="probabilities",
                                message="choice response probabilities keys must match request options.candidates",
                            )
                        )
                    elif len(ranked) != expected_keep:
                        errors.append(
                            ValidationError(
                                path="/result/ranked_top_k",
                                keyword="ranked_top_k",
                                message=(
                                    f"ranked_top_k must retain min(M={len(req_candidates)}, "
                                    f"K={req_top_k})={expected_keep} candidates, got {len(ranked)}"
                                ),
                            )
                        )
                    else:
                        index_map = {cand: i for i, cand in enumerate(req_candidates)}
                        expected_order = sorted(
                            req_candidates,
                            key=lambda cand: (-probs[cand], index_map[cand]),
                        )[:expected_keep]
                        if ranked != expected_order:
                            errors.append(
                                ValidationError(
                                    path="/result/ranked_top_k",
                                    keyword="ranked_top_k",
                                    message=(
                                        f"ranked_top_k {ranked!r} violates min(M,K) or "
                                        f"candidate-index tie-breaking order {expected_order!r}"
                                    ),
                                )
                            )
                elif require_choice_request_match:
                    errors.append(
                        ValidationError(
                            path="/request_id",
                            keyword="request_id",
                            message=(
                                "valid choice response fixture must match a valid choice "
                                "system1-request fixture by request_id to verify min(M, K)"
                            ),
                        )
                    )

    return errors


def _path_matches(actual_path: str, expected_path: str) -> bool:
    if expected_path == "":
        return actual_path == "" or actual_path.startswith("/")
    return actual_path == expected_path or actual_path.startswith(expected_path + "/")


def check(root: Path) -> List[Finding]:
    """Validate 5 JSON Schemas, fixtures/manifest.json, coverage, and boundary rules."""
    findings: List[Finding] = []
    boundary_patterns, boundary_cfg_findings = _compile_boundary_patterns(root)
    findings.extend(boundary_cfg_findings)

    findings.extend(_scan_dir_content(root, "schemas", boundary_patterns))
    findings.extend(_scan_dir_content(root, "fixtures", boundary_patterns))

    schemas_map, schema_findings = _load_schemas(root)
    findings.extend(schema_findings)

    fixtures_dir = root / "fixtures"
    manifest_path = fixtures_dir / "manifest.json"
    if manifest_path.is_symlink():
        findings.append(
            Finding(
                code="SCH-MANIFEST",
                path="fixtures/manifest.json",
                message="fixtures/manifest.json must not be a symlink",
            )
        )
        return findings

    manifest_data, manifest_findings = _load_json_strict(
        manifest_path, "SCH-MANIFEST", root=root
    )
    if manifest_findings:
        findings.extend(manifest_findings)
        return findings

    if not isinstance(manifest_data, dict):
        findings.append(
            Finding(
                code="SCH-MANIFEST",
                path="fixtures/manifest.json",
                message="manifest root must be a JSON object",
            )
        )
        return findings

    extra_manifest_keys = set(manifest_data.keys()) - {"schema_version", "entries"}
    if extra_manifest_keys:
        findings.append(
            Finding(
                code="SCH-MANIFEST",
                path="fixtures/manifest.json",
                message="manifest contains unknown top-level keys: "
                + ", ".join(sorted(extra_manifest_keys)),
            )
        )

    if manifest_data.get("schema_version") != 1 or isinstance(
        manifest_data.get("schema_version"), bool
    ):
        findings.append(
            Finding(
                code="SCH-MANIFEST",
                path="fixtures/manifest.json",
                message="manifest schema_version must be integer 1",
            )
        )

    entries = manifest_data.get("entries")
    if not isinstance(entries, list) or len(entries) == 0:
        findings.append(
            Finding(
                code="SCH-MANIFEST",
                path="fixtures/manifest.json",
                message="manifest entries must be a non-empty list",
            )
        )
        return findings

    valid_counts: Dict[str, int] = {name: 0 for name in REQUIRED_SCHEMAS}
    invalid_counts: Dict[str, int] = {name: 0 for name in REQUIRED_SCHEMAS}
    seen_paths: Set[str] = set()
    covered_primitives: Set[str] = set()
    covered_models: Set[str] = set()

    prepared_entries: List[
        Tuple[
            str,
            str,
            bool,
            Optional[str],
            bool,
            Optional[str],
            Any,
        ]
    ] = []
    valid_choice_requests: Dict[str, Tuple[List[str], int]] = {}

    for idx, entry in enumerate(entries):
        if not isinstance(entry, dict):
            findings.append(
                Finding(
                    code="SCH-MANIFEST",
                    path="fixtures/manifest.json",
                    message=f"manifest entry[{idx}] must be an object",
                )
            )
            continue

        rel_entry = entry.get("path")
        schema_name = entry.get("schema")
        is_valid = entry.get("valid")

        if not isinstance(rel_entry, str) or not rel_entry or "\x00" in rel_entry:
            findings.append(
                Finding(
                    code="SCH-MANIFEST",
                    path="fixtures/manifest.json",
                    message=f"manifest entry[{idx}] missing valid or null-free 'path'",
                )
            )
            continue

        fixture_rel_posix = f"fixtures/{rel_entry}"
        if rel_entry in seen_paths:
            findings.append(
                Finding(
                    code="SCH-MANIFEST",
                    path=fixture_rel_posix,
                    message=f"duplicate fixture path in manifest: {rel_entry}",
                )
            )
            continue
        seen_paths.add(rel_entry)

        if not isinstance(schema_name, str) or schema_name not in REQUIRED_SCHEMAS:
            findings.append(
                Finding(
                    code="SCH-MANIFEST",
                    path=fixture_rel_posix,
                    message=f"unknown schema name in manifest: {schema_name!r}",
                )
            )
            continue

        if not isinstance(is_valid, bool):
            findings.append(
                Finding(
                    code="SCH-MANIFEST",
                    path=fixture_rel_posix,
                    message="manifest entry 'valid' must be a boolean",
                )
            )
            continue

        has_expected_path = "expected_path" in entry
        expected_keyword = entry.get("expected_keyword")
        expected_path = entry.get("expected_path")
        allowed_entry_keys = (
            {"path", "schema", "valid"}
            if is_valid
            else {"path", "schema", "valid", "expected_keyword", "expected_path"}
        )
        extra_entry_keys = set(entry.keys()) - allowed_entry_keys
        if extra_entry_keys:
            findings.append(
                Finding(
                    code="SCH-MANIFEST",
                    path=fixture_rel_posix,
                    message="manifest entry contains disallowed keys: "
                    + ", ".join(sorted(extra_entry_keys)),
                )
            )
            continue

        if not is_valid:
            if not isinstance(expected_keyword, str) or not expected_keyword:
                findings.append(
                    Finding(
                        code="SCH-MANIFEST",
                        path=fixture_rel_posix,
                        message="invalid fixture entry requires non-empty 'expected_keyword'",
                    )
                )
                continue
            if has_expected_path and (
                not isinstance(expected_path, str)
                or (expected_path != "" and not expected_path.startswith("/"))
            ):
                findings.append(
                    Finding(
                        code="SCH-MANIFEST",
                        path=fixture_rel_posix,
                        message="manifest 'expected_path' must be a JSON Pointer string starting with '/' or ''",
                    )
                )
                continue

        resolved_path = _resolve_fixture_path(fixtures_dir, rel_entry)
        if resolved_path is None:
            findings.append(
                Finding(
                    code="SCH-MANIFEST",
                    path=fixture_rel_posix,
                    message=f"unsafe or symlink fixture path in manifest: {rel_entry}",
                )
            )
            continue

        try:
            is_regular_file = resolved_path.is_file()
        except (OSError, ValueError):
            is_regular_file = False
        if not is_regular_file:
            findings.append(
                Finding(
                    code="SCH-MISSING-FIXTURE",
                    path=fixture_rel_posix,
                    message=f"manifest fixture file does not exist: {fixture_rel_posix}",
                )
            )
            continue

        doc, doc_findings = _load_json_strict(resolved_path, "SCH-FIXTURE-JSON", root=root)
        if doc_findings:
            findings.extend(doc_findings)
            continue

        existing_sigs = {
            (f.code, f.message) for f in findings if f.path == fixture_rel_posix
        }
        findings.extend(
            _scan_decoded_json_value(
                fixture_rel_posix, doc, boundary_patterns, existing_sigs
            )
        )

        prepared_entries.append(
            (
                fixture_rel_posix,
                schema_name,
                is_valid,
                expected_keyword if isinstance(expected_keyword, str) else None,
                has_expected_path,
                expected_path if isinstance(expected_path, str) else None,
                doc,
            )
        )

        if is_valid and schema_name == "system1-request" and "system1-request" in schemas_map:
            req_errors = jsonschema_lite.validate(doc, schemas_map["system1-request"])
            req_errors.extend(_check_system1_request_semantics(doc))
            if not req_errors and isinstance(doc, dict) and doc.get("primitive") == "choice":
                req_id = doc.get("request_id")
                opts = doc.get("options")
                if isinstance(req_id, str) and isinstance(opts, dict):
                    cands = opts.get("candidates")
                    top_k = opts.get("top_k")
                    if (
                        isinstance(cands, list)
                        and all(isinstance(c, str) for c in cands)
                        and isinstance(top_k, int)
                        and not isinstance(top_k, bool)
                    ):
                        if req_id in valid_choice_requests and valid_choice_requests[req_id] != (
                            list(cands),
                            top_k,
                        ):
                            findings.append(
                                Finding(
                                    code="SCH-MANIFEST",
                                    path=fixture_rel_posix,
                                    message=f"conflicting choice request_id {req_id!r} across valid fixtures",
                                )
                            )
                        else:
                            valid_choice_requests[req_id] = (list(cands), top_k)

    for (
        fixture_rel_posix,
        schema_name,
        is_valid,
        expected_keyword,
        has_expected_path,
        expected_path,
        doc,
    ) in prepared_entries:
        schema_obj = schemas_map.get(schema_name)
        if schema_obj is None:
            continue

        errors = jsonschema_lite.validate(doc, schema_obj)
        if schema_name == "system1-request":
            errors.extend(_check_system1_request_semantics(doc))
        elif schema_name == "system1-response":
            errors.extend(
                _check_system1_response_semantics(
                    doc,
                    choice_requests=valid_choice_requests,
                    require_choice_request_match=is_valid,
                )
            )
        elif schema_name == "trajectory":
            errors.extend(_check_trajectory_semantics(doc))

        if is_valid:
            if errors:
                first = errors[0]
                findings.append(
                    Finding(
                        code="SCH-VALID-FAILED",
                        path=fixture_rel_posix,
                        message=(
                            f"valid fixture failed validation ({first.keyword} at "
                            f"{first.path or '/'}): {first.message}"
                        ),
                    )
                )
            else:
                valid_counts[schema_name] += 1
                if schema_name in ("system1-request", "system1-response") and isinstance(
                    doc, dict
                ):
                    prim = doc.get("primitive")
                    mod = doc.get("model_id")
                    if isinstance(prim, str):
                        covered_primitives.add(prim)
                    if isinstance(mod, str):
                        covered_models.add(mod)
        else:
            if not errors:
                findings.append(
                    Finding(
                        code="SCH-INVALID-UNEXPECTED",
                        path=fixture_rel_posix,
                        message=(
                            f"invalid fixture unexpectedly passed validation "
                            f"(expected keyword={expected_keyword!r})"
                        ),
                    )
                )
            else:
                matched = any(
                    err.keyword == expected_keyword
                    and (
                        not has_expected_path
                        or (
                            expected_path is not None
                            and _path_matches(err.path, expected_path)
                        )
                    )
                    for err in errors
                )
                if not matched:
                    actual_summary = "; ".join(
                        f"{err.keyword}@{err.path or '/'}" for err in errors
                    )
                    findings.append(
                        Finding(
                            code="SCH-INVALID-UNEXPECTED",
                            path=fixture_rel_posix,
                            message=(
                                f"expected ({expected_keyword!r}, {expected_path!r}), "
                                f"got [{actual_summary}]"
                            ),
                        )
                    )
                else:
                    invalid_counts[schema_name] += 1

    actual_files, walk_findings = _list_actual_fixture_paths(fixtures_dir)
    findings.extend(walk_findings)
    for orphan in sorted(actual_files - seen_paths):
        findings.append(
            Finding(
                code="SCH-UNREGISTERED-FIXTURE",
                path=f"fixtures/{orphan}",
                message=f"fixture file is not registered in manifest.json: fixtures/{orphan}",
            )
        )

    for schema_name in REQUIRED_SCHEMAS:
        if valid_counts[schema_name] < MIN_VALID_PER_SCHEMA:
            findings.append(
                Finding(
                    code="SCH-COVERAGE",
                    path="fixtures/manifest.json",
                    message=(
                        f"schema '{schema_name}' has {valid_counts[schema_name]} valid fixtures "
                        f"(minimum {MIN_VALID_PER_SCHEMA})"
                    ),
                )
            )
        if invalid_counts[schema_name] < MIN_INVALID_PER_SCHEMA:
            findings.append(
                Finding(
                    code="SCH-COVERAGE",
                    path="fixtures/manifest.json",
                    message=(
                        f"schema '{schema_name}' has {invalid_counts[schema_name]} invalid fixtures "
                        f"(minimum {MIN_INVALID_PER_SCHEMA})"
                    ),
                )
            )

    missing_primitives = sorted(EXPECTED_PRIMITIVES - covered_primitives)
    if missing_primitives:
        findings.append(
            Finding(
                code="SCH-COVERAGE",
                path="fixtures/manifest.json",
                message=(
                    "system1-request/system1-response valid fixtures missing primitives: "
                    + ", ".join(missing_primitives)
                ),
            )
        )
    missing_models = sorted(EXPECTED_MODELS - covered_models)
    if missing_models:
        findings.append(
            Finding(
                code="SCH-COVERAGE",
                path="fixtures/manifest.json",
                message=(
                    "system1-request/system1-response valid fixtures missing model_id coverage: "
                    + ", ".join(missing_models)
                ),
            )
        )

    return findings
