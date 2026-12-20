本輪需修正：HTTP 重新導向可突破僅連線 `127.0.0.1` 的限制。

基準 SHA：adb96b42d832fa38d5c41b4004018b35b44c4907
受審 SHA：5880286f6dcc1bc207342c482b67b6301147bd31

**審查結論與問題清單**

1. **[阻塞] 預設重新導向可連線至非本機位址，並繞過非 200 錯誤判定。**  
   `src/mcts_engine/transport.py:152` 建立的 opener 保留 `HTTPRedirectHandler`；`:190` 的 `open()` 會先跟隨重新導向，`:194` 才檢查最終狀態。因此建構時的位址驗證無法限制後續目的地，違反 `docs/plans/mcts-engine-p2.md:103` 的僅連線本機要求，以及 `:321` 的非 200 錯誤轉換要求。

   本輪以記憶體內 HTTP 回應替身執行實際 opener 流程，exit `0`，觀察到：

   ```text
   default_redirect_handlers ['HTTPRedirectHandler']
   requests [('http://127.0.0.1:8008/v1/systemone', 'POST'),
             ('http://192.0.2.1:8008/v1/systemone', 'GET')]
   accepted {'score': {'type': 'score', 'score': 7}}
   ```

   此驗證未對外連線。應拒絕自動重新導向，並補測 3xx 不會產生第二筆請求。這屬規格與安全邊界缺陷，依第一層硬阻塞判定。

2. **[建議] 補強停止時的處理緒回收與驗證。**  
   `src/mcts_engine/local_server.py:316` 讀取 request body 沒有逾時；`:221` 等待在途請求歸零後未檢查等待結果。`tests/test_system1_transport.py:183` 又只檢查名稱含 `LocalSystemOneServer` 的執行緒，未涵蓋一般 HTTP handler worker。

   本輪直接執行實際 handler，以記憶體內阻塞 reader 模擬未送完的 body，exit `0`：

   ```text
   stop_elapsed 2.01 in_flight 1 handler_alive True
   after_body_release 0 False
   ```

   建議加入截斷請求的回收測試與處理方式。此為額外畸形輸入情境，尚無真實 socket 重驗，且未符合第二層重大三條件，列為建議。

**驗證結果**

下列 Python 測試均停用 bytecode 寫入，並移除 `AC_RUN_DIR`，避免測試來源紀錄寫檔。

| 檢查 | 本輪實測結果 |
|---|---|
| `git --no-optional-locks diff --check <基準> <受審>` | exit `0`，無差異格式錯誤 |
| `git diff --name-status <基準> <受審>` | 僅新增指定三檔，符合 `docs/plans/mcts-engine-p2.md:323` |
| 紅燈版本至受審版本的測試差異 | `35` 行新增、`0` 行刪除；已讀 diff，未刪除或放寬既有斷言 |
| `python3 -B -m unittest discover -s tests -p 'test_system1_adapter.py' -v` | exit `0`，6 項通過 |
| `python3 -B -m unittest discover -s tests -p 'test_engine_pysyntax.py' -v` | exit `0`，1 項通過 |
| `python3 -B scripts/verify_arch.py --all --require-clean-git` | exit `0`，輸出 `PASS` |
| `python3 -B -m unittest discover -s tests -p 'test_system1_transport.py' -v` | exit `1`；Bridge 1 項通過，HTTP 4 項因 socket bind 權限遭拒而中止 |
| 重新導向與停止行為的記憶體反例 | 各 exit `0`，結果如問題清單 |
| 審查後 `git --no-optional-locks status --porcelain=v1` | exit `0`，無輸出 |

HTTP 四項均停在 `local_server.py:173` 建立監聽 socket，錯誤為 `PermissionError: [Errno 1] Operation not permitted`；尚未執行行為斷言，不能記為產品測試通過。

**交接與既存證據核對**

- 已讀交接紀錄與 M5 完成條件，範圍吻合；五個驗收案例見 `docs/acceptance/mcts-engine-p2.md:107`。
- 解析 `.scratch/ac-runs/bb690c83/junit.xml`：169 項、5 項錯誤、無跳過；五項 S05 均為 `NotImplementedError`，符合 `../mcts-dual-system-records/mcts-engine-p2/red-p5.md:28`。
- 解析 `.scratch/ac-runs/f2a4c382/junit.xml`：169 項、無失敗、無跳過，五項 S05 均通過。
- 上述為既存證據核對，並非本輪重新執行全套。部分驗收仍含核准例外，不能代替整合驗收，報告亦有明示：`../mcts-dual-system-records/mcts-engine-p2/partial-run-p5-r1.md:3`、`:10`。

**未驗證項目與原因**

- 全套 `unittest discover -s tests -v`：未執行；會建立暫存檔與測試用 Git repo，違反本輪嚴格唯讀限制，見 `tests/helpers.py:37`、`:145`。
- `ac_trace.py --red`／`--run`：未重跑；工具會建立執行目錄與輸出檔，見 `/Users/eason/playground/workflow/bdd-acceptance/tools/ac_trace.py:1008`。
- Python 3.9.6 執行期、遠端推送及整合合併驗收：本輪未重驗；本輪 Python 為 3.15.2。
- 交接引用的 `review-pack-m5-r1.md` 未提供明確路徑；在交接所在目錄讀取回傳 exit `1`，因此未確認該報告內容。
- 真實 HTTP 重新導向與截斷 body 情境：受 socket 權限限制，僅完成上述記憶體驗證。

**試跑觀察**

全程未修改檔案或執行 Git 寫入。Git 唯讀查詢雖回傳成功，系統工具仍嘗試建立 `/tmp/xcrun_db-*` 快取並遭拒；heredoc 亦因暫存檔限制失敗，後續改用不需暫存檔的 `python3 -c`。

自動核准機制拒絕在沙箱外重跑 HTTP 測試的申請，僅回報 `approval request failed`，未提供更詳細原因；本輪因此保留該驗證限制。

審查結論：需修正