# 紅燈證據（--red）

結論：通過

本報告記錄選定案例的測試在目前 HEAD 全部失敗（紅燈）；只有結論為通過時才附證據區塊。

## 執行資訊

- 指令：PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /usr/bin/python3 /Users/eason/playground/workflow/bdd-acceptance/tools/junit_runner.py --out {junit_dir} --pattern "test_*.py" tests
- 開始：2026-12-21T18:44:57.499+08:00
- 結束：2026-12-21T18:56:16.460+08:00
- 測試指令結束碼：1
- HEAD：dff37136fdb89bd63db9815667b39bc2d60ceb96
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
- 執行目錄：/Users/eason/playground/mcts-dual-system-p8/.scratch/ac-runs/ee43b8e1

## 紅燈結果

- MCTS_S08_1｜test_trajectory_overlay.TrajectoryOverlayTests::test_MCTS_S08_1_resolves_tri_state_private_dir_and_whitespace_public_mode｜error｜NotImplementedError｜M8 Beat 1 red stub
- MCTS_S08_2｜test_trajectory_overlay.TrajectoryOverlayTests::test_MCTS_S08_2_rejects_repo_root_and_public_subdirs_or_symlinks｜error｜NotImplementedError｜M8 Beat 1 red stub
- MCTS_S08_3｜test_trajectory_overlay.TrajectoryOverlayTests::test_MCTS_S08_3_rejects_traversal_tilde_absolute_and_escaping_symlinks｜error｜NotImplementedError｜M8 Beat 1 red stub
- MCTS_S08_4｜test_trajectory_store.TrajectoryStoreTests::test_MCTS_S08_4_writes_schema_valid_chosen_rejected_trajectory_to_private_dir｜error｜NotImplementedError｜M8 Beat 1 red stub
- MCTS_S08_5｜test_trajectory_store.TrajectoryStoreTests::test_MCTS_S08_5_fails_closed_when_public_or_unavailable_with_zero_files_written｜error｜NotImplementedError｜M8 Beat 1 red stub
- MCTS_S08_6｜test_trajectory_store.TrajectoryStoreTests::test_MCTS_S08_6_returns_no_rejected_branches_outcome_when_unpruned｜error｜NotImplementedError｜M8 Beat 1 red stub
- MCTS_S08_7｜test_trajectory_store.TrajectoryStoreTests::test_MCTS_S08_7_prevents_symlink_swap_race_during_atomic_write｜error｜NotImplementedError｜M8 Beat 1 red stub

## 發現

- 無

## 證據區塊

```json ac-trace-evidence
{"mode": "red", "run_type": "事後回放", "head": "dff37136fdb89bd63db9815667b39bc2d60ceb96", "spec_path": "docs/acceptance/mcts-engine-p2.md", "spec_hash": "4deab446c5b95bd479db7a4718c5fe026c3ff2f2", "approval_version": "v1", "cases": {"MCTS_S08_1": [{"test": "test_trajectory_overlay.TrajectoryOverlayTests::test_MCTS_S08_1_resolves_tri_state_private_dir_and_whitespace_public_mode", "result": "error", "type": "NotImplementedError", "message": "M8 Beat 1 red stub"}], "MCTS_S08_2": [{"test": "test_trajectory_overlay.TrajectoryOverlayTests::test_MCTS_S08_2_rejects_repo_root_and_public_subdirs_or_symlinks", "result": "error", "type": "NotImplementedError", "message": "M8 Beat 1 red stub"}], "MCTS_S08_3": [{"test": "test_trajectory_overlay.TrajectoryOverlayTests::test_MCTS_S08_3_rejects_traversal_tilde_absolute_and_escaping_symlinks", "result": "error", "type": "NotImplementedError", "message": "M8 Beat 1 red stub"}], "MCTS_S08_4": [{"test": "test_trajectory_store.TrajectoryStoreTests::test_MCTS_S08_4_writes_schema_valid_chosen_rejected_trajectory_to_private_dir", "result": "error", "type": "NotImplementedError", "message": "M8 Beat 1 red stub"}], "MCTS_S08_5": [{"test": "test_trajectory_store.TrajectoryStoreTests::test_MCTS_S08_5_fails_closed_when_public_or_unavailable_with_zero_files_written", "result": "error", "type": "NotImplementedError", "message": "M8 Beat 1 red stub"}], "MCTS_S08_6": [{"test": "test_trajectory_store.TrajectoryStoreTests::test_MCTS_S08_6_returns_no_rejected_branches_outcome_when_unpruned", "result": "error", "type": "NotImplementedError", "message": "M8 Beat 1 red stub"}], "MCTS_S08_7": [{"test": "test_trajectory_store.TrajectoryStoreTests::test_MCTS_S08_7_prevents_symlink_swap_race_during_atomic_write", "result": "error", "type": "NotImplementedError", "message": "M8 Beat 1 red stub"}]}, "tool": {"path": "/Users/eason/playground/workflow/bdd-acceptance/tools/ac_trace.py", "commit": "5308f2ef0e4ba3ec9d140403220869fb265239ef", "hash": "2387219ccdf6e7a71a1372792325d8b18cc9857d", "outside_worktree": true}, "external_tools": []}
```

本報告只保證規格、測試清單、本次結果與紅燈證據之間的對照；測試是否真的驗證了預期行為，需由審查核對交付證據。
