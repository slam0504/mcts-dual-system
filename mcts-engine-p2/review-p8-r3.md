基準 SHA：0074902212739b6e3bc0d8ef2f3803be9dc29731
受審 SHA：d2c546d1b0c1092dc63e308b89b7811cbfbfe4b4

本輪需修正：目的名稱碰撞的防覆寫修正成立，但後備寫入路徑仍無法保證目錄替換期間的私密隔離。本次為第 3 輪，依要求審查完整基準差異，非 3C。

**問題清單**

1. **[阻塞] 後備分支在目錄檢查後，仍以未錨定的完整路徑寫入私密內容。**

   `src/mcts_engine/overlay.py:701` 檢查根目錄身分，`:726` 檢查中間目錄，但 `:746` 仍以完整路徑開啟暫存檔，接著於 `:755` 寫入完整內容；直到 `:763` 才重驗目錄鏈。`O_NOFOLLOW` 保護最後一段名稱，不能固定父目錄的解析結果，因此事後偵測到目錄變動，不能撤回已發生的外部寫入。

   這違反 `docs/plans/mcts-engine-p2.md:391` 的競爭隔離條件及 `docs/acceptance/mcts-engine-p2.md:156` 的異常時不得洩漏要求，屬第一層安全硬阻塞。這是靜態程式路徑判定，本輪未執行寫入重現。

   對抗查核：既有後備目錄替換測試在 `before_replace_hook` 才替換目錄（`tests/test_trajectory_store.py:834`），此時暫存內容已寫完；新增提交前測試則檢查目的名稱碰撞（`:1024`），兩者均未驗證上述隔離保證。請採用可維持目錄身分的寫入機制；無法提供同等保護的平台應在寫入前明確拒絕。交接紀錄 `../mcts-dual-system-records/mcts-engine-p2/handoff-p8.md:25` 的外部目錄「保證零寫入」聲明亦須隨修正結果調整。

**既有評語查核**

- **R2 目的檔覆寫問題已針對性修正。** 兩分支改用 `os.link` 提交（`src/mcts_engine/overlay.py:588`、`:792`），不再無條件替換目的檔。新增測試在提交前放入同名一般檔案及 symlink，檢查內容、身分與暫存檔清理（`tests/test_trajectory_store.py:881`、`:937`、`:969`、`:1024`）。本輪確認程式與斷言，未重跑落盤測試。
- **R2 暫存檔殘留的紀錄問題已修正。** 測試明確斷言後備目錄替換後留存一個隔離暫存檔（`tests/test_trajectory_store.py:851`）；交接亦已區分兩分支的清理限制（`handoff-p8.md:25`）。

**驗證結果**

以下 Git 指令使用 `/Library/Developer/CommandLineTools/usr/bin/git`；`<基準>`、`<受審>` 指上述版本。

- `git diff --name-status <基準> <受審>`：exit `0`，僅新增規劃允許的四檔，符合 `docs/plans/mcts-engine-p2.md:393`。
- `git diff --numstat dff37136fdb89bd63db9815667b39bc2d60ceb96 <受審> -- tests/`：exit `0`，輸出 `518 0 tests/test_trajectory_store.py`；原始測試未刪行。
- `git diff --check <基準> <受審>`：exit `0`，無輸出。
- Python **3.9.6、3.15.2** 分別執行 `PYTHONDONTWRITEBYTECODE=1 <python> -B scripts/verify_arch.py --all --require-clean-git`：均 exit `0`、輸出 `PASS`。
- 雙版本執行純記憶體檢查：均 exit `0`、**43 項 PASS**，涵蓋識別字與相對路徑驗證、強制公開模式、樹分支配對、Schema payload、不同父節點拒絕、四檔 Python 3.9 語法解析及保存證據檢查。
- 測試探索取得 **183 項**，未執行測試方法。七個 S08 方法與測試清單對應，位置為 `tests/test_trajectory_overlay.py:49`、`:116`、`:173`，以及 `tests/test_trajectory_store.py:173`、`:431`、`:549`、`:647`。
- 保存的 R3 JUnit 為 **7 項、失敗／錯誤／略過均為 0**（`.scratch/ac-runs/86e6808a/junit.xml:3`）；這是既有執行證據，非本輪重跑結果。
- 最後 `git rev-parse HEAD` 符合受審版本；`git --no-optional-locks status --porcelain=v1 --untracked-files=all`：exit `0`、無輸出。

**未驗證項目與原因**

- 未執行兩個專項及全套 `unittest discover`：測試會建立、寫入及替換檔案／目錄，違反嚴格唯讀要求，例如 `tests/test_trajectory_overlay.py:55`、`tests/test_trajectory_store.py:179`、`:683`。
- 未執行 `ac_trace.py --red`／`--run`：會寫入驗收紀錄。
- 交接所稱雙版本全套 **183/183 通過**未獨立重現；該聲明位於 `handoff-p8.md:33`、`:37`。
- 未驗證其他作業系統的實際後備寫入、遠端即時狀態，以及後續合併與整合驗收。

**試跑觀察**

- 系統 Git 啟動器嘗試建立 `/tmp/xcrun_db-*` 快取，遭沙盒拒絕；改用 Command Line Tools Git 後檢查成功。
- heredoc 執行方式因需要暫存檔遭拒；改用 `python -B -c` 後，純記憶體檢查成功。未提升權限。
- 本輪未修改檔案，未執行任何 Git 寫入操作。

審查結論：需修正