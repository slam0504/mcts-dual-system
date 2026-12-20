M1（p1）第 8 輪（R8）已對齊整合分支 `3825899fccdba18f419658cd78e59360ec40a405` 收斂後之第 5 項靜態 AST 封閉邊界說明，並完整修復 R7 兩份報告指出之 `B6`（`visit_Call` 依左至右實際引數求值順序檢查關鍵字，以及 `visit_Try` 離開前將 `finalbody` 套用至迴圈 `break`／`continue` 跳躍快照）；雙版本 Python 3.9.6 與 3.15.2 測試及架構邊界檢查全數綠燈通過。

- **對齊第 5 項靜態邊界分工（同步 `3825899fccdba18f419658cd78e59360ec40a405`）**：更新 `src/mcts_engine/config.py` 之 `check_py39_source_compatibility()` docstring，明確區分第 5 項必檢承諾（呼叫點直接關鍵字與呼叫點內聯字面量字典展開 `**{"slots": ...}`、`**{"strict": ...}`，含靜態字串常數與常數串接鍵名）與可變字典變數 `**opts` 之最佳努力（best-effort）輔助檢查定位，同時完整保留既有 best-effort 追蹤能力。
- **修復 Auditor `B6`（`visit_Call` 左至右引數求值順序）**：於 `visit_Call()` 先走訪 `node.func` 並解析守衛，再由左至右依序走訪 `node.args`（於首個位置引數走訪後擷取 `functools.partial` 內部目標守衛），接著逐一走訪 `node.keywords` 並於每個 `kw.value` 求值當下立即收集其貢獻之關鍵字與字典展開鍵集，最後才檢查 `dataclass(slots=...)`／`zip(..., strict=...)` 並套用本呼叫自身之字典變異與本地重播。
- **修復 Reviewer `B6`（`visit_Try` 套用 `finalbody` 至迴圈跳躍快照）**：新增 `_run_try_finalbody()`，於進入 `try` 前記錄最內層活躍迴圈 `break`／`continue` 快照起始索引；若 `finalbody` 本身無條件終止則移除 `try` 期間舊跳躍並於合併入口狀態執行 `finalbody`，否則將 `try` 期間新增之各筆 `break`／`continue` 快照逐筆載入複製狀態執行 `finalbody` 後寫回更新快照，再恢復正常結束狀態執行 `finalbody`。
- **紅燈與測試零削弱**：紅燈 SHA `8f8c20f211106d0c913783a3cc4476468fafe6e3` 原有 5 支測試名稱、`AC-ASSERT`、`_record_source` 與 R2–R7 全部既有斷言全數保留（對 `tests/` 維持純新增、`0` 刪除行：`87 / 0` 與 `737 / 0`）。R8 於 `tests/test_engine_pysyntax.py` 純新增引數內 `update`、`try: break`／`continue` 於 `finally` 寫入 `strict` 共 3 組反例，以及引數內 `pop`／`clear`、`try: break`／`continue` 於 `finally` 執行 `clear()` 共 4 組正例。
- **雙版本與邊界檢查**：`test_engine_config.py` 與 `test_engine_pysyntax.py` 5 支測試於 `PY_OLD`（Python 3.9.6）與 `PY_NEW`（Python 3.15.2）皆 `OK`，標準庫內省維持惰性初始化（載入後 `_STDLIB_ROOTS` 與 `_BUILTIN_SCOPE` 為 `None`），`scripts/verify_arch.py --all` 於雙版本皆輸出 `PASS`，工作樹僅修改 `src/mcts_engine/config.py` 與 `tests/test_engine_pysyntax.py` 且無未追蹤檔或 `__pycache__`。

## 目前狀態

| 項目 | 內容 |
|---|---|
| 階段／里程碑 | `p1` / `M1: 專案骨架、設定載入與 Schema 驗證器`（R8 程式碼與測試修正已提交推送並完成部分驗收，送交 R8 獨立審計與審查） |
| 分支／Worktree | `feat/mcts-engine-p2-p1`（`../mcts-dual-system-p1`） |
| 紅燈 Commit SHA | `8f8c20f211106d0c913783a3cc4476468fafe6e3` |
| R1–R6 受審 Commit SHA | R1 `29c6cd639f3e572d31a8809fc9cc28c39958d2d7`、R2 `3493f12d2b04d4dd62522be8e912b2588c57cf60`、R3 `c6d700f936e645a19a85d4418f5836e02149072f`、R4 `bdedeb2b6b36966558473eed20d1ced725827e3f`、R5 `82c7fa2d9e91f7dff8797a3d8e25f0a5a0d5b091`、R6 `89bc0847eb4a0511f10f45a4f93c5511ee058b0d` |
| R7 受審 Commit SHA | `bf93c83fd3c718d33f4ea7b06b2707e360dc88f9`（`audit-m1-r7.md` 與 `review-p1-r7.md` 各提出一項 `B6`） |
| 4.3 規劃同步基準 | 已合併 `origin/feat/mcts-engine-p2` `3825899fccdba18f419658cd78e59360ec40a405`（merge commit `fade12d753fc0afaee29f21973ca30a0b4580658`） |
| R8 受審 Commit SHA | `2eedd89bdb2ca682ecb948a71948b3f27104df78` |
| 測試檔變更 | 保留紅燈以來全部既有 5 支測試與 `AC-ASSERT`（`tests/` 刪除行數 `0`：`87 / 0` 與 `737 / 0`），純新增 R2–R8 回歸正反例 |

## 已做的決定

- **A4 假設確認**：掃描全部 `src/**/*.py`、`tests/**/*.py` 與 `scripts/**/*.py`，確認 Phase 1 與 M1 檔案首行皆為 `from __future__ import annotations` 且全數通過封閉邊界內之 `check_py39_source_compatibility()`。
- **B1 Decimal 前置邊界檢查（R2 已解除）**：`_read_config_json()` 同步以 `json.loads(..., parse_float=Decimal, parse_int=Decimal, parse_constant=_reject_nonfinite)` 精確核對 `ece_max`、`per_round_ms`（禁浮點 token）、`full_run_max_seconds`、`max_effect_seconds`、`early_stopping` 門檻與 `search` 參數上下界；合法檔案輸出仍維持 `int`/`float` 原契約。
- **Python 3.9 靜態 AST 封閉邊界與執行期實跑雙重防線（R8 同步 `3825899fccdba18f419658cd78e59360ec40a405` `docs/plans/mcts-engine-p2.md`「共用規範」）**：
  - `check_py39_source_compatibility()` 必檢承諾嚴格對齊規劃書 5 項靜態封閉清單：(1) 首行 `from __future__ import annotations`；(2) `ast.parse(..., feature_version=(3, 9))` 語法樹（攔截 `match` 等）；(3) `tokenize` 深度 1 含 `,` 或 `as` 之括號式 `with`；(4) 非延遲註解位置之直接／匯入別名／標準庫型別／本檔與專案 `ClassDef`／已知類別工廠（`namedtuple`、`make_dataclass`、`types.new_class`、函式式 `Enum`）／`type` 與 `Type[...]` 標註參數／條件運算式 `IfExp`／常值序列 `for` 解構之 `X | Y` 型別聯集；(5) 呼叫點直接關鍵字與呼叫點內聯字面量字典展開（`**{"slots": ...}`、`**{"strict": ...}`，含靜態字串常數與常數串接鍵名）之 `dataclass(slots=...)` 與 `zip(..., strict=...)`。
  - 可變字典變數（`**opts`）追蹤定位為最佳努力（best-effort）輔助檢查（包含 `_DictBox` Must-Alias／May-Alias、左至右推導式與呼叫引數求值順序、`try`–`finally` 套用迴圈跳躍快照及 `del`／`pop`／`clear` 移除），不作跨控制流、別名或求值副作用之圖靈完備承諾；超出靜態封閉清單之動態執行期相容性統一由 Python 3.9 直譯器（`PY_OLD`）實跑測試與 `M10` `scripts/run_dual_python.sh` 把關。
  - 標準庫內省採首次呼叫 `check_py39_source_compatibility()` 惰性初始化，對具備 `call_guard` 之型別保留 `is_type`，對 `Literal[...]` 值參數上下文解除無條件型別深度，並對專案內部模組採純 AST 查表（不執行專案檔、不產生 `__pycache__`）。
- **R1 Auditor S1/S2 與共用模型內部字典約定**：
  - R1 Auditor `S1`（僅由 Schema 攔截之反例）及 `S2`（拒絕非字串字典鍵並轉 `ConfigError`）已於 R2 完成並驗證解除。
  - `src/mcts_engine/models.py` 維持 M1 `@dataclass(frozen=True)`（禁用 `slots=True`）規格契約；其內部 `dict` 欄位（`ChoiceResult.probabilities`、`NoulResult.applied_thresholds`、`EngineResult.search_tree_snapshot`）採跨里程碑唯讀／跨邊界淺拷貝且禁止原地改寫之責任約定，於 M4、M6 至 M9 嚴格遵守。
- **執行期零依賴**：`pyproject.toml` 鎖定 `requires-python = ">=3.9"`、`dependencies = []` 與 `src` 佈局。

## 已驗證／未驗證

- **已驗證（R8 階段 worktree 雙版本測試、架構邊界與部分驗收全過）**：
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src $PY_OLD -m unittest tests/test_engine_config.py tests/test_engine_pysyntax.py -v` → 5 支全通過（Python 3.9.6）。
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src $PY_NEW -m unittest tests/test_engine_config.py tests/test_engine_pysyntax.py -v` → 5 支全通過（Python 3.15.2）。
  - `PYTHONDONTWRITEBYTECODE=1 $PY_OLD scripts/verify_arch.py --all` 與 `PYTHONDONTWRITEBYTECODE=1 $PY_NEW scripts/verify_arch.py --all` → 於 3.9.6 與 3.15.2 皆輸出 `PASS`。
  - `ac_trace.py --run --cases MCTS_S01_1 MCTS_S01_2 MCTS_S01_3 MCTS_S01_4 MCTS_S01_5`（於 `2eedd89bdb2ca682ecb948a71948b3f27104df78` 執行）→ 5/5 通過，結束碼 `3`（報告寫入 `../mcts-dual-system-records/mcts-engine-p2/partial-run-p1-r8.md`）。
  - `git diff --numstat 8f8c20f211106d0c913783a3cc4476468fafe6e3 -- tests/` → `tests/test_engine_config.py`（`87 / 0`）與 `tests/test_engine_pysyntax.py`（`737 / 0`）刪除行數均為 `0`；工作樹 `git status --porcelain --untracked-files=all` 為空白（零未追蹤檔、零 `__pycache__`）。
- **尚待完成之審計、審查與整合項目**：
  - 針對 R8 受審 SHA `2eedd89bdb2ca682ecb948a71948b3f27104df78` 完成 `pre-audit.sh`、R8 Milestone Audit（`audit-m1-r8.md`）與獨立程式碼審查（`review-p1-r8.md`）。
  - 完整全套 `ac_trace.py --run`（無 `--cases`）與雙版本全測試探索留待 4.5 squash 合併後於 4.6 `chore(verify)` 執行。

## 下一步

1. 完成 R8 `pre-audit.sh`、Milestone Audit（`audit-m1-r8.md`）與獨立程式碼審查（`review-p1-r8.md`）。
2. R8 審計與審查皆通過後，以 `2eedd89bdb2ca682ecb948a71948b3f27104df78` 作為 `Reviewed-SHA` 執行 4.5 squash 合併與 4.6 `chore(verify)`，再平行啟動 W2（M2、M3、M4）。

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
- `../mcts-dual-system-records/mcts-engine-p2/review-p1-r7.md`
- `../mcts-dual-system-records/mcts-engine-p2/partial-run-p1-r2.md`
- `../mcts-dual-system-records/mcts-engine-p2/partial-run-p1-r3.md`
- `../mcts-dual-system-records/mcts-engine-p2/partial-run-p1-r4.md`
- `../mcts-dual-system-records/mcts-engine-p2/partial-run-p1-r5.md`
- `../mcts-dual-system-records/mcts-engine-p2/partial-run-p1-r6.md`
- `../mcts-dual-system-records/mcts-engine-p2/partial-run-p1-r7.md`
- `../mcts-dual-system-records/mcts-engine-p2/partial-run-p1-r8.md`
- `../mcts-dual-system-records/mcts-engine-p2/acceptance-approval-v1.md`
- `pyproject.toml`
- `src/mcts_engine/__init__.py`
- `src/mcts_engine/errors.py`
- `src/mcts_engine/models.py`
- `src/mcts_engine/schema_check.py`
- `src/mcts_engine/config.py`
- `tests/test_engine_config.py`
- `tests/test_engine_pysyntax.py`
