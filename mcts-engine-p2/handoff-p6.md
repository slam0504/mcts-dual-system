M6（p6，`平行評估、降級備援與單輪預算`）已以 `git merge` 同步整合分支（含 `p5` 與使用者核准之 C7 操作包絡線 `33a08110888f2be5d807c4a9041824ec4180e61c`），完成第 4 輪里程碑審計與階段審查之全部 4 項阻塞修正與 1 項建議清理、雙版本 18/18 專項測試、20/20 獨立子程序壓力驗證、全套 176/176 測試及架構檢查並推送遠端，最新 R5 受審頂端 SHA 為 `1e2d7d79a83ed7a11691cb24fde46a8f9adfa3cd`。

- **合併同步整合分支與嚴格檔案邊界／零刪行核對**：以 `git merge origin/feat/mcts-engine-p2` 同步 `33a08110888f2be5d807c4a9041824ec4180e61c`（保留 Beat 1 紅燈 commit `7c4a8b45593a3dc1d5e614dc52b315db8931847a` 為 `HEAD` 祖先）；`git diff --name-status 33a08110888f2be5d807c4a9041824ec4180e61c 1e2d7d79a83ed7a11691cb24fde46a8f9adfa3cd` 僅含 `src/mcts_engine/heuristics.py`、`src/mcts_engine/parallel.py`、`tests/test_system1_parallel.py` 與 `tests/test_system1_fallback.py` 四個允許檔案；`tests/test_system1_fallback.py` 相對紅燈 `7c4a8b45593a3dc1d5e614dc52b315db8931847a` 刪除行數維持 `0`（`+544 -0`），未新增任何未登記 `def test_*`。
- **強制核對本地與遠端 `Choice` 同機率原始候選索引平手裁決（C5、C8，R4 審計阻塞 1）**：`_normalize_fallback_choice` 與 `_validate_remote_choice_result` 依 `(-clean_probs[cid], index_map[cid])[:keep]` 計算唯一合規排名並嚴格比對，拒絕違反機率降序或原始索引平手規則之結果並退回 `HeuristicRules`；`_StubLocalEvaluator.choice` 以零刪行方式賦予反轉候選嚴格遞減機率（`2/3 > 1/3`）維持合規高機率改序測試，並於 `test_MCTS_S06_6` 補齊本地與遠端等機率 `(0.5, 0.5)` 反向平手遭攔截退回保留 `"first_c"`、剪枝 `"second_c"` 之反例。
- **強制核對本地 `Noul` 與引擎設定雙門檻三態一致性（C5、C8，R4 審計阻塞 2 與階段審查阻塞 2）**：`_normalize_fallback_noul` 同時以引擎設定之 `(viability_fail_threshold, goal_reached_threshold)` 重算完整三態裁決與 `early_stop`，任何自行降低 `goal_reached_threshold`（如 `0.90` 或 `0.55` 對引擎 `0.95`）或竄改門檻導致裁決與引擎設定不符之回應一律拋出 `ContractViolation` 並安全退回 `HeuristicRules`，於 `test_MCTS_S06_6` 補齊 `0.90 / 0.92` 與 `0.55 / 0.60` 兩組反例斷言。
- **修正單步歷史目標詞重疊計分（R4 審計阻塞 3）**：修正 `_goal_overlap_with_prefix` 於空前綴（`len(history) == 1`）回傳 `len(goal_tokens)`，恢復首次展開子節點之目標詞重疊加分；於 `test_MCTS_S06_6` 鎖定單步完全重疊（`8.0`）、單步半重疊（`7.0`）及空歷史根節點經 `ParallelEvaluator()` 展開 `("x: alpha beta", "y: gamma")` 分獲 `8.0` 與 `6.0` 之固定字面量斷言，並通過常數變異（`4.0`、`6.0`、`8.0`）失敗攔截檢查。
- **零正則配置精確詞比對、批次融合評估與字元量感知同步收尾預算（C7，R4 審計阻塞 4、階段審查阻塞 1 與建議清理）**：實作與 `_TOKEN_RE` 語意 100% 等價之零配置 `_contains_exact_token`／`_count_exact_tokens` 及同父子節點單遍融合評估 `_evaluate_default_siblings_fast`，消除候選描述與最新歷史之正則 `findall` 配置；`ParallelEvaluator.evaluate_round` 維持公開 `reserve_s`／`eval_deadline`／`round_deadline` 公式不變，將候選與父歷史字元總量納入 `sync_finish_s` 與 `wait_deadline` 並採滑動視窗派發與延後快照建構，同時移除 `_finalize_worker_outcome` 及 worker 函式未使用之 `round_deadline` 參數；雙版本 `PY_OLD`（Python 3.9.6）與 `PY_NEW`（Python 3.15.2）執行 `test_system1_*.py`（18/18 `OK`）、獨立子程序連跑 `test_MCTS_S06_3`（含 `256` 節點 × 新鮮長描述 @ `20ms` ×5）與 `test_MCTS_S06_6` 各 20/20 `PASS`、全套 176/176 `OK` 與 `scripts/verify_arch.py --all --require-clean-git`（`PASS`）。

## 目前狀態

| 項目 | 內容 |
|---|---|
| 階段／里程碑 | `p6` / `M6: 平行評估、降級備援與單輪預算`（R5 待審） |
| 分支／Worktree | `feat/mcts-engine-p2-p6`（`../mcts-dual-system-p6`） |
| 整合基準 Commit SHA | `33a08110888f2be5d807c4a9041824ec4180e61c`（`origin/feat/mcts-engine-p2`，含 `p5` 與 C7 操作包絡線） |
| 初始起點 Tag SHA | `adb96b42d832fa38d5c41b4004018b35b44c4907`（`mcts-engine-p2-base-v3`） |
| Beat 1 紅燈 SHA | `7c4a8b45593a3dc1d5e614dc52b315db8931847a`（`red-p6.md`，`--pattern "test_*.py"`） |
| R1 受審 SHA | `fc8c69fd476ed7fbebd24327723cdf749d86c85c`（`review-p6-r1.md`） |
| R2 受審 SHA | `22dab19ce2a555cb349ce5886d5f7b457a92091f`（`review-p6-r2.md`） |
| R3 受審 SHA | `44431bff648f7cb51124cb47517e9bb1e9095757`（`review-p6-r3.md`） |
| R4 受審 SHA | `f99a03726906a9d7539dac222d08c445e448bfca`（`review-p6-r4.md`） |
| 最新 R5 受審頂端 SHA | `1e2d7d79a83ed7a11691cb24fde46a8f9adfa3cd` |
| 變更檔案 | `src/mcts_engine/heuristics.py`、`src/mcts_engine/parallel.py`、`tests/test_system1_parallel.py`、`tests/test_system1_fallback.py` |

## 已做的決定

- **以 `git merge` 同步整合分支 `p5` 與 C7 操作包絡線**：依 `git-branch-workflow` 4.3 與 `bdd-acceptance` 第 9 節以 `git merge origin/feat/mcts-engine-p2` 合入 `33a08110888f2be5d807c4a9041824ec4180e61c`（註：`git merge` 無 `--trailer` 旗標，改以 `-F` 讀取預先通過 `git interpret-trailers --parse` 核對之訊息檔完成附加 `Refs` 與 `Phase` trailer），不改寫紅燈 commit SHA。
- **本地與遠端 `Choice` 統一強制原始候選索引平手裁決（R4 審計阻塞 1）**：移除先前允許本地模型自訂同分候選順序之放寬，統一以 `(-clean_probs[cid], index_map[cid])[:keep]` 核對 `ranked_top_k`，並於 `_StubLocalEvaluator.choice` 賦予嚴格遞減權重機率以零刪行保持既有改序斷言語意正確，同時新增本地與遠端同分反向排名攔截測試。
- **本地 `Noul` 完整核對引擎雙門檻三態裁決（R4 審計阻塞 2、階段審查阻塞 2）**：`_normalize_fallback_noul` 不僅檢查 `raw.applied_thresholds` 自洽性，亦對照 `expected_thresholds`（引擎 `viability_fail_threshold` 與 `goal_reached_threshold`）重算三態結果與 `early_stop`，攔截任何藉降低達標門檻提前取得滿分 `1.0` 之本地回應。
- **修正單步歷史目標詞重疊並消除分詞配置（R4 審計阻塞 3、阻塞 4、階段審查阻塞 1 與建議）**：修正 `_goal_overlap_with_prefix` 空前綴回傳 `len(goal_tokens)`；以零正則配置 `_contains_exact_token`（ASCII 詞邊界檢查＋中日韓單字匹配，於 `test_MCTS_S06_6` 與 `_TOKEN_RE` 逐一交叉對照相等）與 `_evaluate_default_siblings_fast` 取代逐子節點正則 `findall`；`ParallelEvaluator.evaluate_round` 納入字元總量估算 `sync_finish_s`、採滑動視窗限制阻塞時在途 future 數量並移除 `_finalize_worker_outcome` 未使用之 `round_deadline` 參數。

## 已驗證／未驗證

- **已驗證**：
  - `PY_OLD`（Python 3.9.6）：
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_system1_*.py" -v` → 18/18 `OK`。
    - 獨立子程序連跑 `test_MCTS_S06_3`（含 `256` 節點短描述 @ `20ms` ×5、`64` 節點 @ `10ms` ×5、`256` 節點長描述 @ `20ms` ×5）與 `test_MCTS_S06_6` 20 次 → 20/20 `PASS`（零閃爍；另獨立實測審計 `256 × 1,800` 字元反例 5/5 皆於 `8.96–11.02ms <= 20.0ms` 完成）。
    - 唯讀子程序記憶體變異驗證：`HeuristicRules.score` 改為固定常數 `4.0`、`6.0`、`8.0` 時，`test_MCTS_S06_6` 皆明確失敗攔截。
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -v` → 176/176 `OK`。
    - `PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_arch.py --all --require-clean-git` → `PASS`。
  - `PY_NEW`（Python 3.15.2）：
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_system1_*.py" -v` → 18/18 `OK`。
    - 獨立子程序連跑 `test_MCTS_S06_3`（含 `256` 節點長描述 @ `20ms` ×5）與 `test_MCTS_S06_6` 20 次 → 20/20 `PASS`（零閃爍）。
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -v` → 176/176 `OK`。
    - `PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_arch.py --all --require-clean-git` → `PASS`。
  - 檔案邊界與乾淨狀態核對：
    - `git merge-base --is-ancestor 7c4a8b45593a3dc1d5e614dc52b315db8931847a 1e2d7d79a83ed7a11691cb24fde46a8f9adfa3cd` 成立（exit `0`）。
    - `git diff --name-status 33a08110888f2be5d807c4a9041824ec4180e61c 1e2d7d79a83ed7a11691cb24fde46a8f9adfa3cd` 僅含 4 個允許檔案。
    - `git diff --numstat 7c4a8b45593a3dc1d5e614dc52b315db8931847a 1e2d7d79a83ed7a11691cb24fde46a8f9adfa3cd -- tests/test_system1_fallback.py` 為 `544 0`（`0` 刪行）。
    - `git status --porcelain --untracked-files=all` 完全空白。
    - `git push origin feat/mcts-engine-p2-p6` 已將 `1e2d7d79a83ed7a11691cb24fde46a8f9adfa3cd` 推送至遠端。
- **待執行（R5 審查與合併閘門）**：
  - 整合者對 `1e2d7d79a83ed7a11691cb24fde46a8f9adfa3cd` 執行 R5 獨立里程碑審計與階段程式碼審查。
  - 審查通過後於整合分支 `feat/mcts-engine-p2` 依序合併與執行 4.6 整合驗證。

## 下一步

1. 對 `1e2d7d79a83ed7a11691cb24fde46a8f9adfa3cd` 執行 R5 獨立審查與審計。
2. 通過後由整合者提交紀錄分支並於整合分支執行 4.5 squash 合併與 4.6 驗證。

## 環境設定

- 必要環境變數：`PYTHONDONTWRITEBYTECODE=1`、`PYTHONPATH=src`
- 雙版本直譯器：`PY_OLD`（Python 3.9.6）與 `PY_NEW`（Python 3.15.2）

## 相關連結

- `docs/acceptance/mcts-engine-p2.md`
- `docs/acceptance/mcts-engine-p2.tests.md`
- `docs/plans/mcts-engine-p2.md`
- `features/system1-degradation-rollback.feature`
- `src/mcts_engine/heuristics.py`
- `src/mcts_engine/parallel.py`
- `tests/test_system1_parallel.py`
- `tests/test_system1_fallback.py`
- `../mcts-dual-system-records/mcts-engine-p2/red-p6.md`
- `../mcts-dual-system-records/mcts-engine-p2/partial-run-p6-r4.md`
- `../mcts-dual-system-records/mcts-engine-p2/partial-run-p6-r5.md`
- `../mcts-dual-system-records/mcts-engine-p2/review-p6-r1.md`
- `../mcts-dual-system-records/mcts-engine-p2/review-p6-r2.md`
- `../mcts-dual-system-records/mcts-engine-p2/review-p6-r3.md`
- `../mcts-dual-system-records/mcts-engine-p2/review-p6-r4.md`
