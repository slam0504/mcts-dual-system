本輪發現 1 項阻塞：Shadow Mode 的同步評估會耗用搜尋預算，改變搜尋樹及最終路徑，不符合 MCTS_S09_4。未修改任何檔案，未執行 Git 寫入。

基準 SHA：cb32ca39d1c875eabeef38ffaee77aed20dbeb34
受審 SHA：3438a655a51a88c144a2d72b3a6adb2fcc52981d

**審查結論與問題清單**

1. **[阻塞] 影子評估的延遲會改變正式搜尋結果。**  
   `src/mcts_engine/engine.py:722` 同步呼叫影子評估，並於 `:727` 傳入與搜尋共用的 `run_deadline`；下一輪在 `:638` 依同一截止時間停止。因此，即使影子評估結果未直接寫入樹，等待時間仍會改變迭代次數、反向傳播及最終路徑。

   規格要求影子評估不影響搜尋決策，且與 `l2_only` 搜尋樹一致，依據為 `docs/acceptance/mcts-engine-p2.md:183`、`docs/plans/mcts-engine-p2.md:201`。交接紀錄 `../mcts-dual-system-records/mcts-engine-p2/handoff-p9.md:17` 的「100% 一致」主張亦不成立。

   已執行兩種反例，快照相等斷言皆以 **exit 1** 失敗：

   | 驗證 | `l2_only` | `shadow` |
   |---|---|---|
   | 注入步進時鐘；預算 1 秒、最多 3 輪；遠端呼叫推進 1.01 秒 | 3 輪，`max_iterations` | 1 輪，`latency_budget_exhausted` |
   | 真實 `time.monotonic`；預算 1 秒、最多 20 輪；候選生成每輪 10ms、遠端呼叫延遲 500ms | 20 輪、路徑長度 21、0.274 秒 | 9 輪、路徑長度 10、1.010 秒 |

   須修正影子觀測對搜尋預算的影響，補上延遲反例測試，並更新交接紀錄。此項屬第 4.4 節第一層「規格未達／驗證失敗」，必須修正。

無其他獨立建議項目。

**驗證結果**

- **版本與範圍：通過。** HEAD 等於受審版本；變更只有 M9 允許的五個新增檔案，符合 `docs/plans/mcts-engine-p2.md:415`。`git diff --check` exit 0；審查前後 `git status --porcelain=v1` 均 exit 0、輸出為空。
- **祖先鏈與紅燈 trailer：通過。** 基準至紅燈、紅燈至受審版本的兩次 `git merge-base --is-ancestor` 均 exit 0；`verify-trailers.sh --red-commit … --phase mcts-engine-p2-p9` exit 0，輸出 `OK: red commit Phase trailer verified`。
- **測試登記：通過。** Python AST／文字解析實測確認：新增測試方法與登記清單 **16／16 一致**；Feature 核心標籤與測試標記 **9／9 一致**，檢查 exit 0。登記依據為 `docs/acceptance/mcts-engine-p2.tests.md:51` 起。
- **唯讀測試：兩版均通過。** 以 `PYTHONDONTWRITEBYTECODE=1`、取消 `AC_RUN_DIR`，執行 S09_1、S09_2、S09_3、S09_5 及 S10_1～S10_7：
  - Python 3.9：11 tests，0.520 秒，`OK`，exit 0。
  - Python 3.15.2：11 tests，0.503 秒，`OK`，exit 0。
- **架構檢查：兩版均通過。** `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src <python> scripts/verify_arch.py --all --require-clean-git` 均輸出 `PASS`，exit 0。
- **既有證據讀回：** XML 解析確認 `.scratch/ac-runs/306cc3ed/junit.xml` 有 16 個 `NotImplementedError`；`079b540f`、`a7ed0c18` 各有 205 個 testcase、0 failure/error。另保留的 `8f4f6bd2` 有 1 個 S06_3 failure。這是既存結果讀回，不能代替本輪重新執行完整測試。
- **紅綠階段測試差異：已核對。** 除新增斷言外，調整了截止時間測試輸入及未掛載私密目錄的位置，未刪除原斷言；相關位置為 `tests/test_engine_decision.py:593`、`tests/test_bdd_scenarios.py:788`。

**未驗證項目與原因**

- 未執行完整 `unittest discover`、S09_4、S10_8、S10_9、S11_1：會建立暫存目錄或寫入軌跡，違反本次嚴格唯讀限制。寫入位置可見 `tests/test_engine_decision.py:718`、`tests/test_bdd_scenarios.py:692`、`:788`、`tests/test_engine_e2e_http.py:243`。
- S11_2 已嘗試執行：`python3 -m unittest test_engine_e2e_http.EngineHttpE2ETests.test_MCTS_S11_2_http_timeout_degradation_and_zero_server_requests_after_rollback -v`，**exit 1**；於 `tests/test_engine_e2e_http.py:341` 啟動伺服器時，`socket.bind` 被拒絕，回報 `PermissionError: [Errno 1] Operation not permitted`。尚未到達行為斷言，列為環境阻擋。
- 未重跑 `ac_trace.py --red／--run`：會產生報告及執行產物。已讀取 `red-p9.md:28` 起及 `partial-run-p9-r1.md:75` 起的既存結果；後者 `:3` 明載不能用於 4.6／4.7 完整合併驗收。
- 未執行整合、推送及使用者驗收，均不在本次唯讀審查範圍。

**試跑觀察**

- Git 與系統 Python 多次嘗試建立 `/tmp/xcrun_db-*` 快取而遭拒；相關唯讀查詢仍回傳 exit 0。未升權處理這些警告。
- heredoc 指令在 Python 啟動前因 shell 暫存檔遭拒，exit 1；改用 `python -c` 後完成驗證。
- 第一個真實時鐘探針使用極快候選生成時，兩模式均完成 10 輪、快照相等、exit 0；加入每輪 10ms 的候選生成成本後才重現上述差異。因此未將影子服務延遲直接等同於必然失敗。

沙盒外重跑 S11_2 的核准請求失敗；工具只回傳 `approval request failed`，未提供更具體原因，該次未執行。

審查結論：需修正