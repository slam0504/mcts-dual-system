基準 SHA：0074902212739b6e3bc0d8ef2f3803be9dc29731
受審 SHA：dd19abf4a903e50acc363a8b1d9a4565c67e4357

本輪通過，附一項建議。依草案第 4.4 節審查完整基準差異，非確認輪 3C；未發現第一層硬阻塞或符合第二層重大三條件的問題。

**問題清單**

- **[建議] `save_from_tree()` 遺漏傳遞 `before_write_hook`。** 參數宣告於 `src/mcts_engine/trajectory.py:486`，但呼叫底層寫入函式時未傳入（`:533`）；`save_tree()` 雖於 `:570` 轉交，仍會在此遺失。建議補齊，使各入口的測試掛鉤一致。現有新增競態測試使用 `store.save()`（`tests/test_trajectory_store.py:1261`），未覆蓋此入口。這不影響目前底層目錄固定機制，也不是核定完成條件中的必要掛鉤，列為建議。

**完成條件與既有評語查核**

- **R3 後備寫入問題已修正。** 子行程逐層切換目錄並核對目錄身分（`src/mcts_engine/overlay.py:808`、`:869`），暫存檔建立、寫入及清理使用固定工作目錄中的單段檔名（`:928`、`:941`、`:1023`）。不再使用上一輪指出的完整路徑開啟暫存檔。此為靜態查核結論，未重跑寫入競態。
- **新增測試有實質斷言。** 根目錄與巢狀目錄替換案例檢查寫入中途的外部目錄、原目錄暫存檔位置及事後清理（`tests/test_trajectory_store.py:1143`、`:1190`、`:1269`、`:1307`）。後備分支只 mock 平台能力判定，仍執行實際寫入流程（`:1256`），未 mock 檔案操作結果。
- **防覆寫機制保留。** 兩分支使用核心 `os.link` 提交（`src/mcts_engine/overlay.py:595`、`:982`）；測試檢查碰撞檔案的內容與 inode 不變（`tests/test_trajectory_store.py:880`、`:1023`）。
- **C10 主要行為符合要求。** 私密目錄檢查先於無 Rejected 分支回傳（`src/mcts_engine/trajectory.py:439`、`:445`、`:504`、`:513`）；payload 固定為私密、非合成資料並通過 Schema 檢查（`:335`、`:345`）。同父配對與不配對拒絕亦通過本輪純記憶體查核。
- **修改範圍符合規劃。** `git diff --name-status <基準> <受審>` exit `0`，僅新增規劃允許的四檔；允許清單見 `docs/plans/mcts-engine-p2.md:393`。

**驗證結果**

Git 檢查使用 `/Library/Developer/CommandLineTools/usr/bin/git`。

| 檢查 | 實測結果 |
|---|---|
| `git diff --check <基準> <受審>` | exit `0`，無輸出 |
| `git diff --numstat <紅燈版本> <受審> -- tests/` | exit `0`；`764 0 tests/test_trajectory_store.py`，未刪除紅燈版本的測試行 |
| 雙版本執行 `PYTHONDONTWRITEBYTECODE=1 <python> -B scripts/verify_arch.py --all --require-clean-git` | Python 3.9.6、3.15.2 均 exit `0`、`PASS` |
| 雙版本執行純記憶體查核 | 均 exit `0`、`41 checks PASS`；涵蓋識別字、相對路徑、強制公開模式、樹分支配對、payload、不同父節點拒絕及四檔 Python 3.9 語法解析 |
| 測試探索 | 183 項；未執行測試方法 |
| 保存的 R4 JUnit | 7 項，失敗／錯誤／略過均為 `0`，見 `.scratch/ac-runs/b3f89619/junit.xml:3` |
| `git --no-optional-locks status --porcelain=v1 --untracked-files=all` | exit `0`，無輸出 |
| `git rev-parse HEAD origin/feat/mcts-engine-p2-p8` | exit `0`，兩者皆符合受審版本；僅確認本機參照 |

保存的部分驗收紀錄綁定本輪版本，測試指令結束碼為 `0`（`../mcts-dual-system-records/mcts-engine-p2/partial-run-p8-r4.md:14`）。該紀錄明載不能取代完整整合驗收（`:3`）。

**未驗證項目與原因**

- 未執行專項及全套 `unittest discover`：會建立、寫入、替換及刪除檔案，違反嚴格唯讀要求，例如 `tests/test_trajectory_overlay.py:55`、`tests/test_trajectory_store.py:179`、`:1216`。
- 未執行 `ac_trace.py --red`／`--run`：會寫入驗收紀錄。
- 交接所稱雙版本全套 **183/183 通過**未獨立重現；本輪僅確認探索數量、保存的七項 JUnit 及上述唯讀檢查。交接聲明見 `handoff-p8.md:34`、`:38`。
- 未驗證其他作業系統的實際後備寫入、遠端即時推送狀態，以及後續 squash 合併與完整整合驗收。

**試跑觀察**

系統 Git／Python 啟動器曾嘗試建立 `/tmp/xcrun_db-*` 快取，遭唯讀沙盒拒絕；後續直接使用 Command Line Tools 執行檔完成相關查核。未提升權限、未修改檔案、未執行 Git 寫入操作。

審查結論：通過