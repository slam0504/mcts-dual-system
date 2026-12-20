M1（p1）第 7 輪（R7）已在既有 5 項靜態 AST 封閉邊界內徹底解決 `review-p1-r6.md` 兩項局部阻塞 `B4`（以 `_DictBox` 區分 Must-Alias 與 May-Alias 並支援常數布林 `const_bool`）與 `B5`（推導式依左至右求值順序逐子句處理，一併強化 `Try`、`If` 提前終止分支與迴圈中途 `break`／`continue` 狀態保留），並依 `S8` 對齊交接紀錄已完成與待辦狀態；雙版本 Python 3.9.6 與 3.15.2 測試及架構邊界檢查全數綠燈通過。

- **根除 `B4`（Must-Alias／May-Alias `_DictBox` ＋ `const_bool`）**：於 `src/mcts_engine/config.py` 將 `_SymbolInfo.dict_box` 升級為輕量 `_DictBox(keys, may_peers)`，新增鍵（`d[k] = v`、`update`、`setdefault`、`d |= ...`）同步寫入 `self.keys` 與所有 `may_peers`，移除／清空鍵（`del`、`pop`、`clear`）僅修改 `self.keys`（Must-Alias 共用同一 `_DictBox` 實例同步移除，May-Alias 不誤刪另一分支字典），淺拷貝（`.copy()`、`copy.copy()`、`copy.deepcopy()`、`{**d}`、`dict(d)`）建立全新空 `may_peers` 盒；`_clone_state_from`／`_run_in_isolated_scopes`／函式重播保留複製後 `may_peers` 映射，`_merge_states` 依 `(id(a_box), id(b_box))` 保留 Must-Alias 並對任一分支曾共用或具 `may_peers` 關係的不同合併盒建立雙向 `may_peers`；同時新增 `_SymbolInfo.const_bool` 追蹤常數 `bool`／`not`／布林運算。
- **根除 `B5` 與相鄰控制流邊界**：廢除推導式整段預掃描隔離，改由 `_visit_comprehension_gen` 與 `_visit_comprehension_ifs` 依 Python 左至右巢狀求值順序逐層逐 `if` 走訪，僅在某層迭代必空或某 `if` 必假之後才將尚未執行的後段包入 `_run_in_isolated_scopes`（完整保留前段已執行之字典修改）；一併完善 `visit_Try`（純 `try...finally` 依序走訪不回併 `before`，含 `handlers` 時以 `before | try_body_state | raise_states` 進入 `except` 並僅合併未無條件終止之分支）、`visit_If`（單邊無條件終止時後續僅取存活分支）及迴圈 `visit_Break`／`visit_Continue` 狀態快照合併。
- **紅燈與測試零削弱**：紅燈 SHA `8f8c20f211106d0c913783a3cc4476468fafe6e3` 原有 5 支測試名稱、`AC-ASSERT`、`_record_source` 與 R2–R6 全部既有斷言全數保留（對 `tests/` 維持純新增、`0` 刪除行）。R7 於 `tests/test_engine_pysyntax.py` 純新增 `B4`（常數假旗標、動態未知旗標 May-Alias 新增、May-Alias 單邊 `pop`）、`B5`（前段 `if` 修改後接 `if False`、第二層 generator `iter` 修改回傳空串列）、迴圈條件 `break` 保留前段寫入、`try` 拋例外前寫入並於 `except` 呼叫共 7 組反例，以及分支未重綁定 Must-Alias `del`、`try...finally` 刪除、`if` 提前 `return` 隔離共 3 組正例。
- **R1–R6 既有不變條件維持通過**：`audit-m1-r6.md` 已審計通過之 `_read_config_json()` `Decimal` 精度前置檢查、`Literal[1 | 2]` 值上下文放行、標準庫內省惰性初始化（載入後 `_STDLIB_ROOTS` 與 `_BUILTIN_SCOPE` 維持 `None`）、未執行作用域隔離（`B3`）、巢狀元組／串列 `del`（`S7`）、`.copy()` 隔離與 8 個 `@dataclass(frozen=True)` 模型契約全數維持不變。
- **雙版本與邊界檢查**：`test_engine_config.py` 與 `test_engine_pysyntax.py` 5 支測試於 `PY_OLD`（Python 3.9.6）與 `PY_NEW`（Python 3.15.2）皆 `OK`，`scripts/verify_arch.py --all` 皆輸出 `PASS`，工作樹僅修改 `src/mcts_engine/config.py` 與 `tests/test_engine_pysyntax.py` 且無任何未追蹤檔或 `__pycache__`。

## 目前狀態

| 項目 | 內容 |
|---|---|
| 階段／里程碑 | `p1` / `M1: 專案骨架、設定載入與 Schema 驗證器`（R7 程式碼與測試修正已提交推送並完成部分驗收，送交 R7 獨立審計與審查） |
| 分支／Worktree | `feat/mcts-engine-p2-p1`（`../mcts-dual-system-p1`） |
| 紅燈 Commit SHA | `8f8c20f211106d0c913783a3cc4476468fafe6e3` |
| R1–R5 受審 Commit SHA | R1 `29c6cd639f3e572d31a8809fc9cc28c39958d2d7`、R2 `3493f12d2b04d4dd62522be8e912b2588c57cf60`、R3 `c6d700f936e645a19a85d4418f5836e02149072f`、R4 `bdedeb2b6b36966558473eed20d1ced725827e3f`、R5 `82c7fa2d9e91f7dff8797a3d8e25f0a5a0d5b091` |
| 4.3 規劃同步基準 | 已合併 `origin/feat/mcts-engine-p2` `60599bf30861738a171516a311b549587ea82d07`（merge commit `6bdfa6dafeb1d761388181f29a8dfbc987d48bd4`） |
| R6 受審 Commit SHA | `89bc0847eb4a0511f10f45a4f93c5511ee058b0d`（`audit-m1-r6.md` 通過；`review-p1-r6.md` 提出 `B4`、`B5`、`S8`） |
| R7 受審 Commit SHA | `bf93c83fd3c718d33f4ea7b06b2707e360dc88f9` |
| 測試檔變更 | 保留紅燈以來全部既有 5 支測試與 `AC-ASSERT`（`tests/` 刪除行數 `0`：`87 / 0` 與 `675 / 0`），純新增 R2–R7 回歸正反例 |

## 已做的決定

- **A4 假設確認**：掃描全部 `src/**/*.py`、`tests/**/*.py` 與 `scripts/**/*.py`，確認 Phase 1 與 M1 檔案首行皆為 `from __future__ import annotations` 且全數通過封閉邊界內之 `check_py39_source_compatibility()`。
- **B1 Decimal 前置邊界檢查（R2 已解除）**：`_read_config_json()` 同步以 `json.loads(..., parse_float=Decimal, parse_int=Decimal, parse_constant=_reject_nonfinite)` 精確核對 `ece_max`、`per_round_ms`（禁浮點 token）、`full_run_max_seconds`、`max_effect_seconds`、`early_stopping` 門檻與 `search` 參數上下界；合法檔案輸出仍維持 `int`/`float` 原契約。
- **Python 3.9 靜態 AST 封閉邊界與執行期實跑雙重防線（R3–R7 對齊 `docs/plans/mcts-engine-p2.md`「共用規範」）**：
  - `check_py39_source_compatibility()` 嚴格實作規劃書承諾之 5 項靜態封閉清單：(1) 首行 `from __future__ import annotations`；(2) `ast.parse(..., feature_version=(3, 9))` 語法樹（攔截 `match` 等）；(3) `tokenize` 深度 1 含 `,` 或 `as` 之括號式 `with`；(4) 非延遲註解位置之直接／匯入別名／標準庫型別／本檔與專案 `ClassDef`／已知類別工廠（`namedtuple`、`make_dataclass`、`types.new_class`、函式式 `Enum`）／`type` 與 `Type[...]` 標註參數／條件運算式 `IfExp`／常值序列 `for` 解構之 `X | Y` 型別聯集；(5) 直接關鍵字與靜態字串常數／常數串接／單層字典變數（含 `_DictBox` Must-Alias 與分支後 May-Alias 同步、左至右推導式與控制流追蹤及 `del`／`pop`／`clear` 移除）展開之 `dataclass(slots=...)` 與 `zip(..., strict=...)`。
  - 標準庫內省採首次呼叫 `check_py39_source_compatibility()` 惰性初始化，對具備 `call_guard` 之型別（如 `zip`、`functools.partial`）保留 `is_type`，對 `Literal[...]` 值參數上下文解除無條件型別深度，並對專案內部模組採純 AST 查表（不執行專案檔、不產生 `__pycache__`）。
  - 超出上述 5 項靜態封閉清單之任意動態求值、跨模組執行期狀態或多層間接推論，不列入靜態檢查器承諾範圍，統一由 Python 3.9 直譯器（`PY_OLD`）執行期實跑測試與 `M10` `scripts/run_dual_python.sh` 把關。
- **R1 Auditor S1/S2 與共用模型內部字典約定**：
  - R1 Auditor `S1`（僅由 Schema 攔截之反例）及 `S2`（拒絕非字串字典鍵並轉 `ConfigError`）已於 R2 完成並驗證解除。
  - `src/mcts_engine/models.py` 維持 M1 `@dataclass(frozen=True)`（禁用 `slots=True`）規格契約；其內部 `dict` 欄位（`ChoiceResult.probabilities`、`NoulResult.applied_thresholds`、`EngineResult.search_tree_snapshot`）採跨里程碑唯讀／跨邊界淺拷貝且禁止原地改寫之責任約定，於 M4、M6 至 M9 嚴格遵守。
- **執行期零依賴**：`pyproject.toml` 鎖定 `requires-python = ">=3.9"`、`dependencies = []` 與 `src` 佈局。

## 已驗證／未驗證

- **已驗證（R7 階段 worktree 雙版本與部分驗收全過）**：
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src $PY_OLD -m unittest tests/test_engine_config.py tests/test_engine_pysyntax.py -v` → 5 支全通過（Python 3.9.6）。
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src $PY_NEW -m unittest tests/test_engine_config.py tests/test_engine_pysyntax.py -v` → 5 支全通過（Python 3.15.2）。
  - `PYTHONDONTWRITEBYTECODE=1 $PY_OLD scripts/verify_arch.py --all` 與 `PYTHONDONTWRITEBYTECODE=1 $PY_NEW scripts/verify_arch.py --all` → 於 3.9.6 與 3.15.2 皆輸出 `PASS`。
  - `ac_trace.py --run --cases MCTS_S01_1 MCTS_S01_2 MCTS_S01_3 MCTS_S01_4 MCTS_S01_5`（於 `bf93c83fd3c718d33f4ea7b06b2707e360dc88f9` 執行）→ 5/5 通過，結束碼 `3`（報告寫入 `../mcts-dual-system-records/mcts-engine-p2/partial-run-p1-r7.md`）。
  - `git diff --numstat 8f8c20f211106d0c913783a3cc4476468fafe6e3 -- tests/` → `tests/test_engine_config.py`（`87 / 0`）與 `tests/test_engine_pysyntax.py`（`675 / 0`）刪除行數均為 `0`；工作樹 `git status --porcelain --untracked-files=all` 為空白（零未追蹤檔、零 `__pycache__`）。
- **尚待完成之審計、審查與整合項目**：
  - 針對 R7 受審 SHA `bf93c83fd3c718d33f4ea7b06b2707e360dc88f9` 完成 `pre-audit.sh`、R7 Milestone Audit（`audit-m1-r7.md`）與獨立程式碼審查（`review-p1-r7.md`）。
  - 完整全套 `ac_trace.py --run`（無 `--cases`）與雙版本全測試探索留待 4.5 squash 合併後於 4.6 `chore(verify)` 執行。

## 下一步

1. 完成 R7 `pre-audit.sh`、Milestone Audit（`audit-m1-r7.md`）與獨立程式碼審查（`review-p1-r7.md`）。
2. R7 審計與審查皆通過後，以 `bf93c83fd3c718d33f4ea7b06b2707e360dc88f9` 作為 `Reviewed-SHA` 執行 4.5 squash 合併與 4.6 `chore(verify)`，再平行啟動 W2（M2、M3、M4）。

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
- `../mcts-dual-system-records/mcts-engine-p2/review-p1-r6.md`
- `../mcts-dual-system-records/mcts-engine-p2/partial-run-p1-r2.md`
- `../mcts-dual-system-records/mcts-engine-p2/partial-run-p1-r3.md`
- `../mcts-dual-system-records/mcts-engine-p2/partial-run-p1-r4.md`
- `../mcts-dual-system-records/mcts-engine-p2/partial-run-p1-r5.md`
- `../mcts-dual-system-records/mcts-engine-p2/partial-run-p1-r6.md`
- `../mcts-dual-system-records/mcts-engine-p2/partial-run-p1-r7.md`
- `../mcts-dual-system-records/mcts-engine-p2/acceptance-approval-v1.md`
- `pyproject.toml`
- `src/mcts_engine/__init__.py`
- `src/mcts_engine/errors.py`
- `src/mcts_engine/models.py`
- `src/mcts_engine/schema_check.py`
- `src/mcts_engine/config.py`
- `tests/test_engine_config.py`
- `tests/test_engine_pysyntax.py`
