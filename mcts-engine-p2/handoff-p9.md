# 交接紀錄：mcts-engine-p2-p9

- **一句話結論**：已完成 M9（`DecisionEngine 與端到端 BDD`）第 3 輪（R3）最終收斂修正（`18b2b5c389782a2c8d0ee0738dd1b26f30e0c094`），徹底移除 `shadow_clock_offset` 並將 `mode="shadow"` 旁路觀測移出主搜尋迴圈阻塞路徑，同時嚴守原始 `run_deadline = start_s + full_run_max_seconds` 截止時間契約與 Shadow 決策完全隔離，通過雙版本 Python 測試與架構檢查並已推送至 `origin/feat/mcts-engine-p2-p9`。
- **關鍵事實（最多 5 行）**：
  1. **嚴格檔案邊界與測試清單一對一吻合**：`git diff --name-status cb32ca39d1c875eabeef38ffaee77aed20dbeb34 18b2b5c389782a2c8d0ee0738dd1b26f30e0c094` 僅含允許新增之 5 個檔案（`src/mcts_engine/generators.py`、`src/mcts_engine/engine.py`、`tests/test_engine_decision.py`、`tests/test_bdd_scenarios.py`、`tests/test_engine_e2e_http.py`），R3 僅修改 `engine.py` 與 `test_engine_decision.py`（未新增 `def test_*` 方法名稱，維持 16 支測試與 `docs/acceptance/mcts-engine-p2.tests.md` 100% 一致，且完整保留 R1／R2 所有既有斷言）。
  2. **Beat 1 紅燈證據與完整祖先鏈保留**：紅燈 commit `85f272c4e7049a471029b6588e09d302ed1663d7`、R1 commit `3438a655a51a88c144a2d72b3a6adb2fcc52981d` 與 R2 commit `d683783ea1e49f8078a6320e89bfb9a840c9a816` 均保持為 R3 `HEAD`（`18b2b5c389782a2c8d0ee0738dd1b26f30e0c094`）之祖先，且通過 `verify-trailers.sh --red-commit` 核對。
  3. **R3 零偏移原始 `run_deadline` 與非阻塞旁路架構（`MCTS_S09_4`）**：完全移除 `shadow_clock_offset`，讓搜尋迴圈步驟 3 與 `l2_evaluator` 100% 綁定原始 `self._clock` 與 `run_deadline`（絕不在 `self._read_clock() >= run_deadline` 後啟動任何新搜尋迭代）；真實 `time.monotonic` 下以單執行緒背景旁路池 `shadow_pool` 並行觀測並於 `run_deadline` 截止回收，決定性假時鐘／步進時鐘下於搜尋迴圈收斂後剩餘 `run_deadline` 內依序補跑，另新增唯讀 `DecisionEngine.shadow_errors` 暴露旁路異常診斷字串。
  4. **全程截止契約＋決策隔離並存回歸測試與雙版本直譯器驗證全數通過**：於 `MCTS_S09_4` 保留 R2 全數回歸案例並新增三組並存斷言（假時鐘展開起點 `[100.0, 100.2, 100.4]` 全數 `< 101.0`、假時鐘 `[200.0, 200.4, 200.8]` 於第 4 輪前一致以 `STOP_LATENCY_BUDGET_EXHAUSTED` 收斂、真實 `time.monotonic` `20` 輪 × `35ms` 搭配 `0.5s` 阻塞影子服務每次展開起點全數 `< 1.0s` 且總耗時 `< 1.35s`）；Python 3.9.6 與 Python 3.15.2 執行 M9 全套測試、`test_engine_pysyntax.py` 與 `scripts/verify_arch.py --all --require-clean-git` 皆為 `OK`／`PASS`。
  5. **下一步動作**：由整合者對 R3 受審頂端 SHA `18b2b5c389782a2c8d0ee0738dd1b26f30e0c094` 啟動第 3 輪獨立唯讀審查與審計，通過後提交紀錄分支並於整合分支 `feat/mcts-engine-p2` 執行 4.5 squash 合併與 4.6 整合驗證。

- **目前狀態**：待第 3 輪審查（分支：`feat/mcts-engine-p2-p9`，最新 SHA：`18b2b5c389782a2c8d0ee0738dd1b26f30e0c094`）
- **基準起點**：`mcts-engine-p2-base-v5`（`cb32ca39d1c875eabeef38ffaee77aed20dbeb34`）
- **相關連結**：規劃書 `mcts-engine-p2-plan-v1`（`docs/plans/mcts-engine-p2.md`） ｜ 票單 `mcts-engine-p2-plan-v1` ｜ 紅燈證據 `../mcts-dual-system-records/mcts-engine-p2/red-p9.md` ｜ R1 審查 `../mcts-dual-system-records/mcts-engine-p2/review-p9-r1.md` ｜ R2 審查 `../mcts-dual-system-records/mcts-engine-p2/review-p9-r2.md`

## 1. 已做的決定
- **統一以 `System1CallCounter` 包裝所有 `system1_client` 與 `system1_adapter` 路徑**：無論呼叫端傳入 `KevClientProtocol`、內建 `System1Adapter` 或自訂鴨子型別轉接器（含不接受 `timeout` 參數之簽名，透過 `_filter_supported_kwargs` 過濾），皆強制納入綁定 `RollbackSwitch` 之 `System1CallCounter`（`latch_rollback=True`、`drain_timeout=max(0.05, max_effect_seconds or 5.0)`），並以 `rollback_lock`／`rollback_latched` 保護主執行緒與背景旁路執行緒併發回滾狀態同步，確保中途切換 `KEVH_L1_ENABLED=0` 或非法環境變數值時於下一輪前 `<= 5` 秒鎖定 `l2_only` 且 `system1_calls_after_rollback == 0`。
- **Shadow Mode 零偏移原始 `run_deadline` 鐵律與非阻塞旁路觀測（R3 終極收斂，`decision_applied=False`）**：
  - 資料面：寫入 `TreeManager` 之 `Choice` Top-K、`prior_probability`、`Noul` 早停、價值打分與 `Backpropagation` 全部由綁定原始 `self._clock` 且 `adapter=None` 之 `l2_evaluator` 決定。
  - 全程截止時間與非阻塞旁路面：徹底移除 `shadow_clock_offset`，搜尋迴圈步驟 3 直接檢查原始 `run_deadline - self._read_clock() <= 0.0`；於真實 `time.monotonic` 下透過單執行緒背景旁路池 `ThreadPoolExecutor(max_workers=1)` 非阻塞提交影子評估並在搜尋收斂後於剩餘 `run_deadline` 內等待回收（逾限立即設 `shadow_stop`、`close_for_timeout()` 並 `shutdown(wait=False, cancel_futures=True)`），於決定性假時鐘／步進時鐘下維持搜尋迴圈內時鐘讀取序列與 `l2_only` 100% 逐次相同並於收斂後剩餘 `run_deadline` 內依序補跑，且將非預期例外記錄至唯讀 `DecisionEngine.shadow_errors`。
- **待驗證假設 A3、A6 讀檔確認**：開工前已核對 `features/*.feature` 全部 5 份規格與 `docs/overlay-and-rollback.md`：確認 `goal_reached` 觸發該狀態節點終止、跳過 `Score`、以 `1.0` 執行 `Backpropagation` 並使引擎於下一輪收斂檢查以 `stop_reason="goal_reached"` 結束搜尋（A3）；確認 9 個 `@core:*` 標籤與檔案歸屬完全吻合並以單一 `# BDD-CORE-TAG: @core:<slug>` 標記於 `tests/test_bdd_scenarios.py`（A6）。

## 2. 已驗證／未驗證
- **已驗證（受測 R3 SHA：`18b2b5c389782a2c8d0ee0738dd1b26f30e0c094`）**：
  - 祖先鏈與 trailer 核對：
    - `git merge-base --is-ancestor 85f272c4e7049a471029b6588e09d302ed1663d7 HEAD` → exit `0`
    - `git merge-base --is-ancestor 3438a655a51a88c144a2d72b3a6adb2fcc52981d HEAD` → exit `0`
    - `git merge-base --is-ancestor d683783ea1e49f8078a6320e89bfb9a840c9a816 HEAD` → exit `0`
    - `verify-trailers.sh --red-commit HEAD --phase mcts-engine-p2-p9` → `OK`
  - Python 3.9.6：
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_engine_decision.py" -v` → 5/5 `OK`（含 R2 全數回歸案例、`shadow_errors` 診斷斷言及新增三組假時鐘／真實 `time.monotonic` 全程截止契約＋決策隔離並存斷言）
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_engine_e2e_http.py" -v` → 2/2 `OK`
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_bdd_scenarios.py" -v` → 9/9 `OK`
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_engine_pysyntax.py" -v` → 1/1 `OK`
    - `PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_arch.py --all --require-clean-git` → `PASS`
  - Python 3.15.2：
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_engine_decision.py" -v` → 5/5 `OK`
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_engine_e2e_http.py" -v` → 2/2 `OK`
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_bdd_scenarios.py" -v` → 9/9 `OK`
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_engine_pysyntax.py" -v` → 1/1 `OK`
    - `PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_arch.py --all --require-clean-git` → `PASS`
- **未驗證**：
  - M9 第 3 輪獨立唯讀審查／審計與整合分支 `feat/mcts-engine-p2` 4.5 squash 合併後之 4.6 完整 `ac_trace.py --run` 整合驗證（由整合者執行）。
  - M10 `scripts/run_dual_python.sh` 與 M11 `scripts/verify_bdd_trace.py` CLI 腳本（排定於後續 `p10`、`p11` 階段實作）。

## 3. 下一步
1. 整合者對 `feat/mcts-engine-p2-p9` 受審頂端 SHA `18b2b5c389782a2c8d0ee0738dd1b26f30e0c094`（基準 `cb32ca39d1c875eabeef38ffaee77aed20dbeb34`）執行第 3 輪獨立唯讀審查與審計。
2. 審查通過後由整合者 commit 紀錄分支，並於整合分支 `feat/mcts-engine-p2` 執行 4.5 squash 合併、4.6 整合驗證與打下一波 base tag 啟動 `M10`。

## 4. 環境設定（嚴禁寫入密碼或 Token）
- 所有 Python 測試與工具執行均須前置設定環境變數 `PYTHONDONTWRITEBYTECODE=1`（勿以 `-B` 代替）並帶 `PYTHONPATH=src`。
- 雙版本直譯器環境：Python 3.9.6 與 Python 3.15.2；測試僅連線本機迴圈位址 `127.0.0.1` 並以 `tempfile.TemporaryDirectory()` 建立工作樹外暫存目錄。
