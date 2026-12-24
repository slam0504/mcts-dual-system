# 交接紀錄：mcts-engine-p3-p9

- **一句話結論**：待 R1 審查（分支 `feat/mcts-engine-p3-p9` 已完成 M9 `kevh` 選填動態紅線橋接 `kevh_bridge.py` 與 S14–S15 測試，雙版本 Python 3.9.6／3.15.2 全數通過；最新受審 SHA：`ef7799df4e7f61dbfeed1e8dce4f5dd0cb32d7c3`，紅燈 SHA：`fd9fd9921d699a4fe7be957a87247d089e563a3f`）
- **關鍵事實（最多 5 行）**：
  1. 本階段僅新增／修改白名單 4 檔：`src/mcts_engine/kevh_bridge.py`、`tests/test_p3_kevh_bridge.py`、`tests/test_p3_kevh_integration.py`、`docs/acceptance/mcts-engine-p3.tests.md`；自紅燈 SHA `fd9fd9921d699a4fe7be957a87247d089e563a3f` 至綠燈 `ef7799df4e7f61dbfeed1e8dce4f5dd0cb32d7c3`，`git diff -- tests/` 完全為空。
  2. `kevh_bridge.py` 僅依賴 Python 3.9+ 標準函式庫與 `mcts_engine.errors.ContractViolation`；以兩階段 `_load_kevh_redline` 精確區分「頂層未安裝 `kevh`」（`allow_unavailable=True` 離線放行、`False` 拋 `ContractViolation`）與「已安裝 `kevh` 但內部匯入損毀或缺少 `redline`／`assert_l1`」（一律 `fail-closed` 拋 `ContractViolation`）。
  3. `KevhRedlineGuard` 呼叫 `kevh.redline.assert_l1` 時顯式傳遞 keyword `repo_root=self._repo_root`（及選填 `registry_path`），避免 `find_repo_root()` 將本 repo 誤判為 `kev-harness` 根目錄；`run_with_redline_guard` 與 `run_guarded` 於進入 `DecisionEngine.run` 前先檢查節點，L0／L2（`WF-09`）／未知／空白節點立即拋 `ContractViolation`，確保 System 1、Shadow 與 `LocalChatServer` 呼叫數皆嚴格為 `0`。
  4. 雙版本（`/usr/bin/python3` 3.9.6 與 `/opt/homebrew/bin/python3` 3.15.2）通過 2 個 `test_in_memory_*` 沙盒測試、M9 兩支測試檔（5 tests OK）、`verify_bdd_trace.py --root .`（0 findings）與 `verify_arch.py --all --require-clean-git`（PASS）；全倉 `unittest discover -s tests -v` 253 tests OK（`1030.761s`，見 `../mcts-dual-system-records/mcts-engine-p3/verify-p9-r1.log`）。
  5. 完整 `ac_trace.py --run`（累計 `red-p3.md`..`red-p9.md`）輸出 `../mcts-dual-system-records/mcts-engine-p3/acceptance-run-p9.md`（exit `0`、`結論：通過`、`HEAD ef7799df4e7f61dbfeed1e8dce4f5dd0cb32d7c3`）；已推送 `origin/feat/mcts-engine-p3-p9` 且 `.scratch` 已清除、工作樹乾淨。

- **目前狀態**：待 R1 審查（分支：`feat/mcts-engine-p3-p9`，最新受審 SHA：`ef7799df4e7f61dbfeed1e8dce4f5dd0cb32d7c3`，紅燈 SHA：`fd9fd9921d699a4fe7be957a87247d089e563a3f`）
- **基準起點**：`mcts-engine-p3-base-v9`（`30de22e0cc2579413116b79406986e407013ed12`）
- **相關連結**：規劃書 `mcts-engine-p3-plan-v1` ｜ 票單 `mcts-engine-p3-plan-v1` ｜ 紅燈證據 `../mcts-dual-system-records/mcts-engine-p3/red-p9.md` ｜ R1 驗證 log `../mcts-dual-system-records/mcts-engine-p3/verify-p9-r1.log` ｜ 階段完整驗收報告 `../mcts-dual-system-records/mcts-engine-p3/acceptance-run-p9.md`

## 1. 已做的決定
- **Clean Architecture 嚴格單向依賴（`src/mcts_engine/kevh_bridge.py`）**：
  - `kevh_bridge.py` 不匯入 `engine`、`tree`、`models`、`system2_gateway`、`overlay` 等上層或平級模組，僅依賴標準函式庫與 `mcts_engine.errors.ContractViolation`；頂層無靜態 `import kevh`。
- **兩階段動態載入與損毀偵測（`_load_kevh_redline`）**：
  - Step A 執行 `importlib.import_module("kevh")`：僅當 `isinstance(exc, ModuleNotFoundError)`、`exc.name == "kevh"` 且 `traceback.extract_tb(exc.__traceback__)` 中無任何 frame 位於 `kevh` 套件目錄或 `kevh.py` 內時，才判定為頂層未安裝 `kevh`（依 `allow_unavailable` 回傳 `None` 或拋 `ContractViolation`）；其餘任何 `ImportError`、`ModuleNotFoundError`（如 `kevh/__init__.py` 缺相依）或語法／執行期錯誤一律 `fail-closed`。
  - Step B 執行 `importlib.import_module("kevh.redline")`：在頂層 `kevh` 已存在前提下，任何匯入失敗或缺少可呼叫 `assert_l1`／合法 `RedlineViolation` 一律拋 `ContractViolation`。
- **顯式 `repo_root` 與前置攔截入口**：
  - 當 `kevh` 不可用且 `allow_unavailable=True` 時，允許 `repo_root=None` 進行格式驗證與離線放行（供 M11 CLI 無 `--kevh-root` 離線模式使用）；一旦 `kevh` 已載入且需執行 `assert_l1`，強制要求 `repo_root` 或 `registry_path` 非 `None` 並顯式傳遞 keyword `repo_root=self._repo_root`。
  - `run_with_redline_guard` 與 `KevhRedlineGuard.run_guarded` 以 duck-typing 支援具 `.run(...)` 的物件（如 `DecisionEngine`）或一般 callable，先執行 `guard.check_node(node_id)` 再呼叫目標。

## 2. 已驗證／未驗證
- **已驗證（受測 SHA：`ef7799df4e7f61dbfeed1e8dce4f5dd0cb32d7c3`，基準 SHA：`30de22e0cc2579413116b79406986e407013ed12`，完整輸出見 `../mcts-dual-system-records/mcts-engine-p3/verify-p9-r1.log`）**：
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /usr/bin/python3` 與 `/opt/homebrew/bin/python3` 執行 2 個 `test_in_memory_*` 沙盒測試 → 雙版皆通過（2 tests OK）
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /usr/bin/python3` 與 `/opt/homebrew/bin/python3` 執行 `unittest tests.test_p3_kevh_bridge tests.test_p3_kevh_integration -v` → 雙版皆通過（5 tests OK）
  - `PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3` 與 `/opt/homebrew/bin/python3` 執行 `scripts/verify_bdd_trace.py --root .` → 雙版皆通過（`PASS: verify_bdd_trace (0 findings)`）
  - `PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3` 與 `/opt/homebrew/bin/python3` 執行 `scripts/verify_arch.py --all --require-clean-git` → 雙版皆通過（`PASS`）
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /opt/homebrew/bin/python3 -m unittest discover -s tests -v` → 通過（253 tests OK，`1030.761s`）
  - `ac_trace.py --red MCTSP3_S14_1 MCTSP3_S14_2 MCTSP3_S15_1 --phase mcts-engine-p3-p9 ... --report ../mcts-dual-system-records/mcts-engine-p3/red-p9.md` → 通過（exit `0`，紅燈 SHA `fd9fd9921d699a4fe7be957a87247d089e563a3f`，3 案皆為 `failure｜AssertionError`）
  - `ac_trace.py --run ... --red-evidence red-p3.md..red-p9.md --report ../mcts-dual-system-records/mcts-engine-p3/acceptance-run-p9.md` → 通過（exit `0`，`結論：通過`，HEAD `ef7799df4e7f61dbfeed1e8dce4f5dd0cb32d7c3`）
- **未驗證**：
  - `S16`–`S18` 後續里程碑案例 → 原因：已列入 `acceptance-approval-v1.md` 核准延後項目，屬 M10–M11 範圍。

## 3. 下一步
1. 整合者於紀錄分支處理 `red-p9.md`、`verify-p9-r1.log`、`acceptance-run-p9.md`、`handoff-p9.md` 後，依基準 `30de22e0cc2579413116b79406986e407013ed12` 與受審 SHA `ef7799df4e7f61dbfeed1e8dce4f5dd0cb32d7c3` 送審 R1。
2. 審查通過後依 4.5／4.6 squash 合併回 `feat/mcts-engine-p3` 並推進 M10／M11。

## 4. 環境設定（嚴禁寫入密碼或 Token）
- 需準備 Python 3.9（`/usr/bin/python3`）與 Python 3.15（`/opt/homebrew/bin/python3`），執行時需設定 `PYTHONDONTWRITEBYTECODE=1` 與 `PYTHONPATH=src`；磁碟假 `kevh` 套件測試於 `.scratch/` 建立隔離暫存目錄，而 2 個 `test_in_memory_*` 測試可於無寫檔與無 TCP `bind()` 沙盒內直接執行。
