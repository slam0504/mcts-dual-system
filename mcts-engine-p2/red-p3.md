# 紅燈證據（--red）

結論：通過

本報告記錄選定案例的測試在目前 HEAD 全部失敗（紅燈）；只有結論為通過時才附證據區塊。

## 執行資訊

- 指令：PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /usr/bin/python3 /Users/eason/playground/workflow/bdd-acceptance/tools/junit_runner.py --out {junit_dir} --pattern "test_engine_tree.py" tests
- 開始：2026-12-20T23:29:32.123+08:00
- 結束：2026-12-20T23:29:32.198+08:00
- 測試指令結束碼：1
- HEAD：cfe9ea2cb3cd398f58bd1b8772ca6522f025e85d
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
- 執行目錄：/Users/eason/playground/mcts-dual-system-p3/.scratch/ac-runs/570c43db

## 紅燈結果

- MCTS_S03_1｜test_engine_tree.TreeManagerTests::test_MCTS_S03_1_ucb1_unvisited_first_and_deterministic_tiebreak｜error｜NotImplementedError｜M3 Beat 1 red stub
- MCTS_S03_2｜test_engine_tree.TreeManagerTests::test_MCTS_S03_2_normalizes_score_and_backpropagates_along_ancestors｜error｜NotImplementedError｜M3 Beat 1 red stub
- MCTS_S03_3｜test_engine_tree.TreeManagerTests::test_MCTS_S03_3_golden_trajectory_prefers_highest_win_rate_over_visits｜error｜NotImplementedError｜M3 Beat 1 red stub
- MCTS_S03_4｜test_engine_tree.TreeManagerTests::test_MCTS_S03_4_golden_trajectory_excludes_violated_and_pruned_paths｜error｜NotImplementedError｜M3 Beat 1 red stub
- MCTS_S03_5｜test_engine_tree.TreeManagerTests::test_MCTS_S03_5_budget_exhausted_without_terminal_returns_best_visited_path｜error｜NotImplementedError｜M3 Beat 1 red stub
- MCTS_S03_6｜test_engine_tree.TreeManagerTests::test_MCTS_S03_6_detects_max_iterations_and_search_exhausted｜error｜NotImplementedError｜M3 Beat 1 red stub
- MCTS_S03_7｜test_engine_tree.TreeManagerTests::test_MCTS_S03_7_exports_valid_search_tree_schema_with_zero_ai_imports｜error｜NotImplementedError｜M3 Beat 1 red stub

## 發現

- 無

## 證據區塊

```json ac-trace-evidence
{"mode": "red", "run_type": "事後回放", "head": "cfe9ea2cb3cd398f58bd1b8772ca6522f025e85d", "spec_path": "docs/acceptance/mcts-engine-p2.md", "spec_hash": "4deab446c5b95bd479db7a4718c5fe026c3ff2f2", "approval_version": "v1", "cases": {"MCTS_S03_1": [{"test": "test_engine_tree.TreeManagerTests::test_MCTS_S03_1_ucb1_unvisited_first_and_deterministic_tiebreak", "result": "error", "type": "NotImplementedError", "message": "M3 Beat 1 red stub"}], "MCTS_S03_2": [{"test": "test_engine_tree.TreeManagerTests::test_MCTS_S03_2_normalizes_score_and_backpropagates_along_ancestors", "result": "error", "type": "NotImplementedError", "message": "M3 Beat 1 red stub"}], "MCTS_S03_3": [{"test": "test_engine_tree.TreeManagerTests::test_MCTS_S03_3_golden_trajectory_prefers_highest_win_rate_over_visits", "result": "error", "type": "NotImplementedError", "message": "M3 Beat 1 red stub"}], "MCTS_S03_4": [{"test": "test_engine_tree.TreeManagerTests::test_MCTS_S03_4_golden_trajectory_excludes_violated_and_pruned_paths", "result": "error", "type": "NotImplementedError", "message": "M3 Beat 1 red stub"}], "MCTS_S03_5": [{"test": "test_engine_tree.TreeManagerTests::test_MCTS_S03_5_budget_exhausted_without_terminal_returns_best_visited_path", "result": "error", "type": "NotImplementedError", "message": "M3 Beat 1 red stub"}], "MCTS_S03_6": [{"test": "test_engine_tree.TreeManagerTests::test_MCTS_S03_6_detects_max_iterations_and_search_exhausted", "result": "error", "type": "NotImplementedError", "message": "M3 Beat 1 red stub"}], "MCTS_S03_7": [{"test": "test_engine_tree.TreeManagerTests::test_MCTS_S03_7_exports_valid_search_tree_schema_with_zero_ai_imports", "result": "error", "type": "NotImplementedError", "message": "M3 Beat 1 red stub"}]}, "tool": {"path": "/Users/eason/playground/workflow/bdd-acceptance/tools/ac_trace.py", "commit": "5308f2ef0e4ba3ec9d140403220869fb265239ef", "hash": "2387219ccdf6e7a71a1372792325d8b18cc9857d", "outside_worktree": true}, "external_tools": []}
```

本報告只保證規格、測試清單、本次結果與紅燈證據之間的對照；測試是否真的驗證了預期行為，需由審查核對交付證據。
