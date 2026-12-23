# 交接紀錄：mcts-engine-p3-p5

- **一句話結論**：待審查（分支 `feat/mcts-engine-p3-p5` 已完成 R4 截斷 HTTP 回應主體長度核對與連線建立前 DNS／TCP／TLS 共用截止時限強制中止兩項修復、雙版本 8 項 `test_system2_*.py`、兩支免 `bind()` 沙盒回歸測試、Python 3.15.2 全倉 233 項 discover 及完整 `ac_trace.py --run` 驗收；最新受審 SHA：`b28bcf0658f45c5719b7d9eef89d1d514e1d1b6e`，R2 行為紅燈 SHA：`d7e8f6774955d816c6196081a74ca2996edad135`）
- **關鍵事實（最多 5 行）**：
  1. 僅異動 M5 允許之 6 檔：`src/mcts_engine/local_llm_server.py`、`src/mcts_engine/system2_gateway.py`、`tests/test_system2_policy.py`、`tests/test_system2_retry.py`、`tests/test_system2_executor.py`、`docs/acceptance/mcts-engine-p3.tests.md`；`git merge-base --is-ancestor d7e8f6774955d816c6196081a74ca2996edad135 HEAD` 成立，紅燈至 HEAD 之 `tests/` 僅純新增 `tests/test_system2_retry.py`（`+604/-0` 行，零削弱既有斷言，零 `setattr` 等動態變異呼叫）。
  2. 完成 R4 兩項邊界修復：(a) 新增 `_validate_response_framing` 拒絕 `Transfer-Encoding` 與 `Content-Length` 衝突、非法或不一致 `Content-Length` 及超限宣告，並於讀取迴圈 EOF 前核對 `resp.length`、`declared_len`、`chunked` 終止 chunk 與 `IncompleteRead`，攔截截斷回應（`PolicyGenerator` 於 `max_retries` 與共用時限內可有界重試，`FinalExecutor` 直接 `fail-closed`）；(b) `_TrackedHTTPConnection`／`_TrackedHTTPSConnection` 於 `socket.connect` 與 TLS `wrap_socket` 前即向 `_WatchdogContext` 註冊底層 socket，且真實時鐘下以背景 daemon worker + `done_event.wait(rem_wait)` 強制約束含 `socket.getaddrinfo` DNS 解析在內之全階段耗時。
  3. 雙版本實測通過：免 `bind()` 沙盒單獨測試 `test_slow_drip_socketpair_and_response_size_cap_enforce_deadline`（3.9.6：`0.215s` OK；3.15.2：`0.223s` OK）與 `test_truncated_http_body_and_slow_dns_enforce_contract_in_sandbox`（3.9.6：`0.111s` OK；3.15.2：`0.140s` OK；`wait=0.30s`、`budget=0.03s` 慢速 DNS 單次探針耗時 3.9.6 `0.0412s`／3.15.2 `0.0500s`，`dns_calls=1` 且零殘留執行緒）、`test_system2_*.py`（3.9.6：8 tests OK，`6.446s`；3.15.2：8 tests OK，`6.614s`）、Python 3.15.2 全倉 discover（233 tests OK，`943.373s`）及雙版本 `verify_bdd_trace.py`（0 findings）、`verify_arch.py --all --require-clean-git`（PASS），完整輸出見 `../mcts-dual-system-records/mcts-engine-p3/verify-p5-r4.log`。
  4. 完整 `ac_trace.py --run`（累計 `red-p3.md`、`red-p4.md`、`red-p5.md`）更新 `../mcts-dual-system-records/mcts-engine-p3/acceptance-run-p5.md`（exit `0`，`結論：通過`，HEAD `b28bcf0658f45c5719b7d9eef89d1d514e1d1b6e`，必驗 4/4 通過，`MCTSP3_S05_1`–`MCTSP3_S07_2` 皆通過）。
  5. 已知環境限制與風險：已線性追加於 `5803943843be0178e50495f6a05defbaec9b5f62` 之上並推送 `b28bcf0658f45c5719b7d9eef89d1d514e1d1b6e` 至 `origin/feat/mcts-engine-p3-p5`，工作樹完全乾淨；若審查／審計沙盒禁止 `127.0.0.1` TCP `bind()`，可直接執行 `test_slow_drip_socketpair_and_response_size_cap_enforce_deadline` 與 `test_truncated_http_body_and_slow_dns_enforce_contract_in_sandbox` 兩支免 `bind()` 測試獨立驗證慢速串流、4 MiB 上限、截斷回應與慢速 DNS 截止契約（exit `0`）。

- **目前狀態**：待審查（分支：`feat/mcts-engine-p3-p5`，最新受審 SHA：`b28bcf0658f45c5719b7d9eef89d1d514e1d1b6e`，R2 行為紅燈 SHA：`d7e8f6774955d816c6196081a74ca2996edad135`，R1 歷史紅燈備份 `../mcts-dual-system-records/mcts-engine-p3/red-p5-r1.md`）
- **基準起點**：`mcts-engine-p3-base-v5`（`17154ef9544a512ac610d65d0a88ea8b55912fa8`）
- **相關連結**：規劃書 `mcts-engine-p3-plan-v1` ｜ 票單 `mcts-engine-p3-plan-v1` ｜ R2 紅燈證據 `../mcts-dual-system-records/mcts-engine-p3/red-p5.md`（R1 歷史備份 `../mcts-dual-system-records/mcts-engine-p3/red-p5-r1.md`）｜ R4 驗證 log `../mcts-dual-system-records/mcts-engine-p3/verify-p5-r4.log`（R3 驗證 log `../mcts-dual-system-records/mcts-engine-p3/verify-p5-r3.log`）｜ 階段完整驗收報告 `../mcts-dual-system-records/mcts-engine-p3/acceptance-run-p5.md`

## 1. 已做的決定
- **HTTP 回應長度核對與截斷主體攔截（解決 `review-p5-r3.md` 阻塞 1）**：
  1. **標頭與 framing 嚴格檢核**：新增 `_validate_response_framing(resp)`，於 HTTP `status == 200` 後立即檢查 `resp.headers`（或 `resp.info()`）：同時存在 `Transfer-Encoding` 與 `Content-Length`（RFC 9112 §6.3 標頭衝突）、非 `chunked` 之未知 `Transfer-Encoding`、非純 ASCII 數字或多筆不一致之 `Content-Length` 一律立即中止底層 socket 並拋出 `ContractViolation`；宣告 `Content-Length > _MAX_RESPONSE_BYTES` 時亦立即中止 socket 並拋出超限 `ContractViolation`。
  2. **EOF 前完整性核對與 `IncompleteRead` 轉譯**：於讀取迴圈收到空位元組（`if not chunk:`）且確認非超時後，依序檢查 `resp.length > 0`、`declared_len != total_bytes`，以及 `chunked` 模式下 `chunk_left`／`resp.fp` 未收齊結尾 `0\r\n\r\n` 的情況，連同 `http.client.IncompleteRead` 一律拒絕（不接受部分合法 JSON 片段）；`PolicyGenerator` 對未超時之截斷回應可在 `max_retries` 與共用截止時限內執行有界重試，`FinalExecutor` 直接 `fail-closed`。
- **連線建立前（含 DNS `socket.getaddrinfo`、TCP `connect`、TLS 交握）共用截止時限強制中斷（解決 `audit-m5-r3` 阻塞 1）**：
  1. **連線建立前即註冊 Socket**：改寫 `_TrackedHTTPConnection.connect()` 手動呼叫 `socket.getaddrinfo`，建立每個候選 `socket.socket` 後於呼叫 `sock.connect(sa)` **之前**立即呼叫 `_register_active_socket(sock)`；`_TrackedHTTPSConnection.connect()` 先建立並註冊底層 TCP socket，再進行 `wrap_socket` TLS 交握並註冊 `SSLSocket`（異常時立即關閉底層 socket 防孤兒連線）。
  2. **真實時鐘背景 daemon worker + `done_event.wait(rem_wait)`**：將單次 HTTP 請求與回應讀取抽為 `_execute_single_http_attempt`；注入假時鐘時維持當前執行緒同步執行（100% 決定性），真實單調時鐘（`time.monotonic`）時啟動 `System2HttpAttemptWorker` daemon 執行緒並以 `done_event.wait(timeout=rem_wait)` 約束含 `socket.getaddrinfo` 在內之全階段耗時；逾時立即呼叫 `watchdog_ctx.fire()` 關閉所有已註冊 socket（若有已註冊 socket 則 `worker.join(0.05)` 瞬間回收執行緒，若卡在無 socket 之 `getaddrinfo` 則僅短暫 join `min(0.02, max(0.005, req_timeout * 0.25))` 即準時拋出超時 `ContractViolation`），完成時 `worker.join(1.0)` 確保零殘留執行緒。
- **補齊免 `bind()` 沙盒回歸測試**：於 `tests/test_system2_retry.py` 純新增（`+305/-0` 行）`test_truncated_http_body_and_slow_dns_enforce_contract_in_sandbox` 並於 `test_MCTSP3_S06_2_fails_closed_on_retry_exhaustion_or_shared_deadline_depletion` 同步呼叫，涵蓋 `Content-Length` 截斷合法 JSON（`FinalExecutor` 拒絕、`PolicyGenerator` 第 1 次截斷第 2 次恢復與連續兩次截斷失敗）、`Transfer-Encoding: chunked` 缺 `0\r\n\r\n` 截斷與完整對照、標頭衝突拒絕，以及 `socket.getaddrinfo` 慢速 DNS（`0.30s` wait、`timeout=0.03`、`max_retries=1`）於 `< 0.12s` 內準時中止且不重試（`dns_calls == 1`）、例外零憑證洩漏與零殘留執行緒。
- **延續 R2／R3 已驗證通過之保護**：保留 `opener` 依賴注入、`read1` 慢速逐位元組截止保護、4 MiB 邊界、內外層 `_parse_finite_float` 拒絕非有限數與超大整數機率 `OverflowError` 有界重試。

## 2. 已驗證／未驗證
- **已驗證（受測 SHA：`b28bcf0658f45c5719b7d9eef89d1d514e1d1b6e`，基準 SHA：`17154ef9544a512ac610d65d0a88ea8b55912fa8`，完整輸出見 `../mcts-dual-system-records/mcts-engine-p3/verify-p5-r4.log`）**：
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /usr/bin/python3 -m unittest tests.test_system2_retry.System2RetryTests.test_slow_drip_socketpair_and_response_size_cap_enforce_deadline -v`（3.9.6，標準沙盒無 `bind()`）→ 通過（1 test OK，0.215s）
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /opt/homebrew/bin/python3 -m unittest tests.test_system2_retry.System2RetryTests.test_slow_drip_socketpair_and_response_size_cap_enforce_deadline -v`（3.15.2，標準沙盒無 `bind()`）→ 通過（1 test OK，0.223s）
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /usr/bin/python3 -m unittest tests.test_system2_retry.System2RetryTests.test_truncated_http_body_and_slow_dns_enforce_contract_in_sandbox -v`（3.9.6，標準沙盒無 `bind()`）→ 通過（1 test OK，0.111s；單次 `wait=0.30s, budget=0.03s` slow DNS 探針 `0.0412s`、`dns_calls=1`）
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /opt/homebrew/bin/python3 -m unittest tests.test_system2_retry.System2RetryTests.test_truncated_http_body_and_slow_dns_enforce_contract_in_sandbox -v`（3.15.2，標準沙盒無 `bind()`）→ 通過（1 test OK，0.140s；單次 `wait=0.30s, budget=0.03s` slow DNS 探針 `0.0500s`、`dns_calls=1`）
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /usr/bin/python3 -m unittest discover -s tests -p "test_system2_*.py" -v`（3.9.6）→ 通過（8 tests OK，6.446s）
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /opt/homebrew/bin/python3 -m unittest discover -s tests -p "test_system2_*.py" -v`（3.15.2）→ 通過（8 tests OK，6.614s）
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /opt/homebrew/bin/python3 -m unittest discover -s tests -v`（3.15.2 全套 discover）→ 通過（233 tests OK，943.373s）
  - `PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3 scripts/verify_bdd_trace.py --root .`（3.9.6）→ 通過（`PASS: verify_bdd_trace (0 findings)`）
  - `PYTHONDONTWRITEBYTECODE=1 /opt/homebrew/bin/python3 scripts/verify_bdd_trace.py --root .`（3.15.2）→ 通過（`PASS: verify_bdd_trace (0 findings)`）
  - `PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3 scripts/verify_arch.py --all --require-clean-git --root .`（3.9.6）→ 通過（`PASS`）
  - `PYTHONDONTWRITEBYTECODE=1 /opt/homebrew/bin/python3 scripts/verify_arch.py --all --require-clean-git --root .`（3.15.2）→ 通過（`PASS`）
  - `ac_trace.py --run ... --red-evidence ../mcts-dual-system-records/mcts-engine-p3/red-p3.md ../mcts-dual-system-records/mcts-engine-p3/red-p4.md ../mcts-dual-system-records/mcts-engine-p3/red-p5.md --report ../mcts-dual-system-records/mcts-engine-p3/acceptance-run-p5.md` → 通過（exit 0，`結論：通過`，HEAD `b28bcf0658f45c5719b7d9eef89d1d514e1d1b6e`，必驗 4/4 通過，`MCTSP3_S05_1`–`MCTSP3_S07_2` 皆通過）
- **未驗證**：
  - `S08`–`S18` 後續里程碑案例 → 原因：已列入 `acceptance-approval-v1.md` 核准延後項目，屬 M6–M11 範圍。

## 3. 下一步
1. 整合者將 `workflow-records` 紀錄分支更新之 `verify-p5-r4.log`、`acceptance-run-p5.md`、`handoff-p5.md` 提交並推送後，依基準 `17154ef9544a512ac610d65d0a88ea8b55912fa8` 與最新受審 SHA `b28bcf0658f45c5719b7d9eef89d1d514e1d1b6e` 啟動 R4 審查與審計。
2. 審查與審計通過後依 4.5／4.6 squash 合併回 `feat/mcts-engine-p3` 並推進 M6（`p6`）。

## 4. 環境設定（嚴禁寫入密碼或 Token）
- 需準備 Python 3.9（`/usr/bin/python3`）與 Python 3.15（`/opt/homebrew/bin/python3`），執行時需設定 `PYTHONDONTWRITEBYTECODE=1` 與 `PYTHONPATH=src`；`LocalChatServer` 測試需本機 `127.0.0.1` loopback socket 權限，而 `test_slow_drip_socketpair_and_response_size_cap_enforce_deadline` 與 `test_truncated_http_body_and_slow_dns_enforce_contract_in_sandbox` 可於無網路／無 `bind()` 沙盒內直接執行。
