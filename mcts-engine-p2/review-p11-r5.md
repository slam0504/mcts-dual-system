本輪有 1 項阻塞：`assert True` 被誤判為可能拋例外，讓複合早退後的不可達標記仍能通過檢查。上一輪列出的 `try: return` 反例已確認修正。

基準 SHA：f58acfefe5d52510b981c07d27325bc1d829bc3f
受審 SHA：920032055a6c55408d8391f25395f95a49d2393a

本次依草案第 4.4 節審查完整基準差異，未套用確認輪 3C。

**問題清單**

1. **[阻塞] `assert True` 的例外狀態使不可達標記被誤認為有效。**

   `scripts/verify_bdd_trace.py:2114`～`:2117` 對靜態為真的 `assert` 仍設定 `may_raise=True`。此結果經 `:2450`、`:2455` 與 `:2494`，使不可能執行的 handler 被視為可繼續執行；`with` 分支的 `:2371` 也會因此誤判可繼續執行。

   唯讀重現：只在記憶體替換 `Path.read_text` 回傳的測試方法內容，不修改檢查器邏輯或任何檔案：

   ```python
   try:
       assert True
       return
   except Exception:
       pass
   # AC-ASSERT: MCTS_S01_1
   self.fail("UNREACHED")
   ```

   另一個反例為：

   ```python
   with self.subTest():
       assert True
       return
   # AC-ASSERT: MCTS_S01_1
   self.fail("UNREACHED")
   ```

   Python 3.9.6、3.15.2 的結果一致：

   ```text
   MCTS_S01_1 assert_true_try_except findings 0 CLI 0
   MCTS_S01_1 assert_true_with       findings 0 CLI 0
   runtime 1 failures 0 errors 0 skipped 0
   ```

   將同樣結構套用至 `test_MCTS_S10_1_core_pruning_topk`，在早退後放置該案例的 `AC-ASSERT` 與 `BDD-CORE-TAG: @core:pruning-topk`，兩版本也皆為 `findings 0 CLI 0`。後方的 `self.fail` 實際未執行。兩版本探測命令皆 exit `0`。

   對照組的直接 `return`、`try: return finally: pass`、`try: return except Exception: pass` 均正確回傳 CLI `1`，證明上述結果不是探測未生效。

   此問題仍在交接宣稱已封閉的複合早退範圍內（`../mcts-dual-system-records/mcts-engine-p2/handoff-p11.md:16`），使有效標記對照失真（`scripts/verify_bdd_trace.py:3954`、`:3976`）。依第一層「完成條件未達」判定需修正。應修正靜態必真的 `assert` 例外狀態，並補上兩種結構及核心標記的回歸測試。

無另外列出的建議。

**驗證結果**

所有 Python 檢查皆設定 `PYTHONDONTWRITEBYTECODE=1`；unittest 與控制流探測另移除 `AC_RUN_DIR`。

| 實際執行項目 | 實測結果 |
|---|---|
| `git rev-parse HEAD` | exit `0`，符合指定受審版本 |
| `git diff --name-status <基準> HEAD` | exit `0`；僅新增兩個允許檔案，符合 `docs/plans/mcts-engine-p2.md:451` |
| `git diff --check <基準> <受審>` | exit `0`，無輸出 |
| 基準、紅燈及 R1～R4 的祖先核對 | `git merge-base --is-ancestor … HEAD` 全部 exit `0` |
| R4 至本輪測試差異 | 新增 132 行、刪除 0 行 |
| 紅燈及 R1～R4 測試斷言 AST 比對 | 命令 exit `0`；各版斷言移除或變更數皆為 `0`，相較 R4 新增 24 條 |
| 兩版本：`scripts/verify_bdd_trace.py --root .` | 各 exit `0`，`PASS: verify_bdd_trace (0 findings)` |
| 兩版本：`unittest discover -s tests -p test_engine_pysyntax.py -v` | 各 exit `0`；1 個測試 `OK` |
| 兩版本：`scripts/verify_arch.py --all --require-clean-git` | 各 exit `0`，`PASS` |
| Python 3.15.2 記憶體變異：移除 TestCase 繼承、類別 skip、刪除標記、async 方法 | 均正確拒絕；CLI `1`，分別 13／13／1／4 項 finding |
| 結束時 `git --no-optional-locks status --porcelain=v1 --untracked-files=all` | exit `0`，無輸出 |

已讀取紅燈證據，三案例均記載因未實作而失敗（`../mcts-dual-system-records/mcts-engine-p2/red-p11.md:28`）。R5 部分驗收記錄三案例通過，但保留核准例外，且明示不能代替合併驗收（`../mcts-dual-system-records/mcts-engine-p2/partial-run-p11-r5.md:3`、`:94`）。這些是既有紀錄，未當成本輪重跑結果。

**未驗證項目與原因**

- 未重跑 `test_bdd_trace.py`：會建立暫存目錄並寫入複本，見 `tests/test_bdd_trace.py:99`、`:109`、`:140`。交接所述兩版本各 3/3 通過未經本輪重跑確認。
- 未執行全套 unittest、`scripts/run_dual_python.sh`、`ac_trace.py --red`／`--run`：涉及暫存檔或報告寫入，不符合嚴格唯讀限制。記憶體探測不替代完整驗收。
- 未即時查證遠端推送狀態；未執行 fetch 或任何 git 寫入操作。

**試跑觀察**

系統 Git 入口嘗試建立 xcrun 快取，被唯讀環境拒絕；後續使用 CommandLineTools 實際執行檔完成檢查。Shell heredoc 亦因需要暫存檔而遭拒（exit `1`），改以 `python -c` 執行記憶體探測。以上屬工具環境限制，未列為受審程式缺陷；本輪未修改任何檔案。

審查結論：需修正