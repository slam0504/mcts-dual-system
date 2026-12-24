# 紅燈證據（--red）

結論：通過

本報告記錄選定案例的測試在目前 HEAD 全部失敗（紅燈）；只有結論為通過時才附證據區塊。

## 執行資訊

- 指令：PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /opt/homebrew/bin/python3 /Users/eason/playground/workflow/bdd-acceptance/tools/junit_runner.py --out {junit_dir} --pattern "test_distill_overlay_write.py" tests
- 開始：2026-12-25T01:06:46.944+08:00
- 結束：2026-12-25T01:06:47.086+08:00
- 測試指令結束碼：1
- HEAD：f547544fd7ca04d5b5ca579c418d3a88d7839809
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
- 執行目錄：/Users/eason/playground/mcts-dual-system-p7/.scratch/ac-runs/a162fa13

## 紅燈結果

- MCTSP3_S09_1｜test_distill_overlay_write.DistillOverlayWriteTests::test_MCTSP3_S09_1_atomic_write_private_bytes_shares_hooks_fallback_and_cleans_on_error｜failure｜AssertionError｜Posix[51 chars]scratch/p3_s09_h7roehgw/private_store/stub.jsonl') != Posix[51 chars]scratch/p3_s09_h7roehgw/private_store/exports/dpo/train.jsonl')
- MCTSP3_S09_2｜test_distill_overlay_write.DistillOverlayWriteTests::test_MCTSP3_S09_2_atomic_write_private_bytes_fails_closed_on_traversal_symlink_and_public_modes｜failure｜AssertionError｜ContractViolation not raised

## 發現

- 無

## 證據區塊

```json ac-trace-evidence
{"mode": "red", "run_type": "事後回放", "head": "f547544fd7ca04d5b5ca579c418d3a88d7839809", "spec_path": "docs/acceptance/mcts-engine-p3.md", "spec_hash": "db2acad884b57984493c853d3742a669ff0d2445", "approval_version": "v1", "cases": {"MCTSP3_S09_1": [{"test": "test_distill_overlay_write.DistillOverlayWriteTests::test_MCTSP3_S09_1_atomic_write_private_bytes_shares_hooks_fallback_and_cleans_on_error", "result": "failure", "type": "AssertionError", "message": "Posix[51 chars]scratch/p3_s09_h7roehgw/private_store/stub.jsonl') != Posix[51 chars]scratch/p3_s09_h7roehgw/private_store/exports/dpo/train.jsonl')"}], "MCTSP3_S09_2": [{"test": "test_distill_overlay_write.DistillOverlayWriteTests::test_MCTSP3_S09_2_atomic_write_private_bytes_fails_closed_on_traversal_symlink_and_public_modes", "result": "failure", "type": "AssertionError", "message": "ContractViolation not raised"}]}, "tool": {"path": "/Users/eason/playground/workflow/bdd-acceptance/tools/ac_trace.py", "commit": "d4d3b564e6a329065244dd87d438892330a3656e", "hash": "2387219ccdf6e7a71a1372792325d8b18cc9857d", "outside_worktree": true}, "external_tools": []}
```

本報告只保證規格、測試清單、本次結果與紅燈證據之間的對照；測試是否真的驗證了預期行為，需由審查核對交付證據。
