# ADR-003：搜尋控制層純演算法與預算管理

## 狀態
已核准（Accepted）

## 背景
MCTS 搜尋迴圈負責在有限時間與迭代次數內平衡探索（Exploration）與利用（Exploitation）。若搜尋樹維護、選擇準則或收斂判定夾雜不可預測的 AI 推論副作用或隱式狀態，將使搜尋過程無法進行決定性單元測試與預算驗證。

## 決策
1. **純演算法 `Tree Manager`**：L2 搜尋控制層之 `Decision Engine` 委由純演算法、零 AI 依賴的 `Tree Manager` 維護 `Search Tree` 與 `State Node` 拓撲（對齊 [search-tree.schema.json](../../schemas/search-tree.schema.json)）。
2. **UCB1 `Node Selection`**：節點選擇嚴格採用標準 UCB1 公式計算探索權重（常數 `ucb1_c >= 0` 由 `engine-config.search.ucb1_c` 注入），依 `visits` 與 `value_sum` 決定下一擴展目標。
3. **顯式狀態與預算控制**：
   - 每個 `State Node` 僅允許四種合法生命週期狀態：`open`、`expanded`、`pruned`、`terminal`。
   - 搜尋迴圈嚴格受 `search.max_iterations`（預設 30 輪）與 `search.top_k` 限制；每次迴圈結束執行 `Backpropagation` 更新父鏈統計，最終依造訪與平均價值收斂產出 `Golden Trajectory`。

## 後果
- L2 `Tree Manager` 可在完全離線、無模型依賴的環境下透過合成測試樹驗證拓撲正確性、UCB1 選擇順序與預算中止條件。
- 每次迭代皆可序列化為符合 `search-tree.schema.json` 的快照，供除錯與 L4 DPO 上下文關聯。

## 替代方案
- **由 LLM 直接決定搜尋方向與終止時機**：讓 System 2 模型於每步提示詞內自行挑選下一展開節點；因計算成本高、容易陷入局部迴圈且缺乏數學收斂保證而未採用。
- **固定深度廣度優先搜尋（BFS）**：不計價值回饋盲目展開所有子節點；在有限時間內無法深入高勝率分支而未採用。
