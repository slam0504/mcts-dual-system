本輪有 1 項阻塞：`try` 內提早返回後，不可達的標記仍能通過追溯檢查。上一輪的 TestCase 繼承與 skip 反例已確認修正。

基準 SHA：f58acfefe5d52510b981c07d27325bc1d829bc3f
受審 SHA：22442b64c9028d77cba89542492311b639af27a3

本次為一般第 4 輪，審查完整基準差異，未套用 3C 範圍縮限。

**問題清單**

1. **[阻塞] `try` 區塊的終止狀態未傳回外層，導致不可達標記被計為有效。**

   `scripts/verify_bdd_trace.py:2206`、`:2219` 分析 `try` 與例外處理區塊時，未保留其能否繼續執行的結果；`:2236` 在 `finally` 本身未終止時，直接回傳可繼續執行。因此，`:3631` 與 `:3653` 的不可達檢查會漏掉後方的 `AC-ASSERT`、`BDD-CORE-TAG`。

   唯讀重現：僅在記憶體替換 `Path.read_text` 回傳的來源，將 `EngineConfigTests.test_MCTS_S01_1_loads_valid_engine_config` 方法內容改為：

   ```python
   try:
       return
   finally:
       pass
   # AC-ASSERT: MCTS_S01_1
   self.fail("unreached")
   ```

   另一組使用 `try: return`、`except ValueError: return`，結果相同。Python 3.9.6、3.15.2 的實測輸出一致：

   ```text
   direct_return findings 2 CLI 1
   try_finally_return findings 0 CLI 0 codes []
   runtime testsRun 1 skipped 0 failures 0 errors 0
   try_except_return findings 0 CLI 0 codes []
   runtime testsRun 1 skipped 0 failures 0 errors 0
   ```

   直接 `return` 對照組正確遭拒；包入 `try` 後卻通過，且實際 unittest 未執行後方失敗斷言。將相同結構套用至核心情境方法，同時放置 `AC-ASSERT: MCTS_S10_1` 與 `BDD-CORE-TAG: @core:pruning-topk`，Python 3.15.2 亦回報 `CLI 0 findings 0`。探測命令皆 exit `0`，未替換檢查器判定邏輯或寫入檔案。

   此結果未達交接紀錄所述的不可達標記修正範圍（`../mcts-dual-system-records/mcts-engine-p2/handoff-p11.md:17`），亦使案例與有效標記的對照失真（`docs/plans/mcts-engine-p2.md:446`）。屬第一層「規格或完成條件未達」。須保留並合併各區塊的終止狀態，補上上述兩種結構及核心標記的回歸測試。

無另外列出的建議。

**驗證結果**

所有 Python 指令均設定 `PYTHONDONTWRITEBYTECODE=1`；unittest 與記憶體探測另移除 `AC_RUN_DIR`。兩版本分別為 Python 3.9.6、3.15.2。

| 實際執行項目 | 實測結果 |
|---|---|
| `git rev-parse HEAD` | exit `0`；符合指定受審版本 |
| `git diff --name-status <基準> <受審>` | exit `0`；僅新增兩個允許檔案，符合 `docs/plans/mcts-engine-p2.md:451` |
| `git diff --check <基準> <受審>` | exit `0`，無輸出 |
| 基準、紅燈、R1、R2、R3 的 `git merge-base --is-ancestor … HEAD` | 各 exit `0` |
| R3 至本輪測試差異 | `git diff --numstat` exit `0`；新增 223 行、刪除 0 行 |
| 紅燈、R1、R2、R3 與本輪的斷言 AST 比對 | 命令 exit `0`；各組 `assertions_removed_or_changed = 0`，相較 R3 新增 47 條 |
| 兩版本：`scripts/verify_bdd_trace.py --root .` | 各 exit `0`；`PASS`、`0 findings` |
| 兩版本：`unittest discover -s tests -p test_engine_pysyntax.py -v` | 各 exit `0`；1 個測試 `OK` |
| 兩版本：`scripts/verify_arch.py --all --require-clean-git` | 各 exit `0`；`PASS` |
| 兩版本記憶體探測：移除 TestCase 繼承、類別 skip、方法 skip | 正確拒絕；CLI exit `1`，分別 13／13／4 項 finding |
| Python 3.15.2：刪除標記、重複 manifest 列、核心標籤漂移 | 正確拒絕；CLI exit `1`，分別 1／2／2 項 finding |
| Python 3.15.2：async、generator 測試方法 | 正確拒絕；CLI exit `1`，各 4 項 finding |
| 結束時 `git --no-optional-locks status --porcelain=v1 --untracked-files=all` | exit `0`，無輸出 |

已讀取紅燈紀錄，其三個案例的失敗記載見 `../mcts-dual-system-records/mcts-engine-p2/red-p11.md:28`。亦讀取 R4 部分驗收紀錄：指定三案例列為通過，但保留核准例外，且明示不能代替完整合併驗收（`../mcts-dual-system-records/mcts-engine-p2/partial-run-p11-r4.md:3`、`:94`）。

**未驗證項目與原因**

- 未重跑 `unittest discover -s tests -p test_bdd_trace.py -v`：會建立暫存目錄及寫入複本，見 `tests/test_bdd_trace.py:99`、`:109`、`:224`。交接所述兩版本各 3/3 通過屬既有紀錄，未當成本輪實測結果。
- 未執行全套 unittest、`scripts/run_dual_python.sh`、`ac_trace.py --red`／`--run`：涉及暫存資料或報告寫入，不符合本次嚴格唯讀限制。記憶體探測不替代完整驗收。
- 未即時查證遠端推送狀態；未執行 fetch、squash、合併或其他 git 寫入操作。

**試跑觀察**

系統 `git`／Python 入口嘗試建立 xcrun 快取，遭唯讀環境拒絕；後續改用 CommandLineTools 實際執行檔完成檢查。此為工具環境限制，未列為受審程式缺陷。本輪未修改任何檔案。

審查結論：需修正