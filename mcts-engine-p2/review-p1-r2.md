# mcts-engine-p2-p1 第 2 輪獨立審查紀錄

基準 SHA：dc69c3632fcf39a9009db179641c81f7cbad2378
受審 SHA：3493f12d2b04d4dd62522be8e912b2588c57cf60

**本輪需修正。** R1 的 B1 已解除，B2 原有反例已修正，但獨立測試仍找到 Python 3.9 執行期型別聯集漏判。紅燈後測試檔確認只有新增內容，未削弱既有斷言。

以下紀錄以 `R/` 代表 `../mcts-dual-system-records/mcts-engine-p2/`。

## 一、問題清單

### [阻塞] B2　Python 3.9 靜態防護仍漏判標準函式庫型別聯集

**規格依據**

- `docs/plans/mcts-engine-p2.md:98-99` 明列禁止執行期 `X | Y`。
- `docs/acceptance/mcts-engine-p2.md:27-33,42` 要求靜態防護能拒絕 Python 3.10+ 不相容樣本。

**實作證據**

`src/mcts_engine/config.py:36-45,605-637,664-685,770-780` 透過預先列舉的模組、已知型別與名稱大小寫辨識型別運算元。`datetime` 未列入辨識範圍，其小寫型別名稱也不符合 `_is_pascal_case()`。

獨立實測以下兩個樣本：

```python
from __future__ import annotations
import datetime

Alias = datetime.date | datetime.time
```

```python
from __future__ import annotations
from datetime import date, time

Alias = date | time
```

| 檢查項目 | Python 3.9.6 | Python 3.15.2 |
|---|---|---|
| 第一個樣本靜態檢查 | `[]` | `[]` |
| 第二個樣本靜態檢查 | `[]` | `[]` |
| 兩個樣本實際執行 | `TypeError` | 成功 |

Python 3.9.6 實際錯誤：

```text
TypeError unsupported operand type(s) for |: 'type' and 'type'
```

雙版本重現命令均 exit 0，代表成功完成檢查及捕捉執行結果。

另以 R1 原始反例對照，`Alias = int | str` 與 `with (a as b, c as d): pass` 已在兩版本正確報錯，證明 R2 修正確實有效，但尚未完整涵蓋禁止形式。

**判定**：依草案 `git-branch-workflow-draft.md:148-155` 第一層「規格或完成條件未達」判定阻塞。現有專案原始碼通過雙版本掃描，缺陷位於靜態防護能力。

**修正要求**：補足標準函式庫小寫型別及其匯入形式的辨識，加入上述兩個反例，並保留合法位元 OR、集合聯集及延遲求值註解的正例。

### [建議] S2　共用模型內部字典仍可修改，交接紀錄誤列已解除

R1 的 S2 指向共用模型內部集合可變性，見 `R/review-p1-r1.md:74-79`。

`src/mcts_engine/models.py:69,85,138` 仍使用可變字典，且 `git diff --stat 29c6cd6 HEAD` 顯示 R2 未修改 `models.py`。

雙版本實測：

```python
m = ChoiceResult({"a": 1.0}, ("a",), "a")
m.probabilities["a"] = 0.0
print(m.probabilities)
```

兩版本均輸出 `{'a': 0.0}`，exit 0。

`R/handoff-p1.md:1,6,25` 所述 S2 實際是新增 Shadow Mode 與未知欄位反例，未處理 R1 的共用模型問題。

M1 要求的 frozen dataclass 已達成，見 `docs/plans/mcts-engine-p2.md:239`。目前未取得足以符合第二層重大三條件的證據。建議修正交接狀態，明確記錄內部集合的可變性及複製責任。

### [建議] S4　合法的 IntFlag 位元 OR 被誤判為型別聯集

`src/mcts_engine/config.py:542-543,676-680,770-780` 對屬性名稱採用大小寫判斷，會將下列合法程式碼判為違規：

```python
from __future__ import annotations
from enum import IntFlag

class Mask(IntFlag):
    Read = 1
    Write = 2

x = Mask.Read | Mask.Write
```

雙版本靜態檢查均輸出：

```text
<string>:6: runtime type union 'X | Y' requires Python 3.10+
```

雙版本實際執行均成功，重現命令 exit 0。

現有正例 `tests/test_engine_pysyntax.py:119-161` 未涵蓋此形式。目前未發現專案現有程式碼因此遭拒，歸為建議，宜連同 B2 補上回歸測試。

## 二、R1 問題解除查核

| 項目 | 判定 | 獨立查核證據 |
|---|---|---|
| B1 數值精度 | 已解除 | `config.py:208-224,244-308,332-355` 使用 Decimal 核對原始數值。雙版本實測超限與負向下溢均遭拒絕。 |
| B2 Python 3.9 防護 | 部分解除，仍阻塞 | `config.py:664-685,770-780`。原反例已攔截，新增兩個 `datetime` 反例仍漏判。 |
| S1 非字串字典鍵 | 已解除 | `schema_check.py:528-538`、`tests/test_engine_config.py:209-212`。雙版本加入整數鍵均得到 `ConfigError`。 |
| S2 共用模型可變性 | 未解除，維持建議 | `models.py:69,85,138`。雙版本均能修改內部字典。 |
| S3 交接狀態過期 | 已解除 | `R/handoff-p1.md:13-18,30-42` 已更新 R2 提交狀態、驗收報告與結束碼。實測工作樹乾淨、HEAD 與遠端追蹤參照一致。 |

### B1 邊界實測

使用 `fixtures/engine-config/valid-shadow.json`，僅以記憶體替換檔案讀取內容，保留實際 JSON 解析、Decimal 檢查、Schema 驗證及 `load_config()`。

| JSON 原始值 | Python 3.9.6 | Python 3.15.2 |
|---|---|---|
| `0.050000000000000001` | `ConfigError` | `ConfigError` |
| `-1e-400` | `ConfigError` | `ConfigError` |
| `0.051` | `ConfigError` | `ConfigError` |
| `0.05` | 接受 | 接受 |
| `0` | 接受 | 接受 |

雙版本命令 exit 0。另實測 `decision_applied=True` 與額外未知欄位，均由 Schema 拒絕並回報 `ConfigError`。

## 三、變更範圍與完成條件

| 查核項目 | 結果與證據 |
|---|---|
| 基準及分支 | `git rev-parse` 確認 base tag、整合分支遠端追蹤參照符合基準，HEAD 與階段分支遠端追蹤參照符合受審版本。 |
| 變更範圍 | `git diff --numstat dc69c36 HEAD` 共 8 個新增檔案、2,621 行，符合 `docs/plans/mcts-engine-p2.md:244-245`。 |
| R2 修正範圍 | `git diff --stat 29c6cd6 HEAD` 僅變更 `config.py`、`schema_check.py` 及兩個測試檔。 |
| Commit 歷程 | `git log` 確認依序為 `8f8c20f`、`29c6cd6`、`3493f12`，三者均具 `Refs`、`Phase` trailer，修正 subject 已標示 r1。 |
| 套件設定 | `pyproject.toml:1-13` 符合 Python ≥3.9、零執行期相依及 `src` 佈局。 |
| 套件入口 | `src/mcts_engine/__init__.py:1-3` 僅有 future annotations 與版本宣告。 |
| 共用例外 | `src/mcts_engine/errors.py:4-29` 七種規劃例外均存在。 |
| 共用模型 | `src/mcts_engine/models.py:6-138` 八種 frozen dataclass、五種停止原因均存在，另有 S2 建議。 |
| Schema 驗證器 | `schema_check.py:83-85,443-468,976-1051` 支援預設與指定目錄。45 筆正反例對照測試雙版本通過。 |
| 設定載入 | `config.py:311-355,378-457` 已核對 Schema、數值精度與安全門檻。 |
| Python 3.9 防護 | `config.py:829-854` 與 `tests/test_engine_pysyntax.py:32-161` 的現有掃描通過，額外反例未通過，詳 B2。 |
| 工作樹及格式 | `git status --porcelain` 空白，`git diff --check dc69c36 HEAD` exit 0。 |

## 四、BDD 4.4 完整 13 項查核

依 `bdd-acceptance/SKILL.md` 第 9 節逐項核對。

### 既有七項

| # | 查核項目 | 結果與證據 |
|---|---|---|
| 1 | 案例對應實際使用情境 | 通過。`docs/acceptance/mcts-engine-p2.md:27-42` 對應設定載入、門檻拒絕、45 筆夾具、套件宣告及 Python 相容性。 |
| 2 | 關鍵斷言真正檢查預期結果 | S01_1 至 S01_4 通過。S01_5 現有斷言有效，但反例涵蓋不足，詳 B2。逐案證據見下表。 |
| 3 | 紅燈確因目標行為未實作 | 通過。`R/red-p1.md:12-32,41` 與紅燈版本原始碼、既存 JUnit 相符，四項 `NotImplementedError`、一項版本宣告不符。 |
| 4 | 規格及核准版本一致 | 通過。`R/acceptance-approval-v1.md:3-9`、`R/partial-run-p1-r2.md:15-17` 與 `git rev-parse HEAD:docs/acceptance/mcts-engine-p2.md` 均為 `4deab446c5b95bd479db7a4718c5fe026c3ff2f2`。 |
| 5 | 資料來源宣告符合程式碼 | 通過。紅燈與 R2 的 `data-sources.jsonl:1-5` 均為 fake，逐筆比對 JUnit 名稱成功，exit 0。資料來自記憶體、夾具、設定檔與原始碼樣本。 |
| 6 | 測試清單完整且相關 | 通過。`docs/acceptance/mcts-engine-p2.tests.md:5-9` 對應五支實際測試，逐筆 JUnit 比對各命中一次，exit 0。 |
| 7 | 紅燈後修改未削弱斷言 | 通過。`git diff --numstat 8f8c20f HEAD -- tests` 為 `87/0`、`100/0`，逐段檢查結果見第五節。 |

### 新增六項

| # | 查核項目 | 結果與證據 |
|---|---|---|
| 8 | 核准鏈完整且逐版核對通過 | 通過。紀錄目錄僅有 `acceptance-approval-v1.md`，實際執行 `ac_trace.py --verify-chain` 顯示 v1 通過，exit 0。 |
| 9 | 非情境區段未引入判定規則 | 通過。`docs/acceptance/mcts-engine-p2.md:1-25` 為主題、案例展開清單及空白例外申請。本次 8 個變更檔案未包含規格。 |
| 10 | 4.6／4.7 驗證指令完整 | 規劃範圍符合。`docs/plans/mcts-engine-p2.md:476-484` 要求完整 `--run`、逐版核對及最終撤銷例外。實際整合指令尚未執行，不能據此認定 4.6／4.7 已驗收。 |
| 11 | 跨階段測試修改未削弱斷言 | 目前範圍通過。`git diff --exit-code 8f8c20f 29c6cd6 -- tests` 與 `git diff --exit-code 3493f12 HEAD -- tests` 均 exit 0，R2 純新增。尚無後續階段合併。 |
| 12 | 修改後仍標既有的案例未改變行為 | 不適用。`R/acceptance-approval-v1.md:8-9` 記錄新增 68、修改 0，`docs/acceptance/mcts-engine-p2.md:38-42` 五案均標新增。 |
| 13 | 核准檔可信且延後驗證案例未漏驗 | 通過目前範圍。紀錄 worktree 的 `git ls-files --error-unmatch`、`git diff --quiet HEAD` 均 exit 0，`git log -- acceptance-approval-v1.md` 僅有 `98d0c66`。掃描規格 68 案、測試 5 案、其餘 63 案尚無對應測試，exit 0。 |

### 五案關鍵斷言逐案核對

| 案例 | 實際斷言及判定 |
|---|---|
| `MCTS_S01_1` | `tests/test_engine_config.py:117-152` 核對各設定區塊、完整字典往返、實際夾具與 `FrozenInstanceError`。通過。 |
| `MCTS_S01_2` | `tests/test_engine_config.py:154-284` 核對超限、合法端點、Schema 反例、非字串鍵、Decimal 與 JSON 精度。通過，檔案操作的獨立重跑限制見第七節。 |
| `MCTS_S01_3` | `tests/test_engine_config.py:285-351` 核對 45 筆夾具、manifest 預期、參考驗證器及反例關鍵字。通過。 |
| `MCTS_S01_4` | `tests/test_engine_config.py:353-364` 核對 Python 版本、空相依與套件搜尋位置。通過。 |
| `MCTS_S01_5` | `tests/test_engine_pysyntax.py:32-161` 掃描三個目錄並執行正反例。既有測試通過，額外查證發現 B2。 |

## 五、紅燈證據與測試零削弱查核

### 紅燈真實性

紅燈 commit 為 `8f8c20f211106d0c913783a3cc4476468fafe6e3`。

- `git merge-base --is-ancestor` 確認基準、紅燈、受審版本依序具有祖先關係，exit 0。
- 紅燈版 `src/mcts_engine/config.py:152,160` 和 `schema_check.py:62` 可讀到實際 `NotImplementedError`。
- 紅燈版 `pyproject.toml:9-10` 為 `>=3.8` 與非空相依。
- `R/red-p1.md:9-32` 記錄測試命令 exit 1，五案全部失敗。
- `.scratch/ac-runs/55bfa113/junit.xml` 與 `.scratch/ac-runs/8993f534/junit.xml` 逐筆對照資料來源名稱，五案各命中一次，紅燈失敗類型與 R2 通過狀態均相符，檢查 exit 0。

### 紅燈後測試差異

實測 `git diff --numstat 8f8c20f HEAD -- tests`：

```text
87   0   tests/test_engine_config.py
100  0   tests/test_engine_pysyntax.py
```

`git diff -U0 8f8c20f HEAD -- tests` 僅有四個新增區段：

```text
@@ -7,0 +8 @@
@@ -9,0 +11 @@
@@ -197,0 +200,85 @@
@@ -62,0 +63,100 @@
```

| 新增位置 | 內容 |
|---|---|
| `tests/test_engine_config.py:8,11` | `tempfile`、`Decimal` 匯入。 |
| `tests/test_engine_config.py:200-284` | Schema、非法鍵、精度及合法端點回歸測試。 |
| `tests/test_engine_pysyntax.py:63-162` | 型別聯集、括號式 with、slots、strict 反例及合法運算正例。 |

**確認兩個測試檔合計新增 187 行、刪除 0 行。** 原有五支測試、資料來源宣告、`AC-ASSERT` 與斷言均保留，新增內容未跳過或覆寫先前檢查。

`R/partial-run-p1-r2.md:102-127` 記錄的差異統計及五案結果與實際檔案一致。

## 六、驗證結果

| 實際執行項目 | Python 3.9.6 | Python 3.15.2 |
|---|---|---|
| `unittest` 執行 S01_1、3、4、5 | 4/4，exit 0 | 4/4，exit 0 |
| S01_2 使用記憶體替代暫存檔操作 | 1/1、9 個檔案樣本，exit 0 | 1/1、9 個檔案樣本，exit 0 |
| `scripts/verify_arch.py --root . --all` | `PASS`，exit 0 | `PASS`，exit 0 |
| B1、S1 與 Schema 額外反例 | 符合預期，exit 0 | 符合預期，exit 0 |
| B2 原始反例 | 正確攔截 | 正確攔截 |
| B2 新增 `datetime` 反例 | 漏判，實際執行失敗 | 漏判，實際執行成功 |
| S2 內部字典修改 | 可修改 | 可修改 |
| S4 IntFlag 正例 | 誤判 | 誤判 |

其他實測：

- `ac_trace.py --verify-chain R/acceptance-approval-v1.md`：通過，exit 0。
- `git diff --check dc69c36 HEAD`：exit 0。
- 紅燈與受審版本祖先關係：exit 0。
- 核准紀錄追蹤及內容一致性：exit 0。
- JUnit、資料來源、規格案例 ID 對照：exit 0。
- 審查結束時 `git status --porcelain`：空白，exit 0。

既存部分驗收報告 `R/partial-run-p1-r2.md:1-26,111-127` 記載五案通過、測試命令 exit 0。`R/handoff-p1.md:35` 記載部分驗收工具 exit 3，符合部分驗收成功的結束碼規則。

## 七、未驗證項目與原因

1. **原生完整 M1 測試及全專案探索**  
   未直接執行 `python3 -m unittest discover -s tests -p "test_engine_*.py" -v` 與 `python3 -m unittest discover -s tests -v`。`tests/test_engine_config.py:223,253,271` 會建立暫存目錄及寫入 JSON，受嚴格唯讀限制。已直接執行四支無寫入測試，另一支以記憶體替代檔案操作重跑，無法據此確認實際暫存檔生命週期。

2. **重新產生紅燈及部分驗收報告**  
   未重跑 `ac_trace.py --red`、`ac_trace.py --run --cases ...`，兩者會建立執行目錄、JUnit 與資料來源紀錄。已核對既存原始證據、歷史程式碼及報告。

3. **4.6／4.7 完整整合驗收**  
   尚未進入合併階段，未執行完整 `ac_trace.py --run`、`pre-audit.sh` 或整合驗證。依 `R/handoff-p1.md:36-42` 仍屬後續工作。

4. **遠端即時狀態及套件建置**  
   未執行 `git fetch`、套件安裝或建置，避免 Git 寫入及產生建置檔。已核對本機遠端追蹤參照與套件宣告，未確認遠端伺服器即時狀態及實際安裝結果。

## 八、試跑觀察

- `R/red-p1.md:22-24` 與 `R/partial-run-p1-r2.md:24-26` 均標示「事後回放」。查閱 `../workflow/bdd-acceptance/tools/ac_trace.py:2265-2269`，此標記由工具是否位於受測目錄之外決定。紅燈提交時間 15:05:08、紅燈執行時間 15:06:06 至 15:12:00、首輪實作提交時間 15:16:04，時間順序及 JUnit 證據相符，無據判定為假紅燈。
- 第一次自行比對 JUnit 時，將完整紅燈探索的 179 筆結果與五筆來源宣告直接比較，檢查 exit 1。查明包含其他測試及 subTest 後，改為按登記測試完整名稱逐筆核對，紅燈與 R2 各五筆均唯一命中，exit 0。此為審查比對方式修正。
- macOS 系統 Git 與 Python 啟動時出現 `xcrun_db` 快取寫入遭唯讀環境拒絕的訊息。上述檢查均依實際輸出及結束碼判讀，未申請提升權限。

**合併判定**：B2 仍符合第一層硬阻塞。修正後須以新的階段分支頂端 SHA 重新送審；S2、S4 維持建議，不另構成阻塞。

審查結論：需修正