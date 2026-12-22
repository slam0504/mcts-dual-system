# 紅燈證據（--red）

結論：通過

本報告記錄選定案例的測試在目前 HEAD 全部失敗（紅燈）；只有結論為通過時才附證據區塊。

## 執行資訊

- 指令：PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /usr/bin/python3 /Users/eason/playground/workflow/bdd-acceptance/tools/junit_runner.py --out {junit_dir} --pattern "test_bdd_trace.py" tests
- 開始：2026-12-22T20:48:38.401+08:00
- 結束：2026-12-22T20:48:38.569+08:00
- 測試指令結束碼：1
- HEAD：29f9d8bd20dab38f87178f0a406bd49b25286b10
- 規格：docs/acceptance/mcts-engine-p2.md
- 規格雜湊：4deab446c5b95bd479db7a4718c5fe026c3ff2f2
- 核准紀錄版本：v1
- Python 版本：3.9.6
- 作業系統：Darwin
- ac_trace.py 路徑：/Users/eason/playground/workflow/bdd-acceptance/tools/ac_trace.py
- ac_trace.py 內容雜湊：2387219ccdf6e7a71a1372792325d8b18cc9857d
- ac_trace.py 所在 commit：f80e2565127c96324ad39d9826e59caab9a501b9
- ac_trace.py 位於受測工作目錄之外：是
- 執行型態：事後回放
- 執行目錄：/Users/eason/playground/mcts-dual-system-p11/.scratch/ac-runs/5c308c33

## 紅燈結果

- MCTS_S12_4｜test_bdd_trace.BddTraceCheckerTests::test_MCTS_S12_4_verify_bdd_trace_passes_on_complete_repository｜error｜NotImplementedError｜verify_bdd_trace is not implemented yet
- MCTS_S12_5｜test_bdd_trace.BddTraceCheckerTests::test_MCTS_S12_5_detects_missing_ac_assert_and_duplicate_or_unregistered_ids｜failure｜AssertionError｜'Traceback' unexpectedly found in 'Traceback (most recent call last):\n File "/Users/eason/playground/mcts-dual-system-p11/scripts/verify_bdd_trace.py", line 32, in <module>\n sys.exit(main())\n File "/Users/eason/playground/mcts-dual-system-p11/scripts/verify_bdd_trace.py", line 28, in main\n raise NotImplementedError("verify_bdd_trace is not implemented yet")\nNotImplementedError: verify_bdd_trace is not implemented yet\n'
- MCTS_S12_6｜test_bdd_trace.BddTraceCheckerTests::test_MCTS_S12_6_detects_missing_or_drifted_core_feature_tag_mappings｜failure｜AssertionError｜'Traceback' unexpectedly found in 'Traceback (most recent call last):\n File "/Users/eason/playground/mcts-dual-system-p11/scripts/verify_bdd_trace.py", line 32, in <module>\n sys.exit(main())\n File "/Users/eason/playground/mcts-dual-system-p11/scripts/verify_bdd_trace.py", line 28, in main\n raise NotImplementedError("verify_bdd_trace is not implemented yet")\nNotImplementedError: verify_bdd_trace is not implemented yet\n'

## 發現

- 無

## 證據區塊

```json ac-trace-evidence
{"mode": "red", "run_type": "事後回放", "head": "29f9d8bd20dab38f87178f0a406bd49b25286b10", "spec_path": "docs/acceptance/mcts-engine-p2.md", "spec_hash": "4deab446c5b95bd479db7a4718c5fe026c3ff2f2", "approval_version": "v1", "cases": {"MCTS_S12_4": [{"test": "test_bdd_trace.BddTraceCheckerTests::test_MCTS_S12_4_verify_bdd_trace_passes_on_complete_repository", "result": "error", "type": "NotImplementedError", "message": "verify_bdd_trace is not implemented yet"}], "MCTS_S12_5": [{"test": "test_bdd_trace.BddTraceCheckerTests::test_MCTS_S12_5_detects_missing_ac_assert_and_duplicate_or_unregistered_ids", "result": "failure", "type": "AssertionError", "message": "'Traceback' unexpectedly found in 'Traceback (most recent call last):\\n  File \"/Users/eason/playground/mcts-dual-system-p11/scripts/verify_bdd_trace.py\", line 32, in <module>\\n    sys.exit(main())\\n  File \"/Users/eason/playground/mcts-dual-system-p11/scripts/verify_bdd_trace.py\", line 28, in main\\n    raise NotImplementedError(\"verify_bdd_trace is not implemented yet\")\\nNotImplementedError: verify_bdd_trace is not implemented yet\\n'"}], "MCTS_S12_6": [{"test": "test_bdd_trace.BddTraceCheckerTests::test_MCTS_S12_6_detects_missing_or_drifted_core_feature_tag_mappings", "result": "failure", "type": "AssertionError", "message": "'Traceback' unexpectedly found in 'Traceback (most recent call last):\\n  File \"/Users/eason/playground/mcts-dual-system-p11/scripts/verify_bdd_trace.py\", line 32, in <module>\\n    sys.exit(main())\\n  File \"/Users/eason/playground/mcts-dual-system-p11/scripts/verify_bdd_trace.py\", line 28, in main\\n    raise NotImplementedError(\"verify_bdd_trace is not implemented yet\")\\nNotImplementedError: verify_bdd_trace is not implemented yet\\n'"}]}, "tool": {"path": "/Users/eason/playground/workflow/bdd-acceptance/tools/ac_trace.py", "commit": "f80e2565127c96324ad39d9826e59caab9a501b9", "hash": "2387219ccdf6e7a71a1372792325d8b18cc9857d", "outside_worktree": true}, "external_tools": []}
```

本報告只保證規格、測試清單、本次結果與紅燈證據之間的對照；測試是否真的驗證了預期行為，需由審查核對交付證據。
