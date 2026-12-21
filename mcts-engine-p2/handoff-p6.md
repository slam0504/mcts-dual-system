M6（p6，`平行評估、降級備援與單輪預算`）已完成第 5 輪里程碑審計與階段審查之全部 2 項阻塞修正與 1 項測試字元長度／命名對齊建議，通過雙版本 18/18 專項測試、`test_MCTS_S06_3` 20/20 獨立子程序壓力驗證、全套 176/176 測試及架構檢查並推送遠端，最新 R6 受審頂端 SHA 為 `5ef83a399864ae8abc979f9c5f493bd934021ee3`。

- **嚴格檔案邊界與零刪行核對**：`git diff --name-status 33a08110888f2be5d807c4a9041824ec4180e61c 5ef83a399864ae8abc979f9c5f493bd934021ee3` 僅含 `src/mcts_engine/heuristics.py`、`src/mcts_engine/parallel.py`、`tests/test_system1_parallel.py` 與 `tests/test_system1_fallback.py` 四個允許檔案；`tests/test_system1_fallback.py` 相對紅燈 `7c4a8b45593a3dc1d5e614dc52b315db8931847a` 刪除行數維持 `0`（`+724 -0`），未新增任何未登記 `def test_*`，`src/mcts_engine/adapter.py` 未做任何修改。
- **以 C 層 256-byte 字元表平移與快取詞集合計畫消除部分子字串 Python 迴圈耗時（C7，R5 審計阻塞 1、階段審查阻塞 1）**：於 `src/mcts_engine/heuristics.py` 以 `_BYTES_NON_WORD_TO_SPACE`、`@functools.lru_cache` 快取之 `_padded_ascii_word_bytes`／`_compile_token_set_plan`／`_compiled_ascii_token_re` 實作與 `_TOKEN_RE` 語意 100% 等價之單遍 C 層詞邊界比對與多詞集合交集（`<= 10` 個 ASCII 詞以空白邊界 `bytes` C `memmem` 掃描，`> 10` 個 ASCII 詞以單次 `translate + split` 集合交集計數，中日韓單字維持 C `in` 掃描），徹底消除單字母目標詞（如 `"a"`）於大量部分匹配描述中之 Python `while find` 迴圈；雙版本實測 `256` 節點 × `4,020` 字元 `"Create a report"`（`PY_OLD` `11.11–13.16ms`、`PY_NEW` `10.45–12.78ms`）、`256` 節點 × `3,093` 字元 `"Record a data sample"`（`PY_OLD` `10.03–11.27ms`、`PY_NEW` `8.42–9.67ms`）及 `30` 個短詞目標 × `4,020` 字元（`PY_OLD` `14.40–15.57ms`、`PY_NEW` `13.54–14.11ms`）全數穩定於 `<= 20.0ms` 完成。
- **遠端 `Noul` 引擎早停雙門檻同步轉傳與強制交叉核對（C5、C8，R5 階段審查阻塞 2、審計領域提醒 1）**：`ParallelEvaluator.__init__` 新增 `early_stopping_thresholds: Optional[Tuple[float, float]] = None` 並預檢快取 `_noul_takes_thresholds`，`ParallelEvaluator.from_config` 預設帶入 `(config.early_stopping.viability_fail_threshold, config.early_stopping.goal_reached_threshold)`；`_noul_worker` 對支援雙門檻參數之 `adapter.noul`（含預設門檻 `0.90` 之 `System1Adapter(client, model_id=...)`）主動轉傳引擎雙門檻，且 `_validate_remote_noul_result` 一併依 `expected_thresholds` 重算三態裁決與 `early_stop`，攔截任何忽略門檻回傳矛盾 `outcome` 之自訂假 Adapter 並安全降級至備援（絕不誤判 `goal_reached` 跳過 `Score` 或給滿分 `1.0`）。
- **測試情境命名對齊真實字元長度與雙版本反例回歸覆蓋（R5 審計建議、階段審查建議 3）**：將 `test_MCTS_S06_3` 原長描述情境更名為實際長度 `long_descriptions_256x1428_20ms` 並加上 `max_long_chars == 1428 <= 4096` 顯式斷言，同時納入 `partial_token_a_256x4020_20ms`（×5）、`partial_token_a_256x3093_20ms`（×5）與 `many_short_tokens_30_256x4020_20ms`（×3）真實時鐘斷言；於 `test_MCTS_S06_1` 補齊預設 `System1Adapter` + `ParallelEvaluator.from_config`（`0.90` vs `0.95`、`v=0.94, g=0.92, score=6.4 -> continue, normalized_value=0.6`）反例，於 `test_MCTS_S06_6` 補齊忽略或未宣告門檻 kwargs 之自訂假 Adapter 矛盾 `Noul` 降級反例與 `_count_exact_tokens` 大小詞集等價性測試。
- **雙版本全套與子程序壓力驗證全數通過**：`PY_OLD`（Python 3.9.6）與 `PY_NEW`（Python 3.15.2）執行 `test_system1_*.py` 皆 18/18 `OK`、獨立子程序連跑 `test_MCTS_S06_3` 各 20/20 `PASS`（零閃爍）、全套測試皆 176/176 `OK`、commit 後 `scripts/verify_arch.py --all --require-clean-git` 皆 `PASS`。

## 目前狀態

| 項目 | 內容 |
|---|---|
| 階段／里程碑 | `p6` / `M6: 平行評估、降級備援與單輪預算`（R6 待審） |
| 分支／Worktree | `feat/mcts-engine-p2-p6`（`../mcts-dual-system-p6`） |
| 整合基準 Commit SHA | `33a08110888f2be5d807c4a9041824ec4180e61c`（`origin/feat/mcts-engine-p2`，含 `p5` 與 C7 操作包絡線） |
| 初始起點 Tag SHA | `adb96b42d832fa38d5c41b4004018b35b44c4907`（`mcts-engine-p2-base-v3`） |
| Beat 1 紅燈 SHA | `7c4a8b45593a3dc1d5e614dc52b315db8931847a`（`red-p6.md`，`--pattern "test_*.py"`） |
| R1 受審 SHA | `fc8c69fd476ed7fbebd24327723cdf749d86c85c`（`review-p6-r1.md`） |
| R2 受審 SHA | `22dab19ce2a555cb349ce5886d5f7b457a92091f`（`review-p6-r2.md`） |
| R3 受審 SHA | `44431bff648f7cb51124cb47517e9bb1e9095757`（`review-p6-r3.md`） |
| R4 受審 SHA | `f99a03726906a9d7539dac222d08c445e448bfca`（`review-p6-r4.md`） |
| R5 受審 SHA | `1e2d7d79a83ed7a11691cb24fde46a8f9adfa3cd`（`review-p6-r5.md`） |
| 最新 R6 受審頂端 SHA | `5ef83a399864ae8abc979f9c5f493bd934021ee3` |
| 變更檔案 | `src/mcts_engine/heuristics.py`、`src/mcts_engine/parallel.py`、`tests/test_system1_parallel.py`、`tests/test_system1_fallback.py` |

## 已做的決定

- **以 C 層 256-byte 字元表平移與快取詞集合計畫消除最壞情況部分子字串掃描（R5 審計阻塞 1、階段審查阻塞 1）**：正則前綴含負向後行斷言 `(?<![a-z0-9_])` 在 Python 3.9 `_sre` 會停用字面量 `fastsearch`；改將非 `[a-z0-9_]` 位元組經 256-byte 表單次 C `bytes.translate` 正規化為空白後執行空白邊界子字串（短詞集）或 `split()` 交集（大詞集），使同步備援成本與部分子字串出現頻率及目標詞數量解耦，並以單元測試驗證與 `_TOKEN_RE` 完全等價。
- **遠端與本地 `Noul` 統一遵循引擎早停雙門檻（R5 階段審查阻塞 2）**：`ParallelEvaluator.from_config` 將 `config.early_stopping` 雙門檻同時注入 `HeuristicRules` 與 `early_stopping_thresholds`；遠端 `_noul_worker` 對支援門檻 kwargs 之 `adapter.noul` 直接轉傳雙門檻，並於 `_validate_remote_noul_result` 強制重算核對三態裁決，兼顧預設建構 `System1Adapter` 之無降級遠端評估與違規假 Adapter 之失敗封閉降級。
- **以真實字元長度命名並顯式斷言 C7 包絡線（R5 審計建議、階段審查建議 3）**：逐一核實並以 `assertEqual`／`assertLessEqual(..., 4096)` 鎖定各長描述情境之最長候選描述加父歷史字元數（`1,428`、`3,093`、`4,020` 字元）。

## 已驗證／未驗證

- **已驗證**：
  - `PY_OLD`（Python 3.9.6）：
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_system1_*.py" -v` → 18/18 `OK`。
    - 獨立子程序連跑 `test_MCTS_S06_3`（含 `256 × 1,428` 字元 ×5、`256 × 4,020` 字元 `"Create a report"` ×5、`256 × 3,093` 字元 `"Record a data sample"` ×5、`256 × 4,020` 字元 30 短詞目標 ×3）20 次 → 20/20 `PASS`（零閃爍；獨立量測外部耗時分別為 `11.11–13.16ms`、`10.03–11.27ms`、`14.40–15.57ms`，皆 `<= 20.0ms`）。
    - 唯讀子程序記憶體變異驗證：停用遠端門檻轉傳與 `expected_thresholds` 核對時，`test_MCTS_S06_1` 與 `test_MCTS_S06_6` 雙雙出現斷言失敗攔截（2 failures, 0 errors）。
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -v` → 176/176 `OK`。
    - `PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_arch.py --all --require-clean-git` → `PASS`。
  - `PY_NEW`（Python 3.15.2）：
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_system1_*.py" -v` → 18/18 `OK`。
    - 獨立子程序連跑 `test_MCTS_S06_3` 20 次 → 20/20 `PASS`（零閃爍；獨立量測外部耗時分別為 `10.45–12.78ms`、`8.42–9.67ms`、`13.54–14.11ms`，皆 `<= 20.0ms`）。
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -v` → 176/176 `OK`。
    - `PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_arch.py --all --require-clean-git` → `PASS`。
  - 檔案邊界與乾淨狀態核對：
    - `git merge-base --is-ancestor 7c4a8b45593a3dc1d5e614dc52b315db8931847a 5ef83a399864ae8abc979f9c5f493bd934021ee3` 成立（exit `0`）。
    - `git diff --name-status 33a08110888f2be5d807c4a9041824ec4180e61c 5ef83a399864ae8abc979f9c5f493bd934021ee3` 僅含 4 個允許檔案。
    - `git diff --numstat 7c4a8b45593a3dc1d5e614dc52b315db8931847a 5ef83a399864ae8abc979f9c5f493bd934021ee3 -- tests/test_system1_fallback.py` 為 `724 0`（`0` 刪行）。
    - `git status --porcelain --untracked-files=all` 完全空白。
    - `git push origin feat/mcts-engine-p2-p6` 已將 `5ef83a399864ae8abc979f9c5f493bd934021ee3` 推送至遠端。
- **待執行（R6 審查與合併閘門）**：
  - 整合者對 `5ef83a399864ae8abc979f9c5f493bd934021ee3` 執行 R6 獨立里程碑審計與階段程式碼審查。
  - 審查通過後於整合分支 `feat/mcts-engine-p2` 依序合併與執行 4.6 整合驗證。

## 下一步

1. 對 `5ef83a399864ae8abc979f9c5f493bd934021ee3` 執行 R6 獨立審查與審計。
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
- `../mcts-dual-system-records/mcts-engine-p2/review-p6-r1.md`
- `../mcts-dual-system-records/mcts-engine-p2/review-p6-r2.md`
- `../mcts-dual-system-records/mcts-engine-p2/review-p6-r3.md`
- `../mcts-dual-system-records/mcts-engine-p2/review-p6-r4.md`
- `../mcts-dual-system-records/mcts-engine-p2/review-p6-r5.md`
