M6（p6，`平行評估、降級備援與單輪預算`）已完成第 8 輪審查唯一阻塞修正（統一引擎與注入 `HeuristicRules` 備援早停門檻、支援自訂子類別門檻檢核與公開方法委派）及審計測資多樣性建議補強，通過雙版本 R8 反例驗證、18/18 專項測試、`test_MCTS_S06_3` 20/20 獨立子程序壓力測試、全套 176/176 測試及架構檢查並推送遠端，最新 R9 受審頂端 SHA 為 `2210e6b268780cd405d5fb3e4feee1d8971cf648`。

- **嚴格檔案邊界、祖先鏈與零刪行核對**：`git diff --name-status 7de81f44405f5da553fa7115b2183cf3ed5bdf23 2210e6b268780cd405d5fb3e4feee1d8971cf648` 僅含 `src/mcts_engine/heuristics.py`、`src/mcts_engine/parallel.py`、`tests/test_system1_parallel.py` 與 `tests/test_system1_fallback.py` 四個允許檔案；`7c4a8b45593a3dc1d5e614dc52b315db8931847a` 與 `5077f76e0a6f0941a38a1a99193fcd7397b13b72` 均為 `HEAD` 祖先；`tests/test_system1_fallback.py` 相對紅燈 `7c4a8b45593a3dc1d5e614dc52b315db8931847a` 為 `+1505 -0`（`0` 刪行），兩支測試檔相對 R8 `5077f76e0a6f0941a38a1a99193fcd7397b13b72` 亦為純新增（`+273 -0`、`+110 -0`），AST 檢核零新增未登記 `def test_*`。
- **統一引擎與注入備援之早停門檻（解決 `review-p6-r8.md` 唯一阻塞）**：`ParallelEvaluator.__init__` 依序自顯式 `early_stopping_thresholds`、`System1Adapter` 實例門檻或注入 `heuristic_rules` 推導引擎早停門檻；當注入內建純 `HeuristicRules` 實例（`type(heuristic_rules) is HeuristicRules`）且門檻與引擎設定不同時自動重綁引擎門檻，當注入自訂 `HeuristicRules` 子類別且門檻不一致時明確拋出 `ContractViolation`；`ParallelEvaluator.from_config` 於 `early_stopping_thresholds=None` 時亦保底採用 `config.early_stopping` 門檻。
- **自訂 `HeuristicRules` 子類別公開方法保護與契約正規化**：`ParallelEvaluator.evaluate_round` 與 `FallbackEvaluator` 僅對內建純 `HeuristicRules` 實例走 `_choice_fast`、`_evaluate_default_siblings_fast`、`_noul_and_score_fast`、`_noul_fast`、`_score_fast` 內部快速通道（完整保留 C7/C8 效能）；對門檻相符之自訂子類別則呼叫其公開 `.choice()`／`.noul()`／`.score()` 並經 `_normalize_fallback_choice`／`_normalize_fallback_noul(..., expected_thresholds=...)`／`_normalize_fallback_score` 強制驗證。
- **補齊 R8 審查公開介面回歸測試與 R8 審計測資多樣性斷言**：於 `test_MCTS_S06_6` 純新增 `review-p6-r8.md` 原版 `goal_reached_threshold=0.99` 搭配 `HeuristicRules()` 單節點與 `>= 8` 兄弟批次備援回歸（確認回傳 `outcome == "continue"`、`applied_thresholds["goal_reached_threshold"] == 0.99` 並執行 `Score == 10.0`）、不經 `from_config` 直接建構 `ParallelEvaluator(System1Adapter.from_config(..., cfg_099), heuristic_rules=HeuristicRules())` 遠端降級回歸，以及自訂子類別門檻不符／相符覆寫／偽造門檻裁決正反回歸；於 `test_MCTS_S06_3` 純新增迴圈外單一 `Random(1725)`（`64 × 4,050` 相異多樣 CJK，`20ms`）與 `Random(1700)`（`256 × 4,050` 相異多樣 CJK，`50ms`）多樣性斷言。
- **雙版本全套、記憶體變異攔截與 20/20 子程序壓力驗證全數通過**：`PY_OLD`（Python 3.9.6）與 `PY_NEW`（Python 3.15.2）執行 `review-p6-r8.md` 最小重現皆 exit `0`、`test_system1_*.py` 皆 18/18 `OK`、`test_MCTS_S06_3` 獨立子程序連跑各 10/10 `PASS`（合計 20/20 零閃爍）、唯讀子程序記憶體變異（還原未同步之注入 `HeuristicRules()`）被 `test_MCTS_S06_6` 精確攔截（1 failure, 0 errors）、全套測試皆 176/176 `OK`、commit 後 `scripts/verify_arch.py --all --require-clean-git` 皆 `PASS`。

## 目前狀態

| 項目 | 內容 |
|---|---|
| 階段／里程碑 | `p6` / `M6: 平行評估、降級備援與單輪預算`（R9 待審） |
| 分支／Worktree | `feat/mcts-engine-p2-p6`（`../mcts-dual-system-p6`） |
| 整合基準 Commit SHA | `7de81f44405f5da553fa7115b2183cf3ed5bdf23`（`origin/feat/mcts-engine-p2`，含 `p5`、C7 分級包絡線與 C8 定界前綴視窗） |
| 初始起點 Tag SHA | `adb96b42d832fa38d5c41b4004018b35b44c4907`（`mcts-engine-p2-base-v3`） |
| Beat 1 紅燈 SHA | `7c4a8b45593a3dc1d5e614dc52b315db8931847a`（`red-p6.md`，`--pattern "test_*.py"`） |
| R1 受審 SHA | `fc8c69fd476ed7fbebd24327723cdf749d86c85c`（`review-p6-r1.md`） |
| R2 受審 SHA | `22dab19ce2a555cb349ce5886d5f7b457a92091f`（`review-p6-r2.md`） |
| R3 受審 SHA | `44431bff648f7cb51124cb47517e9bb1e9095757`（`review-p6-r3.md`） |
| R4 受審 SHA | `f99a03726906a9d7539dac222d08c445e448bfca`（`review-p6-r4.md`） |
| R5 受審 SHA | `1e2d7d79a83ed7a11691cb24fde46a8f9adfa3cd`（`review-p6-r5.md`） |
| R6 受審 SHA | `5ef83a399864ae8abc979f9c5f493bd934021ee3`（`review-p6-r6.md`） |
| R7 受審 SHA | `b9cd780cc4036285cbf6c5818dbc40f5b60cdd1f`（`review-p6-r7.md`） |
| R8 受審 SHA | `5077f76e0a6f0941a38a1a99193fcd7397b13b72`（`review-p6-r8.md`） |
| 最新 R9 受審頂端 SHA | `2210e6b268780cd405d5fb3e4feee1d8971cf648` |
| 變更檔案 | `src/mcts_engine/heuristics.py`、`src/mcts_engine/parallel.py`、`tests/test_system1_parallel.py`、`tests/test_system1_fallback.py` |

## 已做的決定

- **統一主通道與備援之早停門檻並區分內建純規則與自訂子類別（解決 R8 唯一硬阻塞）**：內建純 `HeuristicRules` 實例無額外狀態，注入時自動與引擎早停門檻（顯式設定、`EngineConfig` 或 `System1Adapter` 門檻）對齊並維持內部快速通道零額外開銷；自訂 `HeuristicRules` 子類別可能攜帶狀態或覆寫方法，故於門檻不符時直接以 `ContractViolation` fail-closed 拒絕，門檻相符時則呼叫公開 `.choice()`／`.noul()`／`.score()` 並經 `_normalize_fallback_*` 驗證，避免繞過子類別覆寫邏輯或偷渡不合規早停結果。
- **完整保留 R8 已通過審計之 C7 分級時限與 C8 定界前綴視窗架構，並補強外部單一 RNG 多樣性斷言**：保留 `HeuristicRules` 全文安全標記錨點掃描與 `goal[:256]`／`[:512]` 詞重疊視窗，並依 R8 審計建議以迴圈外單一 RNG 驗證跨候選與單候選內部字元多樣性。

## 已驗證／未驗證

- **已驗證**：
  - `PY_OLD`（Python 3.9.6）：
    - `review-p6-r8.md:22-44` 最小重現單行驗證 → exit `0`（`outcome='continue'`、`goal_reached_threshold=0.99`、`score=10.0`）。
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_system1_*.py" -v` → 18/18 `OK`。
    - 獨立子程序連跑 `test_MCTS_S06_3`（含新增 `Random(1725)` `64 × 4,050` `20ms` 與 `Random(1700)` `256 × 4,050` `50ms` 多樣性檢查）10 次 → 10/10 `PASS`。
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -v` → 176/176 `OK`。
    - `PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_arch.py --all --require-clean-git` → `PASS`。
  - `PY_NEW`（Python 3.15.2）：
    - `review-p6-r8.md:22-44` 最小重現單行驗證 → exit `0`（`outcome='continue'`、`goal_reached_threshold=0.99`、`score=10.0`）。
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_system1_*.py" -v` → 18/18 `OK`。
    - 獨立子程序連跑 `test_MCTS_S06_3` 10 次 → 10/10 `PASS`。
    - 唯讀子程序記憶體變異驗證：若跳過注入 `HeuristicRules()` 門檻統一，`test_MCTS_S06_6` 立即精確失敗攔截（1 failure, 0 errors）。
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -v` → 176/176 `OK`。
    - `PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_arch.py --all --require-clean-git` → `PASS`。
  - 檔案邊界與乾淨狀態核對：
    - `git merge-base --is-ancestor 7c4a8b45593a3dc1d5e614dc52b315db8931847a 2210e6b268780cd405d5fb3e4feee1d8971cf648` 與 `git merge-base --is-ancestor 5077f76e0a6f0941a38a1a99193fcd7397b13b72 2210e6b268780cd405d5fb3e4feee1d8971cf648` 皆成立（exit `0`）。
    - `git diff --name-status 7de81f44405f5da553fa7115b2183cf3ed5bdf23 2210e6b268780cd405d5fb3e4feee1d8971cf648` 僅含 4 個允許檔案。
    - `git diff --numstat 7c4a8b45593a3dc1d5e614dc52b315db8931847a 2210e6b268780cd405d5fb3e4feee1d8971cf648 -- tests/test_system1_fallback.py` 為 `1505 0`（`0` 刪行）。
    - `git status --porcelain --untracked-files=all` 完全空白。
    - `git push origin feat/mcts-engine-p2-p6` 已將 `2210e6b268780cd405d5fb3e4feee1d8971cf648` 推送至遠端。
- **待執行（R9 審查與合併閘門）**：
  - 整合者對 `2210e6b268780cd405d5fb3e4feee1d8971cf648` 執行 R9 獨立里程碑審計與階段程式碼審查。
  - 審查通過後於整合分支 `feat/mcts-engine-p2` 依序合併與執行 4.6 整合驗證。

## 下一步

1. 對 `2210e6b268780cd405d5fb3e4feee1d8971cf648` 執行 R9 獨立審查與審計。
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
- `../mcts-dual-system-records/mcts-engine-p2/partial-run-p6-r6.md`
- `../mcts-dual-system-records/mcts-engine-p2/partial-run-p6-r7.md`
- `../mcts-dual-system-records/mcts-engine-p2/partial-run-p6-r8.md`
- `../mcts-dual-system-records/mcts-engine-p2/partial-run-p6-r9.md`
- `../mcts-dual-system-records/mcts-engine-p2/review-p6-r1.md`
- `../mcts-dual-system-records/mcts-engine-p2/review-p6-r2.md`
- `../mcts-dual-system-records/mcts-engine-p2/review-p6-r3.md`
- `../mcts-dual-system-records/mcts-engine-p2/review-p6-r4.md`
- `../mcts-dual-system-records/mcts-engine-p2/review-p6-r5.md`
- `../mcts-dual-system-records/mcts-engine-p2/review-p6-r6.md`
- `../mcts-dual-system-records/mcts-engine-p2/review-p6-r7.md`
- `../mcts-dual-system-records/mcts-engine-p2/review-p6-r8.md`
