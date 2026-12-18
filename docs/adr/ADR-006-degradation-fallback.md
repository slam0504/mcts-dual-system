# ADR-006：System 1 逾時與異常降級容錯策略

## 狀態
已核准（Accepted）

## 背景
System 1 `Fast Evaluator` 透過非同步推論通道（70–500ms）提供 `Choice`、`Noul` 與 `Score`。在實機網路抖動、模型服務負載過載、或上游回傳異常／非預期邊界值時，若主搜尋迴圈原地阻塞或直接中止整次決策，將破壞單輪 `<= 2` 秒預算與整體服務可用性。

## 決策
當 System 1 `Fast Evaluator` 發生逾時、服務不可用、回傳異常或觸及 Adapter `fail-closed` 拒絕條件時，引擎不得無上限重試，而必須自動降級並切換至以下雙重備援策略（對齊 [engine-config.schema.json](../../schemas/engine-config.schema.json) 的 `fallback.strategy` 列舉）：
1. **`Heuristic Rules`（`heuristic_rules`）**：採用純本地、確定性規則啟發式計算（如領域限制檢查、字串匹配與特徵加權分數）替代 `Choice`、`Noul` 或 `Score` 之當輪評估輸出，確保零網路依賴下搜尋仍可維持於 2 秒單輪預算內推進。
2. **本地端輕量模型（`local_lightweight_model`）**：於設定允許且本機資源就緒時，切換至本地端部署之輕量評估模型承接評估請求，避免因遠端通道失效而全面退化為純隨機搜尋。

上述降級狀態須記錄於當輪遙測事件，且不影響 L2 `Tree Manager` 的 UCB1 樹狀演算與 `Backpropagation` 結構。

## 後果
- 單輪 System 1 異常不會演變為全決策失敗，維持 30 輪 45–60 秒總預算的穩定性。
- 降級後的評估品質可能略低於完整 System 1 模型，但可確保領域硬約束檢查與基本搜索收斂不中斷。

## 替代方案
- **直接終止並回傳失敗（Fail-fast Abort）**：一旦 `Fast Evaluator` 逾時即拋出例外中止整個 MCTS 流程；因線上可用性過低而未採用。
- **回退由 System 2 慢思考全面代行 `Score` 與 `Noul`**：讓 `Policy Generator` 同時逐一打分；因延遲遠超單輪 2 秒上限而未採用。
