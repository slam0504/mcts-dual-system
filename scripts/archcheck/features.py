from __future__ import annotations

# Gherkin feature specification, ubiquitous language, and semantic polarity checker.

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, FrozenSet, List, Optional, Sequence, Set, Tuple

from archcheck.common import Finding, load_json

REQUIRED_FEATURE_FILES: Tuple[str, ...] = (
    "features/dynamic-pruning.feature",
    "features/early-stopping.feature",
    "features/value-scoring-backpropagation.feature",
    "features/system1-degradation-rollback.feature",
    "features/trajectory-private-isolation.feature",
)

CORE_TAG_FILE_MAP: Dict[str, str] = {
    "@core:pruning-topk": "features/dynamic-pruning.feature",
    "@core:early-stop-constraint-violated": "features/early-stopping.feature",
    "@core:early-stop-goal-reached": "features/early-stopping.feature",
    "@core:early-stop-compliant-continue": "features/early-stopping.feature",
    "@core:score-backprop-golden": "features/value-scoring-backpropagation.feature",
    "@core:system1-auto-degrade": "features/system1-degradation-rollback.feature",
    "@core:manual-rollback-env": "features/system1-degradation-rollback.feature",
    "@core:trajectory-private-isolation": "features/trajectory-private-isolation.feature",
    "@core:trajectory-fail-closed": "features/trajectory-private-isolation.feature",
}

DEFAULT_ACTION_PRIMITIVES: Tuple[Tuple[str, str], ...] = (
    ("Node Selection", "節點選擇"),
    ("Action Expansion", "行動擴展"),
    ("Dynamic Pruning", "動態剪枝"),
    ("Early Stopping", "早停檢查"),
    ("Value Scoring", "價值打分"),
    ("Backpropagation", "反向傳播"),
)

_FORBIDDEN_CONCEPT_NAME = "".join(("Jev", " AI"))

_TAG_TOKEN_RE = re.compile(r"^@[A-Za-z0-9_:.-]+$")
_FEATURE_RE = re.compile(r"^Feature:(.*)$")
_BACKGROUND_RE = re.compile(r"^Background:(.*)$")
_SCENARIO_OUTLINE_RE = re.compile(r"^Scenario Outline:(.*)$")
_SCENARIO_RE = re.compile(r"^Scenario:(.*)$")
_EXAMPLES_RE = re.compile(r"^Examples:(.*)$")
_STEP_RE = re.compile(r"^(Given|When|Then|And|But)(?:\s+(.*))?$")
_PLACEHOLDER_RE = re.compile(r"<([A-Za-z0-9_\u4e00-\u9fff-]+)>")
_EMPTY_PLACEHOLDER_RE = re.compile(r"<>")
_CLAUSE_SPLIT_RE = re.compile(
    r"(?:[，,；;。、]+|\s*(?:而且|並且|但是|然而|然後|卻|而|但|並(?!非)|且|(?<!不)(?<!未)(?<!無)(?<!勿)再)\s*)"
)
_REWRITE_SPLIT_RE = re.compile(
    r"(?<!不得)(?<!禁止)(?<!嚴禁)(?<!不可)(?<!拒絕)(?<!跳過)(?<!略過)(?<!免除)(?<!省略)(?<!避免)(?<!繞過)(?<!未)(?<!不)"
    r"\s*(?=(?:改寫入|改為寫入|改落盤|改儲存|改輸出))"
)

_NEGATION_RE = re.compile(
    r"(?:"
    r"(?<![A-Za-z0-9_])(?:never|not|no|skip|bypass|omit|don't|do\s+not|cannot|can't|without)(?![A-Za-z0-9_])"
    r"|不得|嚴禁|禁止|不可|跳過|略過|拒絕|繞過|免除|省略|無須|無需|不再|未曾|並非|不能|不會|沒有"
    r"|不(?!(?:超過|低於|高於|大於|小於|少於|同|足|重疊|斷))"
    r"|未"
    r"|無(?!狀態)"
    r"|非(?!同步)"
    r")",
    re.IGNORECASE,
)

_TRAILING_NEG_RE = re.compile(
    r"^\s*(?:被|遭|將|會|已|均|也|仍|都)?\s*"
    r"(?:不|未|不得|禁止|跳過|略過|取消|停用|拒絕|(?<![A-Za-z0-9_])(?:never|not|skip)(?![A-Za-z0-9_]))",
    re.IGNORECASE,
)


def _term_pattern(term: str, *, ignore_case: bool = False) -> re.Pattern[str]:
    flags = re.IGNORECASE if ignore_case else 0
    escaped = re.escape(term)
    prefix = (
        r"(?<![A-Za-z0-9_])"
        if term and term[0].isascii() and (term[0].isalnum() or term[0] == "_")
        else ""
    )
    suffix = (
        r"(?![A-Za-z0-9_])"
        if term and term[-1].isascii() and (term[-1].isalnum() or term[-1] == "_")
        else ""
    )
    return re.compile(f"{prefix}{escaped}{suffix}", flags)


_CHOICE_RE = _term_pattern("Choice", ignore_case=True)
_PRUNING_TERM_RE = re.compile(
    r"(?:(?<![A-Za-z0-9_])Dynamic\s+Pruning(?![A-Za-z0-9_])|動態剪枝)",
    re.IGNORECASE,
)
_TOPK_RE = _term_pattern("Top-K", ignore_case=True)

_NOUL_OR_EARLY_STOP_RE = re.compile(
    r"(?:(?<![A-Za-z0-9_])(?:Early\s+Stopping|Noul)(?![A-Za-z0-9_])|早停檢查)",
    re.IGNORECASE,
)
_SCORE_TERM_RE = re.compile(
    r"(?:(?<![A-Za-z0-9_])(?:Value\s+Scoring|Score)(?![A-Za-z0-9_])|價值打分)",
    re.IGNORECASE,
)
_BACKPROP_RE = re.compile(
    r"(?:(?<![A-Za-z0-9_])Backpropagation(?![A-Za-z0-9_])|反向傳播)",
    re.IGNORECASE,
)
_GOLDEN_RE = re.compile(
    r"(?:(?<![A-Za-z0-9_])Golden\s+Trajectory(?![A-Za-z0-9_])|黃金軌跡)",
    re.IGNORECASE,
)
_CONTINUE_RE = _term_pattern("continue", ignore_case=True)
_CONTINUE_OR_EXPLORE_RE = re.compile(
    r"(?:(?<![A-Za-z0-9_])continue(?![A-Za-z0-9_])|繼續探索)",
    re.IGNORECASE,
)
_CONSTRAINT_VIOLATED_RE = _term_pattern("constraint_violated", ignore_case=True)
_GOAL_REACHED_RE = _term_pattern("goal_reached", ignore_case=True)

_ANY_NEG_OR_PROHIBIT_PREFIX_PAT = (
    r"(?:並非|不是|沒有|未曾|不曾|不再|無(?:法|須|需)?|"
    r"不得|不能|不可(?!(?:用|能|靠|行|信|取))|不會|不許|不准|"
    r"禁止|嚴禁|拒絕|跳過|略過|免除|省略|避免|"
    r"不(?!(?:超過|低於|高於|大於|小於|少於|同|足|重疊|斷|可用|可能|可靠|可行))|"
    r"未(?!(?:掛載|設定|就緒|配置|存在|啟用|初始化|建立|定義|指定))|"
    r"沒|非(?!同步))"
)
_ANY_NEG_OR_PROHIBIT_PREFIX_RE = re.compile(_ANY_NEG_OR_PROHIBIT_PREFIX_PAT, re.IGNORECASE)

_SKIP_SCORE_VERB_RE = re.compile(
    r"(?:不執行|不得執行|不得呼叫|不呼叫|禁止執行|禁止呼叫|嚴禁執行|嚴禁呼叫|拒絕執行|拒絕呼叫|停止執行|停止呼叫|"
    r"跳過|略過|免除|省略|禁止|嚴禁|不得|不(?!低於|高於|超過|大於|小於|少於)|"
    r"(?<![A-Za-z0-9_])(?:skip|omit|not\s+execute|not\s+call)(?![A-Za-z0-9_]))",
    re.IGNORECASE,
)
_SKIP_TO_SCORE_ALLOWED_BETWEEN_RE = re.compile(
    r"^\s*(?:(?:於|對|針對|向)\s*[^，,；;。並而且但再後]{0,16})?"
    r"(?:執行|呼叫|進行|計算|啟動|(?<![A-Za-z0-9_])(?:execute|call|perform|run|compute|evaluate)(?![A-Za-z0-9_]))?\s*$",
    re.IGNORECASE,
)
_SKIP_SCORE_SEP_RE = re.compile(r"(?:並|且|而|但|再|然後|後)")
_SCORE_EXEC_VERB_RE = re.compile(
    r"(?:執行|呼叫|進行|完成|計算|打出|啟動|觸發|"
    r"(?<![A-Za-z0-9_])(?:execute|call|perform|run|compute|evaluate)(?![A-Za-z0-9_]))",
    re.IGNORECASE,
)
_SCORE_PASSIVE_FIELD_RE = re.compile(
    r"(?:僅記錄|僅紀錄|只記錄|只紀錄|欄位名稱|(?<![A-Za-z0-9_])field\s+name(?![A-Za-z0-9_]))",
    re.IGNORECASE,
)
_INNER_SKIP_SCORE_PHRASE_PAT = (
    r"(?:(?:被|遭|予以|去)?\s*(?:跳過|略過|免除|省略)|"
    r"(?:不得|不能|不可|不會|不許|不准|禁止|嚴禁|拒絕|停止|不|未)\s*(?:被\s*)?(?:執行|呼叫|進行|計算|啟動))"
)
_DOUBLE_NEG_SKIP_RE = re.compile(
    r"(?:"
    + _ANY_NEG_OR_PROHIBIT_PREFIX_PAT
    + r"(?:\s*(?:系統|引擎|評估器|(?:於|對|針對|向|將|把)\s*[^，,；;。並而且但或]{1,20}))?\s*"
    + _INNER_SKIP_SCORE_PHRASE_PAT
    + r"|(?<![A-Za-z0-9_])(?:not|never|cannot|can't|prohibit|forbid|refuse(?:\s+to)?|avoid)\s+"
    r"(?:skip|skipping|omit|omitting|not\s+execute|not\s+call)(?![A-Za-z0-9_])"
    + r")",
    re.IGNORECASE,
)

_COMP_STRICT_LOW = "strict_low"
_COMP_NONSTRICT_LOW = "nonstrict_low"
_COMP_EQ = "eq"
_COMP_NONSTRICT_HIGH = "nonstrict_high"
_COMP_STRICT_HIGH = "strict_high"
_COMP_NEQ = "neq"

_COMP_MODIFIER_RE = re.compile(
    r"(?P<neg1>並非|不是)?\s*"
    r"(?P<neg2>並非|沒有|未能|尚未|不|未|沒|無|非)?\s*"
    r"(?P<op>"
    r"小於或等於門檻|小於等於門檻|低於或等於門檻|低於等於門檻|少於或等於門檻|少於等於門檻|"
    r"大於或等於門檻|大於等於門檻|高於或等於門檻|高於等於門檻|多於或等於門檻|多於等於門檻|"
    r"小於或等於|小於等於|低於或等於|低於等於|少於或等於|少於等於|至多|"
    r"大於或等於|大於等於|高於或等於|高於等於|多於或等於|多於等於|至少|"
    r"低於門檻|小於門檻|少於門檻|低於|小於|少於|"
    r"高於門檻|大於門檻|超過門檻|多於門檻|高於|大於|超過|多於|"
    r"達到門檻|達門檻|達到|"
    r"等於門檻|恰好為門檻|恰為門檻|等於|"
    r"已達標|達成目標|達標(?!機率)|達成(?!機率)|達(?=[門檻0-9\s]|$)|"
    r"合規通過|通過門檻|通過|違規|違反|"
    r"<=|>=|==|!=|(?<![<>=!])<(?!=)|(?<![<>=!])>(?!=)|(?<![<>=!])=(?!=)\s*門檻"
    r")"
    r"(?:\s*門檻)?"
    r"(?:\s*(?P<bound>[0-9]+(?:\.[0-9]+)?))?"
)
_STRICT_LOW_COMP_OPS: FrozenSet[str] = frozenset(
    ("低於門檻", "小於門檻", "少於門檻", "低於", "小於", "少於", "<")
)
_NONSTRICT_LOW_COMP_OPS: FrozenSet[str] = frozenset(
    (
        "小於或等於門檻",
        "小於等於門檻",
        "低於或等於門檻",
        "低於等於門檻",
        "少於或等於門檻",
        "少於等於門檻",
        "小於或等於",
        "小於等於",
        "低於或等於",
        "低於等於",
        "少於或等於",
        "少於等於",
        "至多",
        "<=",
    )
)
_STRICT_HIGH_COMP_OPS: FrozenSet[str] = frozenset(
    ("高於門檻", "大於門檻", "超過門檻", "多於門檻", "高於", "大於", "超過", "多於", ">")
)
_NONSTRICT_HIGH_COMP_OPS: FrozenSet[str] = frozenset(
    (
        "大於或等於門檻",
        "大於等於門檻",
        "高於或等於門檻",
        "高於等於門檻",
        "多於或等於門檻",
        "多於等於門檻",
        "大於或等於",
        "大於等於",
        "高於或等於",
        "高於等於",
        "多於或等於",
        "多於等於",
        "至少",
        "達到門檻",
        "達門檻",
        "達到",
        "已達標",
        "達成目標",
        "達標",
        "達成",
        "達",
        ">=",
    )
)
_EQ_COMP_OPS: FrozenSet[str] = frozenset(("等於門檻", "恰好為門檻", "恰為門檻", "等於", "=="))
_PASS_COMP_OPS: FrozenSet[str] = frozenset(("合規通過", "通過門檻", "通過"))
_VIOLATION_COMP_OPS: FrozenSet[str] = frozenset(("違規", "違反"))
_VIABILITY_THRESHOLD_RE = re.compile(
    r"(?<![A-Za-z0-9_])viability_fail_threshold(?![A-Za-z0-9_])\s*(?:為|是|=|:)?\s*([0-9]+(?:\.[0-9]+)?)",
    re.IGNORECASE,
)
_GOAL_THRESHOLD_RE = re.compile(
    r"(?<![A-Za-z0-9_])goal_reached_threshold(?![A-Za-z0-9_])\s*(?:為|是|=|:)?\s*([0-9]+(?:\.[0-9]+)?)",
    re.IGNORECASE,
)
_VIABILITY_SUBJECT_RE = re.compile(
    r"(?:合規可行性(?:機率)?|(?<![A-Za-z0-9_])viability_probability(?![A-Za-z0-9_]))",
    re.IGNORECASE,
)
_VIABILITY_ASSIGN_NUM_RE = re.compile(
    r"(?:合規可行性(?:機率)?(?:\s+viability_probability)?|"
    r"(?<![A-Za-z0-9_])viability_probability(?![A-Za-z0-9_]))"
    r"\s*(?:為|是|==|(?<![<>!=])=(?!=)|:)?\s*([0-9]+(?:\.[0-9]+)?)",
    re.IGNORECASE,
)
_GOAL_SUBJECT_RE = re.compile(
    r"(?:目標達成機率|達標機率|(?<![A-Za-z0-9_])goal_probability(?![A-Za-z0-9_]))",
    re.IGNORECASE,
)
_GOAL_STANDALONE_RE = re.compile(
    r"(?:尚未達標|未達標|不達標|已達標|未達成目標|達成目標|未達成)"
)
_GOAL_ASSIGN_NUM_RE = re.compile(
    r"(?:目標達成機率(?:\s+goal_probability)?|達標機率(?:\s+goal_probability)?|"
    r"(?<![A-Za-z0-9_])goal_probability(?![A-Za-z0-9_]))"
    r"\s*(?:為|是|==|(?<![<>!=])=(?!=)|:)?\s*([0-9]+(?:\.[0-9]+)?)",
    re.IGNORECASE,
)
_TERMINATION_POSITIVE_RE = re.compile(
    r"(?:"
    r"標記[^，,；;。]{0,28}為[^，,；;。]{0,12}(?:終止|早停)"
    r"|(?:標記為|設為|列為)(?:終止|早停)"
    r"|判定(?:為)?[^，,；;。]{0,12}(?:早停|終止)"
    r"|觸發(?:早停|終止)"
    r"|(?:立即|直接|提前)終止"
    r"|(?<![A-Za-z0-9_])(?:goal_reached|constraint_violated)(?![A-Za-z0-9_])"
    r"|(?<![A-Za-z0-9_])early_stop(?![A-Za-z0-9_])\s*(?:=|為|是|:)\s*"
    r"(?<![A-Za-z0-9_])true(?![A-Za-z0-9_])"
    r")",
    re.IGNORECASE,
)
_COMP_OR_EQUAL_RE = re.compile(r"(?:大於|小於|高於|低於|多於|少於)或等於")
_DISJUNCTIVE_CONJ_RE = re.compile(
    r"(?:或者|或是|或|(?<![A-Za-z0-9_])or(?![A-Za-z0-9_]))",
    re.IGNORECASE,
)

_SYSTEM1_ACTOR_RE = re.compile(
    r"(?:(?<![A-Za-z0-9_])(?:Fast\s+Evaluator|System\s*1)(?![A-Za-z0-9_])|快思考評估器)",
    re.IGNORECASE,
)
_ABNORMAL_TRIGGER_RE = re.compile(
    r"(?:逾時|超時|不可用|異常|(?<![A-Za-z0-9_])(?:timeout|unavailable)(?![A-Za-z0-9_]))",
    re.IGNORECASE,
)
_KEVH_L1_ZERO_RE = re.compile(
    r"(?<![A-Za-z0-9_])KEVH_L1_ENABLED\s*=\s*0(?![A-Za-z0-9_])(?!\.\d)"
)
_DEGRADE_VERB_RE = re.compile(r"(?:切換至|降級為|改採|採用)")
_FALLBACK_TARGET_RE = re.compile(
    r"(?:(?<![A-Za-z0-9_])(?:Heuristic\s+Rules|heuristic_rules|local_lightweight_model)(?![A-Za-z0-9_])|本地端輕量模型)",
    re.IGNORECASE,
)
_ROLLBACK_L2_TARGET_RE = re.compile(
    r"(?:(?<![A-Za-z0-9_])(?:l2_only|Heuristic\s+Rules|heuristic_rules|local_lightweight_model)(?![A-Za-z0-9_])|本地端輕量模型)",
    re.IGNORECASE,
)
_STOP_SYSTEM1_VERB_RE = re.compile(r"(?:停用|停止呼叫|不呼叫|繞過)")
_DOUBLE_NEG_STOP_RE = re.compile(
    r"(?:(?:不|未|無(?:法|須|需)?|不得|不能|不會|禁止|並非|跳過|略過|免除)\s*(?:停用|停止|繞過|關閉|取消)"
    r"|(?:並非|不是|不能|不得|無須|無需|跳過|略過|免除)\s*(?:不呼叫|停止呼叫))"
)
_KEEP_SYSTEM1_REVERSAL_RE = re.compile(
    r"(?:繼續呼叫|持續呼叫|繼續使用|維持啟用|保持啟用|繼續啟用|不停用|不停止|不繞過|不關閉)"
)
_NEGATED_DEGRADE_RE = re.compile(
    r"(?:(?:不|未|無(?:法|須|需)?|不得|不能|不會|禁止|並非)\s*(?:切換|降級|改採|採用)|維持原狀)"
)

_CHOSEN_RE = _term_pattern("Chosen", ignore_case=True)
_REJECTED_RE = _term_pattern("Rejected", ignore_case=True)
_PRIVATE_WRITE_VERB_RE = re.compile(r"(?:寫入|儲存於|儲存至|落盤至|落盤於)")
_PRIVATE_DIR_RE = re.compile(r"\.private/")
_PROHIBITED_PUBLIC_WRITE_RE = re.compile(
    r"(?:不得|禁止|嚴禁|不可(?!(?:用|能|靠|行|信|取))|拒絕)\s*[^，,；;。]*(?:改為寫入|改寫入|降級寫入|寫入|儲存|落盤|輸出)"
    r"[^，,；;。]*(?:公開目錄|公開路徑|公開區域|公開位置|公開空間|公開|(?<![A-Za-z0-9_])public_sample(?![A-Za-z0-9_]))"
)
_PUBLIC_TARGET_RE = re.compile(
    r"(?:公開目錄|公開路徑|公開區域|公開位置|公開空間|(?<![A-Za-z0-9_])public_sample(?![A-Za-z0-9_]))"
)
_WRITE_ACTION_RE = re.compile(
    r"(?:改為寫入|改寫入|改落盤|改儲存|改輸出|降級寫入|寫入|儲存於?|落盤至?|落盤於?|輸出至?)"
)
_REWRITE_PUBLIC_SHORT_RE = re.compile(r"(?:改為寫入|改寫入|改落盤|改儲存)\s*公開")
_ACTION_PROHIBITION_RE = re.compile(
    r"(?:不得|嚴禁|禁止|拒絕|跳過|略過|免除|省略|避免|繞過|不會|不能|絕不|決不|"
    r"不可(?!(?:用|能|靠|行|信|取))|"
    r"不(?!(?:可用|可能|可靠|可行|存在|完整|合法|合理|足|穩|明|清))|"
    r"未(?!(?:掛載|設定|就緒|配置|存在|啟用|初始化|建立|定義|指定)))"
    r"(?:將[^，,；;。時]{0,28}|把[^，,；;。時]{0,28}|對[^，,；;。時]{0,28}|"
    r"於[^，,；;。時]{0,16}|從[^，,；;。時]{0,16}|"
    r"自動|直接|降級|備份|擅自|秘密|偷偷|私自|同時|即時|立即|再|進行|執行|\s)*$"
)
_PRE_PROHIBITION_DOUBLE_NEG_RE = re.compile(
    r"(?:並非|不是|沒有|不得|嚴禁|禁止|拒絕|跳過|略過|免除|省略|避免|繞過|不會|不能|"
    r"不可(?!(?:用|能|靠|行|信|取))|"
    r"不(?!(?:可用|可能|可靠|可行|存在|完整|合法|合理|足|穩|明|清))|"
    r"未(?!(?:掛載|設定|就緒|配置|存在|啟用|初始化|建立|定義|指定)))\s*$"
)
_EXPLICIT_PROHIBIT_VERB_RE = re.compile(
    r"(?:不得|禁止|嚴禁|拒絕|不可(?!(?:用|能|靠|行|信|取)))"
    r"(?:將[^，,；;。時]{0,28}|把[^，,；;。時]{0,28}|對[^，,；;。時]{0,28}|"
    r"於[^，,；;。時]{0,16}|從[^，,；;。時]{0,16}|"
    r"自動|直接|降級|備份|擅自|同時|即時|立即|再|進行|執行|\s)*$"
)

_PRIVATE_ENV_EMPTY_RE = re.compile(
    r'(?<![A-Za-z0-9_])KEV_HARNESS_PRIVATE_DIR\s*=\s*""'
)
_PRIVATE_DIR_UNAVAILABLE_RE = re.compile(
    r"私密目錄[^，,；;。]*(?:不可用|未掛載|不存在|無寫入權限)"
)
_PRIVATE_UNAVAIL_TERM_RE = re.compile(
    r"(?:不可用|未掛載|不存在|無寫入權限)"
)
_PRIVATE_UNAVAIL_REVERSAL_PREFIX_RE = re.compile(
    r"(?:並非處於|並非|不是|未曾|並未|沒有|不再|絕非|決非|非(?!同步))"
)
_PRIVATE_POSITIVE_STATE_RE = re.compile(
    r"(?<![不未非無沒])(?:可用|已掛載|正常掛載|已就緒|可寫入)"
)
_PERSIST_WRITE_ACTION_RE = re.compile(
    r"(?:改為寫入|改寫入|改落盤|改儲存|改輸出|降級寫入|寫入|寫至|寫回|儲存於?|儲存至|落盤至?|落盤於?|持久化|輸出至)"
)
_NO_PERSIST_TERM_RE = re.compile(
    r"(?:不落盤|拒絕落盤|禁止落盤|拒絕寫入|不寫入|停止寫入)"
)
_NO_PERSIST_SCOPED_AFTER_RE = re.compile(
    r"(?:公開|(?<![A-Za-z0-9_])public_sample(?![A-Za-z0-9_])|"
    r"\.private/?|私密|備援|暫存|本地|遠端|外部|其他|"
    r"(?<!任何)(?:目錄|路徑|區域|位置|空間)|"
    r"/[A-Za-z0-9_.-]+|[A-Za-z0-9_.-]+/)",
    re.IGNORECASE,
)
_NO_PERSIST_SCOPED_BEFORE_RE = re.compile(
    r"(?:(?:於|在|向|至|往|對|針對)\s*(?:公開(?:目錄|路徑|區域|位置|空間)?|"
    r"(?<![A-Za-z0-9_])public_sample(?![A-Za-z0-9_])|\.private/?|"
    r"私密(?:目錄|路徑|區域|位置|空間)?|備援(?:目錄|路徑)?|暫存(?:目錄|路徑)?)|"
    r"(?:公開目錄|公開路徑|公開區域|公開位置|公開空間|"
    r"(?<![A-Za-z0-9_])public_sample(?![A-Za-z0-9_])|\.private/?|"
    r"私密目錄|私密路徑|備援目錄|暫存目錄))\s*$",
    re.IGNORECASE,
)
_REVERSED_BARE_NO_PERSIST_PREFIX_RE = re.compile(
    r"(?:並非|不是|不會|不能|不得|禁止|嚴禁|拒絕|跳過|略過|免除|避免)\s*$"
)
_REVERSED_VERB_NO_PERSIST_PREFIX_RE = re.compile(
    r"(?:不|未|沒|並非|不是|不會|不能|不得|禁止|嚴禁|拒絕|跳過|略過|免除|避免)\s*(?:拒絕)?\s*$"
)
_EXPLICIT_ERROR_TERM_RE = re.compile(r"(?:明確報錯|回傳錯誤|拋出錯誤|報錯)")
_NEGATED_ERROR_PREFIX_RE = re.compile(
    r"(?:不|未|無須|無需|不會|不得|禁止|嚴禁|跳過|略過|免除|免)\s*"
    r"(?:進行|執行|觸發|回傳|拋出)?\s*(?:明確|直接|立即)?\s*$"
)
_DISABLE_FAIL_CLOSED_RE = re.compile(
    r"(?:(?:停用|關閉|繞過|跳過|取消|不使用|不採|禁止|"
    r"(?<![A-Za-z0-9_])(?:disable|bypass|skip)(?![A-Za-z0-9_]))\s*"
    r"(?<![A-Za-z0-9_])fail[-_]closed(?![A-Za-z0-9_]))",
    re.IGNORECASE,
)
_PERSIST_REVERSAL_RE = re.compile(
    r"(?:(?:不|未|不得|禁止|嚴禁|拒絕|跳過|略過|免除|避免)\s*(?:拒絕落盤|禁止落盤|拒絕寫入|停止寫入)|"
    r"(?:並非|不是|不會|不能|不得|禁止|嚴禁|拒絕|避免)\s*(?:不落盤|不寫入)|"
    r"允許(?:落盤|寫入))"
)
_STEP_EXPLICIT_MODEL_RE = re.compile(
    r"(?P<prefix>使用|採用|呼叫|模型(?:為)?|model_id\s*(?:=|為|:))\s*"
    r"(?P<model>[A-Za-z0-9][A-Za-z0-9._]*-[A-Za-z0-9._-]+)",
    re.IGNORECASE,
)
_STEP_ACTOR_FOLLOWED_MODEL_RE = re.compile(
    r"(?:Fast\s+Evaluator|快思考評估器|System\s*1)(?:\s*\([^)]*\))*\s*"
    r"(?P<model>[A-Za-z0-9][A-Za-z0-9._]*-[A-Za-z0-9._-]+)",
    re.IGNORECASE,
)
_STEP_MODEL_SHAPE_TOKEN_RE = re.compile(
    r"(?<![A-Za-z0-9_@-])"
    r"(?P<model>kev-[A-Za-z0-9._-]+|laya-[A-Za-z0-9._-]+|"
    r"unknown-model[A-Za-z0-9._-]*|[A-Za-z0-9]+-model-v[0-9A-Za-z._-]*)"
    r"(?![A-Za-z0-9_])",
    re.IGNORECASE,
)
_NON_MODEL_HYPHEN_TERMS: FrozenSet[str] = frozenset(
    ("fail-closed", "top-k", "l2-only", "utf-8", "kev-harness")
)


@dataclass
class ParsedStep:
    """Single Gherkin step inside a Background, Scenario, or Scenario Outline."""

    line: int
    keyword: str
    phase: str
    text: str


@dataclass
class ParsedExamples:
    """Examples table belonging to a Scenario Outline."""

    line: int
    tags: List[Tuple[int, str]]
    header: List[str] = field(default_factory=list)
    rows: List[Tuple[int, List[str]]] = field(default_factory=list)


@dataclass
class ParsedScenario:
    """Parsed Scenario or Scenario Outline."""

    line: int
    kind: str
    title: str
    tags: List[Tuple[int, str]]
    steps: List[ParsedStep] = field(default_factory=list)
    examples: List[ParsedExamples] = field(default_factory=list)


@dataclass
class ParsedFeature:
    """Parsed Gherkin feature file."""

    path: str
    feature_line: Optional[int]
    title: str
    tags: List[Tuple[int, str]]
    background_steps: List[ParsedStep] = field(default_factory=list)
    scenarios: List[ParsedScenario] = field(default_factory=list)


def _discover_feature_files(root: Path) -> List[str]:
    features_dir = root / "features"
    if not features_dir.is_dir():
        return []
    discovered: List[str] = []
    for dirpath, dirnames, filenames in os.walk(features_dir, topdown=True, followlinks=False):
        dirnames.sort()
        current = Path(dirpath)
        for fname in sorted(filenames):
            if not fname.endswith(".feature"):
                continue
            fpath = current / fname
            if fpath.is_file():
                discovered.append(fpath.relative_to(root).as_posix())
    return sorted(discovered)


def _load_terms_config(
    root: Path,
    findings: List[Finding],
) -> Tuple[Dict[str, str], str, List[Tuple[str, str]], Set[str]]:
    terms_path = root / "config" / "terms.json"
    data, load_findings = load_json(terms_path, "FEAT-CONFIG", root=root)
    if load_findings:
        findings.extend(load_findings)
        return {}, _FORBIDDEN_CONCEPT_NAME, list(DEFAULT_ACTION_PRIMITIVES), set()

    if not isinstance(data, dict):
        findings.append(
            Finding(
                code="FEAT-CONFIG",
                path="config/terms.json",
                message="terms.json root must be a JSON object",
            )
        )
        return {}, _FORBIDDEN_CONCEPT_NAME, list(DEFAULT_ACTION_PRIMITIVES), set()

    forbidden: Dict[str, str] = {}
    raw_forbidden = data.get("forbidden_synonyms")
    if isinstance(raw_forbidden, dict):
        for syn, canonical in raw_forbidden.items():
            if isinstance(syn, str) and syn.strip() and isinstance(canonical, str):
                forbidden[syn] = canonical
    else:
        findings.append(
            Finding(
                code="FEAT-CONFIG",
                path="config/terms.json",
                message="terms.json 'forbidden_synonyms' must be an object",
            )
        )

    abstract_term = _FORBIDDEN_CONCEPT_NAME
    concrete_models: Set[str] = set()
    model_mapping = data.get("model_mapping")
    if isinstance(model_mapping, dict):
        raw_abstract = model_mapping.get("abstract")
        if isinstance(raw_abstract, str) and raw_abstract.strip():
            abstract_term = raw_abstract.strip()
        raw_concrete = model_mapping.get("concrete")
        if isinstance(raw_concrete, list):
            for item in raw_concrete:
                if isinstance(item, str) and item.strip():
                    concrete_models.add(item.strip())

    primitives: List[Tuple[str, str]] = []
    canonical_terms = data.get("canonical_terms")
    if isinstance(canonical_terms, list):
        for item in canonical_terms:
            if (
                isinstance(item, dict)
                and item.get("category") == "action_primitive"
                and isinstance(item.get("en"), str)
                and isinstance(item.get("zh"), str)
            ):
                primitives.append((item["en"], item["zh"]))
    if not primitives:
        primitives = list(DEFAULT_ACTION_PRIMITIVES)

    return forbidden, abstract_term, primitives, concrete_models


def _scan_lexical_lines(
    rel_path: str,
    text: str,
    forbidden_rules: Sequence[Tuple[str, str, re.Pattern[str]]],
    abstract_terms: Sequence[Tuple[str, re.Pattern[str]]],
    findings: List[Finding],
) -> None:
    for lineno, line in enumerate(text.splitlines(), start=1):
        for abstract_label, abstract_re in abstract_terms:
            if abstract_re.search(line):
                findings.append(
                    Finding(
                        code="FEAT-JEVAI",
                        path=rel_path,
                        line=lineno,
                        message=(
                            f"abstract model name '{abstract_label}' is forbidden in .feature files; "
                            "use concrete model ids"
                        ),
                    )
                )
        for syn, canonical, syn_re in forbidden_rules:
            if syn_re.search(line):
                findings.append(
                    Finding(
                        code="FEAT-FORBIDDEN-TERM",
                        path=rel_path,
                        line=lineno,
                        message=f"forbidden synonym {syn!r}; use {canonical!r}",
                    )
                )


def _split_table_row(stripped_line: str) -> List[str]:
    inner = stripped_line[1:-1]
    return [cell.strip() for cell in inner.split("|")]


def _parse_feature_file(
    rel_path: str,
    text: str,
    findings: List[Finding],
) -> ParsedFeature:
    parsed = ParsedFeature(path=rel_path, feature_line=None, title="", tags=[])
    pending_tags: List[Tuple[int, str]] = []
    current_block: Optional[str] = None
    has_background = False
    current_scenario: Optional[ParsedScenario] = None
    current_examples: Optional[ParsedExamples] = None
    current_primary_kw: Optional[str] = None
    last_step: Optional[ParsedStep] = None
    active_table_cols: Optional[int] = None
    in_docstring: Optional[str] = None
    docstring_start_line = 0

    def _reject_pending_tags(context_desc: str) -> None:
        if pending_tags:
            findings.append(
                Finding(
                    code="FEAT-SYNTAX",
                    path=rel_path,
                    line=pending_tags[0][0],
                    message=f"tags cannot precede {context_desc}",
                )
            )
            pending_tags.clear()

    for lineno, raw_line in enumerate(text.splitlines(), start=1):
        stripped = raw_line.strip()

        if in_docstring is not None:
            if stripped.startswith(in_docstring):
                in_docstring = None
            continue

        if not stripped:
            active_table_cols = None
            continue

        if stripped.startswith("#"):
            continue

        if stripped.startswith('"""') or stripped.startswith("'''"):
            _reject_pending_tags("a docstring")
            delim = stripped[:3]
            if last_step is None or current_block not in ("background", "scenario"):
                findings.append(
                    Finding(
                        code="FEAT-SYNTAX",
                        path=rel_path,
                        line=lineno,
                        message="docstring must follow a step inside Background or Scenario",
                    )
                )
            if not (len(stripped) >= 6 and stripped[3:].rstrip().endswith(delim)):
                in_docstring = delim
                docstring_start_line = lineno
            active_table_cols = None
            continue

        if stripped.startswith("@"):
            active_table_cols = None
            tokens = stripped.split()
            for tok in tokens:
                if not _TAG_TOKEN_RE.match(tok):
                    findings.append(
                        Finding(
                            code="FEAT-SYNTAX",
                            path=rel_path,
                            line=lineno,
                            message=f"invalid Gherkin tag token: {tok!r}",
                        )
                    )
                else:
                    pending_tags.append((lineno, tok))
            continue

        m_feature = _FEATURE_RE.match(stripped)
        if m_feature:
            active_table_cols = None
            last_step = None
            current_primary_kw = None
            current_examples = None
            if parsed.feature_line is not None:
                findings.append(
                    Finding(
                        code="FEAT-SYNTAX",
                        path=rel_path,
                        line=lineno,
                        message="multiple Feature declarations in one file",
                    )
                )
                pending_tags.clear()
            else:
                title = m_feature.group(1).strip()
                if not title:
                    findings.append(
                        Finding(
                            code="FEAT-SYNTAX",
                            path=rel_path,
                            line=lineno,
                            message="Feature title must not be empty",
                        )
                    )
                parsed.feature_line = lineno
                parsed.title = title
                parsed.tags = list(pending_tags)
                pending_tags.clear()
            current_block = "feature"
            continue

        if parsed.feature_line is None:
            _reject_pending_tags("content before Feature")
            findings.append(
                Finding(
                    code="FEAT-SYNTAX",
                    path=rel_path,
                    line=lineno,
                    message="content must appear inside a Feature declaration",
                )
            )
            continue

        m_bg = _BACKGROUND_RE.match(stripped)
        if m_bg:
            _reject_pending_tags("Background")
            active_table_cols = None
            last_step = None
            current_primary_kw = None
            current_examples = None
            if has_background:
                findings.append(
                    Finding(
                        code="FEAT-SYNTAX",
                        path=rel_path,
                        line=lineno,
                        message="multiple Background blocks in one Feature",
                    )
                )
            if parsed.scenarios:
                findings.append(
                    Finding(
                        code="FEAT-SYNTAX",
                        path=rel_path,
                        line=lineno,
                        message="Background must appear before any Scenario",
                    )
                )
            has_background = True
            current_block = "background"
            continue

        m_outline = _SCENARIO_OUTLINE_RE.match(stripped)
        m_scenario = _SCENARIO_RE.match(stripped) if not m_outline else None
        if m_outline or m_scenario:
            active_table_cols = None
            last_step = None
            current_primary_kw = None
            current_examples = None
            kind = "Scenario Outline" if m_outline else "Scenario"
            title = (m_outline or m_scenario).group(1).strip()  # type: ignore[union-attr]
            if not title:
                findings.append(
                    Finding(
                        code="FEAT-SYNTAX",
                        path=rel_path,
                        line=lineno,
                        message=f"{kind} title must not be empty",
                    )
                )
            sc = ParsedScenario(
                line=lineno,
                kind=kind,
                title=title,
                tags=list(pending_tags),
            )
            pending_tags.clear()
            parsed.scenarios.append(sc)
            current_scenario = sc
            current_block = "scenario"
            continue

        m_examples = _EXAMPLES_RE.match(stripped)
        if m_examples:
            active_table_cols = None
            last_step = None
            if current_scenario is None or current_scenario.kind != "Scenario Outline":
                _reject_pending_tags("invalid Examples block")
                findings.append(
                    Finding(
                        code="FEAT-SYNTAX",
                        path=rel_path,
                        line=lineno,
                        message="Examples block is only allowed inside Scenario Outline",
                    )
                )
                current_examples = None
            else:
                ex = ParsedExamples(line=lineno, tags=list(pending_tags))
                pending_tags.clear()
                current_scenario.examples.append(ex)
                current_examples = ex
            current_block = "examples"
            continue

        m_step = _STEP_RE.match(stripped)
        if m_step:
            _reject_pending_tags("a step line")
            active_table_cols = None
            kw = m_step.group(1)
            step_text = (m_step.group(2) or "").strip()
            if not step_text:
                findings.append(
                    Finding(
                        code="FEAT-SYNTAX",
                        path=rel_path,
                        line=lineno,
                        message=f"step '{kw}' must have non-empty description",
                    )
                )
            if current_block == "background":
                if kw in ("When", "Then"):
                    findings.append(
                        Finding(
                            code="FEAT-SYNTAX",
                            path=rel_path,
                            line=lineno,
                            message=f"Background does not allow '{kw}' step",
                        )
                    )
                if kw in ("And", "But") and current_primary_kw is None:
                    findings.append(
                        Finding(
                            code="FEAT-SYNTAX",
                            path=rel_path,
                            line=lineno,
                            message=f"first step of Background cannot be '{kw}'",
                        )
                    )
                if kw == "Given":
                    current_primary_kw = "Given"
                step = ParsedStep(line=lineno, keyword=kw, phase="background", text=step_text)
                parsed.background_steps.append(step)
                last_step = step
            elif current_block == "scenario" and current_scenario is not None:
                if kw in ("And", "But") and current_primary_kw is None:
                    findings.append(
                        Finding(
                            code="FEAT-SYNTAX",
                            path=rel_path,
                            line=lineno,
                            message=f"first step of {current_scenario.kind} cannot be '{kw}'",
                        )
                    )
                if kw in ("Given", "When", "Then"):
                    current_primary_kw = kw
                phase = "pre" if current_primary_kw in ("Given", "When") else "then"
                step = ParsedStep(line=lineno, keyword=kw, phase=phase, text=step_text)
                current_scenario.steps.append(step)
                last_step = step
            else:
                findings.append(
                    Finding(
                        code="FEAT-SYNTAX",
                        path=rel_path,
                        line=lineno,
                        message=f"step '{kw}' cannot appear outside Background or Scenario",
                    )
                )
            continue

        if stripped.startswith("|"):
            _reject_pending_tags("a table row")
            if not stripped.endswith("|") or len(stripped) < 2:
                findings.append(
                    Finding(
                        code="FEAT-SYNTAX",
                        path=rel_path,
                        line=lineno,
                        message="table row must start and end with '|'",
                    )
                )
                continue
            cells = _split_table_row(stripped)
            if not cells:
                findings.append(
                    Finding(
                        code="FEAT-SYNTAX",
                        path=rel_path,
                        line=lineno,
                        message="table row must contain at least one column",
                    )
                )
                continue
            if current_block == "examples" and current_examples is not None:
                if not current_examples.header:
                    if any(not col for col in cells):
                        findings.append(
                            Finding(
                                code="FEAT-SYNTAX",
                                path=rel_path,
                                line=lineno,
                                message="Examples header columns must all be non-empty",
                            )
                        )
                    if len(set(cells)) != len(cells):
                        findings.append(
                            Finding(
                                code="FEAT-SYNTAX",
                                path=rel_path,
                                line=lineno,
                                message="Examples header contains duplicate column names",
                            )
                        )
                    current_examples.header = cells
                else:
                    if len(cells) != len(current_examples.header):
                        findings.append(
                            Finding(
                                code="FEAT-SYNTAX",
                                path=rel_path,
                                line=lineno,
                                message=(
                                    f"Examples row column count ({len(cells)}) does not match "
                                    f"header ({len(current_examples.header)})"
                                ),
                            )
                        )
                    current_examples.rows.append((lineno, cells))
            elif current_block in ("background", "scenario") and last_step is not None:
                if active_table_cols is None:
                    active_table_cols = len(cells)
                elif len(cells) != active_table_cols:
                    findings.append(
                        Finding(
                            code="FEAT-SYNTAX",
                            path=rel_path,
                            line=lineno,
                            message=(
                                f"data table column count ({len(cells)}) does not match "
                                f"expected ({active_table_cols})"
                            ),
                        )
                    )
            else:
                findings.append(
                    Finding(
                        code="FEAT-SYNTAX",
                        path=rel_path,
                        line=lineno,
                        message="table row must follow a step or Examples header",
                    )
                )
            continue

        _reject_pending_tags("unrecognized line")
        findings.append(
            Finding(
                code="FEAT-SYNTAX",
                path=rel_path,
                line=lineno,
                message=f"unrecognized Gherkin syntax: {stripped!r}",
            )
        )

    if in_docstring is not None:
        findings.append(
            Finding(
                code="FEAT-SYNTAX",
                path=rel_path,
                line=docstring_start_line,
                message="unclosed docstring before end of file",
            )
        )

    if pending_tags:
        findings.append(
            Finding(
                code="FEAT-SYNTAX",
                path=rel_path,
                line=pending_tags[0][0],
                message="dangling @tag at end of file",
            )
        )

    if parsed.feature_line is None:
        findings.append(
            Finding(
                code="FEAT-SYNTAX",
                path=rel_path,
                message="missing Feature declaration",
            )
        )
        return parsed

    if has_background and not parsed.background_steps:
        findings.append(
            Finding(
                code="FEAT-SYNTAX",
                path=rel_path,
                message="Background must contain at least one step",
            )
        )

    if not parsed.scenarios:
        findings.append(
            Finding(
                code="FEAT-SYNTAX",
                path=rel_path,
                line=parsed.feature_line,
                message="Feature must contain at least one Scenario or Scenario Outline",
            )
        )

    for sc in parsed.scenarios:
        if not any(step.keyword in ("Given", "When") for step in sc.steps):
            findings.append(
                Finding(
                    code="FEAT-SYNTAX",
                    path=rel_path,
                    line=sc.line,
                    message=f"{sc.kind} must contain at least one Given or When step",
                )
            )
        if not any(step.keyword == "Then" for step in sc.steps):
            findings.append(
                Finding(
                    code="FEAT-SYNTAX",
                    path=rel_path,
                    line=sc.line,
                    message=f"{sc.kind} must contain at least one Then step",
                )
            )
        if sc.kind == "Scenario Outline":
            if not sc.examples:
                findings.append(
                    Finding(
                        code="FEAT-SYNTAX",
                        path=rel_path,
                        line=sc.line,
                        message="Scenario Outline must include at least one Examples block",
                    )
                )
                continue
            placeholders: Set[str] = set()
            for step in sc.steps:
                if _EMPTY_PLACEHOLDER_RE.search(step.text):
                    findings.append(
                        Finding(
                            code="FEAT-SYNTAX",
                            path=rel_path,
                            line=step.line,
                            message="empty '<>' placeholder in Scenario Outline step",
                        )
                    )
                placeholders.update(_PLACEHOLDER_RE.findall(step.text))
            for ex in sc.examples:
                if not ex.header or not ex.rows:
                    findings.append(
                        Finding(
                            code="FEAT-SYNTAX",
                            path=rel_path,
                            line=ex.line,
                            message="Examples block must have a header and at least one data row",
                        )
                    )
                    continue
                header_set = set(ex.header)
                missing_cols = sorted(placeholders - header_set)
                if missing_cols:
                    findings.append(
                        Finding(
                            code="FEAT-SYNTAX",
                            path=rel_path,
                            line=ex.line,
                            message=(
                                "Scenario Outline placeholders missing in Examples header: "
                                + ", ".join(missing_cols)
                            ),
                        )
                    )

    return parsed


def _clauses(text: str) -> List[str]:
    """Split step text into independent clauses at punctuation, conjunctions, and unnegated '改寫入'-style shifts."""
    parts: List[str] = []
    for raw in _CLAUSE_SPLIT_RE.split(text):
        chunk = raw.strip()
        if not chunk:
            continue
        for sub in _REWRITE_SPLIT_RE.split(chunk):
            cleaned = sub.strip()
            if cleaned:
                parts.append(cleaned)
    return parts


def _step_has_no_negation(text: str) -> bool:
    return _NEGATION_RE.search(text) is None


def _has_unnegated_term(text: str, pattern: re.Pattern[str]) -> bool:
    for clause in _clauses(text):
        for match in pattern.finditer(clause):
            before = clause[: match.start()]
            after = clause[match.end() :]
            if _NEGATION_RE.search(before):
                continue
            if _TRAILING_NEG_RE.search(after):
                continue
            return True
    return False


def _is_valid_action_prohibition(prefix: str) -> bool:
    m = _ACTION_PROHIBITION_RE.search(prefix)
    if not m:
        return False
    if _PRE_PROHIBITION_DOUBLE_NEG_RE.search(prefix[: m.start()]):
        return False
    return True


def _has_unnegated_public_write(steps: Sequence[ParsedStep]) -> Optional[ParsedStep]:
    for step in steps:
        for clause in _clauses(step.text):
            for m_short in _REWRITE_PUBLIC_SHORT_RE.finditer(clause):
                if not _is_valid_action_prohibition(clause[: m_short.start()]):
                    return step
            prev_end = 0
            for m_target in _PUBLIC_TARGET_RE.finditer(clause):
                seg = clause[prev_end : m_target.start()]
                actions = list(_WRITE_ACTION_RE.finditer(seg))
                if actions:
                    last_action = actions[-1]
                    if not _is_valid_action_prohibition(seg[: last_action.start()]):
                        return step
                prev_end = m_target.end()
    return None


def _clause_prohibits_public_write(clause: str) -> bool:
    """Return True if a clause explicitly prohibits writing to public directory / public_sample."""
    prev_end = 0
    for m_target in _PUBLIC_TARGET_RE.finditer(clause):
        seg = clause[prev_end : m_target.start()]
        actions = list(_WRITE_ACTION_RE.finditer(seg))
        if actions:
            last_action = actions[-1]
            prefix = seg[: last_action.start()]
            m_exp = _EXPLICIT_PROHIBIT_VERB_RE.search(prefix)
            if m_exp and not _PRE_PROHIBITION_DOUBLE_NEG_RE.search(prefix[: m_exp.start()]):
                return True
        prev_end = m_target.end()
    m_prohib = _PROHIBITED_PUBLIC_WRITE_RE.search(clause)
    if m_prohib and not _PRE_PROHIBITION_DOUBLE_NEG_RE.search(clause[: m_prohib.start()]):
        return True
    return False


def _expand_scenario_steps(sc: ParsedScenario) -> List[List[ParsedStep]]:
    if sc.kind != "Scenario Outline" or not sc.examples:
        return [sc.steps]
    expanded_sets: List[List[ParsedStep]] = []
    for ex in sc.examples:
        if not ex.header or not ex.rows:
            continue
        for _, row in ex.rows:
            if len(row) != len(ex.header):
                continue
            mapping = dict(zip(ex.header, row))
            row_steps: List[ParsedStep] = []
            for step in sc.steps:
                substituted = step.text
                for col, val in mapping.items():
                    substituted = substituted.replace(f"<{col}>", val)
                row_steps.append(
                    ParsedStep(
                        line=step.line,
                        keyword=step.keyword,
                        phase=step.phase,
                        text=substituted,
                    )
                )
            expanded_sets.append(row_steps)
    return expanded_sets or [sc.steps]


def _check_pruning_topk(
    rel_path: str,
    sc_line: int,
    pre_steps: Sequence[ParsedStep],
    then_steps: Sequence[ParsedStep],
    findings: List[Finding],
) -> None:
    has_choice = any(_has_unnegated_term(s.text, _CHOICE_RE) for s in pre_steps)
    if not has_choice:
        findings.append(
            Finding(
                code="FEAT-SEMANTIC",
                path=rel_path,
                line=sc_line,
                message="@core:pruning-topk precondition must contain unnegated Choice",
            )
        )
    has_topk_then = any(
        _step_has_no_negation(s.text)
        and bool(_TOPK_RE.search(s.text))
        and bool(_PRUNING_TERM_RE.search(s.text))
        for s in then_steps
    )
    if not has_topk_then:
        findings.append(
            Finding(
                code="FEAT-SEMANTIC",
                path=rel_path,
                line=sc_line,
                message="@core:pruning-topk outcome must have a negation-free step with Top-K and Dynamic Pruning",
            )
        )


def _clause_skips_score(clause: str) -> bool:
    """Return True if a clause directly pairs a skip verb with Value Scoring / Score without double negation."""
    if _DOUBLE_NEG_SKIP_RE.search(clause):
        return False
    m_score = _SCORE_TERM_RE.search(clause)
    if not m_score:
        return False
    for m_skip in _SKIP_SCORE_VERB_RE.finditer(clause):
        if m_skip.end() <= m_score.start():
            if _ANY_NEG_OR_PROHIBIT_PREFIX_RE.search(clause[: m_skip.start()]):
                return False
            between = clause[m_skip.end() : m_score.start()]
            if not _SKIP_SCORE_SEP_RE.search(between) and _SKIP_TO_SCORE_ALLOWED_BETWEEN_RE.match(between):
                return True
    after_score = clause[m_score.end() :]
    if re.search(
        r"^\s*(?:被\s*)?(?:跳過|略過|免除|省略|不執行|不得執行|不得呼叫|不呼叫|禁止執行|禁止呼叫|停止執行|停止呼叫)",
        after_score,
    ):
        if _ANY_NEG_OR_PROHIBIT_PREFIX_RE.search(clause[: m_score.start()]):
            return False
        return True
    return False


def _clause_has_positive_score(clause: str) -> bool:
    """Return True if a clause positively executes or asserts Value Scoring / Score."""
    if not _SCORE_TERM_RE.search(clause):
        return False
    if _clause_skips_score(clause):
        return False
    return _has_unnegated_term(clause, _SCORE_TERM_RE) or bool(_SCORE_EXEC_VERB_RE.search(clause))


def _step_executes_score_positively(step: ParsedStep) -> bool:
    """Return True if a negation-free step pairs a positive execution verb with Score in one clause."""
    if not _step_has_no_negation(step.text):
        return False
    if _SKIP_SCORE_VERB_RE.search(step.text) or _SCORE_PASSIVE_FIELD_RE.search(step.text):
        return False
    for clause in _clauses(step.text):
        if _SCORE_PASSIVE_FIELD_RE.search(clause):
            continue
        for m_score in _SCORE_TERM_RE.finditer(clause):
            for m_exec in _SCORE_EXEC_VERB_RE.finditer(clause):
                if m_exec.end() <= m_score.start():
                    between = clause[m_exec.end() : m_score.start()]
                    if not _NEGATION_RE.search(between):
                        return True
    return False


def _negate_comp_kind(kind: str) -> str:
    if kind == _COMP_STRICT_LOW:
        return _COMP_NONSTRICT_HIGH
    if kind == _COMP_NONSTRICT_HIGH:
        return _COMP_STRICT_LOW
    if kind == _COMP_STRICT_HIGH:
        return _COMP_NONSTRICT_LOW
    if kind == _COMP_NONSTRICT_LOW:
        return _COMP_STRICT_HIGH
    if kind == _COMP_EQ:
        return _COMP_NEQ
    return _COMP_EQ


def _value_satisfies_comp(value: float, kind: str, bound: float) -> bool:
    if kind == _COMP_STRICT_LOW:
        return value < bound
    if kind == _COMP_NONSTRICT_LOW:
        return value <= bound
    if kind == _COMP_EQ:
        return value == bound
    if kind == _COMP_NONSTRICT_HIGH:
        return value >= bound
    if kind == _COMP_STRICT_HIGH:
        return value > bound
    return value != bound


def _extract_comparison_specs(
    segment: str,
    *,
    is_viability: bool,
) -> List[Tuple[str, Optional[float]]]:
    """Extract (comparison_kind, optional_bound) pairs with strict/non-strict boundary preservation."""
    specs: List[Tuple[str, Optional[float]]] = []
    for match in _COMP_MODIFIER_RE.finditer(segment):
        neg_count = int(bool(match.group("neg1"))) + int(bool(match.group("neg2")))
        raw_op = match.group("op").strip()
        bound_str = match.group("bound")
        bound = float(bound_str) if bound_str is not None else None

        if raw_op in _PASS_COMP_OPS:
            if not is_viability:
                if neg_count % 2 == 1:
                    specs.append((_COMP_STRICT_LOW, bound))
                continue
            base_kind = _COMP_STRICT_HIGH
        elif raw_op in _VIOLATION_COMP_OPS:
            if not is_viability:
                continue
            base_kind = _COMP_NONSTRICT_LOW
        elif raw_op in _STRICT_LOW_COMP_OPS:
            base_kind = _COMP_STRICT_LOW
        elif raw_op in _NONSTRICT_LOW_COMP_OPS:
            base_kind = _COMP_NONSTRICT_LOW
        elif raw_op in _STRICT_HIGH_COMP_OPS:
            base_kind = _COMP_STRICT_HIGH
        elif raw_op in _NONSTRICT_HIGH_COMP_OPS:
            base_kind = _COMP_NONSTRICT_HIGH
        elif raw_op in _EQ_COMP_OPS or raw_op.startswith("="):
            base_kind = _COMP_EQ
        else:
            base_kind = _COMP_NEQ

        kind = base_kind
        for _ in range(neg_count):
            kind = _negate_comp_kind(kind)
        specs.append((kind, bound))
    return specs


def _apply_viability_span(
    span: str,
    viability_threshold: float,
    state: Dict[str, bool],
) -> None:
    m_vnum = _VIABILITY_ASSIGN_NUM_RE.search(span)
    assigned_v: Optional[float] = float(m_vnum.group(1)) if m_vnum else None
    if assigned_v is not None:
        if assigned_v <= viability_threshold:
            state["viability_failed"] = True
        else:
            state["viability_passed"] = True

    for kind, bound in _extract_comparison_specs(span, is_viability=True):
        val = bound if bound is not None else viability_threshold
        if assigned_v is not None and not _value_satisfies_comp(assigned_v, kind, val):
            state["viability_failed"] = True
            state["viability_passed"] = True
            state["viability_ambiguous"] = True
            continue

        if kind == _COMP_STRICT_LOW:
            if val <= viability_threshold:
                state["viability_failed"] = True
            elif assigned_v is None:
                state["viability_ambiguous"] = True
        elif kind == _COMP_NONSTRICT_LOW:
            if val <= viability_threshold:
                state["viability_failed"] = True
            elif assigned_v is None:
                state["viability_ambiguous"] = True
        elif kind == _COMP_EQ:
            if val <= viability_threshold:
                state["viability_failed"] = True
            else:
                state["viability_passed"] = True
        elif kind == _COMP_NONSTRICT_HIGH:
            if val > viability_threshold:
                state["viability_passed"] = True
            elif assigned_v is None or assigned_v <= viability_threshold:
                state["viability_ambiguous"] = True
        elif kind == _COMP_STRICT_HIGH:
            if val >= viability_threshold:
                state["viability_passed"] = True
            elif assigned_v is None:
                state["viability_ambiguous"] = True
        else:
            if assigned_v is None:
                state["viability_ambiguous"] = True


def _apply_goal_span(
    span: str,
    goal_threshold: float,
    state: Dict[str, bool],
) -> None:
    m_gnum = _GOAL_ASSIGN_NUM_RE.search(span)
    assigned_g: Optional[float] = float(m_gnum.group(1)) if m_gnum else None
    if assigned_g is not None:
        if assigned_g >= goal_threshold:
            state["goal_high"] = True
        else:
            state["goal_low"] = True

    for kind, bound in _extract_comparison_specs(span, is_viability=False):
        val = bound if bound is not None else goal_threshold
        if assigned_g is not None and not _value_satisfies_comp(assigned_g, kind, val):
            state["goal_high"] = True
            state["goal_low"] = True
            state["goal_ambiguous"] = True
            continue

        if kind == _COMP_STRICT_LOW:
            if val <= goal_threshold:
                state["goal_low"] = True
            elif assigned_g is None:
                state["goal_ambiguous"] = True
        elif kind == _COMP_NONSTRICT_LOW:
            if val < goal_threshold:
                state["goal_low"] = True
            elif assigned_g is None or assigned_g >= goal_threshold:
                state["goal_ambiguous"] = True
        elif kind == _COMP_EQ:
            if val >= goal_threshold:
                state["goal_high"] = True
            else:
                state["goal_low"] = True
        elif kind == _COMP_NONSTRICT_HIGH:
            if val >= goal_threshold:
                state["goal_high"] = True
            elif assigned_g is None:
                state["goal_ambiguous"] = True
        elif kind == _COMP_STRICT_HIGH:
            if val >= goal_threshold:
                state["goal_high"] = True
            elif assigned_g is None:
                state["goal_ambiguous"] = True
        else:
            if assigned_g is None:
                state["goal_ambiguous"] = True


def _step_has_disjunctive_propositions(text: str) -> bool:
    """Return True if a step links viability and goal propositions with a disjunctive 'or'."""
    events: List[Tuple[int, int, str]] = []
    for m in _VIABILITY_SUBJECT_RE.finditer(text):
        events.append((m.start(), m.end(), "v"))
    for m in _GOAL_SUBJECT_RE.finditer(text):
        events.append((m.start(), m.end(), "g"))
    for m in _GOAL_STANDALONE_RE.finditer(text):
        events.append((m.start(), m.end(), "g"))
    if not events:
        return False
    events.sort(key=lambda item: (item[0], item[1]))
    for idx in range(len(events) - 1):
        _, prev_end, prev_kind = events[idx]
        next_start, _, next_kind = events[idx + 1]
        if prev_kind == next_kind or next_start < prev_end:
            continue
        between = _COMP_OR_EQUAL_RE.sub(" ", text[prev_end:next_start])
        if _DISJUNCTIVE_CONJ_RE.search(between):
            return True
    return False


def _analyze_noul_propositions(pre_steps: Sequence[ParsedStep]) -> Dict[str, bool]:
    """Extract viability and goal proposition polarities per clause against thresholds."""
    viability_threshold = 0.10
    goal_threshold = 0.95
    for step in pre_steps:
        m_vt = _VIABILITY_THRESHOLD_RE.search(step.text)
        if m_vt:
            viability_threshold = float(m_vt.group(1))
        m_gt = _GOAL_THRESHOLD_RE.search(step.text)
        if m_gt:
            goal_threshold = float(m_gt.group(1))

    state: Dict[str, bool] = {
        "has_noul": any(_has_unnegated_term(s.text, _NOUL_OR_EARLY_STOP_RE) for s in pre_steps),
        "viability_failed": False,
        "viability_passed": False,
        "viability_ambiguous": False,
        "goal_high": False,
        "goal_low": False,
        "goal_ambiguous": False,
        "constraint_violated": False,
        "goal_reached": False,
        "disjunctive_propositions": False,
    }

    leading_disj_re = re.compile(
        r"^\s*(?:或者|或是|或|(?<![A-Za-z0-9_])or(?![A-Za-z0-9_]))",
        re.IGNORECASE,
    )
    seen_subjects: Set[str] = set()

    for step in pre_steps:
        if _step_has_disjunctive_propositions(step.text):
            state["disjunctive_propositions"] = True
        step_has_v = bool(_VIABILITY_SUBJECT_RE.search(step.text))
        step_has_g = bool(_GOAL_SUBJECT_RE.search(step.text) or _GOAL_STANDALONE_RE.search(step.text))
        if leading_disj_re.search(step.text) and (
            (step_has_v and "g" in seen_subjects) or (step_has_g and "v" in seen_subjects)
        ):
            state["disjunctive_propositions"] = True
        if step_has_v:
            seen_subjects.add("v")
        if step_has_g:
            seen_subjects.add("g")

        active_subject: Optional[str] = None
        for clause in _clauses(step.text):
            if _has_unnegated_term(clause, _CONSTRAINT_VIOLATED_RE):
                state["constraint_violated"] = True
            if _has_unnegated_term(clause, _GOAL_REACHED_RE):
                state["goal_reached"] = True

            has_comp_ops = bool(_COMP_MODIFIER_RE.search(clause))
            is_pure_vt = (
                "viability_fail_threshold" in clause
                and "viability_probability" not in clause
                and not has_comp_ops
            )
            is_pure_gt = (
                "goal_reached_threshold" in clause
                and "goal_probability" not in clause
                and not has_comp_ops
            )
            if is_pure_vt or is_pure_gt:
                continue

            v_match = _VIABILITY_SUBJECT_RE.search(clause)
            g_match = _GOAL_SUBJECT_RE.search(clause) or _GOAL_STANDALONE_RE.search(clause)

            if v_match and g_match:
                if v_match.start() <= g_match.start():
                    _apply_viability_span(
                        clause[v_match.start() : g_match.start()],
                        viability_threshold,
                        state,
                    )
                    _apply_goal_span(clause[g_match.start() :], goal_threshold, state)
                    active_subject = "goal"
                else:
                    _apply_goal_span(
                        clause[g_match.start() : v_match.start()],
                        goal_threshold,
                        state,
                    )
                    _apply_viability_span(clause[v_match.start() :], viability_threshold, state)
                    active_subject = "viability"
            elif v_match:
                _apply_viability_span(clause, viability_threshold, state)
                active_subject = "viability"
            elif g_match:
                _apply_goal_span(clause, goal_threshold, state)
                active_subject = "goal"
            elif active_subject == "viability" and has_comp_ops:
                _apply_viability_span(clause, viability_threshold, state)
            elif active_subject == "goal" and has_comp_ops:
                _apply_goal_span(clause, goal_threshold, state)

    return state


def _check_early_stop_skip_common(
    tag: str,
    rel_path: str,
    sc_line: int,
    then_steps: Sequence[ParsedStep],
    findings: List[Finding],
) -> None:
    skip_idx: Optional[int] = None
    for idx, step in enumerate(then_steps):
        step_clauses = _clauses(step.text)
        if any(_DOUBLE_NEG_SKIP_RE.search(c) for c in step_clauses):
            findings.append(
                Finding(
                    code="FEAT-SEMANTIC",
                    path=rel_path,
                    line=step.line,
                    message=f"{tag} outcome contains double negation on skipping Value Scoring",
                )
            )
            continue
        if skip_idx is None and any(_clause_skips_score(c) for c in step_clauses):
            skip_idx = idx

    if skip_idx is None:
        findings.append(
            Finding(
                code="FEAT-SEMANTIC",
                path=rel_path,
                line=sc_line,
                message=f"{tag} outcome must contain a step skipping Value Scoring / Score",
            )
        )

    has_backprop = any(
        idx != skip_idx
        and _step_has_no_negation(step.text)
        and _has_unnegated_term(step.text, _BACKPROP_RE)
        for idx, step in enumerate(then_steps)
    )
    if not has_backprop:
        findings.append(
            Finding(
                code="FEAT-SEMANTIC",
                path=rel_path,
                line=sc_line,
                message=f"{tag} outcome must have a separate step with unnegated Backpropagation",
            )
        )

    if any(_has_unnegated_term(step.text, _CONTINUE_RE) for step in then_steps):
        findings.append(
            Finding(
                code="FEAT-SEMANTIC",
                path=rel_path,
                line=sc_line,
                message=f"{tag} outcome must not assert 'continue'",
            )
        )

    for step in then_steps:
        if any(_clause_has_positive_score(c) for c in _clauses(step.text)):
            findings.append(
                Finding(
                    code="FEAT-SEMANTIC",
                    path=rel_path,
                    line=step.line,
                    message=f"{tag} outcome must not execute Value Scoring / Score positively",
                )
            )


def _check_early_stop_constraint_violated(
    rel_path: str,
    sc_line: int,
    pre_steps: Sequence[ParsedStep],
    then_steps: Sequence[ParsedStep],
    findings: List[Finding],
) -> None:
    props = _analyze_noul_propositions(pre_steps)
    viability_conflict = props["viability_failed"] and props["viability_passed"]
    goal_conflict = props["goal_high"] and props["goal_low"]
    valid_pre = (
        props["has_noul"]
        and (props["viability_failed"] or props["constraint_violated"])
        and not props["viability_passed"]
        and not props["viability_ambiguous"]
        and not props["goal_reached"]
        and not viability_conflict
        and not goal_conflict
    )
    if not valid_pre:
        findings.append(
            Finding(
                code="FEAT-SEMANTIC",
                path=rel_path,
                line=sc_line,
                message=(
                    "@core:early-stop-constraint-violated precondition must specify Early Stopping/Noul "
                    "and viability probability below threshold or constraint_violated without viability pass"
                ),
            )
        )
    _check_early_stop_skip_common(
        "@core:early-stop-constraint-violated",
        rel_path,
        sc_line,
        then_steps,
        findings,
    )


def _check_early_stop_goal_reached(
    rel_path: str,
    sc_line: int,
    pre_steps: Sequence[ParsedStep],
    then_steps: Sequence[ParsedStep],
    findings: List[Finding],
) -> None:
    props = _analyze_noul_propositions(pre_steps)
    viability_conflict = props["viability_failed"] and props["viability_passed"]
    goal_conflict = props["goal_high"] and props["goal_low"]
    valid_pre = (
        props["has_noul"]
        and ((props["viability_passed"] and props["goal_high"]) or props["goal_reached"])
        and not props["disjunctive_propositions"]
        and not props["viability_failed"]
        and not props["viability_ambiguous"]
        and not props["goal_low"]
        and not props["goal_ambiguous"]
        and not props["constraint_violated"]
        and not viability_conflict
        and not goal_conflict
    )
    if not valid_pre:
        findings.append(
            Finding(
                code="FEAT-SEMANTIC",
                path=rel_path,
                line=sc_line,
                message=(
                    "@core:early-stop-goal-reached precondition must specify Early Stopping/Noul, "
                    "viability pass, and goal_reached / goal probability above threshold without violation"
                ),
            )
        )
    _check_early_stop_skip_common(
        "@core:early-stop-goal-reached",
        rel_path,
        sc_line,
        then_steps,
        findings,
    )


def _check_early_stop_compliant_continue(
    rel_path: str,
    sc_line: int,
    pre_steps: Sequence[ParsedStep],
    then_steps: Sequence[ParsedStep],
    findings: List[Finding],
) -> None:
    props = _analyze_noul_propositions(pre_steps)
    valid_pre = (
        props["has_noul"]
        and props["viability_passed"]
        and props["goal_low"]
        and not props["disjunctive_propositions"]
        and not props["viability_failed"]
        and not props["viability_ambiguous"]
        and not props["goal_high"]
        and not props["goal_ambiguous"]
        and not props["constraint_violated"]
        and not props["goal_reached"]
    )
    if not valid_pre:
        findings.append(
            Finding(
                code="FEAT-SEMANTIC",
                path=rel_path,
                line=sc_line,
                message=(
                    "@core:early-stop-compliant-continue precondition must specify Early Stopping/Noul "
                    "with viability passed and goal probability below threshold"
                ),
            )
        )

    has_continue = any(
        _has_unnegated_term(step.text, _CONTINUE_OR_EXPLORE_RE) for step in then_steps
    )
    if not has_continue:
        findings.append(
            Finding(
                code="FEAT-SEMANTIC",
                path=rel_path,
                line=sc_line,
                message="@core:early-stop-compliant-continue outcome must contain unnegated 'continue'",
            )
        )

    for step in then_steps:
        if _has_unnegated_term(step.text, _TERMINATION_POSITIVE_RE):
            findings.append(
                Finding(
                    code="FEAT-SEMANTIC",
                    path=rel_path,
                    line=step.line,
                    message="@core:early-stop-compliant-continue outcome must not mark node as terminated/early-stopped",
                )
            )

    for step in then_steps:
        if any(_clause_skips_score(c) for c in _clauses(step.text)):
            findings.append(
                Finding(
                    code="FEAT-SEMANTIC",
                    path=rel_path,
                    line=step.line,
                    message="@core:early-stop-compliant-continue outcome must not skip Value Scoring / Score",
                )
            )

    score_idx: Optional[int] = None
    for idx, step in enumerate(then_steps):
        if _step_executes_score_positively(step):
            score_idx = idx
            break
    if score_idx is None:
        findings.append(
            Finding(
                code="FEAT-SEMANTIC",
                path=rel_path,
                line=sc_line,
                message=(
                    "@core:early-stop-compliant-continue outcome must have a negation-free step "
                    "positively executing Value Scoring / Score"
                ),
            )
        )

    has_backprop = any(
        idx != score_idx
        and _step_has_no_negation(step.text)
        and _has_unnegated_term(step.text, _BACKPROP_RE)
        for idx, step in enumerate(then_steps)
    )
    if not has_backprop:
        findings.append(
            Finding(
                code="FEAT-SEMANTIC",
                path=rel_path,
                line=sc_line,
                message=(
                    "@core:early-stop-compliant-continue outcome must contain unnegated Backpropagation "
                    "in a separate step"
                ),
            )
        )


def _check_score_backprop_golden(
    rel_path: str,
    sc_line: int,
    pre_steps: Sequence[ParsedStep],
    then_steps: Sequence[ParsedStep],
    findings: List[Finding],
) -> None:
    if not any(_has_unnegated_term(s.text, _SCORE_TERM_RE) for s in pre_steps):
        findings.append(
            Finding(
                code="FEAT-SEMANTIC",
                path=rel_path,
                line=sc_line,
                message="@core:score-backprop-golden precondition must contain unnegated Score / Value Scoring",
            )
        )
    if not any(
        _step_has_no_negation(s.text) and _has_unnegated_term(s.text, _BACKPROP_RE)
        for s in then_steps
    ):
        findings.append(
            Finding(
                code="FEAT-SEMANTIC",
                path=rel_path,
                line=sc_line,
                message="@core:score-backprop-golden outcome must contain unnegated Backpropagation",
            )
        )
    if not any(
        _step_has_no_negation(s.text) and _has_unnegated_term(s.text, _GOLDEN_RE)
        for s in then_steps
    ):
        findings.append(
            Finding(
                code="FEAT-SEMANTIC",
                path=rel_path,
                line=sc_line,
                message="@core:score-backprop-golden outcome must contain unnegated Golden Trajectory",
            )
        )


def _check_system1_auto_degrade(
    rel_path: str,
    sc_line: int,
    pre_steps: Sequence[ParsedStep],
    then_steps: Sequence[ParsedStep],
    findings: List[Finding],
) -> None:
    all_steps = list(pre_steps) + list(then_steps)
    for step in all_steps:
        if _KEVH_L1_ZERO_RE.search(step.text):
            findings.append(
                Finding(
                    code="FEAT-SEMANTIC",
                    path=rel_path,
                    line=step.line,
                    message="@core:system1-auto-degrade must not contain KEVH_L1_ENABLED=0",
                )
            )

    has_actor = any(_has_unnegated_term(s.text, _SYSTEM1_ACTOR_RE) for s in pre_steps)
    has_abnormal = any(_has_unnegated_term(s.text, _ABNORMAL_TRIGGER_RE) for s in pre_steps)
    if not (has_actor and has_abnormal):
        findings.append(
            Finding(
                code="FEAT-SEMANTIC",
                path=rel_path,
                line=sc_line,
                message=(
                    "@core:system1-auto-degrade precondition must contain Fast Evaluator/System 1 "
                    "and unnegated timeout/unavailable/abnormal trigger"
                ),
            )
        )

    for step in then_steps:
        for clause in _clauses(step.text):
            if _NEGATED_DEGRADE_RE.search(clause) or (
                _FALLBACK_TARGET_RE.search(clause) and not _has_unnegated_term(clause, _FALLBACK_TARGET_RE)
            ):
                findings.append(
                    Finding(
                        code="FEAT-SEMANTIC",
                        path=rel_path,
                        line=step.line,
                        message="@core:system1-auto-degrade outcome must not negate fallback degradation",
                    )
                )

    has_degrade = any(
        _step_has_no_negation(s.text)
        and bool(_DEGRADE_VERB_RE.search(s.text))
        and bool(_FALLBACK_TARGET_RE.search(s.text))
        for s in then_steps
    )
    if not has_degrade:
        findings.append(
            Finding(
                code="FEAT-SEMANTIC",
                path=rel_path,
                line=sc_line,
                message=(
                    "@core:system1-auto-degrade outcome must have a negation-free step switching to "
                    "Heuristic Rules or local lightweight model"
                ),
            )
        )


def _check_manual_rollback_env(
    rel_path: str,
    sc_line: int,
    pre_steps: Sequence[ParsedStep],
    then_steps: Sequence[ParsedStep],
    findings: List[Finding],
) -> None:
    all_steps = list(pre_steps) + list(then_steps)
    for step in all_steps:
        if _ABNORMAL_TRIGGER_RE.search(step.text):
            findings.append(
                Finding(
                    code="FEAT-SEMANTIC",
                    path=rel_path,
                    line=step.line,
                    message="@core:manual-rollback-env must not mix timeout/abnormal triggers",
                )
            )

    if not any(_has_unnegated_term(s.text, _KEVH_L1_ZERO_RE) for s in pre_steps):
        findings.append(
            Finding(
                code="FEAT-SEMANTIC",
                path=rel_path,
                line=sc_line,
                message="@core:manual-rollback-env precondition must contain unnegated KEVH_L1_ENABLED=0",
            )
        )

    stop_idx: Optional[int] = None
    for idx, step in enumerate(then_steps):
        if _DOUBLE_NEG_STOP_RE.search(step.text) or _KEEP_SYSTEM1_REVERSAL_RE.search(step.text):
            findings.append(
                Finding(
                    code="FEAT-SEMANTIC",
                    path=rel_path,
                    line=step.line,
                    message="@core:manual-rollback-env outcome contains double negation or reversal on stopping System 1",
                )
            )
            continue
        for clause in _clauses(step.text):
            if _ROLLBACK_L2_TARGET_RE.search(clause) and not _has_unnegated_term(clause, _ROLLBACK_L2_TARGET_RE):
                findings.append(
                    Finding(
                        code="FEAT-SEMANTIC",
                        path=rel_path,
                        line=step.line,
                        message="@core:manual-rollback-env outcome must not negate l2_only / fallback target",
                    )
                )
            if stop_idx is None and _SYSTEM1_ACTOR_RE.search(clause):
                for m_stop in _STOP_SYSTEM1_VERB_RE.finditer(clause):
                    if not _NEGATION_RE.search(clause[: m_stop.start()]):
                        stop_idx = idx
                        break

    if stop_idx is None:
        findings.append(
            Finding(
                code="FEAT-SEMANTIC",
                path=rel_path,
                line=sc_line,
                message="@core:manual-rollback-env outcome must contain a step disabling/bypassing Fast Evaluator / System 1",
            )
        )

    has_l2_step = any(
        idx != stop_idx and _has_unnegated_term(step.text, _ROLLBACK_L2_TARGET_RE)
        for idx, step in enumerate(then_steps)
    )
    if not has_l2_step:
        findings.append(
            Finding(
                code="FEAT-SEMANTIC",
                path=rel_path,
                line=sc_line,
                message=(
                    "@core:manual-rollback-env outcome must have a separate step with unnegated "
                    "l2_only / Heuristic Rules / local lightweight model"
                ),
            )
        )


def _check_trajectory_private_isolation(
    rel_path: str,
    sc_line: int,
    pre_steps: Sequence[ParsedStep],
    then_steps: Sequence[ParsedStep],
    findings: List[Finding],
) -> None:
    bad_public_step = _has_unnegated_public_write(list(pre_steps) + list(then_steps))
    if bad_public_step is not None:
        findings.append(
            Finding(
                code="FEAT-SEMANTIC",
                path=rel_path,
                line=bad_public_step.line,
                message="@core:trajectory-private-isolation contains unnegated positive public write",
            )
        )

    has_chosen = any(_has_unnegated_term(s.text, _CHOSEN_RE) for s in pre_steps)
    has_rejected = any(_has_unnegated_term(s.text, _REJECTED_RE) for s in pre_steps)
    if not (has_chosen and has_rejected):
        findings.append(
            Finding(
                code="FEAT-SEMANTIC",
                path=rel_path,
                line=sc_line,
                message="@core:trajectory-private-isolation precondition must contain Chosen and Rejected",
            )
        )

    private_write_idx: Optional[int] = None
    for idx, step in enumerate(then_steps):
        if (
            _step_has_no_negation(step.text)
            and _PRIVATE_WRITE_VERB_RE.search(step.text)
            and _PRIVATE_DIR_RE.search(step.text)
        ):
            private_write_idx = idx
            break
    if private_write_idx is None:
        findings.append(
            Finding(
                code="FEAT-SEMANTIC",
                path=rel_path,
                line=sc_line,
                message="@core:trajectory-private-isolation outcome must have a negation-free step writing to .private/",
            )
        )

    has_prohibit_public = any(
        idx != private_write_idx
        and any(_clause_prohibits_public_write(c) for c in _clauses(step.text))
        for idx, step in enumerate(then_steps)
    )
    if not has_prohibit_public:
        findings.append(
            Finding(
                code="FEAT-SEMANTIC",
                path=rel_path,
                line=sc_line,
                message=(
                    "@core:trajectory-private-isolation outcome must have a separate step prohibiting "
                    "writes to public directory / public_sample"
                ),
            )
        )


def _clause_has_valid_no_persist(clause: str) -> bool:
    for match in _NO_PERSIST_TERM_RE.finditer(clause):
        before = clause[: match.start()]
        after = clause[match.end() :]
        if _NO_PERSIST_SCOPED_AFTER_RE.search(after) and not (
            "任何" in after and not re.search(r"(?:公開|public_sample|\.private|私密|備援|暫存|本地|遠端|外部|其他)", after, re.IGNORECASE)
        ):
            continue
        if _NO_PERSIST_SCOPED_BEFORE_RE.search(before):
            continue
        if match.group(0) in ("不落盤", "不寫入"):
            if not _REVERSED_BARE_NO_PERSIST_PREFIX_RE.search(before):
                return True
        elif not _REVERSED_VERB_NO_PERSIST_PREFIX_RE.search(before):
            return True
    return False


def _has_valid_private_unavailable(pre_steps: Sequence[ParsedStep]) -> bool:
    for step in pre_steps:
        for clause in _clauses(step.text):
            m_priv = _PRIVATE_DIR_UNAVAILABLE_RE.search(clause)
            if not m_priv:
                continue
            if _PRIVATE_UNAVAIL_REVERSAL_PREFIX_RE.search(clause[: m_priv.start()]):
                continue
            for m_term in _PRIVATE_UNAVAIL_TERM_RE.finditer(clause):
                if m_term.start() >= m_priv.start():
                    prefix = clause[m_priv.start() : m_term.start()]
                    if not _PRIVATE_UNAVAIL_REVERSAL_PREFIX_RE.search(prefix):
                        return True
    return False


def _has_private_positive_contradiction(pre_steps: Sequence[ParsedStep]) -> Optional[ParsedStep]:
    for step in pre_steps:
        for clause in _clauses(step.text):
            for m_term in _PRIVATE_UNAVAIL_TERM_RE.finditer(clause):
                if _PRIVATE_UNAVAIL_REVERSAL_PREFIX_RE.search(clause[: m_term.start()]):
                    return step
            for m_pos in _PRIVATE_POSITIVE_STATE_RE.finditer(clause):
                before = clause[: m_pos.start()]
                after = clause[m_pos.end() :]
                if not _NEGATION_RE.search(before) and not _TRAILING_NEG_RE.search(after):
                    return step
    return None


def _has_unnegated_any_persist_write(steps: Sequence[ParsedStep]) -> Optional[ParsedStep]:
    for step in steps:
        for clause in _clauses(step.text):
            for m_act in _PERSIST_WRITE_ACTION_RE.finditer(clause):
                if not _is_valid_action_prohibition(clause[: m_act.start()]):
                    return step
    return None


def _clause_has_valid_explicit_error(clause: str) -> bool:
    for match in _EXPLICIT_ERROR_TERM_RE.finditer(clause):
        if not _NEGATED_ERROR_PREFIX_RE.search(clause[: match.start()]):
            return True
    return False


def _check_trajectory_fail_closed(
    rel_path: str,
    sc_line: int,
    pre_steps: Sequence[ParsedStep],
    then_steps: Sequence[ParsedStep],
    findings: List[Finding],
) -> None:
    bad_public_step = _has_unnegated_public_write(list(pre_steps) + list(then_steps))
    if bad_public_step is not None:
        findings.append(
            Finding(
                code="FEAT-SEMANTIC",
                path=rel_path,
                line=bad_public_step.line,
                message="@core:trajectory-fail-closed contains unnegated positive public write",
            )
        )

    bad_persist_step = _has_unnegated_any_persist_write(then_steps)
    if bad_persist_step is not None:
        findings.append(
            Finding(
                code="FEAT-SEMANTIC",
                path=rel_path,
                line=bad_persist_step.line,
                message="@core:trajectory-fail-closed outcome contains unnegated persistence write action",
            )
        )

    has_private_env_empty = any(_has_unnegated_term(s.text, _PRIVATE_ENV_EMPTY_RE) for s in pre_steps)
    has_private_unavail = _has_valid_private_unavailable(pre_steps)
    contradiction_step = _has_private_positive_contradiction(pre_steps)
    if not (has_private_env_empty or has_private_unavail) or contradiction_step is not None:
        findings.append(
            Finding(
                code="FEAT-SEMANTIC",
                path=rel_path,
                line=contradiction_step.line if contradiction_step is not None else sc_line,
                message=(
                    "@core:trajectory-fail-closed precondition must specify KEV_HARNESS_PRIVATE_DIR=\"\" "
                    "or unreversed unavailable/unmounted private directory without positive availability"
                ),
            )
        )

    for step in list(pre_steps) + list(then_steps):
        if _DISABLE_FAIL_CLOSED_RE.search(step.text):
            findings.append(
                Finding(
                    code="FEAT-SEMANTIC",
                    path=rel_path,
                    line=step.line,
                    message="@core:trajectory-fail-closed must not disable or bypass fail-closed",
                )
            )

    fail_closed_idx: Optional[int] = None
    for idx, step in enumerate(then_steps):
        if _PERSIST_REVERSAL_RE.search(step.text):
            findings.append(
                Finding(
                    code="FEAT-SEMANTIC",
                    path=rel_path,
                    line=step.line,
                    message="@core:trajectory-fail-closed outcome contains reversal on persistence rejection",
                )
            )
            continue
        clauses = _clauses(step.text)
        has_no_persist = any(_clause_has_valid_no_persist(c) for c in clauses)
        has_explicit_error = any(_clause_has_valid_explicit_error(c) for c in clauses)
        if fail_closed_idx is None and (has_no_persist or has_explicit_error):
            fail_closed_idx = idx
    if fail_closed_idx is None:
        findings.append(
            Finding(
                code="FEAT-SEMANTIC",
                path=rel_path,
                line=sc_line,
                message="@core:trajectory-fail-closed outcome must reject persistence or raise explicit error",
            )
        )

    has_prohibit_fallback = any(
        idx != fail_closed_idx
        and any(_clause_prohibits_public_write(c) for c in _clauses(step.text))
        for idx, step in enumerate(then_steps)
    )
    if not has_prohibit_fallback:
        findings.append(
            Finding(
                code="FEAT-SEMANTIC",
                path=rel_path,
                line=sc_line,
                message=(
                    "@core:trajectory-fail-closed outcome must prohibit fallback writes to "
                    "public_sample or public paths"
                ),
            )
        )


_CORE_VALIDATORS: Dict[
    str,
    Callable[[str, int, Sequence[ParsedStep], Sequence[ParsedStep], List[Finding]], None],
] = {
    "@core:pruning-topk": _check_pruning_topk,
    "@core:early-stop-constraint-violated": _check_early_stop_constraint_violated,
    "@core:early-stop-goal-reached": _check_early_stop_goal_reached,
    "@core:early-stop-compliant-continue": _check_early_stop_compliant_continue,
    "@core:score-backprop-golden": _check_score_backprop_golden,
    "@core:system1-auto-degrade": _check_system1_auto_degrade,
    "@core:manual-rollback-env": _check_manual_rollback_env,
    "@core:trajectory-private-isolation": _check_trajectory_private_isolation,
    "@core:trajectory-fail-closed": _check_trajectory_fail_closed,
}


def _check_core_tags_and_semantics(
    parsed_by_path: Dict[str, ParsedFeature],
    findings: List[Finding],
) -> None:
    tag_occurrences: Dict[str, List[Tuple[str, ParsedScenario]]] = {}

    for rel_path, parsed in sorted(parsed_by_path.items()):
        for line, tag in parsed.tags:
            if tag.startswith("@core:"):
                findings.append(
                    Finding(
                        code="FEAT-TAG",
                        path=rel_path,
                        line=line,
                        message=f"core tag {tag} must decorate a Scenario, not Feature",
                    )
                )
        for sc in parsed.scenarios:
            for ex in sc.examples:
                for line, tag in ex.tags:
                    if tag.startswith("@core:"):
                        findings.append(
                            Finding(
                                code="FEAT-TAG",
                                path=rel_path,
                                line=line,
                                message=f"core tag {tag} must decorate a Scenario, not Examples",
                            )
                        )
            sc_core_tags = [tag for _, tag in sc.tags if tag.startswith("@core:")]
            if len(sc_core_tags) > 1:
                findings.append(
                    Finding(
                        code="FEAT-TAG",
                        path=rel_path,
                        line=sc.line,
                        message=(
                            "each Scenario may carry at most one @core:* tag; found: "
                            + ", ".join(sc_core_tags)
                        ),
                    )
                )
            for line, tag in sc.tags:
                if not tag.startswith("@core:"):
                    continue
                if tag not in CORE_TAG_FILE_MAP:
                    findings.append(
                        Finding(
                            code="FEAT-TAG",
                            path=rel_path,
                            line=line,
                            message=f"unknown @core:* tag: {tag}",
                        )
                    )
                    continue
                tag_occurrences.setdefault(tag, []).append((rel_path, sc))

    for tag, expected_path in CORE_TAG_FILE_MAP.items():
        occs = tag_occurrences.get(tag, [])
        if not occs:
            if expected_path in parsed_by_path:
                findings.append(
                    Finding(
                        code="FEAT-TAG",
                        path=expected_path,
                        message=f"missing required core tag {tag} in {expected_path}",
                    )
                )
            continue

        if len(occs) > 1:
            for occ_path, occ_sc in occs:
                findings.append(
                    Finding(
                        code="FEAT-TAG",
                        path=occ_path,
                        line=occ_sc.line,
                        message=f"duplicate core tag {tag}",
                    )
                )

        has_in_expected = False
        for occ_path, occ_sc in occs:
            if occ_path != expected_path:
                findings.append(
                    Finding(
                        code="FEAT-TAG",
                        path=occ_path,
                        line=occ_sc.line,
                        message=f"core tag {tag} must be placed in {expected_path}, not {occ_path}",
                    )
                )
            else:
                has_in_expected = True

        if not has_in_expected and expected_path in parsed_by_path:
            findings.append(
                Finding(
                    code="FEAT-TAG",
                    path=expected_path,
                    message=f"missing required core tag {tag} in {expected_path}",
                )
            )

        if len(occs) == 1 and has_in_expected:
            occ_path, occ_sc = occs[0]
            bg_steps = parsed_by_path[occ_path].background_steps
            validator = _CORE_VALIDATORS[tag]
            for expanded_steps in _expand_scenario_steps(occ_sc):
                pre_steps = list(bg_steps) + [s for s in expanded_steps if s.phase == "pre"]
                then_steps = [s for s in expanded_steps if s.phase == "then"]
                validator(occ_path, occ_sc.line, pre_steps, then_steps, findings)


def _check_action_primitive_coverage(
    non_comment_texts: Sequence[str],
    primitives: Sequence[Tuple[str, str]],
    findings: List[Finding],
) -> None:
    combined = "\n".join(non_comment_texts)
    for en_name, zh_name in primitives:
        en_re = _term_pattern(en_name, ignore_case=False)
        if not en_re.search(combined) and zh_name not in combined:
            findings.append(
                Finding(
                    code="FEAT-PRIMITIVE-COVERAGE",
                    path="features",
                    message=f"missing action primitive coverage across features: {en_name} ({zh_name})",
                )
            )


def _check_step_model_tokens(
    step: ParsedStep,
    rel_path: str,
    concrete_models: Set[str],
    lowered_models: Set[str],
    expected_msg: str,
    findings: List[Finding],
) -> None:
    seen_spans: Set[Tuple[int, int]] = set()

    def _maybe_report(model_val: str, span: Tuple[int, int]) -> None:
        if span in seen_spans:
            return
        model_lower = model_val.lower()
        if model_val in concrete_models or model_lower in lowered_models:
            return
        if model_lower in _NON_MODEL_HYPHEN_TERMS:
            return
        seen_spans.add(span)
        findings.append(
            Finding(
                code="FEAT-MODEL",
                path=rel_path,
                line=step.line,
                message=f"unknown model_id {model_val!r} in step; expected one of {expected_msg}",
            )
        )

    for match in _STEP_EXPLICIT_MODEL_RE.finditer(step.text):
        prefix = match.group("prefix").lower()
        model_val = match.group("model")
        model_lower = model_val.lower()
        is_explicit_key = prefix.startswith(("模型", "model_id"))
        is_model_shaped = (
            model_lower.startswith(("kev-", "laya-", "unknown-"))
            or "-model" in model_lower
        )
        if is_explicit_key or is_model_shaped:
            _maybe_report(model_val, match.span("model"))

    for match in _STEP_ACTOR_FOLLOWED_MODEL_RE.finditer(step.text):
        _maybe_report(match.group("model"), match.span("model"))

    for match in _STEP_MODEL_SHAPE_TOKEN_RE.finditer(step.text):
        _maybe_report(match.group("model"), match.span("model"))


def _check_concrete_model_ids(
    parsed: ParsedFeature,
    concrete_models: Set[str],
    findings: List[Finding],
) -> None:
    if not concrete_models:
        return
    expected_msg = ", ".join(sorted(concrete_models))
    lowered_models = {m.lower() for m in concrete_models}

    for step in parsed.background_steps:
        _check_step_model_tokens(step, parsed.path, concrete_models, lowered_models, expected_msg, findings)

    for sc in parsed.scenarios:
        for ex in sc.examples:
            if "model_id" not in ex.header:
                continue
            col_idx = ex.header.index("model_id")
            for row_line, row in ex.rows:
                if col_idx < len(row):
                    model_val = row[col_idx]
                    if model_val not in concrete_models:
                        findings.append(
                            Finding(
                                code="FEAT-MODEL",
                                path=parsed.path,
                                line=row_line,
                                message=f"unknown model_id {model_val!r}; expected one of {expected_msg}",
                            )
                        )

        for expanded_steps in _expand_scenario_steps(sc):
            for step in expanded_steps:
                _check_step_model_tokens(
                    step, parsed.path, concrete_models, lowered_models, expected_msg, findings
                )


def check(root: Path) -> List[Finding]:
    """Validate Gherkin feature files, ubiquitous language terms, core tags, and semantic polarity."""
    findings: List[Finding] = []
    forbidden_synonyms, abstract_term, primitives, concrete_models = _load_terms_config(root, findings)

    forbidden_rules: List[Tuple[str, str, re.Pattern[str]]] = [
        (syn, canonical, _term_pattern(syn, ignore_case=syn.isascii()))
        for syn, canonical in sorted(forbidden_synonyms.items())
    ]

    abstract_candidates: List[str] = [_FORBIDDEN_CONCEPT_NAME]
    if abstract_term and abstract_term != _FORBIDDEN_CONCEPT_NAME:
        abstract_candidates.append(abstract_term)
    abstract_rules: List[Tuple[str, re.Pattern[str]]] = [
        (term, _term_pattern(term, ignore_case=True))
        for term in abstract_candidates
    ]

    discovered_paths = _discover_feature_files(root)
    discovered_set = set(discovered_paths)
    for req_path in REQUIRED_FEATURE_FILES:
        if req_path not in discovered_set:
            findings.append(
                Finding(
                    code="FEAT-MISSING",
                    path=req_path,
                    message=f"missing required feature file: {req_path}",
                )
            )

    parsed_by_path: Dict[str, ParsedFeature] = {}
    non_comment_texts: List[str] = []

    for rel_path in discovered_paths:
        fpath = root / rel_path
        try:
            text = fpath.read_text(encoding="utf-8")
        except UnicodeDecodeError as exc:
            findings.append(
                Finding(
                    code="FEAT-SYNTAX",
                    path=rel_path,
                    message=f"failed to decode UTF-8 feature file: {exc.reason}",
                )
            )
            continue
        except OSError as exc:
            detail = exc.strerror or type(exc).__name__
            findings.append(
                Finding(
                    code="FEAT-SYNTAX",
                    path=rel_path,
                    message=f"failed to read feature file: {detail}",
                )
            )
            continue

        _scan_lexical_lines(rel_path, text, forbidden_rules, abstract_rules, findings)
        parsed = _parse_feature_file(rel_path, text, findings)
        parsed_by_path[rel_path] = parsed
        _check_concrete_model_ids(parsed, concrete_models, findings)
        non_comment_lines = [
            line for line in text.splitlines() if line.strip() and not line.lstrip().startswith("#")
        ]
        non_comment_texts.append("\n".join(non_comment_lines))

    _check_core_tags_and_semantics(parsed_by_path, findings)
    if parsed_by_path:
        _check_action_primitive_coverage(non_comment_texts, primitives, findings)

    deduped = sorted(
        set(findings),
        key=lambda f: (f.path, f.line if f.line is not None else 0, f.code, f.message),
    )
    return deduped
