# mcts-engine-p2-p1 第 3 輪獨立審查紀錄

基準 SHA：dc69c3632fcf39a9009db179641c81f7cbad2378  
受審 SHA：c6d700f936e645a19a85d4418f5836e02149072f

**本輪需修正。** R2 的 B2 原始反例與 S4 已修正，S2 的責任歸屬已澄清。獨立實測仍發現 Python 3.9 靜態防護漏判，符合第一層硬阻塞。紅燈後測試檔確認只有新增內容，未削弱既有斷言。

以下以 `R/` 代表 `../mcts-dual-system-records/mcts-engine-p2/`，以 `W/` 代表 `../workflow/git-branch-workflow/`。

## 一、問題清單

### [阻塞] B2　Python 3.9 靜態防護仍漏判執行期型別聯集及不相容關鍵字參數

**規格依據**

- `docs/plans/mcts-engine-p2.md:98-99` 明列禁止執行期 `X | Y`、`dataclass(slots=True)`、`zip(strict=)`。
- `docs/acceptance/mcts-engine-p2.md:27-33,42` 要求靜態防護能拒絕 Python 3.10+ 不相容樣本。

**反例 A：明確標註為型別的函式參數**

```python
from __future__ import annotations

def union(a: type, b: type):
    return a | b

Alias = union(int, str)
```

`src/mcts_engine/config.py:1368-1379` 將函式參數全部設為 `_EMPTY_SYMBOL`，未保留參數的型別資訊。`config.py:1578-1592` 因而無法識別上述型別聯集。

**反例 B：標準函式庫產生的類別**

```python
from __future__ import annotations

from collections import namedtuple

A = namedtuple("A", "x")
B = namedtuple("B", "y")
Alias = A | B
```

`src/mcts_engine/config.py:703-754,1246-1248` 的型別工廠辨識未涵蓋 `collections.namedtuple`，導致兩個實際類別均未被識別。

**反例 C：透過字典傳入禁止的關鍵字參數**

```python
from __future__ import annotations

options = {"strict": True}
x = list(zip([1], [2], **options))
```

```python
from __future__ import annotations

from dataclasses import dataclass

opts = {"slots": True}

@dataclass(**opts)
class C:
    pass
```

`src/mcts_engine/config.py:1034-1042,1594-1618` 僅辨識直接關鍵字及直接展開的字典常值，未追蹤先賦值再展開的字典。

**雙版本獨立實測**

| 樣本 | 靜態檢查，兩版本 | Python 3.9.6 實際執行 | Python 3.15.2 實際執行 |
|---|---|---|---|
| 型別參數聯集 | `[]` | `TypeError` | 成功 |
| `namedtuple` 類別聯集 | `[]` | `TypeError` | 成功 |
| `zip(**options)` | `[]` | `TypeError` | 成功 |
| `dataclass(**opts)` | `[]` | `TypeError` | 成功 |

Python 3.9.6 實際錯誤訊息分別為：

```text
TypeError unsupported operand type(s) for |: 'type' and 'type'
TypeError zip() takes no keyword arguments
TypeError dataclass() got an unexpected keyword argument 'slots'
```

雙版本獨立探測命令均 exit 0，代表成功捕捉並比較靜態檢查與實際執行結果。

**判定**

上述反例皆可直接重現，且屬規劃書明列禁止的形式。依 `W/git-branch-workflow-draft.md:148-155` 第一層「規格或完成條件未達」判定阻塞。

建議至少補上上述可靜態判定的反例，保留現有合法位元運算與集合聯集正例。修正範圍無須擴大成完整的 Python 型別推論器。

### [建議] S5　型別參數內的合法位元運算仍可能被誤判

獨立實測以下程式：

```python
from __future__ import annotations

from typing import Literal, cast

x = cast(Literal[1 | 2], 3)
```

Python 3.9.6 與 3.15.2 均能實際執行，但靜態檢查均回傳：

```text
<string>:3: runtime type union 'X | Y' requires Python 3.10+
```

`src/mcts_engine/config.py:1295-1300,1581-1587,1629-1639` 將 `cast` 第一個參數的整棵運算式視為型別聯集檢查範圍，連 `Literal` 內的整數位元運算也受到影響。

目前未發現既有專案程式碼因此遭拒，且誤判會直接回報錯誤，未符合第二層重大三條件，列為建議。

## 二、前輪問題解除與交接澄清

| 項目 | 本輪判定 | 查證證據 |
|---|---|---|
| R1 B1 設定精度 | 維持解除 | `config.py:284-348,351-395`；雙版本記憶體替代測試均 exit 0。 |
| R2 B2 原始 `datetime` 反例 | 已解除 | `config.py:669-754,1169-1181`；兩個原始反例在雙版本均正確回報違規。 |
| R2 B2 整體防護能力 | 仍有阻塞 | 本輪 B2 四個獨立反例均漏判。 |
| R2 S2 模型內部字典 | 交接澄清成立，維持風險提醒 | `R/handoff-p1.md:30-32`、`models.py:69,85,138`。 |
| R2 S4 `IntFlag` 誤判 | 已解除 | `tests/test_engine_pysyntax.py:258-268` 附近新增正例，雙版本獨立實測均回傳 `[]` 且執行成功。 |

### B2 原始反例重新查證

依 `R/review-p1-r2.md:12-55` 重新執行兩種寫法：

```python
import datetime
Alias = datetime.date | datetime.time
```

```python
from datetime import date, time
Alias = date | time
```

兩個樣本均加上規定的首行 future import。

雙版本靜態檢查均正確回傳 `runtime type union 'X | Y' requires Python 3.10+`。Python 3.9.6 實際執行失敗，3.15.2 成功。

因此 R2 指出的具體漏判已修正，但 `R/handoff-p1.md:1,25-29` 所稱全面根治仍超出實測證據。

### S2 模型內部字典

對照 `R/review-p1-r2.md:59-77` 與 `R/handoff-p1.md:30-32`，本輪已正確區分 Auditor 與 Reviewer 的問題編號。

雙版本實際建立模型並修改內部字典，結果均為：

```text
probabilities {'x': 1}
applied_thresholds {'x': 1}
search_tree_snapshot {'x': 1}
```

`git diff 29c6cd6 c6d700f --stat` 未包含 `models.py`，符合交接所稱 R2、R3 未修改模型。

`docs/plans/mcts-engine-p2.md:239` 要求 `frozen` dataclass，現有模型已符合。內部字典仍可修改，交接已明確約定後續里程碑採唯讀與跨邊界淺拷貝。該約定尚待 M4–M9 實作驗證，本輪不據此阻塞。

## 三、變更範圍與 M1 完成條件

### 版本與範圍

| 核對項目 | 實測結果 |
|---|---|
| `git rev-parse HEAD` | 與受審版本一致 |
| `git rev-parse origin/feat/mcts-engine-p2 origin/feat/mcts-engine-p2-p1` | 本機遠端追蹤參照與指定兩個版本一致 |
| `git diff --check dc69c36 c6d700f` | exit 0 |
| `git diff --quiet c6d700f --` | exit 0 |
| `git status --porcelain --untracked-files=all` | exit 0，無輸出 |
| `git diff --name-status dc69c36 c6d700f` | 8 個新增檔案，與規劃書允許清單一致 |
| `git diff --stat 3493f12 c6d700f` | 只變更 `config.py`、`test_engine_pysyntax.py` |

允許及禁止範圍依 `docs/plans/mcts-engine-p2.md:244-245` 核對，未發現越界修改。

### 完成條件

| 項目 | 判定與證據 |
|---|---|
| 零執行期相依、Python 門檻與 src 佈局 | 通過。`pyproject.toml:5-13`、`tests/test_engine_config.py:353-364`。 |
| 套件入口 | 通過。`src/mcts_engine/__init__.py:1-3`。 |
| 共用例外 | 通過。`src/mcts_engine/errors.py:4-29`，七個例外類別齊備。 |
| 共用模型與停止原因 | 通過。`src/mcts_engine/models.py:6-138`，八個 frozen dataclass 與五種停止原因。 |
| 設定載入與邊界拒絕 | 現有案例通過。`config.py:284-395,418-501`、`tests/test_engine_config.py:117-283`。 |
| 獨立 Schema 驗證器 | 通過。`schema_check.py:443-468,976-1029`，雙版本 45 筆夾具對照測試通過。 |
| Python 3.9 靜態防護 | 現有測試通過，額外反例未達規格，詳 B2。 |
| 架構邊界 | 雙版本 `scripts/verify_arch.py --root . --all` 均 `PASS`、exit 0。 |

## 四、BDD acceptance 第 4.4 節完整 13 項核對

依 `bdd-acceptance/SKILL.md` 第 9 節核對既有七項與新增六項。

| # | 審查項目 | 判定與證據 |
|---|---|---|
| 1 | 案例對應實際使用情境 | 通過。`docs/acceptance/mcts-engine-p2.md:27-42` 對應 `docs/plans/mcts-engine-p2.md:230-248`。 |
| 2 | 關鍵斷言確實驗證預期行為 | S01_1～4 通過。S01_5 現有斷言有效，但防護涵蓋不足，詳 B2。逐案證據見下表。 |
| 3 | 紅燈原因確為尚未實作 | 通過。`R/red-p1.md:28-32` 與紅燈版本原始碼及 JUnit 結果一致。 |
| 4 | 規格與核准版本一致 | 通過。`R/acceptance-approval-v1.md:3-9`、`R/partial-run-p1-r3.md:15-18`；規格雜湊一致，`git diff --quiet dc69c36 c6d700f -- docs` exit 0。 |
| 5 | 資料來源宣告與程式碼一致 | 通過。`.scratch/ac-runs/14a1dd36/data-sources.jsonl:1-5` 均為 fake，與測試使用的字典、夾具、原始碼和設定檔一致。 |
| 6 | 測試清單完整且相關 | M1 五筆通過。`docs/acceptance/mcts-engine-p2.tests.md:5-9` 對應五支實際測試。全規格 coverage 差異另述。 |
| 7 | 紅燈後測試修改未削弱斷言 | 通過。`git diff 8f8c20f c6d700f --numstat -- tests` 輸出 `87/0`、`235/0`，並已讀取新增區塊。 |
| 8 | 核准歷史完整且逐版核對通過 | 通過。紀錄目錄僅有 v1，`ac_trace.py --verify-chain` exit 0。 |
| 9 | 非情境區段未暗中改變案例判定 | 通過。`docs/acceptance/mcts-engine-p2.md:1-25`、`R/acceptance-approval-v1.md:8-9`，本階段文件無差異。 |
| 10 | 4.6／4.7 驗證指令符合完整驗收要求 | 規劃符合。`docs/plans/mcts-engine-p2.md:475-484` 明列完整 `--run` 與 `--verify-chain`，未見改寫結束碼的包裝。實際整合指令尚未執行。 |
| 11 | 跨階段及各輪測試修改未削弱斷言 | 通過。`git log --numstat 8f8c20f..c6d700f -- tests` 顯示 R2、R3 均零刪除。p1 尚無前序階段 squash。 |
| 12 | 修改後仍標為既有的案例未改變行為 | 不適用。`R/acceptance-approval-v1.md:9` 記載新增 68、修改 0。 |
| 13 | 核准檔追蹤、內容、歷史及延後案例核對 | 通過。紀錄分支為 `workflow-records`，v1 已追蹤、與 HEAD 一致，歷史只有 `98d0c66`。延後案例在 `tests/` 搜尋結果為 0 筆。 |

### 五筆關鍵斷言

| 案例 | 實際驗證內容 |
|---|---|
| `MCTS_S01_1` | `tests/test_engine_config.py:117-152` 核對各設定欄位、字典往返、實際夾具及不可重新賦值。 |
| `MCTS_S01_2` | `tests/test_engine_config.py:154-283` 核對超限拒絕、合法邊界、Schema 專屬反例、非字串鍵與 JSON 精度。 |
| `MCTS_S01_3` | `tests/test_engine_config.py:285-351` 核對 45 筆夾具、預期結果、參考驗證器及指定錯誤關鍵字。 |
| `MCTS_S01_4` | `tests/test_engine_config.py:353-364` 核對 Python 門檻、空相依陣列及 src 佈局。 |
| `MCTS_S01_5` | `tests/test_engine_pysyntax.py:32-61,63-217,219-296` 掃描三個目錄並驗證正反例。新增獨立反例仍漏判。 |

### 全規格 coverage 差異

唯讀執行 `ac_trace.py --coverage-only` 回傳 exit 1。

進一步以程式比對全部診斷與 v1 延後驗證清單，輸出：

```text
63 63 True []
```

表示缺少原始檔的 63 筆案例與核准延後的 63 筆案例集合完全一致，沒有其他診斷。

`R/acceptance-approval-v1.md:11-77` 與 `docs/plans/mcts-engine-p2.md:475-477` 已明定後續階段例外。此次 coverage 結果如實保留，未將其誤列為 M1 必驗案例失敗，也未當成完整驗收通過。

## 五、紅燈、部分驗收與測試零削弱查證

### 紅燈證據

`R/red-p1.md:9-24,28-32` 記載測試指令 exit 1，五筆案例均失敗。

獨立查證結果：

- `git merge-base --is-ancestor 8f8c20f c6d700f` exit 0。
- `git show -s --format=%B 8f8c20f | git interpret-trailers --parse` 取得唯一 `Phase: mcts-engine-p2-p1`。
- 紅燈版本 `config.py:152,160`、`schema_check.py:27-73` 確有 `NotImplementedError`。
- 紅燈版本 `pyproject.toml:9` 確實宣告 `>=3.8`。
- 解析 `.scratch/ac-runs/55bfa113/junit.xml`，S01_1、2、3、5 均為 `NotImplementedError`，S01_4 為 `AssertionError`，與紅燈報告一致。

未發現以匯入失敗、環境錯誤或無關例外製造紅燈。

### R3 部分驗收

`R/partial-run-p1-r3.md:7-25,102-127` 記載：

- 指定五筆，通過五筆，未通過零筆。
- 測試子程序 exit 0。
- HEAD 與本輪受審版本一致。
- 規格與紅燈證據均綁定 v1。

獨立解析 `.scratch/ac-runs/14a1dd36/junit.xml`，五支測試均無 failure、error 或 skipped 子節點。

`R/handoff-p1.md:43` 記載部分驗收外層 exit 3，符合 BDD skill 第 7.2 節。因唯讀限制未重新執行該外層指令。

### 紅燈後測試檔修改

實測 `git diff 8f8c20f c6d700f --numstat -- tests`：

```text
87    0    tests/test_engine_config.py
235   0    tests/test_engine_pysyntax.py
```

進一步逐提交核對：

| 提交 | 設定測試新增／刪除 | 語法測試新增／刪除 |
|---|---:|---:|
| `29c6cd6` | 0／0 | 0／0 |
| `3493f12` | 87／0 | 100／0 |
| `c6d700f` | 0／0 | 135／0 |

`git diff 8f8c20f c6d700f -U0 -- tests` 的全部變更區塊如下：

```text
@@ -7,0 +8 @@
@@ -9,0 +11 @@
@@ -197,0 +200,85 @@
@@ -62,0 +63,235 @@
```

逐段讀取後確認：

- 設定測試新增兩個 import，以及 Schema、非字串鍵、精度和合法邊界回歸斷言。
- 語法測試新增不相容樣本與合法操作正例。
- 原五支測試名稱、`AC-ASSERT`、`_record_source` 與既有斷言均保留。
- 未新增跳過測試、提前返回、吞掉失敗或替換受測實作的程式碼。

**紅燈後測試維持純新增，零削弱成立。**

## 六、本輪實際執行的驗證

所有 Python 檢查均設定 `PYTHONDONTWRITEBYTECODE=1`，且未設定 `AC_RUN_DIR`。

| 檢查 | Python 3.9.6 | Python 3.15.2 |
|---|---|---|
| S01_1、3、4、5 原始 unittest | 4/4 OK，exit 0 | 4/4 OK，exit 0 |
| S01_2 記憶體替代檔案操作 | 1/1 OK，9 筆，exit 0 | 1/1 OK，9 筆，exit 0 |
| `scripts/verify_arch.py --root . --all` | PASS，exit 0 | PASS，exit 0 |
| R2 B2 兩個原始反例 | 正確攔截 | 正確攔截 |
| R2 S4 `IntFlag` | 正確放行 | 正確放行 |
| S2 內部字典修改 | 可修改 | 可修改 |
| 本輪 B2 四個反例 | 全部漏判，實際執行失敗 | 全部漏判，實際執行成功 |
| 本輪 S5 正例 | 誤判 | 誤判 |

另執行以下唯讀檢查：

| 命令 | 結果 |
|---|---|
| `git diff --check dc69c36 c6d700f` | exit 0 |
| `git diff --check 8f8c20f c6d700f -- tests` | exit 0 |
| `git ls-files --error-unmatch -- acceptance-approval-v1.md`，於紀錄目錄 | 成功 |
| `git diff --quiet HEAD -- acceptance-approval-v1.md`，於紀錄目錄 | exit 0 |
| `ac_trace.py --verify-chain` | 通過，exit 0 |
| `ac_trace.py --coverage-only` | exit 1，全部差異為核准延後的 63 筆 |
| `git hash-object ../workflow/bdd-acceptance/tools/ac_trace.py` | `2387219ccdf6e7a71a1372792325d8b18cc9857d`，與兩份驗收報告一致 |

## 七、未驗證項目與原因

1. **未直接執行完整設定測試及全套 unittest discovery。**  
   `tests/test_engine_config.py:223,253,271` 會建立暫存目錄並寫入 JSON。受嚴格唯讀限制，S01_2 以記憶體替代檔案操作執行，保留實際設定解析、Schema 驗證、Decimal 檢查及原始斷言。未驗證真實暫存檔生命週期。

2. **未重新執行 `ac_trace.py --red`、`--run --cases` 或完整 `--run`。**  
   這些模式會建立執行目錄及寫入 JUnit、資料來源等檔案。本輪直接核對既有報告、JUnit、資料來源與 Git 歷史。

3. **未執行 `pre-audit.sh`、4.5 squash、4.6／4.7 整合驗證。**  
   相關操作涉及寫入或屬整合者職責。`R/handoff-p1.md:44-50` 亦列為後續工作。

4. **未重新連線確認遠端分支。**  
   僅核對本機 `origin/*` 追蹤參照，未執行會更新 Git 狀態的 `fetch`。

5. **未執行獨立建置、lint 或 typecheck。**  
   `docs/plans/mcts-engine-p2.md:247` 的 M1 自動化驗收指令未列這些獨立步驟，本輪沒有相應通過證據。

## 八、試跑觀察

- `R/red-p1.md:22-24` 與 `R/partial-run-p1-r3.md:24-26` 均標示「事後回放」。查閱 `../workflow/bdd-acceptance/tools/ac_trace.py:2269`，此標記依工具是否位於受測工作目錄之外決定。
- `git log --format='%h %ci' dc69c36..c6d700f` 顯示紅燈提交於 15:05:08，紅燈報告執行於 15:06:06 至 15:12:00，首輪實作提交於 15:16:04。時間順序及 JUnit 證據相符，無據判定為假紅燈。
- `--coverage-only` 對核准延後且尚無測試原始檔的案例仍回傳 exit 1。本輪已逐筆以集合比對排除其他差異，建議整合者保留此試跑觀察。
- 初次使用系統 Git 時，macOS 工具鏈嘗試建立快取遭唯讀沙箱拒絕。後續直接使用 CommandLineTools 的 Git 完成檢查，最終 `git status --porcelain --untracked-files=all` exit 0、無輸出。

**合併判定：** B2 仍符合第一層硬阻塞，依草案第 4.4 節不得進入 3C 確認輪或 4.5 合併。修正後須以新的階段分支頂端 SHA 重新送審。

審查結論：需修正