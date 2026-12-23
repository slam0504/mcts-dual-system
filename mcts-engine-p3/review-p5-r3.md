本輪確認一項阻塞：未完整傳輸的 HTTP 回應仍會被當成成功結果。慢速串流截止修復的新增測試則已通過。

基準 SHA：17154ef9544a512ac610d65d0a88ea8b55912fa8
受審 SHA：5803943843be0178e50495f6a05defbaec9b5f62

依草案第 4.4 節審查完整變更、M5 完成條件與交接紀錄。以下程式路徑相對於目標工作目錄；紀錄路徑相對於 `/Users/eason/playground/mcts-dual-system-records/mcts-engine-p3`。

**問題清單**

1. **[阻塞] HTTP 主體提前結束時，未檢查宣告長度是否收齊。**

   [system2_gateway.py:601](/Users/eason/playground/mcts-dual-system-p5/src/mcts_engine/system2_gateway.py:601) 使用 `read1()` 分段讀取；[同檔:615](/Users/eason/playground/mcts-dual-system-p5/src/mcts_engine/system2_gateway.py:615) 收到空 bytes 就直接結束，未核對 `Content-Length` 的剩餘長度。只要已收到的片段本身是合法 JSON，後續解析與最終執行器就會接受它。

   本輪使用既有 `_SocketPairOpener`、真正的 `http.client.HTTPResponse` 與 socket pair 重現：宣告 `Content-Length: 1000`，實際傳送 70 bytes 的合法回應後關閉連線。Python 3.9、3.15 均得到：

   ```text
   declared=1000 actual=70 accepted='accepted truncated response'
   AssertionError: ContractViolation not raised
   ```

   雙版本探針均為 exit 1，未替換 HTTPResponse 的讀取或解析方法。這不符合 [規劃書:218](/Users/eason/playground/mcts-dual-system-p5/docs/plans/mcts-engine-p3.md:218) 的畸形回應預設拒絕要求，屬第一層硬阻塞。

   修正須在接受 EOF 前確認 HTTP 主體已完整接收，未收齊時轉為 `ContractViolation`，並補上「合法 JSON 片段但 HTTP 傳輸未完成」的回歸測試。

無其他建議項目。

**完成條件與交接查核**

- 修改範圍符合 M5 六檔白名單：`git diff --name-status` 輸出恰為允許的六檔，對照 [規劃書:223](/Users/eason/playground/mcts-dual-system-p5/docs/plans/mcts-engine-p3.md:223)。
- 紅燈 commit 為受審版本祖先：`git merge-base --is-ancestor` → exit 0。紅燈至受審版本的測試差異僅 `test_system2_retry.py` 新增 299 行、刪除 0 行，未見削弱既有斷言。
- 本輪新增測試使用真正的 HTTPResponse 與 socket pair，見 [test_system2_retry.py:46](/Users/eason/playground/mcts-dual-system-p5/tests/test_system2_retry.py:46)；慢速傳送、大小邊界與執行緒回收斷言位於同檔 `:321`、`:365`、`:435`、`:474`、`:518`。
- 已讀取交付紀錄：`verify-p5-r3.log:291`–`:301` 記載全套 232 tests OK 與靜態檢查 PASS；`acceptance-run-p5.md:5`–`:23` 記載受測版本、測試 exit 0。S05–S07 的個別通過結果列於該報告 `:89`–`:100`。這些是保存的交付證據，並非本輪獨立重跑結果。

**本輪驗證結果**

執行 Python 測試時均關閉 bytecode，並清空 `AC_RUN_DIR`，避免輸出檔案。

- 雙版本執行 `tests.test_system2_retry.System2RetryTests.test_slow_drip_socketpair_and_response_size_cap_enforce_deadline`：均 exit 0；Python 3.9 為 0.194 秒，3.15 為 0.222 秒。
- 非有限數記憶體探針：`NaN`、`Infinity`、`1e999`、`-1e999`，內外層各 4/4 拒絕；超大整數機率在第二次請求恢復成功。Python 3.15 → exit 0。
- 截斷 HTTP 回應探針：Python 3.9、3.15 均 exit 1，結果如阻塞項。
- `scripts/verify_bdd_trace.py --root .`：exit 0，`PASS: verify_bdd_trace (0 findings)`。
- `scripts/verify_arch.py --all --require-clean-git --root .`：exit 0，`PASS`。
- 指定版本間的 `git diff --check`：exit 0。
- 審查前後 `git --no-optional-locks status --porcelain --untracked-files=all`：exit 0，無變更輸出。

**未驗證項目與原因**

- System 2 完整七項測試已嘗試執行：exit 1，六項在建立 loopback server 時因 `PermissionError: Operation not permitted` 中止，一項 socket pair 測試通過。因此六項列為環境限制下未完成驗證。
- 全倉 `unittest discover` 未重跑：其中包含建立測試檔案、封裝產物等操作，不符合本次嚴格唯讀限制。
- `ac_trace.py --run … --report …` 未重跑：會寫入驗收產物與報告；本輪僅查閱既有紀錄。
- S08–S18 尚屬後續階段，延後驗證依據見 `acceptance-approval-v1.md:23` 起。
- 遠端推送狀態未查詢；本輪確認的是本機受審版本。

沙盒外重跑七項測試的申請未獲工具核准，回傳 `approval request failed`，未提供更詳細原因，因此未執行該重跑。

**試跑觀察**

- here-document 探針因 shell 嘗試建立暫存檔遭拒，未執行；改用 `python -B -c` 在記憶體內完成查證。
- Apple Git／Python 啟動器曾回報無法建立 `xcrun` 暫存快取；上述成功命令仍取得 exit 0。
- 全程未修改檔案，未執行 git 寫入操作。

審查結論：需修正