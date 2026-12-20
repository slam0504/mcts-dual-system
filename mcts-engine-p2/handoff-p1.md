M1（p1）第 6 輪（R6）已在既有 5 項靜態 AST 封閉邊界內徹底根除 `review-p1-r5.md`／`audit-m1-r5.md` 唯一阻塞 `B3`（隔離未執行與條件式作用域對外層 `dict_box`／符號狀態之修改）並一併修正 `S7`（支援 `del` 元組／串列巢狀目標），遵守 `S5` 重用既有盒複製與分支合併機制，雙版本 Python 3.9.6 與 3.15.2 測試及架構邊界檢查全數綠燈通過。

- **根除 `B3` 與修正 `S7`（遵守 `S5` 共用輔助不膨脹）**：於 `src/mcts_engine/config.py` `_Py39RuntimeVisitor` 抽出共用 `_static_truthiness`、`_static_iterable_state`、`_run_in_isolated_scopes`、`_merge_frame_lists`／`_merge_states`、`_visit_stmt_block` 與 `_apply_delete_target`；將未呼叫 `FunctionDef`／`AsyncFunctionDef`／`Lambda` 本體、`Return`／`Raise`／`Break`／`Continue` 後續死碼、短路 `BoolOp`（`False and ...`、`True or ...`）、`If`／`IfExp` 死分支、必空 `For`／`While False`／推導式及惰性 `GeneratorExp` 統一包入 `_run_in_isolated_scopes`（仍檢查內部違規但絕不污染外層 `dict_box`），對動態條件與 `Try`／`ExceptHandler` 執行 `before | branch` 聯集合併，並支援 `del (opts["strict"],)` 等巢狀元組／串列鍵移除與 `del name` 解綁。
- **紅燈與測試零削弱**：紅燈 SHA `8f8c20f211106d0c913783a3cc4476468fafe6e3` 原有 5 支測試名稱、`AC-ASSERT`、`_record_source` 與 R2–R5 全部既有斷言全數保留（對 `tests/` 維持純新增、`0` 刪除行）。R6 於 `tests/test_engine_pysyntax.py` 純新增未呼叫 `def`（`clear`／`del`／`pop` 對 `zip` 與 `dataclass`）、未呼叫 `lambda`、短路 `and`／`or`、`IfExp` 死分支、`for i in []`、`while False`、未觸發 `except`、未消費 `GeneratorExp`、`break` 後死碼共 13 組反例，以及 `S7` 元組／串列 `del` 與未呼叫函式新增禁用鍵不誤判外層共 3 組正例。
- **規格雙重防線維持對齊**：嚴格對齊整合分支 `60599bf30861738a171516a311b549587ea82d07` 修訂之 `docs/plans/mcts-engine-p2.md`「共用規範」5 項靜態 AST 封閉承諾清單；超出封閉清單之圖靈完備任意動態求值、跨模組動態執行與多層間接推論統一由 Python 3.9 直譯器執行期實跑防線把關。
- **R1–R5 既有成果維持通過**：`_read_config_json()` `Decimal` 精度前置檢查、`Literal[1 | 2]` 值上下文放行、標準庫內省惰性初始化（`load_config` 後 `_STDLIB_ROOTS` 與 `_BUILTIN_SCOPE` 仍維持 `None`）、直接 `del`／`pop`／別名 `del`／`clear`／`.copy()` 正例及 `@dataclass(frozen=True)` 模型契約全數維持通過。
- **雙版本與邊界檢查**：`test_engine_config.py` 與 `test_engine_pysyntax.py` 5 支測試於 `PY_OLD`（Python 3.9.6）與 `PY_NEW`（Python 3.15.2）皆 `OK`，`scripts/verify_arch.py --all` 皆輸出 `PASS`，工作樹僅修改 `src/mcts_engine/config.py` 與 `tests/test_engine_pysyntax.py` 且無任何未追蹤檔或 `__pycache__`。

## 目前狀態

| 項目 | 內容 |
|---|---|
| 階段／里程碑 | `p1` / `M1: 專案骨架、設定載入與 Schema 驗證器`（R6 修正與雙版本驗證已完成並推送，送交 R6 獨立審計與審查） |
| 分支／Worktree | `feat/mcts-engine-p2-p1`（`../mcts-dual-system-p1`） |
| 紅燈 Commit SHA | `8f8c20f211106d0c913783a3cc4476468fafe6e3` |
| R1 受審 Commit SHA | `29c6cd639f3e572d31a8809fc9cc28c39958d2d7` |
| R2 受審 Commit SHA | `3493f12d2b04d4dd62522be8e912b2588c57cf60` |
| R3 受審 Commit SHA | `c6d700f936e645a19a85d4418f5836e02149072f` |
| R4 受審 Commit SHA | `bdedeb2b6b36966558473eed20d1ced725827e3f` |
| 4.3 規劃同步基准 | 已合併 `origin/feat/mcts-engine-p2` `60599bf30861738a171516a311b549587ea82d07`（merge commit `6bdfa6dafeb1d761388181f29a8dfbc987d48bd4`） |
| R5 受審 Commit SHA | `82c7fa2d9e91f7dff8797a3d8e25f0a5a0d5b091` |
| R6 受審 Commit SHA | `89bc0847eb4a0511f10f45a4f93c5511ee058b0d` |
| 測試檔變更 | 保留紅燈以來全部既有 5 支測試與 `AC-ASSERT`（`tests/` 刪除行數 `0`），純新增 R2–R6 回歸正反例 |

## 已做的決定

- **A4 假設確認**：掃描全部 `src/**/*.py`、`tests/**/*.py` 與 `scripts/**/*.py`，確認 Phase 1 與 M1 檔案首行皆為 `from __future__ import annotations` 且全數通過封閉邊界內之 `check_py39_source_compatibility()`。
- **B1 Decimal 前置邊界檢查（R2 已解除）**：`_read_config_json()` 同步以 `json.loads(..., parse_float=Decimal, parse_int=Decimal, parse_constant=_reject_nonfinite)` 精確核對 `ece_max`、`per_round_ms`（禁浮點 token）、`full_run_max_seconds`、`max_effect_seconds`、`early_stopping` 門檻與 `search` 參數上下界；合法檔案輸出仍維持 `int`/`float` 原契約。
- **Python 3.9 靜態 AST 封閉邊界與執行期實跑雙重防線（R3–R5 對齊 `docs/plans/mcts-engine-p2.md`「共用規範」）**：
  - `check_py39_source_compatibility()` 嚴格實作規劃書承諾之 5 項靜態封閉清單：(1) 首行 `from __future__ import annotations`；(2) `ast.parse(..., feature_version=(3, 9))` 語法樹（攔截 `match` 等）；(3) `tokenize` 深度 1 含 `,` 或 `as` 之括號式 `with`；(4) 非延遲註解位置之直接／匯入別名／標準庫型別／本檔與專案 `ClassDef`／已知類別工廠（`namedtuple`、`make_dataclass`、`types.new_class`、函式式 `Enum`）／`type` 與 `Type[...]` 標註參數／條件運算式 `IfExp`／常值序列 `for` 解構之 `X | Y` 型別聯集；(5) 直接關鍵字與靜態字串常數／常數串接／單層字典變數（含變數別名 `dict_box` 同步與 `del`／`pop`／`clear` 移除）展開之 `dataclass(slots=...)` 與 `zip(..., strict=...)`。
  - 標準庫內省採首次呼叫 `check_py39_source_compatibility()` 惰性初始化，對具備 `call_guard` 之型別（如 `zip`、`functools.partial`）保留 `is_type`，對 `Literal[...]` 值參數上下文解除無條件型別深度，並對專案內部模組採純 AST 查表（不執行專案檔、不產生 `__pycache__`）。
  - 超出上述 5 項靜態封閉清單之任意動態求值、跨模組執行期狀態或多層間接推論，不列入靜態檢查器承諾範圍，統一由 Python 3.9 直譯器（`PY_OLD`）執行期實跑測試與 `M10` `scripts/run_dual_python.sh` 把關。
- **R1 Auditor S1/S2 與共用模型內部字典約定**：
  - R1 Auditor `S1`（僅由 Schema 攔截之反例）及 `S2`（拒絕非字串字典鍵並轉 `ConfigError`）已於 R2 完成並驗證解除。
  - `src/mcts_engine/models.py` 維持 M1 `@dataclass(frozen=True)`（禁用 `slots=True`）規格契約；其內部 `dict` 欄位（`ChoiceResult.probabilities`、`NoulResult.applied_thresholds`、`EngineResult.search_tree_snapshot`）採跨里程碑唯讀／跨邊界淺拷貝且禁止原地改寫之責任約定，於 M4、M6 至 M9 嚴格遵守。
- **執行期零依賴**：`pyproject.toml` 鎖定 `requires-python = ">=3.9"`、`dependencies = []` 與 `src` 佈局。

## 已驗證／未驗證

- **已驗證（R6 雙版本全過）**：
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src $PY_OLD -m unittest tests/test_engine_config.py tests/test_engine_pysyntax.py -v` → 5 支全通過（Python 3.9.6）。
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src $PY_NEW -m unittest tests/test_engine_config.py tests/test_engine_pysyntax.py -v` → 5 支全通過（Python 3.15.2）。
  - `PYTHONDONTWRITEBYTECODE=1 $PY_OLD scripts/verify_arch.py --all` 與 `PYTHONDONTWRITEBYTECODE=1 $PY_NEW scripts/verify_arch.py --all` → 於 3.9.6 與 3.15.2 皆輸出 `PASS`。
  - `git diff --numstat 8f8c20f211106d0c913783a3cc4476468fafe6e3 -- tests/` → `tests/test_engine_config.py`（`87 / 0`）與 `tests/test_engine_pysyntax.py`（`575 / 0`）刪除行數均為 `0`。
  - `ac_trace.py --run --cases MCTS_S01_1 MCTS_S01_2 MCTS_S01_3 MCTS_S01_4 MCTS_S01_5`（於 `89bc0847eb4a0511f10f45a4f93c5511ee058b0d` 執行）→ 5/5 通過，結束碼 `3`（報告寫入 `../mcts-dual-system-records/mcts-engine-p2/partial-run-p1-r6.md`）。
  - 工作樹 `git status --porcelain --untracked-files=all` 為空白（無未追蹤檔或 `__pycache__`）。
- **待整合階段執行項目**：
  - 由主 session 完成 R6 commit／push、更新本檔 R6 SHA、執行部分驗收 `ac_trace.py --run --cases ...`、`pre-audit.sh`、Milestone Audit（`audit-m1-r6.md`）與獨立程式碼審查（`review-p1-r6.md`）；完整全套 `ac_trace.py --run`（無 `--cases`）與雙版本全測試探索於 4.6 `chore(verify)` 執行。

## 下一步

1. 主 session 提交並推送 `feat/mcts-engine-p2-p1` R6 commit，回填本檔 R6 受審 SHA，並完成 R6 部分驗收、`pre-audit.sh`、`audit-m1-r6.md` 與 `review-p1-r6.md`。
2. R6 三關卡皆通過後，以 R6 受審 SHA 作為 `Reviewed-SHA` 執行 4.5 squash 合併與 4.6 `chore(verify)`，再平行啟動 W2（M2、M3、M4）。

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
- `../mcts-dual-system-records/mcts-engine-p2/review-p1-r4.md`
- `../mcts-dual-system-records/mcts-engine-p2/review-p1-r5.md`
- `../mcts-dual-system-records/mcts-engine-p2/partial-run-p1-r2.md`
- `../mcts-dual-system-records/mcts-engine-p2/partial-run-p1-r3.md`
- `../mcts-dual-system-records/mcts-engine-p2/partial-run-p1-r4.md`
- `../mcts-dual-system-records/mcts-engine-p2/partial-run-p1-r5.md`
- `../mcts-dual-system-records/mcts-engine-p2/partial-run-p1-r6.md`
- `../mcts-dual-system-records/mcts-engine-p2/acceptance-approval-v1.md`
- `pyproject.toml`
- `src/mcts_engine/__init__.py`
- `src/mcts_engine/errors.py`
- `src/mcts_engine/models.py`
- `src/mcts_engine/schema_check.py`
- `src/mcts_engine/config.py`
- `tests/test_engine_config.py`
- `tests/test_engine_pysyntax.py`
