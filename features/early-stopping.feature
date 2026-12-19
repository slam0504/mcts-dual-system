Feature: Noul 雙命題早停檢查與跳過價值打分契約

  @core:early-stop-constraint-violated
  Scenario: 合規可行性低於門檻時優先判定 constraint_violated 並跳過價值打分
    Given 引擎設定 Early Stopping 門檻為 viability_fail_threshold 0.10 與 goal_reached_threshold 0.95
    And 快思考評估器 (Fast Evaluator) 使用 kev-4b 對狀態節點執行早停檢查 (Early Stopping / Noul) 雙命題評估
    When Noul 回傳合規可行性機率 viability_probability 為 0.04 低於門檻 0.10 且目標達成機率 goal_probability 為 0.98 並判定為 constraint_violated
    Then 系統立即標記該狀態節點為終止並跳過 Value Scoring (價值打分 / Score)
    And 對該節點以 0 分執行反向傳播 (Backpropagation)

  @core:early-stop-goal-reached
  Scenario: 合規可行性通過且目標達成機率高於門檻時判定 goal_reached 並跳過價值打分
    Given 引擎設定 Early Stopping 門檻為 viability_fail_threshold 0.10 與 goal_reached_threshold 0.95
    And 快思考評估器 (Fast Evaluator) 使用 laya-multilingual 對狀態節點執行早停檢查 (Early Stopping / Noul) 雙命題評估
    When Noul 回傳合規可行性機率 viability_probability 為 0.96 通過門檻且達標機率 goal_probability 為 0.97 高於門檻 0.95 並判定為 goal_reached
    Then 系統判定早停達標並跳過 Value Scoring (價值打分 / Score)
    And 對該節點以滿分執行反向傳播 (Backpropagation)

  @core:early-stop-compliant-continue
  Scenario: 合規可行性通過但尚未達標時回傳 continue 並繼續執行價值打分
    Given 引擎設定 Early Stopping 門檻為 viability_fail_threshold 0.10 與 goal_reached_threshold 0.95
    And 快思考評估器 (Fast Evaluator) 使用 kev-0.8b 對第 1 步狀態節點執行早停檢查 (Early Stopping / Noul) 雙命題評估
    When Noul 回傳合規可行性機率 viability_probability 為 0.94 通過門檻但達標機率 goal_probability 為 0.01 低於門檻 0.95
    Then 早停檢查結果為 continue 且不觸發早停
    And 對該存活狀態節點執行價值打分 (Value Scoring / Score)
    And 對該存活狀態節點執行反向傳播 (Backpropagation)
