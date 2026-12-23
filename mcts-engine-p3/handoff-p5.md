# 交接紀錄：mcts-engine-p3-p5

- **一句話結論**：待審查（分支 `feat/mcts-engine-p3-p5` 已完成 R2 全部 4 項阻塞修復與行為斷言紅燈、雙版本 `test_system2_*.py`、記憶體內探針、Python 3.15.2 全套 discover 及 `ac_trace.py --run` 驗收；最新受審 SHA：`730f5fd6aea8f76f57ace1ceaf7471bd670d6800`，R2 行為紅燈 SHA：`d7e8f6774955d816c6196081a74ca2996edad135`）
- **關鍵事實（最多 5 行）**：
  1. 僅異動 M5 允許之 6 檔：`src/mcts_engine/local_llm_server.py`、`src/mcts_engine/system2_gateway.py`、`tests/test_system2_policy.py`、`tests/test_system2_retry.py`、`tests/test_system2_executor.py`、`docs/acceptance/mcts-engine-p3.tests.md`；`git merge-base --is-ancestor d7e8f6774955d816c6196081a74ca2996edad135 HEAD` 成立且 `git diff d7e8f6774955d816c6196081a74ca2996edad135 HEAD -- tests/` 完全為空。
  2. 完成 R2 四項修復：(a) `HttpChatGateway.chat_completion` 改為 `resp.read(65536)` 有界分段讀取（上限 `_MAX_RESPONSE_BYTES = 4 MiB`）並於每次讀取前後與回傳前檢查 `req_deadline`，`HttpPolicyGenerator.generate_candidates` 與 `HttpFinalExecutor.execute` 亦於成功解析／驗證後、回傳前強制檢查共用截止時限；(b) 內外層 `json.loads` 皆傳入 `parse_constant=_reject_nonfinite, parse_float=_parse_finite_float` 攔截 `1e999`/`-1e999`；(c) `_parse_candidates_content` 捕捉 `float(probability)` 之 `OverflowError` 轉為 `ContractViolation` 納入有界重試；(d) 已將 R1 紅燈報告備份至 `../mcts-dual-system-records/mcts-engine-p3/red-p5-r1.md`，並產出到達行為斷言層級（6 筆皆為 `failure｜AssertionError`，零 `ImportError`）的 R2 `red-p5.md`。
  3. 雙版本 `test_system2_*.py`（3.9.6：6 tests OK，5.787s；3.15.2：6 tests OK，5.936s）、雙版本記憶體內探針（超時成功回應、`1e999`/`-1e999`、`10**400` 重試與耗盡）、Python 3.15.2 全套 discover（231 tests OK，932.428s）及雙版本 `verify_bdd_trace.py`（0 findings）、`verify_arch.py --all --require-clean-git`（PASS）皆已存入 `../mcts-dual-system-records/mcts-engine-p3/verify-p5-r2.log`。
  4. `ac_trace.py --red` 產生 `../mcts-dual-system-records/mcts-engine-p3/red-p5.md`（`結論：通過`，6 筆皆為 `failure｜AssertionError`）；完整 `ac_trace.py --run`（累計 `red-p3.md`、`red-p4.md`、`red-p5.md`）產生 `../mcts-dual-system-records/mcts-engine-p3/acceptance-run-p5.md`（`結論：通過`，必驗 4/4 通過，`MCTSP3_S05_1`–`MCTSP3_S07_2` 皆通過）。
  5. 阻塞風險：無（已線性追加於 `58f217ae98a020295b4da042d4d8da6ff6298fd1` 之上並推送 `730f5fd6aea8f76f57ace1ceaf7471bd670d6800` 至 `origin/feat/mcts-engine-p3-p5`；`git status --porcelain --untracked-files=all` 空白）。

- **目前狀態**：待審查（分支：`feat/mcts-engine-p3-p5`，最新受審 SHA：`730f5fd6aea8f76f57ace1ceaf7471bd670d6800`，R2 行為紅燈 SHA：`d7e8f6774955d816c6196081a74ca2996edad135`，R1 歷史紅燈備份 `../mcts-dual-system-records/mcts-engine-p3/red-p5-r1.md`）
- **基準起點**：`mcts-engine-p3-base-v5`（`17154ef9544a512ac610d65d0a88ea8b55912fa8`）
- **相關連結**：規劃書 `mcts-engine-p3-plan-v1` ｜ 票單 `mcts-engine-p3-plan-v1` ｜ R2 紅燈證據 `../mcts-dual-system-records/mcts-engine-p3/red-p5.md`（R1 歷史備份 `../mcts-dual-system-records/mcts-engine-p3/red-p5-r1.md`）｜ 驗證 log `../mcts-dual-system-records/mcts-engine-p3/verify-p5-r2.log` ｜ 階段完整驗收報告 `../mcts-dual-system-records/mcts-engine-p3/acceptance-run-p5.md`

## 1. 已做的決定
- **完成前共用截止時限與有界分段讀取（解決 `review-p5-r1` 阻塞 1、`audit-m5-r1` 阻塞 1）**：於 `HttpChatGateway.chat_completion` 計算 `req_deadline = self._clock() + req_timeout`，以 `_READ_CHUNK_SIZE = 65536` 迴圈分段讀取回應主體並設 `_MAX_RESPONSE_BYTES = 4 * 1024 * 1024` 上限，每次讀取前後與回傳 `content` 前均檢查 `req_deadline - self._clock() <= 0.0`；`HttpPolicyGenerator.generate_candidates` 於 `_parse_candidates_content` 成功後與 `HttpFinalExecutor.execute` 於 `return content` 前皆再次核對各自呼叫截止時限，超限一律拋出 `ContractViolation`，絕不放行超時結果。
- **拒絕指數溢位非有限浮點數（解決 `review-p5-r1` 阻塞 2）**：新增 `_parse_finite_float` 檢核 `math.isfinite(float(num_str))`，並於 `HttpChatGateway.chat_completion` 外層 `json.loads` 與 `_parse_candidates_content` 內層 `json.loads` 同步傳入 `parse_constant=_reject_nonfinite, parse_float=_parse_finite_float`，全面攔截 `1e999`／`-1e999`。
- **超大整數 `probability` 轉譯為 `ContractViolation` 並納入重試（解決 `review-p5-r1` 阻塞 3、`audit-m5-r1` 阻塞 2）**：於 `_parse_candidates_content` 捕捉 `float(probability)` 的 `OverflowError` 並轉拋 `ContractViolation`，使 400 位整數等溢位機率值在 `HttpPolicyGenerator.generate_candidates` 中依 `max_retries` 觸發有界重試，連續溢位達上限後 `fail-closed` 拋 `ContractViolation`。
- **R2 行為斷言紅燈與測試不變證據（解決 `audit-m5-r1` 阻塞 3）**：保留 R1 `red-p5.md` 為 `red-p5-r1.md`；於 R2 紅燈 Commit `d7e8f6774955d816c6196081a74ca2996edad135` 一次性補齊 `S05_2`（外層與內層 `1e999`/`-1e999`）、`S06_1`/`S06_2`（`10**400` 重試恢復與耗盡、合規回應超時攔截）與 `S07_1`（執行器超時攔截），配合最小行為骨架使 6 筆案例皆跑至斷言並以 `failure｜AssertionError` 失敗（零 `ImportError`）；隨後的綠燈實作 Commit `730f5fd6aea8f76f57ace1ceaf7471bd670d6800` 僅改動 `src/mcts_engine/system2_gateway.py`，`tests/` diff 完全為空。

## 2. 已驗證／未驗證
- **已驗證（受測 SHA：`730f5fd6aea8f76f57ace1ceaf7471bd670d6800`，基準 SHA：`17154ef9544a512ac610d65d0a88ea8b55912fa8`，完整輸出見 `../mcts-dual-system-records/mcts-engine-p3/verify-p5-r2.log`）**：
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /usr/bin/python3 -m unittest discover -s tests -p "test_system2_*.py" -v`（3.9.6）→ 通過（6 tests OK，5.787s）
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /opt/homebrew/bin/python3 -m unittest discover -s tests -p "test_system2_*.py" -v`（3.15.2）→ 通過（6 tests OK，5.936s）
  - 雙版本（3.9.6 與 3.15.2）不依賴 socket bind 之記憶體內探針（超時成功回應、`1e999`／`-1e999`、`10**400` 重試恢復與耗盡）→ 全數通過
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /opt/homebrew/bin/python3 -m unittest discover -s tests -v`（3.15.2 全套 discover）→ 通過（231 tests OK，932.428s）
  - `PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3 scripts/verify_bdd_trace.py --root .`（3.9.6）→ 通過（`PASS: verify_bdd_trace (0 findings)`）
  - `PYTHONDONTWRITEBYTECODE=1 /opt/homebrew/bin/python3 scripts/verify_bdd_trace.py --root .`（3.15.2）→ 通過（`PASS: verify_bdd_trace (0 findings)`）
  - `PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3 scripts/verify_arch.py --all --require-clean-git --root .`（3.9.6）→ 通過（`PASS`）
  - `PYTHONDONTWRITEBYTECODE=1 /opt/homebrew/bin/python3 scripts/verify_arch.py --all --require-clean-git --root .`（3.15.2）→ 通過（`PASS`）
  - `ac_trace.py --red MCTSP3_S05_1 MCTSP3_S05_2 MCTSP3_S06_1 MCTSP3_S06_2 MCTSP3_S07_1 MCTSP3_S07_2 --phase mcts-engine-p3-p5 ... --report ../mcts-dual-system-records/mcts-engine-p3/red-p5.md` → 通過（exit 0，R2 紅燈 SHA `d7e8f6774955d816c6196081a74ca2996edad135`，6 筆皆 `failure｜AssertionError`）
  - `ac_trace.py --run ... --red-evidence ../mcts-dual-system-records/mcts-engine-p3/red-p3.md --red-evidence ../mcts-dual-system-records/mcts-engine-p3/red-p4.md --red-evidence ../mcts-dual-system-records/mcts-engine-p3/red-p5.md --report ../mcts-dual-system-records/mcts-engine-p3/acceptance-run-p5.md` → 通過（exit 0，`結論：通過`，必驗 4/4 通過，`MCTSP3_S05_1`–`MCTSP3_S07_2` 皆通過）
- **未驗證**：
  - `S08`–`S18` 後續里程碑案例 → 原因：已列入 `acceptance-approval-v1.md` 核准延後項目，屬 M6–M11 範圍。

## 3. 下一步
1. 整合者將 `workflow-records` 紀錄分支更新之 `red-p5-r1.md`、`red-p5.md`、`verify-p5-r2.log`、`acceptance-run-p5.md`、`handoff-p5.md` 提交並推送後，依基準 `17154ef9544a512ac610d65d0a88ea8b55912fa8` 與受審 SHA `730f5fd6aea8f76f57ace1ceaf7471bd670d6800` 啟動 R2 審查與審計。
2. 審查通過後依 4.5／4.6 squash 合併回 `feat/mcts-engine-p3` 並推進 M6（`p6`）。

## 4. 環境設定（嚴禁寫入密碼或 Token）
- 需準備 Python 3.9（`/usr/bin/python3`）與 Python 3.15（`/opt/homebrew/bin/python3`），執行時需設定 `PYTHONDONTWRITEBYTECODE=1` 與 `PYTHONPATH=src`；測試於執行期以 `unittest.mock.patch.dict(os.environ, ...)` 注入動態假憑證並透過 `127.0.0.1` 本地 `LocalChatServer` 執行，無需真實遠端金鑰。
