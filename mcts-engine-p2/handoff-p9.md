# 交接紀錄：mcts-engine-p2-p9

- **一句話結論**：已完成 M9（`DecisionEngine 與端到端 BDD`）第 5 輪（R5）極小外科手術收斂修正（`67998b40db8ea30ed021369f94e92b5d90abe012`），於 `_ShadowDeadlineClient` 徹底移除首筆免檢權杖（`_prechecked_first_call`／`arm_prechecked_round`），改由 `check_remaining()` 無條件核對首筆 `Choice` 在內之每筆遠端派發是否逾原始 `run_deadline`，並新增 `_ShadowDeadlineLocalEvaluator` 防止 Shadow 本地備援於逾限後執行且同步標記 `timed_out=True`，通過雙版本 Python 全套 205 支測試與架構檢查並已推送至 `origin/feat/mcts-engine-p2-p9`。
- **關鍵事實（最多 5 行）**：
  1. **嚴格檔案邊界與測試清單一對一吻合**：`git diff --name-status cb32ca39d1c875eabeef38ffaee77aed20dbeb34 67998b40db8ea30ed021369f94e92b5d90abe012` 僅含允許新增之 5 個檔案（`src/mcts_engine/generators.py`、`src/mcts_engine/engine.py`、`tests/test_engine_decision.py`、`tests/test_bdd_scenarios.py`、`tests/test_engine_e2e_http.py`），R5 僅修改 `engine.py` 與 `test_engine_decision.py`（維持 16 支測試與 `docs/acceptance/mcts-engine-p2.tests.md` 100% 一致，且 AST 比對 `R4_assertions_removed_or_changed=0`）。
  2. **Beat 1 紅燈證據與完整祖先鏈保留**：紅燈 commit `85f272c4e7049a471029b6588e09d302ed1663d7`、R1 commit `3438a655a51a88c144a2d72b3a6adb2fcc52981d`、R2 commit `d683783ea1e49f8078a6320e89bfb9a840c9a816`、R3 commit `18b2b5c389782a2c8d0ee0738dd1b26f30e0c094` 與 R4 commit `686b08f5e8697570ed9a44848bb4e6d5f9472e61` 均保持為 R5 `HEAD`（`67998b40db8ea30ed021369f94e92b5d90abe012`）之祖先，且通過 `verify-trailers.sh --red-commit` 核對。
  3. **R5 首筆無免檢硬截止守衛與本地備援截止封鎖**：於 `_ShadowDeadlineClient` 刪除首筆免檢權杖並統一以 `bind_round_gate`＋`check_remaining()` 逐次無條件重讀 `run_deadline - self._read_clock()`（包含首筆 `Choice`），逾限立即鎖定 `_deadline_exhausted`、呼叫 `RoundGate.close_for_timeout()` 並拋出 `System1Unavailable`；另新增 `_ShadowDeadlineLocalEvaluator` 僅包住 Shadow `ParallelEvaluator` 之 `local_evaluator`（不包 `l2_evaluator`），逾限立即拋 `TimeoutError` 退回純記憶體 `HeuristicRules`，並於觀測結果同步 `dataclasses.replace(..., timed_out=True)`。
  4. **預檢後超時對抗回歸測試與雙版本全套 205 支測試通過**：於 `MCTS_S09_4` 末尾新增 Sub-check 6d（注入時鐘 `100.0`、`tick_step` `0.0`／`0.05`、預算 `1.0s`、1／2 輪、1／2 候選、`pre_acquire_hook("choice", ...)` 推進 `+1.01s` 與精確邊界 `+1.00s`，對照 `MODE_ACTIVE` 與 `MODE_SHADOW` 派發清單皆為 `[]`、`total_calls == 0`、`late == 0`，並涵蓋自訂鴨子型別 `system1_adapter` 與 `local_lightweight_model` 逾限零遠端與零逾限 `local_evaluator` 呼叫）；Python 3.9.6 與 Python 3.15.2 全套 205 支測試與 `scripts/verify_arch.py --all --require-clean-git` 皆為 `OK`／`PASS`。
  5. **下一步動作**：由整合者對 R5 受審頂端 SHA `67998b40db8ea30ed021369f94e92b5d90abe012` 啟動第 5 輪審查確認，通過後提交紀錄分支並於整合分支 `feat/mcts-engine-p2` 執行 4.5 squash 合併與 4.6 整合驗證。

- **目前狀態**：待第 5 輪審查（分支：`feat/mcts-engine-p2-p9`，最新 SHA：`67998b40db8ea30ed021369f94e92b5d90abe012`）
- **基準起點**：`mcts-engine-p2-base-v5`（`cb32ca39d1c875eabeef38ffaee77aed20dbeb34`）
- **相關連結**：規劃書 `mcts-engine-p2-plan-v1`（`docs/plans/mcts-engine-p2.md`） ｜ 票單 `mcts-engine-p2-plan-v1` ｜ 紅燈證據 `../mcts-dual-system-records/mcts-engine-p2/red-p9.md` ｜ R1 審查 `../mcts-dual-system-records/mcts-engine-p2/review-p9-r1.md` ｜ R2 審查 `../mcts-dual-system-records/mcts-engine-p2/review-p9-r2.md` ｜ R3 審查 `../mcts-dual-system-records/mcts-engine-p2/review-p9-r3.md` ｜ R4 審查 `../mcts-dual-system-records/mcts-engine-p2/review-p9-r4.md`

## 1. 已做的決定
- **統一以 `System1CallCounter` 包裝所有 `system1_client` 與 `system1_adapter` 路徑**：無論呼叫端傳入 `KevClientProtocol`、內建 `System1Adapter` 或自訂鴨子型別轉接器（含不接受 `timeout` 參數之簽名，透過 `_filter_supported_kwargs` 過濾），皆強制納入綁定 `RollbackSwitch` 之 `System1CallCounter`（`latch_rollback=True`、`drain_timeout=max(0.05, max_effect_seconds or 5.0)`），並以 `rollback_lock`／`rollback_latched` 保護主執行緒與背景旁路執行緒併發回滾狀態同步，確保中途切換 `KEVH_L1_ENABLED=0` 或非法環境變數值時於下一輪前 `<= 5` 秒鎖定 `l2_only` 且 `system1_calls_after_rollback == 0`。
- **Shadow Mode 零偏移原始 `run_deadline` 鐵律、無首筆免檢逐次派發硬守衛與非阻塞旁路觀測（R5 終極收斂，`decision_applied=False`）**：
  - 資料面：寫入 `TreeManager` 之 `Choice` Top-K、`prior_probability`、`Noul` 早停、價值打分與 `Backpropagation` 全部由綁定原始 `self._clock` 且 `adapter=None` 之 `l2_evaluator` 決定。
  - 全程截止時間與輪內逐次派發硬守衛面：搜尋迴圈步驟 3 直接檢查原始 `run_deadline - self._read_clock() <= 0.0`；於真實 `time.monotonic` 下透過單執行緒背景旁路池 `ThreadPoolExecutor(max_workers=1)` 非阻塞提交影子評估並在搜尋收斂後於剩餘 `run_deadline` 內等待回收，於決定性假時鐘／步進時鐘下維持搜尋迴圈內時鐘讀取序列與 `l2_only` 100% 逐次相同並於收斂後剩餘 `run_deadline` 內依序補跑；同時所有 Shadow 遠端呼叫（含首筆 `Choice`、後續 `Noul` 與 `Score`，無任何首筆免檢例外）皆必經 `_ShadowDeadlineClient.check_remaining()` 即時重讀原始 `run_deadline - self._read_clock()`，且 Shadow 旁路 `ParallelEvaluator` 之 `local_evaluator` 經 `_ShadowDeadlineLocalEvaluator` 把關，一旦到達或超過原始 `run_deadline` 立即鎖定截止、關閉該輪 `RoundGate`、直接退回純記憶體 `HeuristicRules` 並同步標記觀測 `timed_out=True`，確保預算耗盡後零新增遠端派發與零逾限 `local_evaluator` 執行（C7），且將非預期例外記錄至唯讀 `DecisionEngine.shadow_errors`。
- **待驗證假設 A3、A6 讀檔確認**：開工前已核對 `features/*.feature` 全部 5 份規格與 `docs/overlay-and-rollback.md`：確認 `goal_reached` 觸發該狀態節點終止、跳過 `Score`、以 `1.0` 執行 `Backpropagation` 並使引擎於下一輪收斂檢查以 `stop_reason="goal_reached"` 結束搜尋（A3）；確認 9 個 `@core:*` 標籤與檔案歸屬完全吻合並以單一 `# BDD-CORE-TAG: @core:<slug>` 標記於 `tests/test_bdd_scenarios.py`（A6）。

## 2. 已驗證／未驗證
- **已驗證（受測 R5 SHA：`67998b40db8ea30ed021369f94e92b5d90abe012`）**：
  - 祖先鏈與 trailer 核對：
    - `git merge-base --is-ancestor 85f272c4e7049a471029b6588e09d302ed1663d7 HEAD` → exit `0`
    - `git merge-base --is-ancestor 3438a655a51a88c144a2d72b3a6adb2fcc52981d HEAD` → exit `0`
    - `git merge-base --is-ancestor d683783ea1e49f8078a6320e89bfb9a840c9a816 HEAD` → exit `0`
    - `git merge-base --is-ancestor 18b2b5c389782a2c8d0ee0738dd1b26f30e0c094 HEAD` → exit `0`
    - `git merge-base --is-ancestor 686b08f5e8697570ed9a44848bb4e6d5f9472e61 HEAD` → exit `0`
    - `verify-trailers.sh --red-commit 85f272c4e7049a471029b6588e09d302ed1663d7 --phase mcts-engine-p2-p9` → `OK`
    - `verify-trailers.sh --red-commit HEAD --phase mcts-engine-p2-p9` → `OK`
  - Python 3.9.6：
    - `env -u AC_RUN_DIR PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /usr/bin/python3 -m unittest discover -s tests -p "test_engine_decision.py" -v` → 5/5 `OK`（完整保留既有全部斷言 `R4_assertions_removed_or_changed=0`，並新增 Sub-check 6d 首筆預檢後逾限零遲到呼叫對抗回歸斷言）
    - `env -u AC_RUN_DIR PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /usr/bin/python3 -m unittest discover -s tests -p "test_engine_e2e_http.py" -v` → 2/2 `OK`
    - `env -u AC_RUN_DIR PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /usr/bin/python3 -m unittest discover -s tests -p "test_bdd_scenarios.py" -v` → 9/9 `OK`
    - `env -u AC_RUN_DIR PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /usr/bin/python3 -m unittest discover -s tests -p "test_engine_pysyntax.py" -v` → 1/1 `OK`
    - `env -u AC_RUN_DIR PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /usr/bin/python3 -m unittest discover -s tests -v` → 205/205 `OK`
    - `env -u AC_RUN_DIR PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3 scripts/verify_arch.py --all --require-clean-git` → `PASS`
  - Python 3.15.2：
    - `env -u AC_RUN_DIR PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /opt/homebrew/bin/python3 -m unittest discover -s tests -p "test_engine_decision.py" -v` → 5/5 `OK`
    - `env -u AC_RUN_DIR PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /opt/homebrew/bin/python3 -m unittest discover -s tests -p "test_engine_e2e_http.py" -v` → 2/2 `OK`
    - `env -u AC_RUN_DIR PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /opt/homebrew/bin/python3 -m unittest discover -s tests -p "test_bdd_scenarios.py" -v` → 9/9 `OK`
    - `env -u AC_RUN_DIR PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /opt/homebrew/bin/python3 -m unittest discover -s tests -p "test_engine_pysyntax.py" -v` → 1/1 `OK`
    - `env -u AC_RUN_DIR PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /opt/homebrew/bin/python3 -m unittest discover -s tests -v` → 205/205 `OK`
    - `env -u AC_RUN_DIR PYTHONDONTWRITEBYTECODE=1 /opt/homebrew/bin/python3 scripts/verify_arch.py --all --require-clean-git` → `PASS`
- **未驗證**：
  - M9 第 5 輪獨立唯讀審查與整合分支 `feat/mcts-engine-p2` 4.5 squash 合併後之 4.6 完整 `ac_trace.py --run` 整合驗證（由整合者執行）。
  - M10 `scripts/run_dual_python.sh` 與 M11 `scripts/verify_bdd_trace.py` CLI 腳本（排定於後續 `p10`、`p11` 階段實作）。

## 3. 下一步
1. 整合者對 `feat/mcts-engine-p2-p9` 受審頂端 SHA `67998b40db8ea30ed021369f94e92b5d90abe012`（基準 `cb32ca39d1c875eabeef38ffaee77aed20dbeb34`）執行第 5 輪獨立唯讀審查。
2. 審查通過後由整合者 commit 紀錄分支，並於整合分支 `feat/mcts-engine-p2` 執行 4.5 squash 合併、4.6 整合驗證與打下一波 base tag 啟動 `M10`。

## 4. 環境設定（嚴禁寫入密碼或 Token）
- 所有 Python 測試與工具執行均須前置設定環境變數 `PYTHONDONTWRITEBYTECODE=1`（勿以 `-B` 代替）並帶 `PYTHONPATH=src`。
- 雙版本直譯器環境：Python 3.9.6 與 Python 3.15.2；測試僅連線本機迴圈位址 `127.0.0.1` 並以 `tempfile.TemporaryDirectory()` 建立工作樹外暫存目錄。
