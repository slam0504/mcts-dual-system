# 紅燈證據（--red）

結論：通過

本報告記錄選定案例的測試在目前 HEAD 全部失敗（紅燈）；只有結論為通過時才附證據區塊。

## 執行資訊

- 指令：PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 /Users/eason/playground/workflow/bdd-acceptance/tools/junit_runner.py --out {junit_dir} --pattern "test_system2_*.py" tests
- 開始：2026-12-23T23:10:12.384+08:00
- 結束：2026-12-23T23:10:14.572+08:00
- 測試指令結束碼：1
- HEAD：d7e8f6774955d816c6196081a74ca2996edad135
- 規格：docs/acceptance/mcts-engine-p3.md
- 規格雜湊：db2acad884b57984493c853d3742a669ff0d2445
- 核准紀錄版本：v1
- Python 版本：3.15.2
- 作業系統：Darwin
- ac_trace.py 路徑：/Users/eason/playground/workflow/bdd-acceptance/tools/ac_trace.py
- ac_trace.py 內容雜湊：2387219ccdf6e7a71a1372792325d8b18cc9857d
- ac_trace.py 所在 commit：d4d3b564e6a329065244dd87d438892330a3656e
- ac_trace.py 位於受測工作目錄之外：是
- 執行型態：事後回放
- 執行目錄：/Users/eason/playground/mcts-dual-system-p5/.scratch/ac-runs/b953d390

## 紅燈結果

- MCTSP3_S05_1｜test_system2_policy.System2PolicyTests::test_MCTSP3_S05_1_policy_generator_http_roundtrip_and_zero_stray_threads｜failure｜AssertionError｜Tuples differ: (Candidate(action_id='__stub__', description='', probability=None),) != (Candidate(action_id='act_alpha', description='Verify schema fi[99 chars].35))
- MCTSP3_S05_2｜test_system2_policy.System2PolicyTests::test_MCTSP3_S05_2_gateway_rejects_unsafe_urls_redirects_5xx_and_nonfinite_json｜failure｜AssertionError｜ContractViolation not raised
- MCTSP3_S06_1｜test_system2_retry.System2RetryTests::test_MCTSP3_S06_1_recovers_when_second_attempt_within_max_retries_is_valid｜failure｜AssertionError｜0 != 2
- MCTSP3_S06_2｜test_system2_retry.System2RetryTests::test_MCTSP3_S06_2_fails_closed_on_retry_exhaustion_or_shared_deadline_depletion｜failure｜AssertionError｜ContractViolation not raised
- MCTSP3_S07_1｜test_system2_executor.System2ExecutorTests::test_MCTSP3_S07_1_final_executor_returns_answer_at_low_temp_and_rejects_blank_or_malformed｜failure｜AssertionError｜'__stub__' != 'Final verified deployment decision.'
- MCTSP3_S07_2｜test_system2_executor.System2ExecutorTests::test_MCTSP3_S07_2_env_only_credentials_fail_closed_when_missing_and_never_leak｜failure｜AssertionError｜ContractViolation not raised

## 發現

- 無

## 證據區塊

```json ac-trace-evidence
{"mode": "red", "run_type": "事後回放", "head": "d7e8f6774955d816c6196081a74ca2996edad135", "spec_path": "docs/acceptance/mcts-engine-p3.md", "spec_hash": "db2acad884b57984493c853d3742a669ff0d2445", "approval_version": "v1", "cases": {"MCTSP3_S05_1": [{"test": "test_system2_policy.System2PolicyTests::test_MCTSP3_S05_1_policy_generator_http_roundtrip_and_zero_stray_threads", "result": "failure", "type": "AssertionError", "message": "Tuples differ: (Candidate(action_id='__stub__', description='', probability=None),) != (Candidate(action_id='act_alpha', description='Verify schema fi[99 chars].35))"}], "MCTSP3_S05_2": [{"test": "test_system2_policy.System2PolicyTests::test_MCTSP3_S05_2_gateway_rejects_unsafe_urls_redirects_5xx_and_nonfinite_json", "result": "failure", "type": "AssertionError", "message": "ContractViolation not raised"}], "MCTSP3_S06_1": [{"test": "test_system2_retry.System2RetryTests::test_MCTSP3_S06_1_recovers_when_second_attempt_within_max_retries_is_valid", "result": "failure", "type": "AssertionError", "message": "0 != 2"}], "MCTSP3_S06_2": [{"test": "test_system2_retry.System2RetryTests::test_MCTSP3_S06_2_fails_closed_on_retry_exhaustion_or_shared_deadline_depletion", "result": "failure", "type": "AssertionError", "message": "ContractViolation not raised"}], "MCTSP3_S07_1": [{"test": "test_system2_executor.System2ExecutorTests::test_MCTSP3_S07_1_final_executor_returns_answer_at_low_temp_and_rejects_blank_or_malformed", "result": "failure", "type": "AssertionError", "message": "'__stub__' != 'Final verified deployment decision.'"}], "MCTSP3_S07_2": [{"test": "test_system2_executor.System2ExecutorTests::test_MCTSP3_S07_2_env_only_credentials_fail_closed_when_missing_and_never_leak", "result": "failure", "type": "AssertionError", "message": "ContractViolation not raised"}]}, "tool": {"path": "/Users/eason/playground/workflow/bdd-acceptance/tools/ac_trace.py", "commit": "d4d3b564e6a329065244dd87d438892330a3656e", "hash": "2387219ccdf6e7a71a1372792325d8b18cc9857d", "outside_worktree": true}, "external_tools": []}
```

本報告只保證規格、測試清單、本次結果與紅燈證據之間的對照；測試是否真的驗證了預期行為，需由審查核對交付證據。
