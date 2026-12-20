# mcts-engine-p2-p4 第 2 輪獨立審查紀錄

基準 SHA：80f0a2be748e74d35a53c617a12bc83acebc3b4f
受審 SHA：0abe31f457a2f29f119e79eb98729a3afba28270

**本輪通過，前輪 B1、B2 均已解除。** 雙版本測試、架構檢查、核准版本鏈及六案紅燈證據均已複核。另有兩項非阻塞建議。

以下紀錄檔路徑相對於 `../mcts-dual-system-records/mcts-engine-p2/`。

## 一、前輪阻塞複核

### B1．Noul 單題隔離 — 已解除

`docs/plans/mcts-engine-p2.md:144-148` 要求兩個命題單題隔離。本輪實作已涵蓋下列路徑。

- `src/mcts_engine/adapter.py:60-65,201-203,223-230` 拒絕關閉隔離的建構參數。
- `src/mcts_engine/adapter.py:289-292` 呼叫底層 client 時固定傳入 `True`。
- `src/mcts_engine/adapter.py:313-324` 拒絕明示合併送出或請求數不符的回應。
- `tests/test_system1_adapter.py:208-267` 涵蓋兩種建構入口、內部屬性遭修改及異常回應。

另以實際 `KevClient` 搭配記憶體內的 transport，將 client 預設隔離設為 `False`，並修改 Adapter 內部屬性後執行 `noul()`，實測 exit `0`。

```text
False rejected
continue [['viability'], ['goal_completion']]
```

底層確實收到兩次單題請求。真正平行送出 HTTP 請求仍屬 M5，依據 `docs/plans/mcts-engine-p2.md:315-320`。

### B2．紅燈採證範圍 — 已解除

`docs/plans/mcts-engine-p2.md:458-462` 指定完整測試探索範圍。

| 證據 | 複核結果 |
|---|---|
| `red-p4.md:9-16` | 使用 `--pattern "test_*.py"`，測試指令 exit `1` |
| `partial-run-p4-r2.md:9-18` | 使用相同完整探索範圍，測試指令 exit `0` |
| `red-p4.md:28-33` | 六案均為目標方法的 `NotImplementedError` |
| `partial-run-p4-r2.md:112-123` | 六案逐項通過 |

直接解析兩份原始 JUnit XML，命令 exit `0`。

| 執行目錄 | 測試數 | Error | Failure | Skipped |
|---|---:|---:|---:|---:|
| `.scratch/ac-runs/719b9c65` | 154 | 6 | 0 | 0 |
| `.scratch/ac-runs/ddb2759e` | 154 | 0 | 0 | 0 |

紅燈範圍及失敗位置均符合本輪要求。

## 二、問題清單

### [建議] S1．交接紀錄對延遲欄位的描述比實作更嚴格

`handoff-p4.md:24` 表示三種延遲欄位一律驗證，但 `src/mcts_engine/adapter.py:355-367` 找到第一個存在的欄位後就停止搜尋。

實測同時提供以下欄位。

```python
{"wall_latency_ms": 1, "server_latency_ms": -1}
```

搭配合法 Score 答案，實際回傳 `ScoreResult(score=7.0, latency_ms=1.0, ...)`，探測命令 exit `0`。

`tests/test_system1_adapter.py:544-578` 目前只測試各欄位單獨出現的情況。

建議將交接文字改為「依優先順序驗證採用的延遲欄位」，或補驗所有存在的欄位。現行 M4 契約未明定必須拒絕未採用的延遲欄位，未達阻塞條件。

### [建議] S2．保留 A1、A2 的查證結果

`docs/plans/mcts-engine-p2.md:18-23,514` 要求 Builder 在交接中回報假設確認結果。

紀錄分支 `21fa45f` 版本的 `handoff-p4.md:21-22` 已記載 A1、A2，但最新交接的第 20-25 行只保留 R2 修正事項。

本輪已獨立核對：

- A1：`../kev-harness/src/kevh/clients/kev_client.py:371-378` 確實沒有逐次 `timeout` 參數。
- A2：`src/mcts_engine/adapter.py:594-602` 的三態優先序符合 `features/early-stopping.feature:4-23`。

建議在最新交接保留原查證結果或歷史版本連結。原始紀錄仍可追溯，實作也符合要求，故不列阻塞。

## 三、變更範圍與完成條件

| 檢查項目 | 結果與證據 |
|---|---|
| 版本一致性 | `git rev-parse HEAD` 及本機遠端追蹤分支均符合指定版本 |
| 基準祖先關係 | `git merge-base --is-ancestor 80f0a2b HEAD` exit `0` |
| 檔案邊界 | `git diff --name-status 80f0a2b HEAD` 僅新增規劃書第 304 行允許的三檔 |
| 變更規模 | `git diff --stat 80f0a2b HEAD` 顯示 3 files、1,565 insertions |
| 格式檢查 | `git diff --check 80f0a2b HEAD` exit `0` |
| 工作目錄 | `git diff --quiet HEAD` exit `0`，`git status --short` 無輸出 |
| Commit trailer | `git log --format='%h %(trailers:key=Phase)' 80f0a2b..HEAD` 五筆均為 `mcts-engine-p2-p4` |
| 紀錄一致性 | 紀錄 worktree 對交接、紅燈及部分驗收報告執行 `git diff --quiet HEAD` exit `0` |

### M4 實作核對

| 完成條件 | 判定與證據 |
|---|---|
| Protocol 與執行期契約驗證 | 通過。`src/mcts_engine/adapter.py:44-57,233-266` |
| Choice 排序、數量、平手裁決 | 通過。`src/mcts_engine/adapter.py:445-490` |
| Noul 固定命題、隔離、三態裁決 | 通過。`src/mcts_engine/adapter.py:529-565,591-623` |
| Score 非法值拒絕及正規化 | 通過。`src/mcts_engine/adapter.py:97-126,679-716` |
| 可注入回應及錯誤的離線評估器 | 通過。`src/mcts_engine/fake_evaluator.py:32-127,130-191` |
| 指定邊界與反例測試 | 通過。`tests/test_system1_adapter.py:115-150,360-417` |

## 四、BDD Acceptance 完整審查

### v4 §6.2 既有七項

| 項目 | 判定與證據 |
|---|---|
| 1. 實際使用情境 | 通過。`docs/acceptance/mcts-engine-p2.md:78-94` 對應三原語、早停裁決及異常契約。 |
| 2. 關鍵斷言 | 通過。六案逐項核對如下表。 |
| 3. 紅燈失敗原因 | 通過。`red-p4.md:28-33` 與原始 JUnit traceback 均指向受測方法，另完成歷史版本對照實驗。 |
| 4. 規格及核准版本 | 通過。`git diff --exit-code dc69c36 HEAD -- docs/acceptance` exit `0`，規格雜湊與 `acceptance-approval-v1.md:4-6` 相符。 |
| 5. 資料來源宣告 | 通過。兩次執行的 `data-sources.jsonl:6-11` 均為六筆 `fake`，符合 `tests/test_system1_adapter.py:38-47` 及實際測試注入方式。 |
| 6. 測試清單完整性 | M4 通過。`docs/acceptance/mcts-engine-p2.tests.md:20-25` 六筆名稱、方法及原始檔均相符。全專案對照限制見第六節。 |
| 7. 紅燈後測試修改 | 通過。`git diff --exit-code f44f773 HEAD -- tests` exit `0`。相較初始紅燈 `5e68d82`，測試增加 201 行、刪除 0 行。 |

#### 六案關鍵斷言

以下行號均位於 `tests/test_system1_adapter.py`。

| 案例 | 行號 | 實際驗證內容 |
|---|---|---|
| `MCTS_S04_1` | 115-150 | `M>K`、`M<=K`、全平手、部分平手、反向字典序及首選 |
| `MCTS_S04_2` | 182-267 | Schema 常數、衝突優先序、門檻等號、隔離與異常回應 |
| `MCTS_S04_3` | 292-338 | 達標、續行、`early_stop`、實際套用門檻 |
| `MCTS_S04_4` | 360-388 | 分數上下界、中間值與正規化結果 |
| `MCTS_S04_5` | 399-417 | 越界、非有限值、布林及非數值均拋出 `ContractViolation` |
| `MCTS_S04_6` | 428-578 | 非法請求、模型不符、缺漏欄位、跨題型、延遲與錯誤轉譯 |

### v5 §6.8 新增六項

| 項目 | 判定與證據 |
|---|---|
| 1. 完整核准版本鏈 | 通過。紀錄目錄僅有 v1，`ac_trace.py --verify-chain .../acceptance-approval-v1.md` exit `0`。 |
| 2. 非情境區段 | 通過。`docs/acceptance/mcts-engine-p2.md:1-26` 為檢查清單與例外說明，核准後規格差異為空。 |
| 3. 4.6／4.7 驗證指令 | 規劃符合。`docs/plans/mcts-engine-p2.md:478-484` 明定完整驗收、逐版核對與累積紅燈證據，未見改寫結束碼的包裝。實際執行待整合階段驗證。 |
| 4. 跨階段測試修改 | 通過。`git diff --stat 2eedd89 HEAD -- tests` 僅新增本階段測試。前階段兩個測試檔差異檢查 exit `0`。 |
| 5. 既有案例行為 | 通過。`docs/acceptance/mcts-engine-p2.md:89-94` 六案均標為新增，核准後未修改。 |
| 6. 核准紀錄來源及延後驗證 | 通過。紀錄分支為 `workflow-records`，`git ls-files --error-unmatch` 與 `git diff --quiet HEAD` 均 exit `0`，該核准檔歷史僅有 `98d0c66`。 |

#### 延後驗證例外

`acceptance-approval-v1.md:25-30` 將六案列為延後驗證，因此 `partial-run-p4-r2.md:9-10` 顯示必驗案例數為 0。

另經核對，`partial-run-p4-r2.md:44-49,112-123` 六案均有實際通過紀錄，原始 JUnit 亦有六筆成功結果，無跳過。

## 五、驗證結果

### 本輪獨立執行

所有 Python 檢查均停用 bytecode 寫入，測試時取消 `AC_RUN_DIR`。

| 指令 | Python 3.9.6 | Python 3.15.2 |
|---|---|---|
| `python3 -m unittest discover -s tests -p test_system1_adapter.py` | 6/6 OK，exit `0` | 6/6 OK，exit `0` |
| `python3 -m unittest discover -s tests -p test_engine_pysyntax.py` | 1/1 OK，exit `0` | 1/1 OK，exit `0` |
| `python3 scripts/verify_arch.py --all` | PASS，exit `0` | PASS，exit `0` |

### 歷史版本對照實驗

透過 `git show` 讀取歷史 Adapter 原始碼，在記憶體內分別載入，再執行 R2 的六項測試。未切換分支或寫入檔案，實驗命令 exit `0`。

| Adapter 版本 | 執行結果 |
|---|---|
| `98bad3e`（R1） | 4 通過、2 失敗，分別為 S04_2、S04_6 |
| `f44f773`（R2 紅燈） | 6 個 `NotImplementedError` |
| `0abe31f`（R2 實作） | 6 通過、0 失敗 |

兩項 R1 失敗均為 `ContractViolation not raised`。此結果證實新增測試能識別前輪缺陷。

紅燈版本的 `choice`、`noul`、`score` 分別在該版本 `src/mcts_engine/adapter.py:364,377,388` 拋出例外，與 JUnit traceback 一致。

## 六、未驗證項目與原因

| 項目 | 原因及替代證據 |
|---|---|
| `python3 -m unittest discover -s tests -v` | 未獨立重跑。既有測試會建立及修改檔案，例如 `tests/test_boundary.py:98-132`。已解析 R2 綠燈 JUnit，154 項全部通過。 |
| `ac_trace.py --red` | 會產生執行目錄、JUnit、資料來源及報告檔。已核對現存證據並在記憶體重現紅燈。 |
| `ac_trace.py --run --cases ...` | 同樣需要寫入。`handoff-p4.md:34` 記載 exit `3`，現存部分驗收報告及原始 JUnit 相符，未獨立重取外層結束碼。 |
| 4.5、4.6、4.7 | 屬後續整合者工作，涉及 Git 寫入或完整驗收產出。 |
| 真實 HTTP 平行隔離 | 屬 M5。本輪已驗證實際 `KevClient` 的請求拆分，未建立 HTTP 伺服器。 |

### 全專案 ID 對照結果

`ac_trace.py --coverage-only` 實測 exit `1`，完整對照尚未通過。

逐項統計缺漏共 57 案，分布於 S02、S03、S05 至 S12，S04 缺漏為零。核准規格及測試清單各有 68 案。

`docs/plans/mcts-engine-p2.md:478-479` 已規定預先登記及分階段延後驗證。此次缺漏均屬尚未合入本工作目錄的其他階段，且 `--coverage-only` 是原始碼對照工具，故不構成本階段必驗項目失敗。完整整合驗收仍須依規劃執行。

## 七、試跑觀察

- **日期、角色及依據**：2026-12-21，獨立 Reviewer，草案 §4.4。
- **紅燈證據辨識**：本輪紅燈透過暫時移除既有方法本體重新採證。此證據能證明測試到達目標方法，但單靠 `NotImplementedError` 無法辨識 R1 缺陷。本次另以歷史版本對照實驗確認兩項回歸測試確實失敗。
- **預先登記的影響**：部分驗收報告中的必驗數為零，全專案 ID 對照也會因其他階段尚未合入而回傳非零。審查時須同時核對指定案例、原始 JUnit 及資料來源，避免誤判。
- **唯讀環境**：系統 Git 包裝程式曾嘗試建立快取並遭沙箱拒絕，後續直接使用 Command Line Tools 的 Git。全程未修改檔案、未執行 Git 寫入，結束時 `git diff --quiet HEAD` exit `0`。

審查結論：通過