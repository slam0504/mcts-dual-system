第 8 輪審查通過；本輪實測與讀檔未發現需修正問題，尚未執行的整合驗證另列如下。

基準 SHA：3825899fccdba18f419658cd78e59360ec40a405
受審 SHA：2eedd89bdb2ca682ecb948a71948b3f27104df78

本次依草案第 4.4 節審查完整基準差異，非確認輪 3C。全程未修改檔案，未執行 Git 寫入。以下 `R/` 代表 `/Users/eason/playground/mcts-dual-system-records/mcts-engine-p2/`。

**審查判定與問題清單**

未發現需列出的問題或建議，依據如下：

- **修改範圍符合 M1**：`git diff --name-status <基準> <受審>` 僅列出允許的八個新增檔案，exit `0`；允許清單見 `docs/plans/mcts-engine-p2.md:246`。
- **前輪 B6 已解除**：雙版本獨立重測 `break`／`continue` 搭配 `finally` 新增 `strict`、清除 `strict`，四組皆符合預期，exit `0`。回歸樣本見 `tests/test_engine_pysyntax.py:535`、`:546`、`:773`、`:785`。
- **依本輪規格判定靜態檢查範圍**：規劃書已明列五項必檢承諾，將可變字典跨控制流程追蹤列為輔助檢查；實作說明與交接一致，見 `docs/plans/mcts-engine-p2.md:100`、`src/mcts_engine/config.py:3818`、`R/handoff-p1.md:26`。
- **未削弱既有測試**：紅燈提交後逐次測試差異均只有新增；累計設定測試 `87/0`、語法測試 `737/0`（新增／刪除行數），`git log --numstat` 與 `git diff --numstat` 均 exit `0`。
- **交接未將部分驗收冒充完整驗收**：部分報告明確標示不能用於 4.6／4.7，完整驗證仍列待辦，見 `R/partial-run-p1-r8.md:3`、`R/handoff-p1.md:45`。

**驗證結果**

Python 執行均設定 `PYTHONDONTWRITEBYTECODE=1`；直接執行測試時取消 `AC_RUN_DIR`，避免寫入證據檔。

| 執行項目 | 實測結果 |
|---|---|
| 雙版本 `unittest discover -s tests -p test_engine_pysyntax.py -v` | Python 3.9.6、3.15.2 各 1 支，均 `OK`、exit `0` |
| 雙版本 `unittest.TestSuite` 執行 S01_1、S01_3、S01_4 | 各 3 支，均 `OK`、exit `0`；包含全部 45 筆夾具對照 |
| 雙版本 `scripts/verify_arch.py --all` | 均輸出 `PASS`、exit `0` |
| 雙版本獨立靜態反例 | 各 15 組均檢出，exit `0`；涵蓋直接關鍵字、字面量展開、常數鍵、型別聯集及類別工廠 |
| 雙版本記憶體設定邊界探測 | 8 組非法輸入均拒絕，ECE `0.05` 接受，exit `0` |
| 雙版本共用模型檢查 | 八個模型皆為 frozen dataclass、無 slots，exit `0` |
| `git diff --check <基準> <受審>` | 無輸出、exit `0` |
| `ac_trace.py --verify-chain R/acceptance-approval-v1.md` | 通過、exit `0` |
| 核准紀錄追蹤與版本核對 | `ls-files`、`diff --exit-code HEAD` 均 exit `0`；目錄僅 v1，歷史僅一筆提交 |
| `ac_trace.py --coverage-only …` | exit `1`；63 項缺檔與核准延後集合完全相同，對稱差集為空；集合核對程序 exit `0` |
| 結束時 `git status --porcelain --untracked-files=all` | 空白、exit `0` |

`--coverage-only` 的 63 項缺檔屬後續階段已核准延後項目，依據為 `R/acceptance-approval-v1.md:8`、`:15` 及 `docs/plans/mcts-engine-p2.md:478`；此結果不代表完整驗收通過。

另讀取既有 R8 JUnit，確認 `tests=5, failures=0, errors=0, skipped=0`（`.scratch/ac-runs/4c2d1943/junit.xml:3`）；五筆資料來源皆為 `fake`，與測試及規格相符（同目錄 `data-sources.jsonl:1` 起）。報告綁定本輪受審版本，見 `R/partial-run-p1-r8.md:15`。這是既有證據，與本輪重跑結果分開判讀。

**完成條件與追溯**

- M1 五案均已登記，關鍵斷言分別檢查設定內容、拒絕邊界、45 筆夾具判定、套件宣告與語法防護，見 `docs/acceptance/mcts-engine-p2.tests.md:5`、`tests/test_engine_config.py:138`、`:187`、`:309`、`:359`、`tests/test_engine_pysyntax.py:40`。
- 已讀紅燈 Git 物件：目標函式當時為 `NotImplementedError`，套件門檻為 `>=3.8`，與 `R/red-p1.md:28` 至 `:32` 的失敗原因相符；紅燈提交為受審版本祖先，祖先核對 exit `0`。
- 本輪未修改驗收規格或其他階段測試；合併前仍須完成同一 SHA 的三道關卡，見 `docs/plans/mcts-engine-p2.md:464`。

**未驗證項目與原因**

- 未完整重跑 S01_2：會建立暫存目錄並寫檔，違反嚴格唯讀限制，見 `tests/test_engine_config.py:223`、`:253`、`:271`。記憶體探測不等同完整重跑。
- 未執行完整 `unittest discover -s tests -v`，因包含寫檔測試。
- 未執行 `ac_trace.py --run`、`--run --cases`、`--red`，因會建立執行目錄與證據檔。
- 未執行建置、安裝、`pre-audit.sh`、Milestone Audit 或合併後整合驗收；本結論不替代這些關卡。交接待辦見 `R/handoff-p1.md:43`。

**試跑觀察**

系統 Git／Python 啟動器嘗試建立 Xcode 快取而遭拒；後續使用 CommandLineTools 實體執行檔完成檢查。三次 heredoc 指令因 shell 無法建立暫存檔而未啟動，已改用不寫檔的 `python -c` 完成原定檢查，未提升權限。

審查結論：通過