# 紅燈證據（--red）

結論：通過

本報告記錄選定案例的測試在目前 HEAD 全部失敗（紅燈）；只有結論為通過時才附證據區塊。

## 執行資訊

- 指令：PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /usr/bin/python3 /Users/eason/playground/workflow/bdd-acceptance/tools/junit_runner.py --out {junit_dir} --pattern "test_*.py" tests
- 開始：2026-12-22T11:18:10.564+08:00
- 結束：2026-12-22T11:32:05.592+08:00
- 測試指令結束碼：1
- HEAD：85f272c4e7049a471029b6588e09d302ed1663d7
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
- 執行目錄：/Users/eason/playground/mcts-dual-system-p9/.scratch/ac-runs/306cc3ed

## 紅燈結果

- MCTS_S09_1｜test_engine_decision.DecisionEngineTests::test_MCTS_S09_1_orchestrates_loop_and_passes_highest_win_rate_path_to_executor｜error｜NotImplementedError｜M9 Beat 1 stub
- MCTS_S09_2｜test_engine_decision.DecisionEngineTests::test_MCTS_S09_2_converges_with_latency_budget_exhausted_when_run_deadline_reached｜error｜NotImplementedError｜M9 Beat 1 stub
- MCTS_S09_3｜test_engine_decision.DecisionEngineTests::test_MCTS_S09_3_all_violated_candidates_yield_no_viable_trajectory_without_executor｜error｜NotImplementedError｜M9 Beat 1 stub
- MCTS_S09_4｜test_engine_decision.DecisionEngineTests::test_MCTS_S09_4_shadow_mode_isolates_search_decisions_and_exposes_trajectory_outcome｜error｜NotImplementedError｜M9 Beat 1 stub
- MCTS_S09_5｜test_engine_decision.DecisionEngineTests::test_MCTS_S09_5_mid_search_rollback_takes_effect_before_next_round_with_zero_calls｜error｜NotImplementedError｜M9 Beat 1 stub
- MCTS_S10_1｜test_bdd_scenarios.CoreBddScenarioTests::test_MCTS_S10_1_core_pruning_topk｜error｜NotImplementedError｜M9 Beat 1 stub
- MCTS_S10_2｜test_bdd_scenarios.CoreBddScenarioTests::test_MCTS_S10_2_core_early_stop_constraint_violated｜error｜NotImplementedError｜M9 Beat 1 stub
- MCTS_S10_3｜test_bdd_scenarios.CoreBddScenarioTests::test_MCTS_S10_3_core_early_stop_goal_reached｜error｜NotImplementedError｜M9 Beat 1 stub
- MCTS_S10_4｜test_bdd_scenarios.CoreBddScenarioTests::test_MCTS_S10_4_core_early_stop_compliant_continue｜error｜NotImplementedError｜M9 Beat 1 stub
- MCTS_S10_5｜test_bdd_scenarios.CoreBddScenarioTests::test_MCTS_S10_5_core_score_backprop_golden｜error｜NotImplementedError｜M9 Beat 1 stub
- MCTS_S10_6｜test_bdd_scenarios.CoreBddScenarioTests::test_MCTS_S10_6_core_system1_auto_degrade｜error｜NotImplementedError｜M9 Beat 1 stub
- MCTS_S10_7｜test_bdd_scenarios.CoreBddScenarioTests::test_MCTS_S10_7_core_manual_rollback_env｜error｜NotImplementedError｜M9 Beat 1 stub
- MCTS_S10_8｜test_bdd_scenarios.CoreBddScenarioTests::test_MCTS_S10_8_core_trajectory_private_isolation｜error｜NotImplementedError｜M9 Beat 1 stub
- MCTS_S10_9｜test_bdd_scenarios.CoreBddScenarioTests::test_MCTS_S10_9_core_trajectory_fail_closed｜error｜NotImplementedError｜M9 Beat 1 stub
- MCTS_S11_1｜test_engine_e2e_http.EngineHttpE2ETests::test_MCTS_S11_1_full_loopback_http_decision_engine_and_private_trajectory｜error｜NotImplementedError｜M9 Beat 1 stub
- MCTS_S11_2｜test_engine_e2e_http.EngineHttpE2ETests::test_MCTS_S11_2_http_timeout_degradation_and_zero_server_requests_after_rollback｜error｜NotImplementedError｜M9 Beat 1 stub

## 發現

- 無

## 證據區塊

```json ac-trace-evidence
{"mode": "red", "run_type": "事後回放", "head": "85f272c4e7049a471029b6588e09d302ed1663d7", "spec_path": "docs/acceptance/mcts-engine-p2.md", "spec_hash": "4deab446c5b95bd479db7a4718c5fe026c3ff2f2", "approval_version": "v1", "cases": {"MCTS_S09_1": [{"test": "test_engine_decision.DecisionEngineTests::test_MCTS_S09_1_orchestrates_loop_and_passes_highest_win_rate_path_to_executor", "result": "error", "type": "NotImplementedError", "message": "M9 Beat 1 stub"}], "MCTS_S09_2": [{"test": "test_engine_decision.DecisionEngineTests::test_MCTS_S09_2_converges_with_latency_budget_exhausted_when_run_deadline_reached", "result": "error", "type": "NotImplementedError", "message": "M9 Beat 1 stub"}], "MCTS_S09_3": [{"test": "test_engine_decision.DecisionEngineTests::test_MCTS_S09_3_all_violated_candidates_yield_no_viable_trajectory_without_executor", "result": "error", "type": "NotImplementedError", "message": "M9 Beat 1 stub"}], "MCTS_S09_4": [{"test": "test_engine_decision.DecisionEngineTests::test_MCTS_S09_4_shadow_mode_isolates_search_decisions_and_exposes_trajectory_outcome", "result": "error", "type": "NotImplementedError", "message": "M9 Beat 1 stub"}], "MCTS_S09_5": [{"test": "test_engine_decision.DecisionEngineTests::test_MCTS_S09_5_mid_search_rollback_takes_effect_before_next_round_with_zero_calls", "result": "error", "type": "NotImplementedError", "message": "M9 Beat 1 stub"}], "MCTS_S10_1": [{"test": "test_bdd_scenarios.CoreBddScenarioTests::test_MCTS_S10_1_core_pruning_topk", "result": "error", "type": "NotImplementedError", "message": "M9 Beat 1 stub"}], "MCTS_S10_2": [{"test": "test_bdd_scenarios.CoreBddScenarioTests::test_MCTS_S10_2_core_early_stop_constraint_violated", "result": "error", "type": "NotImplementedError", "message": "M9 Beat 1 stub"}], "MCTS_S10_3": [{"test": "test_bdd_scenarios.CoreBddScenarioTests::test_MCTS_S10_3_core_early_stop_goal_reached", "result": "error", "type": "NotImplementedError", "message": "M9 Beat 1 stub"}], "MCTS_S10_4": [{"test": "test_bdd_scenarios.CoreBddScenarioTests::test_MCTS_S10_4_core_early_stop_compliant_continue", "result": "error", "type": "NotImplementedError", "message": "M9 Beat 1 stub"}], "MCTS_S10_5": [{"test": "test_bdd_scenarios.CoreBddScenarioTests::test_MCTS_S10_5_core_score_backprop_golden", "result": "error", "type": "NotImplementedError", "message": "M9 Beat 1 stub"}], "MCTS_S10_6": [{"test": "test_bdd_scenarios.CoreBddScenarioTests::test_MCTS_S10_6_core_system1_auto_degrade", "result": "error", "type": "NotImplementedError", "message": "M9 Beat 1 stub"}], "MCTS_S10_7": [{"test": "test_bdd_scenarios.CoreBddScenarioTests::test_MCTS_S10_7_core_manual_rollback_env", "result": "error", "type": "NotImplementedError", "message": "M9 Beat 1 stub"}], "MCTS_S10_8": [{"test": "test_bdd_scenarios.CoreBddScenarioTests::test_MCTS_S10_8_core_trajectory_private_isolation", "result": "error", "type": "NotImplementedError", "message": "M9 Beat 1 stub"}], "MCTS_S10_9": [{"test": "test_bdd_scenarios.CoreBddScenarioTests::test_MCTS_S10_9_core_trajectory_fail_closed", "result": "error", "type": "NotImplementedError", "message": "M9 Beat 1 stub"}], "MCTS_S11_1": [{"test": "test_engine_e2e_http.EngineHttpE2ETests::test_MCTS_S11_1_full_loopback_http_decision_engine_and_private_trajectory", "result": "error", "type": "NotImplementedError", "message": "M9 Beat 1 stub"}], "MCTS_S11_2": [{"test": "test_engine_e2e_http.EngineHttpE2ETests::test_MCTS_S11_2_http_timeout_degradation_and_zero_server_requests_after_rollback", "result": "error", "type": "NotImplementedError", "message": "M9 Beat 1 stub"}]}, "tool": {"path": "/Users/eason/playground/workflow/bdd-acceptance/tools/ac_trace.py", "commit": "5308f2ef0e4ba3ec9d140403220869fb265239ef", "hash": "2387219ccdf6e7a71a1372792325d8b18cc9857d", "outside_worktree": true}, "external_tools": []}
```

本報告只保證規格、測試清單、本次結果與紅燈證據之間的對照；測試是否真的驗證了預期行為，需由審查核對交付證據。
