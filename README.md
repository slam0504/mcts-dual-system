# Dual-System MCTS Decision Engine — 架構與可執行規格包

本儲存庫為 **MCTS 雙系統決策引擎（Dual-System MCTS Decision Engine）** 之架構文件與可執行規格驗證包，旨在將 System 2（慢思考生成與收斂）與 System 1（快思考平行剪枝、早停與打分）的協作機制、雙向 Adapter 契約、延遲與降級預算、Shadow Mode 校準閘門與 Local Overlay 私密邊界，沉澱為離線可重複驗證的單一真實來源。

## 目錄結構與文件導覽

### 核心架構與邊界文件
- [共同語言與術語表](docs/glossary.md)：15 個標準中英文術語定義、`Jev AI` 抽象概念與三個實體模型映射表。
- [系統架構總覽](docs/architecture.md)：L1–L4 四層分層、System 1 Adapter 雙向映射契約、NFR 延遲預算、Shadow Mode 校準閘門、降級與回滾，以及 Mermaid 結構／互動／狀態圖。
- [Local Overlay 與秒級回滾規範](docs/overlay-and-rollback.md)：`KEV_HARNESS_PRIVATE_DIR` 三態解析、`.private/` 隔離、fail-closed 原則與 `KEVH_L1_ENABLED=0` 回滾機制。

### 架構決策紀錄（ADR）
- [ADR-001：四層分層架構邊界](docs/adr/ADR-001-layered-architecture.md)
- [ADR-002：雙系統分工、`Jev AI` 抽象命名與 L1 無狀態快照注入](docs/adr/ADR-002-dual-system-naming.md)
- [ADR-003：搜尋控制層純演算法與預算管理](docs/adr/ADR-003-pure-search-control.md)
- [ADR-004：平行評估次序（`Choice` → `Noul` → `Score`）](docs/adr/ADR-004-parallel-evaluation-order.md)
- [ADR-005：單輪與全決策延遲預算](docs/adr/ADR-005-latency-budget.md)
- [ADR-006：System 1 逾時與異常降級容錯](docs/adr/ADR-006-degradation-fallback.md)
- [ADR-007：Shadow Mode 校準放行閘門與秒級手動回滾](docs/adr/ADR-007-shadow-mode-rollback.md)
- [ADR-008：L4 `Trajectory Store` 與 Local Overlay fail-closed 隔離](docs/adr/ADR-008-trajectory-local-overlay.md)
- [ADR-009：System 1 Gateway Adapter 契約與 `Noul` 雙命題判定順序](docs/adr/ADR-009-system1-gateway-adapter.md)
- [ADR-010：公開邊界與零相依離線驗證策略](docs/adr/ADR-010-public-boundary-verification.md)

### 契約 Schema 與組態基準
- [System 1 請求契約](schemas/system1-request.schema.json)
- [System 1 回應契約](schemas/system1-response.schema.json)
- [搜尋樹快照契約](schemas/search-tree.schema.json)
- [軌跡紀錄與 DPO / Expert Iteration 契約](schemas/trajectory.schema.json)
- [引擎組態與閘門契約](schemas/engine-config.schema.json)
- [共同語言與禁用詞庫](config/terms.json)
- [公開邊界與機密掃描規則](config/public_boundary.json)

### 行為規格、測試夾具與驗證工具（相對路徑）
- `features/*.feature`：涵蓋 9 個核心標籤的 Gherkin BDD 行為規格。
- `fixtures/manifest.json` 與 `fixtures/<schema>/`：覆蓋各 Schema 之正例與預期失敗關鍵字反例。
- `scripts/verify_arch.py` 與 `scripts/archcheck/`：零第三方套件依賴（僅 Python 3.9+ 標準函式庫）之架構驗證器。
- `tests/`：單元測試、變異測試與 CLI 整合測試。

## `Jev AI` 抽象概念說明

`Jev AI` 在本架構中僅作為 **System 1 快思考模型的抽象概念詞**，用以說明低延遲平行評估通道之角色定位。為確保架構治理與實作設定一致：
- **允許出現範圍**：僅限 `README.md`、`docs/**` 與 `config/terms.json`。
- **實體模型映射**：所有落地組態（如 `engine-config.schema.json`）、Adapter 契約（`system1-request.schema.json`、`system1-response.schema.json`）、測試夾具與執行期請求一律映射並指定以下三個具體安裝模型之一：`kev-0.8b`、`kev-4b`、`laya-multilingual`。

## 自動化驗收指令（AC-1 ～ AC-4）

執行下列指令皆須搭配 `PYTHONDONTWRITEBYTECODE=1`，且僅依賴 Python 3.9+ 標準函式庫離線運行：

- **AC-1（文件、術語表、ADR 與 Mermaid 驗證）**：
  ```sh
  PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_arch.py --check-docs
  ```
- **AC-2（Gherkin BDD 行為規格與 9 個核心標籤驗證）**：
  ```sh
  PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_arch.py --check-features
  ```
- **AC-3（5 份 JSON Schema 與 `fixtures/manifest.json` 契約驗證）**：
  ```sh
  PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_arch.py --check-schemas
  ```
- **AC-4（公開邊界、Mermaid 語法、`tests/` 完整單元測試與全套驗證）**：
  ```sh
  PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v && PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_arch.py --all
  ```
- **公開邊界子檢查（單獨執行邊界檢查器時使用）**：
  ```sh
  PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_arch.py --check-boundary
  ```

## 套件包裝、隨包 Schema 與離線建置

本專案以零第三方相依（`dependencies = []`）包裝為 `mcts_engine` 套件，由 [pyproject.toml](pyproject.toml) 與 [setup.cfg](setup.cfg) 共同宣告套件中繼資料與 `src` 目錄探索規則：
- **隨包 Schema（`mcts_engine.schemas`）**：5 份契約 Schema 已納入套件資源 `mcts_engine.schemas`（`*.json`），即使於儲存庫外透過 wheel 安裝匯入，亦可離線載入與驗證且與根目錄 `schemas/` 維持位元組零漂移。
- **零相依離線 wheel 建置**：僅依賴標準建置介面（`setuptools.build_meta`）即可在無網路環境下打包 wheel，不引入任何外部執行期套件依賴。

## 統一命令列入口（`python -m mcts_engine`）

套件提供統一命令列組合根 `python -m mcts_engine`，採依賴注入組裝決策引擎、System 1／System 2 通道、軌跡保存、訓練資料集匯出與 Shadow Mode 批次校準。

### 子命令用法
- **`run`**：執行單次有界 MCTS 雙系統決策並可將軌跡與搜尋樹快照寫入私密目錄：
  ```sh
  PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m mcts_engine run \
    --goal "完成指定任務" \
    --system1 fake \
    --system2-url http://127.0.0.1:8000 \
    --tree-id tree-main \
    --save-search-tree
  ```
  - 支援 `--system1 fake`（內建離線 `FakeFastEvaluator`）或 `--system1 http --system1-url <url>`（`HttpSystemOneTransport`）。
  - 選填 `--config` 載入 `engine-config` JSON；選填 `--node-id`、`--kevh-root`、`--kevh-registry` 與 `--require-kevh` 於推論前執行 `kevh` 紅線層級檢核；預設寫入私密軌跡（可用 `--no-save-trajectory` 停用）。
  - 選填 `--promotion-report <path>`：載入由 `calibrate` 產出的校準晉升報告 JSON（支援頂層欄位或 `report` 巢狀格式）。當 `--config` 將 `shadow_mode.mode` 設為 `"active"` 時為**強制必填（fail-closed）**，引擎會透過 `ShadowGate.assert_active_promotion()` 驗證 `sample_count >= 1`、`human_approved == true`、`ece <= ece_max` 及 `can_promote`／`recommendation` 一致性，缺少、格式錯誤或未達門檻一律拋出 `ContractViolation` 並以 exit `1` 中止（`shadow` 與 `l2_only` 模式不受影響）。
  - 選填雙層唯讀記憶載入（固定先 RAG 後 AC）：`--memory-rag`、`--memory-ac`、`--rag-root`、`--rag-db`、`--rag-project`、`--ac-root`、`--ac-python`、`--ac-config-dir`、`--ac-local-config`、`--ac-cwd`、`--memory-query`（預設取 `--goal`）、`--memory-timeout`（預設 `10.0` 秒，須為正有限數）、`--require-memory`。啟用時（顯式 CLI 旗標或設定非空對應環境變數）將手動規則置於最前並附加記憶結果，於輸出 JSON 附帶 `memory_context` 摘要；未啟用任何記憶旗標或環境變數時不執行載入亦不輸出 `memory_context`。預設採軟降級（記錄 `warnings` 繼續推演），加上 `--require-memory` 時任一啟用層失敗即 fail-closed 退出；若參數觸犯寫入關鍵字或 `..` 路徑穿越護欄，一律以 `ContractViolation` 中止。
- **`export`**：依顯式 `--task-map`（`tree_id` 對應 `task_id`）匯出 `expert_train.jsonl`、`expert_val.jsonl`、`dpo_train.jsonl` 與 `dpo_val.jsonl` 至私密目錄：
  ```sh
  PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m mcts_engine export \
    --trajectories .private/trajectory-tree-main.json \
    --task-map .private/task-map.json \
    --kind both \
    --min-margin 0.0
  ```
- **`calibrate`**：以影子觀測紀錄與獨立二元結果真值計算 ECE 並寫入私密晉升建議報告：
  ```sh
  PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m mcts_engine calibrate \
    --observations .private/observations.jsonl \
    --labels .private/labels.json \
    --human-approved
  ```

### 退出碼契約
- **`0`**：正常完成，並於標準輸出印出結構化 JSON 摘要。
- **`2`**：命令列參數用法錯誤（例如缺少必要子命令或旗標、未知選項，或 `--system1 http` 未搭配 `--system1-url`）。
- **非 `0`（`1`）**：契約違規、組態錯誤、強制公開模式／私密目錄不可用（`fail-closed`）、紅線層級攔截或執行期逾時／異常；所有標準輸出與標準錯誤輸出均會遮罩憑證內容。

## 環境變數與私密邊界

- `KEV_HARNESS_PRIVATE_DIR`：控制 Local Overlay 私密目錄路徑（未設定時預設使用儲存庫內未追蹤之 `.private/`，設定為空字串或空白時進入強制公開模式並拒絕寫入私密資料）。
- `MCTS_SYSTEM2_API_KEY`：System 2 HTTP 通道預設讀取之環境變數名稱（亦可用 `--api-key-env` 指定其他變數名稱）；請透過執行期環境注入，切勿將憑證字面量寫入追蹤檔案。
- `KEVH_L1_ENABLED`：System 1 秒級回滾開關環境變數，設為停用值時將立即中止 L1 流量並退回純本地保護策略。
- `WORKFLOW_RAG_HARNESS_ROOT`、`WORKFLOW_RAG_DB`、`WORKFLOW_AC_ROOT`、`WORKFLOW_AC_PYTHON`、`WORKFLOW_AC_CONFIG_DIR`、`WORKFLOW_AC_LOCAL_CONFIG`：雙層唯讀記憶載入器之環境變數；任一變數存在且非空時會自動啟用對應記憶層（RAG 或 AC）並填入預設路徑，顯式 CLI 旗標與參數仍優先覆寫環境變數。

## 純識別碼匯出紀錄之用途限制

當 `export` 未搭配 `--search-trees` 關聯完整搜尋樹狀態快照時，每筆輸出紀錄均會標記 `"record_level": "id_only"` 與 `"has_state_context": false`（並附帶 `usage_notice`）：此類純識別碼紀錄僅供識別碼層級追溯與離線配對，下游進行文字級模型微調前必須先關聯完整狀態脈絡。
