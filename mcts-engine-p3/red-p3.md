# 紅燈證據（--red）

結論：通過

本報告記錄選定案例的測試在目前 HEAD 全部失敗（紅燈）；只有結論為通過時才附證據區塊。

## 執行資訊

- 指令：PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 /Users/eason/playground/workflow/bdd-acceptance/tools/junit_runner.py --out {junit_dir} --pattern "test_package_*.py" tests
- 開始：2026-12-23T18:42:39.041+08:00
- 結束：2026-12-23T18:42:39.244+08:00
- 測試指令結束碼：1
- HEAD：7dc1d95a60c1a99ae463e5458d54496bae9d7e64
- 規格：docs/acceptance/mcts-engine-p3.md
- 規格雜湊：db2acad884b57984493c853d3742a669ff0d2445
- 核准紀錄版本：v1
- Python 版本：3.9.6
- 作業系統：Darwin
- ac_trace.py 路徑：/Users/eason/playground/workflow/bdd-acceptance/tools/ac_trace.py
- ac_trace.py 內容雜湊：2387219ccdf6e7a71a1372792325d8b18cc9857d
- ac_trace.py 所在 commit：d4d3b564e6a329065244dd87d438892330a3656e
- ac_trace.py 位於受測工作目錄之外：是
- 執行型態：事後回放
- 執行目錄：/Users/eason/playground/mcts-dual-system-p3/.scratch/ac-runs/290ef694

## 紅燈結果

- MCTSP3_S01_1｜test_package_schema_resources.PackageSchemaResourcesTests::test_MCTSP3_S01_1_loads_packaged_schemas_zero_warnings_and_preserves_custom_dir｜error｜ModuleNotFoundError｜No module named 'mcts_engine.schemas'
- MCTSP3_S01_2｜test_package_schema_resources.PackageSchemaResourcesTests::test_MCTSP3_S01_2_loads_and_validates_in_external_cwd_subprocess｜failure｜AssertionError｜1 != 0 : external cwd subprocess failed: stdout='', stderr='Traceback (most recent call last):\n File "/Users/eason/playground/mcts-dual-system-p3/.scratch/mcts-p3-s01-2-cwd-tb_jopls/verify_external_cwd.py", line 15, in <module>\n loaded = schema_check.load_schema(name)\n File "/Users/eason/playground/mcts-dual-system-p3/.scratch/mcts-p3-s01-2-site-n82nwoh3/mcts_engine/schema_check.py", line 454, in load_schema\n raise ContractViolation(f"schema file unavailable: {schema_path.name}")\nmcts_engine.errors.ContractViolation: schema file unavailable: system1-request.schema.json\n'
- MCTSP3_S02_1｜test_package_schema_drift.PackageSchemaDriftTests::test_MCTSP3_S02_1_packaged_and_root_schemas_zero_drift_and_detects_tampering｜failure｜AssertionError｜Lists differ: ['packaged schema directory does not exist: schemas'] != []

## 發現

- 無

## 證據區塊

```json ac-trace-evidence
{"mode": "red", "run_type": "事後回放", "head": "7dc1d95a60c1a99ae463e5458d54496bae9d7e64", "spec_path": "docs/acceptance/mcts-engine-p3.md", "spec_hash": "db2acad884b57984493c853d3742a669ff0d2445", "approval_version": "v1", "cases": {"MCTSP3_S01_1": [{"test": "test_package_schema_resources.PackageSchemaResourcesTests::test_MCTSP3_S01_1_loads_packaged_schemas_zero_warnings_and_preserves_custom_dir", "result": "error", "type": "ModuleNotFoundError", "message": "No module named 'mcts_engine.schemas'"}], "MCTSP3_S01_2": [{"test": "test_package_schema_resources.PackageSchemaResourcesTests::test_MCTSP3_S01_2_loads_and_validates_in_external_cwd_subprocess", "result": "failure", "type": "AssertionError", "message": "1 != 0 : external cwd subprocess failed: stdout='', stderr='Traceback (most recent call last):\\n  File \"/Users/eason/playground/mcts-dual-system-p3/.scratch/mcts-p3-s01-2-cwd-tb_jopls/verify_external_cwd.py\", line 15, in <module>\\n    loaded = schema_check.load_schema(name)\\n  File \"/Users/eason/playground/mcts-dual-system-p3/.scratch/mcts-p3-s01-2-site-n82nwoh3/mcts_engine/schema_check.py\", line 454, in load_schema\\n    raise ContractViolation(f\"schema file unavailable: {schema_path.name}\")\\nmcts_engine.errors.ContractViolation: schema file unavailable: system1-request.schema.json\\n'"}], "MCTSP3_S02_1": [{"test": "test_package_schema_drift.PackageSchemaDriftTests::test_MCTSP3_S02_1_packaged_and_root_schemas_zero_drift_and_detects_tampering", "result": "failure", "type": "AssertionError", "message": "Lists differ: ['packaged schema directory does not exist: schemas'] != []"}]}, "tool": {"path": "/Users/eason/playground/workflow/bdd-acceptance/tools/ac_trace.py", "commit": "d4d3b564e6a329065244dd87d438892330a3656e", "hash": "2387219ccdf6e7a71a1372792325d8b18cc9857d", "outside_worktree": true}, "external_tools": []}
```

本報告只保證規格、測試清單、本次結果與紅燈證據之間的對照；測試是否真的驗證了預期行為，需由審查核對交付證據。
