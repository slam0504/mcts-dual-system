M6（p6，`平行評估、降級備援與單輪預算`）已完成第 3 輪獨立審計與階段審查之全部五項修正、雙版本全套 171 項測試、常數變異驗證與 30 次獨立程序壓力驗證並推送遠端，最新 R4 受審頂端 SHA 為 `f99a03726906a9d7539dac222d08c445e448bfca`。

- **嚴格檔案邊界與依審計要求收緊逾時斷言**：階段分支 `feat/mcts-engine-p2-p6` 相對基準 `mcts-engine-p2-base-v3`（`adb96b42d832fa38d5c41b4004018b35b44c4907`）僅包含 `src/mcts_engine/heuristics.py`、`src/mcts_engine/parallel.py`、`tests/test_system1_parallel.py` 與 `tests/test_system1_fallback.py` 四個允許檔案；`tests/test_system1_fallback.py` 相對 Beat 1 紅燈 commit `7c4a8b45593a3dc1d5e614dc52b315db8931847a` 刪除行數為 `0`（`+339 -0`），`tests/test_system1_parallel.py` 相對紅燈僅依 R3 審計要求將 `test_MCTS_S06_2` 中 `round_b`（`clock_b.advance(0.85)`，`200.85 > eval_deadline 200.80`）單行 `round_b.choice_result.source` 預期值由 `"system1"` 收緊為 `"fallback"`（`+1179 -1`，並同步收緊 R3 新增之 `0.85` `Score` 緩衝區斷言為 `"fallback"`），未新增任何未登記 `def test_*`。
- **統一以 `eval_deadline` 判定完成結果有效性與統一逾時非阻塞回收（C7、C8）**：`_finalize_worker_outcome`（Stage 1–3 共用）與 `_run_bounded_backup`（本地輕量評估器）統一將 `finished_at > eval_deadline` 視為逾時捨棄並退回決定性 `HeuristicRules`，僅保留 `finished_at <= eval_deadline` 之有效結果（含恰於 `eval_deadline` 完成之邊界情境與同批截止前完成之正常兄弟節點）；`evaluate_round` 封裝 `_mark_timed_out()`，確保所有判定 `timed_out == True` 之路徑（含階段入口耗盡、等待未完成、已完成但超過 `eval_deadline`、異常後耗盡及整輪收尾超時）皆依序執行 `round_cancelled.set()` 與 `executor.shutdown(wait=False, cancel_futures=True)`。
- **大規模多節點（256 節點 20ms、64 節點 10ms）逾時同步降級收尾預算保證（C7）**：`HeuristicRules` 新增 LRU 快取分詞、單遍終止標記分類、前綴目標詞重疊計算與內部已驗證快照快速路徑（`_choice_fast`／`_noul_fast`／`_score_fast`），`ParallelEvaluator` 在維持 C7 原始 `reserve_s`／`eval_deadline`／`round_deadline` 公式不變下，以節點數估算同步收尾預算 `wait_deadline`、漸進高精度等待 `_wait_futures_bounded` 與多節點首工作執行緒先行釋放消除 GIL 競爭，使 `256` 節點 `20ms` 與 `64` 節點 `10ms` 阻塞降級整輪真實耗時與 `elapsed_ms` 穩定控制在預算內。
- **嚴格驗證備援與遠端 `Noul` 三態優先序及 `Choice` 機率排序契約（C4、C5、C8）**：`_normalize_fallback_noul` 與 `_validate_remote_noul_result` 強制依三態優先序（`constraint_violated` > `goal_reached` > `continue`）重算核對 `outcome` 與 `early_stop`，並於 `FallbackEvaluator.noul` 拒絕低於引擎 `viability_fail_threshold` 卻未判違規之矛盾結果；`_normalize_fallback_choice` 與 `_validate_remote_choice_result` 補齊 `ranked_top_k` 機率遞減排序與高機率候選不遺漏檢查（同機率平手仍相容本地模型自訂順序）。
- **鎖定 `HeuristicRules.score` 全分支精確字面量輸出並通過雙版本全套與變異驗證**：於 `test_MCTS_S06_6` 鎖定空歷史（`5.5`）、單步零重疊（`6.0`）、多步部分重疊（`7.5`）、滿步完全重疊（`9.5`）、違規與衝突優先（`1.0`）、達標（`10.0`）及異常恢復固定字面量分數，經唯讀子程序將 `HeuristicRules.score` 變異為固定 `4.0` 與 `6.0` 均確認失敗攔截；雙版本 `PY_OLD`（Python 3.9.6）與 `PY_NEW`（Python 3.15.2）執行 `test_system1_*.py`（13/13 `OK`）、獨立程序連跑 30/30 零閃爍、全套 171/171 `OK` 與 `scripts/verify_arch.py --all --require-clean-git`（`PASS`）全數通過。

## 目前狀態

| 項目 | 內容 |
|---|---|
| 階段／里程碑 | `p6` / `M6: 平行評估、降級備援與單輪預算`（R4 待審） |
| 分支／Worktree | `feat/mcts-engine-p2-p6`（`../mcts-dual-system-p6`） |
| 基準 Commit SHA | `adb96b42d832fa38d5c41b4004018b35b44c4907`（`mcts-engine-p2-base-v3`） |
| Beat 1 紅燈 SHA | `7c4a8b45593a3dc1d5e614dc52b315db8931847a`（`red-p6.md`，`--pattern "test_*.py"`） |
| R1 受審 SHA | `fc8c69fd476ed7fbebd24327723cdf749d86c85c`（`review-p6-r1.md`） |
| R2 受審 SHA | `22dab19ce2a555cb349ce5886d5f7b457a92091f`（`review-p6-r2.md`） |
| R3 受審 SHA | `44431bff648f7cb51124cb47517e9bb1e9095757`（`review-p6-r3.md`） |
| 最新 R4 受審頂端 SHA | `f99a03726906a9d7539dac222d08c445e448bfca` |
| 變更檔案 | `src/mcts_engine/heuristics.py`、`src/mcts_engine/parallel.py`、`tests/test_system1_parallel.py`、`tests/test_system1_fallback.py` |

## 已做的決定

- **以 `eval_deadline` 統一遠端三階段與本地備援完成有效性，並收緊 `test_MCTS_S06_2` 逾時預期值（R3 審計阻塞 1）**：移除先前保留 `(eval_deadline, round_deadline]` 區間結果之放寬分支，只要完成時鐘嚴格大於 `eval_deadline`（如 `100.85 > 100.80` 或 `101.20 > 100.80`），`_finalize_worker_outcome` 與 `_run_bounded_backup` 一律捨棄該筆結果並回退 `HeuristicRules`；恰於 `eval_deadline`（`200.80 == 200.80`）完成則保留該階段有效結果並於下一階段入口攔截零提交。依 R3 審計報告明確要求，將 `test_MCTS_S06_2` 之 `round_b`（`200.85` 完成 `Choice`）單行斷言由 `"system1"` 收緊為 `"fallback"`，新增 `200.80 == eval_deadline` 邊界子情境，並以 `subTest` 完整覆蓋 `Noul`、`Score` 與本地 `Score` 於 `100.79`、`100.85`、`101.20` 全部組合。
- **所有 `timed_out == True` 路徑統一非阻塞關閉 `executor`（R3 審計阻塞 2）**：於 `evaluate_round` 封裝 `_mark_timed_out()`，只要任一路徑觸發逾時（含已完成 future 之 `outcome.overtime`、後續階段入口 `rem <= 0`、`_run_bounded_backup` 逾時與函式結尾超時），立即先執行 `gate.close_for_timeout()`（設定 `round_cancelled`），再對已建立且尚未關閉之 `executor` 呼叫 `shutdown(wait=False, cancel_futures=True)`，絕不落入 `finally:` 之 `shutdown(wait=True)`；並以 `_SpyExecutor` 逐一驗證 `100.79` 為 `[(True, False)]`、`100.85 Score`／`101.20 Score`／`101.20 Noul` 皆為 `[(False, True)]`。
- **鎖定 `HeuristicRules.score` 全分支固定字面量預期值（R3 審計阻塞 3）**：於 `test_MCTS_S06_6` 對所有計算分支（空歷史 `5.5`、單步無重疊 `6.0`、雙步半重疊 `7.5`、四／五步全重疊上限 `9.5`、違規與達標衝突優先 `1.0`、達標 `10.0` 及 `FallbackEvaluator` 異常恢復）補齊手算字面量 `assertAlmostEqual(..., places=6)` 斷言，不再僅對 `rules.score(...)` 自比。
- **加速批次同步降級並以 `wait_deadline` 控制大規模多節點整輪耗時（R3 階段審查阻塞 1）**：`HeuristicRules` 以 `@functools.lru_cache` 快取分詞、歷史標記與父歷史前綴目標詞重疊，並提供免重複欄位迴圈驗證之 `_choice_fast`／`_noul_fast`／`_score_fast`；`ParallelEvaluator` 在保留公開 `reserve_s`／`eval_deadline` 不變下，依 `expected_nodes = min(len(cand_tuple), valid_k)` 計算 `sync_finish_s = min(0.6 * per_round_s, 0.0025 + 0.00002 * expected_nodes)` 與 `wait_deadline = min(eval_deadline, round_deadline - sync_finish_s)`（一般組態 `per_round_ms >= 50` 時 `wait_deadline == eval_deadline` 完全不變），搭配 `_wait_futures_bounded` 抑制作業系統計時器喚醒過衝、預先解析 `timeout` 參數簽名及多節點首工作執行緒先行釋放，於 `test_MCTS_S06_3` 補齊 `256` 節點 `20ms` 與 `64` 節點 `10ms` 各連跑 5 次之真實時鐘回歸測試。
- **強制核對本地與遠端 `Noul` 三態裁決及 `Choice` 機率排序一致性（R3 階段審查阻塞 2 與建議 3）**：`_normalize_fallback_noul`（含引擎 `viability_fail_threshold` 下限保護）與 `_validate_remote_noul_result` 依唯一三態優先序重算驗證 `outcome` 與 `early_stop`，`_normalize_fallback_choice` 與 `_validate_remote_choice_result` 驗證 `ranked_top_k` 機率遞減與未遺漏更高機率候選；違規一律拋出 `ContractViolation` 並安全退回 `HeuristicRules`，於 `test_MCTS_S06_6` 補齊矛盾 `Noul`、門檻繞過與機率倒置 `Choice` 反例。

## 已驗證／未驗證

- **已驗證**：
  - `PY_OLD`（Python 3.9.6）：
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_system1_*.py" -v` → 13/13 `OK`。
    - 獨立子程序連跑 `test_MCTS_S06_2`、`test_MCTS_S06_3`（含 `256` 節點 `20ms` ×5 與 `64` 節點 `10ms` ×5）、`test_MCTS_S06_5`、`test_MCTS_S06_6` 30 次 → 30/30 `PASS`（零閃爍）。
    - 唯讀子程序記憶體變異驗證：`HeuristicRules.score` 改為固定常數 `4.0` 與 `6.0` 時，`test_MCTS_S06_6` 皆明確失敗（exit `1`）。
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -v` → 171/171 `OK`。
    - `PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_arch.py --all --require-clean-git` → `PASS`。
  - `PY_NEW`（Python 3.15.2）：
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_system1_*.py" -v` → 13/13 `OK`。
    - 獨立子程序連跑 `test_MCTS_S06_2`、`test_MCTS_S06_3`（含 `256` 節點 `20ms` ×5 與 `64` 節點 `10ms` ×5）、`test_MCTS_S06_5`、`test_MCTS_S06_6` 30 次 → 30/30 `PASS`（零閃爍）。
    - 唯讀子程序記憶體變異驗證：`HeuristicRules.score` 改為固定常數 `4.0` 與 `6.0` 時，`test_MCTS_S06_6` 皆明確失敗（exit `1`）。
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -v` → 171/171 `OK`。
    - `PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_arch.py --all --require-clean-git` → `PASS`。
  - 檔案邊界與乾淨狀態核對：
    - `git diff --name-status adb96b42d832fa38d5c41b4004018b35b44c4907 f99a03726906a9d7539dac222d08c445e448bfca` 僅含 4 個允許檔案。
    - `git status --porcelain --untracked-files=all` 完全空白。
    - `git push origin feat/mcts-engine-p2-p6` 已將 `f99a03726906a9d7539dac222d08c445e448bfca` 推送至遠端。
- **待執行（R4 審查與合併閘門）**：
  - 整合者對 `f99a03726906a9d7539dac222d08c445e448bfca` 執行 R4 獨立里程碑審計與階段程式碼審查。
  - 審查通過後於整合分支 `feat/mcts-engine-p2` 依序合併與執行完整 `ac_trace.py --run` 驗證。

## 下一步

1. 對 `f99a03726906a9d7539dac222d08c445e448bfca` 執行 R4 獨立審查與審計。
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
- `../mcts-dual-system-records/mcts-engine-p2/partial-run-p6-r4.md`
- `../mcts-dual-system-records/mcts-engine-p2/review-p6-r1.md`
- `../mcts-dual-system-records/mcts-engine-p2/review-p6-r2.md`
- `../mcts-dual-system-records/mcts-engine-p2/review-p6-r3.md`
