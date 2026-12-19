Feature: 動態剪枝與 Choice Top-K 候選保留

  @core:pruning-topk
  Scenario: 使用 Choice 原語對候選行動執行 Top-K 動態剪枝
    Given 決策引擎 (Decision Engine) 透過節點選擇 (Node Selection) 選出待擴展的狀態節點 (State Node)
    And 策略生成器 (Policy Generator) 透過行動擴展 (Action Expansion) 為搜尋樹 (Search Tree) 產生 5 個候選行動 (Candidate Action)
    And 上下文組裝器 (Context Assembler) 已將無狀態文字快照與領域規則完整注入請求
    When 快思考評估器 (Fast Evaluator) 使用 kev-0.8b 執行 Choice 原語進行動態剪枝 (Dynamic Pruning)
    Then 系統依機率排序保留 Top-K 個候選行動並執行動態剪枝 (Dynamic Pruning)
    And 其餘未入選的候選行動狀態節點標記為 pruned

  Scenario Outline: 不同部署模型在各候選數量與 K 值組合下的決定性 Top-K 保留
    Given 策略生成器 (Policy Generator) 為狀態節點 (State Node) 產生 <candidate_count> 個候選行動 (Candidate Action) 且設定 Top-K 為 <top_k>
    When 快思考評估器 (Fast Evaluator) 使用 <model_id> 執行 Choice 原語評估候選行動機率
    Then 系統保留 <kept_count> 個候選行動並在機率平手時依候選索引決定性裁決

    Examples:
      | model_id          | candidate_count | top_k | kept_count |
      | kev-0.8b          | 2               | 3     | 2          |
      | kev-4b            | 3               | 5     | 3          |
      | laya-multilingual | 4               | 3     | 3          |
