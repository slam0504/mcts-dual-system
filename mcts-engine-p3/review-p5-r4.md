本輪確認一項阻塞：部分截斷的 chunked HTTP 回應仍會被接受為成功結果。

基準 SHA：17154ef9544a512ac610d65d0a88ea8b55912fa8
受審 SHA：b28bcf0658f45c5719b7d9eef89d1d514e1d1b6e

依草案第 4.4 節審查完整指定差異、M5 完成條件與交接紀錄；本輪不是確認輪 3C。以下程式路徑相對於目標工作目錄，紀錄路徑相對於 `/Users/eason/playground/mcts-dual-system-records/mcts-engine-p3`。

**問題清單**

1. **[阻塞] chunked 回應缺少最後空白行，或 trailer 標頭中途截斷時，仍回傳成功。**

   [system2_gateway.py:763](/Users/eason/playground/mcts-dual-system-p5/src/mcts_engine/system2_gateway.py:763) 只以 `chunk_left` 與 `resp.fp` 判斷傳輸完整性。但實際讀取的標準函式庫會容許 trailer 遇到 EOF，隨後關閉 `fp` 並將 `chunk_left` 設為 `None`，因此這兩個欄位不足以證明最後終止行已收到。

   本輪使用既有 `_SocketPairOpener`、真正的 socket pair 與 `http.client.HTTPResponse`，傳送完整合法 JSON，再分別附上以下結尾；未替換 HTTPResponse 的讀取或解析方法：

   ```text
   0\r\n\r\n                       → ACCEPTED 'answer'（完整對照）
   0\r\n                           → ACCEPTED 'answer'
   0\r\nX-Test: incomplete          → ACCEPTED 'answer'
   ```

   Python 3.9、3.15 的記憶體探針均 **exit 1**：

   ```text
   AssertionError: truncated chunked framing accepted:
   ['missing_trailer_terminator', 'truncated_trailer']
   ```

   這不符合 [規劃書:218](/Users/eason/playground/mcts-dual-system-p5/docs/plans/mcts-engine-p3.md:218) 的畸形回應預設拒絕要求，也未達交接紀錄 `handoff-p5.md:18` 宣稱的 `0\r\n\r\n` 完整性檢查，屬第一層硬阻塞。

   現有測試在 [test_system2_retry.py:656](/Users/eason/playground/mcts-dual-system-p5/tests/test_system2_retry.py:656) 完全省略零長度 chunk，完整對照則在同檔 `:680`；尚未涵蓋上述兩種部分終止情況。修正須能區分正常結束與 trailer 提前 EOF，並補上這兩項回歸測試。

無其他建議項目。

**完成條件與交接查核**

- 修改範圍符合 M5 六檔白名單：指定版本間 `git diff --name-status` 輸出恰為允許的六檔，對照 [規劃書:223](/Users/eason/playground/mcts-dual-system-p5/docs/plans/mcts-engine-p3.md:223)。
- 紅燈版本為受審版本祖先：`git merge-base --is-ancestor` → exit 0。紅燈至受審版本的測試差異為 `test_system2_retry.py` **新增 604、刪除 0 行**，與交接紀錄 `handoff-p5.md:5` 相符。
- S05–S07 六項案例均已登記於 [測試清單:11](/Users/eason/playground/mcts-dual-system-p5/docs/acceptance/mcts-engine-p3.tests.md:11)。
- 保存的交付證據記載雙版本各八項測試通過、全倉 233 項通過：`verify-p5-r4.log:55`、`:70`、`:309`。驗收報告記載受測版本及 exit 0，並逐項列出 S05–S07 通過：`acceptance-run-p5.md:11`、`:12`、`:89–100`。這些是既有紀錄，不能取代本輪獨立驗證或消除上述反例。

**本輪驗證結果**

Python 執行均設定 `PYTHONDONTWRITEBYTECODE=1`；測試另移除 `AC_RUN_DIR`，避免產生紀錄檔。

- 雙版本執行下列兩項測試：均 exit 0。Python 3.9 合計 **0.311 秒**，3.15 合計 **0.334 秒**：
  - `tests.test_system2_retry.System2RetryTests.test_slow_drip_socketpair_and_response_size_cap_enforce_deadline`
  - `tests.test_system2_retry.System2RetryTests.test_truncated_http_body_and_slow_dns_enforce_contract_in_sandbox`
- chunked 部分終止探針：雙版本均 exit 1，結果如阻塞項。
- 雙版本 `scripts/verify_bdd_trace.py --root .`：均輸出 `PASS: verify_bdd_trace (0 findings)`。
- 雙版本 `scripts/verify_arch.py --all --require-clean-git --root .`：均輸出 `PASS`，命令組 exit 0。
- 指定版本間 `git diff --check`：exit 0。
- 審查前後 `git --no-optional-locks status --porcelain --untracked-files=all`：exit 0，無變更輸出；本機 HEAD 與受審版本相符。

**未驗證項目與原因**

- Python 3.15 完整 System 2 測試已嘗試：`unittest discover -s tests -p 'test_system2_*.py' -v` → **exit 1，八項中兩項通過、六項 ERROR**。六項均在建立 loopback server 時遭 `PermissionError: Operation not permitted`，未完成行為驗證，不能報為通過。
- 全倉 `unittest discover -s tests -v` 未重跑：包含建立測試檔案與封裝產物，不符合嚴格唯讀限制。
- `ac_trace.py --run … --report …` 未重跑：會寫入驗收產物與報告；本輪僅查閱保存結果。
- 真實遠端 HTTPS、TCP 連線與 TLS 交握未實測；慢速 DNS 的驗證使用測試注入，見 [test_system2_retry.py:753](/Users/eason/playground/mcts-dual-system-p5/tests/test_system2_retry.py:753)。
- S08–S18 屬後續階段，延後依據見 `acceptance-approval-v1.md:23–38`。遠端推送狀態未查詢。

**試跑觀察**

- `/opt/homebrew/bin/git` 不存在，該次檢查 exit 127；後續改用實際存在的 `/Library/Developer/CommandLineTools/usr/bin/git` 完成唯讀核對。
- Apple Python 啟動器回報無法建立 `xcrun` 暫存快取；相關測試仍有明確輸出與結束碼。
- 全程未修改檔案，未執行 git 寫入操作。

審查結論：需修正