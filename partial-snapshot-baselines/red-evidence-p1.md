# 紅燈證據（--red）

結論：通過

本報告記錄選定案例的測試在目前 HEAD 全部失敗（紅燈）；只有結論為通過時才附證據區塊。

## 執行資訊

- 指令：PYTHONPATH=src python3 /Users/eason/playground/workflow/bdd-acceptance/tools/junit_runner.py --out {junit_dir} --pattern test_partial_snapshot_baselines_bdd.py tests
- 開始：2027-01-02T12:55:01.642+08:00
- 結束：2027-01-02T13:09:16.189+08:00
- 測試指令結束碼：1
- HEAD：057b8503e62aa55e688229a347ec6cbb46d8fc14
- 規格：docs/acceptance/partial-snapshot-baselines.md
- 規格雜湊：8bb5d4ec0808adb391dabd8ca95f3d134b337d72
- 核准紀錄版本：v1
- Python 版本：3.9.6
- 作業系統：Darwin
- ac_trace.py 路徑：/Users/eason/playground/workflow/bdd-acceptance/tools/ac_trace.py
- ac_trace.py 內容雜湊：2387219ccdf6e7a71a1372792325d8b18cc9857d
- ac_trace.py 所在 commit：a3c70e840fb8f8d8313e72078485fca9ca54b20f
- ac_trace.py 位於受測工作目錄之外：是
- 執行型態：事後回放
- 執行目錄：/Users/eason/playground/mcts-dual-system-p1/.scratch/ac-runs/0f23d624

## 紅燈結果

- MCTSSB_S01_1｜test_partial_snapshot_baselines_bdd.PartialSnapshotBaselinesBddTests::test_MCTSSB_S01_1_partial_snapshot_preserved_on_l2_faults_and_cli_save｜error｜AttributeError｜'DecisionEngine' object has no attribute 'last_partial_search_tree_snapshot'
- MCTSSB_S01_2｜test_partial_snapshot_baselines_bdd.PartialSnapshotBaselinesBddTests::test_MCTSSB_S01_2_private_fail_closed_o_excl_and_shadow_isolation｜error｜AttributeError｜'DecisionEngine' object has no attribute 'last_partial_search_tree_snapshot'
- MCTSSB_S02_1｜test_partial_snapshot_baselines_bdd.PartialSnapshotBaselinesBddTests::test_MCTSSB_S02_1_benchmark_baselines_deterministic_and_rejects_invalid_args｜failure｜AssertionError｜2 != 0 : /Applications/Xcode.app/Contents/Developer/usr/bin/python3: can't open file '/Users/eason/playground/mcts-dual-system-p1/scripts/benchmark_baselines.py': [Errno 2] No such file or directory

## 發現

- 無

## 證據區塊

```json ac-trace-evidence
{"mode": "red", "run_type": "事後回放", "head": "057b8503e62aa55e688229a347ec6cbb46d8fc14", "spec_path": "docs/acceptance/partial-snapshot-baselines.md", "spec_hash": "8bb5d4ec0808adb391dabd8ca95f3d134b337d72", "approval_version": "v1", "cases": {"MCTSSB_S01_1": [{"test": "test_partial_snapshot_baselines_bdd.PartialSnapshotBaselinesBddTests::test_MCTSSB_S01_1_partial_snapshot_preserved_on_l2_faults_and_cli_save", "result": "error", "type": "AttributeError", "message": "'DecisionEngine' object has no attribute 'last_partial_search_tree_snapshot'"}], "MCTSSB_S01_2": [{"test": "test_partial_snapshot_baselines_bdd.PartialSnapshotBaselinesBddTests::test_MCTSSB_S01_2_private_fail_closed_o_excl_and_shadow_isolation", "result": "error", "type": "AttributeError", "message": "'DecisionEngine' object has no attribute 'last_partial_search_tree_snapshot'"}], "MCTSSB_S02_1": [{"test": "test_partial_snapshot_baselines_bdd.PartialSnapshotBaselinesBddTests::test_MCTSSB_S02_1_benchmark_baselines_deterministic_and_rejects_invalid_args", "result": "failure", "type": "AssertionError", "message": "2 != 0 : /Applications/Xcode.app/Contents/Developer/usr/bin/python3: can't open file '/Users/eason/playground/mcts-dual-system-p1/scripts/benchmark_baselines.py': [Errno 2] No such file or directory"}]}, "tool": {"path": "/Users/eason/playground/workflow/bdd-acceptance/tools/ac_trace.py", "commit": "a3c70e840fb8f8d8313e72078485fca9ca54b20f", "hash": "2387219ccdf6e7a71a1372792325d8b18cc9857d", "outside_worktree": true}, "external_tools": []}
```

本報告只保證規格、測試清單、本次結果與紅燈證據之間的對照；測試是否真的驗證了預期行為，需由審查核對交付證據。
