# Request: dual-memory-state-builder

## 目標
- 在 `mcts-dual-system` 新增零第三方相依的**雙層記憶唯讀載入器**（`mcts_engine.memory_bridge`），依固定順序「**先 RAG（`rag-harness` 深層正式規範）、後 AC（`agent-context-mcp-server` 表層工作記憶）**」唯讀檢索並安全注入 L1 `StateBuilder`（`domain_rules`、`constraints`、`retrieved_data`）。
- 擴充統一 CLI 入口 `python -m mcts_engine run`，支援透過顯式參數或 `WORKFLOW_RAG_*`／`WORKFLOW_AC_*` 環境變數啟用雙層唯讀記憶，並實作「預設軟降級並記錄 warning；加上 `--require-memory` 才 fail-closed 中止」的容錯契約。
- 維持 `mcts-dual-system` 既有零第三方相依（`dependencies = []`）、公開邊界、L1 紅線守門（`KevhRedlineGuard`）與全套架構驗證（`scripts/verify_arch.py --all`）100% 通過。
- 完成實作與審計後，於本機執行一次真實端到端煙霧測試（System 1 接本機 `kev-harness` HTTP、System 2 接內建 `LocalChatServer`、`--node-id WF-01` 通過 `assert_l1()`、注入雙層記憶），在未追蹤之 `.private/` 產出第一份真實軌跡與搜尋樹快照。

## 非目標（Out of Scope）
- 不引入任何第三方 Python 套件相依（維持純 Python 3.9+ 標準函式庫）。
- 不修改 `kevh_bridge.py` 的 L1 紅線放寬邏輯（本次僅以 L1 節點 `WF-01` 驗證 `assert_l1()`）。
- 不修改 `rag-harness`、`agent-context-mcp-server`、`kev-harness` 或 `workflow` 的原始碼。
- 不將 `.private/` 產生的任何實機軌跡或本機絕對路徑提交進版本控制。

## 邊界條件與限制
- **嚴格唯讀**：記憶載入器僅允許呼叫唯讀查詢子命令（RAG：`tw_adapter.py explorer`/`planner`；AC：`agent_context.cli workflow explorer`/`planner`），結構上拒絕任何寫入／同步／索引關鍵字（`rebuild`、`reconcile`、`index`、`worker`、`stage`、`promote`）與路徑穿越（`..`）。
- **固定順序**：同時啟用兩層時，固定**先執行 RAG、再執行 AC**；RAG 結果注入 `constraints`（或 `domain_rules`），AC 結果注入 `retrieved_data`，並保留使用者手動傳入的 `--domain-rule`、`--constraint`、`--retrieved-data`（不覆蓋）。
- **逾時與容錯**：每次子程序查詢受 `--memory-timeout`（預設 `10.0` 秒、須為正有限數）保護；預設軟降級（記錄 `warnings` 繼續推演），加上 `--require-memory` 時任一啟用來源失敗一律 fail-closed 拋出錯誤並以非 0 退出。
- **公開邊界**：追蹤檔案不得出現本機絕對路徑、憑證字面量或私密資料；`scripts/verify_arch.py --all` 必須維持 `PASS`。

## 可驗證驗收標準
- [ ] AC-1：新增 `src/mcts_engine/memory_bridge.py`，實作純標準函式庫唯讀雙層記憶載入器（固定先 RAG 後 AC、參數安全護欄拒絕對寫入命令與 `..`、逾時保護、預設軟降級、`require_memory=True` 時 fail-closed）（驗證方式：`PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v`）
- [ ] AC-2：`src/mcts_engine/__main__.py` 的 `run` 子命令支援雙層記憶 CLI 旗標與 `--require-memory`／`--memory-timeout`，將載入結果合併注入 `domain_rules`/`constraints`/`retrieved_data` 並於 JSON 輸出回傳 `memory_context` 摘要（驗證方式：`PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v`）
- [ ] AC-3：完整自動化單元與整合測試（涵蓋先 RAG 後 AC 順序驗證、唯讀護欄拒絕非法指令／路徑穿越、逾時／缺失軟降級 vs `--require-memory` fail-closed、與手動 CLI 規則合併不覆蓋）全數通過（驗證方式：`PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v`）
- [ ] AC-4：全套架構與公開邊界驗證通過（驗證方式：`PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_arch.py --all`）

## 執行環境與流程備註
- 目標路徑：`/Users/eason/playground/mcts-dual-system`
- 是否套用 git-branch-workflow：是
- 任務類型：純程式實作
- 任務級別：中等（建議合併為單一里程碑 `M1` 批次實作並一次送審；里程碑欄位務必使用 `- **目標**：`、`- **子任務**：`、`- **自動化驗收指令**：` 標準項目符號格式）

## 領域隱性前提與盲點確認
- [納入] **零相依唯讀記憶載入器**：維持 `dependencies = []`，透過 `subprocess` 唯讀呼叫 `tw_adapter.py`（先 RAG）與 `agent-context workflow`（後 AC）注入 `StateBuilder`，禁寫回且帶逾時保護。
- [納入] **記憶查詢失敗策略**：預設軟降級（單層缺檔或逾時記 warning 繼續推演），加上 `--require-memory` 旗標時才 fail-closed 中止。
- [納入] **首次實機推演的 System 2 後端**：System 1 接本機真實 `kev-harness` HTTP，System 2 先用內建 `local_llm_server.py` 跑通端到端並落盤 `.private/`（不提交進版控）。
- [納入] **紅線範圍先鎖 L1**：首次實機推演以 `WF-01` 驗證 `kevh_bridge.py` 的 `assert_l1()` 放行，不改動 `kevh_bridge.py` 的 L2 外層紅線放寬邏輯。
