M6（p6，`平行評估、降級備援與單輪預算`）已完成第 1 輪獨立審計與階段審查之全部三項 C7 阻塞與在途平行屏障建議修正、雙版本驗證與遠端推送，最新 R2 受審頂端 SHA 為 `22dab19ce2a555cb349ce5886d5f7b457a92091f`。

- **嚴格檔案邊界與零刪行增量測試**：階段分支 `feat/mcts-engine-p2-p6` 相對基準 `mcts-engine-p2-base-v3`（`adb96b42d832fa38d5c41b4004018b35b44c4907`）僅新增 `src/mcts_engine/heuristics.py`、`src/mcts_engine/parallel.py`、`tests/test_system1_parallel.py` 與 `tests/test_system1_fallback.py`；相對 Beat 1 紅燈 commit `7c4a8b45593a3dc1d5e614dc52b315db8931847a` 之測試檔差異 `git diff --numstat 7c4a8b45593a3dc1d5e614dc52b315db8931847a 22dab19ce2a555cb349ce5886d5f7b457a92091f -- tests/` 為 `451 0 tests/test_system1_parallel.py`（刪除行數為 `0`，未新增任何未登記 `def test_*` 方法）。
- **R2 阻塞 A 修正（丟棄在途取消或回滾之遲到遠端結果，C7）**：`RoundGate.is_closed`／`is_rolled_back` 執行緒安全同步外部 `is_rolled_back` 回呼並鎖定 `_rolled_back = True` 與 `round_cancelled.set()`；三個背景 worker 於遠端呼叫返回後即重驗 `gate.is_closed`，且主執行緒於 Stage 1–3 採納任何 `fut.result()` 前先執行 `_sync_rollback_to_gate` 與 `gate.is_closed` 檢查，徹底丟棄在途取消或回滾後才完成的遲到結果。
- **R2 阻塞 B 修正（預算耗盡直走記憶體內 `HeuristicRules`，C7）**：`ParallelEvaluator` 新增 `_select_backup_evaluator(timed_out=..., eval_deadline=...)`，當 `timed_out` 為真或 `eval_deadline - clock() <= 0` 時強制直接回傳純記憶體 `self._heuristic_rules`（零呼叫 `local_lightweight_model`），僅於未逾時且預算仍有餘裕之局部錯誤或離線模式才走 `self._fallback`。
- **R2 阻塞 C 修正（移除時鐘函式身分分流，統一截止時間等待計算，C7）**：徹底移除 `self._clock is time.monotonic` 判斷，所有可呼叫單調時鐘統一依 `eval_deadline - now` 與 `round_deadline - now` 計算階段 `wait` 逾時上限，確保注入包裝時鐘（如 `lambda: time.monotonic()`）與提交延遲下仍嚴格於單輪預算內截止返回。
- **雙版本測試、50 次壓力測試與架構邊界驗證全數通過**：`PY_OLD`（Python 3.9.6）與 `PY_NEW`（Python 3.15.2）連續 50 次獨立程序執行 `test_MCTS_S06_2` 皆 50/50 零閃爍，執行 `unittest discover -s tests -p "test_system1_*.py" -v`（13/13 `OK`）、`test_engine_pysyntax.py`（1/1 `OK`）與 `scripts/verify_arch.py --all --require-clean-git`（`PASS`）全數通過，並已推送至 `origin/feat/mcts-engine-p2-p6`。

## 目前狀態

| 項目 | 內容 |
|---|---|
| 階段／里程碑 | `p6` / `M6: 平行評估、降級備援與單輪預算`（R2 待審） |
| 分支／Worktree | `feat/mcts-engine-p2-p6`（`../mcts-dual-system-p6`） |
| 基準 Commit SHA | `adb96b42d832fa38d5c41b4004018b35b44c4907`（`mcts-engine-p2-base-v3`） |
| Beat 1 紅燈 SHA | `7c4a8b45593a3dc1d5e614dc52b315db8931847a`（`red-p6.md`，`--pattern "test_*.py"`） |
| R1 受審 SHA | `fc8c69fd476ed7fbebd24327723cdf749d86c85c`（`review-p6-r1.md`） |
| 最新 R2 受審頂端 SHA | `22dab19ce2a555cb349ce5886d5f7b457a92091f` |
| 變更檔案 | `src/mcts_engine/heuristics.py`、`src/mcts_engine/parallel.py`、`tests/test_system1_parallel.py`、`tests/test_system1_fallback.py` |

## 已做的決定

- **決定性 `HeuristicRules`、可注入 `LocalEvaluatorProtocol` 與預算耗盡快速通道（C7、C8）**：`HeuristicRules` 全程純記憶體零 I/O，所有三原語回傳 `source="fallback"` 與決定性 `latency_ms=0.0`；`FallbackEvaluator` 包裝 `local_lightweight_model` 時強制驗證契約並將 `source` 正規化為 `"fallback"`，異常時安全退回 `HeuristicRules`。`ParallelEvaluator._select_backup_evaluator` 在 `timed_out` 或 `eval_deadline - clock() <= 0` 時強制繞過 `local_lightweight_model` 直接走 `self._heuristic_rules`，杜絕同步本地模型拖過單輪預算上限。
- **單輪預算餘裕公式、階段前零派發檢查與統一時鐘等待上限（C7）**：`ParallelEvaluator.evaluate_round` 實作 `round_deadline = min(eff_run_deadline, now + per_round_ms / 1000.0)`、`reserve_s = min(0.2, 0.2 * per_round_s)`、`eval_deadline = round_deadline - reserve_s`；每階段啟動前先檢查 `eval_deadline - clock() <= 0` 與 `gate.is_closed`。Stage 1–3 等待逾時統一由 `_compute_stage_wait_timeout(eval_deadline, round_deadline)` 依當下時鐘讀值計算（不再區分 `time.monotonic` 函式身分）：`eval_deadline` 尚有餘裕時取 `eval_deadline - now`，僅在 `eval_deadline` 剛跨越且 `round_deadline - now > 0.02` 時提供 `min(0.025, rem_round * 0.25)` 之微收尾窗口，確保真實或包裝單調時鐘與步進假時鐘皆無競爭且不超單輪預算。
- **`RoundGate` 原子鎖定、在途取消／回滾結果丟棄與雙路徑回收（C7）**：三個背景 worker 皆為模組頂層純函式；`RoundGate.try_acquire`、`is_closed` 與 `is_rolled_back` 皆於 `threading.Lock` 內同步外部回滾回呼並鎖定取消事件；worker 自 `adapter` 返回後與主執行緒 Stage 1–3 收集 `done` future 時均重驗 `gate.is_closed`，確保已取得許可但在途中發生 `cancel()`、`trigger_rollback()` 或外部回滾的遲到結果一律丟棄（視為 `None` 改走備援）；逾時分支執行 `gate.cancel()` 與 `executor.shutdown(wait=False, cancel_futures=True)`，正常完成分支於 `finally` 執行 `executor.shutdown(wait=True)`。
- **終止態跳過 `Score`、局部降級、嚴格保序與雙屏障在途平行驗證（C2、C8）**：`Noul` 判定 `constraint_violated`（`0.0`）與 `goal_reached`（`1.0`）皆標記 `is_terminal=True` 並跳過 `Score`，僅 `outcome == "continue"` 進入 Stage 3；局部節點錯誤僅降級該節點並按 Top-K 索引保序回傳；測試以 `threading.Barrier(2, timeout=2.0)` 與原子在途峰值計數（`peak >= 2`）鎖定 Stage 2 `Noul` 與 Stage 3 `Score` 之真實跨執行緒平行度。

## 已驗證／未驗證

- **已驗證**：
  - Beat 1 紅燈證據：`ac_trace.py --red MCTS_S06_1 ... MCTS_S06_7 --phase mcts-engine-p2-p6`（`--pattern "test_*.py"`）→ exit `0`（`red-p6.md` 結論：通過）。
  - R2 部分驗收：`ac_trace.py --run --cases MCTS_S06_1 ... MCTS_S06_7`（`--pattern "test_*.py"`）→ exit `3`（`partial-run-p6-r2.md` 結論：通過，7/7 全過）。
  - `PY_OLD`（Python 3.9.6）執行 `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_system1_*.py" -v` → 13/13 `OK`、`test_engine_pysyntax.py` → 1/1 `OK`、`test_MCTS_S06_2` 獨立程序連跑 50 次 → 50/50 `PASS`、`scripts/verify_arch.py --all --require-clean-git` → `PASS`。
  - `PY_NEW`（Python 3.15.2）執行 `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_system1_*.py" -v` → 13/13 `OK`、`test_engine_*.py` → 15/15 `OK`、`test_MCTS_S06_2` 獨立程序連跑 50 次 → 50/50 `PASS`、`scripts/verify_arch.py --all --require-clean-git` → `PASS`。
  - 紅燈後測試檔差異核對：`git diff --numstat 7c4a8b45593a3dc1d5e614dc52b315db8931847a 22dab19ce2a555cb349ce5886d5f7b457a92091f -- tests/` 為 `451 0 tests/test_system1_parallel.py`（刪除欄為 `0`，零刪改既有測試行、零新增未登記 `def test_*`）。
  - 遠端推送：`git push origin feat/mcts-engine-p2-p6` 已將 `22dab19ce2a555cb349ce5886d5f7b457a92091f` 推送至遠端。
- **待執行（R2 審查與合併閘門）**：
  - 整合者對 `22dab19ce2a555cb349ce5886d5f7b457a92091f` 執行 R2 獨立里程碑審計與階段程式碼審查（`review-p6-r2.md`）。
  - 審查通過後於整合分支 `feat/mcts-engine-p2` 依序合併與執行完整 `ac_trace.py --run` 驗證。

## 下一步

1. 對 `22dab19ce2a555cb349ce5886d5f7b457a92091f` 執行 R2 獨立審查與審計。
2. 通過後由整合者提交紀錄分支並於整合分支執行 4.5 squash 合併與 4.6 完整驗收。

## 環境設定

- 必要環境變數：`PYTHONDONTWRITEBYTECODE=1`、`PYTHONPATH=src`
- 雙版本直譯器：`PY_OLD`（Python 3.9.6）與 `PY_NEW`（Python 3.15.2）

## 相關連結

- `docs/acceptance/mcts-engine-p2.md`
- `docs/acceptance/mcts-engine-p2.tests.md`
- `features/system1-degradation-rollback.feature`
- `src/mcts_engine/heuristics.py`
- `src/mcts_engine/parallel.py`
- `tests/test_system1_parallel.py`
- `tests/test_system1_fallback.py`
- `../mcts-dual-system-records/mcts-engine-p2/red-p6.md`
- `../mcts-dual-system-records/mcts-engine-p2/partial-run-p6-r2.md`
- `../mcts-dual-system-records/mcts-engine-p2/review-p6-r1.md`
