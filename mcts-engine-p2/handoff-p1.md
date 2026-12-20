M1（p1）專案骨架、設定載入、獨立 Schema 驗證器與 Python 3.9 語法檢查實作完成，M1 全部 5 支測試於 Python 3.9.6 與 3.15.2 雙版本皆綠燈通過且架構邊界檢查輸出 `PASS`。

- **紅燈與實作範圍**：紅燈 SHA `8f8c20f211106d0c913783a3cc4476468fafe6e3` 對應之 `tests/test_engine_config.py` 與 `tests/test_engine_pysyntax.py` 維持零差異，Beat 2 僅完成 `pyproject.toml`、`src/mcts_engine/schema_check.py`、`src/mcts_engine/config.py`。
- **獨立契約驗證**：`schema_check.py` 以純 Python 3.9+ 標準函式庫獨立實作 Draft 2020-12 子集與跨欄位語意檢查（含 `ranked_top_k`、`applied_thresholds` 與 `parent_node_id`），未匯入 `scripts/` 或 `archcheck`，對照 `fixtures/manifest.json` 45 筆正反例 100% 一致。
- **設定與邊界防護**：`load_config()` 支援 `dict`／`str`／`Path` 並嚴格拒絕 `ece_max < 0` 或 `> 0.05`、`per_round_ms > 2000`、`full_run_max_seconds > 60`、`max_effect_seconds > 5` 及 `viability_fail_threshold >= goal_reached_threshold`（拋出 `ConfigError`）。
- **假設 A4 查證**：實測 Phase 1 所有既有 `.py`（`scripts/verify_arch.py`、`scripts/archcheck/*.py`、`tests/*.py`）首行皆含 `from __future__ import annotations` 且通過 `ast.parse(..., feature_version=(3, 9))` 與 `dataclass(slots=...)`／`zip(strict=...)` AST 防護。
- **雙版本與邊界檢查**：`test_engine_*.py` 5 支測試於 `/usr/bin/python3`（3.9.6）與 Python 3.15.2 皆 `OK`，`verify_arch.py --all` 皆輸出 `PASS`，工作樹無 `__pycache__` 與範圍外異動。

## 目前狀態

| 項目 | 內容 |
|---|---|
| 階段／里程碑 | `p1` / `M1: 專案骨架、設定載入與 Schema 驗證器` |
| 分支／Worktree | `feat/mcts-engine-p2-p1`（`../mcts-dual-system-p1`） |
| 紅燈 Commit SHA | `8f8c20f211106d0c913783a3cc4476468fafe6e3` |
| 綠燈 Commit SHA | `29c6cd639f3e572d31a8809fc9cc28c39958d2d7` |
| 測試檔差異 | `git diff -- tests/` 為空（與紅燈 commit 零差異） |

## 已做的決定

- **A4 假設確認**：掃描全部 `src/**/*.py`、`tests/**/*.py` 與 `scripts/**/*.py`，確認 Phase 1 既有檔案首行皆為 `from __future__ import annotations` 且全數通過 `check_py39_source_compatibility()`。
- **執行期零依賴與獨立實作**：`pyproject.toml` 鎖定 `requires-python = ">=3.9"`、`dependencies = []` 與 `src` 佈局；`schema_check.py` 僅使用標準函式庫與 `mcts_engine.errors.ContractViolation`，不依賴 `scripts/archcheck`。
- **Python 3.9 TOML 解析相容**：`tests/test_engine_config.py` 採純 Python 3.9 標準函式庫實作 `_parse_pyproject_toml()`，避免對 Python 3.11+ `tomllib` 的依賴，確保 3.9 與 3.15 行為一致。
- **凍結模型與不可變設定**：`models.py` 與 `config.py` 全部資料結構使用 `@dataclass(frozen=True)`（禁用 `slots=True`），`EngineConfig` 保留數值型別並提供 `to_dict()` 還原合法字典。

## 已驗證／未驗證

- **已驗證（雙版本全過）**：
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /usr/bin/python3 -m unittest discover -s tests -p "test_engine_*.py" -v` → 5 支全通過（`OK`, 0.203s）。
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src <py315> -m unittest discover -s tests -p "test_engine_*.py" -v` → 5 支全通過（`OK`, 0.167s）。
  - `PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_arch.py --root . --all` → 於 3.9.6 與 3.15.2 皆輸出 `PASS`。
  - `git diff -- tests/` 為空，工作樹僅含 `pyproject.toml`、`src/mcts_engine/config.py`、`src/mcts_engine/schema_check.py` 三項未提交綠燈修改，無 `__pycache__` 或 `.pyc`。
- **未於沙盒內全過項目**：
  - 既有 Phase 1 測試（如 `test_boundary.py`、`test_schemas.py`）因需於受測 repo `.scratch/` 建立暫存目錄，在本 Builder 沙盒權限下觸發 `PermissionError`；須由整合者於後續 `ac_trace.py --run`、`pre-audit.sh` 與 `chore(verify)` 實跑全套 `tests/`。

## 下一步

1. 整合者於 `../mcts-dual-system-p1` 提交 Beat 2 綠燈 commit（含 `Phase: mcts-engine-p2-p1` trailer）並補填本交接檔綠燈 SHA。
2. 整合者執行部分驗收 `ac_trace.py --run --cases MCTS_S01_1 MCTS_S01_2 MCTS_S01_3 MCTS_S01_4 MCTS_S01_5 --red-evidence red-p1.md`、推送分支並跑 `pre-audit.sh`、Auditor 與 Reviewer。
3. `p1` 審查通過並 squash 合併至 `feat/mcts-engine-p2` 後，可平行啟動 W2（M2、M3、M4）。

## 環境設定

- 必要環境變數：`PYTHONDONTWRITEBYTECODE=1`、`PYTHONPATH=src`
- 雙版本直譯器：`PY_OLD`（Python 3.9.6）與 `PY_NEW`（Python 3.15.2）

## 相關連結

- `docs/plans/mcts-engine-p2.md`
- `docs/acceptance/mcts-engine-p2.md`
- `docs/acceptance/mcts-engine-p2.tests.md`
- `../mcts-dual-system-records/mcts-engine-p2/red-p1.md`
- `../mcts-dual-system-records/mcts-engine-p2/acceptance-approval-v1.md`
- `pyproject.toml`
- `src/mcts_engine/__init__.py`
- `src/mcts_engine/errors.py`
- `src/mcts_engine/models.py`
- `src/mcts_engine/schema_check.py`
- `src/mcts_engine/config.py`
- `tests/test_engine_config.py`
- `tests/test_engine_pysyntax.py`
