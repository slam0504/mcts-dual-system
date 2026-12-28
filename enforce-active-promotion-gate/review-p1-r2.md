基準 SHA：3814fc709ca33b5eba10987230e9173dbfb76539
受審 SHA：98bb0a1184a4dc5f758244f2b839e12cddb41c56

本輪仍有 1 項阻塞：R2 已處理原先的數值轉換例外，但錯誤訊息本身仍可能拋出不符合契約的例外。

**問題清單**

- [阻塞] 超大整數 ECE 仍未統一拋出 `ContractViolation`。`src/mcts_engine/shadow.py:232` 的 `float(ece)` 失敗後，例外處理中的 `src/mcts_engine/shadow.py:235` 使用 `{ece!r}`；當 `ece = 10**5000`，整數轉字串超過目前 Python 的 4300 位限制，再次拋出 `ValueError`。此例外經 `src/mcts_engine/shadow.py:284`、`src/mcts_engine/engine.py:482` 傳至 SDK 呼叫端。

  規劃書 `/Users/eason/playground/mcts-dual-system-records/enforce-active-promotion-gate/plan.md:17–21` 要求不合格報告拋出 `ContractViolation`。本輪記憶體內檢查 `can_promote()`、`assert_active_promotion()`、`DecisionEngine()`，三者均得到 `ValueError`，檢查命令 exit `1`。這仍會拒絕啟動，但依第一層「規格或完成條件未達」須修正。應避免錯誤訊息格式化再次失敗，並補上回歸測試。

  最小重現命令：

  ```sh
  PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /opt/homebrew/bin/python3 -B -c 'from mcts_engine.shadow import ShadowGate; ShadowGate("active", ece_max=0.04).assert_active_promotion({"sample_count": 1, "human_approved": True, "ece": 10**5000})'
  ```

  實測 exit `1`，最後輸出：

  ```text
  ValueError: Exceeds the limit (4300 digits) for integer string conversion
  ```

**驗證結果**

- 新增測試的唯讀子集：
  `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src:tests /opt/homebrew/bin/python3 -B -m unittest test_p3_promotion_gate.ShadowGatePromotionTests test_p3_promotion_gate.DecisionEnginePromotionGateTests -v`
  → exit `0`，**7 tests OK**，包含原 R1 數值反例的回歸測試。
- 架構檢查：
  `PATH=/Library/Developer/CommandLineTools/usr/bin:/opt/homebrew/bin:/usr/bin:/bin PYTHONDONTWRITEBYTECODE=1 /opt/homebrew/bin/python3 -B scripts/verify_arch.py --all`
  → exit `0`，`PASS`。
- 指定版本間 `git diff --check` → exit `0`；`git diff --name-status` 僅列出規劃允許的三個來源檔修改及一個測試檔新增，既有測試未修改，符合 `plan.md:7–12`。
- SDK 條件式啟用符合 `plan.md:20–21`，實作見 `src/mcts_engine/engine.py:473–482`。CLI 報告讀取及 active 強制啟用見 `src/mcts_engine/__main__.py:574–595`、`:708–716`。
- 兩筆階段 commit 的 trailer 檢查 → exit `0`，均含正確且唯一的 `Refs`、`Phase`。
- HEAD 與本機遠端追蹤分支均符合受審版本；審查後 `git --no-optional-locks diff --quiet HEAD` 及 `status --porcelain --untracked-files=all` 均 exit `0`、無輸出。

**未驗證項目與原因**

- 未執行完整新增測試及 `python3 -m unittest discover -s tests -v`：CLI 案例會建立、寫入及刪除暫存檔，見 `tests/test_p3_promotion_gate.py:403–412`、`:442–478`，不符合本輪嚴格唯讀限制。
- 交接紀錄 `handoff-p1.md:31–34` 所列 **8 tests OK、319 tests OK、遠端推送結果**屬執行者回報；本輪未獨立重跑完整測試、未取得原始輸出，也未連線核對遠端伺服器。
- 未重現交接紀錄 `handoff-p1.md:20` 的歷史失敗結果。

**試跑觀察**

系統 `git` 包裝程式曾嘗試建立 `/tmp/xcrun_db-*`，遭唯讀環境拒絕；後續改用 Command Line Tools 的 Git 執行檔完成檢查，未放寬權限。

審查結論：需修正