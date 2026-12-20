# 紅燈證據（--red）

結論：通過

本報告記錄選定案例的測試在目前 HEAD 全部失敗（紅燈）；只有結論為通過時才附證據區塊。

## 執行資訊

- 指令：PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 /Users/eason/playground/workflow/bdd-acceptance/tools/junit_runner.py --out {junit_dir} --pattern "test_*.py" tests
- 開始：2026-12-21T02:46:52.205+08:00
- 結束：2026-12-21T02:53:41.004+08:00
- 測試指令結束碼：1
- HEAD：2d84deca4a2d18b3918e7f323905329ec92e2c08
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
- 執行目錄：/Users/eason/playground/mcts-dual-system-p5/.scratch/ac-runs/bb690c83

## 紅燈結果

- MCTS_S05_1｜test_system1_transport.System1TransportTests::test_MCTS_S05_1_http_transport_roundtrip_against_loopback_server｜error｜NotImplementedError｜M5 system_one not yet implemented
- MCTS_S05_2｜test_system1_transport.System1TransportTests::test_MCTS_S05_2_enforces_single_question_per_http_request｜error｜NotImplementedError｜M5 system_one not yet implemented
- MCTS_S05_3｜test_system1_transport.System1TransportTests::test_MCTS_S05_3_dispatches_isolated_noul_requests_in_parallel｜error｜NotImplementedError｜M5 system_one not yet implemented
- MCTS_S05_4｜test_system1_transport.System1TransportTests::test_MCTS_S05_4_maps_timeout_connection_and_http_errors｜error｜NotImplementedError｜M5 system_one not yet implemented
- MCTS_S05_5｜test_system1_transport.System1TransportTests::test_MCTS_S05_5_kev_client_bridge_thread_safe_without_mutating_timeout｜error｜NotImplementedError｜M5 system_one not yet implemented

## 發現

- 無

## 證據區塊

```json ac-trace-evidence
{"mode": "red", "run_type": "事後回放", "head": "2d84deca4a2d18b3918e7f323905329ec92e2c08", "spec_path": "docs/acceptance/mcts-engine-p2.md", "spec_hash": "4deab446c5b95bd479db7a4718c5fe026c3ff2f2", "approval_version": "v1", "cases": {"MCTS_S05_1": [{"test": "test_system1_transport.System1TransportTests::test_MCTS_S05_1_http_transport_roundtrip_against_loopback_server", "result": "error", "type": "NotImplementedError", "message": "M5 system_one not yet implemented"}], "MCTS_S05_2": [{"test": "test_system1_transport.System1TransportTests::test_MCTS_S05_2_enforces_single_question_per_http_request", "result": "error", "type": "NotImplementedError", "message": "M5 system_one not yet implemented"}], "MCTS_S05_3": [{"test": "test_system1_transport.System1TransportTests::test_MCTS_S05_3_dispatches_isolated_noul_requests_in_parallel", "result": "error", "type": "NotImplementedError", "message": "M5 system_one not yet implemented"}], "MCTS_S05_4": [{"test": "test_system1_transport.System1TransportTests::test_MCTS_S05_4_maps_timeout_connection_and_http_errors", "result": "error", "type": "NotImplementedError", "message": "M5 system_one not yet implemented"}], "MCTS_S05_5": [{"test": "test_system1_transport.System1TransportTests::test_MCTS_S05_5_kev_client_bridge_thread_safe_without_mutating_timeout", "result": "error", "type": "NotImplementedError", "message": "M5 system_one not yet implemented"}]}, "tool": {"path": "/Users/eason/playground/workflow/bdd-acceptance/tools/ac_trace.py", "commit": "5308f2ef0e4ba3ec9d140403220869fb265239ef", "hash": "2387219ccdf6e7a71a1372792325d8b18cc9857d", "outside_worktree": true}, "external_tools": []}
```

本報告只保證規格、測試清單、本次結果與紅燈證據之間的對照；測試是否真的驗證了預期行為，需由審查核對交付證據。
