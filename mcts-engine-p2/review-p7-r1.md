本輪發現 1 項阻塞：並行呼叫可能在回退完成後才進入底層 client，且計數器仍回報回退後呼叫數為 0。

基準 SHA：0074902212739b6e3bc0d8ef2f3803be9dc29731
受審 SHA：7607c9abd40827bb432dc5a970bfcde31db10d4c

**問題清單**

1. **[阻塞] 回退狀態檢查與底層呼叫之間存在競爭，違反零呼叫完成條件。**  
   [rollback.py:273](/Users/eason/playground/mcts-dual-system-p7/src/mcts_engine/rollback.py:273) 在鎖內檢查狀態並增加回退前計數，但於 [rollback.py:293](/Users/eason/playground/mcts-dual-system-p7/src/mcts_engine/rollback.py:293) 釋放鎖後才準備呼叫 client。另一執行緒可以在此期間完成 `mark_rolled_back()`，原呼叫卻仍繼續進入 client。`_system1_calls_after_rollback` 只初始化為 0，未記錄這次實際呼叫（[rollback.py:198](/Users/eason/playground/mcts-dual-system-p7/src/mcts_engine/rollback.py:198)）。

   已用 `sys.settrace` 控制執行緒排程重現，未修改檔案或替換受審函式：
   - 在 `system_one()` 第 293 行、底層 client 尚未被呼叫時暫停。
   - 主執行緒完成 `mark_rolled_back()`，再恢復原執行緒。
   - 底層 client 記錄進入時的回退狀態。

   `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /opt/homebrew/bin/python3 -c '<記憶體內排程檢查>'` **exit 1**，輸出：
   ```text
   mark_rolled_back returned; underlying calls = 0
   underlying calls observing rollback = 1
   reported system1_calls_after_rollback = 0
   AssertionError: underlying client invoked after mark_rolled_back returned
   ```

   這違反 [規劃書:198](/Users/eason/playground/mcts-dual-system-p7/docs/plans/mcts-engine-p2.md:198) 與 [驗收規格:145](/Users/eason/playground/mcts-dual-system-p7/docs/acceptance/mcts-engine-p2.md:145)，屬第一層硬阻塞。現有並行測試在回退完成後才啟動所有工作執行緒，未涵蓋上述交錯順序（[test_system1_rollback.py:319](/Users/eason/playground/mcts-dual-system-p7/tests/test_system1_rollback.py:319)）。修正須協調回退與實際派送，並增加此交錯順序的回歸測試；交接紀錄第 7 行的「回滾後絕不呼叫底層」亦須依修正後證據更新。

無另外列出的建議項目。

**驗證結果**

以下 Python 指令均設定 `PYTHONDONTWRITEBYTECODE=1`、`PYTHONPATH=src`；專項測試另移除 `AC_RUN_DIR`，避免證據記錄寫檔。

| 檢查 | 實測結果 |
|---|---|
| `/usr/bin/python3 -m unittest discover -s tests -p 'test_system1_rollback.py' -v` | 3/3，OK |
| `/usr/bin/python3 -m unittest discover -s tests -p 'test_system1_shadow.py' -v` | 3/3，OK |
| `/opt/homebrew/bin/python3` 執行上述兩組測試 | 各 3/3，OK |
| 兩個直譯器各執行 `scripts/verify_arch.py --all --require-clean-git` | 均 `PASS`，exit 0 |
| `git diff --check 0074902 HEAD` | 無輸出，exit 0 |
| `git diff --exit-code 9fae2f5 HEAD -- tests` | 無輸出，exit 0；紅燈提交後未修改測試 |
| `git status --porcelain --untracked-files=all` | 無輸出，exit 0 |
| 記憶體內並行交錯檢查 | **失敗，exit 1**，詳見阻塞項目 |

範圍核對：`git diff --name-status 0074902 7607c9a` 僅列四個允許新增檔案，符合[規劃書:372](/Users/eason/playground/mcts-dual-system-p7/docs/plans/mcts-engine-p2.md:372)。AST 檢查確認兩個新增測試檔各有 3 個測試方法，名稱皆列於[測試清單:38](/Users/eason/playground/mcts-dual-system-p7/docs/acceptance/mcts-engine-p2.tests.md:38)，檢查程式 exit 0。

Shadow 四旗標、ECE 門檻與人工核准條件的既有測試均通過；實作依據為 [shadow.py:181](/Users/eason/playground/mcts-dual-system-p7/src/mcts_engine/shadow.py:181)、[shadow.py:44](/Users/eason/playground/mcts-dual-system-p7/src/mcts_engine/shadow.py:44)、[shadow.py:222](/Users/eason/playground/mcts-dual-system-p7/src/mcts_engine/shadow.py:222)。

**未驗證項目與原因**

- **完整 182 支測試未重跑**：`python3 -m unittest discover -s tests -v` 包含建立、修改及刪除暫存檔案的測試，也包含測試用 Git 寫入，不符合本輪嚴格唯讀限制。依據：[tests/helpers.py:31](/Users/eason/playground/mcts-dual-system-p7/tests/helpers.py:31)、[test_integration.py:340](/Users/eason/playground/mcts-dual-system-p7/tests/test_integration.py:340)。交接所述 182/182 是執行者紀錄，並非本輪獨立實測結果。
- **未重新執行 `ac_trace.py --red`／`--run`**：會產生測試結果與報告檔案；本輪僅讀取既有紀錄。`red-p7.md:28–33` 記錄六案因 stub 失敗；`partial-run-p7-r1.md:3` 明示部分驗收不可用於 4.6／4.7 合併驗收。
- **M9 決策引擎整合與搜尋中途五秒內回退未驗證**：交接紀錄 `handoff-p7.md:34–35` 已列為後續整合項目；本輪專項通過不能代表完整搜尋流程通過。
- 未查詢遠端，故未獨立確認交接所述推送狀態。

**試跑觀察**

macOS 的 Git／系統 Python 啟動器曾嘗試建立 `/tmp/xcrun_db-*` 快取而被唯讀環境拒絕；後續測試與檢查仍正常完成。首次 heredoc 排程檢查因 shell 需要暫存檔而未啟動（exit 1），已改用不需檔案的 `python3 -c` 完成檢查。全程未修改檔案或執行 Git 寫入。

審查結論：需修正