# ADR-007：Shadow Mode 校準放行閘門與秒級手動回滾

## 狀態
已核准（Accepted）

## 背景
將 System 1 `Fast Evaluator` 導入線上決策路徑前，須先於無副作用的影子模式下驗證機率校準度；同時一旦線上出現系統性偏差，維運與引擎控制面須具備在數秒內切斷 L1／System 1 呼叫的能力，以避免錯誤評估持續污染搜尋結果。

## 決策
1. **Shadow Mode 校準放行閘門**：
   - 在 `mode == "shadow"` 下，鎖定 `ECE <= 0.05` 作為校準閘門（對齊 `@kev-harness/config/thresholds.json:1-5` 與 `engine-config.schema.json` 的 `calibration_gate.ece_max`）。
   - Shadow Mode 強制鎖定四個固定安全旗標（對齊 `@kev-harness/src/kevh/shadow/gate.py:57-64` 的 `FIXED_SHADOW_FLAGS`）：`shadow_only: true`、`enables_l1_traffic: false`、`decision_applied: false`、`finding_c_permitted: false`。
   - `ece_max <= 0.05` 達標僅為晉升放行的必要條件，不代表自動放行 L1 流量；正式切換至 `active` 模式須經人工審核確認。
2. **秒級手動回滾（`KEVH_L1_ENABLED=0`）**：
   - 定義秒級回滾為 `<= 5` 秒／下一輪迭代前生效。量測起點為環境變數或控制旗標切換時刻，完成條件為 `system1_calls_after_rollback == 0`。
   - 因單輪 MCTS 迭代延遲預算為 `<= 2` 秒（`2000ms`），於每輪迭代開始前檢查開關（`check_before_each_iteration: true`），最遲於下一輪 `<= 5` 秒內完全停止 System 1 呼叫並切回 `l2_only`、`Heuristic Rules` 或本地端輕量模型。
   - **長駐程序與單次 CLI 區分**：長駐服務不能只依賴啟動時凍結的父 Shell 環境變數，須於每輪迭代前讀取本機回滾控制檔／共享組態，或由外部 supervisor 發送重載信號／重啟程序；單次 CLI 呼叫則於進程啟動時直讀 `KEVH_L1_ENABLED`。
   - **對照 `@kev-harness` 端到端 SLA**：`@kev-harness` 的 `ROLLBACK_SLA_SECONDS = 300.0` 係指含人工維運切換與驗證的 5 分鐘端到端維運 SLA；本 ADR 之 `<= 5` 秒契約專指引擎本體停止發出 System 1 呼叫的反應上限。

## 後果
- Shadow Mode 在校準達標前絕不影響實際決策或放行流量，消除未校準模型提前接管路由的風險。
- 長駐程序與 CLI 皆具備明確的回滾生效路徑與量測條件，確保 5 秒內可切斷異常 System 1 依賴。

## 替代方案
- **僅靠啟動時讀取環境變數且不設每輪檢查**：長駐進程必須等待外部整機重啟才能生效，無法達成 `<= 5` 秒內止血而未採用。
- **ECE 達標即自動切換為 `active`**：省略人工審核直接放行線上流量，存在突發分布偏移風險而未採用。
