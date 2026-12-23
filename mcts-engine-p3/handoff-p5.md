# 交接紀錄：mcts-engine-p3-p5

- **一句話結論**：待審查（分支 `feat/mcts-engine-p3-p5` 已完成 R5 嚴格 RFC 9112 chunked 與 trailer CRLF 解析器及背景 HTTP worker `BoundedSemaphore(32)` 併發上限保護、雙版本 8 項 `test_system2_*.py`、兩支免 `bind()` 沙盒回歸測試、Python 3.15.2 全倉 233 項 discover 及完整 `ac_trace.py --run` 驗收；最新受審 SHA：`d6e0bdd83345af3d17ae4de596940c1138e597ab`，R2 行為紅燈 SHA：`d7e8f6774955d816c6196081a74ca2996edad135`）
- **關鍵事實（最多 5 行）**：
  1. 僅異動 M5 允許之 6 檔：`src/mcts_engine/local_llm_server.py`、`src/mcts_engine/system2_gateway.py`、`tests/test_system2_policy.py`、`tests/test_system2_retry.py`、`tests/test_system2_executor.py`、`docs/acceptance/mcts-engine-p3.tests.md`；`git merge-base --is-ancestor d7e8f6774955d816c6196081a74ca2996edad135 HEAD` 成立，紅燈至 HEAD 之 `tests/` 僅純新增 `tests/test_system2_retry.py`（`+808/-0` 行，零削弱既有斷言，零 `setattr` 等動態變異呼叫）。
  2. 完成 R5 精準收斂：(a) 當 `resp.chunked` 為真時不再透過會靜默放行 trailer 提前 EOF 之標準庫 `resp.read1()`，改對 `resp.fp` 執行 `_read_strict_chunked_body`，嚴格檢核 ASCII 十六進位 `chunk-size`、4 MiB 上限、chunk payload 後精確 `\r\n` 與終止 chunk `0\r\n` 後之 trailer 區段（最多 100 行合法標頭，且必須收齊最終空白終止行 `\r\n`，缺少結尾空白行或 trailer 標頭中途 EOF 立即拋出 `IncompleteRead` 並轉為 `ContractViolation`）；(b) `HttpChatGateway` 新增 `BoundedSemaphore(32)` 限制真實時鐘背景 `System2HttpAttemptWorker` 最大在途數量，超限立即 `fail-closed` 拋出 `ContractViolation` 且由 worker `finally` 保證釋放。
  3. 雙版本實測通過：免 `bind()` 沙盒單獨測試 `test_slow_drip_socketpair_and_response_size_cap_enforce_deadline`（3.9.6：`0.209s` OK；3.15.2：`0.201s` OK）與 `test_truncated_http_body_and_slow_dns_enforce_contract_in_sandbox`（3.9.6：`0.119s` OK；3.15.2：`0.146s` OK；含 `0\r\n`、`0\r\nX-Test: incomplete`、`0\r\nX-Test: complete-line\r\n` 均拒絕拋出 `ContractViolation`，`0\r\nX-Test: complete-line\r\n\r\n` 成功解析，及 32 個在途 worker 滿載時第 33 個請求立即拒絕）、`test_system2_*.py`（3.9.6：8 tests OK，`6.461s`；3.15.2：8 tests OK，`6.596s`）、Python 3.15.2 全倉 discover（233 tests OK，`1006.187s`）及雙版本 `verify_bdd_trace.py`（0 findings）、`verify_arch.py --all --require-clean-git`（PASS），完整輸出見 `../mcts-dual-system-records/mcts-engine-p3/verify-p5-r5.log`。
  4. 完整 `ac_trace.py --run`（累計 `red-p3.md`、`red-p4.md`、`red-p5.md`）更新 `../mcts-dual-system-records/mcts-engine-p3/acceptance-run-p5.md`（exit `0`，`結論：通過`，HEAD `d6e0bdd83345af3d17ae4de596940c1138e597ab`，必驗 4/4 通過，`MCTSP3_S05_1`–`MCTSP3_S07_2` 皆通過）。
  5. 已知環境限制與風險：已線性追加於 `b28bcf0658f45c5719b7d9eef89d1d514e1d1b6e` 之上並推送 `d6e0bdd83345af3d17ae4de596940c1138e597ab` 至 `origin/feat/mcts-engine-p3-p5`，工作樹完全乾淨；若審查／審計沙盒禁止 `127.0.0.1` TCP `bind()`，可直接執行 `test_slow_drip_socketpair_and_response_size_cap_enforce_deadline` 與 `test_truncated_http_body_and_slow_dns_enforce_contract_in_sandbox` 兩支免 `bind()` 測試獨立驗證慢速串流、4 MiB 上限、chunked trailer 四種情境、慢速 DNS 截止與 worker 併發上限契約（exit `0`）。

- **目前狀態**：待審查（分支：`feat/mcts-engine-p3-p5`，最新受審 SHA：`d6e0bdd83345af3d17ae4de596940c1138e597ab`，R2 行為紅燈 SHA：`d7e8f6774955d816c6196081a74ca2996edad135`，R1 歷史紅燈備份 `../mcts-dual-system-records/mcts-engine-p3/red-p5-r1.md`）
- **基準起點**：`mcts-engine-p3-base-v5`（`17154ef9544a512ac610d65d0a88ea8b55912fa8`）
- **相關連結**：規劃書 `mcts-engine-p3-plan-v1` ｜ 票單 `mcts-engine-p3-plan-v1` ｜ R2 紅燈證據 `../mcts-dual-system-records/mcts-engine-p3/red-p5.md`（R1 歷史備份 `../mcts-dual-system-records/mcts-engine-p3/red-p5-r1.md`）｜ R5 驗證 log `../mcts-dual-system-records/mcts-engine-p3/verify-p5-r5.log`（R4 驗證 log `../mcts-dual-system-records/mcts-engine-p3/verify-p5-r4.log`）｜ 階段完整驗收報告 `../mcts-dual-system-records/mcts-engine-p3/acceptance-run-p5.md`

## 1. 已做的決定
- **嚴格 RFC 9112 Chunked 與 Trailer CRLF 解析器（解決 `review-p5-r4.md` 唯一阻塞）**：
  1. **繞開標準庫 `_read_and_discard_trailer` 靜默放行提前 EOF**：當 `bool(getattr(resp, "chunked", False))` 為真時，不再呼叫 `resp.read1()`，改對 `resp.fp` 直接執行 `_read_strict_chunked_body`；每次讀寫前後均執行 `_prepare_socket_read_deadline`（動態更新底層 socket `settimeout(rem)`）與 `_check_post_read_deadline`。
  2. **嚴格 Chunk-size、Payload CRLF 與 Trailer 終止空白行檢核**：`chunk-size` 行必須以 `\r\n` 結尾且 `;` 前僅允許純 ASCII 十六進位字元（`0-9a-fA-F`，拒絕 `+`/`-`/`_`）；`chunk_size > 0` 時先檢查 `total_bytes + chunk_size <= _MAX_RESPONSE_BYTES`，再以 `read1`／`read` 讀滿精確位元組與結尾 `\r\n`；`chunk_size == 0` 時逐行讀取 trailer（上限 100 行，每行均須以 `\r\n` 結尾並具合法無空白欄位名與 `:`），若遇到未以 `\r\n` 結尾（含 `0\r\n` 後直接 EOF、`0\r\nX-Test: incomplete` 無 `\r\n` 即 EOF、或有合法 trailer 行但缺最後空白行 `\r\n`）立即拋出 `http.client.IncompleteRead` 並轉為 `ContractViolation`（`retryable=True`），唯有讀到最終空白終止行 `b"\r\n"` 方關閉回應並回傳完整載荷。
- **背景 HTTP Worker 併發上限信號量（收斂 `audit-m5-r4.md` `[領域提醒]`）**：
  1. 於 `HttpChatGateway.__init__` 建立 `self._worker_slots = threading.BoundedSemaphore(32)`（`_MAX_INFLIGHT_ATTEMPT_WORKERS = 32`）；真實時鐘啟動 `System2HttpAttemptWorker` 前以 `acquire(blocking=False)` 非阻塞取得槽位，滿載時立即拋出 `ContractViolation("System 2 HTTP gateway concurrent in-flight worker limit exceeded")`，並由 worker 執行緒 `finally`（或 `worker.start()` 失敗時之外層 `except`）釋放槽位，確保外部 DNS 持續阻塞時背景執行緒嚴格有界。
- **補齊免 `bind()` 沙盒回歸測試**：於 `tests/test_system2_retry.py` 純新增（R5 `+204/-0` 行，累計紅燈至 HEAD `+808/-0` 行）四種 chunked 結尾測試情境（`0\r\n`、`0\r\nX-Test: incomplete`、`0\r\nX-Test: complete-line\r\n` 均拋出 `ContractViolation`，`0\r\nX-Test: complete-line\r\n\r\n` 成功回傳解答，含 `PolicyGenerator` 有界重試恢復與耗盡拒絕）及 32 槽位滿載時第 33 次請求立即拒絕並完整回收執行緒之驗證。
- **延續 R2–R4 已驗證通過之保護**：保留 `Content-Length` 截斷核對、`Transfer-Encoding`／`Content-Length` 標頭衝突拒絕、連線前 DNS／TCP／TLS 共用截止時限中止、4 MiB 上限、內外層 `_parse_finite_float` 與超大整數機率 `OverflowError` 有界重試。

## 2. 已驗證／未驗證
- **已驗證（受測 SHA：`d6e0bdd83345af3d17ae4de596940c1138e597ab`，基準 SHA：`17154ef9544a512ac610d65d0a88ea8b55912fa8`，完整輸出見 `../mcts-dual-system-records/mcts-engine-p3/verify-p5-r5.log`）**：
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /usr/bin/python3 -m unittest tests.test_system2_retry.System2RetryTests.test_slow_drip_socketpair_and_response_size_cap_enforce_deadline -v`（3.9.6，標準沙盒無 `bind()`）→ 通過（1 test OK，0.209s）
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /opt/homebrew/bin/python3 -m unittest tests.test_system2_retry.System2RetryTests.test_slow_drip_socketpair_and_response_size_cap_enforce_deadline -v`（3.15.2，標準沙盒無 `bind()`）→ 通過（1 test OK，0.201s）
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /usr/bin/python3 -m unittest tests.test_system2_retry.System2RetryTests.test_truncated_http_body_and_slow_dns_enforce_contract_in_sandbox -v`（3.9.6，標準沙盒無 `bind()`）→ 通過（1 test OK，0.119s；chunked trailer 四情境與 32-worker 上限探針皆符合預期）
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /opt/homebrew/bin/python3 -m unittest tests.test_system2_retry.System2RetryTests.test_truncated_http_body_and_slow_dns_enforce_contract_in_sandbox -v`（3.15.2，標準沙盒無 `bind()`）→ 通過（1 test OK，0.146s；chunked trailer 四情境與 32-worker 上限探針皆符合預期）
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /usr/bin/python3 -m unittest discover -s tests -p "test_system2_*.py" -v`（3.9.6）→ 通過（8 tests OK，6.461s）
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /opt/homebrew/bin/python3 -m unittest discover -s tests -p "test_system2_*.py" -v`（3.15.2）→ 通過（8 tests OK，6.596s）
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /opt/homebrew/bin/python3 -m unittest discover -s tests -v`（3.15.2 全套 discover）→ 通過（233 tests OK，1006.187s）
  - `PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3 scripts/verify_bdd_trace.py --root .`（3.9.6）→ 通過（`PASS: verify_bdd_trace (0 findings)`）
  - `PYTHONDONTWRITEBYTECODE=1 /opt/homebrew/bin/python3 scripts/verify_bdd_trace.py --root .`（3.15.2）→ 通過（`PASS: verify_bdd_trace (0 findings)`）
  - `PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3 scripts/verify_arch.py --all --require-clean-git --root .`（3.9.6）→ 通過（`PASS`）
  - `PYTHONDONTWRITEBYTECODE=1 /opt/homebrew/bin/python3 scripts/verify_arch.py --all --require-clean-git --root .`（3.15.2）→ 通過（`PASS`）
  - `ac_trace.py --run ... --red-evidence ../mcts-dual-system-records/mcts-engine-p3/red-p3.md ../mcts-dual-system-records/mcts-engine-p3/red-p4.md ../mcts-dual-system-records/mcts-engine-p3/red-p5.md --report ../mcts-dual-system-records/mcts-engine-p3/acceptance-run-p5.md` → 通過（exit 0，`結論：通過`，HEAD `d6e0bdd83345af3d17ae4de596940c1138e597ab`，必驗 4/4 通過，`MCTSP3_S05_1`–`MCTSP3_S07_2` 皆通過）
- **未驗證**：
  - `S08`–`S18` 後續里程碑案例 → 原因：已列入 `acceptance-approval-v1.md` 核准延後項目，屬 M6–M11 範圍。

## 3. 下一步
1. 整合者將 `workflow-records` 紀錄分支更新之 `verify-p5-r5.log`、`acceptance-run-p5.md`、`handoff-p5.md` 提交並推送後，依基準 `17154ef9544a512ac610d65d0a88ea8b55912fa8` 與最新受審 SHA `d6e0bdd83345af3d17ae4de596940c1138e597ab` 啟動 R5 審查確認。
2. 審查通過後依 4.5／4.6 squash 合併回 `feat/mcts-engine-p3` 並推進 M6（`p6`）。

## 4. 環境設定（嚴禁寫入密碼或 Token）
- 需準備 Python 3.9（`/usr/bin/python3`）與 Python 3.15（`/opt/homebrew/bin/python3`），執行時需設定 `PYTHONDONTWRITEBYTECODE=1` 與 `PYTHONPATH=src`；`LocalChatServer` 測試需本機 `127.0.0.1` loopback socket 權限，而 `test_slow_drip_socketpair_and_response_size_cap_enforce_deadline` 與 `test_truncated_http_body_and_slow_dns_enforce_contract_in_sandbox` 可於無網路／無 `bind()` 沙盒內直接執行。
