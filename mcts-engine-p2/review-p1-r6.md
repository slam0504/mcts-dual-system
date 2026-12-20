本輪需修正：R5 的原始反例已通過，但獨立實測發現兩處封閉清單內的漏判。既有測試通過，尚不足以證明 M1 靜態檢查完成條件已達成。

基準 SHA：60599bf30861738a171516a311b549587ea82d07
受審 SHA：89bc0847eb4a0511f10f45a4f93c5511ee058b0d

依草案第 4.4 節審查完整基準差異，非確認輪 3C。全程未修改檔案，未執行 Git 寫入操作。以下 `R/` 代表 `/Users/eason/playground/mcts-dual-system-records/mcts-engine-p2/`。

**問題清單**

**[阻塞] B4：分支合併後遺失可能存在的字典別名關係**

重現原始碼：

```python
from __future__ import annotations
opts = {}
alias = opts
flag = False
if flag:
    alias = {}
opts["strict"] = True
list(zip([1], [2], **alias))
```

`flag` 為假，`alias` 仍指向 `opts`，因此最後會傳入 `strict=True`。

雙版本實測結果：

| 檢查 | Python 3.9.6 | Python 3.15.2 |
|---|---|---|
| 靜態檢查 | `[]`，漏判 | `[]`，漏判 |
| 實際執行 | `TypeError: zip() takes no keyword arguments` | 成功 |
| `assert check(source)` | exit `1` | exit `1` |

移除 `if flag: alias = {}` 後，靜態檢查能正確檢出，對照探測程序 exit `0`。

原因在 `src/mcts_engine/config.py:1419` 的 `_merge_symbol_maps()`：合併後的字典盒依兩分支物件識別配對建立。`opts` 與 `alias` 配對不同，合併後不再共享狀態；後續對 `opts` 加入鍵時，`alias` 未同步。相關呼叫位置為 `src/mcts_engine/config.py:1492`、`src/mcts_engine/config.py:2936`。

此例只有單層字典、直接別名、簡單條件與常數鍵，不需要任意動態求值或跨模組推論。`docs/plans/mcts-engine-p2.md:100` 明列字典別名同步，`src/mcts_engine/config.py:3275` 亦承諾此能力，故適用第一層「規格未達／獨立驗證失敗」。

修正應保留分支合併後仍可能存在的別名關係，新增此反例，並保留直接別名刪除及 `.copy()` 隔離正例。

**[阻塞] B5：推導式後段必為空，卻錯誤捨棄前段已執行的字典修改**

重現原始碼：

```python
from __future__ import annotations
opts = {}
[0 for x in [1] if (opts.update(strict=True) or True) if False]
list(zip([1], [2], **opts))
```

推導式結果雖為空，第一個條件中的 `update()` 仍會執行。

雙版本實測結果：

| 檢查 | Python 3.9.6 | Python 3.15.2 |
|---|---|---|
| 靜態檢查 | `[]`，漏判 | `[]`，漏判 |
| 實際執行 | `TypeError: zip() takes no keyword arguments` | 成功 |
| `assert check(source)` | exit `1` | exit `1` |

移除最後的 `if False` 後，靜態檢查能正確檢出，對照探測程序 exit `0`。

`src/mcts_engine/config.py:2881` 先彙整全部迭代來源及條件；任一項必為空或假，就在 `src/mcts_engine/config.py:2888` 將整段剩餘推導式隔離。因此前段已執行的修改也被丟棄。字典 `update()` 本身已有明確追蹤實作，見 `src/mcts_engine/config.py:3159`。

此例使用常值序列、常數條件及單層字典修改，仍屬 `docs/plans/mcts-engine-p2.md:100`、`:245` 的承諾範圍，適用第一層阻塞。

修正應依求值順序保留已執行前段的狀態，只隔離尚未執行的後段；另應保留未消費產生器及第一層空迭代的既有反例。

**[建議] S8：交接紀錄的已完成與待執行狀態需一致**

`R/handoff-p1.md:13`、`:45` 已記載提交推送及部分驗收完成，但 `:48`、`:52` 仍要求再次提交、回填 SHA、執行部分驗收。建議將已完成項目移出待辦，保留真正尚待完成的審計、審查與整合步驟。本項不符合第二層重大三條件，不阻塞。

**驗證結果**

本輪使用 Python 3.9.6 與 Python 3.15.2，均設定 `PYTHONDONTWRITEBYTECODE=1`；測試執行時取消 `AC_RUN_DIR`，避免寫入資料來源紀錄。

| 執行項目 | 實測結果 |
|---|---|
| 雙版本 `-m unittest discover -s tests -p test_engine_pysyntax.py -v` | 各 1 支測試，均 `OK`、exit `0` |
| 雙版本個別執行設定測試 S01_1、S01_3、S01_4 | 各 3 支測試，均 `OK`、exit `0` |
| 雙版本 `scripts/verify_arch.py --all` | 均輸出 `PASS`、exit `0` |
| B4、B5 獨立反例 | 雙版本靜態斷言均 exit `1`，詳見上文 |
| `git diff --check <基準> HEAD` | 無輸出、exit `0` |
| `git status --porcelain --untracked-files=all` | 空白、exit `0` |
| 紅燈 commit 祖先關係檢查 | exit `0` |
| 紅燈至受審版本的測試差異 | 設定測試 `87/0`、語法測試 `575/0`；逐次 commit 均無刪除 |
| 新行程載入設定後檢查內省狀態 | `_STDLIB_ROOTS`、`_BUILTIN_SCOPE` 均為 `None`，exit `0` |
| 八個共用資料模型檢查 | 全為 frozen dataclass、未定義 slots，exit `0` |
| `ac_trace.py --verify-chain R/acceptance-approval-v1.md` | 通過、exit `0` |
| 核准紀錄追蹤及與紀錄分支 HEAD 一致性 | `ls-files`、`diff --quiet` 均 exit `0` |
| `ac_trace.py --coverage-only ...` | exit `1`；63 個缺檔案例與 63 個核准延後案例完全一致，對稱差集為空，無其他案例診斷 |

R5 的 B3 原始 `clear`／`del`／`pop` 反例已納入 `tests/test_engine_pysyntax.py:355` 起的測試；S7 元組及串列刪除正例亦隨上述雙版本語法測試通過。這支持原始問題已解除，但不抵銷 B4、B5。

完整基準差異只新增 M1 允許的八個檔案，與 `docs/plans/mcts-engine-p2.md:246` 一致。套件宣告及例外、模型分別見 `pyproject.toml:5`、`src/mcts_engine/errors.py:4`、`src/mcts_engine/models.py:6`。

**BDD 追溯核對**

| 項目 | 結果與證據 |
|---|---|
| 1. 實際使用情境 | 設定、夾具及相容性情境相符；`docs/acceptance/mcts-engine-p2.md:27` |
| 2. 關鍵斷言 | 設定與夾具斷言實測通過；S01_5 尚漏 B4、B5；`tests/test_engine_config.py:126`、`:309`，上文獨立失敗證據 |
| 3. 紅燈原因 | 已讀取紅燈 Git 物件中的未實作例外，與 `R/red-p1.md:28` 起記載一致；版本門檻失敗見 `:31` |
| 4. 規格與核准一致 | 逐版核對 exit `0`；`R/acceptance-approval-v1.md:4` |
| 5. 資料來源宣告 | `.scratch/ac-runs/d5360b36/data-sources.jsonl:1` 起五筆皆為 `fake`，與測試資料來源相符 |
| 6. 測試清單完整 | M1 五案均已登記；`docs/acceptance/mcts-engine-p2.tests.md:5`；其餘缺檔集合與核准延後集合相同 |
| 7. 紅燈後削弱測試 | 未發現；逐次測試差異均只有新增，既有斷言仍保留 |
| 8. 全部核准版本核對 | 目錄僅有 v1；`--verify-chain` exit `0` |
| 9. 非情境區段改變判定 | 本次基準差異未修改驗收文件；靜態承諾依 `docs/plans/mcts-engine-p2.md:100` 判定 |
| 10. 完整整合驗收規劃 | `docs/plans/mcts-engine-p2.md:479` 要求完整 `--run` 與逐版核對，未以部分驗收取代 |
| 11. 跨階段測試削弱 | 本階段尚無跨階段合併情境；紅燈後逐次測試差異無刪除 |
| 12. 修改後仍標既有 | 不適用；v1 全部 68 案列為新增，見 `R/acceptance-approval-v1.md:9` |
| 13. 核准版本及延後案例 | 核准檔已追蹤、與 HEAD 相同，歷史僅一筆；63 個延後案例均缺對應測試檔，非已有測試卻未執行 |

另直接解析既有 R6 JUnit，得到 `tests=5, failures=0, errors=0, skipped=0`。該證據綁定本次受審版本，見 `R/partial-run-p1-r6.md:9`、`:15`；這是既有驗收證據，未宣稱為本輪重新執行全部五案。

**未驗證項目與原因**

- 未直接重跑完整 `test_engine_config.py`：S01_2 會在 `tests/test_engine_config.py:223` 建立暫存目錄，並於 `:253`、`:271` 寫檔，違反本輪嚴格唯讀限制。其既有通過證據見 `R/partial-run-p1-r6.md:116`。
- 未執行完整 `unittest discover -s tests -v`：會包含上述寫檔測試，因此未將規劃書完整驗證命令宣稱為通過。
- 未重跑 `ac_trace.py --run`、`--run --cases ...` 或 `--red`：這些模式會建立執行目錄及證據檔。本輪只讀取既有報告，並執行唯讀的逐版核對及 ID 對照。
- 未執行建置、安裝、`pre-audit.sh` 或 Milestone Audit：本輪未新增相關產出，也未代替其他獨立關卡作成通過判定。

**試跑觀察**

- 系統 `/usr/bin/git` 與 `/usr/bin/python3` 起初嘗試建立 Xcode 快取，遭唯讀環境拒絕。後續改用實際工具路徑完成查核，未提升權限。
- 初次使用 shell heredoc 時，shell 因無法建立暫存檔而 exit `1`；探測程式未執行。改用 `python -c` 後取得上述實測結果。
- 審查結束時工作樹仍為乾淨狀態，狀態檢查 exit `0`。

審查結論：需修正