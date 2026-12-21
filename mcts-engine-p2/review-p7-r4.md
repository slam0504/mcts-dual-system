本輪有一項阻塞：R4 仍未保證回退返回後不再啟動底層呼叫。既有六項專項測試與架構檢查皆通過，但獨立時序檢查在兩個 Python 版本均失敗。

基準 SHA：0074902212739b6e3bc0d8ef2f3803be9dc29731
受審 SHA：d095cda67669119e0b7f11409d3a85178e4bc6a6

**審查範圍與問題清單**

依草案第 4.4 節審查完整基準至受審版本差異、M7 完成條件與交接紀錄。本輪為 R4，未套用 3C 限縮範圍。

1. **[阻塞] 許可已消耗、底層呼叫尚未進入時，逾時撤銷仍會漏掉該呼叫。**

   [rollback.py:465](/Users/eason/playground/mcts-dual-system-p7/src/mcts_engine/rollback.py:465) 將 `permit.pop()` 與 `fn(...)` 寫在同一行，但兩者仍是不同呼叫。工作執行緒消耗 `True` 後若暫停，[rollback.py:307](/Users/eason/playground/mcts-dual-system-p7/src/mcts_engine/rollback.py:307) 的撤銷操作只會取得 `False`，因此不會撤銷派送；[rollback.py:346](/Users/eason/playground/mcts-dual-system-p7/src/mcts_engine/rollback.py:346) 等候逾時後返回，工作執行緒恢復便繼續呼叫 client。

   實測使用符合 Protocol 的記憶體內 client，以 `sys.setprofile` 在 `system_one` 內綁定 `list.pop` 的 `c_return` 事件暫停工作執行緒；確認 client 呼叫數仍為 0，執行回退並等待返回後才釋放。未替換受測核心邏輯，結果如下：

   | Python | 回退方法 | timeout | 返回後新增底層呼叫 | 計數器回報 |
   |---|---|---:|---:|---:|
   | 3.9.6 | `poll_rollback()` | 0.05 | 1 | 0 |
   | 3.9.6 | `mark_rolled_back()` | 0.05 | 1 | 0 |
   | 3.9.6 | `poll_rollback()` | 5.0 | 1 | 0 |
   | 3.15.2 | `poll_rollback()` | 0.05 | 1 | 0 |
   | 3.15.2 | `mark_rolled_back()` | 0.05 | 1 | 0 |
   | 3.15.2 | `poll_rollback()` | 5.0 | 1 | 0 |

   預設五秒設定實際等待分別為 5.001、5.003 秒。兩個記憶體內 `python3 -c` 檢查均因「返回後新增呼叫應為 0」斷言失敗而 **exit 1**；所有工作執行緒均已結束，無其他例外。

   現有新增測試只暫停在 `_enter_dispatch` 的 `return`，尚未消耗許可，見 [test_system1_rollback.py:1110](/Users/eason/playground/mcts-dual-system-p7/tests/test_system1_rollback.py:1110)，因此未涵蓋上述時序。這違反 [規劃書:198](/Users/eason/playground/mcts-dual-system-p7/docs/plans/mcts-engine-p2.md:198) 與 [驗收規格:145](/Users/eason/playground/mcts-dual-system-p7/docs/acceptance/mcts-engine-p2.md:145)，屬第一層硬阻塞。須修正此派送邊界、補上回歸測試，並更正 [交接紀錄:7](/Users/eason/playground/mcts-dual-system-records/mcts-engine-p2/handoff-p7.md:7) 與第 19 行的保證。

無另外列出的 [建議] 項目。

**驗證結果**

Python 指令均設定 `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src`；專項測試另移除 `AC_RUN_DIR`，避免寫入證據檔案。使用系統 Python 3.9.6 與 Homebrew Python 3.15.2。

| 檢查 | 實測結果 |
|---|---|
| 雙版本 `-m unittest discover -s tests -p test_system1_rollback.py -v` | 各 3/3，OK，exit 0 |
| 雙版本 `-m unittest discover -s tests -p test_system1_shadow.py -v` | 各 3/3，OK，exit 0 |
| 雙版本 `scripts/verify_arch.py --all --require-clean-git` | 均 PASS，exit 0 |
| 雙版本許可消耗後暫停檢查 | 均 exit 1，詳見阻塞項目 |
| `git diff --check 0074902 d095cda` | 無輸出，exit 0 |
| `git diff --name-status 0074902 d095cda` | 僅四個允許檔案，exit 0 |
| `git diff --numstat 9fae2f5 d095cda -- tests` | 930 增、0 刪，exit 0 |
| `git diff --numstat 1e455ef d095cda -- tests` | 245 增、0 刪，exit 0 |
| 四個歷史 commit 的 `git merge-base --is-ancestor … d095cda` | `9fae2f5`、`7607c9a`、`31f2b9e`、`1e455ef` 均 exit 0 |
| AST 核對兩檔測試與驗收案例 ID | 各三個測試，六個 ID 均存在，exit 0 |
| `git rev-parse HEAD`、`git diff --quiet HEAD`、`git status --porcelain --untracked-files=all` | HEAD 符合受審版本、工作樹乾淨，均 exit 0 |

檔案範圍符合 [規劃書:372](/Users/eason/playground/mcts-dual-system-p7/docs/plans/mcts-engine-p2.md:372)。Shadow 四旗標、較嚴門檻、0.05 邊界及人工核准條件的既有測試皆通過；對應實作見 [shadow.py:181](/Users/eason/playground/mcts-dual-system-p7/src/mcts_engine/shadow.py:181)、[shadow.py:44](/Users/eason/playground/mcts-dual-system-p7/src/mcts_engine/shadow.py:44)、[shadow.py:222](/Users/eason/playground/mcts-dual-system-p7/src/mcts_engine/shadow.py:222)。

**未驗證項目與原因**

- 未執行完整 `python3 -m unittest discover -s tests -v`：包含建立、修改、刪除暫存檔案及測試用 Git 寫入，違反嚴格唯讀限制。依據：[tests/helpers.py:31](/Users/eason/playground/mcts-dual-system-p7/tests/helpers.py:31)、[test_integration.py:340](/Users/eason/playground/mcts-dual-system-p7/tests/test_integration.py:340)。交接所述雙版本 182/182 未在本輪獨立重跑。
- 未重跑 `ac_trace.py --red`／`--run`：會產生結果與報告檔案。已讀既有紅燈報告及 R4 部分驗收報告；後者明示不能用於完整合併驗收，見 [partial-run-p7-r4.md:3](/Users/eason/playground/mcts-dual-system-records/mcts-engine-p2/partial-run-p7-r4.md:3)。
- 未驗證 M9 決策引擎整合；交接列為後續項目，見 [handoff-p7.md:37](/Users/eason/playground/mcts-dual-system-records/mcts-engine-p2/handoff-p7.md:37)。
- 未連線查詢遠端，未獨立確認推送狀態。

**試跑觀察**

系統 Git 啟動器嘗試建立 `/tmp/xcrun_db-*` 快取，遭唯讀環境拒絕；後續改用 `/Library/Developer/CommandLineTools/usr/bin/git` 完成檢查。未修改任何檔案，未執行 Git 寫入操作。

審查結論：需修正