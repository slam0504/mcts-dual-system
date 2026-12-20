# 紅燈證據（--red）

結論：通過

本報告記錄選定案例的測試在目前 HEAD 全部失敗（紅燈）；只有結論為通過時才附證據區塊。

## 執行資訊

- 指令：PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /usr/bin/python3 /Users/eason/playground/workflow/bdd-acceptance/tools/junit_runner.py --out {junit_dir} --pattern "test_*.py" tests
- 開始：2026-12-21T00:13:32.895+08:00
- 結束：2026-12-21T00:21:20.738+08:00
- 測試指令結束碼：1
- HEAD：f44f773519b5aafe330c62f5e96241ced5f91e09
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
- 執行目錄：/Users/eason/playground/mcts-dual-system-p4/.scratch/ac-runs/719b9c65

## 紅燈結果

- MCTS_S04_1｜test_system1_adapter.System1AdapterTests::test_MCTS_S04_1_choice_topk_and_index_tiebreak｜error｜NotImplementedError｜M4 target primitive not implemented
- MCTS_S04_2｜test_system1_adapter.System1AdapterTests::test_MCTS_S04_2_noul_locked_propositions_and_viability_first_priority｜error｜NotImplementedError｜M4 target primitive not implemented
- MCTS_S04_3｜test_system1_adapter.System1AdapterTests::test_MCTS_S04_3_noul_goal_reached_and_continue_outcomes｜error｜NotImplementedError｜M4 target primitive not implemented
- MCTS_S04_4｜test_system1_adapter.System1AdapterTests::test_MCTS_S04_4_score_accepts_inclusive_bounds_one_to_ten｜error｜NotImplementedError｜M4 target primitive not implemented
- MCTS_S04_5｜test_system1_adapter.System1AdapterTests::test_MCTS_S04_5_score_out_of_range_or_non_finite_fails_closed｜error｜NotImplementedError｜M4 target primitive not implemented
- MCTS_S04_6｜test_system1_adapter.System1AdapterTests::test_MCTS_S04_6_rejects_malformed_request_and_response_contracts｜error｜NotImplementedError｜M4 target primitive not implemented

## 發現

- 無

## 證據區塊

```json ac-trace-evidence
{"mode": "red", "run_type": "事後回放", "head": "f44f773519b5aafe330c62f5e96241ced5f91e09", "spec_path": "docs/acceptance/mcts-engine-p2.md", "spec_hash": "4deab446c5b95bd479db7a4718c5fe026c3ff2f2", "approval_version": "v1", "cases": {"MCTS_S04_1": [{"test": "test_system1_adapter.System1AdapterTests::test_MCTS_S04_1_choice_topk_and_index_tiebreak", "result": "error", "type": "NotImplementedError", "message": "M4 target primitive not implemented"}], "MCTS_S04_2": [{"test": "test_system1_adapter.System1AdapterTests::test_MCTS_S04_2_noul_locked_propositions_and_viability_first_priority", "result": "error", "type": "NotImplementedError", "message": "M4 target primitive not implemented"}], "MCTS_S04_3": [{"test": "test_system1_adapter.System1AdapterTests::test_MCTS_S04_3_noul_goal_reached_and_continue_outcomes", "result": "error", "type": "NotImplementedError", "message": "M4 target primitive not implemented"}], "MCTS_S04_4": [{"test": "test_system1_adapter.System1AdapterTests::test_MCTS_S04_4_score_accepts_inclusive_bounds_one_to_ten", "result": "error", "type": "NotImplementedError", "message": "M4 target primitive not implemented"}], "MCTS_S04_5": [{"test": "test_system1_adapter.System1AdapterTests::test_MCTS_S04_5_score_out_of_range_or_non_finite_fails_closed", "result": "error", "type": "NotImplementedError", "message": "M4 target primitive not implemented"}], "MCTS_S04_6": [{"test": "test_system1_adapter.System1AdapterTests::test_MCTS_S04_6_rejects_malformed_request_and_response_contracts", "result": "error", "type": "NotImplementedError", "message": "M4 target primitive not implemented"}]}, "tool": {"path": "/Users/eason/playground/workflow/bdd-acceptance/tools/ac_trace.py", "commit": "5308f2ef0e4ba3ec9d140403220869fb265239ef", "hash": "2387219ccdf6e7a71a1372792325d8b18cc9857d", "outside_worktree": true}, "external_tools": []}
```

本報告只保證規格、測試清單、本次結果與紅燈證據之間的對照；測試是否真的驗證了預期行為，需由審查核對交付證據。
