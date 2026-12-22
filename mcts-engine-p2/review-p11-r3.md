本輪有 1 項阻塞：未被 unittest 收集或已停用的測試，仍會被計入有效追溯。R2 提出的條件重綁問題已經修正。

基準 SHA：f58acfefe5d52510b981c07d27325bc1d829bc3f
受審 SHA：2c61a58fc09fa029ee99d17e9471d694ef2a0a0f

本次為一般第 3 輪，審查完整基準差異，未套用 3C 範圍縮限。

**問題清單**

1. **[阻塞] 測試有效性判定未確認 unittest 收集資格，會將不存在於執行清單的測試判為有效。**

   `scripts/verify_bdd_trace.py:1499` 僅依據方法名稱或 manifest 登記判定測試類別；`:1525` 初始化有效狀態，未確認是否繼承 `unittest.TestCase`。類別屬性檢查於 `:1753` 也未處理 `__unittest_skip__`；最後於 `:1850` 將這些方法計入有效對照。

   唯讀重現：僅在記憶體替換 `Path.read_text` 的測試原始碼回傳值，未修改檢查器邏輯或磁碟檔案：

   - 將 `tests/test_engine_config.py:114` 的 `class EngineConfigTests(unittest.TestCase):` 改為 `class EngineConfigTests:`。
   - 另一組保留繼承，但在類別內加入 `__unittest_skip__ = True`。
   - 將相同繼承移除操作套用至 `tests/test_bdd_scenarios.py:244`。

   Python 3.9.6、3.15.2 的前兩組實測結果一致：

   ```text
   no_testcase_base findings 0 cli_exit 0 codes []
   discovered 0 is_TestCase False

   skip_class findings 0 cli_exit 0 codes []
   discovered 4 is_TestCase True
   testsRun 4 skipped 4 errors 0 failures 0
   ```

   核心情境類別移除繼承後，Python 3.15.2 亦回報：

   ```text
   core_no_testcase_base findings 0 CLI exit 0 []
   ```

   探測命令均 exit `0`。這表示沒有被 unittest 收集的案例，其 `AC-ASSERT` 與核心標籤仍被視為有效，未達 `docs/plans/mcts-engine-p2.md:446` 的案例與測試方法雙向一致要求，屬第一層「規格未達」。應補齊收集資格與停用狀態判定及回歸測試；無法靜態判定時應明確回報。

無另外列出的建議。

**驗證結果**

所有 Python 指令均設定 `PYTHONDONTWRITEBYTECODE=1`；unittest 與記憶體探測另移除 `AC_RUN_DIR`。

| 檢查項目 | 實測結果 |
|---|---|
| `git diff --name-status <基準> <受審>` | exit `0`；僅新增兩個允許檔案，符合 `docs/plans/mcts-engine-p2.md:451` |
| `git diff --check <基準> <受審>` | exit `0`，無輸出 |
| R2 至受審版本的測試差異 | `git diff --numstat … -- tests/test_bdd_trace.py` exit `0`；`199` 行新增、`0` 行刪除 |
| 紅燈版本、R2 與受審版本的斷言 AST 比對 | 命令 exit `0`；兩組 `assertions_removed_or_changed` 均為 `0` |
| 基準、紅燈、R1、R2 的祖先核對 | `git merge-base --is-ancestor …` 各 exit `0` |
| 紅燈 commit trailer | `verify-trailers.sh --red-commit … --phase mcts-engine-p2-p11` exit `0` |
| 兩版本：`scripts/verify_bdd_trace.py --root .` | 各 exit `0`；`PASS`、`0 findings` |
| 兩版本：`unittest discover -s tests -p test_engine_pysyntax.py -v` | 各 exit `0`；1 個測試 `OK` |
| 兩版本：`scripts/verify_arch.py --all --require-clean-git` | 各 exit `0`；`PASS` |
| R2 條件方法重綁／條件類別覆蓋 | 兩版本皆正確拒絕；CLI exit `1`，分別 4／13 項 finding |
| 直接屬性覆寫 | 兩版本皆正確拒絕；CLI exit `1`，4 項 finding |
| 缺少標記／重複案例／核心標籤漂移 | Python 3.15.2 皆正確拒絕；CLI exit `1`，分別 1／2／2 項 finding |
| 核心方法條件重綁 | Python 3.15.2 正確拒絕；CLI exit `1`，6 項 finding |
| 結束時 `git --no-optional-locks status --porcelain=v1 --untracked-files=all` | exit `0`，無輸出 |

交接的檔案邊界、祖先鏈及既有斷言保留主張經本輪核對。已讀取紅燈紀錄；三個案例因未實作而失敗的紀錄見 `../mcts-dual-system-records/mcts-engine-p2/red-p11.md:28`。

**未驗證項目與原因**

- 未重跑 `unittest discover -s tests -p test_bdd_trace.py -v`：會建立暫存目錄並寫入複本，見 `tests/test_bdd_trace.py:99`、`:129`。交接記載兩版本各 3/3 通過，屬既有紀錄，未當成本輪實測結果（`../mcts-dual-system-records/mcts-engine-p2/handoff-p11.md:30`、`:35`）。
- 未執行全套 unittest、`scripts/run_dual_python.sh`、`ac_trace.py --red`／`--run`：涉及檔案、暫存資料或報告寫入。記憶體探測不替代完整驗收。
- 未即時查證遠端推送狀態；未執行任何 git 寫入或修改檔案。

**試跑觀察**

系統 `git` 入口嘗試建立 xcrun 快取，遭唯讀環境拒絕；後續改用 CommandLineTools 實際執行檔完成檢查。首次記憶體探測使用 heredoc，shell 因無法建立暫存檔而 exit `1`；改用 `python -c` 後完成。兩者均為工具執行限制，未列為受審程式缺陷。

審查結論：需修正