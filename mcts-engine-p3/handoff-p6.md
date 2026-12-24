# 交接紀錄：mcts-engine-p3-p6

- **一句話結論**：待審查（分支 `feat/mcts-engine-p3-p6` 已完成 `DecisionEngine` System 2 剩餘 `full_run_max_seconds` 總時限扣抵與傳統無 `timeout` 替身向後相容實作，通過雙版本 `test_system2_*.py`、`test_engine_*.py`、免 `bind()` 沙盒單測、Python 3.15.2 全倉 236 項測試與完整 `ac_trace.py --run` 驗收；最新受審 SHA：`848d45a05fffc862e934836dd1fb0a5fc4998fee`，紅燈 SHA：`93a6f9f2b31b1014e6a5588c9f1b22a6521e29a7`）
- **關鍵事實（最多 5 行）**：
  1. 僅異動 M6 允許白名單 4 檔：`src/mcts_engine/engine.py`、`src/mcts_engine/generators.py`、`tests/test_system2_deadline.py`、`docs/acceptance/mcts-engine-p3.tests.md`；`git merge-base --is-ancestor 93a6f9f2b31b1014e6a5588c9f1b22a6521e29a7 HEAD` 成立，紅燈至 HEAD 之 `git diff 93a6f9f2b31b1014e6a5588c9f1b22a6521e29a7 HEAD -- tests/` 完全空白（僅綠燈步驟純改 `src/mcts_engine/engine.py` `+63/-9` 行）。
  2. 完成純標準庫簽章探測與雙向保護：(a) `engine.py` 新增 `_supports_timeout_kwarg` 並在 `DecisionEngine.run()` 迴圈外探測 `policy_supports_timeout`／`executor_supports_timeout`（嚴守 Clean Architecture，未匯入 `system2_gateway` 或 `local_llm_server`）；(b) `PolicyGenerator` 支援 `timeout` 時於呼叫前扣抵 `rem_policy = run_deadline - self._read_clock()`（`<= 0.0` 直接以 `STOP_LATENCY_BUDGET_EXHAUSTED` 結束、零呼叫），傳入 `timeout=max(0.0, rem_policy)`，返回後立即再核對 `run_deadline - self._read_clock() <= 0.0`（超限即跳出，不展開子節點且零 System 1 呼叫）；(c) `FinalExecutor` 支援 `timeout` 時於呼叫前核對 `rem_exec`（`<= 0.0` 直接 `ContractViolation`、零請求），傳入 `timeout=max(0.0, rem_exec)`，驗證非空白回應後再核對 `run_deadline - self._read_clock() <= 0.0` 攔截超限結果；(d) 傳統無 `timeout` 替身（`ScriptedPolicyGenerator`／`RecordingFinalExecutor`）維持零額外 `self._read_clock()` 讀取，確保 `_TickAndAdvanceClock` 與 Phase 2 `test_engine_*.py` 100% 相容。
  3. 雙版本與全倉實測全數通過：免 `bind()` 沙盒單測 `test_deadline_deduction_fake_clock_and_socketpair_in_sandbox`（3.9.6 與 3.15.2 均 OK）、`test_system2_*.py`（雙版本 11 tests OK）、Phase 2 `test_engine_*.py`（雙版本 22 tests OK）、Python 3.15.2 全倉 `unittest discover -s tests -v`（236 tests OK，`1132.461s`）、雙版本 `verify_bdd_trace.py`（`0 findings`）與 `verify_arch.py --all --require-clean-git`（`PASS`），完整輸出見 `../mcts-dual-system-records/mcts-engine-p3/verify-p6-r1.log`。
  4. `ac_trace.py --red` 產生 `../mcts-dual-system-records/mcts-engine-p3/red-p6.md`（exit `0`、`結論：通過`，`MCTSP3_S08_1` 與 `MCTSP3_S08_2` 皆 `failure｜AssertionError`）；完整 `ac_trace.py --run`（累計 `red-p3.md`..`red-p6.md`）產生 `../mcts-dual-system-records/mcts-engine-p3/acceptance-run-p6.md`（exit `0`、`結論：通過`，HEAD `848d45a05fffc862e934836dd1fb0a5fc4998fee`，必驗 4/4 與 `MCTSP3_S04_1`–`MCTSP3_S08_2` 全數通過）。
  5. 已知環境限制與風險：已推送 `848d45a05fffc862e934836dd1fb0a5fc4998fee` 至 `origin/feat/mcts-engine-p3-p6`，工作樹完全乾淨；唯讀／禁 `bind()` 審查沙盒可直接執行 `tests.test_system2_deadline.System2DeadlineTests.test_deadline_deduction_fake_clock_and_socketpair_in_sandbox` 獨立驗證全部假時鐘與 `_SocketPairOpener` 時限扣抵契約（exit `0`）。

- **目前狀態**：待審查（分支：`feat/mcts-engine-p3-p6`，最新受審 SHA：`848d45a05fffc862e934836dd1fb0a5fc4998fee`，紅燈 SHA：`93a6f9f2b31b1014e6a5588c9f1b22a6521e29a7`）
- **基準起點**：`mcts-engine-p3-base-v6`（`05e16f4edda25697fe07cf5f98dff1b671c7e6e1`）
- **相關連結**：規劃書 `mcts-engine-p3-plan-v1` ｜ 票單 `mcts-engine-p3-plan-v1` ｜ 紅燈證據 `../mcts-dual-system-records/mcts-engine-p3/red-p6.md` ｜ R1 驗證 log `../mcts-dual-system-records/mcts-engine-p3/verify-p6-r1.log` ｜ 階段完整驗收報告 `../mcts-dual-system-records/mcts-engine-p3/acceptance-run-p6.md`

## 1. 已做的決定
- **`generators.py` 新增支援 `timeout` 之測試替身而不改既有簽章**：
  - 保留 `PolicyGeneratorProtocol`、`FinalExecutorProtocol`、`ScriptedPolicyGenerator` 與 `RecordingFinalExecutor` 原有簽章與實作，確保傳統無 `timeout` 替身持續使 `_supports_timeout_kwarg(...) == False`。
  - 新增 `DeadlineScriptedPolicyGenerator`（委派 `ScriptedPolicyGenerator` 並支援三參數 `callback(snapshot, temperature, timeout)`，記錄 `(snapshot, temp_f, timeout)` 與 `recorded_timeouts`）及 `DeadlineRecordingFinalExecutor`（支援四參數 `formatter(traj, snapshot, temperature, timeout)`，記錄 `(traj_tuple, valid_snap, temp_f, timeout)` 與 `recorded_timeouts`）。
- **`engine.py` 總時限扣抵與 Phase 2 相容設計**：
  - 僅導入標準庫 `inspect`（不導入 `system2_gateway` 或 `local_llm_server`，維持 Clean Architecture 單向依賴）。
  - 於 `DecisionEngine.run()` 計算 `run_deadline` 後一次性探測 `policy_supports_timeout` 與 `executor_supports_timeout`。
  - 對支援 `timeout` 之 `PolicyGenerator` 於呼叫前後雙重核對 `run_deadline - self._read_clock() <= 0.0`（前超限零呼叫、後超限不展開子節點且零 System 1 呼叫）；對支援 `timeout` 之 `FinalExecutor` 於呼叫前（`<= 0.0` 零請求拋 `ContractViolation`）、執行時（傳入 `timeout=max(0.0, rem_exec)`）及返回非空字串後（`<= 0.0` 攔截並拋 `ContractViolation`）三段強制執行 `full_run_max_seconds` 總時限。
  - 對不支援 `timeout` 之傳統替身維持原本呼叫路徑且不新增任何 `self._read_clock()` 讀取，使 `test_engine_*.py`（含 `_TickAndAdvanceClock` 與 `MCTS_S09_2`）全數零修改通過。
- **測試設計（`tests/test_system2_deadline.py`）**：
  - 以假時鐘（`_FakeClock`、`_SequenceClock`、`_TickAndAdvanceClock`）與 `LocalChatServer` 覆蓋 `MCTSP3_S08_1` 與 `MCTSP3_S08_2`；並提供免 `bind()` 沙盒單測 `test_deadline_deduction_fake_clock_and_socketpair_in_sandbox`（複用 `_SocketPairOpener`）。

## 2. 已驗證／未驗證
- **已驗證（受測 SHA：`848d45a05fffc862e934836dd1fb0a5fc4998fee`，基準 SHA：`05e16f4edda25697fe07cf5f98dff1b671c7e6e1`，完整輸出見 `../mcts-dual-system-records/mcts-engine-p3/verify-p6-r1.log`）**：
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /usr/bin/python3 -m unittest tests.test_system2_deadline.System2DeadlineTests.test_deadline_deduction_fake_clock_and_socketpair_in_sandbox -v`（3.9.6，標準沙盒無 `bind()`）→ 通過（1 test OK）
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /opt/homebrew/bin/python3 -m unittest tests.test_system2_deadline.System2DeadlineTests.test_deadline_deduction_fake_clock_and_socketpair_in_sandbox -v`（3.15.2，標準沙盒無 `bind()`）→ 通過（1 test OK）
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /usr/bin/python3 -m unittest discover -s tests -p "test_system2_*.py" -v`（3.9.6）→ 通過（11 tests OK）
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /opt/homebrew/bin/python3 -m unittest discover -s tests -p "test_system2_*.py" -v`（3.15.2）→ 通過（11 tests OK）
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /usr/bin/python3 -m unittest discover -s tests -p "test_engine_*.py" -v`（3.9.6）→ 通過（22 tests OK）
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /opt/homebrew/bin/python3 -m unittest discover -s tests -p "test_engine_*.py" -v`（3.15.2）→ 通過（22 tests OK）
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /opt/homebrew/bin/python3 -m unittest discover -s tests -v`（3.15.2 全套 discover）→ 通過（236 tests OK，1132.461s）
  - `PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3 scripts/verify_bdd_trace.py --root .`（3.9.6）→ 通過（`PASS: verify_bdd_trace (0 findings)`）
  - `PYTHONDONTWRITEBYTECODE=1 /opt/homebrew/bin/python3 scripts/verify_bdd_trace.py --root .`（3.15.2）→ 通過（`PASS: verify_bdd_trace (0 findings)`）
  - `PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3 scripts/verify_arch.py --all --require-clean-git --root .`（3.9.6）→ 通過（`PASS`）
  - `PYTHONDONTWRITEBYTECODE=1 /opt/homebrew/bin/python3 scripts/verify_arch.py --all --require-clean-git --root .`（3.15.2）→ 通過（`PASS`）
  - `ac_trace.py --red MCTSP3_S08_1 MCTSP3_S08_2 --phase mcts-engine-p3-p6 ... --report ../mcts-dual-system-records/mcts-engine-p3/red-p6.md` → 通過（exit 0，紅燈 SHA `93a6f9f2b31b1014e6a5588c9f1b22a6521e29a7`，2 筆皆 `failure｜AssertionError`）
  - `ac_trace.py --run ... --red-evidence red-p3.md..red-p6.md --report ../mcts-dual-system-records/mcts-engine-p3/acceptance-run-p6.md` → 通過（exit 0，`結論：通過`，HEAD `848d45a05fffc862e934836dd1fb0a5fc4998fee`，必驗 4/4 與 `MCTSP3_S04_1`–`MCTSP3_S08_2` 全數通過）
- **未驗證**：
  - `S09`–`S18` 後續里程碑案例 → 原因：已列入 `acceptance-approval-v1.md` 核准延後項目，屬 M7–M11 範圍。

## 3. 下一步
1. 整合者將 `workflow-records` 紀錄分支之 `red-p6.md`、`verify-p6-r1.log`、`acceptance-run-p6.md`、`handoff-p6.md` 提交並推送後，依基準 `05e16f4edda25697fe07cf5f98dff1b671c7e6e1` 與受審 SHA `848d45a05fffc862e934836dd1fb0a5fc4998fee` 啟動三關卡審查。
2. 審查與審計通過後依 4.5／4.6 squash 合併回 `feat/mcts-engine-p3` 並推進 M7（`p7`）。

## 4. 環境設定（嚴禁寫入密碼或 Token）
- 需準備 Python 3.9（`/usr/bin/python3`）與 Python 3.15（`/opt/homebrew/bin/python3`），執行時需設定 `PYTHONDONTWRITEBYTECODE=1` 與 `PYTHONPATH=src`；`LocalChatServer` 測試需本機 `127.0.0.1` loopback socket 權限，而 `test_deadline_deduction_fake_clock_and_socketpair_in_sandbox` 可於無網路／無 `bind()` 沙盒內直接執行。
