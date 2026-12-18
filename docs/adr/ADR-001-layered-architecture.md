# ADR-001：四層分層架構邊界（L1–L4）

## 狀態
已核准（Accepted）

## 背景
MCTS 雙系統決策引擎需同時協調提示詞與規則組裝、純演算法搜尋樹控制、異質雙系統推論呼叫（System 2 慢思考與 System 1 快思考），以及決策軌跡之私密儲存與訓練蒸餾。若將搜尋控制、模型呼叫與資料落盤混雜於單一模組，將導致切換底層模型或演進搜尋策略時產生高度耦合與回歸風險。

## 決策
本架構採用 L1 至 L4 嚴格四層分層架構，並強制定義單向呼叫與介面契約：
1. **L1 介面與上下文層（Interface & Context Layer）**：由 `Context Assembler` 與 `State Builder` 組成，負責將外部請求、領域規則、約束條件與檢索資料組裝為獨立的無狀態文字快照，不直接接觸搜尋樹狀態或模型連線細節。
2. **L2 搜尋控制層（MCTS Orchestration Layer）**：由 `Decision Engine` 與純演算法 `Tree Manager` 組成，維護 `Search Tree` 與 `State Node` 拓撲、執行 UCB1 `Node Selection`、控管迭代預算與 `Backpropagation`，並透過抽象介面呼叫推論層。
3. **L3 雙系統推論層（Dual-Process Inference Layer）**：封裝 System 2（`Policy Generator` 與 `Final Executor`）與 System 1（`Fast Evaluator` 經由 Gateway Adapter 對接 `KevClient`），僅向 L2 回傳結構化行動、機率、早停判定與分數。
4. **L4 軌跡紀錄與演進層（Telemetry & Distillation Layer）**：由 `Trajectory Logger` 與 `Trajectory Store` 組成，唯讀接收搜尋結束之 `Chosen`、`Rejected` 與 `Golden Trajectory` 資料並寫入私密儲存，不反向干預單輪推論。

## 後果
- 搜尋控制層（L2）可在不更動演算法核心的情況下獨立抽換或降級 L3 的 System 1 模型。
- 上下文組裝（L1）與軌跡蒸餾（L4）得以獨立演進並建立自動化邊界檢查。
- 層間資料交換須維護明確的 Schema 契約（見 `schemas/*.schema.json`），增加少量序列化與驗證成本以換取可維護性。

## 替代方案
- **單體式推論迴圈**：將提示組裝、MCTS 邏輯與模型 HTTP 呼叫寫於同一腳本；因耦合過高且無法獨立測試搜尋控制與降級策略而未採用。
- **事件匯流排全非同步架構**：各層透過非同步訊息佇列解耦；因單輪延遲預算須控制在 `<= 2` 秒內，額外序列排隊開銷過高而未採用。
