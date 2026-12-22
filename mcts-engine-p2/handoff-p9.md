# 交接紀錄：mcts-engine-p2-p9

- **一句話結論**：已完成 M9（`DecisionEngine 與端到端 BDD`）第 2 輪（R2）修正（`d683783ea1e49f8078a6320e89bfb9a840c9a816`），修復 R1 審查唯一阻塞項（隔離 `mode="shadow"` 旁路觀測耗時與正式搜尋延遲預算）並補齊雙時鐘與異常隔離回歸反例測試，通過雙版本 Python 測試與架構檢查並已推送至 `origin/feat/mcts-engine-p2-p9`。
- **關鍵事實（最多 5 行）**：
  1. **嚴格檔案邊界與測試清單一對一吻合**：`git diff --name-status cb32ca39d1c875eabeef38ffaee77aed20dbeb34 d683783ea1e49f8078a6320e89bfb9a840c9a816` 僅含允許新增之 5 個檔案（`src/mcts_engine/generators.py`、`src/mcts_engine/engine.py`、`tests/test_engine_decision.py`、`tests/test_bdd_scenarios.py`、`tests/test_engine_e2e_http.py`），R2 僅修改 `engine.py` 與 `test_engine_decision.py`（未新增 `def test_*` 方法名稱，維持 16 支測試與 `docs/acceptance/mcts-engine-p2.tests.md` 100% 一致）。
  2. **Beat 1 紅燈證據與完整祖先鏈保留**：紅燈 commit `85f272c4e7049a471029b6588e09d302ed1663d7` 與 R1 commit `3438a655a51a88c144a2d72b3a6adb2fcc52981d` 均保持為 R2 `HEAD`（`d683783ea1e49f8078a6320e89bfb9a840c9a816`）之祖先，且通過 `verify-trailers.sh --red-commit` 核對。
  3. **R2 影子旁路時鐘、總耗時上限與例外隔離修復（`MCTS_S09_4`）**：於 `DecisionEngine.run()` 以 `threading.Lock` 隔離正式搜尋時鐘 `_authoritative_clock`（扣除 `shadow_clock_offset`）與影子專用時鐘 `_shadow_clock`（區塊結束後遲到背景執行緒僅讀快取而不觸碰底層時鐘），限制整趟影子累積上限 `shadow_max_total_s = full_run_max_seconds` 並加 `try ... except Exception:` 防護，確保無論真實 `time.monotonic`、狀態推進假時鐘或呼叫步進時鐘，慢速／逾時／異常影子服務皆零耗用正式搜尋預算，`mode="active"` 則維持受正式 `run_deadline` 約束。
  4. **新增反例回歸與雙版本直譯器驗證全數通過**：於 `MCTS_S09_4` 補齊決定性假時鐘／步進時鐘（影子推進 `+1.01s` > 總預算 `1.0s` 仍跑滿 `3` 輪）、非預期影子 `RuntimeError` 隔離，以及真實 `time.monotonic`（每輪 `PolicyGenerator` `12ms`＋影子阻塞 `500ms` 仍跑滿 `15` 輪且搜尋樹快照與 `l2_only` 100% 相等）；Python 3.9.6 與 Python 3.15.2 執行 M9 全數測試套件、`test_engine_pysyntax.py` 與 `scripts/verify_arch.py --all --require-clean-git` 皆為 `OK`／`PASS`。
  5. **下一步動作**：由整合者對 R2 受審頂端 SHA `d683783ea1e49f8078a6320e89bfb9a840c9a816` 啟動第 2 輪獨立唯讀審查（`review-p9-r2.md`），通過後提交紀錄分支並於整合分支 `feat/mcts-engine-p2` 執行 4.5 squash 合併與 4.6 整合驗證。

- **目前狀態**：待第 2 輪審查（分支：`feat/mcts-engine-p2-p9`，最新 SHA：`d683783ea1e49f8078a6320e89bfb9a840c9a816`）
- **基準起點**：`mcts-engine-p2-base-v5`（`cb32ca39d1c875eabeef38ffaee77aed20dbeb34`）
- **相關連結**：規劃書 `mcts-engine-p2-plan-v1`（`docs/plans/mcts-engine-p2.md`） ｜ 票單 `mcts-engine-p2-plan-v1` ｜ 紅燈證據 `../mcts-dual-system-records/mcts-engine-p2/red-p9.md` ｜ R1 審查 `../mcts-dual-system-records/mcts-engine-p2/review-p9-r1.md`

## 1. 已做的決定
- **統一以 `System1CallCounter` 包裝所有 `system1_client` 與 `system1_adapter` 路徑**：無論呼叫端傳入 `KevClientProtocol`、內建 `System1Adapter` 或自訂鴨子型別轉接器（含不接受 `timeout` 參數之簽名，透過 `_filter_supported_kwargs` 過濾），皆強制納入綁定 `RollbackSwitch` 之 `System1CallCounter`（`latch_rollback=True`、`drain_timeout=max(0.05, max_effect_seconds or 5.0)`），確保中途切換 `KEVH_L1_ENABLED=0` 或非法環境變數值時於下一輪前 `<= 5` 秒鎖定 `l2_only` 且 `system1_calls_after_rollback == 0`。
- **Shadow Mode 搜尋決策與時鐘預算雙重完全隔離（R2 強化，`decision_applied=False`）**：
  - 資料面：寫入 `TreeManager` 之 `Choice` Top-K、`prior_probability`、`Noul` 早停、價值打分與 `Backpropagation` 全部由 `adapter=None` 之 `l2_evaluator` 決定。
  - 時間與例外隔離面（修正 `../mcts-dual-system-records/mcts-engine-p2/review-p9-r1.md` 阻塞項）：正式搜尋預算（`authoritative_run_deadline`、每輪步驟 3 截止檢查與 `l2_evaluator`）統一使用扣除 `shadow_clock_offset` 之 `_authoritative_clock`；`mode="shadow"` 遠端評估器改綁定受 `shadow_active` 閘門保護之 `_shadow_clock`、獨立總耗時上限 `shadow_max_total_s = full_run_max_seconds` 與 `try ... except Exception:`／`finally:` 扣除機制，使慢速、逾時阻塞或拋錯的影子服務絕不消耗正式 L2 搜尋預算，令 `export_search_tree()` 匯出快照、迭代輪數與最終路徑在任意延遲條件下皆與 `l2_only` 100% 一致。
- **待驗證假設 A3、A6 讀檔確認**：開工前已核對 `features/*.feature` 全部 5 份規格與 `docs/overlay-and-rollback.md`：確認 `goal_reached` 觸發該狀態節點終止、跳過 `Score`、以 `1.0` 執行 `Backpropagation` 並使引擎於下一輪收斂檢查以 `stop_reason="goal_reached"` 結束搜尋（A3）；確認 9 個 `@core:*` 標籤與檔案歸屬完全吻合並以單一 `# BDD-CORE-TAG: @core:<slug>` 標記於 `tests/test_bdd_scenarios.py`（A6）。

## 2. 已驗證／未驗證
- **已驗證（受測 R2 SHA：`d683783ea1e49f8078a6320e89bfb9a840c9a816`）**：
  - 祖先鏈與 trailer 核對：
    - `git merge-base --is-ancestor 85f272c4e7049a471029b6588e09d302ed1663d7 HEAD` → exit `0`
    - `git merge-base --is-ancestor 3438a655a51a88c144a2d72b3a6adb2fcc52981d HEAD` → exit `0`
    - `verify-trailers.sh --red-commit HEAD --phase mcts-engine-p2-p9` → `OK`
  - Python 3.9.6：
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_engine_decision.py" -v` → 5/5 `OK`（含假時鐘／步進時鐘 `+1.01s`、非預期異常與真實 `time.monotonic` `15` 輪慢速阻塞影子服務反例）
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
  - M9 第 2 輪獨立唯讀審查（`review-p9-r2.md`）與整合分支 `feat/mcts-engine-p2` 4.5 squash 合併後之 4.6 完整 `ac_trace.py --run` 整合驗證（由整合者執行）。
  - M10 `scripts/run_dual_python.sh` 與 M11 `scripts/verify_bdd_trace.py` CLI 腳本（排定於後續 `p10`、`p11` 階段實作）。

## 3. 下一步
1. 整合者對 `feat/mcts-engine-p2-p9` 受審頂端 SHA `d683783ea1e49f8078a6320e89bfb9a840c9a816`（基準 `cb32ca39d1c875eabeef38ffaee77aed20dbeb34`）執行第 2 輪獨立唯讀審查並產出 `../mcts-dual-system-records/mcts-engine-p2/review-p9-r2.md`。
2. 審查通過後由整合者 commit 紀錄分支，並於整合分支 `feat/mcts-engine-p2` 執行 4.5 squash 合併、4.6 整合驗證與打下一波 base tag 啟動 `M10`。

## 4. 環境設定（嚴禁寫入密碼或 Token）
- 所有 Python 測試與工具執行均須前置設定環境變數 `PYTHONDONTWRITEBYTECODE=1`（勿以 `-B` 代替）並帶 `PYTHONPATH=src`。
- 雙版本直譯器環境：Python 3.9.6 與 Python 3.15.2；測試僅連線本機迴圈位址 `127.0.0.1` 並以 `tempfile.TemporaryDirectory()` 建立工作樹外暫存目錄。
