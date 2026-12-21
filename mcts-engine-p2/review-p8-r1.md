基準 SHA：0074902212739b6e3bc0d8ef2f3803be9dc29731
受審 SHA：56848093e1bdb6748e95c01790ac9cdfda601c50

本輪需修正：既有同名一般檔案可能被無條件覆寫，未達 M8 保留無關檔案的完成條件。

**問題清單**

1. **[阻塞] 目標檔案碰撞時，沒有保護既有無關資料。**  
   `src/mcts_engine/overlay.py:491`、`:553` 的兩次目標檢查均允許既有一般檔案通過，之後於 `:567` 直接執行 `os.replace`；後備路徑亦於 `:632` 允許一般檔案，並於 `:673` 替換。`src/mcts_engine/trajectory.py:404` 接受自訂相對路徑，預設檔名也沒有既有檔案歸屬檢查。因此，既有同名檔案即使不是本次軌跡，仍會被覆寫。這違反 `docs/plans/mcts-engine-p2.md:392`「永遠不產生刪除或覆寫既有無關檔案」的要求，屬第一層硬阻塞。

   已對抗查核現有保留測試：`tests/test_trajectory_store.py:188` 建立的無關檔案與實際寫入目標不同，`:287` 只確認該不同路徑仍存在；競爭測試的 `:565`、`:605` 亦同，不能排除此問題。請補上同名碰撞的保護與回歸測試。以上為靜態程式路徑判定，本輪未執行覆寫試驗。

**驗證結果**

- **修改範圍符合規劃。** `git diff --name-status <基準> <受審>`，exit `0`，僅新增規劃允許的四個檔案；允許清單見 `docs/plans/mcts-engine-p2.md:393`。
- **紅燈後未刪改測試。** `git diff --numstat dff37136fdb89bd63db9815667b39bc2d60ceb96 <受審> -- tests/`，exit `0`、輸出為空。
- **差異格式檢查通過。** `git diff --check <基準> <受審>`，exit `0`、輸出為空。
- **雙版本架構檢查通過。** Python 3.9.6、3.15.2 分別執行 `PYTHONDONTWRITEBYTECODE=1 <python> -B scripts/verify_arch.py --all --require-clean-git`，均 exit `0`、輸出 `PASS`。
- **雙版本純記憶體檢查通過。** 以 `<python> -B -c …` 檢查識別字、相對路徑、強制公開判定、樹配對、Schema payload 與不同父節點拒絕，各 26 項通過，均 exit `0`。兩個新增模組亦通過 Python 3.9 語法解析。此檢查未涵蓋落盤。
- **保存證據核對。** `.scratch/ac-runs/34e0a2f1/junit.xml:3` 與 `.scratch/ac-runs/4c837761/junit.xml:3` 均記錄 7 項、無失敗／錯誤／略過；紅燈 XML 解析結果為 183 項、7 項錯誤，與交接所附紅燈報告相符（`../mcts-dual-system-records/mcts-engine-p2/red-p8.md:28`）。
- **工作樹狀態乾淨。** 審查末次 `git --no-optional-locks status --porcelain=v1`，exit `0`、輸出為空。

**未驗證項目與原因**

- 未重跑兩個專項 `unittest discover`、全套 `unittest discover -s tests -v`：測試會建立暫存目錄、寫檔及替換目錄，與本輪嚴格唯讀限制不符（例如 `tests/test_trajectory_store.py:178`、`:545`）。
- 未執行 `ac_trace.py --red`／`--run`：會產生驗收紀錄。本輪僅讀取既有報告與 JUnit。
- 交接所稱雙版本全套 **183/183 通過**，本輪未獨立重現；聲明位於 `../mcts-dual-system-records/mcts-engine-p2/handoff-p8.md:32`、`:37`。
- 未執行非 `dir_fd` 平台的實際落盤驗證，也未查詢遠端即時狀態。
- 4.5 合併及 4.6 整合驗證仍由整合者後續執行，交接亦列為待辦（同交接紀錄 `:43`）。

**試跑觀察**

- 初次使用系統 Git 啟動器時，出現 `/tmp/xcrun_db-*` 快取建立遭沙盒拒絕訊息；後續直接使用 Command Line Tools 的 Git，檢查成功。
- 純記憶體檢查初次採 heredoc，shell 因無法建立暫存檔而 exit `1`；改用 `python -B -c` 後雙版本均成功。此為指令啟動限制，未計為產品測試失敗。
- 本輪未修改檔案，未執行任何 Git 寫入操作。

審查結論：需修正