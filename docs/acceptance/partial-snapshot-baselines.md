# 驗收規格：MCTS 失敗節點 Partial Snapshot 與同預算四基線離線基準（MCTSSB）

- 主題：於 `src/mcts_engine/engine.py` 與 `src/mcts_engine/__main__.py` 補齊 L2 失敗／超時時之 `last_partial_search_tree_snapshot` 擷取與 `.private/` fail-closed 原子落盤；並於 `scripts/benchmark_baselines.py` 新增決定性離線同預算四基線（Single / Best-of-N / Sequential / MCTS）回歸評測腳本
- ID 前綴：MCTSSB

## 案例展開檢查清單

| 項目 | 是否適用 | 對應情境或不適用原因 |
|---|---|---|
| 正常流程 | 適用 | MCTSSB_S01_1、MCTSSB_S02_1、MCTSSB_S03_1 |
| 輸入邊界值 | 適用 | MCTSSB_S01_1（`PolicyGenerator` 逾時／例外與 `FinalExecutor` 例外均保留已展開節點且不吞例外）、MCTSSB_S02_1（多組預算 `8/16/32` 與固定 `seed=42` 重跑位元組一致） |
| 無效輸入 | 適用 | MCTSSB_S01_2（目標檔案已存在觸發 `O_EXCL` 拒覆寫）、MCTSSB_S02_1（非法 `--budgets`/`--trials` 回傳非零退出碼） |
| 權限不足 | 適用 | MCTSSB_S01_2（強制公開模式 `KEV_HARNESS_PRIVATE_DIR=""` 觸發 fail-closed 拒絕寫入公開目錄且零公開殘留） |
| 外部相依失敗 | 適用 | MCTSSB_S01_1（L2 `PolicyGenerator` / `FinalExecutor` 故障注入時保留既有搜尋樹）、MCTSSB_S01_2（Shadow 通道失敗降級對 L2 樹與 snapshot 零污染） |
| 重複或併發操作 | 適用 | MCTSSB_S02_1（同 `seed` 重跑四基線結果完全決定性一致） |
| 狀態轉換 | 適用 | MCTSSB_S01_1（每次 `engine.run()` 開頭重置 `last_partial_search_tree_snapshot` 為 `None`，異常時僅擷取當次樹狀態並維持原例外拋出） |
| 真實入口路徑 | 適用 | MCTSSB_S01_1、MCTSSB_S01_2（透過 `DecisionEngine` 與 `python -m mcts_engine run --save-search-tree` CLI 驗證）、MCTSSB_S02_1（透過子程序呼叫 `python3 scripts/benchmark_baselines.py --json`） |

## 人工例外申請

無。

## 索取清單

無。全部案例皆使用純 Python 3.9+ 標準函式庫、離線故障注入與現有離線回歸套件，無須外部憑證或付費 LLM API。

## MCTSSB_S01 L2 失敗與超時 Partial Snapshot 保留與私密邊界

```gherkin
Scenario: L2 PolicyGenerator 或 FinalExecutor 失敗時保留已展開搜尋樹快照且嚴守 .private/ 與 Shadow 紅線
  Given 真實 DecisionEngine 與故障注入之 PolicyGenerator / FinalExecutor，以及隔離私密目錄與強制公開模式環境
  When 執行 engine.run() 或 CLI run --save-search-tree 並於第 k 輪或最終執行階段觸發 TimeoutError / RuntimeError / ContractViolation
  Then 原本例外照常拋出（CLI 回傳非零退出碼），engine.last_partial_search_tree_snapshot 完整保留例外前已展開節點並通過 search_tree Schema 驗證；啟用 --save-search-tree 時以 O_EXCL 原子寫入 .private/，強制公開模式 fail-closed 零公開殘留，Shadow 失敗不污染 L2 樹
```

| 案例 ID | 描述 | 預期結果 | 類型 | 行為狀態 | 自動化手段 | 資料計畫 |
|---|---|---|---|---|---|---|
| MCTSSB_S01_1 | 對真實 `DecisionEngine` 注入 `PolicyGenerator` 第 k 輪 `TimeoutError`、`RuntimeError` 與 `FinalExecutor` `RuntimeError`，驗證 `engine.last_partial_search_tree_snapshot` 與 CLI `run --save-search-tree` 行為 | 三種故障情境皆維持原例外拋出（CLI 回傳非零）；`last_partial_search_tree_snapshot` 完整保留故障前 100% 已展開節點並通過 `search_tree` Schema 驗證；CLI 啟用 `--save-search-tree` 時成功寫出私密快照 JSON；下次 `run()` 開頭重置該屬性不殘留舊狀態 | 正常 | 新增 | integration | fake（於 `.scratch/` 隔離暫存目錄以真實 `DecisionEngine` 與故障注入 stub 執行） |
| MCTSSB_S01_2 | 驗證三項紅線：(1) `KEV_HARNESS_PRIVATE_DIR=""` 強制公開模式；(2) 私密目標檔已存在時重複寫入；(3) Shadow Mode 注入連續失敗與降級 | (1) 強制公開模式 fail-closed 拒絕寫入，公開目錄零殘留檔；(2) `O_EXCL` 拒覆寫既有快照檔；(3) Shadow 故障零污染 L2 搜尋樹與 partial snapshot（與純 L2 基準樹完全一致） | 權限 | 新增 | integration | fake（於 `.scratch/` 隔離暫存目錄與 `KEV_HARNESS_PRIVATE_DIR=""` 環境執行） |

## MCTSSB_S02 同預算四基線離線回歸基準腳本

```gherkin
Scenario: 離線執行同預算四基線基準腳本以固定種子比較 Single、Best-of-N、Sequential 與 MCTS
  Given scripts/benchmark_baselines.py（純標準函式庫、l2_only 隔離、零外部 API 呼叫）
  When 以相同 seed 與多組預算（如 8,16,32）執行 python3 scripts/benchmark_baselines.py --json
  Then 輸出決定性 mcts-baseline-bench/1 JSON，涵蓋 unimodal、shallow_trap、deep_multistep 三地形與四基線統計，重跑兩次位元組一致，且明確標記 l2_only_isolation=true 與 zero_l1_calls=true；非法參數回傳非零退出碼
```

| 案例 ID | 描述 | 預期結果 | 類型 | 行為狀態 | 自動化手段 | 資料計畫 |
|---|---|---|---|---|---|---|
| MCTSSB_S02_1 | 以子程序執行 `python3 scripts/benchmark_baselines.py --seed 42 --budgets 8,16 --trials 5 --json` 兩次，並測試非法參數（如 `--trials 0` 或 `--budgets 0`） | 兩次正常執行皆回傳 exit `0` 且 JSON 輸出完全一致；包含 `schema_version="mcts-baseline-bench/1"`、三地形 × 四基線指標（`mean_best_score`/`win_rate`/`mean_convergence_step`/`mean_budget_used`）及 `l2_only_isolation=true`、`zero_l1_calls=true`；非法參數回傳非零退出碼 | 入口 | 新增 | integration | fake（以子程序執行純標準函式庫離線基準腳本，不寫入正式目錄） |

## MCTSSB_S03 既有測試套件與架構守護回歸

```gherkin
Scenario: 新增 partial snapshot 與離線基準腳本不破壞既有單元測試與架構契約檢查
  Given 已整合上述變更的 mcts-dual-system 工作樹
  When 執行既有全套單元測試與 scripts/verify_arch.py --all
  Then 全套既有測試與架構邊界檢查全數通過（exit 0）
```

| 案例 ID | 描述 | 預期結果 | 類型 | 行為狀態 | 自動化手段 | 資料計畫 |
|---|---|---|---|---|---|---|
| MCTSSB_S03_1 | 執行 `python3 -m unittest discover -s tests -v` 與 `python3 scripts/verify_arch.py --all` | 兩者皆回傳 exit `0`，既有測試與架構邊界檢查無任何失敗或退化 | 正常 | 既有 | integration | fake（於本 repo 工作目錄執行既有離線測試與架構檢查） |
