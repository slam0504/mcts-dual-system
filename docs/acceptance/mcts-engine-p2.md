# 驗收規格：MCTS 雙系統決策引擎 Phase 2 執行期套件（L1–L4）

- 主題：以 Python 3.9+ 標準函式庫實作零外部相依之 MCTS 雙系統決策引擎執行期套件（L1–L4）與雙向追溯驗證工具
- ID 前綴：MCTS

## 案例展開檢查清單

| 項目 | 是否適用 | 對應情境或不適用原因 |
|---|---|---|
| 正常流程 | 適用 | `MCTS_S01`～`MCTS_S12` 各情境之核心正向流程（含設定載入、無狀態快照、UCB1 與最高勝率黃金軌跡、三原語轉接、單題隔離 HTTP、平行評估、私密軌跡落盤與端到端迴圈） |
| 輸入邊界值 | 適用 | `MCTS_S01_2`（預算與 ECE 門檻上限）、`MCTS_S03_2`／`MCTS_S04_4`（`Score` `1.0` 與 `10.0` 閉區間邊界）、`MCTS_S03_3`（高造訪低勝率 vs 低造訪高勝率反例）、`MCTS_S07_5`（`ECE = 0.05` 與 `ece_max = 0.03`） |
| 無效輸入 | 適用 | `MCTS_S01_5`（3.10+ 語法反例）、`MCTS_S02_3`（空白任務目標）、`MCTS_S04_5`／`MCTS_S04_6`（越界分數、`NaN` 與結構缺漏）、`MCTS_S07_2`（非法回滾環境變數）、`MCTS_S08_3`（`..` 與 `~` 路徑穿越）、`MCTS_S12_2`／`MCTS_S12_5`／`MCTS_S12_6` |
| 權限不足 | 適用 | `MCTS_S07_4`／`MCTS_S07_6`（Shadow 四安全旗標鎖定與未經人工核准禁止晉升）、`MCTS_S08_2`／`MCTS_S08_5`／`MCTS_S08_7`（公開目錄與強制公開模式 `fail-closed` 拒寫及 symlink 替換防護）、`MCTS_S09_4`、`MCTS_S10_8`、`MCTS_S10_9` |
| 外部相依失敗 | 適用 | `MCTS_S05_4`（HTTP 逾時、連線拒絕、500 與損毀 JSON）、`MCTS_S06_3`／`MCTS_S06_5`（遠端阻塞逾時與單節點異常自動降級 `HeuristicRules`）、`MCTS_S10_6`、`MCTS_S11_2` |
| 重複或併發操作 | 適用 | `MCTS_S02_2`（多執行緒無狀態快照組裝）、`MCTS_S05_3`／`MCTS_S05_5`（`Noul` 雙單題真平行送出與執行緒安全 `KevClientBridge`）、`MCTS_S06_1`／`MCTS_S06_4`／`MCTS_S06_7`（跨節點平行保序、`RoundGate` 原子鎖定與執行緒回收）、`MCTS_S08_7`（目錄替換競爭） |
| 狀態轉換 | 適用 | `MCTS_S03_6`（搜尋樹收斂狀態）、`MCTS_S07_1`／`MCTS_S07_3`／`MCTS_S09_5`／`MCTS_S10_7`（`active` 動態回滾至 `l2_only` 且回滾後零呼叫）、`MCTS_S09_2`／`MCTS_S09_3`（預算耗盡與全違規 `no_viable_trajectory` 收斂） |
| 真實入口路徑 | 適用 | `MCTS_S05_1`、`MCTS_S11_1`、`MCTS_S11_2`（真實本地 `127.0.0.1` `/v1/systemone` HTTP 伺服器端到端迴圈）；`MCTS_S12_1`、`MCTS_S12_4`（CLI 腳本真實子程序入口） |

## 人工例外申請

無。

## 索取清單

無。

## MCTS_S01 專案設定載入、Schema 驗證器與 Python 3.9 語法靜態防護

```gherkin
Scenario: 載入並驗證引擎設定且強制零外部相依與 Python 3.9 語法相容
  Given 儲存庫提供零外部相依 pyproject.toml 與執行期 Schema 驗證器
  When 系統載入引擎組態、核對 45 筆正反例夾具並掃描 Python 原始碼 AST
  Then 合規組態與正例全數通過且超限設定、反例夾具與 3.10+ 語法均被拒絕
```

| 案例 ID | 描述 | 預期結果 | 類型 | 行為狀態 | 自動化手段 | 資料計畫 |
|---|---|---|---|---|---|---|
| MCTS_S01_1 | `load_config` 載入合規設定並通過 `engine-config.schema.json` 驗證 | 回傳不可變 `EngineConfig` 實例且各區塊欄位與設定值一致 | 正常 | 新增 | unit | fake（記憶體內合規組態字典） |
| MCTS_S01_2 | `load_config` 拒絕超限 `ece_max`（`> 0.05` 或 `< 0`）與超限延遲預算（`per_round_ms > 2000` 或 `full_run_max_seconds > 60`） | 拋出 `ConfigError` 拒絕載入，不放行超限組態 | 邊界 | 新增 | unit | fake（注入邊界超限組態字典） |
| MCTS_S01_3 | `schema_check` 執行期驗證器對照 `fixtures/manifest.json` 全部 45 筆正反例 | 45 筆正反例之通過與拒絕結論與 `jsonschema_lite` 完全一致 | 正常 | 新增 | integration | fake（讀取儲存庫內置 manifest 正反例夾具） |
| MCTS_S01_4 | `pyproject.toml` 宣告零執行期外部相依與 Python 3.9+ 相容門檻 | `requires-python` 為 `>=3.9` 且執行期 `dependencies` 為空陣列 `[]` | 邊界 | 新增 | unit | fake（解析 `pyproject.toml` 文字結構） |
| MCTS_S01_5 | 新增 Python 模組與測試檔通過 Python 3.9 AST 語法檢查與 `from __future__ import annotations` 首行規範 | `ast.parse(..., feature_version=(3, 9))` 全數通過且首行含 `from __future__ import annotations`，對 3.10+ 語法樣本可檢出失敗 | 錯誤 | 新增 | unit | fake（掃描原始檔並注入 3.10 語法反例字串） |

## MCTS_S02 L1 Context Assembler 與 State Builder 無狀態完整注入

```gherkin
Scenario: 上下文組裝器無狀態組裝完整五區段不可變文字快照
  Given 上下文組裝器收到任務目標、歷史路徑、領域規則、約束條件與檢索資料
  When 單執行緒或多執行緒重複呼叫組裝快照
  Then 每次皆按固定順序完整輸出五區段純文字快照且跨呼叫零狀態污染
```

| 案例 ID | 描述 | 預期結果 | 類型 | 行為狀態 | 自動化手段 | 資料計畫 |
|---|---|---|---|---|---|---|
| MCTS_S02_1 | `ContextAssembler` 按固定順序完整渲染五個區段並建立子節點快照 | `StateSnapshot.to_text()` 完整包含目標、歷史、規則、約束與檢索資料（空集合顯示固定佔位文字），且不含 `Noul` 固定命題常數 | 正常 | 新增 | unit | fake（固定五區段輸入資料） |
| MCTS_S02_2 | 連續呼叫與多執行緒並行呼叫維持無狀態隔離且 `StateSnapshot` 不可變 | 不同輸入連續呼叫互不殘留、多執行緒同輸入輸出逐字相同，改寫凍結快照欄位拋出例外 | 邊界 | 新增 | unit | fake（跨執行緒並行組裝與屬性寫入嘗試） |
| MCTS_S02_3 | 缺少必要任務目標或傳入純空白目標時拒絕組裝 | 拋出 `ContractViolation` 且不產出殘缺快照 | 錯誤 | 新增 | unit | fake（傳入空字串與純空白目標） |

## MCTS_S03 L2 純演算法 Tree Manager、UCB1、價值正規化與最高勝率黃金軌跡

```gherkin
Scenario: 純演算法維護搜尋樹拓撲、UCB1 節點選擇、正規化反向傳播與最高勝率黃金軌跡萃取
  Given 搜尋樹已初始化根狀態節點且無任何 AI 或網路模組依賴
  When 執行節點選擇、分數正規化反向傳播、收斂檢查與黃金軌跡萃取
  Then 選路遵守最高平均勝率優先並排除違規與已剪枝分支且匯出結構通過 Schema 驗證
```

| 案例 ID | 描述 | 預期結果 | 類型 | 行為狀態 | 自動化手段 | 資料計畫 |
|---|---|---|---|---|---|---|
| MCTS_S03_1 | UCB1 `Node Selection` 未造訪子節點優先與平手索引決定性裁決 | 未造訪非剪枝子節點優先選取，同分恆取建立索引較小者（重跑 100 次一致），並排除 `pruned` 與 `terminal` 節點 | 正常 | 新增 | unit | fake（記憶體內建構多分支搜尋樹） |
| MCTS_S03_2 | `Score [1, 10]` 線性正規化至 `[0.0, 1.0]` 與終止態 `Backpropagation` 累加 | `1.0 -> 0.0`、`10.0 -> 1.0`、`5.5 -> 0.5`、`constraint_violated -> 0.0`、`goal_reached -> 1.0`，沿祖先鏈正確累加 `visits` 與 `value_sum` | 正常 | 新增 | unit | fake（注入邊界分數與終止態反向傳播） |
| MCTS_S03_3 | `extract_golden_trajectory` 依最高平均勝率選路（高造訪低勝率 vs 低造訪高勝率反例） | 子節點 A `(visits=10, value_sum=6.0)` 對子節點 B `(visits=5, value_sum=4.5)` 選出平均勝率 `0.90` 的 B 而非 A | 邊界 | 新增 | unit | fake（顯式建構 A/B 勝率與造訪數反例樹） |
| MCTS_S03_4 | 全數子節點皆為 `constraint_violated` 或 `pruned` 時排除違規路徑 | `extract_golden_trajectory()` 不納入任何違規或已剪枝節點，僅回傳 `[root_id]` | 錯誤 | 新增 | unit | fake（所有子節點標記違規終止或剪枝） |
| MCTS_S03_5 | 預算耗盡尚無 `terminal` 節點時回傳已造訪合規最高勝率路徑 | 穩定回傳自根節點至最佳已造訪合規節點之路徑，遇到未造訪兄弟節點不發生除零錯誤 | 邊界 | 新增 | unit | fake（有限迭代且無終止節點之搜尋樹） |
| MCTS_S03_6 | `max_iterations` 迭代上限與 `search_exhausted` 收斂偵測 | 達最大迭代次數或全樹無可展開節點時準確判定收斂原因 | 邊界 | 新增 | unit | fake（設定 `max_iterations=1` 與全葉終止樹） |
| MCTS_S03_7 | `export_search_tree()` 匯出快照通過 `search-tree.schema.json` 且 `tree.py` 零 AI／網路匯入 | 匯出字典通過 `schema_check` 驗證且模組匯入表不含網路或外部推論套件 | 正常 | 新增 | unit | fake（匯出多狀態節點樹結構驗證 Schema） |

## MCTS_S04 L3 System 1 Gateway Adapter 契約驗證與三原語語意

```gherkin
Scenario: System 1 轉接器執行請求回應契約驗證與 Choice、Noul、Score 三原語語意
  Given System 1 轉接器連接離線決定性假評估器並載入早停門檻設定
  When 依序呼叫 Choice、Noul 與 Score 原語處理合規與異常回應
  Then 合規回應依決定性規則裁決且越界分數或契約違規一律 fail-closed 拋錯
```

| 案例 ID | 描述 | 預期結果 | 類型 | 行為狀態 | 自動化手段 | 資料計畫 |
|---|---|---|---|---|---|---|
| MCTS_S04_1 | `Choice` 原語保留前 `min(M, K)` 候選行動並於機率平手時依原始候選索引裁決 | `M <= K` 與 `M > K` 均回傳正確 `ranked_top_k`，平手按原始候選索引排序，`selected_choice` 為首位 | 正常 | 新增 | unit | fake（`FakeFastEvaluator` 腳本化機率回應） |
| MCTS_S04_2 | `Noul` 雙固定正向命題常數鎖定與 `constraint_violated` 最高優先序 | 請求命題與 `system1-request.schema.json` `const` 逐字一致；當 `viability` 低於門檻且 `goal` 高於門檻時優先判定 `constraint_violated` | 邊界 | 新增 | unit | fake（`FakeFastEvaluator` 回傳雙命題衝突機率） |
| MCTS_S04_3 | `Noul` 合規且達標判定 `goal_reached`、合規未達標判定 `continue` | 依 `early_stopping` 門檻正確輸出 `early_stop`、`outcome` 與 `applied_thresholds` | 正常 | 新增 | unit | fake（`FakeFastEvaluator` 回傳達標與續行機率組） |
| MCTS_S04_4 | `Score` 閉區間邊界 `[1.0, 10.0]` 合法分數通過驗證 | `1.0` 與 `10.0` 均正常回傳 `ScoreResult` 並通過 `system1-response` 契約檢查 | 邊界 | 新增 | unit | fake（`FakeFastEvaluator` 回傳 `1.0` 與 `10.0`） |
| MCTS_S04_5 | `Score` 越界（`0.99`、`10.01`）、`NaN`、布林或非數值時嚴格 `fail-closed` | 一律拋出 `ContractViolation` 拒絕回應，絕不夾限後放行 | 錯誤 | 新增 | unit | fake（`FakeFastEvaluator` 注入越界與非法型別分數） |
| MCTS_S04_6 | 缺漏必要欄位或帶未知 `model_id` 之請求與回應契約違規攔截 | 執行期契約檢查拋出 `ContractViolation` | 錯誤 | 新增 | unit | fake（注入缺漏欄位與未知模型載荷） |

## MCTS_S05 本地 /v1/systemone HTTP Transport、單題隔離與 KevClient Bridge

```gherkin
Scenario: 標準函式庫 HTTP Transport 對本地迴圈伺服器執行單題隔離平行請求與執行緒安全橋接
  Given 本地 127.0.0.1 啟動臨時埠 /v1/systemone 測試伺服器且預設 one_question_per_request 為 true
  When Transport 與 KevClientBridge 發送三原語與多執行緒並行請求
  Then Noul 雙題拆為單題平行請求送達、異常正確轉譯且共用 client timeout 屬性不被改寫
```

| 案例 ID | 描述 | 預期結果 | 類型 | 行為狀態 | 自動化手段 | 資料計畫 |
|---|---|---|---|---|---|---|
| MCTS_S05_1 | `HttpSystemOneTransport` 對本地 `127.0.0.1` `/v1/systemone` 伺服器完成三原語往返 | Payload 符合 `{"state", "model", "questions"}` 並正確解析回應，`tearDown` 關閉伺服器零殘留執行緒 | 入口 | 新增 | API | fake（本地 `127.0.0.1` `ThreadingHTTPServer` 迴圈伺服器） |
| MCTS_S05_2 | `one_question_per_request=True` 單題隔離拆批驗證 | `Noul` 雙命題拆為兩個獨立單題 HTTP 請求，伺服器端記錄每筆請求 `questions` 長度皆為 `1` | 正常 | 新增 | API | fake（本地 `127.0.0.1` 伺服器記錄每請求題數） |
| MCTS_S05_3 | `Noul` 雙單題請求真正平行送出驗證 | 透過伺服器端 `threading.Barrier(2, timeout=2.0)` 與在途請求峰值 `>= 2` 證明兩題同時在途而非循序阻塞 | 邊界 | 新增 | API | fake（本地 `127.0.0.1` 伺服器雙請求同步屏障） |
| MCTS_S05_4 | HTTP 逾時、連線拒絕、非 200 狀態碼與損毀 JSON 錯誤轉換 | 逾時、連線失敗與 500 狀態轉為 `System1Unavailable`，損毀載荷轉為對應例外且不洩漏未捕獲錯誤 | 錯誤 | 新增 | API | fake（本地 `127.0.0.1` 伺服器注入延遲、500 與壞 JSON） |
| MCTS_S05_5 | `KevClientBridge` 多執行緒呼叫使用獨立工廠且不改寫共用 client `timeout` 屬性 | 多執行緒並行橋接呼叫成功完成，共用鴨子型別 client 實例之 `timeout` 屬性全程維持原值不變 | 邊界 | 新增 | unit | fake（多執行緒並行呼叫鴨子型別 `KevClient` 替身） |

## MCTS_S06 跨子節點平行評估、單輪預算餘裕、RoundGate 與降級備援

```gherkin
Scenario: 平行評估器於單輪預算內執行三階段評估並於逾時或異常時安全降級與隔離遲到執行緒
  Given 平行評估器設定單輪延遲預算、提前截止餘裕 reserve_s 與決定性 HeuristicRules
  When 跨 Top-K 子節點平行執行 Noul 與存活節點 Score 並注入逾時、取消或局部異常
  Then 兩種終止態皆跳過 Score、整輪耗時不超過 per_round_ms 且遲到 worker 零新增呼叫零污染
```

| 案例 ID | 描述 | 預期結果 | 類型 | 行為狀態 | 自動化手段 | 資料計畫 |
|---|---|---|---|---|---|---|
| MCTS_S06_1 | `ParallelEvaluator` 依序執行 `Choice` → 平行 `Noul` → 僅 `continue` 節點平行 `Score` 並保序回傳 | `constraint_violated` 與 `goal_reached` 節點皆不觸發 `Score`，輸出順序與子節點索引嚴格一致 | 正常 | 新增 | unit | fake（亂序延遲假評估器驗證順序與跳過 `Score`） |
| MCTS_S06_2 | 階段啟動前 `eval_deadline` 已耗盡時零遠端派發直接同步降級 | 當 `eval_deadline - clock() <= 0` 時不向 executor 提交任務，直接由 `HeuristicRules` 同步回傳並標記 `source="fallback"` | 邊界 | 新增 | unit | fake（注入步進假時鐘模擬預算耗盡） |
| MCTS_S06_3 | 真實 `time.monotonic` 下遠端阻塞逾時自動降級且整輪耗時 `<= per_round_ms` | 扣除 `reserve_s` 提前截止並執行 `shutdown(wait=False, cancel_futures=True)`，單輪總耗時嚴格 `<= per_round_ms` | 邊界 | 新增 | integration | fake（`threading.Event` 阻塞模擬卡住請求並以真實單調時鐘量測） |
| MCTS_S06_4 | `RoundGate` 原子鎖定於取消或回滾後攔截停在檢查邊界的遲到 worker | 取消或回滾觸發後釋放遲到 worker，新增 System 1 呼叫數為 `0` 且共享狀態零改寫 | 邊界 | 新增 | unit | fake（同步屏障暫停 worker 後觸發取消再釋放） |
| MCTS_S06_5 | 單一子節點連線失敗或 `Score` 越界 `ContractViolation` 時局部降級不中斷整批 | 僅失敗子節點切換為 `HeuristicRules`（`source="fallback"`），同批其餘正常子節點保留 `source="system1"` | 錯誤 | 新增 | unit | fake（混合正常與越界失敗之批次假評估器） |
| MCTS_S06_6 | `HeuristicRules` 與可注入本地輕量評估器（`local_lightweight_model`）策略切換 | 依 `fallback.strategy` 決定性產出合規三原語備援結果 | 正常 | 新增 | unit | fake（切換兩種 `fallback.strategy` 組態與注入替身） |
| MCTS_S06_7 | 無逾時正常完成路徑呼叫 `shutdown(wait=True)` 零殘留工作執行緒 | 批次評估返回後無任何未回收之背景工作執行緒 | 邊界 | 新增 | unit | fake（比對評估前後活動執行緒集合） |

## MCTS_S07 KEVH_L1_ENABLED 秒級回滾開關與 Shadow Mode 四旗標校準閘門

```gherkin
Scenario: 秒級回滾開關與 Shadow Mode 四安全旗標及 ECE 校準晉升閘門保護線上決策
  Given 系統提供 KEVH_L1_ENABLED 回滾開關、呼叫計數器與 ShadowGate 校準閘門
  When 環境變數設定為 0 或非法值、或於 shadow 模式評估 ECE 與人工核准條件
  Then 回滾後 System 1 呼叫數為 0 且 shadow 模式鎖定四安全旗標不自動放行流量
```

| 案例 ID | 描述 | 預期結果 | 類型 | 行為狀態 | 自動化手段 | 資料計畫 |
|---|---|---|---|---|---|---|
| MCTS_S07_1 | `RollbackSwitch` 解析 `"0"` 與含前後空白 `" 0 "` 立即切換有效模式為 `l2_only` | 回傳停用狀態與回滾原因，有效模式切為 `l2_only` | 正常 | 新增 | unit | fake（注入環境變數字典） |
| MCTS_S07_2 | `RollbackSwitch` 對未設定、`""`、`"1"` 依原模式運作，對非法值（`"false"`、`"2"`）採 `fail-closed` | 非法字串視同回滾停用 L1 並附明確告警原因，絕不誤放行流量 | 錯誤 | 新增 | unit | fake（注入合法與非法環境變數字串組合） |
| MCTS_S07_3 | `System1CallCounter` 保證回滾生效後 `system1_calls_after_rollback == 0` | 回滾後對 System 1 之呼叫為 `0` 且不覆寫回滾前歷史呼叫統計 | 邊界 | 新增 | unit | fake（回滾前後分段觸發計數包裝器） |
| MCTS_S07_4 | `ShadowGate` 於 `mode="shadow"` 強制鎖定四個固定安全旗標 | 恆輸出 `shadow_only=True`、`enables_l1_traffic=False`、`decision_applied=False`、`finding_c_permitted=False`，不自動改寫為 `active` | 權限 | 新增 | unit | fake（建構 shadow 組態並驗證四個安全旗標） |
| MCTS_S07_5 | `ShadowGate` 分箱 ECE 計算與門檻 `min(config, 0.05)` 防禦夾限 | `ece_max=0.03` 時 `ece=0.04` 判定不通過；直接傳入超限 `0.10` 時夾限至 `0.05`；`ece=0.05` 於預設門檻通過校準項 | 邊界 | 新增 | unit | fake（固定機率與標籤樣本計算分箱 ECE） |
| MCTS_S07_6 | `can_promote` 同時要求 `ece <= ece_max` 與 `human_approved=True` | 當 `ece <= ece_max` 但 `human_approved=False` 時一律回傳 `False` 拒絕晉升 | 權限 | 新增 | unit | fake（達標 ECE 搭配 `human_approved` 正反例） |

## MCTS_S08 L4 私密目錄三態解析、防穿越競爭護欄與 fail-closed 軌跡落盤

```gherkin
Scenario: L4 軌跡記錄器依 KEV_HARNESS_PRIVATE_DIR 三態與 dir_fd 護欄隔離寫入私密目錄並於不可用時 fail-closed
  Given 軌跡記錄器接收搜尋樹分支與黃金軌跡並檢查 KEV_HARNESS_PRIVATE_DIR
  When 私密目錄有效、強制公開、指向公開子目錄、無被淘汰分支或發生 symlink 替換競爭
  Then 僅於合法私密目錄原子寫入通過 Schema 之軌跡且任何異常或公開模式一律 fail-closed 零洩漏
```

| 案例 ID | 描述 | 預期結果 | 類型 | 行為狀態 | 自動化手段 | 資料計畫 |
|---|---|---|---|---|---|---|
| MCTS_S08_1 | `KEV_HARNESS_PRIVATE_DIR` 三態解析（未設定、空字串／純空白強制公開、相對路徑與外部絕對目錄） | 純空白經 `strip()` 視同 `""` 回傳 `None`（即使 `.private/` 存在亦強制公開），有效外部目錄與預設 `.private` 正確解析 | 正常 | 新增 | unit | fake（暫存沙盒目錄模擬三態環境變數） |
| MCTS_S08_2 | 拒絕將私密根目錄指向 `repo_root` 本身或 `repo_root` 內非 `.private` 之公開子目錄（含 symlink 指向 `docs/`） | 一律 `fail-closed` 拋出 `UnsafePrivatePath` | 權限 | 新增 | unit | fake（於暫存 repo 建立指向 `docs/` 之目錄與 symlink） |
| MCTS_S08_3 | 相對檔案路徑與 `tree_id` 安全字元驗證 | 拒絕空字串、`~`、絕對路徑、`..` 穿越、前導點、路徑分隔字元及逃出私密根目錄之 symlink | 錯誤 | 新增 | unit | fake（注入穿越路徑、非法 `tree_id` 與逃逸 symlink） |
| MCTS_S08_4 | 將同一 `parent_node_id` 下之 `Chosen`／`Rejected` 配對與 `Golden Trajectory`（含 `tree_id`）原子寫入 `.private/` | 落盤 JSON 通過 `trajectory.schema.json` 驗證（`storage_mode="private"`、`synthetic=False`），公開路徑零新增檔案 | 正常 | 新增 | integration | fake（暫存 repo 內 `.private/` 實測寫入與讀回驗證） |
| MCTS_S08_5 | 強制公開模式或私密目錄不可用時嚴格 `fail-closed` 拒絕落盤 | 無論有無 `Rejected` 分支皆優先拋出 `ForcedPublicMode` 或 `PrivateDirUnavailable`，公開目錄與 `public_sample` 零新檔 | 權限 | 新增 | unit | fake（強制公開模式與缺漏私密目錄下比對前後檔案清單） |
| MCTS_S08_6 | 私密目錄可用但整棵搜尋樹無同父 `Rejected` 分支時回傳明確狀態不寫不合規檔 | 回傳 `TrajectoryWriteOutcome(saved=False, reason="no_rejected_branches", path=None)` 且無殘留半成品檔案 | 邊界 | 新增 | unit | fake（建構無剪枝單路徑樹測試落盤回傳狀態） |
| MCTS_S08_7 | `dir_fd`／`O_NOFOLLOW` 錨定寫入防範檢查後目錄遭替換為外部 symlink 之競爭 | 目錄被替換為外部 symlink 時拒絕寫入外部目標且外部目錄零新增檔案 | 權限 | 新增 | unit | fake（模擬檢查後至落盤前替換目錄為外部 symlink） |

## MCTS_S09 DecisionEngine 決策迴圈協調、收斂原因與無可行路徑安全處置

```gherkin
Scenario: 決策引擎協調 L1 至 L4 完成迭代搜尋、預算收斂、回滾止血、影子隔離與無可行路徑保護
  Given 決策引擎注入策略生成器、快思考評估器、最終執行器、單調時鐘與私密軌跡儲存
  When 執行正常收斂、全決策預算耗盡、全候選違規、影子模式及中途手動回滾
  Then 最終執行器僅接收合規最高勝率黃金軌跡且全違規時跳過最終執行、回滾後零呼叫
```

| 案例 ID | 描述 | 預期結果 | 類型 | 行為狀態 | 自動化手段 | 資料計畫 |
|---|---|---|---|---|---|---|
| MCTS_S09_1 | `DecisionEngine` 依序協調單輪迴圈並將最高勝率 `Golden Trajectory` 交給 `FinalExecutor` | `FinalExecutor` 實際收到最高平均勝率路徑而非高造訪低勝率路徑，且 `EngineResult` 欄位完整 | 正常 | 新增 | integration | fake（腳本化 `PolicyGenerator`、`FakeFastEvaluator` 與記錄型 `FinalExecutor`） |
| MCTS_S09_2 | 全決策預算耗盡時以 `stop_reason="latency_budget_exhausted"` 安全收斂 | 迭代前偵測 `run_deadline - clock() <= 0` 即停止迭代並將已探索最佳合規路徑交給 `FinalExecutor` | 邊界 | 新增 | integration | fake（注入步進假時鐘跨越 `full_run_max_seconds`） |
| MCTS_S09_3 | 全樹候選皆為 `constraint_violated` 時以 `no_viable_trajectory` 收斂且不呼叫 `FinalExecutor` | `EngineResult` 為 `stop_reason="no_viable_trajectory"`、`viable=False`、`final_output=None`，`FinalExecutor` 呼叫次數為 `0` | 錯誤 | 新增 | integration | fake（設定所有候選 `Noul` 可行性機率低於門檻） |
| MCTS_S09_4 | `mode="shadow"` 下搜尋樹決策完全隔離且 `EngineResult` 暴露 `trajectory_outcome` | 影子評估不影響剪枝、早停與反向傳播決策（與 `l2_only` 搜尋樹結果一致） | 權限 | 新增 | integration | fake（對照 `shadow` 與 `l2_only` 兩次搜尋樹匯出快照） |
| MCTS_S09_5 | 搜尋中途切換 `KEVH_L1_ENABLED=0` 於下一輪前 `<= 5` 秒內生效且 `system1_calls_after_rollback == 0` | 切換後下一輪立即停用 System 1 改由 `HeuristicRules` 完成剩餘搜尋，回滾後呼叫數為 `0` | 邊界 | 新增 | integration | fake（第 1 輪完成後動態更新注入環境變數為 `"0"`） |

## MCTS_S10 五份 Gherkin Feature 九個 @core:* 核心情境端到端覆蓋

```gherkin
Scenario: 決策引擎端到端完整覆蓋 Phase 1 五份 Gherkin 規格之九個 @core:* 核心行為情境
  Given Phase 1 五份 .feature 定義九個 @core:* 核心驗收標籤與契約條件
  When 決策引擎逐一執行九個核心情境之端到端搜尋流程
  Then 九個核心情境之剪枝、三態早停、價值打分收斂、逾時降級、秒級回滾與私密落盤斷言全數通過
```

| 案例 ID | 描述 | 預期結果 | 類型 | 行為狀態 | 自動化手段 | 資料計畫 |
|---|---|---|---|---|---|---|
| MCTS_S10_1 | 端到端驗證 `@core:pruning-topk`（`Choice` 原語 Top-K 動態剪枝） | 5 個候選行動依機率保留 Top-K 子節點，其餘未入選節點標記為 `pruned` | 正常 | 新增 | integration | fake（`DecisionEngine` 執行 `dynamic-pruning.feature` 核心情境） |
| MCTS_S10_2 | 端到端驗證 `@core:early-stop-constraint-violated`（合規可行性低於門檻優先判定違規） | `viability=0.04 < 0.10` 且 `goal=0.98 > 0.95` 時標記 `terminal`、跳過 `Score` 並以 `0.0` 執行反向傳播 | 錯誤 | 新增 | integration | fake（`DecisionEngine` 執行 `early-stopping.feature` 違規情境） |
| MCTS_S10_3 | 端到端驗證 `@core:early-stop-goal-reached`（合規且達標機率高於門檻觸發早停達標） | `viability=0.96`、`goal=0.97 > 0.95` 時判定 `goal_reached`、跳過 `Score` 並以 `1.0` 執行反向傳播 | 正常 | 新增 | integration | fake（`DecisionEngine` 執行 `early-stopping.feature` 達標情境） |
| MCTS_S10_4 | 端到端驗證 `@core:early-stop-compliant-continue`（合規未達標時繼續執行價值打分） | `viability=0.94`、`goal=0.01 < 0.95` 時判定 `continue`，對存活節點執行 `Score` 價值打分與反向傳播 | 正常 | 新增 | integration | fake（`DecisionEngine` 執行 `early-stopping.feature` 續行情境） |
| MCTS_S10_5 | 端到端驗證 `@core:score-backprop-golden`（價值打分、反向傳播與黃金軌跡收斂） | 存活節點完成 `[1, 10]` 價值打分與正規化反向傳播，收斂後將最高勝率黃金軌跡交由 `FinalExecutor` 執行 | 正常 | 新增 | integration | fake（`DecisionEngine` 執行 `value-scoring-backpropagation.feature` 情境） |
| MCTS_S10_6 | 端到端驗證 `@core:system1-auto-degrade`（快思考評估器逾時或異常時自動降級） | 自動切換至 `HeuristicRules` 維持安全搜尋，且當輪決策延遲維持於 `2000` 毫秒預算上限內 | 錯誤 | 新增 | integration | fake（`DecisionEngine` 注入逾時異常驗證降級與耗時上界） |
| MCTS_S10_7 | 端到端驗證 `@core:manual-rollback-env`（設定 `KEVH_L1_ENABLED=0` 秒級回滾） | 於 `5` 秒內且下一輪迭代前停用快思考評估器、切換為 `l2_only` 由 `HeuristicRules` 接手，且 `system1_calls_after_rollback == 0` | 邊界 | 新增 | integration | fake（`DecisionEngine` 執行 `system1-degradation-rollback.feature` 回滾情境） |
| MCTS_S10_8 | 端到端驗證 `@core:trajectory-private-isolation`（`Chosen` 與 `Rejected` 分支隔離寫入 `.private/`） | 有效 `KEV_HARNESS_PRIVATE_DIR` 下將同父配對分支與黃金軌跡寫入 `.private/`，公開目錄與 `public_sample` 零寫入 | 權限 | 新增 | integration | fake（`DecisionEngine` 搭配暫存私密目錄實測落盤隔離） |
| MCTS_S10_9 | 端到端驗證 `@core:trajectory-fail-closed`（私密目錄未掛載或強制公開模式時 `fail-closed`） | `KEV_HARNESS_PRIVATE_DIR=""` 或目錄未掛載時拒絕落盤並拋出明確例外，禁止降級寫入任何公開路徑 | 權限 | 新增 | integration | fake（`DecisionEngine` 搭配強制公開模式實測 `fail-closed`） |

## MCTS_S11 真實本地 HTTP 迴圈端到端整合與伺服器層競爭驗證

```gherkin
Scenario: 決策引擎透過本地 127.0.0.1 /v1/systemone HTTP 伺服器完成全鏈路搜尋與回滾零請求驗證
  Given 本地 127.0.0.1 /v1/systemone 伺服器啟動並串接 Transport、Adapter、ParallelEvaluator、DecisionEngine 與 TrajectoryStore
  When 執行正常多輪搜尋以及阻塞逾時加回滾取消競爭流程
  Then 正常路徑產出最終解答與私密軌跡且逾時回滾後伺服器端實收新增請求數為 0
```

| 案例 ID | 描述 | 預期結果 | 類型 | 行為狀態 | 自動化手段 | 資料計畫 |
|---|---|---|---|---|---|---|
| MCTS_S11_1 | 本地 `127.0.0.1` `/v1/systemone` 伺服器（單題隔離）串接 L1–L4 完整端到端搜尋迴圈 | 完成多輪搜尋、伺服器每請求僅收單題、`FinalExecutor` 產出解答且 `.private/` 寫入通過 Schema 之軌跡檔 | 入口 | 新增 | API | fake（本地 `127.0.0.1` `ThreadingHTTPServer` 完整串接 L1–L4） |
| MCTS_S11_2 | 本地 HTTP 伺服器阻塞逾時降級與回滾取消後伺服器端實收零新增請求 | 真實 `time.monotonic` 單輪耗時 `<= per_round_ms`，且取消／回滾後釋放同步屏障時伺服器端實收新增請求數為 `0` | 邊界 | 新增 | API | fake（本地 `127.0.0.1` 伺服器阻塞鉤子與請求計數器實測） |

## MCTS_S12 雙版本直譯器驗證腳本與 BDD 雙向追溯檢查器

```gherkin
Scenario: 雙版本直譯器回歸腳本與 BDD 雙向追溯檢查器以自動化工具鏈鎖定跨版本與追溯完整性
  Given 儲存庫提供 scripts/run_dual_python.sh 與 scripts/verify_bdd_trace.py 檢查工具
  When 驗證雙直譯器版本門檻、次版本差異、遞迴防護與測試清單雙向追溯正反例
  Then 合規儲存庫零 findings 通過且低版本、同次版本、遞迴呼叫與任何追溯缺漏變異均被非零攔截
```

| 案例 ID | 描述 | 預期結果 | 類型 | 行為狀態 | 自動化手段 | 資料計畫 |
|---|---|---|---|---|---|---|
| MCTS_S12_1 | `scripts/run_dual_python.sh` 依序執行兩支直譯器並正確轉傳 `PYTHONDONTWRITEBYTECODE=1` 與 `--require-clean-git` | 隔離環境下兩支假直譯器依序執行探索與架構檢查，帶 `--require-clean-git` 時準確轉傳該旗標 | 入口 | 新增 | integration | fake（暫存目錄假直譯器腳本驗證參數與執行順序） |
| MCTS_S12_2 | `scripts/run_dual_python.sh` 拒絕低於 Python 3.9 之直譯器及 `--require-distinct-minors` 同次版本直譯器 | 直譯器版本 `< 3.9` 或啟用 `--require-distinct-minors` 但兩者 `major.minor` 相同時立即非零退出 | 錯誤 | 新增 | unit | fake（假直譯器回報 3.8 與相同 3.9 次版本驗證拒絕） |
| MCTS_S12_3 | `scripts/run_dual_python.sh` 巢狀遞迴呼叫防護 | 當偵測到巢狀遞迴防護環境變數已設置時立即非零拒絕執行，防止無限遞迴 | 邊界 | 新增 | unit | fake（顯式注入遞迴防護環境變數呼叫腳本驗證非零攔截） |
| MCTS_S12_4 | `scripts/verify_bdd_trace.py --root .` 對完整儲存庫執行三方雙向追溯正例檢查 | `.tests.md` 全部案例 ID、`tests/test_*.py` 之 `AC-ASSERT` 與 5 份 `.feature` 之 9 個 `@core:*` 標籤雙向一致，結束碼 `0` 且 `0 findings` | 入口 | 新增 | integration | fake（對真實儲存庫執行 CLI 檢查器） |
| MCTS_S12_5 | `scripts/verify_bdd_trace.py` 檢出缺漏 `AC-ASSERT`、未登記案例 ID 或重複案例 ID 變異 | 於暫存複本刪除一筆 `AC-ASSERT` 或插入孤兒／重複案例時回傳非零結束碼並輸出具體 finding | 錯誤 | 新增 | unit | fake（於暫存目錄複製並變異測試清單與測試檔） |
| MCTS_S12_6 | `scripts/verify_bdd_trace.py` 檢出 5 份 `.feature` 檔案或 9 個 `@core:*` 標籤對應缺漏變異 | 於暫存複本移除或篡改任一 `@core:*` 對應標記註解時回傳非零結束碼並指出缺漏標籤 | 錯誤 | 新增 | unit | fake（於暫存目錄變異 `@core:*` 對應標記註解） |
