# mcts-engine-p2-p4 第 1 輪獨立審查紀錄

基準 SHA：80f0a2be748e74d35a53c617a12bc83acebc3b4f
受審 SHA：98bad3e49373a64fd705b0b4ca1ef37c5ec89acd

**本輪需修正。** 雙版本測試及架構檢查均通過，但實測發現 `Noul` 可繞過單題隔離要求，另有紅燈採證指令與規劃書不一致。

以下紀錄檔路徑均相對於 `../mcts-dual-system-records/mcts-engine-p2/`。

## 一、問題清單

### [阻塞] B1．Noul 允許關閉單題隔離

**判定依據：第一層，規格未達。**

`docs/plans/mcts-engine-p2.md:144-148` 的 C5 明定 `Noul` 兩命題單題隔離。

實作允許呼叫端傳入 `one_question_per_request=False`，並原樣傳遞給底層 client。

- `src/mcts_engine/adapter.py:157-171` 接受並儲存設定。
- `src/mcts_engine/adapter.py:249-252` 傳遞設定。
- `src/mcts_engine/adapter.py:492-509` 將兩個命題交給共用呼叫方法。
- `../kev-harness/src/kevh/clients/kev_client.py:400-405` 在設定為 `False` 時將兩題合併。

使用實際 `KevClient` 搭配記憶體內的 transport，記錄送出的 `questions`，實測命令 exit `0`。

```text
True  continue [['viability'], ['goal_completion']]
False continue [['viability', 'goal_completion']]
```

第二種設定確實讓兩個命題進入同一筆請求，且正常回傳結果。

`tests/test_system1_adapter.py:160-168,185-192` 僅驗證設定為 `True` 的情況。

**修正要求**：確保 `Noul` 始終維持單題隔離，並補上傳入 `False` 時的回歸測試。真正平行送出 HTTP 請求仍屬 M5，本項不要求提前實作。

### [阻塞] B2．紅燈採證未使用規劃書指定的測試範圍

**判定依據：第一層，階段完成條件未達。**

`docs/plans/mcts-engine-p2.md:458-462` 明列 Builder 紅燈採證的完整參數，指定 `--pattern "test_*.py"`。

實際證據如下。

| 來源 | 測試範圍 |
|---|---|
| `docs/plans/mcts-engine-p2.md:461` | `test_*.py` |
| `red-p4.md:9` | `test_system1_adapter.py` |
| `partial-run-p4-r1.md:11` | `test_system1_adapter.py` |

六個指定案例確實都有紅燈紀錄，沒有證據顯示造假。但現有紅燈採證範圍與規劃書明定指令不同。

另 `docs/plans/mcts-engine-p2.md:307` 要求完整 `unittest discover`，交接紀錄 `handoff-p4.md:28-32` 僅列出兩個測試檔及架構檢查，尚無完整測試結果可供本輪核對。

**修正要求**：依原規劃補齊採證與完整測試結果。若整合者已正式核准縮小紅燈執行範圍，請附上可追溯的核准依據。

### [建議] S1．補強平手排序測試的辨識能力

`tests/test_system1_adapter.py:129-141` 的全平手及部分平手資料，原始候選順序、字典插入順序與字串排序一致。

因此，若未來誤改為依字串排序，現有測試仍可能通過。

目前實作 `src/mcts_engine/adapter.py:408-414` 正確使用原始索引。另以候選順序 `["z", "a"]`、機率字典順序 `{"a": 0.5, "z": 0.5}` 實測，結果為 `('z',)`，exit `0`。

建議將此反例加入 S04_1。

### [建議] S2．延遲欄位的超大整數會逸出 OverflowError

`src/mcts_engine/adapter.py:303-315,639-645` 在處理延遲欄位時有直接轉換 `float` 的路徑。

透過 `FakeFastEvaluator.queue_raw_response` 注入合法分數及超大整數延遲，實測命令 exit `0`，捕捉結果如下。

```text
wall_latency_ms = 10**400 → OverflowError
latency_ms      = 10**400 → OverflowError
latency_ms      = -1      → ContractViolation
```

建議沿用 `src/mcts_engine/adapter.py:60-71` 的有限數值轉換與例外處理，統一錯誤介面。此情境屬極端輸入，且會明確報錯，未符合第二層重大三條件。

### [建議] S3．區分紅燈失敗位置與實際驗證的行為

紅燈原始 JUnit 顯示，六案中有四案在假評估器準備資料時就失敗，尚未執行對應 Adapter 行為。

證據位於 `.scratch/ac-runs/518ff528/junit.xml:14,29,44,59,74,89`。

這符合規劃書允許先建立未實作空殼的方式，但對個別原語的行為證明較弱。建議交接紀錄明列失敗位置，避免將六筆 `NotImplementedError` 解讀為六項業務斷言均曾直接失敗。

## 二、變更範圍與交接核對

| 檢查項目 | 結果與證據 |
|---|---|
| 受審版本 | `git rev-parse HEAD` 與本機遠端追蹤分支 `origin/feat/mcts-engine-p2-p4` 一致，exit `0` |
| 基準版本 | `git rev-parse origin/feat/mcts-engine-p2` 與指定基準一致，exit `0` |
| 修改範圍 | `git diff --name-status 80f0a2be 98bad3e4` 僅新增規劃書第 304 行允許的三個檔案 |
| 變更規模 | `git diff --stat 80f0a2be 98bad3e4` 顯示 3 files changed、1,293 insertions |
| 格式檢查 | `git diff --check 80f0a2be 98bad3e4` exit `0` |
| 工作目錄 | `git diff --quiet HEAD` exit `0`，追蹤檔案與 HEAD 一致 |
| Commit trailer | `git log -3` 顯示三筆提交均附 `Refs: mcts-engine-p2-plan-v1` 與 `Phase: mcts-engine-p2-p4` |
| 紅燈後測試變更 | `git diff --exit-code 5e68d82 98bad3e4 -- tests` exit `0` |

交接紀錄 `handoff-p4.md:12-17` 的分支、提交及檔案清單與實測一致。測試及採證範圍差異已列 B2。

## 三、BDD Acceptance 完整審查

### v4 §6.2 既有七項

| 項目 | 判定與證據 |
|---|---|
| 1. 實際使用情境 | 符合。`docs/acceptance/mcts-engine-p2.md:78-94` 涵蓋候選排序、早停判斷、分數及異常契約。 |
| 2. 關鍵斷言 | 六案均有實質斷言，詳見下表。平手排序辨識能力仍可補強，見 S1。 |
| 3. 紅燈失敗原因 | 確認六案均為未實作空殼拋出的 `NotImplementedError`，無匯入或語法失敗。`red-p4.md:28-33`、原始 JUnit 第 14、29、44、59、74、89 行。採證範圍問題見 B2。 |
| 4. 規格與核准版本 | 一致。`acceptance-approval-v1.md:3-9`、`red-p4.md:13-16`、`partial-run-p4-r1.md:15-18` 的規格雜湊相同。`git diff --exit-code dc69c36 HEAD -- docs/acceptance/mcts-engine-p2.md` exit `0`。 |
| 5. 資料來源 | 一致。`tests/test_system1_adapter.py:38-47` 宣告 fake，與 `.scratch/ac-runs/4dcb61cb/data-sources.jsonl:1-6` 及實際假評估器使用相符。 |
| 6. 測試清單 | S04 六案均登記且名稱一致。`docs/acceptance/mcts-engine-p2.tests.md:20-25`。全專案對照仍有其他階段缺檔，詳見驗證結果。 |
| 7. 紅燈後修改 | 未削弱。`git diff --exit-code 5e68d82 HEAD -- tests` exit `0`。 |

#### 六案關鍵斷言核對

| 案例 | 測試證據 | 審查結果 |
|---|---|---|
| S04_1 | `tests/test_system1_adapter.py:115-141` | 驗證兩種 M/K 關係、全平手、部分平手及首選。 |
| S04_2 | `tests/test_system1_adapter.py:151-197` | 直接讀取 Schema 常數，核對命題、衝突優先序及門檻相等情境。 |
| S04_3 | `tests/test_system1_adapter.py:205-242` | 驗證達標、續行、早停旗標及實際門檻。 |
| S04_4 | `tests/test_system1_adapter.py:255-273` | 驗證 1.0、10.0、5.5 與正規化結果。 |
| S04_5 | `tests/test_system1_adapter.py:284-302` | 驗證越界、非有限數值、布林與非數值均拋出 `ContractViolation`。 |
| S04_6 | `tests/test_system1_adapter.py:313-377` | 驗證非法請求、缺漏回應、模型不符、候選不符及逾時轉譯。 |

紅燈前 `2b1eaf1..5e68d82` 的測試差異亦已核對。S04_5 與 S04_6 移除 `subTest` 包裝，保留原有迴圈及 `assertRaises`，未發現刪除測試資料或放寬預期例外。

### v5 §6.8 新增六項

| 項目 | 判定與證據 |
|---|---|
| 1. 完整核准版本鏈 | 通過。紀錄目錄目前只有 v1，`ac_trace.py --verify-chain .../acceptance-approval-v1.md` exit `0`。 |
| 2. 非情境區段變更 | 本輪無變更。`git diff --stat 80f0a2be 98bad3e4 -- docs` 無輸出，核准規格至 HEAD 的差異檢查 exit `0`。 |
| 3. 4.6／4.7 驗證指令 | `docs/plans/mcts-engine-p2.md:478-486` 要求完整驗收、累積紅燈證據及逐版核對，未見改寫結束碼的包裝。實際整合執行尚待驗證。 |
| 4. 跨階段測試修改 | 前階段 `Reviewed-SHA` 至目前 HEAD 的差異僅新增本階段測試。`git diff --exit-code 2eedd89b HEAD -- tests/test_engine_config.py tests/test_engine_pysyntax.py` exit `0`。 |
| 5. 既有案例行為 | 無本輪修改後仍標為既有的案例。`docs/acceptance/mcts-engine-p2.md:89-94` 六案均標示新增，規格檔未修改。 |
| 6. 核准紀錄來源及延後驗證 | `git ls-files --error-unmatch`、`git diff --quiet HEAD` 均通過。`git log -- acceptance-approval-v1.md` 僅有建立紀錄的 `98d0c66`。六案實際執行結果已逐筆核對，見下段。 |

**延後驗證例外核對**

`acceptance-approval-v1.md:25-30` 將六案列為延後驗證。`partial-run-p4-r1.md:9-10` 因此顯示必驗案例 0 個。

本輪另核對以下證據，確認六案確實執行通過。

- `partial-run-p4-r1.md:44-49,112-123` 六案逐項通過。
- 解析 `.scratch/ac-runs/4dcb61cb/junit.xml` 與 `data-sources.jsonl`，實測為 6 筆測試、6 筆來源、識別碼集合相同、6 筆通過，exit `0`。
- 同樣解析紅燈目錄 `518ff528`，實測為 6 筆測試、6 筆來源、識別碼集合相同、6 筆 error，exit `0`。

## 四、驗證結果

本輪使用 `PYTHONDONTWRITEBYTECODE=1`、`PYTHONPATH=src`，並取消 `AC_RUN_DIR`，避免測試寫入證據檔。

| 實測命令 | Python 3.9.6 | Python 3.15.2 |
|---|---|---|
| `python3 -B -m unittest discover -s tests -p 'test_system1_adapter.py'` | 6/6，exit `0` | 6/6，exit `0` |
| `python3 -B -m unittest tests/test_system1_adapter.py tests/test_engine_pysyntax.py` | 7/7，exit `0` | 7/7，exit `0` |
| `python3 -B scripts/verify_arch.py --all` | PASS，exit `0` | PASS，exit `0` |

其他實測結果：

- `ac_trace.py --verify-chain`：通過，exit `0`。
- `ac_trace.py --coverage-only`：exit `1`，共 57 筆其他階段測試原始檔尚不存在，未發現 S04 缺漏。依 `docs/plans/mcts-engine-p2.md:478-479,492-494`，這些屬尚未合入的分階段案例，且該模式僅做 ID 對照，因此未另列為本階段阻塞。
- 實際 `KevClient` 搭配記憶體 transport 的單題隔離反例：成功重現 B1，exit `0`。
- 反向候選順序及延遲欄位異常探測：成功重現 S1、S2 所述結果，exit `0`。

## 五、未驗證項目與原因

| 項目 | 原因 |
|---|---|
| `python3 -m unittest discover -s tests -v` | 完整套件包含建立暫存目錄及寫檔操作，且部分 helper 會執行 Git 寫入。見 `tests/helpers.py:37-41,145-179`、`tests/test_engine_config.py:223,253,271`。受嚴格唯讀限制未執行。 |
| `ac_trace.py --red`、`--run --cases` | 會建立執行目錄、JUnit、資料來源及報告。本輪僅讀取現有證據，未重新產生。 |
| 4.6／4.7 完整驗收 | 尚未進入整合及主分支合併階段。`handoff-p4.md:33-40`。 |
| 真實 HTTP 平行送出 | 屬 M5 驗收範圍。`docs/acceptance/mcts-engine-p2.md:107-109`。本輪只驗證實際 KevClient 的請求拆分行為。 |
| 遠端即時分支狀態 | 未執行會更新 Git 參照的 `fetch`，僅核對現有遠端追蹤分支。 |
| 獨立里程碑審計 | `handoff-p4.md:33-35` 列為待執行，本紀錄不代替 Auditor 的結論。 |

## 六、試跑觀察

1. `red-p4.md:23` 與 `partial-run-p4-r1.md:25` 均標示「事後回放」。查閱 `../workflow/bdd-acceptance/tools/ac_trace.py:2269`，工具位於受測工作目錄之外即會使用此標記，不能僅憑標記推論曾事後補造紅燈。
2. `partial-run-p4-r1.md:112-123` 因核准例外而顯示紅燈證據免填。本輪透過提交差異及原始 JUnit 獨立核對，避免只依報告總結判定。
3. 全程未修改檔案、未執行 Git 寫入操作。最後 `git diff --quiet HEAD` exit `0`。

本輪兩項阻塞均依第一層判定。修正後須以新受審提交重新核對單題隔離、採證範圍及完整測試結果。

審查結論：需修正