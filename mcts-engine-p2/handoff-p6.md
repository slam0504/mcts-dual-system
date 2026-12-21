M6（p6，`平行評估、降級備援與單輪預算`）已完成第 6 輪階段審查（R6 里程碑審計已通過）唯一阻塞之中文目標詞基數樹收斂與同步收尾預算修正，通過雙版本 18/18 專項測試、`test_MCTS_S06_3` 20/20 獨立子程序壓力驗證、全套 176/176 測試及架構檢查並推送遠端，最新 R7 受審頂端 SHA 為 `b9cd780cc4036285cbf6c5818dbc40f5b60cdd1f`。

- **嚴格檔案邊界與零刪行核對**：`git diff --name-status 33a08110888f2be5d807c4a9041824ec4180e61c b9cd780cc4036285cbf6c5818dbc40f5b60cdd1f` 僅含 `src/mcts_engine/heuristics.py`、`src/mcts_engine/parallel.py`、`tests/test_system1_parallel.py` 與 `tests/test_system1_fallback.py` 四個允許檔案；`tests/test_system1_fallback.py` 相對紅燈 `7c4a8b45593a3dc1d5e614dc52b315db8931847a` 刪除行數維持 `0`（`+928 -0`），未新增任何未登記 `def test_*`。
- **以標準庫 C 層 `codecs.charmap_build` 三層基數樹與批次收斂／詞邊界共用後綴分解消除中文目標詞逐字掃描（C7，R6 階段審查唯一阻塞）**：於 `src/mcts_engine/heuristics.py` 對 `> 8` 個中日韓單字目標詞按每 `254` 字建立 `@functools.lru_cache` 快取之 `codecs.charmap_build` C `EncodingMap`（位元組 `0` 與 `255` 為哨兵並丟棄，含 `\x00`、`\ufffe`、emoji 與特殊大小寫字元皆 100% 無碰撞等價），搭配 `_count_batch_tokens_with_plan`／`_narrow_plan_for_batch` 單遍 NUL 分隔 C 編碼與詞邊界共用後綴分解，同時加速 `_evaluate_default_siblings_fast` 與 `_choice_fast`。
- **目標詞數與中文詞權重納入同步收尾預算及緊迫單輪 GC 臨界區保護（C7，R6 階段審查唯一阻塞）**：於 `src/mcts_engine/parallel.py` 以 `_goal_token_counts` 統計 `valid_parent.goal` 總目標詞與中文目標詞數納入 `sync_finish_s`／`min_sync_s`（大文字或多目標詞場景 `sync_finish_s` 上限調至 `0.85 * per_round_s`、`scaled_sync_s` 調至 `0.88 * per_round_s`，保留充足 `choice_wait_deadline` 與 `Noul` 派發寬限期），並於 `per_round_ms <= 100` 真實單調時鐘單輪臨界區暫停並於 `finally` 恢復循環 GC，消除多模組長程序增量 GC 抖動。
- **雙版本 CJK 反例實測毫秒數據與雙向回歸測試覆蓋**：於 `test_MCTS_S06_3` 新增審查精確反例 `cjk_goal_128_256x4065_20ms`（×5，實測 `PY_OLD` `6.66–9.28ms`、`PY_NEW` `5.29–8.36ms`，由修正前 `23.3–27.4ms` 壓至 `<= 20.0ms` 半數以下）、全命中 `cjk_goal_128_allmatch_256x4059_20ms`（×3，`PY_OLD` `6.56–7.88ms`、`PY_NEW` `5.11–6.06ms`）與多區塊 `cjk_goal_512_256x4065_20ms`（×3，`PY_OLD` `6.92–7.96ms`、`PY_NEW` `5.82–6.83ms`；另對照異質兄弟 `128` 目標字亦為 `PY_OLD` `11.56–14.97ms`、`PY_NEW` `11.08–12.31ms`）；於 `test_MCTS_S06_6` 補齊 `0/4/8/9/128/254/255/512` 目標字、稀疏／全命中／異質／共用後綴及 `\x00`、`\ufffe`、emoji、混合中英文與逐詞參考實作 100% 數值相等斷言。
- **雙版本全套、變異攔截與子程序壓力驗證全數通過**：`PY_OLD`（Python 3.9.6）與 `PY_NEW`（Python 3.15.2）執行 `test_system1_*.py` 皆 18/18 `OK`、`test_MCTS_S06_3` 獨立子程序連跑各 20/20 `PASS`（零閃爍）、記憶體內退回舊版逐字 CJK 迴圈變異於雙版本均被 `test_MCTS_S06_3` 精確攔截（8 failures, 0 errors）、全套測試皆 176/176 `OK`、commit 後 `scripts/verify_arch.py --all --require-clean-git` 皆 `PASS`。

## 目前狀態

| 項目 | 內容 |
|---|---|
| 階段／里程碑 | `p6` / `M6: 平行評估、降級備援與單輪預算`（R7 待審） |
| 分支／Worktree | `feat/mcts-engine-p2-p6`（`../mcts-dual-system-p6`） |
| 整合基準 Commit SHA | `33a08110888f2be5d807c4a9041824ec4180e61c`（`origin/feat/mcts-engine-p2`，含 `p5` 與 C7 操作包絡線） |
| 初始起點 Tag SHA | `adb96b42d832fa38d5c41b4004018b35b44c4907`（`mcts-engine-p2-base-v3`） |
| Beat 1 紅燈 SHA | `7c4a8b45593a3dc1d5e614dc52b315db8931847a`（`red-p6.md`，`--pattern "test_*.py"`） |
| R1 受審 SHA | `fc8c69fd476ed7fbebd24327723cdf749d86c85c`（`review-p6-r1.md`） |
| R2 受審 SHA | `22dab19ce2a555cb349ce5886d5f7b457a92091f`（`review-p6-r2.md`） |
| R3 受審 SHA | `44431bff648f7cb51124cb47517e9bb1e9095757`（`review-p6-r3.md`） |
| R4 受審 SHA | `f99a03726906a9d7539dac222d08c445e448bfca`（`review-p6-r4.md`） |
| R5 受審 SHA | `1e2d7d79a83ed7a11691cb24fde46a8f9adfa3cd`（`review-p6-r5.md`） |
| R6 受審 SHA | `5ef83a399864ae8abc979f9c5f493bd934021ee3`（`review-p6-r6.md`，R6 里程碑審計已通過） |
| 最新 R7 受審頂端 SHA | `b9cd780cc4036285cbf6c5818dbc40f5b60cdd1f` |
| 變更檔案 | `src/mcts_engine/heuristics.py`、`src/mcts_engine/parallel.py`、`tests/test_system1_parallel.py`、`tests/test_system1_fallback.py` |

## 已做的決定

- **以標準庫 C 層 `codecs.charmap_build` 基數樹、單遍批次編碼與詞邊界共用後綴分解取代中文逐字迴圈（R6 階段審查阻塞）**：每個最多 `254` 字之排序去重中文區塊映射至位元組 `1..254`（`0` 映射 `\x00`、`255` 為未定義哨兵 `\ufffe` 並於結果集剔除），結合批次活躍目標字收斂與詞邊界共用後綴預先計分，使 `128`～`512` 個中文目標字在 `256 × 4,065` 字元候選下與逐詞參考實作 100% 數值相等且整輪耗時穩定於 `5.1–9.3ms`。
- **將目標詞組成納入同步收尾成本估算並保護緊迫單輪 GC 臨界區（R6 階段審查阻塞）**：`ParallelEvaluator.evaluate_round` 依 `valid_parent.goal` 之總目標詞數與中文目標詞數加權 `est_chars` 估算 `sync_finish_s`／`min_sync_s`，確保 `Choice` 透過 `system1` 完成、阻塞 `Noul` 確實進入 worker 觸發 `timed_out=True` 並提前收尾；同時在 `per_round_ms <= 100` 真實單調時鐘評估期間暫停循環 GC（於 `finally` 嚴格還原），避免前序大量 AST／容器物件在 20ms 硬時限臨界區觸發跨代掃描抖動。

## 已驗證／未驗證

- **已驗證**：
  - `PY_OLD`（Python 3.9.6）：
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_system1_*.py" -v` → 18/18 `OK`。
    - 獨立子程序連跑 `test_MCTS_S06_3`（含新增 `cjk_goal_128_256x4065_20ms` ×5、`cjk_goal_128_allmatch_256x4059_20ms` ×3、`cjk_goal_512_256x4065_20ms` ×3 及全部既有 ASCII／短詞情境）20 次 → 20/20 `PASS`（零閃爍；獨立量測外部耗時分別為 `6.66–9.28ms`、`6.56–7.88ms`、`6.92–7.96ms`，皆 `<= 20.0ms`）。
    - 唯讀子程序記憶體變異驗證：將 `_evaluate_default_siblings_fast` 退回舊版逐字 CJK Python 迴圈時，`test_MCTS_S06_3` 新增反例全數失敗攔截（8 failures, 0 errors，`128` 字達 `23.4–24.8ms`、`512` 字達 `54.6–54.9ms`）。
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -v` → 176/176 `OK`。
    - `PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_arch.py --all --require-clean-git` → `PASS`。
  - `PY_NEW`（Python 3.15.2）：
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_system1_*.py" -v` → 18/18 `OK`。
    - 獨立子程序連跑 `test_MCTS_S06_3` 20 次 → 20/20 `PASS`（零閃爍；獨立量測外部耗時分別為 `5.29–8.36ms`、`5.11–6.06ms`、`5.82–6.83ms`，皆 `<= 20.0ms`）。
    - 唯讀子程序記憶體變異驗證：退回舊版逐字 CJK Python 迴圈時，`test_MCTS_S06_3` 新增反例全數失敗攔截（8 failures, 0 errors，`128` 字達 `23.4–24.0ms`、`512` 字達 `59.0–60.6ms`）。
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -v` → 176/176 `OK`。
    - `PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_arch.py --all --require-clean-git` → `PASS`。
  - 檔案邊界與乾淨狀態核對：
    - `git merge-base --is-ancestor 7c4a8b45593a3dc1d5e614dc52b315db8931847a b9cd780cc4036285cbf6c5818dbc40f5b60cdd1f` 成立（exit `0`）。
    - `git diff --name-status 33a08110888f2be5d807c4a9041824ec4180e61c b9cd780cc4036285cbf6c5818dbc40f5b60cdd1f` 僅含 4 個允許檔案。
    - `git diff --numstat 7c4a8b45593a3dc1d5e614dc52b315db8931847a b9cd780cc4036285cbf6c5818dbc40f5b60cdd1f -- tests/test_system1_fallback.py` 為 `928 0`（`0` 刪行）。
    - `git status --porcelain --untracked-files=all` 完全空白。
    - `git push origin feat/mcts-engine-p2-p6` 已將 `b9cd780cc4036285cbf6c5818dbc40f5b60cdd1f` 推送至遠端。
- **待執行（R7 審查與合併閘門）**：
  - 整合者對 `b9cd780cc4036285cbf6c5818dbc40f5b60cdd1f` 執行 R7 獨立里程碑審計與階段程式碼審查。
  - 審查通過後於整合分支 `feat/mcts-engine-p2` 依序合併與執行 4.6 整合驗證。

## 下一步

1. 對 `b9cd780cc4036285cbf6c5818dbc40f5b60cdd1f` 執行 R7 獨立審查與審計。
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
- `../mcts-dual-system-records/mcts-engine-p2/review-p6-r1.md`
- `../mcts-dual-system-records/mcts-engine-p2/review-p6-r2.md`
- `../mcts-dual-system-records/mcts-engine-p2/review-p6-r3.md`
- `../mcts-dual-system-records/mcts-engine-p2/review-p6-r4.md`
- `../mcts-dual-system-records/mcts-engine-p2/review-p6-r5.md`
- `../mcts-dual-system-records/mcts-engine-p2/review-p6-r6.md`
