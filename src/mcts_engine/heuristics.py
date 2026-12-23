from __future__ import annotations

import codecs
import functools
import math
import re
from typing import (
    Any,
    Dict,
    FrozenSet,
    List,
    Mapping,
    Optional,
    Pattern,
    Protocol,
    Sequence,
    Set,
    Tuple,
    Union,
    runtime_checkable,
)

from mcts_engine.config import EngineConfig
from mcts_engine.errors import ConfigError, ContractViolation
from mcts_engine.models import (
    Candidate,
    ChoiceResult,
    NoulResult,
    ScoreResult,
    StateSnapshot,
)

FALLBACK_HEURISTIC_RULES = "heuristic_rules"
FALLBACK_LOCAL_LIGHTWEIGHT = "local_lightweight_model"

HEURISTIC_GOAL_CHAR_WINDOW = 256
HEURISTIC_MAX_GOAL_TOKENS = 64
HEURISTIC_STEP_CHAR_WINDOW = 512

VALID_FALLBACK_STRATEGIES: FrozenSet[str] = frozenset(
    {
        FALLBACK_HEURISTIC_RULES,
        FALLBACK_LOCAL_LIGHTWEIGHT,
    }
)

_MIN_VIABILITY_FAIL = 0.05
_MAX_VIABILITY_FAIL = 0.49
_MIN_GOAL_REACHED = 0.51
_MAX_GOAL_REACHED = 0.99

_TOKEN_RE = re.compile(r"[a-z0-9_]+|[\u4e00-\u9fff]")
_ASCII_WORD_CHARS: FrozenSet[str] = frozenset(
    "abcdefghijklmnopqrstuvwxyz0123456789_"
)
_ASCII_WORD_BYTES: FrozenSet[int] = frozenset(
    b"abcdefghijklmnopqrstuvwxyz0123456789_"
)
_BYTES_NON_WORD_TO_SPACE: bytes = bytes(
    b if b in _ASCII_WORD_BYTES else 32 for b in range(256)
)
_INLINE_ASCII_TOKEN_SCAN_LIMIT = 10
_INLINE_CJK_TOKEN_SCAN_LIMIT = 8
_CHARMAP_CJK_CHUNK_SIZE = 254

_CjkCharmapChunk = Tuple[Any, Tuple[str, ...]]
_TokenSetPlan = Tuple[
    Tuple[str, ...],
    Tuple[_CjkCharmapChunk, ...],
    Tuple[bytes, ...],
    FrozenSet[bytes],
    Tuple[str, ...],
]

_VIOLATION_MARKERS: Tuple[str, ...] = (
    "[violation]",
    "violate_constraint",
    "constraint_violated",
    "違反限制",
)
_GOAL_MARKERS: Tuple[str, ...] = (
    "[goal_reached]",
    "goal_complete",
    "goal_reached",
    "達成目標",
)
_VALID_NOUL_OUTCOMES: FrozenSet[str] = frozenset(
    {
        "constraint_violated",
        "goal_reached",
        "continue",
    }
)


def _require_finite_float(value: Any, field_name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ContractViolation(
            f"Field {field_name!r} must be a finite number, got {type(value).__name__}"
        )
    try:
        fv = float(value)
    except OverflowError as exc:
        raise ContractViolation(f"Field {field_name!r} overflowed float range") from exc
    if not math.isfinite(fv):
        raise ContractViolation(f"Field {field_name!r} must be finite, got {value!r}")
    return fv


def _require_unit_prob(value: Any, field_name: str) -> float:
    fv = _require_finite_float(value, field_name)
    if fv < 0.0 or fv > 1.0:
        raise ContractViolation(
            f"Field {field_name!r} must be within [0.0, 1.0], got {fv!r}"
        )
    return fv


def _require_score_bounds(value: Any, field_name: str) -> float:
    fv = _require_finite_float(value, field_name)
    if fv < 1.0 or fv > 10.0:
        raise ContractViolation(
            f"Field {field_name!r} must be within [1.0, 10.0], got {fv!r}"
        )
    return fv


def _validate_thresholds(
    viability_fail_threshold: Any,
    goal_reached_threshold: Any,
) -> Tuple[float, float]:
    v_fail = _require_finite_float(
        viability_fail_threshold, "viability_fail_threshold"
    )
    g_reach = _require_finite_float(
        goal_reached_threshold, "goal_reached_threshold"
    )
    if v_fail < _MIN_VIABILITY_FAIL or v_fail > _MAX_VIABILITY_FAIL:
        raise ContractViolation(
            f"viability_fail_threshold must be in [{_MIN_VIABILITY_FAIL}, {_MAX_VIABILITY_FAIL}], got {v_fail}"
        )
    if g_reach < _MIN_GOAL_REACHED or g_reach > _MAX_GOAL_REACHED:
        raise ContractViolation(
            f"goal_reached_threshold must be in [{_MIN_GOAL_REACHED}, {_MAX_GOAL_REACHED}], got {g_reach}"
        )
    if v_fail >= g_reach:
        raise ContractViolation(
            "viability_fail_threshold must be strictly less than goal_reached_threshold"
        )
    return v_fail, g_reach


def _require_str_sequence(values: Any, field_name: str) -> None:
    if isinstance(values, (str, bytes, bytearray)) or not isinstance(values, Sequence):
        raise ContractViolation(f"{field_name} must be a sequence of strings")
    for idx, item in enumerate(values):
        if not isinstance(item, str):
            raise ContractViolation(f"{field_name}[{idx}] must be a string")


def _require_state_snapshot(state: Any) -> StateSnapshot:
    if not isinstance(state, StateSnapshot):
        raise ContractViolation(
            f"state must be a StateSnapshot instance, got {type(state).__name__}"
        )
    if not isinstance(state.goal, str) or not state.goal.strip():
        raise ContractViolation("state.goal must be a non-empty, non-whitespace string")
    _require_str_sequence(state.history, "state.history")
    _require_str_sequence(state.domain_rules, "state.domain_rules")
    _require_str_sequence(state.constraints, "state.constraints")
    _require_str_sequence(state.retrieved_data, "state.retrieved_data")
    return state


def _validate_candidates_and_top_k(
    candidates: Any,
    top_k: Any,
) -> Tuple[Tuple[Candidate, ...], int]:
    if isinstance(top_k, bool) or not isinstance(top_k, int) or top_k < 1:
        raise ContractViolation("top_k must be an integer >= 1")
    if (
        isinstance(candidates, (str, bytes, bytearray))
        or not isinstance(candidates, Sequence)
        or len(candidates) == 0
    ):
        raise ContractViolation("candidates must be a non-empty sequence of Candidate")

    seen_ids: Set[str] = set()
    validated: List[Candidate] = []
    for idx, item in enumerate(candidates):
        if not isinstance(item, Candidate):
            raise ContractViolation(
                f"candidates[{idx}] must be a Candidate instance, got {type(item).__name__}"
            )
        if not isinstance(item.action_id, str) or not item.action_id.strip():
            raise ContractViolation(
                f"candidates[{idx}].action_id must be a non-empty string"
            )
        if not isinstance(item.description, str):
            raise ContractViolation(
                f"candidates[{idx}].description must be a string"
            )
        if item.action_id in seen_ids:
            raise ContractViolation(
                f"Duplicate candidate action_id is not allowed: {item.action_id!r}"
            )
        if item.probability is not None:
            _require_unit_prob(item.probability, f"candidates[{idx}].probability")
        seen_ids.add(item.action_id)
        validated.append(item)
    return tuple(validated), top_k


@functools.lru_cache(maxsize=2048)
def _tokenize_text(text: str) -> FrozenSet[str]:
    return frozenset(_TOKEN_RE.findall(text.lower()))


@functools.lru_cache(maxsize=2048)
def _bounded_goal_tokens(goal: str) -> Tuple[str, ...]:
    raw_tokens = _TOKEN_RE.findall(
        goal[:HEURISTIC_GOAL_CHAR_WINDOW].lower()
    )
    if not raw_tokens:
        return ()
    seen: Set[str] = set()
    ordered: List[str] = []
    for tok in raw_tokens:
        if tok not in seen:
            seen.add(tok)
            ordered.append(tok)
            if len(ordered) >= HEURISTIC_MAX_GOAL_TOKENS:
                break
    return tuple(ordered)


@functools.lru_cache(maxsize=2048)
def _goal_token_counts(goal: str) -> Tuple[int, int]:
    tokens = _bounded_goal_tokens(goal)
    cjk_count = sum(
        1 for tok in tokens if len(tok) == 1 and "\u4e00" <= tok <= "\u9fff"
    )
    return len(tokens), cjk_count


@functools.lru_cache(maxsize=2048)
def _build_cjk_charmap_chunk(chunk: Tuple[str, ...]) -> _CjkCharmapChunk:
    dec = "\x00" + "".join(chunk) + ("\ufffe" * (255 - len(chunk)))
    return codecs.charmap_build(dec), chunk


@functools.lru_cache(maxsize=1024)
def _build_cjk_chunks(
    cjk_sorted: Tuple[str, ...],
) -> Tuple[_CjkCharmapChunk, ...]:
    return tuple(
        _build_cjk_charmap_chunk(
            cjk_sorted[idx : idx + _CHARMAP_CJK_CHUNK_SIZE]
        )
        for idx in range(0, len(cjk_sorted), _CHARMAP_CJK_CHUNK_SIZE)
    )


@functools.lru_cache(maxsize=4096)
def _compiled_ascii_token_re(tok: str) -> Pattern[str]:
    return re.compile(r"(?<![a-z0-9_])" + re.escape(tok) + r"(?![a-z0-9_])")


@functools.lru_cache(maxsize=4096)
def _padded_ascii_word_bytes(tok: str) -> Optional[bytes]:
    if tok and all(ch in _ASCII_WORD_CHARS for ch in tok):
        return b" " + tok.encode("ascii") + b" "
    return None


@functools.lru_cache(maxsize=1024)
def _compile_token_set_plan(
    tokens_key: Union[Tuple[str, ...], FrozenSet[str]],
) -> _TokenSetPlan:
    seen: Set[str] = set()
    cjk_list: List[str] = []
    ascii_list: List[bytes] = []
    other_list: List[str] = []
    for tok in tokens_key:
        if not tok or tok in seen:
            continue
        seen.add(tok)
        if len(tok) == 1 and "\u4e00" <= tok <= "\u9fff":
            cjk_list.append(tok)
        elif all(ch in _ASCII_WORD_CHARS for ch in tok):
            ascii_list.append(tok.encode("ascii"))
        else:
            other_list.append(tok)
    cjk_sorted = tuple(sorted(cjk_list))
    if not cjk_sorted:
        cjk_inline: Tuple[str, ...] = ()
        cjk_chunks: Tuple[_CjkCharmapChunk, ...] = ()
    elif len(cjk_sorted) <= _INLINE_CJK_TOKEN_SCAN_LIMIT:
        cjk_inline = cjk_sorted
        cjk_chunks = ()
    else:
        cjk_inline = ()
        cjk_chunks = _build_cjk_chunks(cjk_sorted)
    if not ascii_list:
        padded_ascii: Tuple[bytes, ...] = ()
        ascii_bset: FrozenSet[bytes] = frozenset()
    elif len(ascii_list) <= _INLINE_ASCII_TOKEN_SCAN_LIMIT:
        padded_ascii = tuple(b" " + item + b" " for item in ascii_list)
        ascii_bset = frozenset()
    else:
        padded_ascii = ()
        ascii_bset = frozenset(ascii_list)
    return (
        cjk_inline,
        cjk_chunks,
        padded_ascii,
        ascii_bset,
        tuple(other_list),
    )


def _contains_exact_token(text_lower: str, tok: str) -> bool:
    if not tok or not text_lower:
        return False
    if len(tok) == 1 and "\u4e00" <= tok <= "\u9fff":
        return tok in text_lower
    if tok not in text_lower:
        return False
    padded_bytes = _padded_ascii_word_bytes(tok)
    if padded_bytes is not None:
        padded_text = (
            b" "
            + text_lower.encode("ascii", "replace").translate(
                _BYTES_NON_WORD_TO_SPACE
            )
            + b" "
        )
        return padded_bytes in padded_text
    return _compiled_ascii_token_re(tok).search(text_lower) is not None


def _lowered_has_marker(lowered: str, markers: Tuple[str, ...]) -> bool:
    for marker in markers:
        if marker in lowered:
            return True
    return False


def _lowered_has_violation(lowered: str) -> bool:
    if "violat" in lowered:
        if (
            "[violation]" in lowered
            or "violate_constraint" in lowered
            or "constraint_violated" in lowered
        ):
            return True
    return "違反限制" in lowered


def _lowered_has_goal(lowered: str) -> bool:
    if "goal_" in lowered:
        if "goal_reached" in lowered or "goal_complete" in lowered:
            return True
    return "達成目標" in lowered


def _fast_english_markers(
    text: str,
    *,
    check_violation: bool = True,
    check_goal: bool = True,
    max_anchors: int = 32,
) -> Optional[Tuple[bool, bool]]:
    has_v = False
    has_g = False
    anchors_seen = 0
    if check_violation:
        b_idx = text.find("[")
        while b_idx != -1:
            anchors_seen += 1
            if anchors_seen > max_anchors:
                return None
            if text[b_idx : b_idx + 11].lower() == "[violation]":
                has_v = True
                break
            b_idx = text.find("[", b_idx + 1)
    if (check_violation and not has_v) or check_goal:
        u_idx = text.find("_")
        while u_idx != -1:
            anchors_seen += 1
            if anchors_seen > max_anchors:
                return None
            if check_violation and not has_v:
                v_win = text[max(0, u_idx - 10) : u_idx + 11].lower()
                if (
                    "violate_constraint" in v_win
                    or "constraint_violated" in v_win
                ):
                    has_v = True
            if check_goal and not has_g and u_idx >= 4:
                g_win = text[u_idx - 4 : u_idx + 9].lower()
                if g_win.startswith("goal_reached") or g_win == "goal_complete":
                    has_g = True
            if (not check_violation or has_v) and (not check_goal or has_g):
                break
            u_idx = text.find("_", u_idx + 1)
    return has_v, has_g


def _entry_has_markers_fast(entry: str) -> Tuple[bool, bool]:
    if not entry:
        return False, False
    has_cjk_v = (not entry.isascii()) and ("違反限制" in entry)
    has_cjk_g = (not entry.isascii()) and ("達成目標" in entry)
    if has_cjk_v and has_cjk_g:
        return True, True
    eng = _fast_english_markers(
        entry,
        check_violation=(not has_cjk_v),
        check_goal=(not has_cjk_g),
        max_anchors=32,
    )
    if eng is not None:
        return (has_cjk_v or eng[0]), (has_cjk_g or eng[1])
    lowered = entry.lower()
    return (
        has_cjk_v or _lowered_has_violation(lowered),
        has_cjk_g or _lowered_has_goal(lowered),
    )


def _batch_joined_may_have_markers(
    joined_full: str,
    *,
    check_violation: bool = True,
    check_goal: bool = True,
) -> bool:
    if not joined_full or (not check_violation and not check_goal):
        return False
    if not joined_full.isascii():
        if check_violation and "違反限制" in joined_full:
            return True
        if check_goal and "達成目標" in joined_full:
            return True
    eng = _fast_english_markers(
        joined_full,
        check_violation=check_violation,
        check_goal=check_goal,
        max_anchors=1024,
    )
    if eng is None:
        return True
    return eng[0] or eng[1]


def _unique_non_sentinel_count(part: bytes) -> int:
    if not part:
        return 0
    bset = set(part)
    bset.discard(255)
    return len(bset)


def _count_cjk_chunks_on_nul_joined(
    texts: Sequence[str],
    joined_nul: str,
    cjk_chunks: Tuple[_CjkCharmapChunk, ...],
) -> Optional[List[int]]:
    n_items = len(texts)
    if joined_nul.count("\x00") != n_items - 1:
        return None
    if joined_nul.isascii():
        return [0] * n_items
    acc = [0] * n_items
    for cmap, _ in cjk_chunks:
        enc = codecs.charmap_encode(joined_nul, "ignore", cmap)[0]
        if enc:
            parts = enc.split(b"\x00")
            if len(parts) != n_items:
                return None
            for idx, part in enumerate(parts):
                if part:
                    acc[idx] += _unique_non_sentinel_count(part)
    return acc


def _count_batch_tokens_with_plan(
    texts: Sequence[str],
    plan: _TokenSetPlan,
) -> List[int]:
    n_items = len(texts)
    if n_items == 0:
        return []
    cjk_inline_orig, cjk_chunks_orig, padded_ascii, ascii_bset, other_tokens = (
        plan
    )
    cjk_hits_list: Optional[List[int]] = None
    eff_plan = plan
    if cjk_chunks_orig and not cjk_inline_orig and n_items >= 4:
        joined_nul = "\x00".join(texts)
        cjk_hits_list = _count_cjk_chunks_on_nul_joined(
            texts, joined_nul, cjk_chunks_orig
        )
        if cjk_hits_list is not None:
            eff_plan = ((), (), padded_ascii, ascii_bset, other_tokens)

    if eff_plan == ((), (), (), frozenset(), ()):
        return (
            cjk_hits_list
            if cjk_hits_list is not None
            else [0] * n_items
        )
    if cjk_hits_list is None:
        return [_count_exact_tokens_with_plan(t, eff_plan) for t in texts]
    return [
        cjk_hits_list[idx] + _count_exact_tokens_with_plan(texts[idx], eff_plan)
        for idx in range(n_items)
    ]


def _count_exact_tokens_with_plan(
    text_lower: str,
    plan: _TokenSetPlan,
) -> int:
    if not text_lower:
        return 0
    cjk_inline, cjk_chunks, padded_ascii, ascii_bset, other_tokens = plan
    hits = 0
    if (cjk_inline or cjk_chunks) and not text_lower.isascii():
        for ctok in cjk_inline:
            if ctok in text_lower:
                hits += 1
        for cmap, _ in cjk_chunks:
            enc = codecs.charmap_encode(text_lower, "ignore", cmap)[0]
            if enc:
                bset = set(enc)
                bset.discard(0)
                bset.discard(255)
                hits += len(bset)
    if padded_ascii:
        padded_text = (
            b" "
            + text_lower.encode("ascii", "replace").translate(
                _BYTES_NON_WORD_TO_SPACE
            )
            + b" "
        )
        for ptok in padded_ascii:
            if ptok in padded_text:
                hits += 1
    elif ascii_bset:
        hits += len(
            ascii_bset.intersection(
                text_lower.encode("ascii", "replace")
                .translate(_BYTES_NON_WORD_TO_SPACE)
                .split()
            )
        )
    if other_tokens:
        for otok in other_tokens:
            if _contains_exact_token(text_lower, otok):
                hits += 1
    return hits


def _matched_exact_tokens(
    text_lower: str,
    tokens: Tuple[str, ...],
) -> FrozenSet[str]:
    if not text_lower or not tokens:
        return frozenset()
    cjk_inline, cjk_chunks, padded_ascii, ascii_bset, other_tokens = (
        _compile_token_set_plan(tokens)
    )
    matched: Set[str] = set()
    if (cjk_inline or cjk_chunks) and not text_lower.isascii():
        for ctok in cjk_inline:
            if ctok in text_lower:
                matched.add(ctok)
        for cmap, chunk in cjk_chunks:
            enc = codecs.charmap_encode(text_lower, "ignore", cmap)[0]
            if enc:
                bset = set(enc)
                bset.discard(0)
                bset.discard(255)
                for b in bset:
                    matched.add(chunk[b - 1])
    if padded_ascii:
        padded_text = (
            b" "
            + text_lower.encode("ascii", "replace").translate(
                _BYTES_NON_WORD_TO_SPACE
            )
            + b" "
        )
        for ptok in padded_ascii:
            if ptok in padded_text:
                matched.add(ptok[1:-1].decode("ascii"))
    elif ascii_bset:
        for b_word in ascii_bset.intersection(
            text_lower.encode("ascii", "replace")
            .translate(_BYTES_NON_WORD_TO_SPACE)
            .split()
        ):
            matched.add(b_word.decode("ascii"))
    for otok in other_tokens:
        if _contains_exact_token(text_lower, otok):
            matched.add(otok)
    return frozenset(matched)


def _count_exact_tokens(
    text_lower: str,
    tokens: Union[Tuple[str, ...], FrozenSet[str], Sequence[str]],
) -> int:
    if not tokens or not text_lower:
        return 0
    cache_key: Union[Tuple[str, ...], FrozenSet[str]] = (
        tokens if isinstance(tokens, (tuple, frozenset)) else tuple(tokens)
    )
    return _count_exact_tokens_with_plan(
        text_lower, _compile_token_set_plan(cache_key)
    )


@functools.lru_cache(maxsize=512)
def _cached_fallback_score(score_val: float) -> ScoreResult:
    return ScoreResult(
        score=score_val,
        normalized_value=(score_val - 1.0) / 9.0,
        source="fallback",
        latency_ms=0.0,
        request_id="fallback-score",
    )


@functools.lru_cache(maxsize=2048)
def _tokenize_history_tuple(history: Tuple[str, ...]) -> FrozenSet[str]:
    if not history:
        return frozenset()
    if len(history) == 1:
        return _tokenize_text(history[0])
    if len(history) <= 64:
        return _tokenize_history_tuple(history[:-1]).union(_tokenize_text(history[-1]))
    acc: Set[str] = set()
    for entry in history:
        acc.update(_tokenize_text(entry))
    return frozenset(acc)


@functools.lru_cache(maxsize=4096)
def _classify_entry_markers(entry: str) -> Tuple[bool, bool]:
    return _entry_has_markers_fast(entry)


@functools.lru_cache(maxsize=2048)
def _classify_history_markers(history: Tuple[str, ...]) -> Tuple[bool, bool]:
    if not history:
        return False, False
    last_v, last_g = _classify_entry_markers(history[-1])
    if len(history) == 1 or (last_v and last_g):
        return last_v, last_g
    if len(history) <= 64:
        prev_v, prev_g = _classify_history_markers(history[:-1])
        return (last_v or prev_v), (last_g or prev_g)
    acc_v = last_v
    acc_g = last_g
    for entry in history[:-1]:
        ev, eg = _classify_entry_markers(entry)
        acc_v = acc_v or ev
        acc_g = acc_g or eg
        if acc_v and acc_g:
            break
    return acc_v, acc_g


@functools.lru_cache(maxsize=2048)
def _goal_overlap_with_prefix(
    goal: str,
    prefix: Tuple[str, ...],
) -> Tuple[int, FrozenSet[str], Tuple[str, ...]]:
    goal_tokens = _bounded_goal_tokens(goal)
    if not goal_tokens:
        return 0, frozenset(), ()
    if not prefix:
        return len(goal_tokens), frozenset(), goal_tokens
    if len(prefix) <= 64:
        goal_len, prev_matched, prev_rem = _goal_overlap_with_prefix(
            goal, prefix[:-1]
        )
        if not prev_rem:
            return goal_len, prev_matched, ()
        last_lower = prefix[-1][:HEURISTIC_STEP_CHAR_WINDOW].lower()
        newly_matched = _matched_exact_tokens(last_lower, prev_rem)
        if not newly_matched:
            return goal_len, prev_matched, prev_rem
        return (
            goal_len,
            prev_matched | newly_matched,
            tuple(tok for tok in prev_rem if tok not in newly_matched),
        )
    matched: Set[str] = set()
    remaining: Tuple[str, ...] = goal_tokens
    for entry in prefix:
        if not remaining:
            break
        entry_matched = _matched_exact_tokens(
            entry[:HEURISTIC_STEP_CHAR_WINDOW].lower(), remaining
        )
        if entry_matched:
            matched.update(entry_matched)
            remaining = tuple(
                tok for tok in remaining if tok not in entry_matched
            )
    return len(goal_tokens), frozenset(matched), remaining


def _history_has_marker(history: Sequence[str], markers: Tuple[str, ...]) -> bool:
    hist_tuple = history if isinstance(history, tuple) else tuple(history)
    if markers == _VIOLATION_MARKERS:
        return _classify_history_markers(hist_tuple)[0]
    if markers == _GOAL_MARKERS:
        return _classify_history_markers(hist_tuple)[1]
    for entry in hist_tuple:
        lowered = entry.lower()
        for marker in markers:
            if marker in lowered:
                return True
    return False


@runtime_checkable
class LocalEvaluatorProtocol(Protocol):
    """Protocol for offline deterministic or local lightweight fallback evaluators."""

    def choice(
        self,
        state: StateSnapshot,
        candidates: Sequence[Candidate],
        top_k: int,
    ) -> ChoiceResult:
        """Rank and prune Candidate Action items locally without remote System 1 I/O."""
        ...

    def noul(self, state: StateSnapshot) -> NoulResult:
        """Evaluate Early Stopping outcome locally without remote System 1 I/O."""
        ...

    def score(self, state: StateSnapshot) -> ScoreResult:
        """Evaluate Value Scoring on [1.0, 10.0] locally without remote System 1 I/O."""
        ...


class HeuristicRules:
    """Pure in-memory deterministic fallback evaluator implementing LocalEvaluatorProtocol.

    Uses full-text deterministic substring markers on history entries for Early Stopping
    and Value Scoring safety signals without semantic negation parsing, and evaluates
    goal-token overlap on bounded deterministic prefix windows (C8).
    """

    def __init__(
        self,
        *,
        viability_fail_threshold: float = 0.10,
        goal_reached_threshold: float = 0.90,
    ) -> None:
        v_fail, g_reach = _validate_thresholds(
            viability_fail_threshold, goal_reached_threshold
        )
        self._viability_fail_threshold = v_fail
        self._goal_reached_threshold = g_reach

    @property
    def viability_fail_threshold(self) -> float:
        """Configured viability failure probability threshold."""
        return self._viability_fail_threshold

    @property
    def goal_reached_threshold(self) -> float:
        """Configured goal completion probability threshold."""
        return self._goal_reached_threshold

    @classmethod
    def from_config(cls, config: EngineConfig) -> HeuristicRules:
        """Construct HeuristicRules initialized from validated EngineConfig thresholds."""
        if not isinstance(config, EngineConfig):
            raise ContractViolation("config must be an EngineConfig instance")
        return cls(
            viability_fail_threshold=config.early_stopping.viability_fail_threshold,
            goal_reached_threshold=config.early_stopping.goal_reached_threshold,
        )

    def _choice_fast(
        self,
        valid_state: StateSnapshot,
        cand_tuple: Tuple[Candidate, ...],
        valid_k: int,
    ) -> ChoiceResult:
        goal_tokens = _bounded_goal_tokens(valid_state.goal)
        goal_plan = _compile_token_set_plan(goal_tokens) if goal_tokens else None
        if goal_plan is not None:
            needs_lower = bool(goal_plan[2] or goal_plan[3] or goal_plan[4])
            if needs_lower:
                combined_texts: List[str] = [
                    (
                        f"{cand.action_id} {cand.description[:HEURISTIC_STEP_CHAR_WINDOW]}".lower()
                        if cand.description
                        else cand.action_id.lower()
                    )
                    for cand in cand_tuple
                ]
            else:
                combined_texts = [
                    (
                        f"{cand.action_id} {cand.description[:HEURISTIC_STEP_CHAR_WINDOW]}"
                        if cand.description
                        else cand.action_id
                    )
                    for cand in cand_tuple
                ]
            overlaps: Optional[List[int]] = _count_batch_tokens_with_plan(
                combined_texts,
                goal_plan,
            )
        else:
            overlaps = None

        raw_weights: Dict[str, float] = {}
        for idx, cand in enumerate(cand_tuple):
            overlap = overlaps[idx] if overlaps is not None else 0
            base_weight = (
                1.0
                if cand.probability is None
                else (0.1 + float(cand.probability))
            )
            raw_weights[cand.action_id] = base_weight + 0.25 * float(overlap)

        total_weight = sum(raw_weights.values())
        probs: Dict[str, float] = {
            cand.action_id: raw_weights[cand.action_id] / total_weight
            for cand in cand_tuple
        }

        keep = min(len(cand_tuple), valid_k)
        index_map: Dict[str, int] = {
            cand.action_id: idx for idx, cand in enumerate(cand_tuple)
        }
        ranked_list = sorted(
            (cand.action_id for cand in cand_tuple),
            key=lambda cid: (-probs[cid], index_map[cid]),
        )[:keep]
        ranked_top_k = tuple(ranked_list)

        return ChoiceResult(
            probabilities=dict(probs),
            ranked_top_k=ranked_top_k,
            selected_choice=ranked_top_k[0],
            source="fallback",
            latency_ms=0.0,
            request_id="fallback-choice",
        )

    def choice(
        self,
        state: StateSnapshot,
        candidates: Sequence[Candidate],
        top_k: int,
    ) -> ChoiceResult:
        """Deterministically rank and retain min(M, top_k) candidates with source='fallback'."""
        valid_state = _require_state_snapshot(state)
        cand_tuple, valid_k = _validate_candidates_and_top_k(candidates, top_k)
        return self._choice_fast(valid_state, cand_tuple, valid_k)

    def _noul_fast(self, valid_state: StateSnapshot) -> NoulResult:
        hist_tuple = (
            valid_state.history
            if isinstance(valid_state.history, tuple)
            else tuple(valid_state.history)
        )
        if not hist_tuple:
            has_violation, has_goal = False, False
        else:
            prev_v, prev_g = _classify_history_markers(hist_tuple[:-1])
            if prev_v and prev_g:
                has_violation, has_goal = True, True
            else:
                tail_v, tail_g = _entry_has_markers_fast(hist_tuple[-1])
                has_violation = prev_v or tail_v
                has_goal = prev_g or tail_g

        v_prob = 0.02 if has_violation else 0.95
        g_prob = 0.96 if has_goal else 0.25

        if v_prob <= self._viability_fail_threshold:
            outcome = "constraint_violated"
            early_stop = True
        elif g_prob >= self._goal_reached_threshold:
            outcome = "goal_reached"
            early_stop = True
        else:
            outcome = "continue"
            early_stop = False

        applied_thresholds: Dict[str, float] = {
            "viability_fail_threshold": self._viability_fail_threshold,
            "goal_reached_threshold": self._goal_reached_threshold,
        }
        return NoulResult(
            viability_probability=v_prob,
            goal_probability=g_prob,
            outcome=outcome,
            early_stop=early_stop,
            applied_thresholds=applied_thresholds,
            source="fallback",
            latency_ms=0.0,
            request_id="fallback-noul",
        )

    def noul(self, state: StateSnapshot) -> NoulResult:
        """Deterministically evaluate Early Stopping tri-state outcome with source='fallback'."""
        valid_state = _require_state_snapshot(state)
        return self._noul_fast(valid_state)

    def _score_fast(self, valid_state: StateSnapshot) -> ScoreResult:
        hist_tuple = (
            valid_state.history
            if isinstance(valid_state.history, tuple)
            else tuple(valid_state.history)
        )
        if not hist_tuple:
            return _cached_fallback_score(5.5)
        prefix = hist_tuple[:-1]
        prev_v, prev_g = _classify_history_markers(prefix)
        if prev_v:
            return _cached_fallback_score(1.0)
        tail_raw = hist_tuple[-1]
        tail_v, tail_g = _entry_has_markers_fast(tail_raw)
        if tail_v:
            return _cached_fallback_score(1.0)
        if prev_g or tail_g:
            return _cached_fallback_score(10.0)
        goal_len, prefix_matched, remaining_goal = _goal_overlap_with_prefix(
            valid_state.goal, prefix
        )
        if goal_len == 0:
            overlap_ratio = 0.0
        elif not remaining_goal:
            overlap_ratio = 1.0
        else:
            tail_window_lower = tail_raw[:HEURISTIC_STEP_CHAR_WINDOW].lower()
            tail_hits = _count_exact_tokens(tail_window_lower, remaining_goal)
            overlap_ratio = float(len(prefix_matched) + tail_hits) / float(goal_len)
        step_bonus = min(2.0, 0.5 * float(len(hist_tuple)))
        goal_bonus = 2.0 * overlap_ratio
        score_val = min(
            10.0,
            max(1.0, round(5.5 + step_bonus + goal_bonus, 4)),
        )
        return _cached_fallback_score(score_val)

    def _noul_and_score_fast(
        self,
        valid_state: StateSnapshot,
    ) -> Tuple[NoulResult, Optional[ScoreResult]]:
        hist_tuple = (
            valid_state.history
            if isinstance(valid_state.history, tuple)
            else tuple(valid_state.history)
        )
        if not hist_tuple:
            has_violation = False
            has_goal = False
        else:
            prefix = hist_tuple[:-1]
            prev_v, prev_g = _classify_history_markers(prefix)
            if prev_v and prev_g:
                has_violation = True
                has_goal = True
            else:
                tail_v, tail_g = _entry_has_markers_fast(hist_tuple[-1])
                has_violation = prev_v or tail_v
                has_goal = prev_g or tail_g

        v_prob = 0.02 if has_violation else 0.95
        g_prob = 0.96 if has_goal else 0.25
        if v_prob <= self._viability_fail_threshold:
            outcome = "constraint_violated"
            early_stop = True
        elif g_prob >= self._goal_reached_threshold:
            outcome = "goal_reached"
            early_stop = True
        else:
            outcome = "continue"
            early_stop = False

        nr = NoulResult(
            viability_probability=v_prob,
            goal_probability=g_prob,
            outcome=outcome,
            early_stop=early_stop,
            applied_thresholds={
                "viability_fail_threshold": self._viability_fail_threshold,
                "goal_reached_threshold": self._goal_reached_threshold,
            },
            source="fallback",
            latency_ms=0.0,
            request_id="fallback-noul",
        )
        if outcome != "continue":
            return nr, None

        if has_violation:
            return nr, _cached_fallback_score(1.0)
        if has_goal:
            return nr, _cached_fallback_score(10.0)
        if not hist_tuple:
            return nr, _cached_fallback_score(5.5)

        goal_len, prefix_matched, remaining_goal = _goal_overlap_with_prefix(
            valid_state.goal, hist_tuple[:-1]
        )
        if goal_len == 0:
            overlap_ratio = 0.0
        elif not remaining_goal:
            overlap_ratio = 1.0
        else:
            tail_window_lower = (
                hist_tuple[-1][:HEURISTIC_STEP_CHAR_WINDOW].lower()
            )
            tail_hits = _count_exact_tokens(tail_window_lower, remaining_goal)
            overlap_ratio = float(len(prefix_matched) + tail_hits) / float(goal_len)
        step_bonus = min(2.0, 0.5 * float(len(hist_tuple)))
        goal_bonus = 2.0 * overlap_ratio
        score_val = min(
            10.0,
            max(1.0, round(5.5 + step_bonus + goal_bonus, 4)),
        )
        return nr, _cached_fallback_score(score_val)

    def _evaluate_default_siblings_fast(
        self,
        parent_goal: str,
        parent_hist: Tuple[str, ...],
        retained_snapshots: Sequence[Tuple[str, StateSnapshot]],
        noul_results: Sequence[Optional[NoulResult]],
    ) -> Tuple[List[NoulResult], Dict[int, ScoreResult]]:
        prev_v, prev_g = _classify_history_markers(parent_hist)
        goal_len, prefix_matched, remaining_goal = _goal_overlap_with_prefix(
            parent_goal, parent_hist
        )
        prefix_matched_count = len(prefix_matched)
        rem_plan = (
            _compile_token_set_plan(remaining_goal) if remaining_goal else None
        )
        step_bonus = min(2.0, 0.5 * float(len(parent_hist) + 1))
        v_fail = self._viability_fail_threshold
        g_reach = self._goal_reached_threshold

        resolved_nouls: List[NoulResult] = []
        score_by_idx: Dict[int, ScoreResult] = {}
        pending_score_indices: List[int] = []
        pending_tail_windows: List[str] = []
        needs_lower = bool(
            rem_plan is not None
            and (rem_plan[2] or rem_plan[3] or rem_plan[4])
        )
        applied_thresholds = {
            "viability_fail_threshold": v_fail,
            "goal_reached_threshold": g_reach,
        }

        missing_indices: List[int] = [
            idx
            for idx in range(len(retained_snapshots))
            if noul_results[idx] is None
        ]
        use_markerless_batch = False
        if len(missing_indices) >= 8 and not (prev_v and prev_g):
            joined_full = "\x00".join(
                retained_snapshots[idx][1].history[-1]
                for idx in missing_indices
            )
            use_markerless_batch = not _batch_joined_may_have_markers(
                joined_full,
                check_violation=(not prev_v),
                check_goal=(not prev_g),
            )

        if use_markerless_batch:
            v_prob = 0.02 if prev_v else 0.95
            g_prob = 0.96 if prev_g else 0.25
            if v_prob <= v_fail:
                outcome = "constraint_violated"
                early_stop = True
            elif g_prob >= g_reach:
                outcome = "goal_reached"
                early_stop = True
            else:
                outcome = "continue"
                early_stop = False

            const_sr: Optional[ScoreResult] = None
            if outcome == "continue":
                if prev_v:
                    const_sr = _cached_fallback_score(1.0)
                elif prev_g:
                    const_sr = _cached_fallback_score(10.0)
                elif goal_len == 0:
                    const_sr = _cached_fallback_score(
                        min(10.0, max(1.0, round(5.5 + step_bonus, 4)))
                    )
                elif rem_plan is None:
                    const_sr = _cached_fallback_score(
                        min(10.0, max(1.0, round(5.5 + step_bonus + 2.0, 4)))
                    )

            for idx, (_, child_snap) in enumerate(retained_snapshots):
                existing_nr = noul_results[idx]
                if existing_nr is not None:
                    resolved_nouls.append(existing_nr)
                    continue
                resolved_nouls.append(
                    NoulResult(
                        viability_probability=v_prob,
                        goal_probability=g_prob,
                        outcome=outcome,
                        early_stop=early_stop,
                        applied_thresholds=dict(applied_thresholds),
                        source="fallback",
                        latency_ms=0.0,
                        request_id="fallback-noul",
                    )
                )
                if outcome != "continue":
                    continue
                if const_sr is not None:
                    score_by_idx[idx] = const_sr
                else:
                    win_raw = child_snap.history[-1][
                        :HEURISTIC_STEP_CHAR_WINDOW
                    ]
                    pending_score_indices.append(idx)
                    pending_tail_windows.append(
                        win_raw.lower() if needs_lower else win_raw
                    )
        else:
            for idx, (_, child_snap) in enumerate(retained_snapshots):
                existing_nr = noul_results[idx]
                if existing_nr is not None:
                    resolved_nouls.append(existing_nr)
                    continue

                if prev_v and prev_g:
                    has_violation = True
                    has_goal = True
                else:
                    tail_v, tail_g = _entry_has_markers_fast(
                        child_snap.history[-1]
                    )
                    has_violation = prev_v or tail_v
                    has_goal = prev_g or tail_g

                v_prob = 0.02 if has_violation else 0.95
                g_prob = 0.96 if has_goal else 0.25
                if v_prob <= v_fail:
                    outcome = "constraint_violated"
                    early_stop = True
                elif g_prob >= g_reach:
                    outcome = "goal_reached"
                    early_stop = True
                else:
                    outcome = "continue"
                    early_stop = False

                nr = NoulResult(
                    viability_probability=v_prob,
                    goal_probability=g_prob,
                    outcome=outcome,
                    early_stop=early_stop,
                    applied_thresholds=dict(applied_thresholds),
                    source="fallback",
                    latency_ms=0.0,
                    request_id="fallback-noul",
                )
                resolved_nouls.append(nr)
                if outcome != "continue":
                    continue

                if has_violation:
                    score_by_idx[idx] = _cached_fallback_score(1.0)
                elif has_goal:
                    score_by_idx[idx] = _cached_fallback_score(10.0)
                elif goal_len == 0:
                    score_val = min(
                        10.0, max(1.0, round(5.5 + step_bonus, 4))
                    )
                    score_by_idx[idx] = _cached_fallback_score(score_val)
                elif rem_plan is None:
                    score_val = min(
                        10.0, max(1.0, round(5.5 + step_bonus + 2.0, 4))
                    )
                    score_by_idx[idx] = _cached_fallback_score(score_val)
                else:
                    win_raw = child_snap.history[-1][
                        :HEURISTIC_STEP_CHAR_WINDOW
                    ]
                    pending_score_indices.append(idx)
                    pending_tail_windows.append(
                        win_raw.lower() if needs_lower else win_raw
                    )

        if pending_score_indices and rem_plan is not None:
            batch_hits = _count_batch_tokens_with_plan(
                pending_tail_windows,
                rem_plan,
            )
            inv_goal_len = 1.0 / float(goal_len)
            for pos, p_idx in enumerate(pending_score_indices):
                overlap_ratio = (
                    float(prefix_matched_count + batch_hits[pos])
                    * inv_goal_len
                )
                score_val = min(
                    10.0,
                    max(
                        1.0,
                        round(5.5 + step_bonus + 2.0 * overlap_ratio, 4),
                    ),
                )
                score_by_idx[p_idx] = _cached_fallback_score(score_val)
        return resolved_nouls, score_by_idx

    def score(self, state: StateSnapshot) -> ScoreResult:
        """Deterministically evaluate Value Scoring in [1.0, 10.0] with source='fallback'."""
        valid_state = _require_state_snapshot(state)
        return self._score_fast(valid_state)


def _normalize_fallback_choice(
    raw: Any,
    cand_tuple: Tuple[Candidate, ...],
    top_k: int,
) -> ChoiceResult:
    if not isinstance(raw, ChoiceResult):
        raise ContractViolation("local_evaluator.choice must return ChoiceResult")
    if not isinstance(raw.probabilities, Mapping):
        raise ContractViolation("ChoiceResult.probabilities must be a mapping")
    expected_ids = {c.action_id for c in cand_tuple}
    if set(raw.probabilities.keys()) != expected_ids:
        raise ContractViolation("ChoiceResult.probabilities keys mismatch candidates")

    clean_probs: Dict[str, float] = {
        c.action_id: _require_unit_prob(
            raw.probabilities[c.action_id], f"probabilities[{c.action_id!r}]"
        )
        for c in cand_tuple
    }
    keep = min(len(cand_tuple), top_k)
    if (
        isinstance(raw.ranked_top_k, (str, bytes, bytearray))
        or not isinstance(raw.ranked_top_k, Sequence)
        or len(raw.ranked_top_k) != keep
    ):
        raise ContractViolation("ChoiceResult.ranked_top_k length mismatch")

    ranked_ids: List[str] = []
    seen_ranked: Set[str] = set()
    for item in raw.ranked_top_k:
        if not isinstance(item, str) or item not in expected_ids or item in seen_ranked:
            raise ContractViolation("ChoiceResult.ranked_top_k contains invalid action_id")
        seen_ranked.add(item)
        ranked_ids.append(item)
    ranked_tuple = tuple(ranked_ids)

    if not isinstance(raw.selected_choice, str) or raw.selected_choice != ranked_tuple[0]:
        raise ContractViolation("ChoiceResult.selected_choice must equal ranked_top_k[0]")
    index_map = {c.action_id: idx for idx, c in enumerate(cand_tuple)}
    expected_ranked = tuple(
        sorted(
            (c.action_id for c in cand_tuple),
            key=lambda cid: (-clean_probs[cid], index_map[cid]),
        )[:keep]
    )
    if ranked_tuple != expected_ranked:
        raise ContractViolation(
            "ChoiceResult.ranked_top_k violates descending probability or candidate-index tie-breaking"
        )
    latency_val = _require_finite_float(raw.latency_ms, "latency_ms")
    if latency_val < 0.0:
        raise ContractViolation("ChoiceResult.latency_ms must be >= 0.0")
    req_id = raw.request_id if isinstance(raw.request_id, str) else "fallback-choice"

    return ChoiceResult(
        probabilities=clean_probs,
        ranked_top_k=ranked_tuple,
        selected_choice=ranked_tuple[0],
        source="fallback",
        latency_ms=latency_val,
        request_id=req_id,
    )


def _normalize_fallback_noul(
    raw: Any,
    *,
    expected_thresholds: Optional[Tuple[float, float]] = None,
) -> NoulResult:
    if not isinstance(raw, NoulResult):
        raise ContractViolation("local_evaluator.noul must return NoulResult")
    v_prob = _require_unit_prob(raw.viability_probability, "viability_probability")
    g_prob = _require_unit_prob(raw.goal_probability, "goal_probability")
    if not isinstance(raw.outcome, str) or raw.outcome not in _VALID_NOUL_OUTCOMES:
        raise ContractViolation(f"Invalid NoulResult.outcome: {raw.outcome!r}")
    if not isinstance(raw.early_stop, bool):
        raise ContractViolation("NoulResult.early_stop must be a bool")
    if not isinstance(raw.applied_thresholds, Mapping):
        raise ContractViolation("NoulResult.applied_thresholds must be a mapping")
    if (
        "viability_fail_threshold" not in raw.applied_thresholds
        or "goal_reached_threshold" not in raw.applied_thresholds
    ):
        raise ContractViolation("NoulResult.applied_thresholds missing required keys")
    v_fail, g_reach = _validate_thresholds(
        raw.applied_thresholds["viability_fail_threshold"],
        raw.applied_thresholds["goal_reached_threshold"],
    )
    if v_prob <= v_fail:
        expected_outcome = "constraint_violated"
    elif g_prob >= g_reach:
        expected_outcome = "goal_reached"
    else:
        expected_outcome = "continue"
    expected_early = expected_outcome != "continue"
    if raw.outcome != expected_outcome or raw.early_stop != expected_early:
        raise ContractViolation(
            f"NoulResult(outcome={raw.outcome!r}, early_stop={raw.early_stop!r}) "
            f"disagrees with applied_thresholds tri-state adjudication "
            f"({expected_outcome!r}, {expected_early!r})"
        )
    if expected_thresholds is not None:
        cfg_v_fail, cfg_g_reach = _validate_thresholds(
            expected_thresholds[0], expected_thresholds[1]
        )
        if v_prob <= cfg_v_fail:
            cfg_outcome = "constraint_violated"
        elif g_prob >= cfg_g_reach:
            cfg_outcome = "goal_reached"
        else:
            cfg_outcome = "continue"
        cfg_early = cfg_outcome != "continue"
        if raw.outcome != cfg_outcome or raw.early_stop != cfg_early:
            raise ContractViolation(
                "NoulResult disagrees with configured engine early_stopping thresholds"
            )
    latency_val = _require_finite_float(raw.latency_ms, "latency_ms")
    if latency_val < 0.0:
        raise ContractViolation("NoulResult.latency_ms must be >= 0.0")
    req_id = raw.request_id if isinstance(raw.request_id, str) else "fallback-noul"

    return NoulResult(
        viability_probability=v_prob,
        goal_probability=g_prob,
        outcome=expected_outcome,
        early_stop=expected_early,
        applied_thresholds={
            "viability_fail_threshold": v_fail,
            "goal_reached_threshold": g_reach,
        },
        source="fallback",
        latency_ms=latency_val,
        request_id=req_id,
    )


def _normalize_fallback_score(raw: Any) -> ScoreResult:
    if not isinstance(raw, ScoreResult):
        raise ContractViolation("local_evaluator.score must return ScoreResult")
    score_val = _require_score_bounds(raw.score, "score")
    norm_val = _require_unit_prob(raw.normalized_value, "normalized_value")
    expected_norm = (score_val - 1.0) / 9.0
    if abs(norm_val - expected_norm) > 1e-6:
        raise ContractViolation(
            "ScoreResult.normalized_value does not match linear (score - 1.0) / 9.0 mapping"
        )
    latency_val = _require_finite_float(raw.latency_ms, "latency_ms")
    if latency_val < 0.0:
        raise ContractViolation("ScoreResult.latency_ms must be >= 0.0")
    req_id = raw.request_id if isinstance(raw.request_id, str) else "fallback-score"

    return ScoreResult(
        score=score_val,
        normalized_value=expected_norm,
        source="fallback",
        latency_ms=latency_val,
        request_id=req_id,
    )


class FallbackEvaluator:
    """Contract-enforcing fallback wrapper delegating to an injected LocalEvaluatorProtocol."""

    def __init__(
        self,
        local_evaluator: LocalEvaluatorProtocol,
        *,
        heuristic_rules: Optional[HeuristicRules] = None,
    ) -> None:
        if not isinstance(local_evaluator, LocalEvaluatorProtocol):
            raise ConfigError(
                "local_evaluator must implement LocalEvaluatorProtocol (choice, noul, score)"
            )
        if heuristic_rules is not None and not isinstance(
            heuristic_rules, HeuristicRules
        ):
            raise ContractViolation(
                "heuristic_rules must be a HeuristicRules instance or None"
            )
        self._local_evaluator = local_evaluator
        self._heuristic_rules = (
            HeuristicRules() if heuristic_rules is None else heuristic_rules
        )
        self._is_builtin_heuristic_rules = (
            type(self._heuristic_rules) is HeuristicRules
        )
        try:
            raw_v = self._heuristic_rules.viability_fail_threshold
            raw_g = self._heuristic_rules.goal_reached_threshold
        except Exception as exc:
            raise ContractViolation(
                "heuristic_rules must expose valid early_stopping thresholds"
            ) from exc
        self._expected_thresholds = _validate_thresholds(raw_v, raw_g)

    def choice(
        self,
        state: StateSnapshot,
        candidates: Sequence[Candidate],
        top_k: int,
    ) -> ChoiceResult:
        """Delegate Choice to local_evaluator with contract checks and HeuristicRules safety net."""
        valid_state = _require_state_snapshot(state)
        cand_tuple, valid_k = _validate_candidates_and_top_k(candidates, top_k)
        try:
            raw = self._local_evaluator.choice(valid_state, cand_tuple, valid_k)
            return _normalize_fallback_choice(raw, cand_tuple, valid_k)
        except Exception:
            if self._is_builtin_heuristic_rules:
                return self._heuristic_rules._choice_fast(
                    valid_state, cand_tuple, valid_k
                )
            return _normalize_fallback_choice(
                self._heuristic_rules.choice(valid_state, cand_tuple, valid_k),
                cand_tuple,
                valid_k,
            )

    def noul(self, state: StateSnapshot) -> NoulResult:
        """Delegate Noul to local_evaluator with contract checks and HeuristicRules safety net."""
        valid_state = _require_state_snapshot(state)
        try:
            raw = self._local_evaluator.noul(valid_state)
            return _normalize_fallback_noul(
                raw,
                expected_thresholds=self._expected_thresholds,
            )
        except Exception:
            if self._is_builtin_heuristic_rules:
                return self._heuristic_rules._noul_fast(valid_state)
            return _normalize_fallback_noul(
                self._heuristic_rules.noul(valid_state),
                expected_thresholds=self._expected_thresholds,
            )

    def score(self, state: StateSnapshot) -> ScoreResult:
        """Delegate Score to local_evaluator with contract checks and HeuristicRules safety net."""
        valid_state = _require_state_snapshot(state)
        try:
            raw = self._local_evaluator.score(valid_state)
            return _normalize_fallback_score(raw)
        except Exception:
            if self._is_builtin_heuristic_rules:
                return self._heuristic_rules._score_fast(valid_state)
            return _normalize_fallback_score(
                self._heuristic_rules.score(valid_state)
            )


def resolve_fallback_evaluator(
    strategy: str,
    *,
    local_evaluator: Optional[LocalEvaluatorProtocol] = None,
    heuristic_rules: Optional[HeuristicRules] = None,
) -> LocalEvaluatorProtocol:
    """Resolve the active LocalEvaluatorProtocol according to fallback.strategy."""
    if not isinstance(strategy, str) or strategy not in VALID_FALLBACK_STRATEGIES:
        raise ConfigError(f"Unsupported fallback strategy: {strategy!r}")
    if heuristic_rules is not None and not isinstance(heuristic_rules, HeuristicRules):
        raise ContractViolation(
            "heuristic_rules must be a HeuristicRules instance or None"
        )
    rules = HeuristicRules() if heuristic_rules is None else heuristic_rules
    if strategy == FALLBACK_HEURISTIC_RULES:
        return rules
    if local_evaluator is None:
        raise ConfigError(
            "fallback.strategy='local_lightweight_model' requires a local_evaluator instance"
        )
    return FallbackEvaluator(local_evaluator, heuristic_rules=rules)
