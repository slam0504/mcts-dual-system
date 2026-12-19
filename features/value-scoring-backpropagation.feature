Feature: 價值打分、反向傳播與黃金軌跡收斂

  @core:score-backprop-golden
  Scenario: 存活狀態節點完成 Score 打分後進行反向傳播並收斂為黃金軌跡
    Given 存活的狀態節點 (State Node) 已通過早停檢查且結果為 continue
    And 單輪延遲預算上限為 2000 毫秒且整趟搜尋預算上限為 60 秒
    When 快思考評估器 (Fast Evaluator) 使用 kev-4b 執行 Score 價值打分 (Value Scoring) 回傳 1 至 10 分數
    Then 決策引擎 (Decision Engine) 沿搜尋樹 (Search Tree) 父鏈向上執行反向傳播 (Backpropagation)
    And 在搜尋收斂後產出最高勝率路徑作為黃金軌跡 (Golden Trajectory) 交由最終執行器 (Final Executor) 執行

  Scenario: Score 超出 1 至 10 合法範圍時於邊界 fail-closed 拒絕並觸發降級
    Given 快思考評估器 (Fast Evaluator) 使用 kev-0.8b 執行價值打分 (Value Scoring / Score)
    When Adapter 邊界收到小於 1 或大於 10 的異常分數回應
    Then Adapter 拒絕該無效分數並觸發降級機制
