# 交接紀錄：mcts-engine-p2-p9

- **一句話結論**：已完成 M9（`DecisionEngine 與端到端 BDD`）Beat 1 行為紅燈證據（`85f272c4e7049a471029b6588e09d302ed1663d7`）與 Beat 2 完整綠燈實作（`3438a655a51a88c144a2d72b3a6adb2fcc52981d`），通過雙版本 Python 全套 205/205 測試、架構邊界檢查與 `ac_trace.py` 部分驗收（結束碼 `3`，結論：通過），並已推送至 `origin/feat/mcts-engine-p2-p9`。
- **關鍵事實（最多 5 行）**：
  1. **嚴格檔案邊界與測試清單一對一吻合**：`git diff --name-status cb32ca39d1c875eabeef38ffaee77aed20dbeb34 3438a655a51a88c144a2d72b3a6adb2fcc52981d` 僅含允許新增之 5 個檔案（`src/mcts_engine/generators.py`、`src/mcts_engine/engine.py`、`tests/test_engine_decision.py`、`tests/test_bdd_scenarios.py`、`tests/test_engine_e2e_http.py`），16 支測試方法與 `docs/acceptance/mcts-engine-p2.tests.md` 100% 一致，且 `tests/test_bdd_scenarios.py` 精確包含 9 行 `# BDD-CORE-TAG: @core:<slug>` 一對一對應 5 份 `.feature` 之 9 個核心標籤。
  2. **Beat 1 紅燈證據與完整祖先鏈保留**：紅燈 commit `85f272c4e7049a471029b6588e09d302ed1663d7` 保持為 `HEAD`（`3438a655a51a88c144a2d72b3a6adb2fcc52981d`）之祖先，通過 `verify-trailers.sh --red-commit` 核對，並由 `ac_trace.py --red` 產出 `../mcts-dual-system-records/mcts-engine-p2/red-p9.md`（結束碼 `0`，結論：通過）。
  3. **`DecisionEngine` 與 `PolicyGenerator`／`FinalExecutor` 契約落地（C2、C3、C7、C9、C10、C11）**：`generators.py` 實作高溫 `PolicyGeneratorProtocol`／`ScriptedPolicyGenerator` 與低溫 `FinalExecutorProtocol`／`RecordingFinalExecutor` 及 `[0.0, 2.0]` 有限實數溫度與候選行動 `fail-closed` 驗證；`engine.py` 依序協調回滾檢查、收斂檢查、全決策延遲預算、UCB1 選點、展開、三階段平行評估與 `Backpropagation`，確保 `mode="shadow"` 決策與 `l2_only` 搜尋樹快照 100% 一致、回滾後 `system1_calls_after_rollback == 0`、無可行路徑時 `viable=False` 且不呼叫 `FinalExecutor`、私密軌跡異常維持 `fail-closed`。
  4. **雙版本直譯器與部分驗收全數通過**：於 Python 3.9.6 與 Python 3.15.2 執行 M9 三份測試套件（16/16 `OK`）、全套回歸測試（205/205 `OK`）與 `scripts/verify_arch.py --all --require-clean-git`（`PASS`）皆通過；`ac_trace.py --run --cases MCTS_S09_1..MCTS_S11_2` 回傳預期結束碼 `3`（結論：通過，未通過案例：無）。
  5. **下一步動作**：由整合者對受審頂端 SHA `3438a655a51a88c144a2d72b3a6adb2fcc52981d` 啟動獨立唯讀審查（`review-p9-r1.md`），通過後提交紀錄分支並於整合分支 `feat/mcts-engine-p2` 執行 4.5 squash 合併與 4.6 整合驗證。

- **目前狀態**：待審查（分支：`feat/mcts-engine-p2-p9`，最新 SHA：`3438a655a51a88c144a2d72b3a6adb2fcc52981d`）
- **基準起點**：`mcts-engine-p2-base-v5`（`cb32ca39d1c875eabeef38ffaee77aed20dbeb34`）
- **相關連結**：規劃書 `mcts-engine-p2-plan-v1`（`docs/plans/mcts-engine-p2.md`） ｜ 票單 `mcts-engine-p2-plan-v1` ｜ 紅燈證據 `../mcts-dual-system-records/mcts-engine-p2/red-p9.md`

## 1. 已做的決定
- **統一以 `System1CallCounter` 包裝所有 `system1_client` 與 `system1_adapter` 路徑**：無論呼叫端傳入 `KevClientProtocol`、內建 `System1Adapter` 或自訂鴨子型別轉接器（含不接受 `timeout` 參數之簽名，透過 `_filter_supported_kwargs` 過濾），皆強制納入綁定 `RollbackSwitch` 之 `System1CallCounter`（`latch_rollback=True`、`drain_timeout=max(0.05, max_effect_seconds or 5.0)`），確保中途切換 `KEVH_L1_ENABLED=0` 或非法環境變數值時於下一輪前 `<= 5` 秒鎖定 `l2_only` 且 `system1_calls_after_rollback == 0`。
- **Shadow Mode 搜尋決策完全隔離（`decision_applied=False`）**：於 `effective_mode == "shadow"` 時，寫入 `TreeManager` 之 `Choice` Top-K、`prior_probability`、`Noul` 早停、價值打分與 `Backpropagation` 全部由 `adapter=None` 之 L2／備援 `ParallelEvaluator` 決定，旁路影子觀測僅寫入 `shadow_observations` 供校準檢視而絕不改動 `TreeManager` 節點狀態或機率，使 `export_search_tree()` 匯出快照與相同輸入之 `l2_only` 模式 100% 一致。
- **待驗證假設 A3、A6 讀檔確認**：開工前已核對 `features/*.feature` 全部 5 份規格與 `docs/overlay-and-rollback.md`：確認 `goal_reached` 觸發該狀態節點終止、跳過 `Score`、以 `1.0` 執行 `Backpropagation` 並使引擎於下一輪收斂檢查以 `stop_reason="goal_reached"` 結束搜尋（A3）；確認 9 個 `@core:*` 標籤與檔案歸屬完全吻合並以單一 `# BDD-CORE-TAG: @core:<slug>` 標記於 `tests/test_bdd_scenarios.py`（A6）。

## 2. 已驗證／未驗證
- **已驗證（受測 SHA：`3438a655a51a88c144a2d72b3a6adb2fcc52981d`）**：
  - Beat 1 紅燈 commit trailer 與紅燈證據（紅燈 SHA：`85f272c4e7049a471029b6588e09d302ed1663d7`）：
    - `verify-trailers.sh --red-commit 85f272c4e7049a471029b6588e09d302ed1663d7 --phase mcts-engine-p2-p9` → `OK`
    - `ac_trace.py --red MCTS_S09_1..MCTS_S11_2 --phase mcts-engine-p2-p9 ... --report ../mcts-dual-system-records/mcts-engine-p2/red-p9.md` → 結束碼 `0`（結論：通過）
  - Python 3.9.6：
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_engine_decision.py" -v` → 5/5 `OK`
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_engine_e2e_http.py" -v` → 2/2 `OK`
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_bdd_scenarios.py" -v` → 9/9 `OK`
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -v` → 205/205 `OK`
    - `PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_arch.py --all --require-clean-git` → `PASS`
  - Python 3.15.2：
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_engine_decision.py" -v` → 5/5 `OK`
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_engine_e2e_http.py" -v` → 2/2 `OK`
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_bdd_scenarios.py" -v` → 9/9 `OK`
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_system1_parallel.py" -v` → 5/5 `OK`（連同其餘 200 支測試共 205/205 通過）
    - `PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_arch.py --all --require-clean-git` → `PASS`
  - 部分驗收與紅燈證據追溯：
    - `ac_trace.py --run --cases MCTS_S09_1..MCTS_S11_2 --red-evidence ../mcts-dual-system-records/mcts-engine-p2/red-p9.md ...` → 結束碼 `3`（結論：通過，16/16 通過，未通過案例：無）
- **未驗證**：
  - M9 獨立唯讀審查（`review-p9-r1.md`）與整合分支 `feat/mcts-engine-p2` 4.5 squash 合併後之 4.6 完整 `ac_trace.py --run` 整合驗證（由整合者執行）。
  - M10 `scripts/run_dual_python.sh` 與 M11 `scripts/verify_bdd_trace.py` CLI 腳本（排定於後續 `p10`、`p11` 階段實作）。

## 3. 下一步
1. 整合者對 `feat/mcts-engine-p2-p9` 受審頂端 SHA `3438a655a51a88c144a2d72b3a6adb2fcc52981d`（基準 `cb32ca39d1c875eabeef38ffaee77aed20dbeb34`）執行獨立唯讀審查並產出 `../mcts-dual-system-records/mcts-engine-p2/review-p9-r1.md`。
2. 審查通過後由整合者 commit 紀錄分支，並於整合分支 `feat/mcts-engine-p2` 執行 4.5 squash 合併、4.6 整合驗證與打下一波 base tag 啟動 `M10`。

## 4. 環境設定（嚴禁寫入密碼或 Token）
- 所有 Python 測試與工具執行均須前置設定環境變數 `PYTHONDONTWRITEBYTECODE=1`（勿以 `-B` 代替）並帶 `PYTHONPATH=src`。
- 雙版本直譯器環境：Python 3.9.6 與 Python 3.15.2；測試僅連線本機迴圈位址 `127.0.0.1` 並以 `tempfile.TemporaryDirectory()` 建立工作樹外暫存目錄。
