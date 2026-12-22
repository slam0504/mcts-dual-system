# 紅燈證據（--red）

結論：通過

本報告記錄選定案例的測試在目前 HEAD 全部失敗（紅燈）；只有結論為通過時才附證據區塊。

## 執行資訊

- 指令：PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /usr/bin/python3 /Users/eason/playground/workflow/bdd-acceptance/tools/junit_runner.py --out {junit_dir} --pattern "test_p2_regression.py" tests
- 開始：2026-12-22T18:47:20.218+08:00
- 結束：2026-12-22T18:47:20.304+08:00
- 測試指令結束碼：1
- HEAD：3fbe6da98fbea76e7bd3be6c989de409a16d4256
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
- 執行目錄：/Users/eason/playground/mcts-dual-system-p10/.scratch/ac-runs/405559dd

## 紅燈結果

- MCTS_S12_1｜test_p2_regression.DualPythonScriptTests::test_MCTS_S12_1_runs_both_interpreters_and_forwards_clean_git_flag｜failure｜AssertionError｜99 != 0 : NotImplementedError: scripts/run_dual_python.sh is not implemented yet
- MCTS_S12_2｜test_p2_regression.DualPythonScriptTests::test_MCTS_S12_2_rejects_below_py39_and_identical_minors_when_required｜failure｜AssertionError｜99 != 1
- MCTS_S12_3｜test_p2_regression.DualPythonScriptTests::test_MCTS_S12_3_blocks_nested_recursive_invocation｜failure｜AssertionError｜99 != 2

## 發現

- 無

## 證據區塊

```json ac-trace-evidence
{"mode": "red", "run_type": "事後回放", "head": "3fbe6da98fbea76e7bd3be6c989de409a16d4256", "spec_path": "docs/acceptance/mcts-engine-p2.md", "spec_hash": "4deab446c5b95bd479db7a4718c5fe026c3ff2f2", "approval_version": "v1", "cases": {"MCTS_S12_1": [{"test": "test_p2_regression.DualPythonScriptTests::test_MCTS_S12_1_runs_both_interpreters_and_forwards_clean_git_flag", "result": "failure", "type": "AssertionError", "message": "99 != 0 : NotImplementedError: scripts/run_dual_python.sh is not implemented yet"}], "MCTS_S12_2": [{"test": "test_p2_regression.DualPythonScriptTests::test_MCTS_S12_2_rejects_below_py39_and_identical_minors_when_required", "result": "failure", "type": "AssertionError", "message": "99 != 1"}], "MCTS_S12_3": [{"test": "test_p2_regression.DualPythonScriptTests::test_MCTS_S12_3_blocks_nested_recursive_invocation", "result": "failure", "type": "AssertionError", "message": "99 != 2"}]}, "tool": {"path": "/Users/eason/playground/workflow/bdd-acceptance/tools/ac_trace.py", "commit": "5308f2ef0e4ba3ec9d140403220869fb265239ef", "hash": "2387219ccdf6e7a71a1372792325d8b18cc9857d", "outside_worktree": true}, "external_tools": []}
```

本報告只保證規格、測試清單、本次結果與紅燈證據之間的對照；測試是否真的驗證了預期行為，需由審查核對交付證據。
