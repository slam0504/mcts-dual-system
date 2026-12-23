# 紅燈證據（--red）

結論：通過

本報告記錄選定案例的測試在目前 HEAD 全部失敗（紅燈）；只有結論為通過時才附證據區塊。

## 執行資訊

- 指令：PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 /Users/eason/playground/workflow/bdd-acceptance/tools/junit_runner.py --out {junit_dir} --pattern "test_package_wheel.py" tests
- 開始：2026-12-23T21:14:58.042+08:00
- 結束：2026-12-23T21:14:58.544+08:00
- 測試指令結束碼：1
- HEAD：d9f17e64f1e8cad9c7b206432af0744d1e6b154a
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
- 執行目錄：/Users/eason/playground/mcts-dual-system-p4/.scratch/ac-runs/e7d13c0d

## 紅燈結果

- MCTSP3_S04_1｜test_package_wheel.PackageWheelTests::test_MCTSP3_S04_1_setup_cfg_and_pyproject_metadata_zero_drift｜failure｜AssertionError｜Lists differ: ['setup.cfg is missing'] != []
- MCTSP3_S04_2｜test_package_wheel.PackageWheelTests::test_MCTSP3_S04_2_offline_build_wheel_contains_schemas_and_loads_externally｜failure｜AssertionError｜'mcts_engine/schemas/system1-request.schema.json' not found in {'mcts_engine/generators.py', 'mcts_engine/trajectory.py', 'mcts_engine/heuristics.py', 'mcts_engine/schema_check.py', 'mcts_engine-0.1.0.dist-info/METADATA', 'mcts_engine/schemas/__init__.py', 'mcts_engine/shadow.py', 'mcts_engine/tree.py', 'mcts_engine/parallel.py', 'mcts_engine/local_server.py', 'mcts_engine-0.1.0.dist-info/RECORD', 'mcts_engine/overlay.py', 'mcts_engine/engine.py', 'mcts_engine-0.1.0.dist-info/top_level.txt', 'mcts_engine/transport.py', 'mcts_engine-0.1.0.dist-info/WHEEL', 'mcts_engine/adapter.py', 'mcts_engine/context.py', 'mcts_engine/__init__.py', 'mcts_engine/config.py', 'mcts_engine/fake_evaluator.py', 'mcts_engine/models.py', 'mcts_engine/rollback.py', 'mcts_engine/errors.py'} : missing packaged schema in wheel: mcts_engine/schemas/system1-request.schema.json

## 發現

- 無

## 證據區塊

```json ac-trace-evidence
{"mode": "red", "run_type": "事後回放", "head": "d9f17e64f1e8cad9c7b206432af0744d1e6b154a", "spec_path": "docs/acceptance/mcts-engine-p3.md", "spec_hash": "db2acad884b57984493c853d3742a669ff0d2445", "approval_version": "v1", "cases": {"MCTSP3_S04_1": [{"test": "test_package_wheel.PackageWheelTests::test_MCTSP3_S04_1_setup_cfg_and_pyproject_metadata_zero_drift", "result": "failure", "type": "AssertionError", "message": "Lists differ: ['setup.cfg is missing'] != []"}], "MCTSP3_S04_2": [{"test": "test_package_wheel.PackageWheelTests::test_MCTSP3_S04_2_offline_build_wheel_contains_schemas_and_loads_externally", "result": "failure", "type": "AssertionError", "message": "'mcts_engine/schemas/system1-request.schema.json' not found in {'mcts_engine/generators.py', 'mcts_engine/trajectory.py', 'mcts_engine/heuristics.py', 'mcts_engine/schema_check.py', 'mcts_engine-0.1.0.dist-info/METADATA', 'mcts_engine/schemas/__init__.py', 'mcts_engine/shadow.py', 'mcts_engine/tree.py', 'mcts_engine/parallel.py', 'mcts_engine/local_server.py', 'mcts_engine-0.1.0.dist-info/RECORD', 'mcts_engine/overlay.py', 'mcts_engine/engine.py', 'mcts_engine-0.1.0.dist-info/top_level.txt', 'mcts_engine/transport.py', 'mcts_engine-0.1.0.dist-info/WHEEL', 'mcts_engine/adapter.py', 'mcts_engine/context.py', 'mcts_engine/__init__.py', 'mcts_engine/config.py', 'mcts_engine/fake_evaluator.py', 'mcts_engine/models.py', 'mcts_engine/rollback.py', 'mcts_engine/errors.py'} : missing packaged schema in wheel: mcts_engine/schemas/system1-request.schema.json"}]}, "tool": {"path": "/Users/eason/playground/workflow/bdd-acceptance/tools/ac_trace.py", "commit": "d4d3b564e6a329065244dd87d438892330a3656e", "hash": "2387219ccdf6e7a71a1372792325d8b18cc9857d", "outside_worktree": true}, "external_tools": []}
```

本報告只保證規格、測試清單、本次結果與紅燈證據之間的對照；測試是否真的驗證了預期行為，需由審查核對交付證據。
