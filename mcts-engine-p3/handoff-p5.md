# 交接紀錄：mcts-engine-p3-p5

- **一句話結論**：待審查（分支 `feat/mcts-engine-p3-p5` 已完成 M5 實作與雙版本 `test_system2_*.py`、Python 3.15.2 全套 discover 及 `ac_trace.py --run` 驗收；最新受審 SHA：`58f217ae98a020295b4da042d4d8da6ff6298fd1`，紅燈 SHA：`014efebbedf107eb2985de15c9077b4d5cc73d44`）
- **關鍵事實（最多 5 行）**：
  1. 僅異動 M5 允許之 6 檔：`src/mcts_engine/local_llm_server.py`、`src/mcts_engine/system2_gateway.py`、`tests/test_system2_policy.py`、`tests/test_system2_retry.py`、`tests/test_system2_executor.py`、`docs/acceptance/mcts-engine-p3.tests.md`（追加 S05–S07 六列），`git merge-base --is-ancestor 014efebbedf107eb2985de15c9077b4d5cc73d44 HEAD` 成立。
  2. 雙版本 `test_system2_*.py`（3.9.6：6 tests OK，4.274s；3.15.2：6 tests OK，4.372s）、Python 3.15.2 全套 discover（231 tests OK，928.887s）及雙版本 `verify_bdd_trace.py`（0 findings）、`verify_arch.py --all --require-clean-git`（PASS）皆已存入 `../mcts-dual-system-records/mcts-engine-p3/verify-p5-r1.log`。
  3. `ac_trace.py --red` 產生 `../mcts-dual-system-records/mcts-engine-p3/red-p5.md`（`結論：通過`）；完整 `ac_trace.py --run`（累計 `red-p3.md`、`red-p4.md`、`red-p5.md`）產生 `../mcts-dual-system-records/mcts-engine-p3/acceptance-run-p5.md`（`結論：通過`，必驗 4/4 通過，`MCTSP3_S05_1`–`MCTSP3_S07_2` 皆通過）。
  4. 嚴格遵守 Clean Architecture 單向依賴與公開邊界：`local_llm_server.py` 僅依賴標準函式庫與 `errors`，`system2_gateway.py` 僅依賴標準函式庫與 `errors`/`models`/`generators`（未跨通道匯入 `transport`/`local_server`/`engine`），且 `git status --porcelain --untracked-files=all` 完全空白。
  5. 阻塞風險：無（已推送 `58f217ae98a020295b4da042d4d8da6ff6298fd1` 至 `origin/feat/mcts-engine-p3-p5`）。

- **目前狀態**：待審查（分支：`feat/mcts-engine-p3-p5`，最新受審 SHA：`58f217ae98a020295b4da042d4d8da6ff6298fd1`，紅燈 SHA：`014efebbedf107eb2985de15c9077b4d5cc73d44`）
- **基準起點**：`mcts-engine-p3-base-v5`（`17154ef9544a512ac610d65d0a88ea8b55912fa8`）
- **相關連結**：規劃書 `mcts-engine-p3-plan-v1` ｜ 票單 `mcts-engine-p3-plan-v1` ｜ 紅燈證據 `../mcts-dual-system-records/mcts-engine-p3/red-p5.md` ｜ 驗證 log `../mcts-dual-system-records/mcts-engine-p3/verify-p5-r1.log` ｜ 階段完整驗收報告 `../mcts-dual-system-records/mcts-engine-p3/acceptance-run-p5.md`

## 1. 已做的決定
- **`LocalChatServer` 獨立迴環伺服器與零殘留回收**：於 `src/mcts_engine/local_llm_server.py` 實作僅綁定 `127.0.0.1` 的 `POST /v1/chat/completions` 測試伺服器（其他路徑回 `404`、非 POST 回 `405`），透過 `_LoopbackChatHTTPServer` 追蹤全部 daemon worker threads 與連線集合，於冪等 `stop()` 喚醒所有延遲事件、關閉連線、`shutdown()`、`server_close()` 並 join 伺服器與全數 worker 執行緒，確保零殘留執行緒且標頭快照僅存記憶體。
- **`HttpChatGateway` 傳輸安全與動態環境變數憑證隔離**：於 `src/mcts_engine/system2_gateway.py` 實作 `HttpChatGateway`（不匯入 `transport.py`），拒絕帳密／query／fragment／非預期路徑，非 `127.0.0.1` 主機強制要求 `https` 與 `allow_remote=True`，使用 `ProxyHandler({})` 與 `_NoRedirectHandler` 攔截 3xx 重導向，並以 `parse_constant=_reject_nonfinite` 拒絕 `NaN`/`Infinity`。憑證僅於每次發送前動態讀取 `os.environ.get(api_key_env)`（遠端缺失即 `fail-closed`），絕不儲存於 `self`，`__repr__` 僅印環境變數名稱，且所有 `ContractViolation` 訊息皆經 `_redact_credential` 遮罩以確保零洩漏。
- **`HttpPolicyGenerator`（`PolicyGenerator`）與 `HttpFinalExecutor`（`FinalExecutor`）**：高溫 `HttpPolicyGenerator` 支援選填 `timeout` keyword，於單次呼叫建立共用 `call_deadline = clock() + eff_timeout`，僅當 `200` 回應的 `message.content` 結構化解析或 `validate_candidate_sequence` 失敗且尚未達 `max_retries` 與剩餘時限 `> 0.0` 時才重試，否則立即 `fail-closed` 拋 `ContractViolation`（HTTP 3xx/4xx/5xx、逾時與外層 JSON 錯誤不重試）。低溫 `HttpFinalExecutor` 傳入黃金軌跡與終端狀態快照，遇空字串或純空白回應直接 `fail-closed`。
- **紅燈測試獨立隔離修正**：紅燈 commit `014efebbedf107eb2985de15c9077b4d5cc73d44` 後僅對 `tests/test_system2_policy.py`（將 `S05_2` 的 `gateway` 設為 `max_retries=0` 以避免內層 `Infinity` 觸發重試改變預期請求計數）與 `tests/test_system2_retry.py`（將 `S06_2` 三個子情境拆為各自獨立的 `LocalChatServer` 上下文避免未消費佇列互相干擾）進行隔離強化，未削弱任何斷言。

## 2. 已驗證／未驗證
- **已驗證（受測 SHA：`58f217ae98a020295b4da042d4d8da6ff6298fd1`，基準 SHA：`17154ef9544a512ac610d65d0a88ea8b55912fa8`，完整輸出見 `../mcts-dual-system-records/mcts-engine-p3/verify-p5-r1.log`）**：
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /usr/bin/python3 -m unittest discover -s tests -p "test_system2_*.py" -v`（3.9.6）→ 通過（6 tests OK，4.274s）
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /opt/homebrew/bin/python3 -m unittest discover -s tests -p "test_system2_*.py" -v`（3.15.2）→ 通過（6 tests OK，4.372s）
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /opt/homebrew/bin/python3 -m unittest discover -s tests -v`（3.15.2 全套 discover）→ 通過（231 tests OK，928.887s）
  - `PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3 scripts/verify_bdd_trace.py --root .`（3.9.6）→ 通過（`PASS: verify_bdd_trace (0 findings)`）
  - `PYTHONDONTWRITEBYTECODE=1 /opt/homebrew/bin/python3 scripts/verify_bdd_trace.py --root .`（3.15.2）→ 通過（`PASS: verify_bdd_trace (0 findings)`）
  - `PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3 scripts/verify_arch.py --all --require-clean-git --root .`（3.9.6）→ 通過（`PASS`）
  - `PYTHONDONTWRITEBYTECODE=1 /opt/homebrew/bin/python3 scripts/verify_arch.py --all --require-clean-git --root .`（3.15.2）→ 通過（`PASS`）
  - `ac_trace.py --red MCTSP3_S05_1 MCTSP3_S05_2 MCTSP3_S06_1 MCTSP3_S06_2 MCTSP3_S07_1 MCTSP3_S07_2 --phase mcts-engine-p3-p5 ... --report ../mcts-dual-system-records/mcts-engine-p3/red-p5.md` → 通過（exit 0，紅燈 SHA `014efebbedf107eb2985de15c9077b4d5cc73d44`）
  - `ac_trace.py --run ... --red-evidence ../mcts-dual-system-records/mcts-engine-p3/red-p3.md --red-evidence ../mcts-dual-system-records/mcts-engine-p3/red-p4.md --red-evidence ../mcts-dual-system-records/mcts-engine-p3/red-p5.md --report ../mcts-dual-system-records/mcts-engine-p3/acceptance-run-p5.md` → 通過（exit 0，`結論：通過`，必驗 4/4 通過，`MCTSP3_S05_1`–`MCTSP3_S07_2` 皆通過）
- **未驗證**：
  - `S08`–`S18` 後續里程碑案例 → 原因：已列入 `acceptance-approval-v1.md` 核准延後項目，屬 M6–M11 範圍。

## 3. 下一步
1. 整合者將 `workflow-records` 紀錄分支新增之 `red-p5.md`、`verify-p5-r1.log`、`acceptance-run-p5.md`、`handoff-p5.md` 提交並推送後，依基準 `17154ef9544a512ac610d65d0a88ea8b55912fa8` 與受審 SHA `58f217ae98a020295b4da042d4d8da6ff6298fd1` 啟動審查與審計。
2. 審查通過後依 4.5／4.6 squash 合併回 `feat/mcts-engine-p3` 並推進 M6（`p6`）。

## 4. 環境設定（嚴禁寫入密碼或 Token）
- 需準備 Python 3.9（`/usr/bin/python3`）與 Python 3.15（`/opt/homebrew/bin/python3`），執行時需設定 `PYTHONDONTWRITEBYTECODE=1` 與 `PYTHONPATH=src`；測試於執行期以 `unittest.mock.patch.dict(os.environ, ...)` 注入動態假憑證並透過 `127.0.0.1` 本地 `LocalChatServer` 執行，無需真實遠端金鑰。
