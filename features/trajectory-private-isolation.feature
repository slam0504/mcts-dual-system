Feature: L4 軌跡私密目錄隔離與 fail-closed 保護

  @core:trajectory-private-isolation
  Scenario: L4 軌跡記錄器將 Chosen 與 Rejected 分支隔離寫入私密目錄
    Given 已設定有效的 KEV_HARNESS_PRIVATE_DIR 並完成一次搜尋樹 (Search Tree) 迭代
    When 軌跡記錄器收到同一父節點下的 Chosen 與 Rejected 偏好配對分支及黃金軌跡 (Golden Trajectory)
    Then 軌跡記錄器將真實軌跡結構化寫入 .private/ 目錄供 Expert Iteration 與 DPO 使用
    And 真實軌跡不得寫入公開目錄且禁止寫入 public_sample

  @core:trajectory-fail-closed
  Scenario: 私密目錄未掛載或強制公開模式時採 fail-closed 拒絕降級寫入
    Given 環境設定為 KEV_HARNESS_PRIVATE_DIR="" 或私密目錄不可用且未掛載
    When 軌跡記錄器收到來自快思考評估器 (Fast Evaluator) kev-0.8b 產生的真實軌跡寫入請求
    Then 系統採 fail-closed 原則拒絕落盤並明確報錯
    And 系統禁止降級寫入 public_sample 或任何公開路徑

  Scenario: public_sample 僅允許經人工去識別化審查的合成範例
    Given 開發者準備一筆不含真實業務資料的合成軌跡檔案
    When 該軌跡設定 storage_mode 為 public_sample 且 synthetic 為 true
    Then 系統允許該去識別化合成範例作為公開測試夾具
