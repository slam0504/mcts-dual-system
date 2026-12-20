# mcts-engine-p2-p1 第 5 輪獨立審查紀錄

基準 SHA：60599bf30861738a171516a311b549587ea82d07
受審 SHA：82c7fa2d9e91f7dff8797a3d8e25f0a5a0d5b091

**本輪需修正。** R4 反例 A–E 與 S6 原始案例均已解除，紅燈後測試只有新增內容，未削弱既有斷言。但本輪實測發現，靜態檢查器會將未呼叫函式內的字典操作套用到外層，造成封閉清單第 5 項漏判。

本輪依草案第 4.4 節審查完整基準差異，未採用確認輪 3C。全程唯讀，未修改檔案或執行 Git 寫入操作。

以下以 `R/` 代表 `../mcts-dual-system-records/mcts-engine-p2/`，以 `W/` 代表 `../workflow/git-branch-workflow/`。

## 一、問題清單

### [阻塞] B3　未呼叫函式內的字典操作會造成外層 `zip(strict=...)` 漏判

**規格依據**

- `docs/plans/mcts-engine-p2.md:99-101` 明列單層字典變數、別名同步與 `del`／`pop`／`clear` 移除屬於靜態封閉清單。
- `docs/plans/mcts-engine-p2.md:245` 將封閉清單內的靜態樣本列入 M1 驗收範圍。
- `src/mcts_engine/config.py:2775-2782` 的公開函式說明也承諾上述能力。

**最小重現案例**

```python
from __future__ import annotations
opts = {"strict": True}

def unused():
    opts.clear()

list(zip([1], [2], **opts))
```

`unused()` 從未被呼叫，因此執行至 `zip()` 時，`opts` 仍含 `strict`。

本輪以相同原始碼分別送入 `check_py39_source_compatibility()`，再交由兩個 Python 直譯器實際執行，並替換函式本體進行對照。

| 未呼叫函式的本體 | 靜態檢查，兩版本 | Python 3.9.6 | Python 3.15.2 |
|---|---|---|---|
| `pass` | 正確檢出 `zip(strict=...)` | `TypeError` | 成功 |
| `opts.clear()` | `[]`，漏判 | `TypeError` | 成功 |
| `del opts["strict"]` | `[]`，漏判 | `TypeError` | 成功 |
| `opts.pop("strict")` | `[]`，漏判 | `TypeError` | 成功 |

雙版本的獨立回歸斷言均 exit `1`，實測輸出如下。

```text
AssertionError: missed strict
```

Python 3.9.6 的實際錯誤為：

```text
TypeError: zip() takes no keyword arguments
```

**原因追查**

| 程式位置 | 查證結果 |
|---|---|
| `src/mcts_engine/config.py:1303-1311` | `_lookup_symbol()` 可取得外層作用域的符號物件。 |
| `src/mcts_engine/config.py:2317-2358` | `_visit_function_like()` 在走訪函式定義時直接走訪函式本體，只新增函式區域作用域，未隔離外層可變字典鍵集合。 |
| `src/mcts_engine/config.py:2579-2587` | `visit_Delete()` 直接對取得的 `dict_box` 執行 `discard()`。 |
| `src/mcts_engine/config.py:2685-2692` | `pop()` 與 `clear()` 直接修改同一個 `dict_box`。 |
| `src/mcts_engine/config.py:2694-2706` | 後續檢查 `zip()` 時，原本存在的 `strict` 已從靜態追蹤狀態中消失。 |

這個反例只使用單層字典、靜態常數鍵、未呼叫的函式定義及直接字典展開。判斷外層字典仍保有 `strict` 不需要跨模組求值、推論未知函式回傳值或多層執行期間接推論。

因此仍屬使用者拍板的第 5 項靜態封閉範圍。

**阻塞判定**

依 `W/git-branch-workflow-draft.md:148-155`，本項同時具有獨立驗證失敗及規格未達的證據，適用第一層無條件硬阻塞。

**修正要求**

- 隔離走訪函式定義時對外層字典追蹤狀態的修改，保留同一作用域內必要的別名同步。
- 純新增上述三種未呼叫函式的回歸反例。
- 保留 R5 已通過的直接移除、別名移除及淺拷貝隔離正例。
- 雙版本重驗，確認靜態檢查結果與 Python 3.9 實際執行結果一致。

### [建議] S7　`del` 的元組目標仍可能造成誤判

以下合法原始碼在兩個 Python 版本都能成功執行。

```python
from __future__ import annotations
opts = {"strict": True}
del (opts["strict"],)
zip(**opts)
```

兩版本靜態檢查均回傳：

```text
test.py:4: zip(strict=...) requires Python 3.10+ and is forbidden
```

`src/mcts_engine/config.py:2579-2587` 僅在直接目標是 `ast.Subscript` 時移除已知鍵，未遞迴處理元組中的刪除目標。

這是低頻語法形式的誤判，會明確報錯。未同時符合第二層重大三條件，列為建議。

## 二、R4 反例與 S6 解除核對

本輪直接讀取 `R/review-p1-r4.md` 的原始 Python 樣本，獨立執行靜態檢查與雙版本實跑。

| 項目 | R5 回歸測試位置 | 本輪實測 | 判定 |
|---|---|---|---|
| A 字串常數字典鍵 | `tests/test_engine_pysyntax.py:296-302` | 檢出 `zip(strict=...)` | 解除 |
| B 字典別名更新 | `tests/test_engine_pysyntax.py:304-310` | 檢出 `zip(strict=...)` | 解除 |
| C 常值序列迴圈解構 | `tests/test_engine_pysyntax.py:312-327` | 檢出執行期型別聯集 | 解除 |
| D 條件運算式型別聯集 | `tests/test_engine_pysyntax.py:329-338` | 檢出執行期型別聯集 | 解除 |
| E 常數串接關鍵字 | `tests/test_engine_pysyntax.py:340-353` | 檢出 `dataclass(slots=...)` | 解除 |
| S6 直接刪除字典鍵 | `tests/test_engine_pysyntax.py:461-466` | 回傳 `[]`，雙版本執行成功 | 解除 |

A–E 在 Python 3.9.6 均實際發生 `TypeError`，Python 3.15.2 均執行成功。雙版本原始樣本探測程序皆 exit `0`。

另外，`tests/test_engine_pysyntax.py:468-506` 的 `pop`、別名刪除、`clear` 與淺拷貝隔離正例，也隨雙版本語法測試實際通過。

**R4 原始問題的解除證據成立。** B3 是本輪另外重現的作用域問題。

## 三、靜態封閉邊界與執行期防線

已依修訂後的 `docs/plans/mcts-engine-p2.md:99-101,245` 判定範圍。

| 封閉項目 | 實作及測試證據 | 審查結果 |
|---|---|---|
| 1. 首行 future import | `config.py:2784-2790`、`test_engine_pysyntax.py:42-50` | 已實測通過 |
| 2. Python 3.9 AST 語法 | `config.py:2793-2804`、`test_engine_pysyntax.py:52-61` | 已實測通過 |
| 3. 括號式 `with` | `config.py:1177-1218`、`test_engine_pysyntax.py:88-96` | 已實測通過 |
| 4. 指定形式的執行期型別聯集 | `config.py:1657-1667,2135-2229,2638-2653`、`test_engine_pysyntax.py:63-357` | 既有測試及本輪抽測通過 |
| 5. 禁用關鍵字與單層字典展開 | `config.py:1645-1656,2579-2587,2654-2706` | B3 仍漏判 |

交接紀錄 `R/handoff-p1.md:28-31` 與函式說明 `src/mcts_engine/config.py:2762-2782` 已對齊修訂後的分工。

任意動態求值、跨模組執行期狀態及多層間接推論，依規劃交由 Python 3.9 實跑與 M10 驗證。本輪未將這些清單外的能力列為 M1 阻塞條件。

## 四、BDD 驗收審查 13 項清單

依 `bdd-acceptance/SKILL.md` 第 9 節的既有七項與新增六項逐項核對。

| 項次 | 審查項目 | 結果與證據 |
|---|---|---|
| 1 | 案例對應實際使用情境 | 通過。`docs/acceptance/mcts-engine-p2.md:27-42` 對應設定載入、邊界拒絕、夾具、套件與語法相容性。 |
| 2 | 關鍵斷言確實驗證預期行為 | 既有斷言有效，但 S01_5 尚缺 B3。`tests/test_engine_config.py:126-152,187-198,309-351,359-364`、`tests/test_engine_pysyntax.py:41-61,355-357,501-506`。 |
| 3 | 紅燈原因符合尚未實作的目標行為 | 通過。`R/red-p1.md:28-32` 與紅燈版本 `config.py:152,160`、`schema_check.py:27-73`、`pyproject.toml:9` 一致。 |
| 4 | 規格與核准版本一致 | 通過。`R/acceptance-approval-v1.md:3-9`、`R/partial-run-p1-r5.md:15-18` 與實測規格 Git 物件雜湊一致。 |
| 5 | 資料來源宣告與程式一致 | 通過。`.scratch/ac-runs/fcbda0ce/data-sources.jsonl:1-5` 均為 `fake`，與記憶體設定、倉庫夾具、TOML 及原始碼掃描相符。 |
| 6 | 測試清單完整 | M1 通過。`docs/acceptance/mcts-engine-p2.tests.md:5-9` 的五個識別均有對應測試。其餘 63 個缺檔案例與核准延後集合完全相同。 |
| 7 | 紅燈後測試是否削弱 | 通過。`git diff --numstat 8f8c20f HEAD -- tests` 得到 `87/0`、`445/0`，並已檢查新增區段。 |
| 8 | 全部核准版本逐版核對 | 通過。紀錄目錄僅有 v1，`ac_trace.py --verify-chain` exit `0`。 |
| 9 | 非情境區段是否引入新判定規則 | 通過。`git diff --stat dc69c36 60599bf` 只涉及規劃書，`git diff 8f8c20f HEAD -- docs/acceptance` 為空。封閉邊界依本次使用者明確指示採用。 |
| 10 | 4.6／4.7 完整驗收指令 | 規劃符合。`docs/plans/mcts-engine-p2.md:478-486` 要求完整 `--run`、逐版核對及最終撤銷例外。實際整合指令尚待執行。 |
| 11 | 跨階段測試修改是否削弱 | 目前無跨階段 squash 追溯情境。紅燈至受審版本的逐次測試差異均無刪除，詳見下節。 |
| 12 | 修改後仍標為既有的案例 | 不適用。`R/acceptance-approval-v1.md:8-9,85-89` 記錄全部 68 個案例為新增，M1 五案均有紅燈。 |
| 13 | 核准檔追蹤、歷史及延後驗證案例 | 通過。核准檔已追蹤且與 HEAD 相同，歷史僅 `98d0c66`。63 個延後案例的缺檔集合完全吻合，未發現已有測試卻未執行的延後案例。 |

### 全案 ID 對照結果

`ac_trace.py --coverage-only` 實測 exit `1`。

已使用程式逐項比較診斷中的缺檔 ID 與核准紀錄的延後驗證 ID，輸出為：

```text
63 63 set() []
```

兩集合各 63 筆，對稱差集為空，沒有其他案例診斷。

依 `R/acceptance-approval-v1.md:8,15-77` 與 `docs/plans/mcts-engine-p2.md:478-479`，這些均為核准的後續階段案例。本項不另列 M1 阻塞，亦未將全案 ID 對照宣稱為通過。

## 五、紅燈與測試零削弱核對

### 紅燈證據

`R/red-p1.md:9-32` 記錄 Python 3.9.6、測試指令 exit `1`、事後回放與五案失敗原因。

實際讀取紅燈版本後確認：

- S01_1、S01_2、S01_3、S01_5 對應尚未實作的 `NotImplementedError`。
- S01_4 實際比較 `>=3.8` 與預期 `>=3.9`。
- 紅燈 commit 的 `Phase` 為 `mcts-engine-p2-p1`。
- `git merge-base --is-ancestor 8f8c20f HEAD` exit `0`。

### 綠燈證據

`R/partial-run-p1-r5.md:7-26,102-127` 記錄五案均通過、測試指令 exit `0`、規格 v1、紅燈祖先關係及測試差異。

本輪直接解析 `.scratch/ac-runs/fcbda0ce/junit.xml`，得到：

```text
5 testcases
0 failure / error / skipped
```

`R/handoff-p1.md:45` 記錄部分驗收工具 exit `3`，符合 `--run --cases` 的成功語意。該工具結束碼為交接證據，本輪未重新產生報告。

### 紅燈後逐次新增量

`git log --numstat` 與 `git diff -U0 8f8c20f HEAD -- tests` 實測結果如下。

| Commit | 設定測試新增／刪除 | 語法測試新增／刪除 |
|---|---:|---:|
| `3493f12` | 87／0 | 100／0 |
| `c6d700f` | 0／0 | 135／0 |
| `bdedeb2` | 0／0 | 112／0 |
| `82c7fa2` | 0／0 | 98／0 |
| 合計 | **87／0** | **445／0** |

設定測試的新增內容包含兩行 import 及 85 行回歸測試，語法測試增加 445 行正反例與斷言。

既有五支測試、`AC-ASSERT`、資料來源登記及原始斷言均保留。未發現以 skip、刪除斷言、替換測試實作或過度 mock 取得綠燈的情形。

## 六、其他 M1 完成條件

| 完成條件 | 驗證結果 |
|---|---|
| 修改範圍 | `git diff --name-status` 僅新增規劃書 `docs/plans/mcts-engine-p2.md:246` 允許的八個檔案。 |
| 零執行期外部相依及 src 佈局 | `pyproject.toml:5-13` 與 `tests/test_engine_config.py:353-364` 符合。 |
| 套件版本及例外類別 | `src/mcts_engine/__init__.py:1-3`、`src/mcts_engine/errors.py:4-29` 符合。 |
| 共用模型及停止原因 | `src/mcts_engine/models.py:6-138` 定義停止原因與八個 frozen dataclass。 |
| 設定載入與超限拒絕 | `src/mcts_engine/config.py:285-398,419-460`，雙版本獨立邊界探測通過。 |
| Schema 驗證器 | `src/mcts_engine/schema_check.py:83-86,443-470,976-1051`，45 筆正反例對照測試雙版本通過。 |
| Python 3.9 靜態防護 | 既有測試通過，B3 獨立驗證失敗。 |
| 規劃同步 | `6bdfa6d` 的父提交為 `bdedeb2` 與 `60599bf`，基準祖先檢查 exit `0`。 |
| 分支及交接一致性 | 本機 HEAD 與 `origin/feat/mcts-engine-p2-p1` 追蹤參照相同，對應 `R/handoff-p1.md:13-22`。 |

## 七、本輪實際執行的驗證

所有 Python 探測均停用 bytecode 寫入。

| 驗證項目 | Python 3.9.6 | Python 3.15.2 |
|---|---|---|
| S01_1、S01_3、S01_4、S01_5 四支唯讀 unittest | 4/4，exit `0` | 4/4，exit `0` |
| `scripts/verify_arch.py --all` | `PASS`，exit `0` | `PASS`，exit `0` |
| ECE、單輪及全程預算七組記憶體邊界探測 | exit `0` | exit `0` |
| R4 A–E、S6 原始樣本探測 | exit `0` | exit `0` |
| B3 獨立回歸斷言 | **exit `1`** | **exit `1`** |

記憶體邊界探測確認 `ece_max` 的 `-0.001`、`0.051` 被拒絕，`0.05` 通過。`per_round_ms` 的 `2000` 通過、`2001` 被拒絕。`full_run_max_seconds` 的 `60` 通過、`60.1` 被拒絕。

其他檢查結果如下。

| 指令 | 結果 |
|---|---|
| `git diff --check 60599bf 82c7fa2` | exit `0` |
| 基準及紅燈 commit 祖先檢查 | exit `0` |
| `git status --porcelain` | 空白 |
| 紀錄 worktree 的 `git ls-files --error-unmatch`、`git diff --quiet HEAD` | exit `0` |
| `ac_trace.py --verify-chain` | exit `0` |
| `ac_trace.py --coverage-only` | exit `1`，63 筆均為核准延後案例 |
| 紅燈及部分驗收 JUnit、資料來源解析 | exit `0` |

## 八、未驗證項目與原因

1. **完整 S01_2 unittest**  
   `tests/test_engine_config.py:223,253,271` 會建立暫存目錄並寫入 JSON 檔。依本輪嚴格唯讀限制未執行。已另做記憶體邊界探測，並核對既有 JUnit 和部分驗收報告，未獨立重跑檔案精度案例。

2. **完整 `unittest discover -s tests -v`**  
   包含上述檔案寫入測試，未執行。`R/handoff-p1.md:46-47` 亦將雙版本全套探索列為待整合執行項目。

3. **重新執行 `ac_trace.py --red`、`--run --cases` 及完整 `--run`**  
   會產生執行目錄、JUnit、資料來源檔案或報告，因此未執行。本輪直接核對既有證據及唯讀逐版檢查。

4. **整合後的 4.6／4.7 驗證及 M10 雙版本腳本**  
   尚未進入該階段。本輪只核對 `docs/plans/mcts-engine-p2.md:101,478-486` 所列分工及驗證要求。

5. **遠端即時狀態**  
   未執行會更新 Git 參照的 `git fetch`。分支一致性僅確認本機現有遠端追蹤參照。

## 九、試跑觀察

- R5 對靜態封閉範圍的明文化已有實際作用，能區分需要修正的靜態漏判與後續執行期驗證責任。依據為 `docs/plans/mcts-engine-p2.md:99-101,245`。
- R5 五案部分驗收與原始 JUnit 結果一致，但仍未涵蓋 B3。建議修正時保留現有紅燈與測試歷史，純新增函式作用域隔離的回歸案例。
- 本輪阻塞原因限於 B3。R4 原始反例、S6、測試零削弱、分支同步與核准鏈均已有獨立查證證據。

審查結論：需修正