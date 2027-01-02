# Handoff: partial-snapshot-baselines-p1

## 基本狀態
- **階段分支**：`feat/partial-snapshot-baselines-p1`
- **Worktree 路徑**：`/Users/eason/playground/mcts-dual-system-p1`
- **基準 Tag／SHA（`partial-snapshot-baselines-base-v1`）**：`72e7d469ff9af039bc283b479285aaf43f8cc094`
- **最新 HEAD SHA**：`0f42e22295b9b40eb9fb881a67a4f4e91ade4f06`
- **狀態**：已完成既有基線修復（選項 B）、紅燈建置與實作交付，工作樹乾淨，待整合審查

## 規格與核准依據
- **BDD 規格**：`docs/acceptance/partial-snapshot-baselines.md`（MCTSSB v1：`MCTSSB_S01_1`、`MCTSSB_S01_2`、`MCTSSB_S02_1`、`MCTSSB_S03_1`）
- **核准紀錄**：`/Users/eason/playground/mcts-dual-system-records/partial-snapshot-baselines/acceptance-approval-v1.md`
- **測試清單**：`docs/acceptance/partial-snapshot-baselines.tests.md`
- **紅燈證據**：`/Users/eason/playground/mcts-dual-system-records/partial-snapshot-baselines/red-evidence-p1.md`（HEAD `057b8503e62aa55e688229a347ec6cbb46d8fc14`）
- **綠燈驗收報告**：`/Users/eason/playground/mcts-dual-system-records/partial-snapshot-baselines/run-report-p1.md`（HEAD `0f42e22295b9b40eb9fb881a67a4f4e91ade4f06`）

## Commit 歷程與變更摘要

### 1. 基線修復（選項 B）── `e9111a17a8db036ddcc70b8c35f09c32d890e6e0`
依授權僅調整既有違規字串寫法與 Python 3.9 相容性，未削弱或刪除任何既有斷言：
1. `tests/test_memory_bridge.py`：拆接虛構路徑與 `Bearer` 測試字串，消除 `BND-ABS-PATH`／`BND-SECRET` 靜態誤報。
2. `tests/test_memory_bridge_tw_adapter_integration.py`：改由 helper 組合測試 token（`BND-SECRET`），並以 `path.open("w", encoding="utf-8", newline="\n")` 取代 Python 3.10+ 專用 `write_text(..., newline=...)`。
3. `tests/test_active_gate.py`：改寫兩處動態 `setattr` 為顯式參數與指派函式，通過 `BDD-DYNAMIC-TEST-MUTATION` 檢查。

### 2. 紅燈測試與測試清單 ── `66a289fe076d35eb78b08703135da645d18f0863`、`057b8503e62aa55e688229a347ec6cbb46d8fc14`
1. `docs/acceptance/partial-snapshot-baselines.tests.md`：登記 MCTSSB 全 4 筆案例對應識別與原始檔。
2. `tests/test_partial_snapshot_baselines_bdd.py`：建立 4 筆 BDD 驗收測試（所有暫存目錄皆建於 `<REPO_ROOT>/.scratch` 並清理，含 `AC-ASSERT` 標記與 `record_data_source`）；`MCTSSB_S03_1` 以子程序分批平行執行既有測試套件（避開自身）並驗證 `scripts/verify_arch.py --all`。

### 3. 功能實作與 BDD 綠燈 ── `0f42e22295b9b40eb9fb881a67a4f4e91ade4f06`
1. `src/mcts_engine/engine.py`：新增唯讀屬性 `last_partial_search_tree_snapshot`（回傳深拷貝）；於 `run()` 開頭重置為 `None`，並於 `tree` 建立後拆出 `_execute_with_tree(...)` 包在 `try/except BaseException` 內，於例外拋出前擷取 `tree.export_search_tree(schema_dir=self._schema_dir)`，不吞噬也不覆蓋原例外。
2. `src/mcts_engine/__main__.py`：當啟用 `save_search_tree` 且 `engine.run`／`run_with_redline_guard` 拋出例外時，若 `engine.last_partial_search_tree_snapshot` 非 `None`，呼叫 `overlay.atomic_write_private_json(private_root, search_tree_rel, partial_snapshot)` 原子落盤至 `.private/`，繼承 `O_EXCL` 拒覆寫與 `KEV_HARNESS_PRIVATE_DIR=""` fail-closed 行為並維持原例外與非零退出碼。
3. `scripts/benchmark_baselines.py`：以純 Python 3.9+ 標準函式庫實作離線同預算四基線（`Single`、`Best-of-N`、`Sequential`、`MCTS`）× 三地形（`unimodal`、`shallow_trap`、`deep_multistep`）回歸評測，支援 `--seed`、`--budgets`、`--trials`、`--out`、`--json`，在 `l2_only` 隔離下輸出決定性 `mcts-baseline-bench/1` JSON（含 `l2_only_isolation: true` 與 `zero_l1_calls: true`），非法 `--trials`／`--budgets` 參數回傳非零退出碼，首行遵守 `from __future__ import annotations` 規範。
4. `tests/test_partial_snapshot_baselines_bdd.py`：配合實際 CLI `heuristic_rules` fallback 設定與私密路徑預檢契約（`UnsafePrivatePath`）完成對齊。

## 實測驗證結果（`PYTHONDONTWRITEBYTECODE=1`）
- 基線修復後（`e9111a17...`）：`unittest discover -s tests -q` → exit `0`（349 tests `OK`）；`verify_arch.py --all` → exit `0`；`verify_bdd_trace.py --root .` → exit `0`。
- 紅燈取證（`057b8503...`）：`ac_trace.py --red MCTSSB_S01_1 MCTSSB_S01_2 MCTSSB_S02_1 --phase partial-snapshot-baselines-p1 ...` → exit `0`（`結論：通過`）。
- 實作全套測試（對應 `0f42e222...` 程式碼）：`PYTHONPATH=src python3 -m unittest discover -s tests -v` → exit `0`（353 tests `OK`，`2494.374s`）。
- 架構與追蹤檢查：`PYTHONPATH=src python3 scripts/verify_arch.py --all` → exit `0`（`PASS`）；`PYTHONPATH=src python3 scripts/verify_bdd_trace.py --root .` → exit `0`（`PASS: verify_bdd_trace (0 findings)`）。
- 完整 BDD 綠燈驗收（`0f42e222...`）：`ac_trace.py --run --red-evidence ...` → exit `0`（必驗 4 案例全數通過：4 通過、0 未通過）。
- 乾淨度與 Trailer：`git status --porcelain --untracked-files=all` 為空；`git diff --check` exit `0`；上述各 commit 皆帶 `Refs: partial-snapshot-baselines-base-v1` 與 `Phase: partial-snapshot-baselines-p1`。
