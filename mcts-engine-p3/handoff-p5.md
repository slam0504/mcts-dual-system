# 交接紀錄：mcts-engine-p3-p5

- **一句話結論**：待審查（分支 `feat/mcts-engine-p3-p5` 已完成 R3 慢速逐位元組傳送（slow-drip stream）讀取截止修復與 4 MiB 回應上限邊界測試、雙版本 `test_system2_*.py`、無需 `bind()` 之 `socketpair` 慢速傳送測試、Python 3.15.2 全套 232 項 discover 及完整 `ac_trace.py --run` 驗收；最新受審 SHA：`5803943843be0178e50495f6a05defbaec9b5f62`，R2 行為紅燈 SHA：`d7e8f6774955d816c6196081a74ca2996edad135`）
- **關鍵事實（最多 5 行）**：
  1. 僅異動 M5 允許之 6 檔：`src/mcts_engine/local_llm_server.py`、`src/mcts_engine/system2_gateway.py`、`tests/test_system2_policy.py`、`tests/test_system2_retry.py`、`tests/test_system2_executor.py`、`docs/acceptance/mcts-engine-p3.tests.md`；`git merge-base --is-ancestor d7e8f6774955d816c6196081a74ca2996edad135 HEAD` 成立，紅燈至 HEAD 之 `tests/` 僅純新增 `tests/test_system2_retry.py`（`+299/-0` 行，零削弱既有斷言，零 `setattr` 等動態變異呼叫）。
  2. 完成 R3 唯一阻塞修復（慢速逐位元組傳送截止保護）與 4 MiB 邊界測試：(a) `HttpChatGateway.__init__` 新增選填 `opener` 依賴注入；(b) 讀取迴圈改用單次底層讀取 `resp.read1(65536)`、每次迭代前動態收緊底層 socket `settimeout(rem)` 並於 EOF 前檢查超時／watchdog 狀態；(c) 真實時鐘下啟用可取消 `threading.Timer` watchdog（同時追蹤內建 `_TrackedHTTPConnection`／`_TrackedHTTPSConnection` 與回應底層 socket，到點執行 `shutdown(SHUT_RDWR)` 與 `close()` 中斷慢速 header／`chunked` 行／主體讀取，並於 `finally` 無條件 `cancel()` + `join(1.0)` 確保零殘留執行緒）。
  3. 雙版本實測通過：`test_system2_*.py`（3.9.6：7 tests OK，6.240s；3.15.2：7 tests OK，6.404s）、無需 `bind()` 之 `socketpair` 單獨測試 `test_slow_drip_socketpair_and_response_size_cap_enforce_deadline`（3.9.6：0.224s OK；3.15.2：0.211s OK；`budget=0.05s` 下 `Content-Length` 60B slow-drip 耗時 3.9.6 `0.0528s`／3.15.2 `0.0513s`、`chunked` 50B slow-drip 耗時 3.9.6 `0.0604s`／3.15.2 `0.0571s`，皆遠小於 `0.16s`、請求數 1 且零殘留執行緒）、Python 3.15.2 全倉 discover（232 tests OK，934.924s）及雙版本 `verify_bdd_trace.py`（0 findings）、`verify_arch.py --all --require-clean-git`（PASS），完整輸出見 `../mcts-dual-system-records/mcts-engine-p3/verify-p5-r3.log`。
  4. 完整 `ac_trace.py --run`（累計 `red-p3.md`、`red-p4.md`、`red-p5.md`）更新 `../mcts-dual-system-records/mcts-engine-p3/acceptance-run-p5.md`（exit `0`，`結論：通過`，HEAD `5803943843be0178e50495f6a05defbaec9b5f62`，必驗 4/4 通過，`MCTSP3_S05_1`–`MCTSP3_S07_2` 皆通過）。
  5. 已知環境限制與風險：已線性追加於 `730f5fd6aea8f76f57ace1ceaf7471bd670d6800` 之上並推送 `5803943843be0178e50495f6a05defbaec9b5f62` 至 `origin/feat/mcts-engine-p3-p5`，工作樹完全乾淨；若審查沙盒禁止 `127.0.0.1` TCP `bind()`，可直接執行基於 `socket.socketpair()` 的 `test_slow_drip_socketpair_and_response_size_cap_enforce_deadline` 於唯讀沙盒內獨立驗證慢速傳送截止與 4 MiB 邊界（exit `0`）。

- **目前狀態**：待審查（分支：`feat/mcts-engine-p3-p5`，最新受審 SHA：`5803943843be0178e50495f6a05defbaec9b5f62`，R2 行為紅燈 SHA：`d7e8f6774955d816c6196081a74ca2996edad135`，R1 歷史紅燈備份 `../mcts-dual-system-records/mcts-engine-p3/red-p5-r1.md`）
- **基準起點**：`mcts-engine-p3-base-v5`（`17154ef9544a512ac610d65d0a88ea8b55912fa8`）
- **相關連結**：規劃書 `mcts-engine-p3-plan-v1` ｜ 票單 `mcts-engine-p3-plan-v1` ｜ R2 紅燈證據 `../mcts-dual-system-records/mcts-engine-p3/red-p5.md`（R1 歷史備份 `../mcts-dual-system-records/mcts-engine-p3/red-p5-r1.md`）｜ R3 驗證 log `../mcts-dual-system-records/mcts-engine-p3/verify-p5-r3.log`（R2 驗證 log `../mcts-dual-system-records/mcts-engine-p3/verify-p5-r2.log`）｜ 階段完整驗收報告 `../mcts-dual-system-records/mcts-engine-p3/acceptance-run-p5.md`

## 1. 已做的決定
- **三層慢速逐位元組傳送截止保護（解決 `review-p5-r2` 阻塞 1、`audit-m5-r2` 阻塞 1）**：
  1. **選填 `opener` 依賴注入**：於 `HttpChatGateway.__init__` 新增選填 keyword 參數 `opener: Optional[Any] = None`（驗證具備可呼叫 `open` 方法，否則拋 `ContractViolation`），使測試可注入基於 `socket.socketpair()` 與真實 `http.client.HTTPResponse` 之 opener，免除 `setattr` 與 `127.0.0.1` `bind()`。
  2. **`read1` 單次底層讀取與動態收緊 socket timeout**：新增 `_extract_response_sockets` 擷取回應與 `fp`/`fp.raw` 底層 socket；迴圈每次讀取前計算 `rem = req_deadline - self._clock()` 並呼叫 `sock.settimeout(rem)`，優先呼叫 `resp.read1(_READ_CHUNK_SIZE)` 確保單次 `recv()` 返回即重算剩餘時限；收到空位元組（EOF）前強制檢查 `watchdog_ctx.fired.is_set()` 與 `req_deadline`，防止 `shutdown(SHUT_RDWR)` 觸發之提早 EOF 被誤判為正常結束。
  3. **真實時鐘可取消 Watchdog Timer 與零殘留執行緒回收**：內建 opener 透過 `_TrackedHTTPConnection`／`_TrackedHTTPSConnection` 於 `connect()` 登記底層 socket，`opener.open()` 返回後亦將 `_extract_response_sockets(resp)` 納入同一 `_WatchdogContext`；當 `clock is time.monotonic` 時啟動 daemon `threading.Timer(req_timeout, watchdog_ctx.fire)`，到點設定 `fired` 並對追蹤 socket 執行 `shutdown(socket.SHUT_RDWR)` 與 `close()` 中斷慢速 header、`Transfer-Encoding: chunked` chunk-size `readline()` 或主體讀取；最外層 `finally` 無條件執行 `watchdog.cancel()` 與 `watchdog.join(timeout=1.0)` 及 `resp.close()`，確保零殘留執行緒。
- **補齊 `socketpair` 慢速傳送與 4 MiB 回應上限邊界測試（回應 `review-p5-r2`、`audit-m5-r2` 阻塞 1 與建議項）**：於 `tests/test_system2_retry.py` 在不削弱任何既有斷言（`+299/-0` 行）的前提下，新增 `test_slow_drip_socketpair_and_response_size_cap_enforce_deadline` 並於 `test_MCTSP3_S06_2_fails_closed_on_retry_exhaustion_or_shared_deadline_depletion` 呼叫同一驗證輔助方法，涵蓋 `Content-Length` 慢速逐位元組（`PolicyGenerator` 與 `FinalExecutor`）、`Transfer-Encoding: chunked` chunk-size 行慢速逐位元組，以及 `_MAX_RESPONSE_BYTES`（`4 MiB` 精確通過與 `4 MiB + 1` fail-closed 拒絕）邊界驗證。
- **延續 R2 已驗證通過之四項保護**：保留完成前共用截止時限檢查、內外層 `_parse_finite_float` 拒絕 `1e999`/`-1e999`、`float(probability)` `OverflowError` 轉譯為 `ContractViolation` 有界重試，以及 R2 行為斷言紅燈基線 `d7e8f6774955d816c6196081a74ca2996edad135`。

## 2. 已驗證／未驗證
- **已驗證（受測 SHA：`5803943843be0178e50495f6a05defbaec9b5f62`，基準 SHA：`17154ef9544a512ac610d65d0a88ea8b55912fa8`，完整輸出見 `../mcts-dual-system-records/mcts-engine-p3/verify-p5-r3.log`）**：
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /usr/bin/python3 -m unittest tests.test_system2_retry.System2RetryTests.test_slow_drip_socketpair_and_response_size_cap_enforce_deadline -v`（3.9.6，標準沙盒無 `bind()`）→ 通過（1 test OK，0.224s；單筆 `budget=0.05s` 探針：`Content-Length` slow-drip `0.0528s`、`chunked` slow-drip `0.0604s`，requests=1）
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /opt/homebrew/bin/python3 -m unittest tests.test_system2_retry.System2RetryTests.test_slow_drip_socketpair_and_response_size_cap_enforce_deadline -v`（3.15.2，標準沙盒無 `bind()`）→ 通過（1 test OK，0.211s；單筆 `budget=0.05s` 探針：`Content-Length` slow-drip `0.0513s`、`chunked` slow-drip `0.0571s`，requests=1）
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /usr/bin/python3 -m unittest discover -s tests -p "test_system2_*.py" -v`（3.9.6）→ 通過（7 tests OK，6.240s）
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /opt/homebrew/bin/python3 -m unittest discover -s tests -p "test_system2_*.py" -v`（3.15.2）→ 通過（7 tests OK，6.404s）
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /opt/homebrew/bin/python3 -m unittest discover -s tests -v`（3.15.2 全套 discover）→ 通過（232 tests OK，934.924s）
  - `PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3 scripts/verify_bdd_trace.py --root .`（3.9.6）→ 通過（`PASS: verify_bdd_trace (0 findings)`）
  - `PYTHONDONTWRITEBYTECODE=1 /opt/homebrew/bin/python3 scripts/verify_bdd_trace.py --root .`（3.15.2）→ 通過（`PASS: verify_bdd_trace (0 findings)`）
  - `PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3 scripts/verify_arch.py --all --require-clean-git --root .`（3.9.6）→ 通過（`PASS`）
  - `PYTHONDONTWRITEBYTECODE=1 /opt/homebrew/bin/python3 scripts/verify_arch.py --all --require-clean-git --root .`（3.15.2）→ 通過（`PASS`）
  - `ac_trace.py --run ... --red-evidence ../mcts-dual-system-records/mcts-engine-p3/red-p3.md ../mcts-dual-system-records/mcts-engine-p3/red-p4.md ../mcts-dual-system-records/mcts-engine-p3/red-p5.md --report ../mcts-dual-system-records/mcts-engine-p3/acceptance-run-p5.md` → 通過（exit 0，`結論：通過`，HEAD `5803943843be0178e50495f6a05defbaec9b5f62`，必驗 4/4 通過，`MCTSP3_S05_1`–`MCTSP3_S07_2` 皆通過）
- **未驗證**：
  - `S08`–`S18` 後續里程碑案例 → 原因：已列入 `acceptance-approval-v1.md` 核准延後項目，屬 M6–M11 範圍。

## 3. 下一步
1. 整合者將 `workflow-records` 紀錄分支更新之 `verify-p5-r3.log`、`acceptance-run-p5.md`、`handoff-p5.md` 提交並推送後，依基準 `17154ef9544a512ac610d65d0a88ea8b55912fa8` 與最新受審 SHA `5803943843be0178e50495f6a05defbaec9b5f62` 啟動 R3 審查與審計。
2. 審查通過後依 4.5／4.6 squash 合併回 `feat/mcts-engine-p3` 並推進 M6（`p6`）。

## 4. 環境設定（嚴禁寫入密碼或 Token）
- 需準備 Python 3.9（`/usr/bin/python3`）與 Python 3.15（`/opt/homebrew/bin/python3`），執行時需設定 `PYTHONDONTWRITEBYTECODE=1` 與 `PYTHONPATH=src`；`LocalChatServer` 測試需本機 `127.0.0.1` loopback socket 權限，而 `test_slow_drip_socketpair_and_response_size_cap_enforce_deadline` 使用 `socket.socketpair()` 可於無網路／無 `bind()` 沙盒內直接執行。
