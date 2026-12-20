R2 修正可接受，未發現阻塞問題；保留一項測試清理建議。真實 HTTP 測試受沙箱限制，以下區分本輪實測與既存證據。

基準 SHA：adb96b42d832fa38d5c41b4004018b35b44c4907
受審 SHA：e8e56c87f9434bbc92cde43e8a999ea72e93eeb0

**審查結果與問題清單**

- 前輪重新導向問題已修正。`src/mcts_engine/transport.py:134` 拒絕自動重新導向，`:182` 將該 handler 裝入實際 opener，`:232` 關閉 HTTPError 回應並轉為 `System1Unavailable`。本輪記憶體查證涵蓋 300–399 各狀態碼及本機／外部目的地，共 200 案，全部只有一筆 POST、正確拋例外且關閉回應串流，exit `0`。
- 前輪回收建議已有實作及回歸測試。`src/mcts_engine/local_server.py:162` 追蹤 worker 與連線，`:278` 的 `stop()` 主動中斷連線、等待 worker 與在途請求，`:339` 設定讀取逾時；`tests/test_system1_transport.py:195` 新增截斷請求及全部活動執行緒檢查。本輪完成讀碼，真實 socket 行為僅核對既存成功證據。
- 變更範圍符合 `docs/plans/mcts-engine-p2.md:323`：`git diff --name-status` 僅列出指定三個新增檔案，exit `0`。已讀完整新增內容及測試增量；紅燈版本至本輪為新增 152 行、刪除 0 行，未放寬既有斷言。
- **[建議] 測試失敗時也應關閉截斷測試伺服器。** `tests/test_system1_transport.py:200` 啟動 `trunc_server`，`:202` 在 `try` 外建立連線，`:220` 的 `finally` 僅關閉連線。若建立連線或 `:216` 的斷言失敗，會跳過 `stop()`。建議使用外層 `try/finally` 或 `addCleanup()`。此問題發生於測試已失敗的路徑，未符合第二層重大三條件，列為建議。

**本輪驗證結果**

Python 測試均停用 bytecode 寫入並移除 `AC_RUN_DIR`，避免來源紀錄寫檔。

| 測試／檢查 | 實測結果 |
|---|---|
| `git --no-optional-locks diff --check <基準> <受審>` | exit `0` |
| `git --no-optional-locks merge-base --is-ancestor <基準> <受審>` | exit `0` |
| Python 3.15.2：`unittest discover -s tests -p 'test_system1_*.py' -v` | exit `1`；Adapter 6 項、Bridge 1 項通過；HTTP 4 項遭 socket 權限阻擋 |
| Python 3.9.6：以 `unittest.TestSuite` 執行上述 Adapter 與 Bridge 測試 | exit `0`，7 項通過 |
| Python 3.15.2：`unittest discover -s tests -p 'test_engine_pysyntax.py' -v` | exit `0`，1 項通過 |
| `python3 -B scripts/verify_arch.py --all --require-clean-git` | exit `0`，`PASS` |
| `python3 -B -c` 記憶體重新導向查證 | exit `0`，200／200 案通過 |
| 審查後 `git --no-optional-locks status --porcelain=v1` | exit `0`，狀態內容為空 |

HTTP 四項均在 `src/mcts_engine/local_server.py:261` 建立伺服器時遭遇 `PermissionError: [Errno 1] Operation not permitted`，尚未到達行為斷言；因此列為環境阻擋、未完成驗證，不能記為產品測試通過。

**交接與既存證據核對**

- 已核對 M5 完成條件及五個驗收案例：`docs/plans/mcts-engine-p2.md:310`、`docs/acceptance/mcts-engine-p2.md:107`。單題拆分、平行屏障及 Bridge 工廠隔離都有對應斷言，見 `tests/test_system1_transport.py:266`、`:306`、`:498`。
- 以 XML parser 讀取 `.scratch/ac-runs/bb690c83/junit.xml`：169 項、5 項錯誤、無跳過；S05 五案皆因目標方法的 `NotImplementedError` 失敗。
- 以 XML parser 讀取 `.scratch/ac-runs/d5247de9/junit.xml`：169 項、無失敗、無跳過，S05 五案均通過；與 `../mcts-dual-system-records/mcts-engine-p2/partial-run-p5-r2.md:14` 的記載一致。
- 部分驗收仍有五項核准例外，不能代替整合驗收；報告已明示，見同檔 `:3`、`:10`。上述是既存證據核對，並非本輪重跑全套。

**未驗證項目與原因**

- 真實 HTTP 往返、平行請求、重新導向與截斷回收：socket bind 遭沙箱拒絕。
- 全套 `unittest discover -s tests -v`：未執行，因測試會建立暫存目錄及 Git repo，違反嚴格唯讀限制；見 `tests/helpers.py:37`、`:145`。
- `ac_trace.py --red`／`--run`：未重跑，工具會建立執行目錄及報告；見 `/Users/eason/playground/workflow/bdd-acceptance/tools/ac_trace.py:1008`、`:2302`。
- Python 3.9.6 的完整 HTTP／架構檢查、遠端推送狀態及整合合併驗收：本輪未重驗。

**試跑觀察**

全程未修改檔案或執行 Git 寫入。Git 與系統 Python 的啟動工具嘗試建立 `/tmp/xcrun_db-*` 快取並遭拒；相關唯讀查詢仍回傳 exit `0`，已如實保留此環境現象。

自動核准機制拒絕了沙箱外重跑 HTTP 測試的申請，僅回傳 `approval request failed`，未提供更詳細原因；本輪因此保留真實 HTTP 驗證限制。

審查結論：通過