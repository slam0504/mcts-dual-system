M1（p1）第 2 輪（R2）已依獨立審計與審查意見完成 B1、B2 與 S1–S3 修正，M1 全部 5 支測試（含 R2 回歸正反例）於 Python 3.9.6 與 3.15.2 雙版本皆綠燈通過且架構邊界檢查輸出 `PASS`。

- **紅燈與測試範圍**：紅燈 SHA `8f8c20f211106d0c913783a3cc4476468fafe6e3` 原有 5 支測試名稱、`AC-ASSERT`、`_record_source` 與既有斷言全數保留，R2 僅於 `tests/test_engine_config.py` 與 `tests/test_engine_pysyntax.py` 新增 B1、B2、S1、S2 回歸正反例。
- **B1 精度前置檢查**：`src/mcts_engine/config.py` 的 `_read_config_json()` 在轉為 `float` 前以 `decimal.Decimal` 精確檢驗數值邊界與整數 token 格式，拒絕 `ece_max = 0.050000000000000001`、`-1e-400`、`full_run_max_seconds = 60.000000000000001` 等超限輸入並保留合法端點；記憶體內 `dict` 傳入 `Decimal` 亦由 Schema 型別檢查拒絕。
- **B2 靜態防護補強**：`check_py39_source_compatibility()` 補齊 `tokenize` 括號式 `with`（深度 1 含 `,` 或 `as`）與 AST 執行期 `X | Y` 型別聯集檢查（跳過 `from __future__ import annotations` 延遲求值註解），同時放行 `1 | 2`、`FLAG_A | FLAG_B`、`set(a) | set(b)`、`seen | {1}` 及單一括號 `with (Path(...) / ...).open(...)`。
- **S1/S2 補強**：`src/mcts_engine/schema_check.py` 的 `_validate_node()` 在字典檢查開頭先拒絕對非字串鍵呼叫 `replace()` 並回報 `SchemaValidationError`（使 `load_config()` 統一拋出 `ConfigError`）；`test_MCTS_S01_2` 新增 `shadow_mode.mode="shadow"` 搭配 `decision_applied=True`、未知欄位 `unexpected_extra` 及 `bad_key_cfg[42] = 1` 反例。
- **雙版本與邊界檢查**：`test_engine_*.py` 5 支測試於 `/usr/bin/python3`（3.9.6）與 Python 3.15.2 皆 `OK`，`verify_arch.py --all` 皆輸出 `PASS`，工作樹僅含 R2 允許修改的 4 個檔案且無 `__pycache__`。

## 目前狀態

| 項目 | 內容 |
|---|---|
| 階段／里程碑 | `p1` / `M1: 專案骨架、設定載入與 Schema 驗證器`（R2 已提交並推送，送交 R2 獨立審計與審查） |
| 分支／Worktree | `feat/mcts-engine-p2-p1`（`../mcts-dual-system-p1`） |
| 紅燈 Commit SHA | `8f8c20f211106d0c913783a3cc4476468fafe6e3` |
| R1 受審 Commit SHA | `29c6cd639f3e572d31a8809fc9cc28c39958d2d7` |
| R2 綠燈 Commit SHA | `3493f12d2b04d4dd62522be8e912b2588c57cf60` |
| 測試檔變更 | 保留全部既有 5 支測試與 `AC-ASSERT`，僅新增 R2 回歸正反例 |

## 已做的決定

- **A4 假設確認**：掃描全部 `src/**/*.py`、`tests/**/*.py` 與 `scripts/**/*.py`，確認 Phase 1 與 M1 檔案首行皆為 `from __future__ import annotations` 且全數通過強化後之 `check_py39_source_compatibility()`。
- **B1 Decimal 前置邊界檢查**：`_read_config_json()` 同步以 `json.loads(..., parse_float=Decimal, parse_int=Decimal, parse_constant=_reject_nonfinite)` 精確核對 `ece_max`、`per_round_ms`（禁浮點 token）、`full_run_max_seconds`、`max_effect_seconds`、`early_stopping` 門檻與 `search` 參數上下界；合法檔案輸出仍維持 `int`/`float` 原契約。
- **B2 執行期型別聯集與括號 `with` 防護**：以 `tokenize` 僅於深度 1 檢查 `with (...)` 內之 `,` 與 `as`（避免誤殺 `(Path(...) / ...).open(...)`）；AST 走訪跳過延遲求值註解子樹，對 `isinstance`/`issubclass`/`cast` 型別參數及 `TypeAlias` 右值無條件阻擋 `|`，對其餘執行期 `|` 僅在任一運算元具型別特徵時阻擋，保留位元 OR 與集合聯集。
- **S1/S2 Schema 與非字串鍵防護**：`_validate_node()` 遇非字串字典鍵即回報 `SchemaValidationError(keyword="type")`，避免洩漏 `AttributeError`；補上僅由 Schema 攔截之 Shadow Mode 與 `additionalProperties` 反例測試。
- **執行期零依賴與不可變模型**：`pyproject.toml` 鎖定 `requires-python = ">=3.9"`、`dependencies = []` 與 `src` 佈局；`models.py` 與 `config.py` 維持 `@dataclass(frozen=True)`（禁用 `slots=True`）。

## 已驗證／未驗證

- **已驗證（雙版本全過）**：
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /usr/bin/python3 -m unittest discover -s tests -p "test_engine_*.py" -v` → 5 支全通過。
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /opt/homebrew/bin/python3 -m unittest discover -s tests -p "test_engine_*.py" -v` → 5 支全通過。
  - `PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_arch.py --root . --all` → 於 3.9.6 與 3.15.2 皆輸出 `PASS`。
  - 工作樹完全乾淨（`git status --porcelain --untracked-files=all` 為空），R2 commit `3493f12d2b04d4dd62522be8e912b2588c57cf60` 已推送至 `origin/feat/mcts-engine-p2-p1`。
  - 部分驗收 `ac_trace.py --run --cases MCTS_S01_1 MCTS_S01_2 MCTS_S01_3 MCTS_S01_4 MCTS_S01_5 --red-evidence ../mcts-dual-system-records/mcts-engine-p2/red-p1.md` → 結束碼 `3`（`結論：通過`，5/5 通過，報告存於 `../mcts-dual-system-records/mcts-engine-p2/partial-run-p1-r2.md`）。
- **待整合階段執行項目**：
  - 完整全套 `ac_trace.py --run`（無 `--cases`）與雙版本全測試探索由整合者於 `pre-audit.sh` 及 4.6 `chore(verify)` 執行。

## 下一步

1. 完成 R2 `pre-audit.sh`、Milestone Audit（`audit-m1-r2.md`）與獨立程式碼審查（`review-p1-r2.md`）。
2. R2 三關卡皆通過後，以 `3493f12d2b04d4dd62522be8e912b2588c57cf60` 作為 `Reviewed-SHA` 執行 4.5 squash 合併與 4.6 `chore(verify)`，再平行啟動 W2（M2、M3、M4）。

## 環境設定

- 必要環境變數：`PYTHONDONTWRITEBYTECODE=1`、`PYTHONPATH=src`
- 雙版本直譯器：`PY_OLD`（Python 3.9.6）與 `PY_NEW`（Python 3.15.2）

## 相關連結

- `docs/plans/mcts-engine-p2.md`
- `docs/acceptance/mcts-engine-p2.md`
- `docs/acceptance/mcts-engine-p2.tests.md`
- `../mcts-dual-system-records/mcts-engine-p2/red-p1.md`
- `../mcts-dual-system-records/mcts-engine-p2/review-p1-r1.md`
- `../mcts-dual-system-records/mcts-engine-p2/partial-run-p1-r2.md`
- `../mcts-dual-system-records/mcts-engine-p2/acceptance-approval-v1.md`
- `pyproject.toml`
- `src/mcts_engine/__init__.py`
- `src/mcts_engine/errors.py`
- `src/mcts_engine/models.py`
- `src/mcts_engine/schema_check.py`
- `src/mcts_engine/config.py`
- `tests/test_engine_config.py`
- `tests/test_engine_pysyntax.py`
