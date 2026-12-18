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
