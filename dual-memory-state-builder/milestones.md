# Milestones: dual-memory-state-builder

## 規劃總覽

- **目標**：新增零第三方相依的雙層記憶唯讀載入器 `mcts_engine.memory_bridge`，固定先 RAG、後 AC，並接進 `python -m mcts_engine run`。載入結果合併注入 L1 `StateBuilder`（`domain_rules`、`constraints`、`retrieved_data`）。預設軟降級，`--require-memory` 時 fail-closed。
- **切分依據**：request.md 建議實作合併成單一批次 `M1`，我照做。另加獨立的 `M2`，專做實機端到端煙霧測試。理由是 M2 會寫入 `.private/`、依賴本機外部服務，且不產生可提交檔案，性質與 M1 不同。
- **風險分級**：沒有金流、權限、批次刪除這類不可逆操作。最高風險是「結構上保證唯讀」，M1 內以參數護欄與負向測試守住，不另切專屬里程碑。
- **已讀到的現況（唯讀盤點）**：
  - `src/mcts_engine/__main__.py` 在 L580–602 收集 `domain_rules`、`constraints`、`retrieved_data`，再交給 `engine.run` 或 `run_with_redline_guard`。`main` 在 L699，JSON 輸出在 L756 附近。
  - `errors.py` 已有 `EngineError`、`ConfigError`、`ContractViolation`、`UnsafePrivatePath`。
  - 既有 CLI 測試在 `tests/test_p3_cli.py`、`tests/test_p3_e2e.py`、`tests/test_p3_kevh_integration.py`。
  - 公開邊界測試在 `tests/test_boundary.py`、`scripts/verify_arch.py`。
  - 文件測試在 `tests/test_docs.py`、`tests/test_docs_content.py`。
- **待驗證假設**（Builder 開工前先確認）：
  1. `tests/test_p3_cli.py` 是否斷言 JSON 輸出的完整鍵集。若是，新增 `memory_context` 欄位會破壞它。解法是「只在啟用記憶時才輸出 `memory_context`」，或同步更新該測試。
  2. `verify_arch.py --all` 是否要求新模組出現在 `docs/architecture.md`、BDD feature 對應（`scripts/verify_bdd_trace.py`、`tests/test_bdd_scenarios.py`）或套件資源清單。
  3. `WORKFLOW_RAG_*`／`WORKFLOW_AC_*` 的確切環境變數名稱。依 Guidance 推定為 `WORKFLOW_RAG_HARNESS_ROOT`、`WORKFLOW_RAG_DB`、`WORKFLOW_AC_ROOT`、`WORKFLOW_AC_PYTHON`、`WORKFLOW_AC_CONFIG_DIR`、`WORKFLOW_AC_LOCAL_CONFIG`，實作時以 request 與 Guidance 為準。
  4. L1 `StateBuilder` 是否對注入字串做長度或型別限制（`context.py`，180 行，先 Grep 再局部讀）。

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

## 里程碑清單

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

### M2: 本機真實端到端煙霧測試（不產生可提交檔案）

- **目標**：在 M1 合併、通過審計後，於本機做一次真實端到端執行：System 1 接本機 `kev-harness` HTTP，System 2 用內建 `LocalChatServer`，`--node-id WF-01` 通過 `assert_l1()`，注入雙層記憶。在未追蹤的 `.private/` 產出第一份真實軌跡與搜尋樹快照。
- **前置依賴**：M1 完成並由整合者審查通過；本機 `kev-harness` 服務可用（外部資訊，須由使用者提供啟動方式與位址）；`WORKFLOW_RAG_*`／`WORKFLOW_AC_*` 環境變數已設。
- **子任務**：
  - [ ] 1. 前置檢查：確認 `.private/` 在 `.gitignore`（或 `.git/info/exclude`）內，且 `KEV_HARNESS_PRIVATE_DIR` 已依三態 fail-closed 規則設定。
  - [ ] 2. 先用 `--require-memory` 與有效環境變數，單獨驗證兩層記憶皆可真實取得（不啟動推演），確認 `memory_context` 兩層 `status=ok`。
  - [ ] 3. 啟動 `LocalChatServer` 與連接本機 `kev-harness` HTTP，執行含 `--node-id WF-01` 的 `run`，並指定落盤到 `.private/`。
  - [ ] 4. 驗證軌跡與搜尋樹快照已落盤；`git status --porcelain` 確認無新增追蹤或未忽略檔。
  - [ ] 5. 以 `git grep` 確認追蹤檔案不含本次實機產生的本機路徑；再跑一次 `verify_arch.py --all`。
  - [ ] 6. 紀錄結果摘要（不含絕對路徑）。若 `kev-harness` 不可用，標為「未驗證」並回報，不得以 mock 結果代替。
- **允許修改檔案**：僅 `.private/**`（未追蹤）與 `.scratch/**`（未追蹤）。不修改任何追蹤檔案。
- **禁止修改檔案**：所有追蹤檔案（`src/`、`tests/`、`docs/`、`config/`、`scripts/`、`pyproject.toml`）及外部專案。
- **建議 Builder Tier**：`fast`（照腳本執行與檢查，無程式變更）。
- **自動化驗收指令**（`<…>` 為實機參數，由執行環境以環境變數或旗標提供，不寫入追蹤檔）：
  ```bash
  cd /Users/eason/playground/mcts-dual-system
  PYTHONDONTWRITEBYTECODE=1 python3 -m mcts_engine run --node-id WF-01 --memory-rag --memory-ac --require-memory --memory-timeout 10 <其餘 System1/System2 與 .private 落盤參數> > ./.scratch/dual-memory-state-builder/smoke.json
  python3 -c "import json,sys; d=json.load(open('./.scratch/dual-memory-state-builder/smoke.json')); m=d['memory_context']; assert m['rag']['status']=='ok' and m['ac']['status']=='ok'; assert m['order']==['rag','ac']"
  test -n "$(find .private -type f 2>/dev/null | head -1)"      # 已落盤
  test -z "$(git status --porcelain)"                           # 工作樹無追蹤變更、無未忽略新檔
  PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_arch.py --all
  ```
- **對應驗收標準**：request.md 目標第 4 條（實機煙霧測試）。AC-4 的公開邊界部分於此再驗一次。AC-1 到 AC-3 已於 M1 驗收。

## 平行工作軌與風險控管

- **平行性**：M1 內部子任務有 TDD 順序依賴，不建議拆平行 worktree。檔案邊界已互不重疊（新增檔案為主，只有 `__main__.py` 與 `errors.py` 為既有檔），單一 Builder 即可。M2 依賴 M1 合併後的程式碼，必須串行，且為主 session 在本機執行。
- **Git 流程**：套用 `git-branch-workflow`。M1 在獨立 feature 分支與 worktree 進行，主 session 負責所有 git 寫入與合併；M2 在 main 合併後，於乾淨工作樹執行。

| 風險 | 影響 | 對策 |
|---|---|---|
| 記憶載入器被誤用於寫入 | 破壞 RAG／AC 索引，不可逆 | `validate_readonly_argv` 白名單加關鍵字加 `..` 三道護欄，違規一律 `ContractViolation` 且不受 `require_memory` 影響；逐關鍵字的負向測試；測試斷言違規時 runner 零呼叫 |
| `verify_arch --check-boundary` 掃到測試裡的路徑或憑證字面量 | AC-4 失敗 | 測試只用 `tempfile` 與 stub，路徑以變數拼接；M1 結束前跑完整驗證 |
| 新增 `memory_context` 破壞既有 CLI 測試 | AC-3 回歸 | 啟用記憶時才輸出，或同步調整斷言；未啟用路徑加位元組等價測試 |
| 子程序逾時或殭屍程序 | 推演卡住 | `subprocess.run(timeout=…)`，捕捉 `TimeoutExpired`；stub 腳本測試真實逾時 |
| 環境變數名稱與外部 CLI 輸出結構與假設不符（待驗證假設 3） | 實機載入失敗 | M1 以 fake 輸出測解析；M2 步驟 2 用真實服務單獨驗證兩層，失敗時標「未驗證」回報 |
| `kev-harness` 本機服務不可用 | M2 無法完成 | 不以 mock 代替實機結果；列為待使用者提供外部資訊的阻塞項 |
| `.private/` 或本機路徑被提交 | 公開邊界違規 | M2 以 `git status --porcelain` 與 `verify_arch --all` 雙重檢查 |
| 無聲略過步驟 | 回報失真 | 完成回報分開列出程式檢查（M1）、整合驗證（M2）、使用者驗收；任何跳過項目明列 |

- **待使用者決定或提供**：
  1. `kev-harness` 本機 HTTP 的啟動方式與位址（M2 必要）。
  2. `memory_context` 在未啟用記憶時要「完全不輸出」還是「輸出 disabled 摘要」。我建議完全不輸出，以保持既有 CLI 輸出不變。
