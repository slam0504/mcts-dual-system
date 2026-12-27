Feature: 雙層唯讀記憶載入與安全護欄契約

  @memory:order-rag-before-ac
  Scenario: 兩層皆啟用時固定先呼叫 RAG 再呼叫 AC
    Given 雙層記憶設定同時啟用 RAG 與 AC
    When 決策引擎 (Decision Engine) 在執行前載入雙層唯讀記憶
    Then 系統必先呼叫 tw_adapter.py 唯讀子命令取得 RAG 約束
    And 再呼叫 agent_context.cli workflow 唯讀子命令取得 AC 檢索資料

  @memory:readonly-guardrail
  Scenario: argv 含寫入關鍵字或路徑穿越時結構上拒絕且不呼叫執行器
    Given 外部記憶查詢指令包含寫入關鍵字 rebuild 或路徑穿越片段 ..
    When 唯讀護欄檢查指令參數 argv
    Then 系統立即拋出 ContractViolation 並拒絕執行
    And 即使未啟用 require_memory 亦不呼叫子程序執行器

  @memory:fault-tolerance
  Scenario: 單層逾時或缺檔時預設軟降級並於 require_memory 時 fail-closed
    Given RAG 或 AC 子程序執行逾時或目標腳本不存在
    When 以預設容錯模式載入雙層記憶時系統記錄 warnings 並以 degraded 狀態繼續
    Then 加上 --require-memory 旗標時系統改為拋出 MemoryUnavailable 且 CLI 以非 0 退出

  @memory:merge-preserve-manual
  Scenario: 記憶結果附加於手動規則之後且不覆蓋手動輸入
    Given 使用者透過 CLI 傳入手動 --domain-rule、--constraint 與 --retrieved-data
    When 雙層記憶載入完成並注入上下文組裝器 (Context Assembler)
    Then 手動輸入項目保持於序列最前且不被載入結果覆蓋

  @memory:timeout-validation
  Scenario: memory-timeout 為零、負數、nan 或 inf 時立即被拒
    Given 使用者傳入無效的 --memory-timeout 數值（0、負數、nan 或 inf）
    When 解析雙層記憶組態 MemoryConfig
    Then 系統立即拋出 ConfigError 並拒絕執行

  @memory:backward-compatible-disabled
  Scenario: 未啟用任何記憶層時維持既有 CLI 行為與輸出鍵集
    Given 使用者執行 run 子命令且未傳入任何雙層記憶 CLI 旗標與環境變數
    When 決策引擎 (Decision Engine) 完成執行並輸出 JSON 摘要
    Then 不啟動外部記憶子程序且輸出不含 memory_context 欄位
