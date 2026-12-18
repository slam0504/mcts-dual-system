# Local Overlay 私密隔離與秒級回滾規範

本文件規範 MCTS 雙系統決策引擎的公開／私密資料邊界（Local Overlay）與執行期秒級安全回滾機制，對齊 [ADR-007](adr/ADR-007-shadow-mode-rollback.md) 與 [ADR-008](adr/ADR-008-trajectory-local-overlay.md)。

## 1. Local Overlay 與 `KEV_HARNESS_PRIVATE_DIR` 三態解析

L4 `Trajectory Logger` 將包含 `Chosen` 與 `Rejected` 分支的結構化軌跡寫入私密儲存空間（見 [trajectory.schema.json](../schemas/trajectory.schema.json) 與 [engine-config.schema.json](../schemas/engine-config.schema.json) 的 `overlay` 區段）。執行期依據環境變數 `KEV_HARNESS_PRIVATE_DIR` 進行三態解析：

| 環境變數狀態 | 解析目標路徑 | 行為與安全邊界 |
|---|---|---|
| 已設定為非空路徑 | 先執行 `strip()` 去除前後空白後解析；若為相對路徑，以儲存庫根目錄為基準解析為私密儲存根路徑 | 執行期實際讀寫須受系統層權限控管；若目標不可用或不可寫入，採 `fail-closed` |
| 未設定（Unset） | 預設解析為 `<repo>/.private/` | `.private/` 已納入 `.gitignore` 排除清單，嚴禁進入 Git 追蹤表面 |
| 設定為空字串 `""` 或純空白字串 | `strip()` 後視同空字串 `""`，強制公開模式（無私密目錄可用） | 採 `fail-closed`：真實軌跡拒絕落盤並明確報錯 |

上述 `strip()`、純空白強制公開與相對路徑以儲存庫根目錄解析之規則，對齊 `@kev-harness/src/kevh/overlay.py:48-59`。

### fail-closed 與 `public_sample` 隔離鐵律
- 當 `KEV_HARNESS_PRIVATE_DIR=""` 或 `.private/` 私密目錄不可用（未掛載、權限不足、路徑無效）時，必須採 `fail-closed`：真實軌跡只能不落盤或明確報錯。
- 嚴禁將真實軌跡降級寫入 `public_sample` 或任何公開追蹤目錄。
- `public_sample` 僅供人工去識別化的合成範例（對應 Schema 條件：`storage_mode == "public_sample"` 時強制 `synthetic == true`）。

## 2. Shadow Mode 校準閘門與放行護欄

在上線切換至 `active` 流量前，System 1 必須通過 Shadow Mode 評估：
- **校準指標閘門**：`calibration_gate.ece_max` 須滿足 `ECE <= 0.05`（對齊 `@kev-harness/config/thresholds.json:1-5`）。
- **固定安全旗標**：在 `shadow` 模式下強制鎖定四個固定安全旗標（對齊 `@kev-harness/src/kevh/shadow/gate.py:57-64` 的 `FIXED_SHADOW_FLAGS` 與 [engine-config.schema.json](../schemas/engine-config.schema.json)）：
  - `shadow_only = true`
  - `enables_l1_traffic = false`
  - `decision_applied = false`
  - `finding_c_permitted = false`
- **晉升必要條件非自動放行**：`ECE <= 0.05` 達標僅為晉升放行的必要條件，不代表自動放行 L1 流量；切換至 `active` 模式必須經人工審核確認後方可手動執行。

## 3. `KEVH_L1_ENABLED=0` 秒級回滾機制

當線上發現 System 1 行為異常或須立即切回純 System 2（`l2_only`）與備援策略時，透過 `KEVH_L1_ENABLED=0` 執行秒級回滾：

- **生效時限與量測基準**：回滾須於 `<= 5` 秒（下一輪迭代前）生效，量測起點為環境變數或控制旗標切換時刻，完成條件為 `system1_calls_after_rollback == 0`。因單輪 MCTS 迭代延遲預算為 `<= 2` 秒（`2000ms`），於每輪迭代開始前檢查開關即可確保最遲於下一輪 `<= 5` 秒內停止所有 System 1 呼叫。
- **長駐服務與單次 CLI 之差異**：
  - **長駐服務（Daemon / Worker）**：無法僅依賴啟動時凍結的父 Shell 環境變數，須於每輪迭代前讀取本機回滾控制檔或共享組態狀態，或由外部 supervisor 發送重載信號／重啟程序以同步 `KEVH_L1_ENABLED=0`。
  - **單次 CLI 呼叫**：於進程啟動時直接讀取 `KEVH_L1_ENABLED` 環境變數，若為 `0` 則直接停用 `Fast Evaluator` 並切換至 `l2_only`、`Heuristic Rules` 或本地端輕量模型。
- **對照 `@kev-harness` 端到端 SLA**：`@kev-harness` 定義之 `ROLLBACK_SLA_SECONDS = 300.0` 代表含人工維運切換、發布與驗證流程在內的 5 分鐘端到端維運 SLA；本系統之 `<= 5` 秒規範則約束引擎程式本身在旗標切換後停止發出 System 1 呼叫的反應上限。
