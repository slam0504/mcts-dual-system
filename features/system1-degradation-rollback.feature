Feature: System 1 自動降級與 KEVH_L1_ENABLED=0 秒級回滾

  @core:system1-auto-degrade
  Scenario: Fast Evaluator 逾時或異常時自動降級至 Heuristic Rules
    Given 決策引擎 (Decision Engine) 目前設定 Fast Evaluator (System 1) 使用 kev-4b 並以單輪 2000 毫秒為延遲預算
    When Fast Evaluator (快思考評估器 / System 1) 發生逾時或服務不可用異常
    Then 系統自動切換至 Heuristic Rules 或本地端輕量模型維持安全搜尋
    And 當輪決策延遲仍維持於預算上限內完成

  @core:manual-rollback-env
  Scenario: 設定 KEVH_L1_ENABLED=0 時於下一輪迭代前秒級回滾並停用 System 1
    Given 決策引擎 (Decision Engine) 在每輪迭代前檢查環境變數與本機回滾旗標
    When 維運人員設定 KEVH_L1_ENABLED=0 執行手動緊急回滾
    Then 系統於 5 秒內且在下一輪迭代前停用 Fast Evaluator (快思考評估器 / System 1)
    And 決策引擎切換為 l2_only 模式並由 Heuristic Rules 接手執行且使 system1_calls_after_rollback 為 0

  Scenario: Shadow Mode 下即使校正閘門達標也不得放行 L1 決策流量
    Given 系統處於 shadow 模式且校正閘門 ece_max 為 0.05
    When Fast Evaluator 使用 laya-multilingual 產出評估結果且 ECE 為 0.03
    Then shadow_only 維持 true 且 enables_l1_traffic 與 decision_applied 維持 false
