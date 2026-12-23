本輪需修正：尚缺規劃書明列的「兩份正式清單共存時，symlink 清單讀取錯誤」驗證。

基準 SHA：517b7a91ffe569660706f0b0c0bde69cd650034d
受審 SHA：d7c4915a758e5d5917ef15794b18a67c55b350f8

**問題清單**

- [阻塞] M2.5 完成條件尚未全部涵蓋。`docs/plans/mcts-engine-p3.md:155` 明列兩份正式清單共存時，須驗證目錄／symlink 讀取錯誤。新增共存測試只建立成功、目錄、零清單三種情境（`tests/test_bdd_trace.py:1415`、`:1432`、`:1444`）；既有 symlink 案例直接複製目前工作區，未建立模擬 P3 清單（`:1392`）。實測 `ls docs/acceptance/*.tests.md` 僅列出 P2 清單，exit 0，因此既有案例不能補足此項要求。請增加雙正式清單共存下的 symlink 案例，斷言非零結束碼、`BDD-MANIFEST-READ-ERROR`、正確清單路徑及無 traceback。此項屬完成條件未達，依第一層規則判定需修正。
- 建議：無。

**變更與交接查核**

- 修改範圍符合規劃：`git diff --name-only` 僅列出 `tests/test_bdd_trace.py`，exit 0；允許範圍見 `docs/plans/mcts-engine-p3.md:157`。
- 記憶體內比對確認前 1181 行完全相同，測試方法由 10 支增為 11 支，無移除既有測試方法，exit 0。合成夾具已改用獨立名稱（`tests/test_bdd_trace.py:1186`），零清單案例會刪除全部清單（`:1369`）。
- 已讀交接驗證紀錄：兩版 Python 各記載 12 tests OK、BDD 零 findings、架構 PASS；這是執行者提供的歷史證據，並非本輪重新執行的完整測試結果（`/Users/eason/playground/mcts-dual-system-records/mcts-engine-p3/verify-p2-5-r1.log:18`、`:38`）。

**本輪實測結果**

下列 Python 檢查均設定 `PYTHONDONTWRITEBYTECODE=1`：

| 檢查 | 結果 |
|---|---|
| `/usr/bin/python3 scripts/verify_bdd_trace.py --root .` | exit 0，0 findings |
| `/opt/homebrew/bin/python3 scripts/verify_bdd_trace.py --root .` | exit 0，0 findings |
| 兩版 Python 執行 `scripts/verify_arch.py --all --require-clean-git` | 均 exit 0，PASS |
| 兩版 Python 以 `PYTHONPATH=src` 執行 `-m unittest tests.test_engine_pysyntax -v` | 均 exit 0，各 1 test OK |
| `git diff --check`，範圍為本輪兩個指定版本 | exit 0，無輸出 |
| `git diff --exit-code HEAD -- tests/test_bdd_trace.py` | exit 0，工作檔與受審版本一致 |
| `git --no-optional-locks status --porcelain --untracked-files=all` | exit 0，空輸出 |
| `test ! -e .scratch` | exit 0 |

**未驗證項目與原因**

- 未重新執行兩版 Python 的 `-m unittest tests.test_bdd_trace tests.test_engine_pysyntax -v` 完整指令：BDD 測試會建立及刪除暫存目錄與夾具，違反本次嚴格唯讀限制；寫入位置可見 `tests/helpers.py:37`、`:41` 及 `tests/test_bdd_trace.py:44`。
- 未驗證合併後完整回歸及正式 M3 清單共存；本輪沒有執行合併或建立任何檔案。

**試跑觀察**

系統 Git／Python 啟動時曾回報無法建立 `/tmp/xcrun_db-*` 快取；相關唯讀檢查仍取得上述 exit 0 結果。未提高權限或重試寫入。

審查結論：需修正