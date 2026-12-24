# 紅燈證據（--red）

結論：通過

本報告記錄選定案例的測試在目前 HEAD 全部失敗（紅燈）；只有結論為通過時才附證據區塊。

## 執行資訊

- 指令：PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /opt/homebrew/bin/python3 /Users/eason/playground/workflow/bdd-acceptance/tools/junit_runner.py --out {junit_dir} --pattern "test_*.py" tests
- 開始：2026-12-25T02:37:42.970+08:00
- 結束：2026-12-25T02:53:58.532+08:00
- 測試指令結束碼：1
- HEAD：f16234d476e59066a18db5c1b1fca9a51b2a2560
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
- 執行目錄：/Users/eason/playground/mcts-dual-system-p8/.scratch/ac-runs/278d8ef2

## 紅燈結果

- MCTSP3_S10_1｜test_distill_expert.DistillExpertTests::test_MCTSP3_S10_1_exports_expert_iteration_with_schema_validation_id_only_and_determinism｜failure｜AssertionError｜'expert_train' not found in {}
- MCTSP3_S11_1｜test_distill_dpo.DistillDpoTests::test_MCTSP3_S11_1_pairs_same_parent_strictly_above_min_margin_and_rejects_negative｜failure｜AssertionError｜'dpo_train' not found in {}
- MCTSP3_S12_1｜test_distill_split.DistillSplitTests::test_MCTSP3_S12_1_splits_by_normalized_task_hash_with_zero_task_or_tree_leakage｜failure｜AssertionError｜'expert_train' not found in {}
- MCTSP3_S12_2｜test_distill_split.DistillSplitTests::test_MCTSP3_S12_2_fails_closed_on_missing_blank_or_contradictory_task_map｜failure｜AssertionError｜ContractViolation not raised
- MCTSP3_S13_1｜test_distill_private_write.DistillPrivateWriteTests::test_MCTSP3_S13_1_writes_datasets_only_to_private_dir_and_fails_closed_on_public_or_missing｜failure｜AssertionError｜'expert_train' not found in {}

## 發現

- 無

## 證據區塊

```json ac-trace-evidence
{"mode": "red", "run_type": "事後回放", "head": "f16234d476e59066a18db5c1b1fca9a51b2a2560", "spec_path": "docs/acceptance/mcts-engine-p3.md", "spec_hash": "db2acad884b57984493c853d3742a669ff0d2445", "approval_version": "v1", "cases": {"MCTSP3_S10_1": [{"test": "test_distill_expert.DistillExpertTests::test_MCTSP3_S10_1_exports_expert_iteration_with_schema_validation_id_only_and_determinism", "result": "failure", "type": "AssertionError", "message": "'expert_train' not found in {}"}], "MCTSP3_S11_1": [{"test": "test_distill_dpo.DistillDpoTests::test_MCTSP3_S11_1_pairs_same_parent_strictly_above_min_margin_and_rejects_negative", "result": "failure", "type": "AssertionError", "message": "'dpo_train' not found in {}"}], "MCTSP3_S12_1": [{"test": "test_distill_split.DistillSplitTests::test_MCTSP3_S12_1_splits_by_normalized_task_hash_with_zero_task_or_tree_leakage", "result": "failure", "type": "AssertionError", "message": "'expert_train' not found in {}"}], "MCTSP3_S12_2": [{"test": "test_distill_split.DistillSplitTests::test_MCTSP3_S12_2_fails_closed_on_missing_blank_or_contradictory_task_map", "result": "failure", "type": "AssertionError", "message": "ContractViolation not raised"}], "MCTSP3_S13_1": [{"test": "test_distill_private_write.DistillPrivateWriteTests::test_MCTSP3_S13_1_writes_datasets_only_to_private_dir_and_fails_closed_on_public_or_missing", "result": "failure", "type": "AssertionError", "message": "'expert_train' not found in {}"}]}, "tool": {"path": "/Users/eason/playground/workflow/bdd-acceptance/tools/ac_trace.py", "commit": "d4d3b564e6a329065244dd87d438892330a3656e", "hash": "2387219ccdf6e7a71a1372792325d8b18cc9857d", "outside_worktree": true}, "external_tools": []}
```

本報告只保證規格、測試清單、本次結果與紅燈證據之間的對照；測試是否真的驗證了預期行為，需由審查核對交付證據。
