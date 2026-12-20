M6（p6，`平行評估、降級備援與單輪預算`）已完成兩拍式紅綠燈開發、送審前假時鐘排程競爭精準修正、雙版本驗證與遠端推送，最新 R1 受審頂端 SHA 為 `fc8c69fd476ed7fbebd24327723cdf749d86c85c`。

- **嚴格檔案邊界**：階段分支 `feat/mcts-engine-p2-p6` 相對基準 `mcts-engine-p2-base-v3`（`adb96b42d832fa38d5c41b4004018b35b44c4907`）僅新增 `src/mcts_engine/heuristics.py`、`src/mcts_engine/parallel.py`、`tests/test_system1_parallel.py` 與 `tests/test_system1_fallback.py`，未改動任何其他追蹤中檔案。
- **Beat 1 直達目標方法真紅燈採證（`7c4a8b45593a3dc1d5e614dc52b315db8931847a`）**：保留建構子與參數驗證，僅於受測目標方法拋出 `NotImplementedError("M6 target method not yet implemented")`，以 `--pattern "test_*.py"` 執行 `ac_trace.py --red` 採證通過（`red-p6.md` 結論：通過，7 案皆直達目標方法失敗）。
- **Beat 2 綠燈實作（`fdc8cc676fbcbc8a236c44eb282407bdfad33e2f`）與假時鐘競爭修正（`fc8c69fd476ed7fbebd24327723cdf749d86c85c`）**：完成 `HeuristicRules`、`LocalEvaluatorProtocol`、`FallbackEvaluator`、`RoundGate` 與 `ParallelEvaluator` 三階段平行管線；並於 `ParallelEvaluator._compute_stage_wait_timeout` 在注入非 `time.monotonic` 之決定性假時鐘時沿用階段入口餘裕（`rem_stage1/2/3`）作為 `concurrent.futures.wait` 逾時上限，消除 worker 執行緒推進假時鐘與主執行緒取樣間的排程競爭（真實 `time.monotonic` 仍即時扣除提交開銷）；紅燈後零修改測試檔（`git diff --numstat 7c4a8b45593a3dc1d5e614dc52b315db8931847a fc8c69fd476ed7fbebd24327723cdf749d86c85c -- tests/` 為空，刪除行數 `0`）。
- **雙版本測試與架構邊界驗證全數通過**：`PY_OLD`（Python 3.9.6）與 `PY_NEW`（Python 3.15.2）連續 50 次執行 `test_MCTS_S06_2` 皆 50/50 零閃爍，執行 `unittest discover -s tests -p "test_system1_*.py" -v`（13/13 `OK`）、`test_engine_pysyntax.py`（1/1 `OK`）與 `scripts/verify_arch.py --all --require-clean-git`（`PASS`）全數通過，並已推送至 `origin/feat/mcts-engine-p2-p6`。

## 目前狀態

| 項目 | 內容 |
|---|---|
| 階段／里程碑 | `p6` / `M6: 平行評估、降級備援與單輪預算`（R1 待審） |
| 分支／Worktree | `feat/mcts-engine-p2-p6`（`../mcts-dual-system-p6`） |
| 基準 Commit SHA | `adb96b42d832fa38d5c41b4004018b35b44c4907`（`mcts-engine-p2-base-v3`） |
| Beat 1 紅燈 SHA | `7c4a8b45593a3dc1d5e614dc52b315db8931847a`（`red-p6.md`，`--pattern "test_*.py"`） |
| 最新 R1 受審頂端 SHA | `fc8c69fd476ed7fbebd24327723cdf749d86c85c` |
| 變更檔案 | `src/mcts_engine/heuristics.py`、`src/mcts_engine/parallel.py`、`tests/test_system1_parallel.py`、`tests/test_system1_fallback.py` |

## 已做的決定

- **決定性 `HeuristicRules` 與可注入 `LocalEvaluatorProtocol`（C8）**：`HeuristicRules` 全程純記憶體零 I/O，所有三原語回傳 `source="fallback"` 與決定性 `latency_ms=0.0`；`Choice` 結合候選先驗機率與目標詞彙重疊正權重正規化為機率總和 `1.0` 並於平手時嚴格依原始候選索引裁決（C5）；`Noul` 嚴格遵守 `constraint_violated` > `goal_reached` > `continue` 三態優先序；`FallbackEvaluator` 包裝 `local_lightweight_model` 時強制驗證契約並將 `source` 正規化為 `"fallback"`，若注入評估器拋錯或越界亦安全退回 `HeuristicRules`。
- **單輪預算餘裕公式、階段前零派發檢查與假時鐘 wait 排程競爭修正（C7）**：`ParallelEvaluator.evaluate_round` 逐字實作 `round_deadline = min(eff_run_deadline, now + per_round_ms / 1000.0)`、`reserve_s = min(0.2, 0.2 * per_round_s)`、`eval_deadline = round_deadline - reserve_s`；`Choice`、平行 `Noul`、存活節點平行 `Score` 每階段啟動前先檢查 `eval_deadline - clock() <= 0` 與 `gate.is_closed`，耗盡時零建立／零提交 executor 工作，直接在主執行緒同步走 fallback。Stage 1–3 等待逾時改由 `_compute_stage_wait_timeout(eval_deadline, rem_stageN)` 計算：若為真實 `time.monotonic` 則即時扣除提交開銷；若為注入之決定性假時鐘則使用階段入口 `rem_stageN`，消除 worker 執行中推進假時鐘與主執行緒進入 `concurrent.futures.wait` 間的排程競爭。
- **`RoundGate` 原子鎖定、執行緒隔離與雙路徑回收（C7）**：三個背景 worker 皆為模組頂層純函式（僅接收不可變 `StateSnapshot`、`Candidate` 元組、`RoundGate` 與唯讀呼叫參數，零共享可變容器）；`RoundGate.try_acquire` 以 `threading.Lock` 原子保護取消／回滾／預算檢查與派發計數遞增；逾時分支依序執行 `gate.cancel()` 與 `executor.shutdown(wait=False, cancel_futures=True)` 並丟棄遲到 future，正常完成分支於 `finally` 執行 `executor.shutdown(wait=True)` 確保零殘留背景執行緒。
- **終止態跳過 `Score`、局部降級與嚴格保序（C2、C8）**：`Noul` 判定 `constraint_violated`（`normalized_value=0.0`）與 `goal_reached`（`normalized_value=1.0`）皆標記 `is_terminal=True` 並跳過 `Score`，僅 `outcome == "continue"` 之存活子節點進入 Stage 3 `Score`；單一子節點發生 `System1Unavailable`、`ContractViolation` 或 `TimeoutError` 時僅局部降級該節點為 `source="fallback"`，同批正常節點保留 `source="system1"`，且最終 `retained_evaluations` 嚴格按 Top-K 索引 `0..K-1` 保序對齊。

## 已驗證／未驗證

- **已驗證**：
  - Beat 1 紅燈證據：`ac_trace.py --red MCTS_S06_1 ... MCTS_S06_7 --phase mcts-engine-p2-p6`（`--pattern "test_*.py"`）→ exit `0`（`red-p6.md` 結論：通過，7 案全數因 `NotImplementedError` 失敗）。
  - `PY_OLD`（Python 3.9.6）執行 `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_system1_*.py" -v` → 13/13 `OK`、`test_MCTS_S06_2` 連跑 50 次 → 50/50 `PASS`、`scripts/verify_arch.py --all --require-clean-git` → `PASS`。
  - `PY_NEW`（Python 3.15.2）執行 `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_system1_*.py" -v` → 13/13 `OK`、`test_MCTS_S06_2` 連跑 50 次 → 50/50 `PASS`、全套 `unittest discover -s tests -v` → 171/171 `OK`、`scripts/verify_arch.py --all --require-clean-git` → `PASS`。
  - `PY_OLD` 與 `PY_NEW` 執行 `test_engine_pysyntax.py` → 1/1 `OK`。
  - R1 部分驗收：`ac_trace.py --run --cases MCTS_S06_1 ... MCTS_S06_7 --red-evidence ../mcts-dual-system-records/mcts-engine-p2/red-p6.md`（`--pattern "test_*.py"`）→ exit `3`（`partial-run-p6-r1.md` 結論：通過）。
  - 紅燈後測試檔差異核對：`git diff --numstat 7c4a8b45593a3dc1d5e614dc52b315db8931847a fc8c69fd476ed7fbebd24327723cdf749d86c85c -- tests/` 為空（`0` 新增／`0` 刪除）。
- **待執行（R1 審查與合併閘門）**：
  - 整合者執行獨立里程碑審計與獨立階段程式碼審查（`review-p6-r1.md`）。
  - 審查通過後於整合分支 `feat/mcts-engine-p2` 依序合併與執行完整 `ac_trace.py --run` 驗證。

## 下一步

1. 對 `fc8c69fd476ed7fbebd24327723cdf749d86c85c` 執行 R1 獨立審查與審計。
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
- `../mcts-dual-system-records/mcts-engine-p2/partial-run-p6-r1.md`
