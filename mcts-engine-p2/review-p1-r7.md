本輪需修正：既有測試通過，但獨立反例確認 `finally` 的字典修改未傳入迴圈跳出狀態，仍會漏判承諾範圍內的 Python 3.9 不相容呼叫。

基準 SHA：60599bf30861738a171516a311b549587ea82d07
受審 SHA：bf93c83fd3c718d33f4ea7b06b2707e360dc88f9

本次依草案第 4.4 節審查完整基準差異，非確認輪 3C。全程未修改檔案，未執行 Git 寫入操作。以下 `R/` 代表 `/Users/eason/playground/mcts-dual-system-records/mcts-engine-p2/`。

**問題清單**

**[阻塞] B6：`break`／`continue` 的狀態快照未套用 `finally` 修改**

重現原始碼：

```python
from __future__ import annotations
opts = {}
for _ in [1]:
    try:
        break
    finally:
        opts["strict"] = True
list(zip([1], [2], **opts))
```

實際執行必先完成 `finally`，因此最後傳入 `strict=True`。雙版本獨立實測如下：

| 項目 | Python 3.9.6 | Python 3.15.2 |
|---|---|---|
| `check_py39_source_compatibility(source)` | `[]`，漏判 | `[]`，漏判 |
| `assert check(source)` | `AssertionError`，exit `1` | `AssertionError`，exit `1` |
| 執行上述原始碼 | `TypeError: zip() takes no keyword arguments` | 成功 |

將 `break` 換成 `continue`，雙版本靜態檢查同樣回傳 `[]`。對照測試則確認：移除跳躍、保留 `finally` 寫入，或將寫入移至 `break` 前，均能檢出違規；對照斷言程序雙版本皆 exit `0`。

原因與位置：

- `src/mcts_engine/config.py:3322`、`:3331` 在遇到跳躍時保存修改前的獨立快照。
- `src/mcts_engine/config.py:3496` 至 `:3506` 雖走訪 `finally`，卻沒有更新已保存的迴圈跳躍快照。
- `src/mcts_engine/config.py:3371`、`:3378` 至 `:3382` 隨後採用舊快照，丟失 `finally` 的修改。

反方向也會誤判：若原先有 `strict`，在 `finally` 執行 `opts.clear()`，實際雙版本均成功，檢查器卻仍回報禁止的 `zip(strict=...)`。

此例只使用常值序列、單層字典與常數鍵，符合 `docs/plans/mcts-engine-p2.md:100` 及 `src/mcts_engine/config.py:3710` 的靜態承諾；交接亦宣稱已強化相關控制流程（`R/handoff-p1.md:4`）。因此屬第一層「規格未達／獨立驗證失敗」，不適用第二層重大三條件降級。

修正須讓離開 `try` 的各條跳躍路徑先套用 `finally`，再交給迴圈合併；補入上述新增鍵反例與移除鍵正例，並保留既有測試。

本輪無另列建議項目。

**驗證結果**

所有 Python 執行均設定 `PYTHONDONTWRITEBYTECODE=1`，測試取消 `AC_RUN_DIR`，避免寫入資料來源紀錄。

| 測試／檢查 | 實測結果 |
|---|---|
| 雙版本 `-m unittest discover -s tests -p test_engine_pysyntax.py -v` | 各 1 支，均 `OK`、exit `0` |
| 雙版本以 `unittest.TestSuite` 執行 S01_1、S01_3、S01_4 | 各 3 支，均 `OK`、exit `0` |
| 雙版本 `scripts/verify_arch.py --all` | 均輸出 `PASS`、exit `0` |
| 雙版本記憶體設定邊界探測 | ECE 負值／超限、三項預算超限均拒絕；ECE `0.05` 接受，exit `0` |
| B6 獨立檢出斷言 | 雙版本均 exit `1`，詳見上文 |
| `git diff --check <基準> <受審>` | 無輸出、exit `0` |
| `git diff --name-status <基準> HEAD` | 僅新增 M1 允許的八個檔案，符合 `docs/plans/mcts-engine-p2.md:246` |
| 紅燈至受審版本的測試差異 | 設定測試 `87/0`、語法測試 `675/0`；逐次提交均無刪除行 |
| 紅燈 commit 祖先關係 | `git merge-base --is-ancestor <紅燈> HEAD`，exit `0` |
| 新行程檢查延遲初始化及模型 | 兩個內省狀態均為 `None`；八個模型均 frozen、無 slots，exit `0` |
| `ac_trace.py --verify-chain R/acceptance-approval-v1.md` | 通過、exit `0` |
| 核准檔追蹤、與紀錄分支 HEAD 比對 | `ls-files`、`diff --exit-code` 均 exit `0`；目錄僅 v1，歷史僅一筆提交 |
| `ac_trace.py --coverage-only ...` | exit `1`，63 項皆為後續階段缺檔；與核准延後集合完全一致，對稱差集為空 |
| 結束時 `git status --porcelain --untracked-files=all` | 空白、exit `0` |

`--coverage-only` 的缺檔結果依 `R/acceptance-approval-v1.md:8`、`:15` 起的核准例外及 `docs/plans/mcts-engine-p2.md:478` 判讀，未將其宣稱為完整驗收通過。

R6 的 B4、B5 原始反例已納入 `tests/test_engine_pysyntax.py:460`、`:493`，隨本輪雙版本測試通過；S8 的待辦狀態也已更新（`R/handoff-p1.md:43`、`:49`）。這些修正不抵銷 B6。

**完成條件與 BDD 追溯**

| 核對項目 | 結果與證據 |
|---|---|
| 使用情境、關鍵斷言 | M1 情境相符；設定與 45 筆夾具測試實測通過。語法案例仍缺 B6，見 `docs/acceptance/mcts-engine-p2.md:27`、`tests/test_engine_config.py:126`、`:309` |
| 紅燈原因 | 已讀紅燈 Git 物件：四案因目標函式未實作，一案因 Python 門檻錯誤；符合 `R/red-p1.md:28` 至 `:32` |
| 規格與全部核准版本 | v1 逐版核對通過，核准檔已追蹤且與 HEAD 相同；無其他版本 |
| 資料來源 | `.scratch/ac-runs/aee98edb/data-sources.jsonl:1` 起五筆均為 `fake`，與測試及規格相符 |
| 測試清單 | M1 五案均登記，見 `docs/acceptance/mcts-engine-p2.tests.md:5`；其餘缺檔皆屬核准延後階段 |
| 測試削弱、跨階段修改 | 紅燈後逐次測試差異均只有新增；完整差異未修改其他階段測試 |
| 仍標「既有」的修改案例 | 不適用；核准紀錄全部 68 案列新增，見 `R/acceptance-approval-v1.md:9` |
| 非情境規則與整合驗收安排 | 本次未修改驗收文件；完整 `--run` 與逐版核對仍要求於整合執行，見 `docs/plans/mcts-engine-p2.md:479` |

另直接解析既有 R7 JUnit，確認 `tests=5, failures=0, errors=0, skipped=0`。既有部分報告綁定本次受審版本（`R/partial-run-p1-r7.md:9`、`:15`），但屬既有證據，不能替代本輪未執行項目或 B6 的失敗結果。

**未驗證項目與原因**

- 未重跑完整 `test_engine_config.py`：S01_2 會建立暫存目錄並寫檔（`tests/test_engine_config.py:223`、`:253`、`:271`），違反嚴格唯讀限制。本輪記憶體邊界探測不等同完整重跑。
- 未執行完整 `unittest discover -s tests -v`：包含上述寫檔測試，不能宣稱規劃書完整驗證命令已通過。
- 未重跑 `ac_trace.py --run`、`--run --cases` 或 `--red`：會建立執行目錄及證據檔。
- 未執行建置、安裝、`pre-audit.sh`、Milestone Audit 或合併後整合驗收；交接仍將相關項目列為待辦（`R/handoff-p1.md:44` 至 `:50`），本輪未代替這些關卡判定通過。

**試跑觀察**

系統 `/usr/bin/git` 啟動器嘗試建立 Xcode 快取而遭拒；改用 `/Library/Developer/CommandLineTools/usr/bin/git` 後完成唯讀檢查，未提升權限。結束時工作樹仍乾淨，狀態檢查 exit `0`。

審查結論：需修正