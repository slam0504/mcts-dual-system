# ADR-004：平行評估次序（`Choice` → `Noul` → `Score`）

## 狀態
已核准（Accepted）

## 背景
當 `Policy Generator` 透過 `Action Expansion` 為單一 `State Node` 產出 `M` 個 `Candidate Action` 後，若對全部 `M` 個候選逐一串列呼叫 `Early Stopping` 與 `Value Scoring`，單輪總延遲將線性膨脹並突破 2 秒預算；反之，若在未檢驗合規與目標達成前即全面執行 `Value Scoring`，則會浪費算力於已違規或已達標分支。

## 決策
單輪 MCTS 評估強制依以下三階段有向順序執行，且後兩階段皆採跨節點非同步平行呼叫：
1. **階段一：`Dynamic Pruning`（`Choice`）**：對當次擴展之 `M` 個 `Candidate Action` 呼叫一次 `Choice`，依機率降序保留前 `min(M, K)` 個 Top-K 候選並將其餘分支標記為淘汰（`Rejected`）。
2. **階段二：跨節點非同步平行 `Early Stopping`（`Noul`）**：僅對保留的 Top-K 子節點同時發起平行 `Noul` 呼叫，每個節點同時評估合規可行性（`q_viability`）與目標達成（`q_goal`）兩項正向命題；凡判定為 `constraint_violated`（`0` 分）或 `goal_reached`（滿分）者立即標記為 `terminal` 並執行 `Backpropagation`。
3. **階段三：存活節點平行 `Value Scoring`（`Score`）**：僅對未觸發終止的存活子節點（`outcome == "continue"`）平行呼叫 `Score`（`[1, 10]` 標尺），隨後匯總分數執行 `Backpropagation`。

## 後果
- 將單輪計算量從 `O(M)` 次完整評分壓縮為 `1` 次 `Choice` ＋ 平行 `Noul` ＋ 僅對存活節點的平行 `Score`，使單輪能穩定落於 `<= 2` 秒預算內。
- 避免對違規或已達標節點重複執行無效打分，同時保證合規未達標節點必經 `Score` 提供連續價值訊號。

## 替代方案
- **先平行 `Score` 再 `Noul` 早停**：所有 Top-K 節點皆先打分再檢查終止條件；因違規分支仍消耗打分通道配額且分數會被 `0` 分覆寫，效率較差而未採用。
- **全體候選同步循序評估**：逐一等待每個節點完成所有原語；延遲過高且無法滿足單輪 `<= 2` 秒 SLA 而未採用。
