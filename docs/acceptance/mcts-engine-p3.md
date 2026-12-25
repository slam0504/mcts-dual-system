# 驗收規格：MCTS 雙系統決策引擎 Phase 3 生產化推論閘道與 L4 蒸餾管線

- 主題：以 Python 3.9+ 標準函式庫實作零外部相依之隨包 JSON Schema 與離線 wheel 封裝、L3 System 2 HTTP 推論閘道與總時限扣抵、L4 私密原子落盤與 DPO／Expert Iteration 資料集匯出、kev-harness 選填紅線橋接、Shadow 批次 ECE 校準報告及統一命令列入口
- ID 前綴：MCTSP3

## 案例展開檢查清單

| 項目 | 是否適用 | 對應情境或不適用原因 |
|---|---|---|
| 正常流程 | 適用 | `MCTSP3_S01_1`、`MCTSP3_S03_1`、`MCTSP3_S05_1`、`MCTSP3_S06_1`、`MCTSP3_S07_1`、`MCTSP3_S09_1`、`MCTSP3_S10_1`、`MCTSP3_S12_1`、`MCTSP3_S16_1` |
| 輸入邊界值 | 適用 | `MCTSP3_S01_2`（儲存庫外工作目錄載入）、`MCTSP3_S02_1`（5 份 Schema 逐位元組零漂移）、`MCTSP3_S04_1`（雙封裝設定零漂移）、`MCTSP3_S06_2`（重試上限與共用截止時限耗盡）、`MCTSP3_S08_1`（剩餘總時限 `0.0` 下界與扣抵）、`MCTSP3_S11_1`（DPO `chosen - rejected == min_margin` 邊界排除）、`MCTSP3_S16_1`（`ECE = 0.05` 門檻邊界） |
| 無效輸入 | 適用 | `MCTSP3_S05_2`（`NaN`／`Infinity` 與畸形載荷）、`MCTSP3_S07_1`（空白解答）、`MCTSP3_S09_2`（`..` 與絕對路徑穿越）、`MCTSP3_S10_1`（違反 Schema 軌跡）、`MCTSP3_S11_1`（負數 `min_margin`）、`MCTSP3_S12_2`（缺漏或矛盾任務映射）、`MCTSP3_S16_2`（缺獨立真值、重複樣本、非二元標籤、越界機率與空集合）、`MCTSP3_S17_1`（CLI 用法錯誤退出碼 `2`） |
| 權限不足 | 適用 | `MCTSP3_S05_2`（未啟用 `allow_remote` 或非 HTTPS 遠端拒絕）、`MCTSP3_S07_2`（遠端缺少環境變數憑證拒發與零洩漏）、`MCTSP3_S09_2`／`MCTSP3_S13_1`（公開模式拒寫與 symlink 防護）、`MCTSP3_S14_1`／`MCTSP3_S15_1`（L0／L2 `WF-09` 紅線攔截與零下放呼叫）、`MCTSP3_S16_1`（未經人工核准禁止晉升） |
| 外部相依失敗 | 適用 | `MCTSP3_S05_2`（HTTP 3xx 重導向與 5xx 錯誤）、`MCTSP3_S06_1`／`MCTSP3_S06_2`（上游回傳畸形 JSON 與連線逾時）、`MCTSP3_S08_2`（最終執行器逾時）、`MCTSP3_S14_2`（未安裝選填 `kevh` 與已安裝套件內部匯入損毀區分） |
| 重複或併發操作 | 適用 | `MCTSP3_S05_1`（本地多執行緒 HTTP 測試伺服器請求處理與 `stop()` 零殘留執行緒回收）、`MCTSP3_S10_1`／`MCTSP3_S12_1`／`MCTSP3_S16_1`（重複匯出與校準之位元組級決定性輸出）、`MCTSP3_S16_2`（重複 `sample_id` 偵測攔截） |
| 狀態轉換 | 適用 | `MCTSP3_S06_1`／`MCTSP3_S06_2`（解析失敗進入有界重試至恢復成功或 `fail-closed` 終止）、`MCTSP3_S08_1`／`MCTSP3_S08_2`（搜尋迴圈於 System 2 呼叫前後觸發總時限耗盡收斂狀態）、`MCTSP3_S13_1`（私密目錄三態切換至強制公開模式拒寫） |
| 真實入口路徑 | 適用 | `MCTSP3_S04_2`（真實 `build_wheel` 產物由外部子程序匯入驗證）、`MCTSP3_S05_1`（真實本地 `127.0.0.1` `/v1/chat/completions` HTTP 往返）、`MCTSP3_S17_1`／`MCTSP3_S18_1`（真實 `python -m mcts_engine` 子程序執行 `run`、`export`、`calibrate` 全鏈路閉環） |

## 人工例外申請

無。

## 索取清單

無。

## MCTSP3_S01 隨包 JSON Schema 資源載入與儲存庫外獨立運作

```gherkin
Scenario: 結構描述驗證器透過套件隨包資源於儲存庫內外載入全部五份 Schema
  Given 套件內 mcts_engine.schemas 隨包提供五份標準 JSON Schema 資源檔
  When 呼叫端於預設 schema_dir 為空或切換工作目錄至儲存庫外執行結構載入與驗證
  Then 系統透過標準函式庫資源介面零警告載入全部五份 Schema 且保留自訂目錄向後相容
```

| 案例 ID | 描述 | 預期結果 | 類型 | 行為狀態 | 自動化手段 | 資料計畫 |
|---|---|---|---|---|---|---|
| MCTSP3_S01_1 | `schema_check.load_schema` 於 `schema_dir=None` 時透過 `importlib.resources.files("mcts_engine.schemas")` 載入全部 5 份隨包 Schema 並保留顯式 `schema_dir` 相容性 | 5 份 Schema 均成功載入並完成合規資料驗證且執行期零棄用警告；顯式傳入自訂 `schema_dir` 與 `default_schema_dir()` 既有行為維持不變 | 正常 | 新增 | unit | fake（讀取套件內隨包 Schema 資源與 `.scratch/` 自訂 Schema 目錄） |
| MCTSP3_S01_2 | 子程序將工作目錄切換至儲存庫外獨立 `.scratch/` 目錄且不傳入 `schema_dir` 時載入並驗證全部 5 份 Schema | 儲存庫外獨立工作目錄之子程序成功載入全部 5 份隨包 Schema 並通過 `assert_valid` 驗證，子程序結束碼為 `0` | 邊界 | 新增 | integration | fake（於 `.scratch/` 獨立工作目錄啟動子程序執行隨包載入驗證） |

## MCTSP3_S02 隨包 Schema 與根目錄 Schema 雜湊零漂移檢查

```gherkin
Scenario: 驗證套件內隨包 Schema 與儲存庫根目錄權威 Schema 逐位元組一致
  Given 儲存庫根目錄 schemas 與套件目錄 src/mcts_engine/schemas 皆存放結構描述檔
  When 執行檔案集合、實體檔案屬性與 SHA-256 雜湊比對
  Then 兩側皆為相同五份一般實體檔案且雜湊完全一致並能攔截單一位元組漂移
```

| 案例 ID | 描述 | 預期結果 | 類型 | 行為狀態 | 自動化手段 | 資料計畫 |
|---|---|---|---|---|---|---|
| MCTSP3_S02_1 | 比對 `src/mcts_engine/schemas/*.schema.json` 與根目錄 `schemas/*.schema.json` 之檔案集合、非 symlink 一般檔案屬性與逐檔 SHA-256 雜湊 | 兩側精確包含相同 5 份 `.schema.json` 一般實體檔案（無 symlink）且逐檔 SHA-256 完全相等；於暫存副本注入內容差異時能準確檢出漂移 | 邊界 | 新增 | unit | fake（比對儲存庫兩側實體檔案並於 `.scratch/` 模擬單一位元組漂移反例） |

## MCTSP3_S03 搜尋樹快照落盤之 `before_write_hook` 透傳與失敗清理

```gherkin
Scenario: 軌跡儲存庫儲存搜尋樹快照時透傳寫入前回呼並於異常時維持原子清理
  Given 軌跡儲存庫已設定隔離私密目錄並準備有效搜尋樹結構
  When 呼叫 save_tree 與 save_from_tree 並傳入正常或拋出例外之 before_write_hook
  Then 正常回呼精確觸發且回呼失敗時中止落盤、不產生目標檔亦不殘留暫存檔
```

| 案例 ID | 描述 | 預期結果 | 類型 | 行為狀態 | 自動化手段 | 資料計畫 |
|---|---|---|---|---|---|---|
| MCTSP3_S03_1 | `TrajectoryStore.save_tree` 與 `save_from_tree` 將 `before_write_hook` 透傳至私密原子寫入層並於回呼拋錯時清理暫存檔 | 正常回呼於每次寫入時被觸發並成功落盤；回呼拋出例外時原樣向上傳播、目標 `tree-*.json` 不建立且私密目錄零 `.tmp` 殘留 | 正常 | 既有 | unit | fake（於 `.scratch/` 建立隔離私密目錄並注入記錄型與拋錯型 `before_write_hook`） |

## MCTSP3_S04 宣告式封裝同步、離線 wheel 建置與外部解壓載入

```gherkin
Scenario: 雙版本直譯器離線建置內含隨包 Schema 之 wheel 並於儲存庫外獨立目錄載入
  Given 儲存庫同時提供同步之 setup.cfg 與 pyproject.toml 零外部相依封裝宣告
  When 於工作區暫存目錄離線建置 wheel 並解壓至獨立目錄由外部子程序匯入
  Then 雙設定檔元資料零漂移、wheel 內含五份 Schema 且外部子程序確認由解壓路徑成功載入
```

| 案例 ID | 描述 | 預期結果 | 類型 | 行為狀態 | 自動化手段 | 資料計畫 |
|---|---|---|---|---|---|---|
| MCTSP3_S04_1 | 檢核 `setup.cfg` 與 `pyproject.toml` 之套件名稱、版本、`requires-python`、零執行期外部相依與隨包 Schema 規則同步性 | 兩份封裝設定解析後之名稱、版本、Python 版本門檻與 `mcts_engine.schemas` 封裝規則完全一致，且 `dependencies`／`install_requires` 均為空 | 邊界 | 新增 | unit | fake（解析儲存庫 `setup.cfg` 與 `pyproject.toml` 文字設定） |
| MCTSP3_S04_2 | 透過 `setuptools.build_meta.build_wheel` 於 `.scratch/` 離線建置 wheel 並解壓至獨立目錄，以脫離 `src/` 之外部子程序匯入驗證 | 建出之 `.whl` 含 `mcts_engine/schemas/__init__.py` 與全部 5 份 `.schema.json`；外部子程序確認 `mcts_engine.__file__` 位於解壓目錄下並成功載入驗證全部 5 份 Schema | 入口 | 新增 | integration | fake（於 `.scratch/` 執行離線 `build_wheel`、解壓並啟動隔離 `PYTHONPATH` 子程序） |

## MCTSP3_S05 L3 System 2 高溫策略生成器 HTTP 呼叫與結構化候選行動解析

```gherkin
Scenario: 高溫策略生成器透過 HTTP 閘道呼叫本地對話端點並驗證結構化候選行動
  Given 本地 127.0.0.1 啟動 /v1/chat/completions 測試伺服器並配置高溫策略生成器
  When 策略生成器針對當前狀態節點發送請求或遭遇非有限數、重導向與未授權遠端位址
  Then 合規回應解析為不可變候選行動序列且非安全位址、重導向、5xx 與非有限數一律 fail-closed
```

| 案例 ID | 描述 | 預期結果 | 類型 | 行為狀態 | 自動化手段 | 資料計畫 |
|---|---|---|---|---|---|---|
| MCTSP3_S05_1 | 高溫策略生成器（`PolicyGenerator`）經 `HttpChatGateway` 呼叫本地 `127.0.0.1` `/v1/chat/completions` 並將回應解析為候選行動（`Candidate Action`）序列 | 請求載荷含指定 `model`、高溫 `temperature` 與 `messages`，回應經 `validate_candidate_sequence` 驗證回傳不可變 `Candidate` 序列，且 `LocalChatServer.stop()` 後零殘留執行緒 | 正常 | 新增 | API | fake（本地 `127.0.0.1` `LocalChatServer` 回傳合規候選行動 JSON） |
| MCTSP3_S05_2 | `HttpChatGateway` 攔截未啟用 `allow_remote=True` 或非 HTTPS 之遠端網址、HTTP 3xx 重導向、HTTP 5xx 與含 `NaN`／`Infinity` 回應 | 非本機明文 HTTP 或未顯式允許遠端時於連線前拒絕；收到 3xx 重導向、5xx 狀態碼或非有限數 JSON 時嚴格拋出 `ContractViolation` | 錯誤 | 新增 | API | fake（本地 `127.0.0.1` `LocalChatServer` 注入 302、500、非有限數載荷及遠端網址參數測試） |

## MCTSP3_S06 System 2 結構化解析有界重試與單一呼叫共用時限

```gherkin
Scenario: 策略生成器於結構化解析失敗時執行有界重試並受單一呼叫截止時限拘束
  Given 閘道器設定有界重試上限 max_retries 為 1 與單次呼叫總截止時限
  When 伺服器先回傳畸形內容再回傳合規候選行動，或連續畸形與耗盡共用截止時限
  Then 重試上限內可恢復成功，超過重試上限或共用時限耗盡時立即停止並拋出契約違規
```

| 案例 ID | 描述 | 預期結果 | 類型 | 行為狀態 | 自動化手段 | 資料計畫 |
|---|---|---|---|---|---|---|
| MCTSP3_S06_1 | 首次回應內容為畸形 JSON、第 2 次（`max_retries=1` 內）為合規候選行動結構時完成重試並解析成功 | 本地伺服器精確收到 2 次請求，呼叫端成功回傳第 2 次回應解析出之合規 `Candidate` 序列 | 正常 | 新增 | API | fake（本地 `127.0.0.1` `LocalChatServer` 腳本化依序回傳畸形字串與合規 JSON） |
| MCTSP3_S06_2 | 連續畸形回應超過 `max_retries` 或首次嘗試延遲耗盡共用呼叫截止時限時中止後續重試並 `fail-closed` | 總請求次數不超過 `1 + max_retries` 且所有嘗試共用單一截止時限（每次扣除已耗時），超限或時限耗盡立即拋出 `ContractViolation`，絕不回傳部分結果 | 邊界 | 新增 | API | fake（本地 `127.0.0.1` `LocalChatServer` 注入連續畸形回應與可控延遲） |

## MCTSP3_S07 低溫最終執行器與執行期環境變數憑證隔離

```gherkin
Scenario: 低溫最終執行器生成最終產出並確保環境變數憑證不落盤不外洩
  Given 閘道器配置低溫最終執行器與指定環境變數名稱讀取執行期憑證
  When 最終執行器依黃金軌跡請求最終解答或遭遇空白回應與缺失遠端憑證
  Then 合規回應回傳非空解答字串，空白回應與缺憑證立即 fail-closed 且例外與物件字串零憑證洩漏
```

| 案例 ID | 描述 | 預期結果 | 類型 | 行為狀態 | 自動化手段 | 資料計畫 |
|---|---|---|---|---|---|---|
| MCTSP3_S07_1 | 低溫最終執行器（`FinalExecutor`）經 `HttpChatGateway` 提交黃金軌跡（`Golden Trajectory`）脈絡取得非空解答，遇空白或畸形回應時 `fail-closed` | 合規回應時請求具低溫設定並回傳非空字串；當 `choices[0].message.content` 為空字串、純空白或缺漏欄位時拋出 `ContractViolation` | 正常 | 新增 | API | fake（本地 `127.0.0.1` `LocalChatServer` 回傳解答文字與空白內容反例） |
| MCTSP3_S07_2 | 閘道器僅由 `os.environ[api_key_env]` 讀取憑證，遠端目標缺憑證時 `fail-closed`，且憑證字串不出現於 `repr()` 或任何例外訊息 | 環境變數注入時請求標頭正確攜帶憑證；遠端 HTTPS 目標缺環境變數時拋出 `ContractViolation`；閘道器 `repr()` 與所有失敗例外訊息均不含執行期注入之假憑證內容 | 權限 | 新增 | API | fake（以 `patch.dict(os.environ, ...)` 注入執行期拼接之假憑證並檢查請求標頭與例外輸出） |

## MCTSP3_S08 決策引擎納入 System 2 呼叫之總時限扣抵與向後相容

```gherkin
Scenario: 決策引擎於呼叫策略生成器與最終執行器前後強制扣抵整場執行總時限
  Given 決策引擎設定 full_run_max_seconds 總時限並搭配支援或傳統無 timeout 簽章之生成器與執行器
  When 執行搜尋迴圈且於慢思考呼叫前、呼叫期間或呼叫返回後達到總截止時限
  Then 支援 timeout 者收到剩餘秒數上限、超限按契約收斂或拒絕且既有測試替身維持零修改相容
```

| 案例 ID | 描述 | 預期結果 | 類型 | 行為狀態 | 自動化手段 | 資料計畫 |
|---|---|---|---|---|---|---|
| MCTSP3_S08_1 | 決策引擎（`DecisionEngine`）於呼叫策略生成器前後核對 `run_deadline`，並對支援 `timeout` 參數之實作傳入剩餘秒數 | 呼叫前已耗盡時不呼叫生成器並以 `latency_budget_exhausted` 收斂；支援 `timeout` 時傳入 `max(0.0, run_deadline - clock())` 實際限制 `HttpChatGateway` 等待時間；返回後超限亦以 `latency_budget_exhausted` 收斂；無 `timeout` 參數之傳統替身完全相容 | 邊界 | 新增 | integration | fake（可控假時鐘搭配本地 `LocalChatServer` 與傳統無 `timeout` 簽章替身） |
| MCTSP3_S08_2 | 決策引擎於呼叫最終執行器前已耗盡總時限、執行期間逾時或返回後超限時嚴格受 `full_run_max_seconds` 拘束 | 呼叫前預算耗盡時不發送 `FinalExecutor` 請求；執行逾時或返回後超過 `run_deadline` 時依契約收斂或拋出 `ContractViolation`，不放行超限結果 | 錯誤 | 新增 | integration | fake（可控假時鐘搭配延遲回應之 `FinalExecutor` 與本地 `LocalChatServer`） |

## MCTSP3_S09 私密目錄位元組原子寫入底層抽離與防競爭安全防護

```gherkin
Scenario: 私密覆疊層以單一共用原子寫入底層處理位元組與 JSON 落盤並阻擋路徑穿越與符號連結
  Given 私密覆疊層提供共用之 dir_fd 與 O_NOFOLLOW 原子寫入底層函式
  When 寫入 JSONL 位元組資料、觸發四階段測試回呼或遭遇路徑穿越、符號連結與公開模式
  Then 正常寫入原子落盤、回呼拋錯零殘留且所有越界或公開模式寫入均 fail-closed 攔截
```

| 案例 ID | 描述 | 預期結果 | 類型 | 行為狀態 | 自動化手段 | 資料計畫 |
|---|---|---|---|---|---|---|
| MCTSP3_S09_1 | `atomic_write_private_bytes` 與 `atomic_write_private_json` 共用底層安全寫檔邏輯並維持四階段 hook 順序與異常清理 | 成功於私密目錄原子寫入 `.jsonl` 位元組；`before_open_hook`、`before_write_hook`、`before_replace_hook`、`before_commit_hook` 依序觸發，任一回呼拋錯時目標檔不被破壞且零 `.tmp` 殘留 | 正常 | 新增 | unit | fake（於 `.scratch/` 私密目錄寫入 `.jsonl` 位元組並注入四階段回呼驗證） |
| MCTSP3_S09_2 | `atomic_write_private_bytes` 攔截路徑穿越（`..`、絕對路徑）、symlink 目標或中間目錄、強制公開模式與缺失私密目錄 | 均嚴格 `fail-closed` 拋出 `ForcedPublicMode`、`PrivateDirUnavailable` 或契約安全例外，不建立任何目標檔且公開追蹤目錄零寫入 | 權限 | 新增 | unit | fake（於 `.scratch/` 構造路徑穿越、symlink 與公開模式環境變數反例） |

## MCTSP3_S10 L4 Expert Iteration 資料集匯出、Schema 驗證與純 ID 紀錄標示

```gherkin
Scenario: 蒸餾匯出器驗證私密軌跡結構並決定性輸出標明紀錄層級之 Expert Iteration JSONL
  Given 私密目錄存放搜尋軌跡 JSON 與選填搜尋樹快照
  When 執行 Expert Iteration 資料集匯出或輸入違反結構描述之軌跡檔
  Then 合規軌跡決定性輸出黃金軌跡與保留分支序列、無狀態脈絡時標明 id_only 且違規檔案 fail-closed
```

| 案例 ID | 描述 | 預期結果 | 類型 | 行為狀態 | 自動化手段 | 資料計畫 |
|---|---|---|---|---|---|---|
| MCTSP3_S10_1 | `distill.py` 以 `schema_check.assert_valid` 驗證軌跡（及選填搜尋樹）並決定性匯出 Expert Iteration JSONL，無搜尋樹脈絡時標註 `id_only` | 每棵合規樹匯出 `golden_trajectory` 與保留分支序列；缺搜尋樹狀態脈絡時每筆紀錄含 `"record_level": "id_only"` 與 `"has_state_context": false`；同輸入重跑兩次位元組完全一致；不合 Schema 之軌跡拋出 `ContractViolation` | 正常 | 新增 | unit | fake（於 `.scratch/` 私密目錄建立合規與違反 Schema 之軌跡檔案） |

## MCTSP3_S11 L4 DPO 偏好配對匯出與嚴格大於最小勝率差距過濾

```gherkin
Scenario: DPO 匯出器於同一父節點下依嚴格大於門檻配對保留與剪枝分支
  Given 私密軌跡包含同一父狀態節點與不同父狀態節點下不同勝率差距之保留與剪枝分支
  When 以指定非負數 min_margin 執行 DPO 偏好配對匯出或傳入負數門檻
  Then 僅同父節點且勝率差嚴格大於 min_margin 之配對被輸出，等於門檻者排除且負門檻拋錯
```

| 案例 ID | 描述 | 預期結果 | 類型 | 行為狀態 | 自動化手段 | 資料計畫 |
|---|---|---|---|---|---|---|
| MCTSP3_S11_1 | DPO 匯出僅配對同 `parent_node_id` 下之保留與剪枝分支並強制 `chosen_value - rejected_value > min_margin`（等於邊界不收） | 差距嚴格大於 `min_margin` 者輸出配對，差距恰好等於或小於 `min_margin` 與跨父節點組合均被排除；無搜尋樹脈絡時標記 `"record_level": "id_only"` 與 `"has_state_context": false`；`min_margin < 0` 時拋出 `ContractViolation` | 邊界 | 新增 | unit | fake（於 `.scratch/` 私密目錄建構同父節點差距大於、等於、小於門檻及跨父節點軌跡） |

## MCTSP3_S12 顯式任務映射契約與跨任務及跨樹切分零洩漏

```gherkin
Scenario: 資料集匯出強制要求顯式任務映射並以任務雜湊決定性切分訓練與驗證集
  Given 多棵搜尋樹隸屬於數個任務且由 task_by_tree_id 顯式定義歸屬關係
  When 執行 train 與 val 資料集切分或遭遇缺漏、空白與矛盾之任務映射
  Then 同任務多棵樹恆落入同一分割且雙集合任務與樹交集為空，映射異常一律 fail-closed
```

| 案例 ID | 描述 | 預期結果 | 類型 | 行為狀態 | 自動化手段 | 資料計畫 |
|---|---|---|---|---|---|---|
| MCTSP3_S12_1 | 依正規化 `task_id` 之穩定 `sha256` 雜湊切分 `train`／`val`，確保同任務多棵搜尋樹不跨集且雙交集為空 | 同一 `task_id` 下所有 `tree_id` 全數落入同一 `train` 或 `val` 檔案，且匯出之 `train` 與 `val` 在 `task_id` 集合及 `tree_id` 集合之交集均為空 | 正常 | 新增 | unit | fake（於 `.scratch/` 私密目錄建立多任務多樹軌跡與顯式 `task_by_tree_id` 映射） |
| MCTSP3_S12_2 | `task_by_tree_id` 缺少任一受匯出 `tree_id`、映射 `task_id` 為空白字串或同一 `tree_id` 映射矛盾時嚴格 `fail-closed` | 立即拋出 `ContractViolation` 並中止匯出，私密目錄不寫入任何殘缺或未驗證切分之資料集檔案 | 錯誤 | 新增 | unit | fake（注入缺漏 `tree_id`、空白 `task_id` 與矛盾任務映射反例） |

## MCTSP3_S13 蒸餾資料集強制私密目錄落盤與公開模式拒寫

```gherkin
Scenario: 訓練資料集匯出全程受私密目錄三態保護且絕不寫入公開追蹤路徑
  Given 系統透過 KEV_HARNESS_PRIVATE_DIR 環境變數控制私密目錄與公開模式三態
  When 於合規私密模式、強制公開模式或私密目錄缺失狀態下執行資料集匯出
  Then 合規時僅原子落盤於私密目錄，公開或不可用狀態一律拋錯拒寫且追蹤樹零新增檔案
```

| 案例 ID | 描述 | 預期結果 | 類型 | 行為狀態 | 自動化手段 | 資料計畫 |
|---|---|---|---|---|---|---|
| MCTSP3_S13_1 | Expert Iteration 與 DPO 匯出僅經 `overlay.require_private_dir` 與原子寫入落盤至私密目錄，於公開模式或目錄不可用時 `fail-closed` | 私密模式下輸出檔僅存在於私密目錄內，儲存庫公開追蹤目錄與 `public_sample/` 無任何 `.jsonl` 寫入；公開模式或目錄不可用時拋出 `ForcedPublicMode` 或 `PrivateDirUnavailable` 且零檔案落盤 | 權限 | 新增 | integration | fake（切換 `KEV_HARNESS_PRIVATE_DIR` 三態設定並核對私密目錄與儲存庫工作樹） |

## MCTSP3_S14 `kev-harness` 選填動態紅線橋接與離線相容

```gherkin
Scenario: 紅線橋接器以動態載入與顯式根目錄檢查節點層級並區分未安裝與損毀套件
  Given 紅線守衛透過 importlib 動態載入 kevh.redline 並顯式傳遞目標根目錄
  When 檢查 L1、L0、L2 WF-09 與未知節點，或處於未安裝 kevh 與套件內部匯入損毀環境
  Then L1 正常放行、非 L1 轉譯為契約違規，未安裝依設定離線運作而損毀套件嚴格 fail-closed
```

| 案例 ID | 描述 | 預期結果 | 類型 | 行為狀態 | 自動化手段 | 資料計畫 |
|---|---|---|---|---|---|---|
| MCTSP3_S14_1 | `KevhRedlineGuard` 動態載入 `kevh.redline.assert_l1` 並顯式傳入 `repo_root`，放行 L1 並將非 L1 之 `RedlineViolation` 轉譯為 `ContractViolation` | L1 節點通過檢查；L0、L2（`WF-09`）與未知節點均拋出 `ContractViolation`，且顯式使用傳入之 `repo_root` 而不誤判本儲存庫根目錄 | 權限 | 新增 | unit | fake（於 `.scratch/` 自建含 L0、L1、L2 `WF-09` 節點表之假 `kevh` 套件注入 `sys.path`） |
| MCTSP3_S14_2 | 區分頂層未安裝 `kevh`（預設離線相容或強制要求時 `fail-closed`）與已安裝 `kevh` 但內部匯入錯誤（一律 `fail-closed`） | 頂層 `ModuleNotFoundError` 為缺少 `kevh` 時依組態進入離線未啟用模式（必備模式下拋出 `ContractViolation`）；當假 `kevh` 套件內部拋出 `ImportError` 時無論組態均拋出 `ContractViolation` | 錯誤 | 新增 | unit | fake（以 import 攔截器模擬未安裝 `kevh` 並於 `.scratch/` 建立內部損毀之假 `kevh` 套件） |

## MCTSP3_S15 L0 與 L2 紅線節點零下放整合攔截

```gherkin
Scenario: 紅線攔截發生於進入決策引擎前以確保下游雙系統與影子通道零呼叫
  Given 決策執行入口前置串聯紅線守衛並連接計數型快思考評估器、影子評估器與本地慢思考伺服器
  When 分別以 L0、L2 WF-09、未知節點與合規 L1 節點觸發決策執行入口
  Then 非 L1 節點立即拋錯且三個推論通道呼叫次數皆為零，L1 節點則正常完成決策迴圈
```

| 案例 ID | 描述 | 預期結果 | 類型 | 行為狀態 | 自動化手段 | 資料計畫 |
|---|---|---|---|---|---|---|
| MCTSP3_S15_1 | 包裝紅線守衛之執行入口於拒絕 L0、L2（`WF-09`）與未知節點時確保快思考評估器、Shadow 與慢思考閘道呼叫次數皆為 `0` | 非 L1 節點於進入 `DecisionEngine.run` 前拋出 `ContractViolation`，快思考評估器、Shadow 評估器與本地 `LocalChatServer` 收到之請求數均為 `0`；L1 節點正常執行並回傳決策結果 | 權限 | 新增 | integration | fake（`.scratch/` 假 `kevh` 套件搭配計數型假快思考評估器、假 Shadow 與本地 `LocalChatServer`） |

## MCTSP3_S16 Shadow Mode 批次 ECE 校準與人工核准晉升建議報告

```gherkin
Scenario: 離線校準模組結合獨立二元真值計算 ECE 並於人工核准前提下產出私密晉升建議報告
  Given 私密目錄提供影子預測機率紀錄與獨立二元結果真值標籤
  When 執行批次 ECE 校準報告生成或輸入缺漏真值、重複樣本、非二元標籤與空集合
  Then 合規輸入產出含四項安全旗標之決定性私密報告且未核准或超標不予晉升，異常輸入一律 fail-closed
```

| 案例 ID | 描述 | 預期結果 | 類型 | 行為狀態 | 自動化手段 | 資料計畫 |
|---|---|---|---|---|---|---|
| MCTSP3_S16_1 | `calibration.py` 以獨立真值呼叫 `shadow.compute_ece` 與 `ShadowGate.can_promote` 產出私密校準報告並鎖定人工核准門檻 | 報告含樣本數、ECE、門檻（`<= 0.05`）、建議、`human_approved` 與四項 Shadow 安全旗標並經 `overlay` 寫入私密目錄；僅 `ECE <= 0.05` 且 `human_approved=True` 時建議可晉升，未核准或 `ECE > 0.05` 皆不晉升，重跑輸出具決定性 | 正常 | 新增 | unit | fake（於 `.scratch/` 私密目錄提供完全校準、`ECE = 0.05` 邊界與失準之預測及獨立真值資料） |
| MCTSP3_S16_2 | 校準輸入缺漏獨立真值、含重複 `sample_id`、非 `{0, 1}` 標籤、越界或非有限機率、或為空集合時嚴格 `fail-closed` | 一律拋出 `ContractViolation` 並拒絕落盤，絕不由預測機率推導真值標籤 | 錯誤 | 新增 | unit | fake（注入缺真值、重複 `sample_id`、非法標籤 `2`、越界機率 `1.2`／`NaN` 與空集合反例） |

## MCTSP3_S17 `python -m mcts_engine` 統一命令列組合根與錯誤隔離

```gherkin
Scenario: 命令列入口以依賴注入組裝三種子命令並維持固定退出碼與憑證零外洩
  Given 套件提供 python -m mcts_engine 命令列組合根支援 run、export 與 calibrate 子命令
  When 以子程序呼叫各子命令之正常參數、錯誤用法或觸發公開模式、紅線攔截與慢思考逾時
  Then 正常執行回傳 0、用法錯誤回傳 2、契約違規回傳非 0 且標準輸出與錯誤流絕不洩漏憑證
```

| 案例 ID | 描述 | 預期結果 | 類型 | 行為狀態 | 自動化手段 | 資料計畫 |
|---|---|---|---|---|---|---|
| MCTSP3_S17_1 | 子程序呼叫 `python -m mcts_engine` 之 `run`、`export`、`calibrate` 驗證組合根參數解析、退出碼契約與錯誤訊息憑證隔離 | 合規參數執行以結束碼 `0` 完成；無效參數用法以結束碼 `2` 結束；觸發公開模式拒寫、L2 `WF-09` 紅線攔截或 System 2 逾時時以非 `0` 結束且 `stdout`／`stderr` 不含環境變數假憑證字樣 | 入口 | 新增 | integration | fake（以 `subprocess` 執行 CLI 連接本地 `127.0.0.1` `LocalChatServer`、假 `kevh` 與 `.scratch/` 私密目錄） |

## MCTSP3_S18 L1–L4 全鏈路端到端閉環驗證

```gherkin
Scenario: 透過命令列依序串聯雙系統決策落盤、零洩漏資料集匯出與影子批次校準形成完整閉環
  Given 本地啟動慢思考測試伺服器並配置隔離私密目錄、顯式任務映射與獨立校準真值
  When 依序以子程序執行命令列 run、export 與 calibrate 完成端到端工作流
  Then 私密目錄產出合規軌跡、零跨集洩漏之雙格式訓練驗證資料集與校準報告且公開工作樹零污染
```

| 案例 ID | 描述 | 預期結果 | 類型 | 行為狀態 | 自動化手段 | 資料計畫 |
|---|---|---|---|---|---|---|
| MCTSP3_S18_1 | 以 CLI 子程序端到端串聯 `run`（寫入私密軌跡與搜尋樹）→ `export`（產出 Expert Iteration 與 DPO `train`／`val`）→ `calibrate`（產出 ECE 校準報告） | 三步驟子程序皆以結束碼 `0` 完成，私密目錄內軌跡、雙格式 `train`／`val` JSONL 與校準報告均符合結構與零洩漏契約，且儲存庫公開追蹤目錄保持完全乾淨 | 入口 | 新增 | integration | fake（本地 `127.0.0.1` `LocalChatServer`、`.scratch/` 私密目錄與三次 CLI 子程序串聯驗證） |
