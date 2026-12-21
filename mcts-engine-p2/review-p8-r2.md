基準 SHA：0074902212739b6e3bc0d8ef2f3803be9dc29731
受審 SHA：9339562eade76b9619a1e66a5b669c60f897f8c6

本輪需修正：同名檔案的預先拒絕已補上，但最終替換仍有競爭覆寫風險，尚未達到 M8 保留既有無關檔案的完成條件。

**問題清單**

1. **[阻塞] 獨占建立佔位檔，未使最後檢查與替換成為不可分割的操作。**

   `src/mcts_engine/overlay.py:583` 檢查目的檔身分，`:603` 才執行無條件替換的 `os.replace`；後備分支亦於 `:791`、`:798` 檢查，`:814` 替換。`O_EXCL` 僅保障建立當下目的名稱不存在，未保障後續替換時仍是同一檔案。因此，最後檢查後的目的項目變動仍可能造成無關資料遭覆寫，違反 `docs/plans/mcts-engine-p2.md:392`，屬第一層硬阻塞。

   對抗查核結果：新增測試的 `before_replace_hook` 在獨占建立之前執行（`src/mcts_engine/overlay.py:518`、`:559`；後備分支 `:759`、`:773`）。`tests/test_trajectory_store.py:749`、`:794` 驗證的是較早時點的碰撞，無法排除上述風險。

   請修正最終提交的防覆寫保證並補足驗證證據；交接紀錄 `../mcts-dual-system-records/mcts-engine-p2/handoff-p8.md:23`「澈底消除 TOCTOU 覆寫與誤刪風險」也須隨結果調整。本項為靜態程式路徑判定，未執行覆寫試驗。

2. **[建議] 後備分支的目錄替換案例未驗證暫存檔殘留，交接敘述過強。**

   後備分支先寫入完整暫存檔（`src/mcts_engine/overlay.py:751`），目錄鏈改變後會拒絕提交，但也跳過清理（`:828`）。測試還原被移走的目錄後只檢查 `innocent.json`，沒有檢查暫存檔（`tests/test_trajectory_store.py:837`）。因此，交接紀錄 `handoff-p8.md:5` 所稱這類案例具有「零殘留」斷言並不成立。建議補上殘留檢查，並如實說明安全清理的限制。

**驗證結果**

以下 `<基準>`、`<受審>` 指上列 SHA；Git 檢查改用 `/Library/Developer/CommandLineTools/usr/bin/git`。

- **修改範圍符合規劃**：`git diff --name-status <基準> <受審>`，exit `0`，僅新增規劃允許的四個檔案；允許清單見 `docs/plans/mcts-engine-p2.md:393`。
- **紅燈後測試未刪行**：`git diff --numstat dff37136fdb89bd63db9815667b39bc2d60ceb96 <受審> -- tests/`，exit `0`，輸出 `239 0 tests/test_trajectory_store.py`。
- **差異格式檢查通過**：`git diff --check <基準> <受審>`，exit `0`、無輸出。
- **雙版本架構檢查通過**：Python 3.9.6、3.15.2 分別執行 `PYTHONDONTWRITEBYTECODE=1 <python> -B scripts/verify_arch.py --all --require-clean-git`，均 exit `0`、輸出 `PASS`。
- **雙版本純記憶體檢查通過**：以 `<python> -B -c …` 執行識別字、相對路徑、強制公開判定、樹分支配對、Schema payload 與不同父節點拒絕等 **28 項檢查**，均 exit `0`、輸出 `memory checks: 28 PASS`。四個新增檔案亦通過 Python 3.9 語法解析。這些檢查不涵蓋落盤。
- **既有證據核對**：R2 JUnit 記錄七項、無失敗／錯誤／略過（`.scratch/ac-runs/01043b84/junit.xml:3`）；對應報告記錄受審版本、Python 3.9.6、測試 exit `0`（`../mcts-dual-system-records/mcts-engine-p2/partial-run-p8-r2.md:11`）。紅燈 XML 解析為 183 項、七項錯誤，與原始紅燈紀錄相符，未當成本輪失敗（同目錄 `red-p8.md:12`、`:28`）。
- **版本與工作樹核對**：末次 `git rev-parse HEAD` 與受審版本一致；`git --no-optional-locks status --porcelain=v1 --untracked-files=all`，exit `0`、無輸出。

**未驗證項目與原因**

- 未重跑兩個專項及全套 `unittest discover`：會建立目錄、寫檔及替換目錄，違反嚴格唯讀限制，例如 `tests/test_trajectory_overlay.py:55`、`tests/test_trajectory_store.py:179`、`:677`。
- 未執行 `ac_trace.py --red`／`--run`：會寫入驗收紀錄；本輪僅讀取保存證據。
- 交接所稱雙版本全套 **183/183 通過**未獨立重現；該聲明見 `handoff-p8.md:33`、`:38`。
- 未驗證其他作業系統的實際後備寫入、遠端即時狀態，以及後續 4.5 合併與 4.6 整合驗收。

**試跑觀察**

- 系統 Git／Python 啟動器曾嘗試建立 `/tmp/xcrun_db-*` 快取，遭沙盒拒絕；未放寬權限。直接使用 Command Line Tools Git 後檢查成功，兩項架構檢查最終亦均 exit `0`。
- 本輪未修改檔案，未執行任何 Git 寫入操作。

審查結論：需修正