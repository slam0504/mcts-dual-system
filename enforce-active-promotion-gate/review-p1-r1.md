基準 SHA：3814fc709ca33b5eba10987230e9173dbfb76539
受審 SHA：8e51df1efdc5772965f102cdedcf5a4fa3884732

本輪發現 1 項阻塞：不合格報告在特定數值輸入下，拋出的錯誤型別不符合規劃契約。

**問題清單**

- [阻塞] `assert_active_promotion()` 未將超大整數 ECE 的轉換錯誤統一為 `ContractViolation`。輸入 `{"sample_count": 1, "human_approved": True, "ece": 10**400}`，會經由 `src/mcts_engine/shadow.py:279` 呼叫 `can_promote()`，在 `src/mcts_engine/shadow.py:231` 的 `float(ece)` 拋出 `OverflowError`；該錯誤也會透過 `src/mcts_engine/engine.py:482` 傳給 SDK 呼叫端。
  
  規劃書 `/Users/eason/playground/mcts-dual-system-records/enforce-active-promotion-gate/plan.md:17–21` 明定，不合格報告須拋出 `ContractViolation`。本輪對 `ShadowGate` 與 `DecisionEngine` 分別執行記憶體內反例檢查，均 exit `1`，輸出分別為：
  
  ```text
  FAIL: expected ContractViolation, received OverflowError: int too large to convert to float
  FAIL: SDK expected ContractViolation, received OverflowError: int too large to convert to float
  ```
  
  這個案例仍會拒絕啟動，沒有錯誤放行；但依第一層「規格或完成條件未達」規則，須修正。建議在新增閘門中統一處理數值轉換例外，並補上直接呼叫及 SDK 路徑的回歸測試。

**驗證結果**

- `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src:tests python3 -B -m unittest test_p3_promotion_gate.ShadowGatePromotionTests test_p3_promotion_gate.DecisionEnginePromotionGateTests -v`：exit `0`，5 tests OK。
- `PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/verify_arch.py --all`：exit `0`，`PASS`。
- `git diff --check <基準> <受審>`：exit `0`，無輸出。
- 變更範圍符合四檔允許清單，既有測試未遭修改；`git diff --name-status` 顯示三個來源檔修改、一個測試檔新增，與規劃書 `plan.md:7–12` 相符。
- SDK 條件式啟用符合 `plan.md:20–21`，實作位於 `src/mcts_engine/engine.py:473–482`；沒有把規劃允許的預設行為判為繞過閘門。
- CLI 靜態核對：報告讀取位於 `src/mcts_engine/__main__.py:574–596`，active 模式強制啟用位於 `src/mcts_engine/__main__.py:708–716`。UTF-8、非 symlink、重複 JSON 鍵檢查沿用 `src/mcts_engine/calibration.py:99–179`。
- 交接版本與本機 HEAD、遠端追蹤分支一致；commit 含正確的 `Refs`、`Phase` trailer。審查前後 `git --no-optional-locks status --porcelain` 均無輸出，`git diff --quiet HEAD` exit `0`。

**未驗證項目與原因**

- 未執行完整新增測試指令及 `python3 -m unittest discover -s tests -v`：CLI 測試會建立、寫入及刪除暫存檔（`tests/test_p3_promotion_gate.py:366–442`），不符合本輪嚴格唯讀限制。
- 交接紀錄 `handoff-p1.md:20–23` 所列的原始失敗結果、6 tests OK、317 tests OK，屬執行者回報；本輪未獨立重跑完整測試，也未取得原始輸出核對失敗原因。
- 未連線核對遠端伺服器最新狀態；僅確認本機遠端追蹤分支。

**試跑觀察**

系統 `git` 包裝程式及 shell heredoc 曾嘗試建立系統暫存檔，均遭唯讀環境拒絕；後續改用 Command Line Tools 的 Git 執行檔與 `python3 -B -c` 完成檢查，未要求放寬權限。

審查結論：需修正