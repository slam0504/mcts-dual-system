M1（p1）第 4 輪（R4）已針對 R3 審計與審查指出之具體可靜態判定缺口修齊 Python 3.9 靜態相容性防護，並消除 `Literal[1 | 2]` 誤判與匯入期初始化開銷，雙版本 Python 3.9.6 與 3.15.2 測試及架構邊界檢查全數綠燈通過。

- **紅燈與測試零削弱**：紅燈 SHA `8f8c20f211106d0c913783a3cc4476468fafe6e3` 原有 5 支測試名稱、`AC-ASSERT`、`_record_source` 與既有斷言全數保留（對 `tests/` 維持純新增、`0` 刪除行），R4 於 `tests/test_engine_pysyntax.py` 新增 `zip | partial`、`type`／`Type[...]` 參數與區域輔助函式型別聯集、`namedtuple`／`types.new_class`／函式式 `Enum` 類別工廠聯集、`**options`／`**opts` 字典變數展開關鍵字反例，以及 `cast(Literal[1 | 2], 3)`、`x: int` 位元 OR 與 `Mask(1) | Mask(2)` 正例。
- **R4 B2 具體可靜態判定缺口修補**：於 `src/mcts_engine/config.py`（非宣稱任意動態 Python 型別推論，僅涵蓋可靜態溯源之形式）：(1) `_classify_runtime_object()` 在所有 `call_guard` 分支一併保留 `isinstance(obj, type)` 與 `Enum` 子類別屬性，使 `zip | partial` 等同時具呼叫守衛之內建／標準庫型別做執行期 `|` 時能被檢出；(2) 將 `collections.namedtuple`、`types.new_class` 與多參數／`names=` 函式式 `Enum` 建立納入類別工廠，單參數 `Mask(1)` 值查表維持實例放行；(3) 辨識標註為 `builtins.type`／`typing.Type`（含 `type[...]`、`Type[...]`、`Optional`/`Union` 型別物件分支）之函式參數，並對本檔區域輔助函式支援有界深度（`<= 2`）實參符號傳遞檢查（不誤傷 `x: int` 實例位元 OR）；(4) 追蹤字典常值、`dict(...)`、`.copy()`、`d1 | d2` 與原地鍵更新（`d["k"] = ...`、`.update(...)`、`.setdefault(...)`）之靜態字串鍵集合以攔截 `zip(..., **options)` 與 `dataclass(**opts)`。
- **R4 S5 `Literal` 值上下文與惰性初始化**：對 `Literal[...]`（含 `typing_extensions.Literal`）於 `visit_Subscript` 內暫時解除外層 `cast`/`isinstance` 無條件型別深度，使 `cast(Literal[1 | 2], 3)` 合法放行而 `cast(Literal[1] | Literal[2], 1)` 仍被攔截；並將標準庫路徑與內建符號表改為首次呼叫 `check_py39_source_compatibility()` 時才惰性初始化（消除 `import mcts_engine.config` 與 `load_config()` 啟動開銷），違規輸出保序去重。
- **R1–R3 既有修正維持通過**：`_read_config_json()` `Decimal` 精度前置檢查維持通過；`src/mcts_engine/models.py` 維持 `@dataclass(frozen=True)` 且內部 `dict` 欄位遵守跨里程碑唯讀／淺拷貝責任約定。
- **雙版本與邊界檢查**：`test_engine_*.py` 5 支測試於 `PY_OLD`（Python 3.9.6）與 `PY_NEW`（Python 3.15.2）皆 `OK`，`verify_arch.py --all` 皆輸出 `PASS`，工作樹僅修改 `src/mcts_engine/config.py` 與 `tests/test_engine_pysyntax.py` 且無任何 `__pycache__`。

## 目前狀態

| 項目 | 內容 |
|---|---|
| 階段／里程碑 | `p1` / `M1: 專案骨架、設定載入與 Schema 驗證器`（R4 已提交並推送，送交 R4 獨立審計與審查） |
| 分支／Worktree | `feat/mcts-engine-p2-p1`（`../mcts-dual-system-p1`） |
| 紅燈 Commit SHA | `8f8c20f211106d0c913783a3cc4476468fafe6e3` |
| R1 受審 Commit SHA | `29c6cd639f3e572d31a8809fc9cc28c39958d2d7` |
| R2 受審 Commit SHA | `3493f12d2b04d4dd62522be8e912b2588c57cf60` |
| R3 受審 Commit SHA | `c6d700f936e645a19a85d4418f5836e02149072f` |
| R4 綠燈 Commit SHA | `bdedeb2b6b36966558473eed20d1ced725827e3f` |
| 測試檔變更 | 保留紅燈以來全部既有 5 支測試與 `AC-ASSERT`（`tests/` 刪除行數 `0`），新增 R2／R3／R4 回歸正反例 |

## 已做的決定

- **A4 假設確認**：掃描全部 `src/**/*.py`、`tests/**/*.py` 與 `scripts/**/*.py`，確認 Phase 1 與 M1 檔案首行皆為 `from __future__ import annotations` 且全數通過強化後之 `check_py39_source_compatibility()`。
- **B1 Decimal 前置邊界檢查（R2 已解除）**：`_read_config_json()` 同步以 `json.loads(..., parse_float=Decimal, parse_int=Decimal, parse_constant=_reject_nonfinite)` 精確核對 `ece_max`、`per_round_ms`（禁浮點 token）、`full_run_max_seconds`、`max_effect_seconds`、`early_stopping` 門檻與 `search` 參數上下界；合法檔案輸出仍維持 `int`/`float` 原契約。
- **B2／S4／S5 可靜態判定符號溯源與安全標準庫內省（R3–R4 收斂，不涵蓋任意動態 Python 型別推論）**：
  - 移除對本機變數與類別成員屬性的 `_is_pascal_case` 大小寫推測與固定模組白名單。
  - 建立惰性初始化（僅於呼叫 `check_py39_source_compatibility()` 時建立）之安全標準庫內省器：排除副作用／GUI 頂層模組黑名單並確認 `spec.origin` 屬於標準庫（非 `site-packages`/`dist-packages`）後，以 `isinstance(obj, type)` 與 `typing`/`types`/`collections.abc` 型別表單識別標準庫型別，並在具備 `call_guard` 之物件（如 `builtins.zip`、`functools.partial`）上同時保留型別屬性，讓 `zip | partial` 被攔截而 `re.IGNORECASE`、`IntFlag` 成員與 `Mask(1) | Mask(2)` 等實例自然放行。
  - 涵蓋 `dataclasses.dataclass`、`dataclasses.make_dataclass`、`collections.namedtuple`、`types.new_class`、多參數／`names=` 函式式 `Enum` 建立、`builtins.zip`、`builtins.isinstance`、`builtins.issubclass`、`typing.cast`、`TypeAlias` 與 `typing` 型別工廠之別名傳遞；支援 `type`／`Type[...]` 參數型別標註、有界深度（`<= 2`）本檔區域函式實參傳遞、`**dict` 靜態字串鍵集合追蹤，以及 `Literal[...]` 值參數上下文放行。
  - 遞迴收集本檔巢狀 `ClassDef` 限定路徑，並對專案內部模組做純 AST 靜態查表（不執行專案檔、不產生 `__pycache__`）。
- **R1 Auditor S1/S2 與 Reviewer S2 區分及共用模型內部字典約定**：
  - R1 Auditor 的 `S1`（新增僅由 Schema 攔截之 Shadow Mode 與 `additionalProperties` 反例）及 R1 Auditor `S2`／Reviewer `S1`（`_validate_node()` 拒絕非字串字典鍵並統一轉為 `ConfigError`）已於 R2 完成並驗證解除。
  - R1／R2 Reviewer 的 `S2`（及 Auditor 領域提醒）所指 `src/mcts_engine/models.py` 內部 `dict` 欄位（`ChoiceResult.probabilities`、`NoulResult.applied_thresholds`、`EngineResult.search_tree_snapshot`）：`src/mcts_engine/models.py` 已達成 M1 `@dataclass(frozen=True)`（禁用 `slots=True`）規格契約，且未在 R2 或 R3 修改；其內部 `dict` 欄位採跨里程碑唯讀／跨邊界淺拷貝且禁止原地改寫之責任約定，將於 M4（System 1 Adapter）、M6（平行評估執行緒隔離）至 M9（端到端迴圈）嚴格遵守。
- **執行期零依賴**：`pyproject.toml` 鎖定 `requires-python = ">=3.9"`、`dependencies = []` 與 `src` 佈局。

## 已驗證／未驗證

- **已驗證（R4 雙版本全過）**：
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src $PY_OLD -m unittest discover -s tests -p "test_engine_*.py" -v` → 5 支全通過（Python 3.9.6）。
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src $PY_NEW -m unittest discover -s tests -p "test_engine_*.py" -v` → 5 支全通過（Python 3.15.2）。
  - `PYTHONDONTWRITEBYTECODE=1 $PY_OLD scripts/verify_arch.py --root . --all` 與 `$PY_NEW scripts/verify_arch.py --root . --all` → 於 3.9.6 與 3.15.2 皆輸出 `PASS`。
  - `git diff 8f8c20f211106d0c913783a3cc4476468fafe6e3 --numstat -- tests/` → `tests/test_engine_config.py` 與 `tests/test_engine_pysyntax.py` 刪除行數均為 `0`。
  - 工作樹完全乾淨（`git status --porcelain --untracked-files=all` 為空），R4 commit `bdedeb2b6b36966558473eed20d1ced725827e3f` 已推送至 `origin/feat/mcts-engine-p2-p1`。
  - 部分驗收 `ac_trace.py --run --cases MCTS_S01_1 MCTS_S01_2 MCTS_S01_3 MCTS_S01_4 MCTS_S01_5 --red-evidence ../mcts-dual-system-records/mcts-engine-p2/red-p1.md` → 結束碼 `3`（`結論：通過`，5/5 通過，報告存於 `../mcts-dual-system-records/mcts-engine-p2/partial-run-p1-r4.md`）。
- **待整合階段執行項目**：
  - 完整全套 `ac_trace.py --run`（無 `--cases`）與雙版本全測試探索由整合者於 `pre-audit.sh` 及 4.6 `chore(verify)` 執行。

## 下一步

1. 完成 R4 `pre-audit.sh`、Milestone Audit（`audit-m1-r4.md`）與獨立程式碼審查（`review-p1-r4.md`）。
2. R4 三關卡皆通過後，以 `bdedeb2b6b36966558473eed20d1ced725827e3f` 作為 `Reviewed-SHA` 執行 4.5 squash 合併與 4.6 `chore(verify)`，再平行啟動 W2（M2、M3、M4）。

## 環境設定

- 必要環境變數：`PYTHONDONTWRITEBYTECODE=1`、`PYTHONPATH=src`
- 雙版本直譯器：`PY_OLD`（Python 3.9.6）與 `PY_NEW`（Python 3.15.2）

## 相關連結

- `docs/plans/mcts-engine-p2.md`
- `docs/acceptance/mcts-engine-p2.md`
- `docs/acceptance/mcts-engine-p2.tests.md`
- `../mcts-dual-system-records/mcts-engine-p2/red-p1.md`
- `../mcts-dual-system-records/mcts-engine-p2/review-p1-r1.md`
- `../mcts-dual-system-records/mcts-engine-p2/review-p1-r2.md`
- `../mcts-dual-system-records/mcts-engine-p2/review-p1-r3.md`
- `../mcts-dual-system-records/mcts-engine-p2/partial-run-p1-r2.md`
- `../mcts-dual-system-records/mcts-engine-p2/partial-run-p1-r3.md`
- `../mcts-dual-system-records/mcts-engine-p2/partial-run-p1-r4.md`
- `../mcts-dual-system-records/mcts-engine-p2/acceptance-approval-v1.md`
- `pyproject.toml`
- `src/mcts_engine/__init__.py`
- `src/mcts_engine/errors.py`
- `src/mcts_engine/models.py`
- `src/mcts_engine/schema_check.py`
- `src/mcts_engine/config.py`
- `tests/test_engine_config.py`
- `tests/test_engine_pysyntax.py`
