M6（p6，`平行評估、降級備援與單輪預算`）已完成第 2 輪獨立審計與階段審查之全部五項修正、雙版本全套 171 項測試與壓力驗證並推送遠端，最新 R3 受審頂端 SHA 為 `44431bff648f7cb51124cb47517e9bb1e9095757`。

- **嚴格檔案邊界與零刪行增量測試**：階段分支 `feat/mcts-engine-p2-p6` 相對基準 `mcts-engine-p2-base-v3`（`adb96b42d832fa38d5c41b4004018b35b44c4907`）僅包含 `src/mcts_engine/heuristics.py`、`src/mcts_engine/parallel.py`、`tests/test_system1_parallel.py` 與 `tests/test_system1_fallback.py` 四個允許檔案；相對 Beat 1 紅燈 commit `7c4a8b45593a3dc1d5e614dc52b315db8931847a` 之 `git diff --numstat` 為 `166 0 tests/test_system1_fallback.py` 與 `867 0 tests/test_system1_parallel.py`（刪除行數嚴格為 `0`，未新增任何未登記 `def test_*`）。
- **外部 `RoundGate` 原子回滾綁定與局部逾時兄弟結果保留（C7、C8）**：`RoundGate` 新增執行緒安全 `bind_rollback_check` 將評估器 `is_rolled_back` 綁定至呼叫端傳入之獨立 `RoundGate`，並以 `close_for_timeout()` 與 `is_aborted` 明確區分「階段逾時關閉後續派發」與「外部取消／回滾」，確保單一慢節點逾時僅降級未完成節點，同批已於截止前完成之正常兄弟節點完整保留 `source="system1"` 結果。
- **三階段一致完成時間核對與零寬限零競爭等待計算（C7）**：移除階段等待之 25ms 額外寬限，透過每階段 `stage_released` 屏障於所有 `submit()` 完成後精確取樣 `max(0.0, eval_deadline - clock())` 消除假時鐘排程競爭；Stage 1–3 worker 統一以 `_WorkerOutcome` 核對完成時鐘，超出 `round_deadline` 一律丟棄並設 `timed_out=True`，落於 `[eval_deadline, round_deadline]` 收尾緩衝區則保留有效結果並標記 `timed_out=True` 關閉後續派發。
- **本地輕量評估器單輪預算上限約束（C7、C8）**：`ParallelEvaluator` 新增 `_run_bounded_backup`，於預算尚有餘裕但遠端局部失敗且啟用 `local_lightweight_model` 時，以獨立單執行緒池與 `eval_deadline`／`round_deadline` 約束本地模型執行時間，逾時即刻 `shutdown(wait=False, cancel_futures=True)` 切斷、標記 `timed_out=True` 並退回純記憶體 `HeuristicRules`，確保整輪耗時嚴格 `<= per_round_ms`。
- **雙版本全套 171 項測試、30/50 次壓力測試與架構檢查全數通過**：`shared_state_audit` 已零刪行接入受測攔截與結果採用稽核（並經記憶體變異驗證確實可捕獲違規）；`PY_OLD`（Python 3.9.6）與 `PY_NEW`（Python 3.15.2）執行 `test_system1_*.py`（13/13 `OK`）、全套 `unittest discover -s tests -v`（171/171 `OK`）、`test_MCTS_S06_2`／`S06_3`／`S06_5` 獨立程序連跑 30/30 與 50/50 零閃爍，以及 `scripts/verify_arch.py --all --require-clean-git`（`PASS`）全數通過。

## 目前狀態

| 項目 | 內容 |
|---|---|
| 階段／里程碑 | `p6` / `M6: 平行評估、降級備援與單輪預算`（R3 待審） |
| 分支／Worktree | `feat/mcts-engine-p2-p6`（`../mcts-dual-system-p6`） |
| 基準 Commit SHA | `adb96b42d832fa38d5c41b4004018b35b44c4907`（`mcts-engine-p2-base-v3`） |
| Beat 1 紅燈 SHA | `7c4a8b45593a3dc1d5e614dc52b315db8931847a`（`red-p6.md`，`--pattern "test_*.py"`） |
| R1 受審 SHA | `fc8c69fd476ed7fbebd24327723cdf749d86c85c`（`review-p6-r1.md`） |
| R2 受審 SHA | `22dab19ce2a555cb349ce5886d5f7b457a92091f`（`review-p6-r2.md`） |
| 最新 R3 受審頂端 SHA | `44431bff648f7cb51124cb47517e9bb1e9095757` |
| 變更檔案 | `src/mcts_engine/heuristics.py`、`src/mcts_engine/parallel.py`、`tests/test_system1_parallel.py`、`tests/test_system1_fallback.py` |

## 已做的決定

- **外部 `RoundGate` 與評估器回滾訊號原子綁定（C7）**：`RoundGate` 以 `_rollback_checks` 清單保存所有回滾述詞並提供執行緒安全去重綁定方法 `bind_rollback_check`；`ParallelEvaluator.evaluate_round` 取得 `gate` 後於 Stage 1 前立即綁定 `self._is_rolled_back`，使 worker 在 `try_acquire()`、`is_closed`、`is_rolled_back` 與 `is_aborted` 的同一個 `threading.Lock` 原子區間內即時攔截外部回滾（任一回呼為真或拋例外皆 fail-closed 鎖定回滾）。
- **區分階段逾時（`close_for_timeout`）與外部中止（`is_aborted`）以保留正常兄弟結果（C7、C8）**：`RoundGate.cancel()` 與回滾觸發使 `is_aborted == True`，而階段 `wait()` 逾時或預算耗盡呼叫 `close_for_timeout()` 僅使 `is_closed == True`（攔截後續未派發與遲到返回之慢速 worker）且維持 `is_aborted == False`；主執行緒收集 `done` 集合時僅於 `is_aborted` 為真時整批丟棄，單純局部節點逾時則完整保留已完成且通過截止時間檢查之正常兄弟節點 `system1` 結果。
- **零額外等待寬限、階段釋放屏障與三階段統一 `_WorkerOutcome` 完成時間判定（C7）**：徹底移除 `_compute_stage_wait_timeout` 的 25ms 寬限；每階段於 `executor.submit(...)` 期間以 `stage_released` 暫停非提交執行緒之 worker（避免同步 inline executor 死鎖），主執行緒完成提交後精確計算 `wait_timeout = max(0.0, eval_deadline - clock())` 再釋放 worker。Stage 1–3 共用 `_finalize_worker_outcome`：`finished_at > round_deadline` 一律丟棄結果並標記 `overtime=True`；`eval_deadline <= finished_at <= round_deadline` 保留合法結果並標記 `overtime=True`（觸發 `timed_out=True` 與關閉後續階段派發）；`finished_at < eval_deadline` 正常保留。
- **受單輪截止時間嚴格約束之本地輕量備援 `_run_bounded_backup`（C7、C8）**：當 `fallback_strategy == "local_lightweight_model"` 且 `not timed_out` 且 `eval_deadline` 尚有餘裕時，透過獨立單執行緒池（不經過監控遠端派發之 `executor_factory`）以剩餘 `eval_deadline` 等待本地評估器；一旦本地評估器阻塞逾時或完成時鐘超過 `round_deadline`，立即非阻塞關閉本地執行緒池、設定 `timed_out=True` 並退回純記憶體 `HeuristicRules`；`HeuristicRules` 文件亦明確揭露最小決定性歷史子字串標記之語意邊界。
- **`shared_state_audit` 真實接入受測流程與四組零刪行回歸反例**：於 `test_MCTS_S06_4` 將 `shared_state_audit` 接入取消／回滾圍欄後之代理 `client.system_one` 洩漏偵測與 `RoundEvaluation` 結果採用稽核（經變異注入實測可攔截失敗），並於既有測試方法內零刪行補齊外部 `RoundGate` 回滾綁定、三階段超出 `round_deadline` 丟棄、慢速 `local_lightweight_model` 150ms 單輪上限切斷，以及混合正常與阻塞兄弟節點之 `Noul`／`Score` 局部降級測試。

## 已驗證／未驗證

- **已驗證**：
  - `PY_OLD`（Python 3.9.6）：
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_system1_*.py" -v` → 13/13 `OK`。
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -v` → 171/171 `OK`。
    - `test_MCTS_S06_2`、`test_MCTS_S06_3`、`test_MCTS_S06_5` 連續獨立程序跑 30 次 → 30/30 `PASS`（零閃爍）。
    - `PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_arch.py --all --require-clean-git` → `PASS`。
  - `PY_NEW`（Python 3.15.2）：
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_system1_*.py" -v` → 13/13 `OK`。
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -v` → 171/171 `OK`。
    - `test_MCTS_S06_2` 連續獨立程序跑 50 次 → 50/50 `PASS`；`test_MCTS_S06_3` 與 `test_MCTS_S06_5` 連續獨立程序跑 30 次 → 30/30 `PASS`（零閃爍）。
    - `PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_arch.py --all --require-clean-git` → `PASS`。
  - 檔案邊界與零刪行核對：
    - `git diff --name-status adb96b42d832fa38d5c41b4004018b35b44c4907 44431bff648f7cb51124cb47517e9bb1e9095757` 僅含 4 個允許檔案。
    - `git diff --numstat 7c4a8b45593a3dc1d5e614dc52b315db8931847a 44431bff648f7cb51124cb47517e9bb1e9095757 -- tests/` 為 `166 0 tests/test_system1_fallback.py` 與 `867 0 tests/test_system1_parallel.py`（刪除欄全為 `0`）。
    - `git status --porcelain --untracked-files=all` 完全空白。
  - 遠端推送：`git push origin feat/mcts-engine-p2-p6` 已將 `44431bff648f7cb51124cb47517e9bb1e9095757` 推送至遠端。
- **待執行（R3 審查與合併閘門）**：
  - 整合者對 `44431bff648f7cb51124cb47517e9bb1e9095757` 執行 R3 獨立里程碑審計與階段程式碼審查（`review-p6-r3.md`）。
  - 審查通過後於整合分支 `feat/mcts-engine-p2` 依序合併與執行完整 `ac_trace.py --run` 驗證。

## 下一步

1. 對 `44431bff648f7cb51124cb47517e9bb1e9095757` 執行 R3 獨立審查與審計。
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
- `../mcts-dual-system-records/mcts-engine-p2/partial-run-p6-r3.md`
- `../mcts-dual-system-records/mcts-engine-p2/review-p6-r1.md`
- `../mcts-dual-system-records/mcts-engine-p2/review-p6-r2.md`
