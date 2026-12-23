# 交接紀錄：mcts-engine-p3-p3

- **一句話結論**：待審查（分支 `feat/mcts-engine-p3-p3` 紅燈 SHA：`7dc1d95a60c1a99ae463e5458d54496bae9d7e64`，最新綠燈受審 SHA：`e22a56aab6de25a7849d038b33b0072dd54485ce`）
- **關鍵事實（最多 5 行）**：
  1. 僅修改與新增邊界內 11 個檔案：`src/mcts_engine/schema_check.py`、`src/mcts_engine/schemas/__init__.py`、5 份隨包 `*.schema.json`、`tests/test_package_schema_resources.py`、`tests/test_package_schema_drift.py`、`tests/test_package_save_tree_hook.py` 與 `docs/acceptance/mcts-engine-p3.tests.md`。
  2. 先提交紅燈 `7dc1d95a60c1a99ae463e5458d54496bae9d7e64` 並以 `ac_trace.py --red MCTSP3_S01_1 MCTSP3_S01_2 MCTSP3_S02_1` 取證通過（`../mcts-dual-system-records/mcts-engine-p3/red-p3.md`），再追加綠燈 `e22a56aab6de25a7849d038b33b0072dd54485ce`（未改寫紅燈 SHA）。
  3. 雙版本 Python（3.9.6 與 3.15.2）驗證全數通過：`test_package_*.py`（4 tests OK）、`test_engine_config`/`test_engine_pysyntax`/`test_trajectory_store`（9 tests OK）、`verify_bdd_trace.py --root .`（0 findings）、`verify_arch.py --all --require-clean-git`（PASS），完整 log 存於 `../mcts-dual-system-records/mcts-engine-p3/verify-p3-r1.log`。
  4. `ac_trace.py --run --cases MCTSP3_S01_1 MCTSP3_S01_2 MCTSP3_S02_1 MCTSP3_S03_1` 以結束碼 `3` 通過（4 筆全過，其中 `S01_1..S02_1` 綁定 `red-p3.md`、測試檔與紅燈 commit 零差異）。
  5. 阻塞風險：無（`git status --porcelain --untracked-files=all` 為空、無 `.scratch/` 殘留，已推送至 `origin/feat/mcts-engine-p3-p3`）。

- **目前狀態**：待審查（分支：`feat/mcts-engine-p3-p3`，最新受審 SHA：`e22a56aab6de25a7849d038b33b0072dd54485ce`，紅燈 SHA：`7dc1d95a60c1a99ae463e5458d54496bae9d7e64`）
- **基準起點**：`mcts-engine-p3-base-v2`（`a3aa4ed5dd0e83f0f0e1363893c7d1e8f75bf318`）
- **相關連結**：規劃書 `mcts-engine-p3-plan-v1` ｜ 票單 `mcts-engine-p3-plan-v1` ｜ 紅燈證據 `../mcts-dual-system-records/mcts-engine-p3/red-p3.md` ｜ 驗證 log `../mcts-dual-system-records/mcts-engine-p3/verify-p3-r1.log`

## 1. 已做的決定
- **隨包資源載入與 symlink 防護**：`load_schema` 於 `schema_dir is not None` 時完全保留既有檔案路徑檢查與讀取邏輯；於 `schema_dir is None` 時透過 `importlib.resources.files("mcts_engine.schemas").joinpath(filename)` 讀取，若底層對應實體路徑為 symlink（或目錄／檔案不可用）則拋出 `ContractViolation`，確保 Python 3.9.6 與 3.15.2 皆零棄用警告且於儲存庫外目錄正常運作。
- **實體 Schema 副本與零漂移檢查**：於 `src/mcts_engine/schemas/` 建立 `__init__.py` 與 5 份一般實體 `.schema.json`（非 symlink），並在 `tests/test_package_schema_drift.py` 封裝 `compare_schema_directories` 比對兩側集合、一般檔案屬性與逐檔位元組／SHA-256，搭配 `.scratch/` 篡改／缺檔／多檔／symlink 反例驗證。
- **`before_write_hook` 行為實證對齊**：`overlay.atomic_write_private_json` 依設計傳入 `private_root`（`Path`）予 `before_write_hook`，因此 `MCTSP3_S03_1` 直接驗證 `save_tree` 與 `save_from_tree` 正常觸發回呼一次（接收解析為隔離私密目錄之 `Path`）、落盤檔通過 `trajectory` Schema，且回呼拋出 `RuntimeError("boom")` 時原樣傳播、目標檔不存在且私密目錄無 `.tmp` 殘留。

## 2. 已驗證／未驗證
- **已驗證（受測 SHA：`e22a56aab6de25a7849d038b33b0072dd54485ce`，完整輸出見 `../mcts-dual-system-records/mcts-engine-p3/verify-p3-r1.log`）**：
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /usr/bin/python3 -m unittest discover -s tests -p "test_package_*.py" -v`（3.9.6）→ 通過（4 tests OK）
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /usr/bin/python3 -m unittest tests.test_engine_config tests.test_engine_pysyntax tests.test_trajectory_store -v`（3.9.6）→ 通過（9 tests OK）
  - `PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3 scripts/verify_bdd_trace.py --root .`（3.9.6）→ 通過（0 findings）
  - `PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3 scripts/verify_arch.py --all --require-clean-git`（3.9.6）→ 通過（PASS）
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /opt/homebrew/bin/python3 -m unittest discover -s tests -p "test_package_*.py" -v`（3.15.2）→ 通過（4 tests OK）
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /opt/homebrew/bin/python3 -m unittest tests.test_engine_config tests.test_engine_pysyntax tests.test_trajectory_store -v`（3.15.2）→ 通過（9 tests OK）
  - `PYTHONDONTWRITEBYTECODE=1 /opt/homebrew/bin/python3 scripts/verify_bdd_trace.py --root .`（3.15.2）→ 通過（0 findings）
  - `PYTHONDONTWRITEBYTECODE=1 /opt/homebrew/bin/python3 scripts/verify_arch.py --all --require-clean-git`（3.15.2）→ 通過（PASS）
  - `PYTHONDONTWRITEBYTECODE=1 python3 /Users/eason/playground/workflow/bdd-acceptance/tools/ac_trace.py --run --cases MCTSP3_S01_1 MCTSP3_S01_2 MCTSP3_S02_1 MCTSP3_S03_1 ...` → 通過（結束碼 `3`，4/4 必驗案例通過並綁定 `red-p3.md`）
  - `git status --porcelain --untracked-files=all` → 空（無 `.scratch/` 殘留）
- **未驗證**：
  - `S04` wheel 建置與整合分支合併後完整 `ac_trace.py --run` → 原因：屬後續里程碑 M4 與整合者 4.6／4.7 職責。

## 3. 下一步
1. 整合者送審 `feat/mcts-engine-p3-p3`（基準 SHA：`a3aa4ed5dd0e83f0f0e1363893c7d1e8f75bf318`，受審 SHA：`e22a56aab6de25a7849d038b33b0072dd54485ce`）並依審查結論決定是否進入 4.5 squash 合併。
2. 合併後於整合分支執行 4.6 整合驗證與新 base tag 建立，供 M4（`p4`）接續使用。

## 4. 環境設定（嚴禁寫入密碼或 Token）
- 需準備 Python 3.9（`/usr/bin/python3`）與 Python 3.15（`/opt/homebrew/bin/python3`），執行時需設定 `PYTHONDONTWRITEBYTECODE=1` 與 `PYTHONPATH=src`（`MCTSP3_S03_1` 於測試內自動以 `.scratch/` 隔離目錄覆寫 `KEV_HARNESS_PRIVATE_DIR`）。
