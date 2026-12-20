# mcts-engine-p2-p1 第 1 輪審查紀錄

基準 SHA：dc69c3632fcf39a9009db179641c81f7cbad2378
受審 SHA：29c6cd639f3e572d31a8809fc9cc28c39958d2d7

**本輪需修正。** 兩個 Python 版本的 M1 測試及架構檢查均通過，紅燈證據與測試檔差異也符合要求。但額外查證發現設定檔數值邊界與 Python 3.9 相容性防護存在缺口。

## 一、問題清單

### [阻塞] B1　JSON 數值轉換可能放行超限的 `ece_max`

**依據**

- `docs/plans/mcts-engine-p2.md:109-110,241` 明定超限一律拋出 `ConfigError`。
- `docs/acceptance/mcts-engine-p2.md:39` 要求拒絕超限組態。
- `src/mcts_engine/config.py:178-183,248-255` 先以預設浮點數解析 JSON，再檢查門檻。

使用 `fixtures/engine-config/valid-shadow.json`，僅以 `unittest.mock.patch` 替換讀取的 JSON 文字，保留實際 JSON 解析、Schema 驗證及 `load_config()` 執行流程。Python 3.9.6、3.15.2 實測結果一致。

| JSON 原始數值 | 實際結果 |
|---|---|
| `0.051` | `ConfigError` |
| `0.050000000000000001` | 接受為 `0.05` |
| `-1e-400` | 接受為 `-0.0` |
| `0.05` | 正常接受 |
| `0` | 正常接受 |

重現命令 exit 0，以上為實際輸出。命令正常結束代表成功重現問題。

浮點數在驗證前已遺失精度，導致超限原始數值通過。依草案 4.4 第一層「規格未達」判定阻塞。

**修正要求**：檔案輸入應在數值精度遺失前完成門檻判定，並補上正負方向的邊界回歸測試。既有合法邊界仍須通過。

### [阻塞] B2　Python 3.9 靜態防護漏掉執行期型別聯集

**依據**

- `docs/plans/mcts-engine-p2.md:98-99` 明列禁止執行期 `X | Y`。
- `src/mcts_engine/config.py:375-395` 除 AST 語法解析外，只額外檢查 `dataclass(slots=...)` 與 `zip(strict=...)`。
- `tests/test_engine_pysyntax.py:49-61` 反例僅涵蓋缺少首行宣告及 `match`。

實測以下原始碼：

```python
from __future__ import annotations
Alias = int | str
```

| 檢查 | Python 3.9.6 | Python 3.15.2 |
|---|---|---|
| `check_py39_source_compatibility()` | `[]` | `[]` |
| 實際執行 | `TypeError` | 成功 |

Python 3.9.6 實際錯誤為 `unsupported operand type(s) for |: 'type' and 'type'`。

`ast.parse()` 能解析此運算式，卻無法保證 Python 3.9 執行期支援該型別運算。另實測 `with (a as b, c as d): pass` 在兩版本檢查均回傳 `[]`，也未涵蓋規劃書明列的禁止形式。

依草案 4.4 第一層「完成條件未達」判定阻塞。目前受審原始碼本身已通過雙版本測試，缺陷位於靜態防護能力。

**修正要求**：補上規劃書明列之禁止形式的檢查與反例測試，並避免誤判合法的位元 OR 運算。

### [建議] S1　非法字典鍵會洩漏 `AttributeError`

`src/mcts_engine/schema_check.py:88-89,554-560` 對額外屬性名稱直接呼叫 `replace()`，未先確認鍵為字串。

對合法設定字典加入 `d[42] = 1` 後呼叫 `load_config(d)`，雙版本均實測得到：

```text
AttributeError 'int' object has no attribute 'replace'
```

建議在字典輸入邊界拒絕非字串鍵，統一回報 `ConfigError`。此輸入超出合法 JSON 物件範圍，尚未符合第二層重大三條件。

### [建議] S2　部分共用模型仍可修改內部字典

`src/mcts_engine/models.py:69,85,138` 的 `probabilities`、`applied_thresholds`、`search_tree_snapshot` 使用可變字典。`frozen=True` 只限制欄位重新指定。

M1 要求的 frozen dataclass 已達成，但後續若將這些結果跨執行緒共用，建議明確定義內部集合的可變性與複製責任。

### [建議] S3　交接紀錄仍保留已完成的待辦事項

`../mcts-dual-system-records/mcts-engine-p2/handoff-p1.md:16,32,38-39` 已填入綠燈 commit，仍描述未提交修改及待提交步驟。

實測 `git status --porcelain` 為空，`git rev-parse HEAD origin/feat/mcts-engine-p2-p1` 兩者一致。建議更新交接狀態，並補上部分驗收報告位置與實際結束碼。

## 二、變更範圍與完成條件

| 審查項目 | 結果與證據 |
|---|---|
| 基準及分支 | `git rev-parse` 確認 base tag、整合分支遠端追蹤參照符合基準，HEAD 與階段分支遠端追蹤參照符合受審版本。 |
| 變更範圍 | `git diff --stat` 為 8 個新增檔案、1,966 行，全部符合 `docs/plans/mcts-engine-p2.md:244-245`。 |
| Commit 順序 | `git log` 確認先提交 `8f8c20f` 測試空殼，再提交 `29c6cd6` 實作。兩者均具連續的 `Refs`、`Phase` trailer。 |
| 套件設定 | `pyproject.toml:1-13` 宣告 Python ≥3.9、零執行期相依及 `src` 佈局。 |
| 共用例外與模型 | `src/mcts_engine/errors.py:4-29`、`models.py:6-138` 具備規劃要求的例外、八種資料模型及五種停止原因。 |
| Schema 驗證器 | `src/mcts_engine/schema_check.py:3-18,83-85,443-468,967-1042` 使用標準函式庫及專案例外，支援預設與指定 Schema 目錄。45 筆夾具測試通過。 |
| 設定載入 | `src/mcts_engine/config.py:217-350` 一般設定及現有邊界測試通過，另有 B1。 |
| Python 3.9 防護 | `src/mcts_engine/config.py:362-395` 已實作 AST 與首行防護，另有 B2。 |
| 紅燈後修改範圍 | `git diff --stat 8f8c20f 29c6cd6` 僅有 `pyproject.toml`、`config.py`、`schema_check.py`。 |

## 三、BDD 驗收 13 項核對

以下核准與紅燈紀錄均位於 `../mcts-dual-system-records/mcts-engine-p2/`。

### 既有七項

| # | 結果 | 查證證據 |
|---|---|---|
| 1 | 通過 | `docs/acceptance/mcts-engine-p2.md:27-42` 的五個案例對應設定載入、超限拒絕、契約驗證、套件設定及相容性檢查，符合規劃書 `:230-248`。 |
| 2 | 部分未達 | 五項均有實質斷言，詳見下表。S01_2、S01_5 的防護範圍仍有 B1、B2。 |
| 3 | 通過 | `red-p1.md:9-32,41` 與紅燈 commit 原始碼及既存 JUnit 相符，四項為尚未實作，另一項為 Python 版本宣告不符。 |
| 4 | 通過 | `acceptance-approval-v1.md:3-9` 的版本、規格 commit、雜湊與受審規格一致。`git hash-object` 實測規格雜湊為 `4deab446c5b95bd479db7a4718c5fe026c3ff2f2`。 |
| 5 | 通過 | `.scratch/ac-runs/55bfa113/data-sources.jsonl:1-5` 與 `f46b359c/data-sources.jsonl:1-5` 各五筆，程式比對案例、測試名稱及 `fake` 模式均一致，exit 0。 |
| 6 | 通過本階段 | `docs/acceptance/mcts-engine-p2.tests.md:5-9` 五列均有對應測試。全案尚缺的 63 項與核准例外完全相同。 |
| 7 | 通過 | `git diff --exit-code 8f8c20f 29c6cd6 -- tests` exit 0，紅燈後測試檔零差異。 |

### 新增六項

| # | 結果 | 查證證據 |
|---|---|---|
| 8 | 通過 | 紀錄目錄僅有 v1。`ac_trace.py --verify-chain` 使用全部現存版本，exit 0，輸出「結論：通過」。 |
| 9 | 通過 | `docs/acceptance/mcts-engine-p2.md:1-26` 非情境區段為主題、檢查清單、人工例外及索取清單，未發現額外判定規則。基準至受審版本的 `docs/` 差異為空。 |
| 10 | 規劃符合，執行待驗 | `docs/plans/mcts-engine-p2.md:476-484` 規定完整 `--run`、逐版核對及撤銷例外，未要求以部分驗收或回歸模式代替。4.6、4.7 尚未執行。 |
| 11 | 通過目前範圍 | 紅燈至受審版本、受審版本至目前 HEAD 的 `tests/` 差異檢查均 exit 0。尚未進入後續跨階段合併。 |
| 12 | 通過 | `acceptance-approval-v1.md:79-85` 記錄新增 68、修改 0；本階段五項均標示新增，無變更行為卻沿用既有案例的情形。 |
| 13 | 通過目前範圍 | 紀錄分支為 `workflow-records`。v1 的 `git ls-files --error-unmatch`、`git diff --quiet HEAD` 均 exit 0，`git log --` 僅有 `98d0c66`。63 項例外均尚缺對應測試原始檔，未發現已有測試卻漏驗的例外。 |

### 五項 AC-ASSERT 實質核對

| 案例 | 斷言與資料來源 | 判定 |
|---|---|---|
| `MCTS_S01_1` | `tests/test_engine_config.py:115-150` 檢查實例型別、各區塊設定值、字典還原、實體夾具及凍結欄位。 | 通過 |
| `MCTS_S01_2` | 同檔 `:152-196` 檢查 ECE、延遲、回滾及門檻反例，並接受合法上限。 | 既有斷言有效，缺 B1 反例 |
| `MCTS_S01_3` | 同檔 `:198-264` 實讀 45 筆夾具，同時比對 manifest、參考驗證器、拒絕關鍵字及跨欄位語意。 | 通過 |
| `MCTS_S01_4` | 同檔 `:266-277` 實讀 TOML 並核對 Python 版本、相依及套件目錄。 | 通過 |
| `MCTS_S01_5` | `tests/test_engine_pysyntax.py:32-61` 掃描三個目錄及缺首行、`match` 反例。 | 既有斷言有效，缺 B2 反例 |

五項均未發現假測試或過度 mock。資料來源 helper 使用 `_record_source`，其實際輸出符合 BDD 要求，證據見 `tests/test_engine_config.py:30-37`、`tests/test_engine_pysyntax.py:19-26`。

## 四、紅燈真實性查證

紅燈 commit 為 `8f8c20f211106d0c913783a3cc4476468fafe6e3`。

- `git merge-base --is-ancestor` 確認基準、紅燈、綠燈依序具有祖先關係，exit 0。
- 紅燈版 `src/mcts_engine/config.py:152,160` 與 `schema_check.py:62` 確實拋出 `NotImplementedError("M1 Beat 1 red stub")`。
- 紅燈版 `pyproject.toml:9-10` 確實為 `>=3.8` 與非空相依。
- `red-p1.md:28-32` 的四項 error、一項 failure，與 `.scratch/ac-runs/55bfa113/junit.xml:70-190` 等實際失敗紀錄相符。
- `red-p1.md:19-23` 記載的外部工具雜湊與實測 `git hash-object` 一致，工具 commit 亦一致。

**試跑觀察**：報告標示「事後回放」，但 `../workflow/bdd-acceptance/tools/ac_trace.py:2265-2269` 直接依工具是否位於受測工作目錄之外決定該標記。紅燈 commit 時間為 15:05:08，報告執行時間為 15:06:06 至 15:12:00，綠燈 commit 時間為 15:16:04。現有時間順序、原始碼及 JUnit 相互吻合，沒有證據支持假紅燈判定。

## 五、驗證結果

全程設定 `PYTHONDONTWRITEBYTECODE=1`，未修改檔案或執行 Git 寫入。

| 實測命令／檢查 | 結果 |
|---|---|
| Python 3.9.6 `-m unittest discover -s tests -p "test_engine_*.py"` | 5 支通過，0.201s，exit 0 |
| Python 3.15.2 同上 | 5 支通過，0.168s，exit 0 |
| Python 3.9.6 `scripts/verify_arch.py --all` | `PASS`，exit 0 |
| Python 3.15.2 同上 | `PASS`，exit 0 |
| `git diff --check` 指定審查範圍 | exit 0 |
| `git diff --exit-code` 紅燈至綠燈測試檔 | exit 0 |
| `ac_trace.py --verify-chain` | 通過，exit 0 |
| `ac_trace.py --coverage-only` | 不通過，exit 1，全部 63 項均為核准延後案例 |
| 延後案例與缺檔案例集合比對 | `63 63 set() []`，無額外缺漏 |
| 既存綠燈 JUnit | `.scratch/ac-runs/f46b359c/junit.xml:3-8` 記載 5 支、零失敗、零錯誤、零跳過 |

`--coverage-only` 的非零結果已逐項查證。依 `acceptance-approval-v1.md:15-77` 及規劃書 `:476-477`，這 63 項屬核准的階段性例外，未另列為 M1 阻塞。

## 六、未驗證項目與原因

- **完整 unittest 回歸**：未重跑。`tests/helpers.py:31-41,101-123` 會建立與複製 `.scratch/` 測試目錄，違反本輪嚴格唯讀限制。
- **正式 `ac_trace.py --red`、`--run --cases`、完整 `--run`**：未重跑。這些模式會建立執行目錄、JUnit 及資料來源檔案。已查閱既存證據，但無法獨立確認部分驗收的 exit 3。
- **`pre-audit.sh`、Auditor、4.6、4.7**：未執行。涉及產出審查檔或整合者操作，本輪未取得可核對的完整執行報告。
- **遠端即時狀態**：僅核對本機遠端追蹤參照，未執行 `git fetch`。
- **安裝與建置**：未建立套件或安裝環境，本輪僅驗證套件設定及原始碼執行。

本輪依草案 `git-branch-workflow-draft.md:150-156` 的雙層判定，B1、B2 屬第一層規格或完成條件未達。其餘建議不影響判定。修正後應保留既有五項斷言並新增對應反例，依規劃書 `docs/plans/mcts-engine-p2.md:468-472` 重新送審。

審查結論：需修正