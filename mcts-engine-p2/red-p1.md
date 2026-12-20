# 紅燈證據（--red）

結論：通過

本報告記錄選定案例的測試在目前 HEAD 全部失敗（紅燈）；只有結論為通過時才附證據區塊。

## 執行資訊

- 指令：PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 /Users/eason/playground/workflow/bdd-acceptance/tools/junit_runner.py --out {junit_dir} --pattern "test_*.py" tests
- 開始：2026-12-20T15:06:06.304+08:00
- 結束：2026-12-20T15:12:00.816+08:00
- 測試指令結束碼：1
- HEAD：8f8c20f211106d0c913783a3cc4476468fafe6e3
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
- 執行目錄：/Users/eason/playground/mcts-dual-system-p1/.scratch/ac-runs/55bfa113

## 紅燈結果

- MCTS_S01_1｜test_engine_config.EngineConfigTests::test_MCTS_S01_1_loads_valid_engine_config｜error｜NotImplementedError｜M1 Beat 1 red stub
- MCTS_S01_2｜test_engine_config.EngineConfigTests::test_MCTS_S01_2_rejects_out_of_bounds_ece_and_budgets｜error｜NotImplementedError｜M1 Beat 1 red stub
- MCTS_S01_3｜test_engine_config.EngineConfigTests::test_MCTS_S01_3_schema_check_matches_manifest_fixtures｜error｜NotImplementedError｜M1 Beat 1 red stub
- MCTS_S01_4｜test_engine_config.EngineConfigTests::test_MCTS_S01_4_pyproject_declares_zero_runtime_dependencies｜failure｜AssertionError｜'>=3.8' != '>=3.9'
- MCTS_S01_5｜test_engine_pysyntax.Py39SyntaxTests::test_MCTS_S01_5_enforces_py39_ast_and_future_annotations｜error｜NotImplementedError｜M1 Beat 1 red stub

## 發現

- 無

## 證據區塊

```json ac-trace-evidence
{"mode": "red", "run_type": "事後回放", "head": "8f8c20f211106d0c913783a3cc4476468fafe6e3", "spec_path": "docs/acceptance/mcts-engine-p2.md", "spec_hash": "4deab446c5b95bd479db7a4718c5fe026c3ff2f2", "approval_version": "v1", "cases": {"MCTS_S01_1": [{"test": "test_engine_config.EngineConfigTests::test_MCTS_S01_1_loads_valid_engine_config", "result": "error", "type": "NotImplementedError", "message": "M1 Beat 1 red stub"}], "MCTS_S01_2": [{"test": "test_engine_config.EngineConfigTests::test_MCTS_S01_2_rejects_out_of_bounds_ece_and_budgets", "result": "error", "type": "NotImplementedError", "message": "M1 Beat 1 red stub"}], "MCTS_S01_3": [{"test": "test_engine_config.EngineConfigTests::test_MCTS_S01_3_schema_check_matches_manifest_fixtures", "result": "error", "type": "NotImplementedError", "message": "M1 Beat 1 red stub"}], "MCTS_S01_4": [{"test": "test_engine_config.EngineConfigTests::test_MCTS_S01_4_pyproject_declares_zero_runtime_dependencies", "result": "failure", "type": "AssertionError", "message": "'>=3.8' != '>=3.9'"}], "MCTS_S01_5": [{"test": "test_engine_pysyntax.Py39SyntaxTests::test_MCTS_S01_5_enforces_py39_ast_and_future_annotations", "result": "error", "type": "NotImplementedError", "message": "M1 Beat 1 red stub"}]}, "tool": {"path": "/Users/eason/playground/workflow/bdd-acceptance/tools/ac_trace.py", "commit": "5308f2ef0e4ba3ec9d140403220869fb265239ef", "hash": "2387219ccdf6e7a71a1372792325d8b18cc9857d", "outside_worktree": true}, "external_tools": []}
```

本報告只保證規格、測試清單、本次結果與紅燈證據之間的對照；測試是否真的驗證了預期行為，需由審查核對交付證據。
