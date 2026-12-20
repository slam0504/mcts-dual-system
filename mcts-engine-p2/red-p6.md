# 紅燈證據（--red）

結論：通過

本報告記錄選定案例的測試在目前 HEAD 全部失敗（紅燈）；只有結論為通過時才附證據區塊。

## 執行資訊

- 指令：PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 /Users/eason/playground/workflow/bdd-acceptance/tools/junit_runner.py --out {junit_dir} --pattern "test_*.py" tests
- 開始：2026-12-21T02:52:09.808+08:00
- 結束：2026-12-21T02:59:04.235+08:00
- 測試指令結束碼：1
- HEAD：7c4a8b45593a3dc1d5e614dc52b315db8931847a
- 規格：docs/acceptance/mcts-engine-p2.md
- 規格雜湊：4deab446c5b95bd479db7a4718c5fe026c3ff2f2
- 核准紀錄版本：v1
- Python 版本：3.15.2
- 作業系統：Darwin
- ac_trace.py 路徑：/Users/eason/playground/workflow/bdd-acceptance/tools/ac_trace.py
- ac_trace.py 內容雜湊：2387219ccdf6e7a71a1372792325d8b18cc9857d
- ac_trace.py 所在 commit：5308f2ef0e4ba3ec9d140403220869fb265239ef
- ac_trace.py 位於受測工作目錄之外：是
- 執行型態：事後回放
- 執行目錄：/Users/eason/playground/mcts-dual-system-p6/.scratch/ac-runs/5b7d9d77

## 紅燈結果

- MCTS_S06_1｜test_system1_parallel.ParallelEvaluatorTests::test_MCTS_S06_1_parallel_stages_skip_terminal_score_and_preserve_order｜error｜NotImplementedError｜M6 target method not yet implemented
- MCTS_S06_2｜test_system1_parallel.ParallelEvaluatorTests::test_MCTS_S06_2_skips_executor_submission_when_eval_deadline_exhausted｜error｜NotImplementedError｜M6 target method not yet implemented
- MCTS_S06_3｜test_system1_parallel.ParallelEvaluatorTests::test_MCTS_S06_3_real_monotonic_timeout_finishes_within_per_round_budget｜error｜NotImplementedError｜M6 target method not yet implemented
- MCTS_S06_4｜test_system1_parallel.ParallelEvaluatorTests::test_MCTS_S06_4_round_gate_blocks_late_workers_after_cancel_or_rollback｜error｜NotImplementedError｜M6 target method not yet implemented
- MCTS_S06_5｜test_system1_fallback.FallbackRulesTests::test_MCTS_S06_5_partial_node_failure_degrades_locally_without_aborting_batch｜error｜NotImplementedError｜M6 target method not yet implemented
- MCTS_S06_6｜test_system1_fallback.FallbackRulesTests::test_MCTS_S06_6_deterministic_heuristics_and_injectable_local_evaluator｜error｜NotImplementedError｜M6 target method not yet implemented
- MCTS_S06_7｜test_system1_parallel.ParallelEvaluatorTests::test_MCTS_S06_7_clean_completion_leaves_no_stray_worker_threads｜error｜NotImplementedError｜M6 target method not yet implemented

## 發現

- 無

## 證據區塊

```json ac-trace-evidence
{"mode": "red", "run_type": "事後回放", "head": "7c4a8b45593a3dc1d5e614dc52b315db8931847a", "spec_path": "docs/acceptance/mcts-engine-p2.md", "spec_hash": "4deab446c5b95bd479db7a4718c5fe026c3ff2f2", "approval_version": "v1", "cases": {"MCTS_S06_1": [{"test": "test_system1_parallel.ParallelEvaluatorTests::test_MCTS_S06_1_parallel_stages_skip_terminal_score_and_preserve_order", "result": "error", "type": "NotImplementedError", "message": "M6 target method not yet implemented"}], "MCTS_S06_2": [{"test": "test_system1_parallel.ParallelEvaluatorTests::test_MCTS_S06_2_skips_executor_submission_when_eval_deadline_exhausted", "result": "error", "type": "NotImplementedError", "message": "M6 target method not yet implemented"}], "MCTS_S06_3": [{"test": "test_system1_parallel.ParallelEvaluatorTests::test_MCTS_S06_3_real_monotonic_timeout_finishes_within_per_round_budget", "result": "error", "type": "NotImplementedError", "message": "M6 target method not yet implemented"}], "MCTS_S06_4": [{"test": "test_system1_parallel.ParallelEvaluatorTests::test_MCTS_S06_4_round_gate_blocks_late_workers_after_cancel_or_rollback", "result": "error", "type": "NotImplementedError", "message": "M6 target method not yet implemented"}], "MCTS_S06_5": [{"test": "test_system1_fallback.FallbackRulesTests::test_MCTS_S06_5_partial_node_failure_degrades_locally_without_aborting_batch", "result": "error", "type": "NotImplementedError", "message": "M6 target method not yet implemented"}], "MCTS_S06_6": [{"test": "test_system1_fallback.FallbackRulesTests::test_MCTS_S06_6_deterministic_heuristics_and_injectable_local_evaluator", "result": "error", "type": "NotImplementedError", "message": "M6 target method not yet implemented"}], "MCTS_S06_7": [{"test": "test_system1_parallel.ParallelEvaluatorTests::test_MCTS_S06_7_clean_completion_leaves_no_stray_worker_threads", "result": "error", "type": "NotImplementedError", "message": "M6 target method not yet implemented"}]}, "tool": {"path": "/Users/eason/playground/workflow/bdd-acceptance/tools/ac_trace.py", "commit": "5308f2ef0e4ba3ec9d140403220869fb265239ef", "hash": "2387219ccdf6e7a71a1372792325d8b18cc9857d", "outside_worktree": true}, "external_tools": []}
```

本報告只保證規格、測試清單、本次結果與紅燈證據之間的對照；測試是否真的驗證了預期行為，需由審查核對交付證據。
