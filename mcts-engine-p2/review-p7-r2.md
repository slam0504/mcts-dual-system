本輪發現兩項阻塞：環境變數回退仍可能放行延遲派送；多個呼叫同時重入回退會死鎖。既有六項專項測試皆通過，但未涵蓋這兩種情境。

基準 SHA：0074902212739b6e3bc0d8ef2f3803be9dc29731
受審 SHA：31f2b9eb79965e95962d5f0cd1839f1e2ad0d077

**問題清單**

1. **[阻塞] 環境變數回退回報生效後，仍可能才啟動底層呼叫。**

   [rollback.py:328](/Users/eason/playground/mcts-dual-system-p7/src/mcts_engine/rollback.py:328) 登記派送後，於鎖外呼叫 client；[rollback.py:260](/Users/eason/playground/mcts-dual-system-p7/src/mcts_engine/rollback.py:260) 的 `poll_rollback()` 發現環境變數停用時，直接設定回退狀態並返回，沒有等待已取得許可的派送。

   以 `sys.settrace` 暫停於第 333 行，此時已釋放鎖、尚未進入 client；主執行緒設定 `KEVH_L1_ENABLED=0`，確認 `poll_rollback()` 返回 `True`，再恢復工作執行緒。雙版本記憶體內檢查均 **exit 1**：

   ```text
   environment calls started after rollback completion = 1 reported calls after rollback = 0
   AssertionError: environment rollback reports effective before pending dispatch enters client
   ```

   這違反 [規劃書:198](/Users/eason/playground/mcts-dual-system-p7/docs/plans/mcts-engine-p2.md:198) 與 [驗收規格:145](/Users/eason/playground/mcts-dual-system-p7/docs/acceptance/mcts-engine-p2.md:145)，屬第一層硬阻塞。須協調環境變數回退與在途派送，並補上此交錯順序的回歸測試。

2. **[阻塞] 兩個在途呼叫同時重入 `mark_rolled_back()` 會互相等待。**

   [rollback.py:279](/Users/eason/playground/mcts-dual-system-p7/src/mcts_engine/rollback.py:279) 僅扣除目前執行緒的 `own_depth`。兩個 client 呼叫同步進入回退時，各自都等待另一個派送結束；但派送只能在回退返回後，才進入 [rollback.py:348](/Users/eason/playground/mcts-dual-system-p7/src/mcts_engine/rollback.py:348) 的釋放程序。

   使用符合 Protocol 的記憶體內 client，以 `Barrier(2)` 同步兩個呼叫，再各自執行 `mark_rolled_back()`。雙版本檢查均 **exit 1**：

   ```text
   entered client = 2
   mark_rolled_back returned = 0
   threads still alive = 2
   active dispatches = 2
   AssertionError: concurrent reentrant rollback deadlocks: each reader waits for the other
   ```

   既有測試只涵蓋單一呼叫重入（[test_system1_rollback.py:571](/Users/eason/playground/mcts-dual-system-p7/tests/test_system1_rollback.py:571)）；交接紀錄「避免重入死鎖」的描述須隨修正更新（[handoff-p7.md:17](/Users/eason/playground/mcts-dual-system-records/mcts-engine-p2/handoff-p7.md:17)）。此為實測驗證失敗，依第一層硬阻塞判定需修正。

無另外列出的建議項目。

**驗證結果**

以下 Python 檢查均設定 `PYTHONDONTWRITEBYTECODE=1`、`PYTHONPATH=src`；專項測試另移除 `AC_RUN_DIR`，避免寫入證據檔案。

| 檢查 | 實測結果 |
|---|---|
| `/usr/bin/python3 -m unittest discover -s tests -p 'test_system1_rollback.py' -v` | 3/3，OK，exit 0 |
| `/usr/bin/python3 -m unittest discover -s tests -p 'test_system1_shadow.py' -v` | 3/3，OK，exit 0 |
| `/opt/homebrew/bin/python3` 執行上述兩組測試 | 各 3/3，OK，exit 0 |
| 兩個直譯器各執行 `scripts/verify_arch.py --all --require-clean-git` | 均 PASS，exit 0 |
| 手動回退的原始 R1 派送交錯情境 | 等待在途派送完成；完成後新增底層呼叫為 0，斷言通過 |
| 環境變數回退交錯檢查 | 雙版本均失敗，exit 1 |
| 雙執行緒重入回退檢查 | 雙版本均失敗，exit 1 |
| `git diff --check 0074902 31f2b9e` | 無輸出，exit 0 |
| `git diff --numstat 9fae2f5 31f2b9e -- tests` | 263 增、0 刪，僅 rollback 測試增加 |
| `git merge-base --is-ancestor 9fae2f5 31f2b9e` | exit 0 |
| AST 測試登記核對 | 兩檔各 3 個測試方法，皆列於測試清單，exit 0 |
| `git status --porcelain --untracked-files=all` | 無輸出，exit 0 |

範圍核對通過：`git diff --name-status 0074902 31f2b9e` 僅列四個允許檔案，符合 [規劃書:372](/Users/eason/playground/mcts-dual-system-p7/docs/plans/mcts-engine-p2.md:372)。

Shadow 四旗標、較嚴門檻、0.05 邊界與人工核准條件的專項測試皆通過；實作依據為 [shadow.py:50](/Users/eason/playground/mcts-dual-system-p7/src/mcts_engine/shadow.py:50)、[shadow.py:183](/Users/eason/playground/mcts-dual-system-p7/src/mcts_engine/shadow.py:183)、[shadow.py:239](/Users/eason/playground/mcts-dual-system-p7/src/mcts_engine/shadow.py:239)。四旗標亦與已讀取的 [kev-harness/gate.py:57](/Users/eason/playground/kev-harness/src/kevh/shadow/gate.py:57) 一致。

**未驗證項目與原因**

- 未執行完整 `python3 -m unittest discover -s tests -v`：包含建立、修改及刪除暫存檔案，以及測試用 Git 寫入，不符合嚴格唯讀限制。依據：[tests/helpers.py:31](/Users/eason/playground/mcts-dual-system-p7/tests/helpers.py:31)、[test_integration.py:340](/Users/eason/playground/mcts-dual-system-p7/tests/test_integration.py:340)。交接所述 182/182 為執行者紀錄。
- 未重跑 `ac_trace.py --red`／`--run`：會產生結果與報告檔案。已讀既有紅燈紀錄，六案均因 stub 失敗（[red-p7.md:28](/Users/eason/playground/mcts-dual-system-records/mcts-engine-p2/red-p7.md:28)）；R2 部分驗收明示不能用於完整合併驗收（[partial-run-p7-r2.md:3](/Users/eason/playground/mcts-dual-system-records/mcts-engine-p2/partial-run-p7-r2.md:3)）。
- 未驗證 M9 完整搜尋流程與五秒內回退整合；本輪僅驗證 M7 元件。
- 未查詢遠端，未獨立確認推送狀態。

**試跑觀察**

系統 Git／Python 啟動器曾嘗試建立 `/tmp/xcrun_db-*` 快取，被唯讀環境拒絕；相關測試仍完成。後續 Git 檢查使用 CommandLineTools 的實體執行檔。全程未修改檔案，未執行 Git 寫入。

審查結論：需修正