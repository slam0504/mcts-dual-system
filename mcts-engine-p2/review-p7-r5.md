本輪有一項阻塞：R5 仍可在回退返回後啟動底層 client。雙版本既有專項測試與架構檢查通過，但獨立交錯時序檢查均失敗。

基準 SHA：1f9dea2224a3a53217144af10aa8937f0e8ca452
受審 SHA：573ef32a469470e39694879ea3412614220de660

**審查範圍與問題清單**

依草案第 4.4 節審查完整基準至受審版本差異、M7 完成條件與交接紀錄。本輪為 R5，未套用 3C 範圍限制。

1. **[阻塞] 許可消耗後，底層函式的關鍵字參數綁定仍可觸發剖析事件，逾時撤銷會漏掉尚未進入的呼叫。**

   [rollback.py:457](/Users/eason/playground/mcts-dual-system-p7/src/mcts_engine/rollback.py:457) 接受 client 支援的額外關鍵字，並保留原始 key。[rollback.py:467](/Users/eason/playground/mcts-dual-system-p7/src/mcts_engine/rollback.py:467) 消耗許可後，才執行 `fn(..., **call_kwargs)`；若 key 是合法的 `str` 子類別，Python 在綁定底層函式參數時會呼叫其 `__eq__`，此時尚未進入 client，卻已消耗許可。[rollback.py:309](/Users/eason/playground/mcts-dual-system-p7/src/mcts_engine/rollback.py:309) 因而取得 `False`，無法撤銷這次派送。

   獨立探針使用符合 Protocol、另支援 `timeout` 的記憶體內 client，傳入：

   ```python
   class Keyword(str):
       __hash__ = str.__hash__

       def __eq__(self, other):
           return str.__eq__(self, other)

   counter.system_one(None, {}, **{Keyword("timeout"): 1.0})
   ```

   `sys.setprofile` 先觀察 `_enter_dispatch` 返回，再於後續 `Keyword.__eq__` 的 `call` 事件暫停工作執行緒。確認 client 尚未進入，等回退方法返回後才釋放。未替換受測核心邏輯，未啟用 opcode 追蹤。

   | Python | 回退方法 | drain_timeout | 實際等待秒數 | 返回後新增 client 呼叫 | 回報的回退後呼叫數 |
   |---|---|---:|---:|---:|---:|
   | 3.9.6 | `poll_rollback()` | 0.05 | 0.060 | 1 | 0 |
   | 3.9.6 | `mark_rolled_back()` | 0.05 | 0.055 | 1 | 0 |
   | 3.9.6 | `poll_rollback()` | 5.0 | 5.008 | 1 | 0 |
   | 3.15.2 | `poll_rollback()` | 0.05 | 0.060 | 1 | 0 |
   | 3.15.2 | `mark_rolled_back()` | 0.05 | 0.059 | 1 | 0 |
   | 3.15.2 | `poll_rollback()` | 5.0 | 5.008 | 1 | 0 |

   兩個 `env PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src <python> -c '<探針>'` 均因 `assert failures == [0, 0, 0]` 得到 **exit 1**；實際皆為 `[1, 1, 1]`。工作執行緒全部結束，client 呼叫未發生其他例外。

   此結果違反 [規劃書:199](/Users/eason/playground/mcts-dual-system-p7/docs/plans/mcts-engine-p2.md:199) 明訂的標準剖析交錯保證，以及 [驗收規格:145](/Users/eason/playground/mcts-dual-system-p7/docs/acceptance/mcts-engine-p2.md:145)，屬第一層硬阻塞。

   現有剖析測試使用固定的普通字串關鍵字，見 [test_system1_rollback.py:1320](/Users/eason/playground/mcts-dual-system-p7/tests/test_system1_rollback.py:1320)，因此不足以支持「進入 client 前沒有任何剖析事件」的全面保證。須修正此參數綁定邊界、補上回歸測試，並更正 [交接紀錄:7](/Users/eason/playground/mcts-dual-system-records/mcts-engine-p2/handoff-p7.md:7) 與第 18–19 行的保證。

無另外列出的建議項目。

**驗證結果**

Python 檢查均設定 `PYTHONDONTWRITECODE` 的正確變數名稱 `PYTHONDONTWRITEBYTECODE=1` 與 `PYTHONPATH=src`；專項測試移除 `AC_RUN_DIR`，避免寫入證據檔案。

| 檢查 | 實測結果 |
|---|---|
| 雙版本 `-m unittest discover -s tests -p test_system1_rollback.py -v` | 各 3/3，OK，exit 0 |
| 雙版本 `-m unittest discover -s tests -p test_system1_shadow.py -v` | 各 3/3，OK，exit 0 |
| 雙版本 `scripts/verify_arch.py --all --require-clean-git` | 均 PASS，exit 0 |
| 雙版本關鍵字綁定交錯探針 | 均 exit 1，詳見阻塞項目 |
| `git diff --check 1f9dea2 HEAD` | 無輸出，exit 0 |
| `git diff --name-status 1f9dea2 HEAD` | 僅新增四個允許檔案，exit 0 |
| `git diff --numstat 9fae2f5 HEAD -- tests` | 1149 增、0 刪，exit 0 |
| `git diff --numstat d095cda HEAD -- tests` | 219 增、0 刪，exit 0 |
| 基準與六階段歷史節點中的其餘五個節點之祖先核對 | 六次 `git merge-base --is-ancestor … HEAD` 均 exit 0 |
| AST 核對兩檔測試 | 各三個測試，涵蓋六個登記案例，exit 0 |
| `git rev-parse HEAD`、`git diff --quiet HEAD`、`git status --porcelain --untracked-files=all` | HEAD 符合受審版本、工作樹乾淨，均 exit 0 |

檔案範圍符合 [規劃書:373](/Users/eason/playground/mcts-dual-system-p7/docs/plans/mcts-engine-p2.md:373)。Shadow 四旗標、門檻夾限、0.05 邊界、人工核准與不自動切換模式的專項測試通過；對應實作為 [shadow.py:44](/Users/eason/playground/mcts-dual-system-p7/src/mcts_engine/shadow.py:44)、[shadow.py:181](/Users/eason/playground/mcts-dual-system-p7/src/mcts_engine/shadow.py:181)、[shadow.py:222](/Users/eason/playground/mcts-dual-system-p7/src/mcts_engine/shadow.py:222)。

**未驗證項目與原因**

- 未執行完整 `python3 -m unittest discover -s tests -v`：會建立暫存目錄及執行測試用 Git 寫入，違反嚴格唯讀限制，見 [tests/helpers.py:31](/Users/eason/playground/mcts-dual-system-p7/tests/helpers.py:31)、[test_integration.py:340](/Users/eason/playground/mcts-dual-system-p7/tests/test_integration.py:340)。交接所述雙版本 182/182 未於本輪獨立重跑。
- 未重跑 `ac_trace.py --red`／`--run`：會寫入結果與報告。已讀既有紅燈報告及 R5 部分驗收報告；後者明示不能用於完整合併驗收，見 [partial-run-p7-r5.md:3](/Users/eason/playground/mcts-dual-system-records/mcts-engine-p2/partial-run-p7-r5.md:3)。
- 未驗證 M9 決策引擎整合：屬後續階段；M7 本輪範圍見 [規劃書:359](/Users/eason/playground/mcts-dual-system-p7/docs/plans/mcts-engine-p2.md:359)。
- 未連線查詢遠端，未獨立確認推送狀態。

**試跑觀察**

系統 Git／Python 啟動器嘗試建立 `/tmp/xcrun_db-*` 快取，遭唯讀環境拒絕；相關檢查仍返回結果，後續改用 CommandLineTools 實體執行檔避免此問題。全程未修改任何檔案，未執行 Git 寫入操作。

審查結論：需修正