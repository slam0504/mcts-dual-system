# Milestone Slice: M1

- 來源里程碑：/Users/eason/.gemini/antigravity-cli/brain/27f467ff-f42f-4792-a026-f86822104730/scratch/tw-dual-memory-state-builder/milestones.md (151 行)
- 來源需求規格：/Users/eason/.gemini/antigravity-cli/brain/27f467ff-f42f-4792-a026-f86822104730/scratch/tw-dual-memory-state-builder/request.md (37 行)

## 介面契約與共用規範

### Domain 與分層（Clean Architecture，依賴只能由外向內）

| 層 | 內容 | 位置 |
|---|---|---|
| Domain（純值物件與規則） | `MemoryLayer`（RAG／AC）、`MemorySnippet`、`MemoryLoadResult`（`snippets`、`warnings`、`sources_status`）、順序不變條件「RAG 先於 AC」、唯讀不變條件（`validate_readonly_argv`） | `memory_bridge.py` 內純函式與 frozen dataclass，不碰 `subprocess` |
| Use Case | `load_dual_memory(config, query, runner)`：依序執行各層、套用逾時、軟降級或 fail-closed、回傳 `MemoryLoadResult` | `memory_bridge.py` |
| Interface Adapter | 預設 `runner` 為 `subprocess.run(argv, shell=False, timeout=…, capture_output=True)`；JSON 解析；`__main__.py` 旗標解析與合併 | `memory_bridge.py`、`__main__.py` |
| 依賴方向 | `__main__.py` → `memory_bridge.py` → `errors.py` 與標準函式庫。`memory_bridge.py` 不得 import `engine`、`kevh_bridge`。`context.py` 不改動，只接收合併後的 tuple。 | |

`runner` 以參數注入（預設為真實 `subprocess`），測試用 fake runner 驗證順序與降級，不需真子程序。另以暫存目錄內的 stub 腳本測一次真實 `subprocess` 路徑與逾時。

### 對外介面（建議簽名，Builder 可微調但須維持語意）

- `MemoryConfig`：frozen dataclass，欄位為 `rag_root`、`rag_db`、`rag_project`、`ac_root`、`ac_python`、`ac_config_dir`、`ac_local_config`、`ac_cwd`、`timeout`（預設 `10.0`）、`require_memory`（預設 `False`）、`rag_enabled`、`ac_enabled`。
  - 提供 `MemoryConfig.from_args_env(args, environ)`：顯式參數優先於環境變數。
  - `timeout` 必須為正且有限，否則拋 `ConfigError`（`nan`、`inf`、`0`、負數皆拒絕）。
- `MemoryLoadResult.to_summary()`：JSON 可序列化，供 `memory_context` 輸出。至少含 `order`（`["rag","ac"]` 中實際啟用者）、`rag`／`ac` 各自的 `status`（`ok`／`degraded`／`disabled`）、`count`、`warnings`。
- 合併規則：
  - RAG 的 `payload.constraints`（或 `explorer` 的 `payload.hits`）附加到 `constraints`。
  - AC 的 `payload.results` 附加到 `retrieved_data`。
  - 手動 `--domain-rule`、`--constraint`、`--retrieved-data` 排在最前，記憶結果排在後面，不覆蓋、不去除手動項。
- 錯誤：新增 `MemoryUnavailable(EngineError)`（或沿用 `ConfigError`）。選一個，並在 `errors.py` 內集中定義。
- 唯讀護欄 `validate_readonly_argv(argv)`：
  - 禁止關鍵字 `rebuild`、`reconcile`、`index`、`worker`、`stage`、`promote`，以 token 比對，大小寫不敏感。
  - 任何 token 含 `..` 路徑段即拒。
  - 子命令白名單：RAG 只允許 `explorer`／`planner`；AC 只允許 `workflow explorer`／`workflow planner`。
  - 違規一律拋 `ContractViolation`。**不論 `require_memory` 為何都不得軟降級**，因為這是程式錯誤而非環境缺失。
- CLI 新旗標（`run` 子命令）：`--memory-rag`、`--memory-ac`（啟用）、`--rag-root`、`--rag-db`、`--rag-project`、`--ac-root`、`--ac-python`、`--ac-config-dir`、`--ac-local-config`、`--memory-query`（預設取 goal）、`--memory-timeout`、`--require-memory`。環境變數存在時自動啟用對應層。
- 向後相容：未啟用任何記憶層時，行為與輸出和現況位元組等價（不輸出 `memory_context`，或輸出固定的 disabled 摘要，由假設 1 決定）。

### 共用規範

- Python 3.9+，只用標準函式庫；`pyproject.toml` 的 `dependencies = []` 不動。
- 禁止 `shell=True`。
- 公開邊界：測試與文件不得出現本機絕對路徑、憑證字面量。測試一律用 `tempfile.TemporaryDirectory` 與 stub 腳本，路徑以變數組合。
- 驗證指令一律加 `PYTHONDONTWRITEBYTECODE=1`。
- 暫存與中間產出放目前工作目錄內（例如 `./.scratch/dual-memory-state-builder/`），並確認已被 `.gitignore` 或 `.git/info/exclude` 涵蓋。
- BDD：新增 `features/memory/dual-memory-readonly.feature`。每個 Scenario 以專案既有的 `@bdd-scenario` 綁定慣例對應到測試（依 `tests/test_bdd_scenarios.py`、`scripts/verify_bdd_trace.py` 的實際格式）。

### BDD 行為場景（對應 AC-3）

1. 兩層皆啟用時，先呼叫 RAG、後呼叫 AC（以 fake runner 紀錄順序）。
2. argv 含寫入關鍵字或 `..` 時，結構上拒絕，且不呼叫 runner。
3. 單層逾時或缺檔：預設記 warning 並繼續；`require_memory` 時拋錯、CLI 以非 0 退出。
4. 記憶結果與手動規則合併，手動項保留且在前。
5. `--memory-timeout` 為 0、負數、`nan`、`inf` 時被拒。
6. 未啟用任何層時，既有 CLI 行為不變。


## 目標里程碑

### M1: 雙層唯讀記憶載入器、CLI 整合與完整測試

- **目標**：交付 AC-1 到 AC-4。新增 `memory_bridge.py`；擴充 `run` 子命令的旗標、環境變數與 `memory_context` 輸出；補齊 BDD、單元與整合測試；`verify_arch.py --all` 全 PASS。
- **前置依賴**：無。基準為 main 分支 `92eb7a1`，工作樹乾淨。
- **子任務**：
  - [ ] 1. 先 Grep 確認假設 1、2（`tests/test_p3_cli.py` 的輸出鍵集斷言、`verify_arch.py` 對新模組與 feature 的要求）；用 Grep 定位 `__main__.py` 的 `run` 參數定義區與 L575–610，單次讀取 ≤ 150 行。
  - [ ] 2. 在 `errors.py` 新增記憶相關例外（若選擇新增），維持既有類別不動。
  - [ ] 3. 撰寫 `features/memory/dual-memory-readonly.feature`，涵蓋上述 6 個場景，並依既有格式標註綁定。
  - [ ] 4. 先寫測試（TDD，紅燈）：
     - `tests/test_memory_bridge.py`：順序、護欄（逐一關鍵字、`..`、非白名單子命令）、`MemoryConfig` 驗證（timeout 邊界、環境變數與顯式參數的優先序）、軟降級與 fail-closed、JSON 解析失敗與 `ok:false` 處理、摘要結構。
     - `tests/test_memory_bridge_subprocess.py`：用暫存目錄內的 stub 腳本測真實 `subprocess` 路徑，含逾時（`TimeoutExpired` 乾淨捕捉）與缺檔（`FileNotFoundError`）。
     - `tests/test_memory_cli.py`：`run` 子命令整合，含手動規則合併不覆蓋、`--require-memory` 非 0 退出、未啟用時輸出不變、`memory_context` 欄位。
  - [ ] 5. 實作 `memory_bridge.py`：frozen dataclass、`validate_readonly_argv`、`build_rag_argv`／`build_ac_argv`、`load_dual_memory`、預設 `runner`；不 import `engine` 或 `kevh_bridge`。
  - [ ] 6. 修改 `__main__.py`：新增旗標與環境變數解析，在 L580–602 前呼叫載入器並合併三組 tuple；JSON 輸出加 `memory_context`；`--require-memory` 失敗時印錯誤並以非 0 退出。維持既有旗標與欄位不變。
  - [ ] 7. 以最小幅度更新 `README.md`（新旗標、環境變數、容錯契約），並視假設 2 補 `docs/architecture.md` 與 ADR 索引。文件不得含本機路徑。
  - [ ] 8. 跑全套測試與 `verify_arch.py --all`，修到全綠。
  - [ ] 9. 負向檢查：`git grep -nE 'shell\s*=\s*True' src/ tests/` 無輸出；確認 `pyproject.toml` 未變更。
  - [ ] 10. 在 `.scratch/` 留下驗收輸出摘要，供整合者審查，不提交。
- **允許修改檔案**：`src/mcts_engine/memory_bridge.py`、`src/mcts_engine/__main__.py`、`src/mcts_engine/errors.py`、`features/memory/dual-memory-readonly.feature`、`tests/test_memory_bridge.py`、`tests/test_memory_bridge_subprocess.py`、`tests/test_memory_cli.py`、`tests/test_p3_cli.py`、`README.md`、`docs/architecture.md`、`docs/adr/ADR-011-dual-memory-readonly-loader.md`
- **禁止修改檔案**：
  - `src/mcts_engine/kevh_bridge.py`、`context.py`、`engine.py`、`local_llm_server.py`、`system2_gateway.py`
  - `pyproject.toml`、`config/public_boundary.json`、`scripts/verify_arch.py`
  - 外部專案 `rag-harness`、`agent-context-mcp-server`、`kev-harness`、`workflow` 的任何檔案
  - `features/dynamic-pruning.feature`、`features/early-stopping.feature`、`features/system1-degradation-rollback.feature`、`features/trajectory-private-isolation.feature`、`features/value-scoring-backpropagation.feature`
- **建議 Builder Tier**：`default`（單檔約 250–350 行、邏輯含護欄與降級分支，不屬高風險不可逆操作；若護欄測試反覆失敗再升 `high`）。
- **自動化驗收指令**：
  ```bash
  cd /Users/eason/playground/mcts-dual-system
  PYTHONDONTWRITEBYTECODE=1 python3 -m unittest tests.test_memory_bridge tests.test_memory_bridge_subprocess tests.test_memory_cli -v
  PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v
  PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_arch.py --all
  git diff --stat -- pyproject.toml src/mcts_engine/kevh_bridge.py src/mcts_engine/context.py   # 預期無輸出
  git grep -nE 'shell\s*=\s*True' -- src tests                                                   # 預期無輸出（exit 1）
  ```
- **對應驗收標準**：AC-1、AC-2、AC-3、AC-4。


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

<<<切片結束>>>
