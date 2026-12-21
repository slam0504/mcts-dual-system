本輪發現一項阻塞：等候逾時後仍可能啟動延遲派送，且計數器未反映該呼叫。既有六項專項測試及架構檢查均通過，但完成條件仍未達成。

基準 SHA：0074902212739b6e3bc0d8ef2f3803be9dc29731
受審 SHA：1e455ef295a64533cd6929b3438013deadb53ef3

**審查範圍與問題清單**

依草案第 4.4 節審查完整基準至受審版本差異；本輪為 R3，未套用 3C 限縮範圍。

1. **[阻塞] 等候在途派送逾時後，回退成功返回，尚未啟動的底層呼叫仍會執行。**

   [rollback.py:315](/Users/eason/playground/mcts-dual-system-p7/src/mcts_engine/rollback.py:315) 在逾時時直接離開等待；[rollback.py:335](/Users/eason/playground/mcts-dual-system-p7/src/mcts_engine/rollback.py:335) 隨後讓 `poll_rollback()` 返回 `True`。已取得許可的工作執行緒恢復後，仍會經 [rollback.py:421](/Users/eason/playground/mcts-dual-system-p7/src/mcts_engine/rollback.py:421) 呼叫 client，沒有取消該許可。

   實測使用符合 Protocol 的記憶體內 client，以 `sys.settrace` 暫停於 `_enter_dispatch` 的 `return` 事件，確認 client 尚未進入；設定環境變數為 `0`，等待回退方法返回後才恢復工作執行緒。雙版本結果一致：

   ```text
   poll_rollback     timeout=0.05  result=True  starts_after_return=1  reported_after=0
   mark_rolled_back  timeout=0.05  result=None  starts_after_return=1  reported_after=0
   poll_rollback     timeout=5.0   result=True  starts_after_return=1  reported_after=0
   ```

   預設五秒設定的實際等待時間：Python 3.9.6 為 5.009 秒；Python 3.15.2 為 5.010 秒。兩個記憶體內檢查指令均因「回退完成後新增呼叫應為 0」斷言失敗而 **exit 1**，所有工作執行緒均已結束。

   這違反 [規劃書:198](/Users/eason/playground/mcts-dual-system-p7/docs/plans/mcts-engine-p2.md:198) 與 [驗收規格:145](/Users/eason/playground/mcts-dual-system-p7/docs/acceptance/mcts-engine-p2.md:145)，屬第一層硬阻塞。現有逾時測試在 [test_system1_rollback.py:1021](/Users/eason/playground/mcts-dual-system-p7/tests/test_system1_rollback.py:1021) 已先確認 client 進入，因此未涵蓋此情境。須修正逾時後未派送許可的處理並補上回歸測試；[交接紀錄:7](/Users/eason/playground/mcts-dual-system-records/mcts-engine-p2/handoff-p7.md:7)「返回後底層新啟動呼叫數恆為 0」的主張也須同步更新。

無另外列出的 [建議] 項目。

**驗證結果**

下列 Python 指令均設定 `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src`；專項測試另移除 `AC_RUN_DIR`，避免寫入證據檔案。直譯器為 `/Library/Developer/CommandLineTools/usr/bin/python3`（3.9.6）及 `/opt/homebrew/bin/python3`（3.15.2）。

| 檢查 | 實測結果 |
|---|---|
| 雙版本 `-m unittest discover -s tests -p 'test_system1_rollback.py' -v` | 各 3/3，OK，exit 0 |
| 雙版本 `-m unittest discover -s tests -p 'test_system1_shadow.py' -v` | 各 3/3，OK，exit 0 |
| 雙版本 `scripts/verify_arch.py --all --require-clean-git` | 均 PASS，exit 0 |
| 雙版本記憶體內延遲派送檢查 | 均斷言失敗，exit 1；詳見阻塞項目 |
| `git diff --check 0074902 1e455ef` | 無輸出，exit 0 |
| `git diff --name-status 0074902 1e455ef` | 僅四個允許檔案，exit 0 |
| `git diff --numstat 9fae2f5 HEAD -- tests` | 685 增、0 刪，exit 0 |
| `git diff --numstat 31f2b9e HEAD -- tests` | 422 增、0 刪，exit 0 |
| 三個歷史 commit 各執行 `git merge-base --is-ancestor <commit> HEAD` | `9fae2f5`、`7607c9a`、`31f2b9e` 均 exit 0 |
| AST 核對測試清單 | 兩檔各三個測試，全部已登記，exit 0 |
| `git diff --quiet HEAD`、`git status --porcelain --untracked-files=all` | 均 exit 0，無輸出 |

範圍符合 [規劃書:372](/Users/eason/playground/mcts-dual-system-p7/docs/plans/mcts-engine-p2.md:372)。R2 的雙執行緒同時重入案例已通過，涵蓋手動回退及環境變數輪詢，證據見 [test_system1_rollback.py:834](/Users/eason/playground/mcts-dual-system-p7/tests/test_system1_rollback.py:834) 與 [test_system1_rollback.py:911](/Users/eason/playground/mcts-dual-system-p7/tests/test_system1_rollback.py:911)。

Shadow 四旗標、較嚴門檻、0.05 邊界及人工核准條件的專項測試均通過，相關斷言見 [test_system1_shadow.py:69](/Users/eason/playground/mcts-dual-system-p7/tests/test_system1_shadow.py:69)、[test_system1_shadow.py:120](/Users/eason/playground/mcts-dual-system-p7/tests/test_system1_shadow.py:120)、[test_system1_shadow.py:207](/Users/eason/playground/mcts-dual-system-p7/tests/test_system1_shadow.py:207)。

**未驗證項目與原因**

- 未執行完整 `python3 -m unittest discover -s tests -v`：包含暫存檔案建立、修改、刪除及測試用 Git 寫入，不符合嚴格唯讀限制，依據為 [tests/helpers.py:31](/Users/eason/playground/mcts-dual-system-p7/tests/helpers.py:31) 與 [test_integration.py:340](/Users/eason/playground/mcts-dual-system-p7/tests/test_integration.py:340)。交接所述雙版本 182/182 為執行者紀錄，本輪未獨立重跑。
- 未重跑 `ac_trace.py --red`／`--run`：會產生結果與報告檔案。已讀既有紅燈與 R3 部分驗收報告；後者明示不能用於完整合併驗收，見 [partial-run-p7-r3.md:3](/Users/eason/playground/mcts-dual-system-records/mcts-engine-p2/partial-run-p7-r3.md:3)。
- 未驗證 M9 完整決策引擎整合；交接亦列為後續項目，見 [handoff-p7.md:35](/Users/eason/playground/mcts-dual-system-records/mcts-engine-p2/handoff-p7.md:35)。
- 未連線查詢遠端，未獨立確認推送狀態。

**試跑觀察**

系統 Git 啟動器嘗試建立快取、zsh heredoc 嘗試建立暫存檔時，均遭唯讀環境拒絕。後續改用實體 Git 執行檔及 `python -c` 記憶體內檢查完成驗證。未修改任何檔案，未執行 Git 寫入操作。

審查結論：需修正