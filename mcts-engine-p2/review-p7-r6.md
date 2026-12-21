本輪有一項阻塞：R6 仍可在回退方法返回後啟動底層 client，違反 C9 的併發保證。

基準 SHA：1f9dea2224a3a53217144af10aa8937f0e8ca452
受審 SHA：49634018108fb7d7b206e361938688014cb6f75c

依草案第 4.4 節審查完整指定差異、M7 完成條件與交接紀錄；本輪未套用 3C 範圍限制。

**問題清單**

1. **[阻塞] 許可消耗後，垃圾回收回呼仍可讓尚未進入 client 的派送跨過回退返回時間。**

   [rollback.py:540](/Users/eason/playground/mcts-dual-system-p7/src/mcts_engine/rollback.py:540) 先消耗 `tuple_iterator` 許可，再呼叫 client。獨立探針確認：在 client 的 `call` 剖析事件尚未發生前，垃圾回收回呼仍可能產生標準 `sys.setprofile` 的 `call` 事件。

   此時許可已耗盡；[rollback.py:364](/Users/eason/playground/mcts-dual-system-p7/src/mcts_engine/rollback.py:364) 的 `next(permit_iter, False)` 得到 `False`，因此逾時撤銷不會阻止後續呼叫。

   探針使用符合 Protocol 的記憶體內 client，沒有額外關鍵字，也未替換受測實作。重現方式為：

   - 登記空的 `gc.callbacks` 回呼。
   - 在 `_enter_dispatch` 的 `return` 剖析事件設定 `gc.set_threshold(1, 1, 1)`，促使後續配置記憶體時執行垃圾回收。
   - 在回呼的標準 `call` 剖析事件暫停工作執行緒；確認許可剩餘長度為 0，client 尚未進入。
   - 等回退方法返回後才釋放工作執行緒。全程未啟用 opcode 追蹤。

   | Python | 回退方法 | drain_timeout | 實測等待秒數 | 返回後新增 client 呼叫 | 計數器回報 |
   |---|---|---:|---:|---:|---:|
   | 3.9.6 | `poll_rollback()` | 0.05 | 0.055 | 1 | 0 |
   | 3.9.6 | `mark_rolled_back()` | 0.05 | 0.053 | 1 | 0 |
   | 3.9.6 | `poll_rollback()` | 5.0 | 5.005 | 1 | 0 |
   | 3.15.2 | `poll_rollback()` | 0.05 | 0.053 | 1 | 0 |
   | 3.15.2 | `mark_rolled_back()` | 0.05 | 0.051 | 1 | 0 |
   | 3.15.2 | `poll_rollback()` | 5.0 | 5.005 | 1 | 0 |

   兩個版本以 `env -u AC_RUN_DIR PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src <python> -c '<GC 併發探針>'` 執行，均輸出 `failures = [1, 1, 1]`，最後因零呼叫斷言失敗而 **exit 1**。工作執行緒全部結束，沒有其他例外。

   這違反 [規劃書:199](/Users/eason/playground/mcts-dual-system-p7/docs/plans/mcts-engine-p2.md:199) 明訂的標準剖析交錯與未啟動許可撤銷要求，屬第一層硬阻塞。須修正此派送邊界、補上垃圾回收壓力下的回歸測試，並更正 [交接紀錄:7](/Users/eason/playground/mcts-dual-system-records/mcts-engine-p2/handoff-p7.md:7) 與第 19–20 行的全面保證。

無其他建議項目。

**驗證結果**

Python 指令均設定 `PYTHONDONTWRITEBYTECODE=1`、`PYTHONPATH=src`，並移除 `AC_RUN_DIR`，避免測試寫入證據檔案。

| 執行項目 | 實測結果 |
|---|---|
| 雙版本 `-m unittest discover -s tests -p 'test_system1_*.py' -v` | 各執行 24 項：20 項通過、4 項環境錯誤，exit 1 |
| 上述測試中的 M7 六案例 | 雙版本各 6/6 通過，包含 R6 關鍵字子類別與動態替換 client 斷言 |
| 雙版本 `-m unittest discover -s tests -p 'test_engine_pysyntax.py' -v` | 各 1/1，OK，exit 0 |
| 雙版本 `scripts/verify_arch.py --all --require-clean-git` | 均 PASS，exit 0 |
| 雙版本 GC 併發探針 | 均重現阻塞，exit 1，詳見上表 |
| `git diff --check 1f9dea2 4963401` | 無輸出，exit 0 |
| `git diff --name-status 1f9dea2 4963401` | 僅新增四個允許檔案，exit 0 |
| `git diff --numstat 9fae2f5 4963401 -- tests` | 1598 增、0 刪，exit 0 |
| `git diff --numstat 573ef32 4963401` | R6 測試增補為 449 增、0 刪，exit 0 |
| 基準、紅燈及交接所列歷史節點祖先核對 | 七次 `git merge-base --is-ancestor … HEAD` 均 exit 0 |
| AST 核對兩個新增測試檔 | 各三個測試，對應六個登記案例，exit 0 |
| `git rev-parse HEAD`、`git diff --quiet HEAD`、`git status --porcelain --untracked-files=all` | HEAD 符合受審版本、工作樹乾淨，均 exit 0 |

檔案範圍符合 [規劃書:373](/Users/eason/playground/mcts-dual-system-p7/docs/plans/mcts-engine-p2.md:373)。Shadow 四旗標、ECE 門檻及人工核准條件的實作與測試相符，見 [shadow.py:181](/Users/eason/playground/mcts-dual-system-p7/src/mcts_engine/shadow.py:181)、[shadow.py:222](/Users/eason/playground/mcts-dual-system-p7/src/mcts_engine/shadow.py:222)。

補充探針將 GC 門檻改成在呼叫前設定：3.15.2 三組均重現；3.9.6 首組重現，第二組未命中指定事件而中止，該組不作通過判定。

**未驗證項目與原因**

- 四項 HTTP 測試均於 `socket.bind()` 遭環境拒絕，得到 `PermissionError: [Errno 1] Operation not permitted`；因此本輪未完成這四項整合驗證，未將其歸因於 R6 程式缺陷。呼叫位置為 [local_server.py:261](/Users/eason/playground/mcts-dual-system-p7/src/mcts_engine/local_server.py:261)。
- 未執行完整 `python3 -m unittest discover -s tests -v`：會建立暫存目錄及執行測試用 Git 寫入，違反嚴格唯讀限制，見 [helpers.py:31](/Users/eason/playground/mcts-dual-system-p7/tests/helpers.py:31)、[helpers.py:142](/Users/eason/playground/mcts-dual-system-p7/tests/helpers.py:142)。
- 未重跑 `ac_trace.py --red`／`--run`：會寫入結果及報告。已讀既有紅燈與 R6 部分驗收紀錄；[partial-run-p7-r6.md:3](/Users/eason/playground/mcts-dual-system-records/mcts-engine-p2/partial-run-p7-r6.md:3) 明示不能用於完整合併驗收。
- 未驗證 M9 決策引擎整合；交接亦列為後續工作，見 [handoff-p7.md:41](/Users/eason/playground/mcts-dual-system-records/mcts-engine-p2/handoff-p7.md:41)。
- 未連線查詢遠端，未獨立確認推送狀態。

**試跑觀察**

系統 Git 啟動器曾嘗試建立 `/tmp/xcrun_db-*` 快取，遭唯讀環境拒絕；後續改用 CommandLineTools 實體執行檔。未修改任何檔案，未執行 Git 寫入操作。

審查結論：需修正