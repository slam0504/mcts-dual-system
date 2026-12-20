# mcts-engine-p2-p1 第 4 輪獨立審查紀錄

基準 SHA：dc69c3632fcf39a9009db179641c81f7cbad2378
受審 SHA：bdedeb2b6b36966558473eed20d1ced725827e3f

**本輪需修正。** R3 的 B2 四個原始反例與 S5 均已解除，但雙版本獨立實測仍發現可靜態判定的 Python 3.9 相容性漏判。紅燈後的測試變更確認只有新增內容，原有斷言未削弱。

本輪依完整基準差異審查，未採用確認輪 3C。

以下以 `R/` 代表 `../mcts-dual-system-records/mcts-engine-p2/`，以 `W/` 代表 `../workflow/git-branch-workflow/`。

## 一、問題清單

### [阻塞] B2　Python 3.9 靜態防護仍漏判型別聯集與禁止的關鍵字參數

**規格依據**

- `docs/plans/mcts-engine-p2.md:98-100` 明列禁止執行期 `X | Y`、`dataclass(slots=True)`、`zip(strict=)`。
- `docs/plans/mcts-engine-p2.md:230-243` 將 Python 3.9 靜態防護列為 M1 交付項目。
- `docs/acceptance/mcts-engine-p2.md:27-33,42` 要求靜態檢查能識別不相容樣本。

以下各組均以相同原始碼分別送入 `check_py39_source_compatibility()`，再由 Python 3.9.6 與 3.15.2 實際執行。

#### 反例 A　字典鍵來自已知字串常數

```python
from __future__ import annotations

key = "strict"
options = {key: True}
list(zip([1], [2], **options))
```

`src/mcts_engine/config.py:1496-1513` 未保留一般字串常數的值，建立字典時只辨識直接出現在鍵位置的 `ast.Constant`。

因此 `config.py:1334-1340,2288-2292` 無法識別實際傳入的 `strict`。

#### 反例 B　透過字典別名更新參數

```python
from __future__ import annotations

opts = {}
alias = opts
alias.update(strict=True)
list(zip([1], [2], **opts))
```

`src/mcts_engine/config.py:1310-1332,2332-2353` 以變數名稱更新字典鍵集合，更新 `alias` 時未同步反映至指向同一個字典的 `opts`。

#### 反例 C　迴圈直接解構型別常值

```python
from __future__ import annotations

for A, B in [(int, str)]:
    Alias = A | B
```

`src/mcts_engine/config.py:2220-2227` 在進入迴圈本體前將目標變數綁定為 `_EMPTY_SYMBOL`，沒有保留已知常值序列中的型別資訊。

`config.py:2264-2276` 因而未識別實際執行的型別聯集。

#### 反例 D　條件運算式的兩個分支均為型別

```python
from __future__ import annotations

Alias = (int if True else str) | (bytes if True else float)
```

`src/mcts_engine/config.py:1496-1620` 的 `_resolve_expr()` 未處理 `ast.IfExp`。即使兩個分支都明確是內建型別，仍回傳空白符號資訊。

#### 反例 E　以常數運算組成關鍵字

```python
from __future__ import annotations

from dataclasses import dataclass

@dataclass(**{"sl" + "ots": True})
class C:
    pass
```

`src/mcts_engine/config.py:1506-1513,2283-2287` 未處理可直接求值的字串串接，因此漏判 `slots`。

#### 雙版本實測結果

| 反例 | 靜態檢查，兩版本 | Python 3.9.6 | Python 3.15.2 |
|---|---|---|---|
| A 字串常數鍵 | `[]` | `TypeError` | 成功 |
| B 字典別名更新 | `[]` | `TypeError` | 成功 |
| C 迴圈型別解構 | `[]` | `TypeError` | 成功 |
| D 條件式型別聯集 | `[]` | `TypeError` | 成功 |
| E 字串串接鍵 | `[]` | `TypeError` | 成功 |

兩版本獨立探測命令均 exit 0，代表探測程序正常完成，並成功擷取上述差異。

Python 3.9.6 實際錯誤包含：

```text
TypeError zip() takes no keyword arguments
TypeError unsupported operand type(s) for |: 'type' and 'type'
TypeError dataclass() got an unexpected keyword argument 'slots'
```

**判定**

上述反例不需要執行任意外部程式、讀取環境變數或推論未知函式的回傳型別，即可確認不相容行為。尤其 A、B 直接涉及 R4 宣稱補齊的字典鍵追蹤能力。

依 `W/git-branch-workflow-draft.md:148-155`，屬第一層「規格或完成條件未達」。

建議補上可重現的回歸反例，並明確界定靜態檢查器承諾支援的語法形式。若要縮小原規格的防護範圍，應依 BDD 規格變更流程處理。

### [建議] S6　字典刪除鍵後仍可能誤判

```python
from __future__ import annotations

opts = {"strict": True}
del opts["strict"]
list(zip([1], [2], **opts))
```

兩版本實際執行均成功，但靜態檢查均回傳：

```text
p.py:4: zip(strict=...) requires Python 3.10+ and is forbidden
```

`src/mcts_engine/config.py:1310-1332,2332-2353` 的字典鍵追蹤採累加方式，未反映上述刪除操作。

目前未發現既有專案程式碼因此失敗，且誤判會直接顯示錯誤，未同時符合第二層重大三條件，列為建議。

## 二、R3 問題解除查證

逐項重新執行原反例，未直接沿用前輪判定。

| R3 項目 | 本輪判定 | 實證 |
|---|---|---|
| B2 型別參數 `a: type, b: type` | 原反例解除 | `config.py:1347-1432,2003-2058`、`tests/test_engine_pysyntax.py:220-234` |
| B2 `namedtuple` 類別聯集 | 原反例解除 | `config.py:754-881,1603-1604`、`tests/test_engine_pysyntax.py:242-248` |
| B2 `zip(**options)` | 原反例解除 | `config.py:1334-1340,1506-1513`、`tests/test_engine_pysyntax.py:265-269` |
| B2 `dataclass(**opts)` | 原反例解除 | `config.py:2283-2287`、`tests/test_engine_pysyntax.py:272-289` |
| S5 `cast(Literal[1 \| 2], 3)` | 解除 | `config.py:1930-1940`、`tests/test_engine_pysyntax.py:373-376` |
| B2 整體防護能力 | 仍有阻塞 | 本輪反例 A–E |

前輪原始依據為 `R/review-p1-r3.md:12-92,94-114`。

### 雙版本正反例對照

| 樣本 | 靜態檢查 | Python 3.9.6 | Python 3.15.2 |
|---|---|---|---|
| 型別參數聯集 | 正確拒絕 | TypeError | 成功 |
| `namedtuple` 聯集 | 正確拒絕 | TypeError | 成功 |
| `zip(**options)` | 正確拒絕 | TypeError | 成功 |
| `dataclass(**opts)` | 正確拒絕 | TypeError | 成功 |
| `zip \| partial` | 正確拒絕 | TypeError | 成功 |
| `cast(Literal[1 \| 2], 3)` | 正確放行 | 成功 | 成功 |
| `cast(Literal[1] \| Literal[2], 1)` | 正確拒絕 | TypeError | 成功 |

雙版本探測命令均 exit 0。

R4 對 R3 指定樣本的修正成立。新增阻塞來自另外實測的反例。

## 三、BDD 4.4 十三項核對

依 `bdd-acceptance/SKILL.md:333-350` 逐項核對。

### 既有七項

| 編號 | 審查項目 | 結果與證據 |
|---|---|---|
| 1 | 案例對應實際使用情境 | 符合。設定、邊界、Schema、套件宣告及相容性均對應 M1。`docs/acceptance/mcts-engine-p2.md:27-42`、`docs/plans/mcts-engine-p2.md:230-248`。 |
| 2 | `AC-ASSERT` 確實驗證預期結果 | S01_1～4 符合。S01_5 現有斷言有效，但防護涵蓋不足，詳 B2。`tests/test_engine_config.py:126-152,187-198,309-351,359-364`、`tests/test_engine_pysyntax.py:41-61,297-299,403-408`。 |
| 3 | 紅燈源自目標行為尚未實作 | 符合。四項為 `NotImplementedError`，一項為 Python 版本門檻不符。`R/red-p1.md:26-32` 及紅燈版本原始碼查證。 |
| 4 | 規格與核准版本一致 | 符合。實測規格雜湊與 `R/acceptance-approval-v1.md:3-9`、`R/red-p1.md:13-16`、`R/partial-run-p1-r4.md:15-18` 一致。 |
| 5 | 資料來源宣告與程式碼一致 | 符合。`.scratch/ac-runs/daf00f93/data-sources.jsonl:1-5` 均為 fake，與 `tests/test_engine_config.py:32-39,117-118,154-155,285-286,353-354` 及 `tests/test_engine_pysyntax.py:19-33` 相符。 |
| 6 | 測試清單完整 | M1 符合。`docs/acceptance/mcts-engine-p2.tests.md:5-9` 五筆均有相符測試。全域對照另有 63 筆核准延後案例，詳試跑觀察。 |
| 7 | 紅燈後測試未削弱 | 符合。`git diff --numstat 8f8c20f HEAD -- tests` 為 `87/0`、`347/0`，另完成 AST 結構比對。 |

### 新增六項

| 編號 | 審查項目 | 結果與證據 |
|---|---|---|
| 8 | 核准紀錄逐版核對 | 通過。紀錄目錄只有 v1，`ac_trace.py --verify-chain .../acceptance-approval-v1.md` exit 0。 |
| 9 | 非情境區段未夾帶判定規則 | 符合。`git diff --quiet dc69c363 bdedeb2b -- docs` exit 0。核准區段見 `R/acceptance-approval-v1.md:8-9`。 |
| 10 | 4.6／4.7 完整驗收指令 | 4.6 規劃符合，明列完整 `--run`、`--verify-chain`，排除 `--cases` 與 `--regression`。`docs/plans/mcts-engine-p2.md:476-484`。4.7 實際指令尚待整合階段核對。 |
| 11 | 跨階段測試修改未削弱 | 本輪符合。尚無 p1 squash 後的跨階段差異。紅燈至本輪差異已核對，`R/partial-run-p1-r4.md:102-109`。 |
| 12 | 修改後仍標為既有的案例 | 不適用。v1 為新增 68、修改 0，階段未修改規格。`R/acceptance-approval-v1.md:8-9`。 |
| 13 | 核准檔確為已追蹤且未被事後竄改的版本，延後案例測試未漏跑 | 符合目前階段。核准檔追蹤及 HEAD 比對均 exit 0，歷史僅 `98d0c66`。實際測試原始碼只出現 S01 五個 ID，63 筆延後案例均尚無對應測試。 |

**核對結果**：第 2 項有實質防護缺口。第 10 項的後續實際執行仍待驗證，其餘未發現 M1 範圍內的違規。

## 四、紅燈與部分驗收證據

### 4.1 紅燈原因

`R/red-p1.md:9-24,28-32` 記錄測試命令 exit 1，執行型態為「事後回放」。

直接執行：

```bash
git grep -nE 'NotImplementedError|requires-python' \
  8f8c20f -- src pyproject.toml
```

exit 0，取得以下證據。

| 案例 | 紅燈原因 | 原始碼依據 |
|---|---|---|
| S01_1 | 設定載入尚未實作 | `8f8c20f:src/mcts_engine/config.py:152` |
| S01_2 | 設定載入尚未實作 | 同上 |
| S01_3 | Schema 驗證尚未實作 | `8f8c20f:src/mcts_engine/schema_check.py:27-73` |
| S01_4 | 宣告 `>=3.8` | `8f8c20f:pyproject.toml:9` |
| S01_5 | 靜態檢查尚未實作 | `8f8c20f:src/mcts_engine/config.py:160` |

另解析 `.scratch/ac-runs/55bfa113/junit.xml`，五個案例均有對應的 error 或 failure，與紅燈報告一致。

`docs/plans/mcts-engine-p2.md:458-460` 明確允許先建立最小簽名空殼。此次未發現利用 `ImportError`、語法錯誤或測試無條件失敗製造紅燈。

### 4.2 R4 部分驗收

`R/partial-run-p1-r4.md:1-26,102-127` 顯示：

- 指定五個案例，5/5 通過，核准例外 0。
- 測試命令 exit 0。
- Python 3.9.6。
- HEAD 與本輪受審版本一致。
- 五項測試均對應紅燈證據及 fake 資料來源。

直接解析 `.scratch/ac-runs/daf00f93/junit.xml`，五項測試均無 failure、error 或 skipped 子節點。

交接紀錄 `R/handoff-p1.md:44` 記載部分驗收工具 exit 3，符合 `bdd-acceptance/SKILL.md:250-255` 的部分驗收結束碼定義。本輪未重新執行會建立報告的 `--run`。

### 4.3 規格與工具識別

實測：

```bash
git hash-object docs/acceptance/mcts-engine-p2.md
```

exit 0。

```text
4deab446c5b95bd479db7a4718c5fe026c3ff2f2
```

規格核准紀錄、紅燈報告與 R4 部分驗收報告三者一致。

兩份報告均記載相同的外部工具內容雜湊，見 `R/red-p1.md:19-23`、`R/partial-run-p1-r4.md:21-25`。

`ac_trace.py:2266-2269` 顯示工具位於受測工作目錄外時會標示「事後回放」。因此未單憑該標記認定證據無效。

## 五、紅燈後測試零削弱專項查證

### 5.1 Git 逐提交核對

```bash
git log --format=%h --numstat 8f8c20f..HEAD -- tests
```

exit 0。

| Commit | 測試檔 | 新增 | 刪除 |
|---|---|---:|---:|
| `3493f12` | `test_engine_config.py` | 87 | 0 |
| `3493f12` | `test_engine_pysyntax.py` | 100 | 0 |
| `c6d700f` | `test_engine_pysyntax.py` | 135 | 0 |
| `bdedeb2` | `test_engine_pysyntax.py` | 112 | 0 |
| **合計** | | **434** | **0** |

`git merge-base --is-ancestor 8f8c20f HEAD` exit 0。

### 5.2 結構與語意核對

另以 Python AST 比較紅燈版本及本輪版本的函式本體陳述式，確認所有原始陳述式均可在本輪找到相同結構。

實測結果：

```text
tests/test_engine_pysyntax.py 16 20 True
tests/test_engine_config.py 96 110 True
```

配合 `git diff -U0 8f8c20f HEAD -- tests`，確認新增部分為：

- `tests/test_engine_config.py:8,11,200-284` 新增測試相依匯入、Schema 反例、數值精度及檔案載入邊界。
- `tests/test_engine_pysyntax.py:63-409` 新增不相容反例及合法程式正例。
- 原始五個測試名稱、資料來源紀錄、`AC-ASSERT` 與原始斷言均保留。
- 未發現新增提前 `return`、跳過測試、縮小既有掃描範圍或改寫原始預期結果。

**判定為純新增回歸測試，既有斷言零削弱。**

## 六、實作範圍與交接核對

### 6.1 允許修改範圍

`git diff --stat dc69c363 bdedeb2b` exit 0，實際變更八個檔案，共新增 4,408 行。

| 檔案 | 新增行數 |
|---|---:|
| `pyproject.toml` | 13 |
| `src/mcts_engine/__init__.py` | 3 |
| `src/mcts_engine/config.py` | 2,394 |
| `src/mcts_engine/errors.py` | 29 |
| `src/mcts_engine/models.py` | 138 |
| `src/mcts_engine/schema_check.py` | 1,051 |
| `tests/test_engine_config.py` | 368 |
| `tests/test_engine_pysyntax.py` | 412 |

與 `docs/plans/mcts-engine-p2.md:244-245` 的允許清單完全一致，未發現越界修改。

R3 至 R4 的 `git diff --stat c6d700f HEAD` 僅涉及 `config.py` 與 `test_engine_pysyntax.py`，與 `R/handoff-p1.md:3-7` 一致。

### 6.2 M1 其他交付項目

| 項目 | 結果與證據 |
|---|---|
| Python 版本、零執行期相依及 src 佈局 | 符合。`pyproject.toml:5-13`，雙版本 S01_4 通過。 |
| 套件入口 | 符合。`src/mcts_engine/__init__.py:1-3`。 |
| 共用例外 | 符合。`src/mcts_engine/errors.py:4-29`。 |
| 八個 frozen 資料模型及停止原因 | 符合 M1 宣告。`src/mcts_engine/models.py:6-138`。 |
| Schema 驗證器獨立性 | `src/mcts_engine/schema_check.py:1-10,443-469,976-1030`，執行期未依賴 `scripts/archcheck`。 |
| 45 筆正反例 | 雙版本 S01_3 通過。`tests/test_engine_config.py:285-351`。 |
| 設定載入與邊界 | 已核對記憶體及精度替代測試。`config.py:285-396,419-492`。 |
| Python 3.9 靜態防護 | 尚有 B2 缺口。 |

### 6.3 Commit 與交接

`git log --format='%h %(trailers:only)' dc69c363..bdedeb2b` exit 0。

五個階段提交均有連續的：

```text
Refs: mcts-engine-p2-plan-v1
Phase: mcts-engine-p2-p1
```

三次修正提交均在 subject 標出對應審查輪次，符合草案第 4.4、5.1 節。

`R/handoff-p1.md:9-78` 涵蓋目前狀態、決定、已驗證與未驗證項目、下一步、環境設定及相關連結。

交接中對 R3 指定反例的修正說明成立，但 `R/handoff-p1.md:1-5,26-30` 對可靜態判定缺口已修齊的描述，仍須依本輪 B2 縮小結論範圍。

模型內部字典的後續使用責任已於 `R/handoff-p1.md:31-33` 說明，本輪維持前輪風險提醒，不另列阻塞。

## 七、本輪獨立驗證結果

### 7.1 雙版本程式檢查

使用 Python 3.9.6 與 Python 3.15.2，設定 `PYTHONDONTWRITEBYTECODE=1`、`PYTHONPATH=src:tests`，並停用測試資料來源檔寫入。

| 檢查 | Python 3.9.6 | Python 3.15.2 |
|---|---|---|
| S01_1 合規設定載入 | 通過 | 通過 |
| S01_3 45 筆 Schema 夾具 | 通過 | 通過 |
| S01_4 套件宣告 | 通過 | 通過 |
| S01_5 現有靜態防護測試 | 通過 | 通過 |
| 上述四項 unittest | exit 0 | exit 0 |
| `scripts/verify_arch.py --root . --all` | PASS，exit 0 | PASS，exit 0 |
| R3 原始反例重測 | 符合預期 | 符合預期 |
| R4 新增獨立反例 | 發現漏判 | 發現漏判 |

實際 unittest 輸出：

```text
Python 3.9.6
Ran 4 tests in 0.874s
OK

Python 3.15.2
Ran 4 tests in 0.515s
OK
```

### 7.2 S01_2 記憶體獨立驗證

雙版本均以實際 `load_config()` 執行下列字典輸入。

| 輸入 | 兩版本結果 |
|---|---|
| `ece_max = 0.051` | `ConfigError` |
| `ece_max = -0.001` | `ConfigError` |
| `per_round_ms = 2001` | `ConfigError` |
| `full_run_max_seconds = 60.1` | `ConfigError` |
| `ece_max = 0.05` | 成功 |
| 三個受限欄位分別注入 `10**400` | 均為 `ConfigError` |

另擷取 `tests/test_engine_config.py:225-267` 的原始 JSON 替換資料，以記憶體提供檔案內容，執行實際 `_read_config_json()` 與 `load_config()`。

兩版本均正確拒絕六個非法精度或數值樣本，接受三個合法邊界並核對回傳值，exit 0。

此項驗證涵蓋解析與設定驗證邏輯，未涵蓋實體暫存檔的建立與讀取。

### 7.3 Git 與 BDD 檢查

| 命令／檢查 | 結果 |
|---|---|
| `git rev-parse HEAD` | 與指定受審版本一致，exit 0 |
| `git rev-parse origin/feat/mcts-engine-p2` | 本機遠端追蹤參照與基準一致，exit 0 |
| `git rev-parse origin/feat/mcts-engine-p2-p1` | 本機遠端追蹤參照與受審版本一致，exit 0 |
| `git diff --check dc69c363 bdedeb2b` | exit 0 |
| `git merge-base --is-ancestor 8f8c20f HEAD` | exit 0 |
| 核准檔 `git ls-files --error-unmatch` | exit 0 |
| 核准檔 `git diff --quiet HEAD` | exit 0 |
| `ac_trace.py --verify-chain` | v1 通過，exit 0 |
| `ac_trace.py --coverage-only` | exit 1，63 項差異均為核准延後案例 |
| `git status --porcelain` | 無輸出 |
| `git diff --quiet HEAD` | exit 0 |

## 八、未驗證項目與原因

1. **完整 S01_2 unittest**  
   `tests/test_engine_config.py:223,253,271` 會建立暫存目錄並寫入 JSON。受嚴格唯讀限制，未直接執行該測試。已完成記憶體替代驗證，並核對既有 JUnit。

2. **完整測試探索**  
   未執行 `python3 -m unittest discover -s tests -v` 及完整 `test_engine_*.py` 探索，因包含上述寫檔測試。交接所載雙版本 5/5 結果見 `R/handoff-p1.md:38-44`。

3. **重新產生紅燈與部分驗收報告**  
   未執行 `ac_trace.py --red` 或 `ac_trace.py --run --cases ...`。這些命令會建立執行目錄及測試證據檔，見 `bdd-acceptance/SKILL.md:238`。

4. **歷史紅燈版本重新執行**  
   未 checkout 歷史版本或新增 worktree。已直接讀取歷史 Git 物件、既有報告及 JUnit。

5. **4.6／4.7 完整整合驗收**  
   尚未進入該階段。未執行完整 `ac_trace.py --run`、最終雙版本整合驗證、合併後回歸及實際 4.7 指令核對。依據 `docs/plans/mcts-engine-p2.md:476-484`。

6. **遠端即時狀態**  
   未執行 `git fetch`，避免 Git 寫入。已核對本機現有遠端追蹤參照，無法據此保證遠端此刻未再變動。

7. **其他獨立稽核與使用者驗收**  
   本輪未取得 `audit-m1-r4.md` 與 `pre-audit.sh` 的完整執行證據，未代為判定其結果。使用者驗收亦尚未由本輪確認。

## 九、試跑觀察

### 1. 全域 ID 對照會將核准延後案例列為失敗

`ac_trace.py --coverage-only` 實測 exit 1。

另以程式擷取全部差異，與 `R/acceptance-approval-v1.md` 的延後驗證 ID 逐一做集合比較，結果為：

```text
工具結束碼       1
找不到原始檔    63
核准延後案例    63
集合對稱差      set()
全部發現數      63
```

因此全域 ID 對照確實未通過，但沒有額外的 M1 缺漏。依 `docs/plans/mcts-engine-p2.md:476-477` 的分階段例外設計，此結果不另列 p1 阻塞，也不能取代正式完整驗收。

### 2. 記憶體替代驗證曾因探測程序額外假設而失敗

第一次探測要求每個 JSON 替換都必須改變原始文字，兩版本均 exit 1。

重新讀取 `tests/test_engine_config.py:261-265`，確認合法案例 `json_full_run_60` 本來就使用相同的新舊文字，以驗證既有上限值。修正探測程序的額外假設後，兩版本均 exit 0。

此項未判為受審程式缺陷。

### 3. 靜態防護的完成條件需要明確界定

R4 已投入大量實作處理符號追蹤，`src/mcts_engine/config.py:556-2394` 涵蓋標準函式庫內省、作用域、型別工廠、字典鍵與區域函式分析。

本輪實證顯示，仍須區分已驗證的語法形式與尚未涵蓋的 Python 行為。建議後續以明確反例及合法對照樣本界定驗收範圍，避免交接結論超出實測證據。

---

本輪確認 R3 指定反例與 S5 已解除，紅燈後測試未削弱，變更範圍符合 M1。B2 仍存在可重現的第一層硬阻塞，目前不符合進入 4.5 squash 的條件。

審查結論：需修正