本輪未發現阻塞問題，有一項註解準確性建議；本次可執行的唯讀檢查均通過。

基準 SHA：a1771213c5cb165c9c5cf55129edb886bb42ea4e
受審 SHA：189683698173fefba0dfd56f494fb7d3984349b4

依草案第 4.4 節審查完整指定差異、M7 完成條件及交接紀錄，未套用 3C 限縮範圍。

**問題清單**

1. **[建議] 縮小「零追蹤／剖析事件」註解的適用範圍。**  
   [rollback.py:554](/Users/eason/playground/mcts-dual-system-p7/src/mcts_engine/rollback.py:554) 宣稱 `_enter_dispatch` 返回至 client 進入之間沒有追蹤／剖析事件，但 `_GcPreFlush` 正是允許在許可消耗前觸發 GC 回呼。

   本輪獨立探針在兩個 Python 版本、標準與具名 `timeout` 呼叫皆觀察到此期間的 GC 剖析事件；事件發生時許可剩餘長度全部為 `1`，探針均 exit `0`。建議改寫為「許可消耗前可能觸發 GC 回呼；快速路徑避免消耗許可後的額外容器配置」，並沿用 C9 的排除範圍。這是註解問題，未符合第二層重大三條件。

**實作與完成條件核對**

- **修改範圍符合白名單。** `git diff --name-status` 僅列出兩個模組與兩個測試檔，exit `0`；符合 [規劃書:373](/Users/eason/playground/mcts-dual-system-p7/docs/plans/mcts-engine-p2.md:373)。
- **環境變數解析、有效模式與非法值處理符合 C9。** 實作見 [rollback.py:175](/Users/eason/playground/mcts-dual-system-p7/src/mcts_engine/rollback.py:175)，對應測試見 [test_system1_rollback.py:112](/Users/eason/playground/mcts-dual-system-p7/tests/test_system1_rollback.py:112)，雙版本通過。
- **R6 問題已依本輪基準重新查證。** 許可消耗前先執行 GC 預處理，標準及具名 `timeout` 使用直接呼叫；逾時撤銷仍排空未消耗許可。見 [rollback.py:360](/Users/eason/playground/mcts-dual-system-p7/src/mcts_engine/rollback.py:360)、[rollback.py:558](/Users/eason/playground/mcts-dual-system-p7/src/mcts_engine/rollback.py:558)。GC 回歸測試雙版本通過，見 [test_system1_rollback.py:1983](/Users/eason/playground/mcts-dual-system-p7/tests/test_system1_rollback.py:1983)。判定採用 [C9:199](/Users/eason/playground/mcts-dual-system-p7/docs/plans/mcts-engine-p2.md:199) 的現行保證範圍，未直接沿用舊評語。
- **Shadow 四旗標、ECE 夾限與人工核准條件符合規格。** 見 [shadow.py:44](/Users/eason/playground/mcts-dual-system-p7/src/mcts_engine/shadow.py:44)、[shadow.py:102](/Users/eason/playground/mcts-dual-system-p7/src/mcts_engine/shadow.py:102)、[shadow.py:181](/Users/eason/playground/mcts-dual-system-p7/src/mcts_engine/shadow.py:181)、[shadow.py:222](/Users/eason/playground/mcts-dual-system-p7/src/mcts_engine/shadow.py:222)；雙版本對應測試通過。
- **測試未刪改既有斷言。** 相對紅燈版本為 `1869` 增、`0` 刪；相對 R6 為 `271` 增、`0` 刪，兩次 `git diff --numstat … -- tests` 均 exit `0`。AST 核對恰有六個已登記案例，exit `0`。測試實際執行計數器、執行緒及 GC／追蹤交錯，並核對底層 client 呼叫數，見 [test_system1_rollback.py:2195](/Users/eason/playground/mcts-dual-system-p7/tests/test_system1_rollback.py:2195)。

**驗證結果**

Python 均設定 `PYTHONDONTWRITEBYTECODE=1`、`PYTHONPATH=src`，並移除 `AC_RUN_DIR`，避免寫入測試證據。使用 Python `3.9.6` 與 `3.15.2`。

| 實際執行項目 | 結果 |
|---|---|
| 雙版本 `-m unittest discover -s tests -p test_system1_rollback.py -v` | 各 3/3，OK，exit `0`；約 26.99 秒 |
| 雙版本 `-m unittest discover -s tests -p test_system1_shadow.py -v` | 各 3/3，OK，exit `0` |
| 雙版本 `-m unittest discover -s tests -p test_engine_pysyntax.py -v` | 各 1/1，OK，exit `0` |
| 雙版本 `scripts/verify_arch.py --all --require-clean-git` | 均 PASS，exit `0` |
| 獨立 GC 剖析探針：標準與具名 `timeout` 呼叫 | 雙版本均只觀察到尚未消耗的許可，exit `0` |
| `git diff --check` 指定範圍 | 無輸出，exit `0` |
| 交接所列九個歷史節點的祖先核對 | 九次 `git merge-base --is-ancestor … HEAD` 均 exit `0` |
| HEAD、追蹤檔差異及含未追蹤檔的工作樹狀態 | HEAD 符合受審版本；工作樹乾淨，exit `0` |

已讀既有紅燈紀錄：六案例均因 M7 stub 出現 `NotImplementedError`，見 [red-p7.md:28](/Users/eason/playground/mcts-dual-system-records/mcts-engine-p2/red-p7.md:28)。既有 R7 部分驗收記錄六案例通過，但明確不能代替合併驗收，見 [partial-run-p7-r7.md:3](/Users/eason/playground/mcts-dual-system-records/mcts-engine-p2/partial-run-p7-r7.md:3)。

**未驗證項目與原因**

- 未執行完整 `python3 -m unittest discover -s tests -v`：會建立測試目錄並執行 Git 寫入，違反嚴格唯讀限制。見 [helpers.py:31](/Users/eason/playground/mcts-dual-system-p7/tests/helpers.py:31)、[helpers.py:142](/Users/eason/playground/mcts-dual-system-p7/tests/helpers.py:142)。完整回歸仍須由整合者完成。
- 未重跑 `ac_trace.py --red`／`--run` 或 `pre-audit.sh`：這些流程會產生報告或證據檔；本輪僅讀既有紀錄。
- 未驗證 M9 引擎整合與遠端推送狀態；前者已列為後續工作，見 [handoff-p7.md:41](/Users/eason/playground/mcts-dual-system-records/mcts-engine-p2/handoff-p7.md:41)。
- 本輪結果不取代草案 4.6／4.7 的完整整合驗收。

**試跑觀察**

初次使用系統 Git／Python 啟動器時，工具嘗試建立 `/tmp/xcrun_db-*` 快取而遭唯讀環境拒絕；後續改用 CommandLineTools 實體執行檔完成檢查。未修改檔案，未執行 Git 寫入操作。

審查結論：通過