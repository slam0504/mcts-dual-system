# 紅燈證據（--red）

結論：通過

本報告記錄選定案例的測試在目前 HEAD 全部失敗（紅燈）；只有結論為通過時才附證據區塊。

## 執行資訊

- 指令：PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /usr/bin/python3 /Users/eason/playground/workflow/bdd-acceptance/tools/junit_runner.py --out {junit_dir} --pattern "test_*.py" tests
- 開始：2026-12-21T18:35:09.439+08:00
- 結束：2026-12-21T18:46:16.758+08:00
- 測試指令結束碼：1
- HEAD：9fae2f50d997d20ec646d48245e6f3ae59ff923d
- 規格：docs/acceptance/mcts-engine-p2.md
- 規格雜湊：4deab446c5b95bd479db7a4718c5fe026c3ff2f2
- 核准紀錄版本：v1
- Python 版本：3.9.6
- 作業系統：Darwin
- ac_trace.py 路徑：/Users/eason/playground/workflow/bdd-acceptance/tools/ac_trace.py
- ac_trace.py 內容雜湊：2387219ccdf6e7a71a1372792325d8b18cc9857d
- ac_trace.py 所在 commit：5308f2ef0e4ba3ec9d140403220869fb265239ef
- ac_trace.py 位於受測工作目錄之外：是
- 執行型態：事後回放
- 執行目錄：/Users/eason/playground/mcts-dual-system-p7/.scratch/ac-runs/419bd405

## 紅燈結果

- MCTS_S07_1｜test_system1_rollback.RollbackSwitchTests::test_MCTS_S07_1_rollback_switch_disables_l1_on_zero_and_trimmed_zero｜error｜NotImplementedError｜M7 Beat 1 red stub
- MCTS_S07_2｜test_system1_rollback.RollbackSwitchTests::test_MCTS_S07_2_rollback_switch_fails_closed_on_invalid_env_values｜error｜NotImplementedError｜M7 Beat 1 red stub
- MCTS_S07_3｜test_system1_rollback.RollbackSwitchTests::test_MCTS_S07_3_call_counter_enforces_zero_calls_after_rollback｜error｜NotImplementedError｜M7 Beat 1 red stub
- MCTS_S07_4｜test_system1_shadow.ShadowGateTests::test_MCTS_S07_4_shadow_mode_locks_all_four_safety_flags｜error｜NotImplementedError｜M7 Beat 1 red stub
- MCTS_S07_5｜test_system1_shadow.ShadowGateTests::test_MCTS_S07_5_ece_computation_respects_stricter_config_and_clamps_ceiling｜error｜NotImplementedError｜M7 Beat 1 red stub
- MCTS_S07_6｜test_system1_shadow.ShadowGateTests::test_MCTS_S07_6_promotion_requires_both_calibrated_ece_and_human_approval｜error｜NotImplementedError｜M7 Beat 1 red stub

## 發現

- 無

## 證據區塊

```json ac-trace-evidence
{"mode": "red", "run_type": "事後回放", "head": "9fae2f50d997d20ec646d48245e6f3ae59ff923d", "spec_path": "docs/acceptance/mcts-engine-p2.md", "spec_hash": "4deab446c5b95bd479db7a4718c5fe026c3ff2f2", "approval_version": "v1", "cases": {"MCTS_S07_1": [{"test": "test_system1_rollback.RollbackSwitchTests::test_MCTS_S07_1_rollback_switch_disables_l1_on_zero_and_trimmed_zero", "result": "error", "type": "NotImplementedError", "message": "M7 Beat 1 red stub"}], "MCTS_S07_2": [{"test": "test_system1_rollback.RollbackSwitchTests::test_MCTS_S07_2_rollback_switch_fails_closed_on_invalid_env_values", "result": "error", "type": "NotImplementedError", "message": "M7 Beat 1 red stub"}], "MCTS_S07_3": [{"test": "test_system1_rollback.RollbackSwitchTests::test_MCTS_S07_3_call_counter_enforces_zero_calls_after_rollback", "result": "error", "type": "NotImplementedError", "message": "M7 Beat 1 red stub"}], "MCTS_S07_4": [{"test": "test_system1_shadow.ShadowGateTests::test_MCTS_S07_4_shadow_mode_locks_all_four_safety_flags", "result": "error", "type": "NotImplementedError", "message": "M7 Beat 1 red stub"}], "MCTS_S07_5": [{"test": "test_system1_shadow.ShadowGateTests::test_MCTS_S07_5_ece_computation_respects_stricter_config_and_clamps_ceiling", "result": "error", "type": "NotImplementedError", "message": "M7 Beat 1 red stub"}], "MCTS_S07_6": [{"test": "test_system1_shadow.ShadowGateTests::test_MCTS_S07_6_promotion_requires_both_calibrated_ece_and_human_approval", "result": "error", "type": "NotImplementedError", "message": "M7 Beat 1 red stub"}]}, "tool": {"path": "/Users/eason/playground/workflow/bdd-acceptance/tools/ac_trace.py", "commit": "5308f2ef0e4ba3ec9d140403220869fb265239ef", "hash": "2387219ccdf6e7a71a1372792325d8b18cc9857d", "outside_worktree": true}, "external_tools": []}
```

本報告只保證規格、測試清單、本次結果與紅燈證據之間的對照；測試是否真的驗證了預期行為，需由審查核對交付證據。
