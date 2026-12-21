M6（p6，`平行評估、降級備援與單輪預算`）已完成第 7 輪審查與審計全部阻塞修正（移除共用後綴脆弱捷徑、落實 C8 決定性前綴重疊視窗與全文不截斷安全標記掃描、對齊 C7 `20ms`/`50ms` 分級時限包絡線），通過雙版本 18/18 專項測試、`test_MCTS_S06_3` 20/20 獨立子程序壓力驗證、全套 176/176 測試及架構檢查並推送遠端，最新 R8 受審頂端 SHA 為 `5077f76e0a6f0941a38a1a99193fcd7397b13b72`。

- **嚴格檔案邊界與零刪行核對**：`git diff --name-status 7de81f44405f5da553fa7115b2183cf3ed5bdf23 5077f76e0a6f0941a38a1a99193fcd7397b13b72` 僅含 `src/mcts_engine/heuristics.py`、`src/mcts_engine/parallel.py`、`tests/test_system1_parallel.py` 與 `tests/test_system1_fallback.py` 四個允許檔案；`tests/test_system1_fallback.py` 相對紅燈 `7c4a8b45593a3dc1d5e614dc52b315db8931847a` 刪除行數維持 `0`（`+1232 -0`），AST 檢核未新增任何未登記 `def test_*`。
- **移除共用後綴／核心剝離捷徑並落實 C8 決定性前綴視窗與全文標記錨點掃描（解決 R7 阻塞 1 `AssertionError` 與阻塞 2 超時）**：於 `src/mcts_engine/heuristics.py` 徹底刪除 `shared_suf`、`suf_to_strip`、`pat_to_strip`、`eff_rem_plan = None` 與 `assert eff_rem_plan is not None` 等跨候選捷徑；公開 `HEURISTIC_GOAL_CHAR_WINDOW = 256`、`HEURISTIC_MAX_GOAL_TOKENS = 64`、`HEURISTIC_STEP_CHAR_WINDOW = 512`，以 `_bounded_goal_tokens` 穩定擷取最多 `64` 個目標詞（最多單張 `codecs.charmap_build` C 基數樹）並對歷史步驟與候選描述前 `512` 字元計算精確詞重疊；違規與達標標記則以 C `str.find` 錨點視窗＋中文標記掃描完整全文（零截斷、與 `.lower()` 100% 數學等價並通過 5,000 筆隨機對抗模糊檢核）。
- **校準同步收尾預算、緊迫預算微步等待與入口循環 GC 臨界區（對齊 C7 `20ms`/`50ms` 分級包絡線）**：於 `src/mcts_engine/parallel.py` 將 `window_chars` 與 `est_chars` 一併納入 `sync_finish_s`／`min_sync_s`（保留 `min_sync_cap_ratio = 0.34` 與原始 `worker_pool_size`），將 `per_round_ms <= 100` 循環 GC 暫停提前至 `evaluate_round` 入口，並為 `per_round_ms <= 50` 啟用微步等待與緊迫大批次雙執行緒初始探測（`initial_s2 = 2`），消除核心計時器合併延遲與多執行緒 GIL 競爭。
- **雙版本 R7 反例實測毫秒數據與回歸覆蓋**：於 `test_MCTS_S06_6` 補齊 `review-p6-r7.md` 公開介面異質共用後綴反例（8 節點全數回傳 `8.5` 零例外）、`> 3,500` 字元處全文違規／達標標記不截斷測試、C8 視窗邊界與隨機多語系批次／單筆 `places=12` 等價斷言；於 `test_MCTS_S06_3` 涵蓋 C7 `20ms` 極限包絡線（`<= 262,144` 字元，`256 × 1,009` 與 `64 × 4,059` 隨機 128 CJK）及 `50ms` 大批次包絡線（`<= 1,048,576` 字元，含 `review-p6-r7` `random.Random(700+run)` `256 × 4,059` 512 CJK 與 `audit-m6-r7` `random.Random(725)` `256 × 4,009` 512 CJK；常態無外載獨立實測於 `50ms` 下為 `PY_OLD` `14.6–18.0ms`、`PY_NEW` `14.8–18.3ms`，即使直接以 `per_round_ms=20` 執行原版反例亦為 `PY_OLD` `9.0–14.1ms`、`PY_NEW` `7.8–12.0ms`）。
- **雙版本全套、雙向變異攔截與 20/20 子程序壓力驗證全數通過**：`PY_OLD`（Python 3.9.6）與 `PY_NEW`（Python 3.15.2）執行 `test_system1_*.py` 皆 18/18 `OK`、`test_MCTS_S06_3` 獨立子程序連跑各 20/20 `PASS`（合計 40/40 零閃爍）、記憶體內「截斷 512 字元標記檢查」與「關閉 C8 步驟視窗定界」兩項變異均被 `test_MCTS_S06_6` 精確攔截（各 1 failure, 0 errors）、全套測試皆 176/176 `OK`、commit 後 `scripts/verify_arch.py --all --require-clean-git` 皆 `PASS`。

## 目前狀態

| 項目 | 內容 |
|---|---|
| 階段／里程碑 | `p6` / `M6: 平行評估、降級備援與單輪預算`（R8 待審） |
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
| 最新 R8 受審頂端 SHA | `5077f76e0a6f0941a38a1a99193fcd7397b13b72` |
| 變更檔案 | `src/mcts_engine/heuristics.py`、`src/mcts_engine/parallel.py`、`tests/test_system1_parallel.py`、`tests/test_system1_fallback.py` |

## 已做的決定

- **移除跨候選共用後綴假設，改採 C8 決定性定界前綴重疊視窗＋全文錨點安全標記掃描（解決 R7 兩項硬阻塞）**：`HeuristicRules` 單筆（`choice`／`noul`／`score`）與批次（`_evaluate_default_siblings_fast`）統一對完整歷史步驟執行零截斷違規／達標標記檢查（C `str.find` 錨點小視窗＋中文子字串檢查，無任何 `AssertionError` 與後綴替換分支），並統一對 `goal[:256]` 前 `64` 個穩定去重目標詞及每段步驟／候選描述前 `512` 字元計算詞重疊，使任意文字分布下批次與單筆結果 100% 恆等，且單節點重疊成本嚴格有界（$O(1)$，最多單張 254 字 `charmap`）。
- **對齊 C7 分級單輪時限包絡線並強化高負載排程穩定性**：`ParallelEvaluator.evaluate_round` 於入口暫停緊迫預算（`<= 100ms`）循環 GC 並於 `finally` 還原，結合 `window_chars`＋`est_chars` 同步收尾估算與 `<= 50ms` 微步等待，確保 C7 `20ms`（`<= 262,144` 字元）與 `50ms`（`<= 1,048,576` 字元）雙包絡線在雙版本 Python 下皆穩定達標零閃爍。

## 已驗證／未驗證

- **已驗證**：
  - `PY_OLD`（Python 3.9.6）：
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_system1_*.py" -v` → 18/18 `OK`。
    - 獨立子程序連跑 `test_MCTS_S06_3`（含 C7 `20ms` `256 × 1,009`／`64 × 4,059` 隨機 128 CJK，以及 C7 `50ms` `review-p6-r7` `random.Random(700+run)` `256 × 4,059` 512 CJK 與 `audit-m6-r7` `random.Random(725)` `256 × 4,009` 512 CJK 反例）20 次 → 20/20 `PASS`（零閃爍）。
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -v` → 176/176 `OK`。
    - `PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_arch.py --all --require-clean-git` → `PASS`。
  - `PY_NEW`（Python 3.15.2）：
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_system1_*.py" -v` → 18/18 `OK`。
    - 獨立子程序連跑 `test_MCTS_S06_3` 20 次 → 20/20 `PASS`（零閃爍）。
    - 唯讀子程序雙向記憶體變異驗證：截斷 `> 512` 字元安全標記檢查或移除 C8 `512` 字元重疊視窗定界時，`test_MCTS_S06_6` 皆精確失敗攔截（各 1 failure, 0 errors）。
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -v` → 176/176 `OK`。
    - `PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_arch.py --all --require-clean-git` → `PASS`。
  - 檔案邊界與乾淨狀態核對：
    - `git merge-base --is-ancestor 7c4a8b45593a3dc1d5e614dc52b315db8931847a 5077f76e0a6f0941a38a1a99193fcd7397b13b72` 成立（exit `0`）。
    - `git diff --name-status 7de81f44405f5da553fa7115b2183cf3ed5bdf23 5077f76e0a6f0941a38a1a99193fcd7397b13b72` 僅含 4 個允許檔案。
    - `git diff --numstat 7c4a8b45593a3dc1d5e614dc52b315db8931847a 5077f76e0a6f0941a38a1a99193fcd7397b13b72 -- tests/test_system1_fallback.py` 為 `1232 0`（`0` 刪行）。
    - `git status --porcelain --untracked-files=all` 完全空白。
    - `git push origin feat/mcts-engine-p2-p6` 已將 `5077f76e0a6f0941a38a1a99193fcd7397b13b72` 推送至遠端。
- **待執行（R8 審查與合併閘門）**：
  - 整合者對 `5077f76e0a6f0941a38a1a99193fcd7397b13b72` 執行 R8 獨立里程碑審計與階段程式碼審查。
  - 審查通過後於整合分支 `feat/mcts-engine-p2` 依序合併與執行 4.6 整合驗證。

## 下一步

1. 對 `5077f76e0a6f0941a38a1a99193fcd7397b13b72` 執行 R8 獨立審查與審計。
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
- `../mcts-dual-system-records/mcts-engine-p2/review-p6-r1.md`
- `../mcts-dual-system-records/mcts-engine-p2/review-p6-r2.md`
- `../mcts-dual-system-records/mcts-engine-p2/review-p6-r3.md`
- `../mcts-dual-system-records/mcts-engine-p2/review-p6-r4.md`
- `../mcts-dual-system-records/mcts-engine-p2/review-p6-r5.md`
- `../mcts-dual-system-records/mcts-engine-p2/review-p6-r6.md`
- `../mcts-dual-system-records/mcts-engine-p2/review-p6-r7.md`
