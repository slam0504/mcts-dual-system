# Milestones: MCTS 雙系統決策引擎 Phase 2 執行期套件
Plan-Audit-Status: reviewed

## 規劃總覽

**主題與範圍**

- 目標是在 `mcts-dual-system` 以 Python 3.9+ 標準函式庫實作 L1–L4 執行期套件 `src/mcts_engine/`，並提供零外部相依的 `pyproject.toml`。
- 落地的 Phase 1 契約：5 份 JSON Schema、5 份 `.feature`（9 個 `@core:*` 情境）、`ADR-001` 至 `ADR-010`。
- 非目標：真實雲端 LLM、模型訓練、修改 `@kev-harness`、修改 Phase 1 既有檔案、Web UI 或 daemon。

**已確認事實（來自 request.md 與 context-map.md，本規劃書未重新逐檔查證）**

- Phase 1 的 `scripts/verify_arch.py` 與 `scripts/archcheck/*.py` 對 `src/**`、`tests/**` 零豁免：禁止字面量 `Jev AI`、本機絕對路徑、明文憑證與 `forbidden_synonyms`。
- `scripts/archcheck/jsonschema_lite.py` 已有 Draft 2020-12 子集驗證器，但屬於 `scripts/`，執行期套件不得反向依賴它。
- `@kev-harness/src/kevh/overlay.py` 與 `@kev-harness/src/kevh/clients/kev_client.py` 是 L4 路徑解析與 L3 Transport 的對照基準。

**待驗證假設（Builder 動工前須先讀原檔確認，結果記入階段交接）**

| 編號 | 假設 | 確認來源 |
|---|---|---|
| A1 | `KevClient.system_one` 的實際簽名（是否有逐次 `timeout`）。 | `@kev-harness/src/kevh/clients/kev_client.py` |
| A2 | `Noul` 三態優先序：`constraint_violated` 優先於 `goal_reached`，再到 `continue`。 | `features/early-stopping.feature`、`schemas/system1-response.schema.json` |
| A3 | `goal_reached` 觸發整體早停的語意。 | `features/early-stopping.feature` |
| A4 | Phase 1 既有 `.py` 是否皆有 `from __future__ import annotations` 首行。 | M1 先 Grep；不符時只掃 Phase 2 新增檔並回報 |
| A5 | `pre-audit.sh` 對「未列入允許清單的檔案」一律視為越界。 | context-map 已述，M1 前由整合者實跑確認 |
| A6 | 5 份 `.feature` 的 `@core:*` 標籤名稱與所屬檔案。 | `features/*.feature` |
| A7 | `search-tree`、`trajectory` Schema 對 `node_id` 格式、欄位與列舉的細節。 | `schemas/*.schema.json` |

**里程碑與波次**

M1 至 M11 一對一對應階段 `p1` 至 `p11`。平行度上限為 3，以控制同時審查量。

| 波次 | 里程碑 | 說明 |
|---|---|---|
| W1 | M1 | 骨架、設定、共用模型、Schema 驗證器 |
| W2 | M2、M3、M4 | L1 上下文、`Tree Manager`、System 1 Adapter |
| W3 | M5、M6 | HTTP Transport 與 Bridge、平行評估與降級 |
| W4 | M7、M8 | 回滾與 Shadow Mode、L4 私密軌跡（高風險獨立切片） |
| W5 | M9 | `DecisionEngine` 與端到端 BDD |
| W6 | M10 | 雙版本直譯器腳本與全專案回歸 |
| W7 | M11 | BDD 雙向追溯檢查器 |

M7、M8 只依賴 M1，可提前到 W2。刻意排在 W4，是為了維持平行度 ≤ 3。

**案例 ID 分配**

格式嚴格為 `MCTS_S<兩位數>_<流水號>`，情境標題為 `## MCTS_S01 ...` 至 `## MCTS_S12 ...`。最終清單由整合者在 `docs/acceptance/mcts-engine-p2.tests.md` 預先登記，下表為計畫範圍。

| 案例 ID 範圍 | 負責里程碑 | 主題 |
|---|---|---|
| `MCTS_S01_1`～`S01_5` | M1 | 設定載入、Schema 驗證器、Python 3.9 語法 |
| `MCTS_S02_1`～`S02_3` | M2 | L1 無狀態完整注入 |
| `MCTS_S03_1`～`S03_7` | M3 | UCB1、正規化、Golden Trajectory、Schema 匯出 |
| `MCTS_S04_1`～`S04_6` | M4 | Adapter 契約、`Choice`、`Noul`、`Score` |
| `MCTS_S05_1`～`S05_5` | M5 | HTTP Transport、單題隔離、Bridge |
| `MCTS_S06_1`～`S06_7` | M6 | 平行評估、預算、降級、取消 |
| `MCTS_S07_1`～`S07_6` | M7 | 回滾、Shadow 旗標、ECE 閘門 |
| `MCTS_S08_1`～`S08_7` | M8 | `overlay`、軌跡落盤、`fail-closed` |
| `MCTS_S09_1`～`S09_5` | M9 | `DecisionEngine` 決策行為 |
| `MCTS_S10_1`～`S10_9` | M9 | 9 個 `@core:*` 情境 |
| `MCTS_S11_1`～`S11_2` | M9 | 本地 HTTP 端到端迴圈 |
| `MCTS_S12_1`～`S12_3` | M10 | 雙直譯器腳本 |
| `MCTS_S12_4`～`S12_6` | M11 | BDD 追溯檢查器 |

**整合者閘門（不拆為 Builder 里程碑）**

前置（4.1–4.2）：

1. 建立 `workflow-records` 孤立分支 worktree：先暫移 `mcts-arch-p1/`，建立後移回並保留。
2. 開 `feat/mcts-engine-p2`。
3. 提交 `docs/plans/mcts-engine-p2.md`（本文件原樣轉存）與 `docs/acceptance/mcts-engine-p2.md`、`docs/acceptance/mcts-engine-p2.tests.md`（預先登記全部案例）。
4. 執行 `ac_trace.py --diff` 呈交使用者核准 `acceptance-approval-v1.md`，其中 M2 以後案例暫列 `延後驗證`。
5. 通過 `--verify-chain` 後打 `mcts-engine-p2-base-v1`。

收尾（4.5–4.8）：

1. 每階段 squash 合併與 4.6 `chore(verify)`。
2. `p11` 合併後呈交 `acceptance-approval-v2.md`（清空例外表）。
3. 執行零例外完整 `ac_trace.py --run`。
4. 雙版本正式驗收。
5. Final Success Audit。
6. 徵得使用者確認後合併推送 `main`。
7. 徵得使用者確認後清理遠端階段分支。

詳見「平行工作軌與風險控管」。

**驗證策略**

- 每個里程碑有可重複的單元測試與 `verify_arch.py --all` 指令。
- 雙版本實跑與 `--require-clean-git` 由整合者在 `chore(verify)` 執行。
- 本規劃書階段未執行任何測試。

## 介面契約與共用規範

### 共用規範

- 所有 `.py` 首行為 `from __future__ import annotations`。
- 禁用 3.10+ 專屬語法：`match`、執行期 `X | Y`、`dataclass(slots=True)`、`zip(strict=)`、括號式 `with`。驗證分工採取雙重防線：
  - **靜態 AST 封閉邊界（`check_py39_source_compatibility`）**：僅承諾檢查（1）首行 `from __future__ import annotations`、（2）`ast.parse(..., feature_version=(3, 9))` 語法樹（如 `match`）、（3）`tokenize` 深度 1 含 `,` 或 `as` 之括號式 `with`、（4）非延遲註解位置之直接／匯入別名／標準庫型別／本檔與專案 `ClassDef`／已知類別工廠（`namedtuple`、`make_dataclass`、`types.new_class`、函式式 `Enum`）／`type` 與 `Type[...]` 標註參數／條件運算式 `IfExp`／常值序列 `for` 解構之 `X | Y` 型別聯集、以及（5）呼叫點直接關鍵字與呼叫點內聯字面量字典展開（`**{"slots": ...}`、`**{"strict": ...}`，含靜態字串常數與常數串接鍵名）之 `dataclass(slots=...)` 與 `zip(..., strict=...)`。對可變字典變數（`**opts`）之追蹤僅屬最佳努力（best-effort）輔助檢查，**不承諾**任何跨控制流（分支、迴圈跳躍、`try`/`finally`）、變數別名或呼叫引數求值順序／副作用之完備性保證，亦**不承諾**圖靈完備之任意動態 Python 求值、跨模組動態執行或任意執行期多層間接推論。
  - **Python 3.9 執行期實跑防線**：超出上述靜態封閉清單之動態執行期相容性，統一由 Python 3.9 直譯器（`PY_OLD`）實跑全套測試與 `M10` `scripts/run_dual_python.sh` 把關。
- 所有測試以 `PYTHONDONTWRITEBYTECODE=1` 執行。
- 執行期套件與測試皆離線，僅連線 `127.0.0.1`。
- 測試暫存使用 `tempfile`，不得寫入 repo 工作樹，以維持 `--require-clean-git`。
- `src/**` 與 `tests/**` 嚴禁字面量 `Jev AI`、本機絕對路徑與明文憑證。
- 文件與註解統一使用標準術語：`Golden Trajectory`、`Backpropagation`、`PolicyGenerator`、`FinalExecutor`、價值打分。不使用 `config/terms.json` 列出的任何禁用同義詞。
- `src/mcts_engine/__init__.py` 只保留 `__version__`，呼叫端一律從子模組匯入。M1 之後不得再改。

### C1 設定載入（M1）

- `load_config()` 以 `schemas/engine-config.schema.json` 驗證。
- 設定載入時，`ece_max > 0.05` 或 `< 0` 一律拒絕，丟出 `ConfigError`。

### C2 價值正規化與節點狀態（M1 型別，M3 實作）

- `Score [1, 10]` 轉成 `(score - 1.0) / 9.0`；`constraint_violated` 為 `0.0`；`goal_reached` 為 `1.0`。
- 節點狀態為 `open`、`expanded`、`pruned`、`terminal`：
  - `pruned` 僅用於 `Choice` Top-K 淘汰的節點。
  - `constraint_violated` 與 `goal_reached` 皆標 `terminal`，並記錄 `terminal_reason`，且跳過 `Score`。
  - 只有 `noul.outcome == "continue"` 的節點才進入 `Score`。
- `Backpropagation` 沿路徑累加 `visits += 1`、`value_sum += v`。

### C3 Golden Trajectory 選擇（M3）

自 `root_id` 起，每層只在符合下列條件的子節點中挑選：`visits > 0`、`status != "pruned"`、`terminal_reason != "constraint_violated"`。

挑選鍵依序為：

1. `value_sum / visits` 最大。
2. `visits` 較大。
3. 建立索引較小。

終止條件：遇 `terminal` 節點，或無符合條件的子節點。若根節點無任何符合條件的子節點，回傳 `[root_id]`。

必測反例：A `(visits=10, value_sum=6.0)` 對 B `(visits=5, value_sum=4.5)`，須選 B。

### C4 System 1 介面（M4）

- `KevClientProtocol.system_one(...)` 簽名以 A1 為準。
- Adapter 對外提供 `choice`、`noul`、`score` 三個方法。
- 請求與回應各以 `system1-request`、`system1-response` Schema 做執行期驗證，違規丟 `ContractViolation`。
- `Noul` 的兩個固定正向命題常數須與 Schema 的 `const` 字串逐字相等，並有測試斷言。

### C5 三原語語意（M4）

- `Choice`：回傳前 `min(M, K)` 個，平手依原始候選索引；`selected_choice` 為 top-1。
- `Noul`：兩命題單題隔離，三態優先序依 A2（`constraint_violated`、`goal_reached`、`continue`）。
- `Score`：非數值、`NaN`、布林或 `[1, 10]` 之外一律 `fail-closed`，丟 `ContractViolation`。

### C6 Transport 與 Bridge（M5）

- `HttpSystemOneTransport` 原生支援逐次呼叫 `timeout`。
- `one_question_per_request=True` 為預設，`Noul` 兩題以兩個平行單題請求送出。
- `KevClientBridge` 包裝外部 `KevClientProtocol` 時，嚴禁在多執行緒間改寫共用 client 的 `timeout` 屬性。它改用每執行緒獨立 client 工廠，或依賴外層 `eval_deadline` 等待上限。

### C7 單輪預算與執行緒隔離（M6，M9 使用）

時鐘與截止時間：

- 可注入單調時鐘 `clock: Callable[[], float] = time.monotonic`。
- `run_deadline = clock() + full_run_max_seconds`。
- `round_deadline = min(run_deadline, clock() + per_round_ms / 1000.0)`。
- `reserve_s = min(0.2, 0.2 * per_round_ms / 1000.0)`。
- `eval_deadline = round_deadline - reserve_s`。
- 剩餘秒數同步傳入 Transport `timeout`。

階段執行：

- `Choice`、平行 `Noul`、存活節點平行 `Score` 每階段啟動前先檢查預算。已耗盡就不再提交任何遠端工作，直接同步走記憶體內 `HeuristicRules`。
- worker 只接收唯讀 `StateSnapshot`，不持有 `SearchTree`、計數器或可變狀態。

取消與回收：

- 每輪建立 `round_cancelled = threading.Event()`。
- `RoundGate` 以 `threading.Lock` 保護「檢查未取消且未回滾 → 遞增派發計數／取得發送許可」，使其為原子操作。
- 逾時時依序執行 `round_cancelled.set()` 與 `shutdown(wait=False, cancel_futures=True)`。無逾時則 `shutdown(wait=True)`。
- 遲到的 worker 回傳值一律丟棄，只有主執行緒能更新樹、`EngineResult` 與回滾狀態。

單輪硬時限操作包絡線（Operational Envelope）：

- 真實單調時鐘下整輪耗時 `elapsed <= per_round_ms` 之硬時限保證，適用於與架構 NFR 對齊之分級操作包絡線（典型搜尋組態為 `per_round_ms = 2000`、`len(candidates) <= 16`、`top_k <= 8`）：
  - `20ms` 極限包絡線（`per_round_ms >= 20`）：`len(goal) <= 256` 字元（且目標詞數 `<= 128`）、`len(candidates) <= 256`、`top_k <= 256`、單一候選行動描述加既有歷史文字總量 `<= 4096` 字元，且單輪候選描述加保留節點歷史總字元數（`sum(len(c.description)) + min(len(candidates), top_k) * sum(len(h))`）`<= 262144` 字元（如 `64 × 4096` 或 `256 × 1024` 字元）。
  - `50ms` 大批次包絡線（`per_round_ms >= 50`）：`len(goal) <= 512` 字元、`len(candidates) <= 256`、`top_k <= 256`、單一候選行動描述加既有歷史文字總量 `<= 4096` 字元，單輪總字元數可達 `<= 1048576` 字元（即 `256 × 4096` 字元）。
- 超出上述操作包絡線之極端組態（例如 `per_round_ms < 20` 搭配數百個狀態節點，或單輪上千個候選行動／巨量文字使純記憶體輸入驗證、JSON Schema 校驗與結果物件建構之不可壓縮 Python CPU 成本逼近或超過 `per_round_ms`），`ParallelEvaluator` 仍須依節點數與文字字元量估算之同步收尾成本動態提前截止遠端等待、跳過無法於期限內完成之遠端派發並標記 `timed_out=True` 安全退回 `HeuristicRules`，但不對純記憶體固定物件建構超越微秒級預算作違反物理下限之硬時限承諾。

### C8 降級（M6）

- 逾時、連線錯誤、`ContractViolation` 皆切換到決定性 `HeuristicRules`。
- `HeuristicRules` 採最小可測且單節點有界（$O(1)$）之決定性規則：違規與達標標記維持對完整歷史與步驟全文檢查（不截斷任何安全或早停訊號）；啟發式目標詞重疊加分（`Choice` 權重與 `Score` 加分）則固定作用於決定性前綴視窗（`goal[:256]` 依出現順序取最多前 `64` 個不重複目標詞、每段歷史步驟或候選描述取前 `512` 字元），禁止採用依賴候選間共用後綴替換之脆弱捷徑，確保批次備援與單筆呼叫 `HeuristicRules` 對任意文字分布 100% 數值一致。
- 另提供本地輕量評估器 Protocol，由 `fallback.strategy` 選擇。
- 每筆評估結果標記 `source` 為 `system1` 或 `fallback`。

### C9 回滾與 Shadow Mode（M7）

- 每輪迭代前讀取 `KEVH_L1_ENABLED`。`strip()` 後為 `"0"` 即回滾。
- 未設定、空字串或 `"1"` 依 `shadow_mode.mode` 運作。
- 其他非法值採 `fail-closed`，視同回滾並記錄原因。
- 回滾後有效模式為 `l2_only`，`system1_calls_after_rollback == 0`，並在下一輪前 `<= 5` 秒生效。
- `System1CallCounter` 之併發回滾邊界保證：涵蓋作業系統執行緒排程，以及在單次許可（`tuple_iterator`）於 `FOR_ITER` 消耗前之標準追蹤／剖析交錯（含 `_enter_dispatch` 返回前與返回當下之 `sys.settrace` `call`／`line`／`return` 及 `sys.setprofile` `call`／`return`／`c_call`／`c_return`，並於派送前完成關鍵字原生 `str` 正規化）；若呼叫於該點前尚未消耗許可，即使排水等待達 `drain_timeout` 上限亦須於返回前撤銷該未啟動許可。於單次許可消耗後至底層 `KevClientProtocol.system_one` 首條指令執行前，透過直譯器除錯或全域執行期回呼機制（如 `frame.f_trace_opcodes = True`、變更 GC 門檻或註冊 `gc.callbacks`、物件終結器 `__del__`／`weakref` 回呼、`sys.addaudithook`、非同步 `signal` 處理器，或竄改底層可呼叫物件屬性／描述器／`__kwdefaults__`）在 CPython `CALL` 內部建置 frame／參數字典期間將執行緒人工阻塞超過 `drain_timeout`，屬強制凍結虛擬機內部呼叫建置流程，不在純 Python 包裝器之執行期併發保證範圍內。
- `ShadowGate` 的 ECE 門檻為 `min(config 值, 0.05)`。晉升建議須同時滿足 `ece <= ece_max` 與 `human_approved=True`，絕不自動把 `shadow` 切成 `active`。
- `mode="shadow"` 下影子評估不影響搜尋決策：`decision_applied=False`、`enables_l1_traffic=False`。

### C10 軌跡與私密目錄（M8）

- 先解析私密目錄。強制公開模式或目錄不可用時，無論有無 `Rejected`，一律丟 `ForcedPublicMode` 或 `PrivateDirUnavailable`。
- 私密目錄可用但整棵樹沒有同父 `Rejected` 分支時，不寫檔，回傳 `TrajectoryWriteOutcome(saved=False, reason="no_rejected_branches", path=None)`。
- 絕不寫 `public_sample`，`storage_mode` 恆為 `private`。
- 私密根目錄解析對齊 `@kev-harness/src/kevh/overlay.py`：
  - `strip()` 後空字串為強制公開模式。
  - 非空時經 `expanduser()`，可為外部絕對目錄或相對 `repo_root` 的路徑。
  - 未設定時檢查 `<repo_root>/.private`。
- 額外護欄：解析後的根目錄等於 `repo_root`，或位於 `repo_root` 內但不是 `<repo_root>/.private`（含 symlink 指向 `docs/` 等公開目錄），一律拒絕。
- 相對檔案路徑拒絕空字串、`~`、絕對路徑、`..` 與逃逸 symlink。
- 在支援 `os.supports_dir_fd` 與 `O_NOFOLLOW` 的 POSIX 上：
  - 開啟私密目錄 descriptor，核對 `fstat` 與 `lstat` 一致。
  - 同目錄寫暫存檔，以 `os.replace(src_dir_fd, dst_dir_fd)` 落盤。
  - 其他平台退回 `realpath` 重驗後再 `os.replace`。

### C11 `EngineResult` 與 `stop_reason`（M1 型別，M9 填值）

- `stop_reason` 取值：`goal_reached`、`max_iterations`、`latency_budget_exhausted`、`no_viable_trajectory`、`search_exhausted`。
- 全樹無合規非剪枝路徑時：`viable=False`、`final_output=None`，不交給 `FinalExecutor`。
- 合規但未達 `goal_reached` 的預算收斂維持 `viable=True`，仍交給 `FinalExecutor`。
- `EngineResult` 另帶 `trajectory_outcome`、`system1_calls_after_rollback`、`iterations`、`golden_trajectory`。

### C12 公開邊界

- 本文件與所有 `docs/**` 不得出現本機或系統絕對路徑，外部工具一律以環境變數表示。
- 紀錄檔路徑只用反引號純文字相對路徑，不用 Markdown 連結。

## 里程碑清單

通用說明：

- 所有「禁止修改檔案」共用集合 G 為：`schemas/**`、`features/**`、`config/**`、`fixtures/**`、`docs/**`、`scripts/archcheck/**`、`scripts/verify_arch.py`、`README.md`、`.gitignore`、`tests/helpers.py`。因 pre-audit 解析器限制，各里程碑逐字重列。
- 未列入「允許修改檔案」的檔案一律視為越界（A5）。
- 每個階段 Builder 的紅綠燈責任見「平行工作軌與風險控管」。
- 無 `src/` 權限的階段不存在：M10、M11 各自擁有真實可執行腳本。
- 各里程碑自動化驗收指令皆可在 pre-audit 沙盒無環境變數執行。

### M1: 專案骨架、設定載入與 Schema 驗證器

- **目標**：建立零相依 `pyproject.toml`、共用例外與資料模型、設定載入（含 `ece_max` 拒絕）、執行期 Schema 驗證器，以及 Python 3.9 語法靜態防護測試。
- **前置依賴**：無
- **子任務**：
  - [ ] 先 Grep 確認 Phase 1 `.py` 的 `from __future__ import annotations` 現況（A4），並讀 `@kev-harness/pyproject.toml` 的 `src/` 佈局寫法。
  - [ ] 建立 `pyproject.toml`：`requires-python = ">=3.9"`、`dependencies = []`、`src/` 佈局。
  - [ ] 建立 `src/mcts_engine/__init__.py`，只含 `__version__`。
  - [ ] 建立 `errors.py`：`EngineError`、`ConfigError`、`ContractViolation`、`System1Unavailable`、`ForcedPublicMode`、`PrivateDirUnavailable`、`UnsafePrivatePath`。
  - [ ] 建立 `models.py`：以 `frozen` dataclass（不含 `slots`）定義 `StateSnapshot`、`Candidate`、`ChoiceResult`、`NoulResult`、`ScoreResult`、`TrajectoryStep`、`TrajectoryWriteOutcome`、`EngineResult`，以及 `stop_reason` 常數（C11）。
  - [ ] 建立 `schema_check.py`：獨立實作 Draft 2020-12 子集驗證器，Schema 目錄可由參數指定，預設以原始碼佈局推得 repo 根。
  - [ ] 建立 `config.py`：`load_config()` 以 `engine-config.schema.json` 驗證，`ece_max` 超限一律 `ConfigError`（C1）。
  - [ ] 測試：與 `scripts/archcheck/jsonschema_lite.py` 對照 `fixtures/manifest.json` 45 筆正反例，判定一致。測試內以相對路徑加入 `sys.path` 取得該模組。
  - [ ] 測試：對 `src/**`、`tests/**` 與新增 `scripts/*.py` 執行 `check_py39_source_compatibility`（依「共用規範」定義之靜態 AST 封閉邊界驗證首行 `from __future__ import annotations`、`ast.parse(..., feature_version=(3, 9))` 與封閉清單內之 3.10+ 靜態樣本；可變字典變數 `**opts` 跨控制流／副作用與任意動態間接求值皆不在靜態檢查器必檢承諾範圍內，統一由雙版本直譯器實跑把關）。
- **允許修改檔案**：`pyproject.toml`、`src/mcts_engine/__init__.py`、`src/mcts_engine/errors.py`、`src/mcts_engine/models.py`、`src/mcts_engine/schema_check.py`、`src/mcts_engine/config.py`、`tests/test_engine_config.py`、`tests/test_engine_pysyntax.py`
- **禁止修改檔案**：`schemas/**`、`features/**`、`config/**`、`fixtures/**`、`docs/**`、`scripts/archcheck/**`、`scripts/verify_arch.py`、`README.md`、`.gitignore`、`tests/helpers.py`
- **建議 Builder Tier**：`default`
- **自動化驗收指令**：`PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_engine_config.py" -v && PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_engine_pysyntax.py" -v && PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -v && PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_arch.py --all`
- **對應驗收標準**：AC-1、AC-5

### M2: L1 Context Assembler 與 State Builder

- **目標**：實作無狀態文字快照組裝，每次呼叫都完整注入任務目標、歷史路徑、領域規則、約束條件與檢索資料。
- **前置依賴**：M1
- **子任務**：
  - [ ] 建立 `context.py`：`ContextAssembler.build_snapshot()` 回傳不可變 `StateSnapshot`，`to_text()` 輸出順序固定。
  - [ ] 五個區段（目標、歷史、規則、約束、檢索資料）永遠完整渲染。空集合顯示固定佔位文字；缺目標則丟 `ContractViolation`。
  - [ ] `StateBuilder` 由路徑與動作序列建構子節點快照，不依賴先前呼叫。
  - [ ] 測試：連續兩次呼叫互不影響，無累積狀態。
  - [ ] 測試：多執行緒同時呼叫輸出一致。
  - [ ] 測試：快照不可變，嘗試改寫須失敗。
  - [ ] 測試：`Noul` 固定命題不出現在 `state_text`，動態規則與目標只由 `state_text` 承載。
- **允許修改檔案**：`src/mcts_engine/context.py`、`tests/test_engine_context.py`
- **禁止修改檔案**：`schemas/**`、`features/**`、`config/**`、`fixtures/**`、`docs/**`、`scripts/archcheck/**`、`scripts/verify_arch.py`、`README.md`、`.gitignore`、`tests/helpers.py`、`pyproject.toml`、`src/mcts_engine/__init__.py`、`src/mcts_engine/errors.py`、`src/mcts_engine/models.py`、`src/mcts_engine/schema_check.py`、`src/mcts_engine/config.py`
- **建議 Builder Tier**：`fast`
- **自動化驗收指令**：`PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_engine_context.py" -v && PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -v && PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_arch.py --all`
- **對應驗收標準**：AC-1

### M3: L2 純演算法 Tree Manager

- **目標**：零 AI 依賴實作 `Search Tree`、UCB1 `Node Selection`、價值正規化 `Backpropagation`、收斂判定、`Golden Trajectory` 萃取與 `search-tree.schema.json` 匯出。
- **前置依賴**：M1
- **子任務**：
  - [ ] 先讀 `schemas/search-tree.schema.json` 確認 `node_id` 與欄位細節（A7）。
  - [ ] 建立 `tree.py`：`StateNode`（含 `terminal_reason`）與 `TreeManager`。
  - [ ] UCB1：未造訪子節點優先，平手依建立索引；已造訪用 `mean + ucb1_c * sqrt(ln(N_parent) / n)`；選擇時排除 `pruned` 與 `terminal`。
  - [ ] 實作 `add_children`、`mark_pruned`、`mark_terminal(reason)`、`backpropagate`、`normalize_score`（C2）。
  - [ ] 實作 `max_iterations` 收斂判定與 `search_exhausted` 偵測。
  - [ ] 實作 `extract_golden_trajectory()`（C3），含 A 對 B 顯式反例測試。
  - [ ] 實作 `export_search_tree()`，以 `schema_check` 對 `search-tree.schema.json` 驗證。
  - [ ] 測試：全部候選皆 `constraint_violated` 時回傳 `[root_id]`。
  - [ ] 測試：預算耗盡尚無 `terminal` 時回傳已造訪最高勝率路徑。
  - [ ] 測試：同分決定性（重跑 100 次結果一致）。
- **允許修改檔案**：`src/mcts_engine/tree.py`、`tests/test_engine_tree.py`
- **禁止修改檔案**：`schemas/**`、`features/**`、`config/**`、`fixtures/**`、`docs/**`、`scripts/archcheck/**`、`scripts/verify_arch.py`、`README.md`、`.gitignore`、`tests/helpers.py`、`pyproject.toml`、`src/mcts_engine/__init__.py`、`src/mcts_engine/errors.py`、`src/mcts_engine/models.py`、`src/mcts_engine/schema_check.py`、`src/mcts_engine/config.py`
- **建議 Builder Tier**：`default`
- **自動化驗收指令**：`PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_engine_tree.py" -v && PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -v && PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_arch.py --all`
- **對應驗收標準**：AC-1

### M4: L3 System 1 Gateway Adapter 與離線假評估器

- **目標**：實作 `system1-request`／`system1-response` 契約驗證與 `Choice`、`Noul`、`Score` 三原語語意，並提供離線 `FakeFastEvaluator`。
- **前置依賴**：M1
- **子任務**：
  - [ ] 先讀 `@kev-harness/src/kevh/clients/kev_client.py`，確認 `system_one` 簽名與回傳正規化格式（A1）。
  - [ ] 先讀 `features/early-stopping.feature`，確認三態優先序（A2）。
  - [ ] 建立 `adapter.py`：`KevClientProtocol` 與 `System1Adapter`；請求與回應以 Schema 驗證，違規丟 `ContractViolation`。
  - [ ] 實作 `Choice`：`ranked_top_k` 取 `min(M, K)`，平手依原始候選索引，`selected_choice` 為 top-1。
  - [ ] 實作 `Noul`：固定命題常數與 Schema `const` 逐字相等，三態優先序，套用 `early_stopping` 門檻。
  - [ ] 實作 `Score`：`[1, 10]` 越界、`NaN`、布林或非數值一律 `fail-closed`。
  - [ ] 建立 `fake_evaluator.py`：決定性 `FakeFastEvaluator`，可注入腳本化回應（含故意越界與錯誤）。
  - [ ] 測試：`M <= K`、`M > K`、全平手、邊界值 `1.0`、`10.0`、`0.99`、`10.01`。
- **允許修改檔案**：`src/mcts_engine/adapter.py`、`src/mcts_engine/fake_evaluator.py`、`tests/test_system1_adapter.py`
- **禁止修改檔案**：`schemas/**`、`features/**`、`config/**`、`fixtures/**`、`docs/**`、`scripts/archcheck/**`、`scripts/verify_arch.py`、`README.md`、`.gitignore`、`tests/helpers.py`、`pyproject.toml`、`src/mcts_engine/__init__.py`、`src/mcts_engine/errors.py`、`src/mcts_engine/models.py`、`src/mcts_engine/schema_check.py`、`src/mcts_engine/config.py`
- **建議 Builder Tier**：`default`
- **自動化驗收指令**：`PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_system1_adapter.py" -v && PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -v && PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_arch.py --all`
- **對應驗收標準**：AC-2

### M5: `/v1/systemone` HTTP Transport、本地伺服器與 KevClient Bridge

- **目標**：以標準函式庫實作單題隔離的 HTTP Transport、供離線測試用的本地 `/v1/systemone` 伺服器，以及執行緒安全的 `KevClientBridge`。
- **前置依賴**：M4
- **子任務**：
  - [ ] 建立 `transport.py`：`HttpSystemOneTransport`，只用 `urllib`，支援逐次呼叫 `timeout`，錯誤對應到 `System1Unavailable`。
  - [ ] `one_question_per_request=True` 為預設，`Noul` 兩題拆成兩個平行單題請求；payload 格式對齊 `@kev-harness`（`state`、`model`、`questions`）。
  - [ ] 建立 `KevClientBridge`：包裝外部 `KevClientProtocol`，使用每執行緒獨立 client 工廠，不改寫共用 client 的 `timeout`（C6）。
  - [ ] 建立 `local_server.py`：`ThreadingHTTPServer` 綁定 `127.0.0.1` 與隨機埠，後端為 `FakeFastEvaluator`；記錄每請求題數與在途請求峰值；提供可由 `threading.Event` 控制的阻塞鉤子；提供啟停輔助，確保 `tearDown` 必定關閉。
  - [ ] 測試：每個請求只含單一命題。
  - [ ] 測試：以 `threading.Barrier(2, timeout=2.0)` 或在途峰值 `>= 2` 證明兩題確實平行送出。
  - [ ] 測試：逾時、連線拒絕、非 200、非 JSON、越界回應皆轉為對應例外。
  - [ ] 測試：Bridge 不改動共用 client 屬性，並有多執行緒斷言。
- **允許修改檔案**：`src/mcts_engine/transport.py`、`src/mcts_engine/local_server.py`、`tests/test_system1_transport.py`
- **禁止修改檔案**：`schemas/**`、`features/**`、`config/**`、`fixtures/**`、`docs/**`、`scripts/archcheck/**`、`scripts/verify_arch.py`、`README.md`、`.gitignore`、`tests/helpers.py`、`pyproject.toml`、`src/mcts_engine/__init__.py`、`src/mcts_engine/errors.py`、`src/mcts_engine/models.py`、`src/mcts_engine/adapter.py`、`src/mcts_engine/fake_evaluator.py`
- **建議 Builder Tier**：`default`
- **自動化驗收指令**：`PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_system1_transport.py" -v && PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -v && PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_arch.py --all`
- **對應驗收標準**：AC-2

### M6: 平行評估、降級備援與單輪預算

- **目標**：以 `ThreadPoolExecutor` 實作跨子節點平行 `Noul` 與 `Score`，具單輪預算、取消圍欄與自動降級 `HeuristicRules`。
- **前置依賴**：M4
- **子任務**：
  - [ ] 建立 `heuristics.py`：決定性 `HeuristicRules`（`Choice`、`Noul`、`Score`），以及本地輕量評估器 Protocol。規則以最小可測的決定性實作為準，並在測試中固定預期輸出。
  - [ ] 建立 `parallel.py`：`ParallelEvaluator` 與 `RoundGate`（C7）。
  - [ ] 階段順序為 `Choice` → 平行 `Noul` → 僅 `continue` 節點平行 `Score`；`Noul` 終止態跳過 `Score`。
  - [ ] 實作 `reserve_s`、`eval_deadline`、階段前預算檢查與 `round_cancelled`。
  - [ ] `RoundGate` 以 `threading.Lock` 保護檢查與派發（C7）。
  - [ ] 實作降級（C8）：逾時、連線錯誤、`ContractViolation` 皆切換到 `HeuristicRules`，並標記 `source`。
  - [ ] 測試（假時鐘）：預算耗盡階段不得向 executor 提交任何工作。
  - [ ] 測試（真實 `time.monotonic`）：以 `threading.Event` 阻塞模擬卡住的請求，斷言整輪耗時 `<= per_round_ms`；`tearDown` 釋放並回收執行緒。
  - [ ] 測試：回滾或取消後，遲到 worker 零新增 System 1 呼叫、零狀態污染。以同步屏障停在檢查邊界驗證。
  - [ ] 測試：`Score` 越界、`Noul` 單子節點例外只降級該節點。
- **允許修改檔案**：`src/mcts_engine/heuristics.py`、`src/mcts_engine/parallel.py`、`tests/test_system1_parallel.py`、`tests/test_system1_fallback.py`
- **禁止修改檔案**：`schemas/**`、`features/**`、`config/**`、`fixtures/**`、`docs/**`、`scripts/archcheck/**`、`scripts/verify_arch.py`、`README.md`、`.gitignore`、`tests/helpers.py`、`pyproject.toml`、`src/mcts_engine/__init__.py`、`src/mcts_engine/errors.py`、`src/mcts_engine/models.py`、`src/mcts_engine/adapter.py`、`src/mcts_engine/fake_evaluator.py`、`src/mcts_engine/transport.py`
- **建議 Builder Tier**：`high`
- **自動化驗收指令**：`PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_system1_parallel.py" -v && PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_system1_fallback.py" -v && PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -v && PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_arch.py --all`
- **對應驗收標準**：AC-2

### M7: KEVH_L1_ENABLED 回滾與 Shadow Mode 閘門

- **目標**：實作秒級回滾旗標解析與呼叫計數，以及 Shadow Mode 4 安全旗標、ECE 計算與晉升判定。
- **前置依賴**：M1
- **子任務**：
  - [ ] 先讀 `@kev-harness/src/kevh/shadow/gate.py` 與 `config/thresholds.json` 的 4 旗標與門檻。
  - [ ] 建立 `rollback.py`：`RollbackSwitch(env)` 解析 `KEVH_L1_ENABLED`（C9），回傳 `(enabled, reason)`；非法值 `fail-closed`。
  - [ ] 建立 `System1CallCounter`：包裝符合 Protocol 的 client，計數呼叫，並記錄回滾後呼叫數 `system1_calls_after_rollback`。
  - [ ] 實作有效模式解析：回滾時為 `l2_only`，否則依 `shadow_mode.mode`。
  - [ ] 建立 `shadow.py`：`ShadowGate` 的 `compute_ece()`、門檻 `min(config, 0.05)`、`can_promote(ece, human_approved)`。
  - [ ] `shadow` 模式下輸出 `shadow_only=True`、`enables_l1_traffic=False`、`decision_applied=False`、`finding_c_permitted=False`。
  - [ ] 測試：`ece_max=0.03` 且 `ece=0.04` 不通過；`human_approved=False` 不得晉升；程式直接傳入超限值被夾限。
  - [ ] 測試：`" 0 "`、`"0"`、空字串、未設定、`"1"`、`"false"` 各種輸入。
  - [ ] 測試：回滾後經計數器的 System 1 呼叫為 0。
- **允許修改檔案**：`src/mcts_engine/rollback.py`、`src/mcts_engine/shadow.py`、`tests/test_system1_rollback.py`、`tests/test_system1_shadow.py`
- **禁止修改檔案**：`schemas/**`、`features/**`、`config/**`、`fixtures/**`、`docs/**`、`scripts/archcheck/**`、`scripts/verify_arch.py`、`README.md`、`.gitignore`、`tests/helpers.py`、`pyproject.toml`、`src/mcts_engine/__init__.py`、`src/mcts_engine/errors.py`、`src/mcts_engine/models.py`、`src/mcts_engine/config.py`、`src/mcts_engine/parallel.py`
- **建議 Builder Tier**：`default`
- **自動化驗收指令**：`PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_system1_rollback.py" -v && PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_system1_shadow.py" -v && PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -v && PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_arch.py --all`
- **對應驗收標準**：AC-2

### M8: L4 私密軌跡紀錄與落盤（高風險獨立切片）

- **目標**：實作 `KEV_HARNESS_PRIVATE_DIR` 三態解析、路徑穿越與 symlink 防護、同父 `Chosen`／`Rejected` 配對與 `Golden Trajectory` 的 `.private/` 落盤，並在私密目錄不可用時 `fail-closed`。
- **前置依賴**：M1
- **子任務**：
  - [ ] 先讀 `@kev-harness/src/kevh/overlay.py` 與 `schemas/trajectory.schema.json`。
  - [ ] 建立 `overlay.py`：私密根目錄解析（C10）、`repo_root` 內非 `.private` 的護欄、相對路徑驗證、`dir_fd` 錨定的暫存檔加 `os.replace`、無 `dir_fd` 平台的後備路徑。
  - [ ] 建立 `trajectory.py`：`TrajectoryLogger` 蒐集同 `parent_node_id` 下的 `Chosen`／`Rejected` 配對；`TrajectoryStore.save(tree_id, ...)` 驗證 `trajectory.schema.json` 後落盤。
  - [ ] `tree_id` 只允許安全字元集，含路徑分隔字元、前導點或空字串一律拒絕。
  - [ ] 實作 C10 的檢查順序與 `TrajectoryWriteOutcome`。
  - [ ] 測試：三態（未設定、空字串、純空白、相對路徑、外部絕對路徑）。
  - [ ] 測試：`..`、`~`、絕對路徑、逃逸 symlink、指向 `docs/` 的 symlink。
  - [ ] 測試：強制公開模式與目錄不可用時，公開目錄與 `public_sample` 零檔案。
  - [ ] 測試：替換競爭，在檢查後把目錄換成 symlink，寫入仍不得落到外部。
  - [ ] 測試：寫入後檔案可通過 Schema 驗證，且永遠不產生刪除或覆寫既有無關檔案的行為。
- **允許修改檔案**：`src/mcts_engine/overlay.py`、`src/mcts_engine/trajectory.py`、`tests/test_trajectory_overlay.py`、`tests/test_trajectory_store.py`
- **禁止修改檔案**：`schemas/**`、`features/**`、`config/**`、`fixtures/**`、`docs/**`、`scripts/archcheck/**`、`scripts/verify_arch.py`、`README.md`、`.gitignore`、`tests/helpers.py`、`pyproject.toml`、`src/mcts_engine/__init__.py`、`src/mcts_engine/errors.py`、`src/mcts_engine/models.py`、`src/mcts_engine/schema_check.py`、`src/mcts_engine/config.py`
- **建議 Builder Tier**：`high`
- **自動化驗收指令**：`PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_trajectory_overlay.py" -v && PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_trajectory_store.py" -v && PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -v && PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_arch.py --all`
- **對應驗收標準**：AC-3

### M9: DecisionEngine 與端到端 BDD

- **目標**：串接 L1–L4 與可注入 `PolicyGenerator`／`FinalExecutor`，覆蓋 5 份 `.feature` 的 9 個 `@core:*` 情境，並含本地 HTTP 端到端迴圈。
- **前置依賴**：M2, M3, M5, M6, M7, M8
- **子任務**：
  - [ ] 先讀 `features/*.feature` 全部情境（A3、A6）與 `docs/overlay-and-rollback.md`。
  - [ ] 紅燈階段：先提交 `generators.py`、`engine.py` 的最小簽名空殼（拋 `NotImplementedError`，避免 `ImportError` 假紅）與三個測試檔，取得真實行為紅燈後再實作。
  - [ ] 建立 `generators.py`：`PolicyGeneratorProtocol`（高溫）、`FinalExecutorProtocol`（低溫），以及決定性測試實作（腳本化候選、記錄收到路徑的 executor）。
  - [ ] 建立 `engine.py`：`DecisionEngine.run()`，迭代順序為回滾檢查 → 全決策預算檢查 → UCB1 選葉 → `PolicyGenerator` 展開 → `Choice` Top-K 與 `pruned` → 平行 `Noul` → 終止態處理 → 存活節點 `Score` → `Backpropagation`（C2、C7、C9）。
  - [ ] 收斂：依 C11 填 `stop_reason`；`Golden Trajectory` 交給 `FinalExecutor`；無合規路徑時不執行。
  - [ ] 整合 `TrajectoryStore`，把 `TrajectoryWriteOutcome` 放進 `EngineResult`。
  - [ ] `test_engine_decision.py`：迭代順序、預算耗盡、回滾後呼叫為 0、`no_viable_trajectory`、`FinalExecutor` 實際收到最高勝率路徑。
  - [ ] `test_engine_e2e_http.py`：本地 `127.0.0.1` 伺服器（`one_question_per_request=True`）→ `System1Adapter` → `ParallelEvaluator` → `DecisionEngine` → `TrajectoryStore` 的真實迴圈，含真實 `time.monotonic` 單輪耗時斷言（`<= per_round_ms`）、逾時降級、回滾後遲到 worker 在伺服器端實收新增請求數為 0。
  - [ ] `test_bdd_scenarios.py`：9 個 `@core:*` 情境各一個測試方法，每個含 `AC-ASSERT: <CASE_ID>` 與 `record_data_source`，並以固定標記註解寫出對應 `@core:*` 標籤，供 M11 檢查器比對。
  - [ ] 測試：`mode="shadow"` 下搜尋決策不受影響；`Noul` 終止態皆跳過 `Score`。
- **允許修改檔案**：`src/mcts_engine/generators.py`、`src/mcts_engine/engine.py`、`tests/test_engine_decision.py`、`tests/test_engine_e2e_http.py`、`tests/test_bdd_scenarios.py`
- **禁止修改檔案**：`schemas/**`、`features/**`、`config/**`、`fixtures/**`、`docs/**`、`scripts/archcheck/**`、`scripts/verify_arch.py`、`README.md`、`.gitignore`、`tests/helpers.py`、`pyproject.toml`、`src/mcts_engine/__init__.py`、`src/mcts_engine/errors.py`、`src/mcts_engine/models.py`、`src/mcts_engine/schema_check.py`、`src/mcts_engine/config.py`、`src/mcts_engine/context.py`、`src/mcts_engine/tree.py`
- **建議 Builder Tier**：`high`
- **自動化驗收指令**：`PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_engine_decision.py" -v && PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_engine_e2e_http.py" -v && PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_bdd_scenarios.py" -v && PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -v && PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_arch.py --all`
- **對應驗收標準**：AC-4（端到端並涵蓋 AC-2、AC-3 的整合行為）

### M10: 雙版本直譯器腳本與全專案回歸

- **目標**：提供 `scripts/run_dual_python.sh`，在兩支直譯器上串聯執行全測試與架構檢查，並支援版本防呆與次版本差異強制。
- **前置依賴**：M9
- **子任務**：
  - [ ] 空殼先行：提交只會非零結束的腳本空殼與 `tests/test_p2_regression.py`，取得目標斷言真實失敗的紅燈。
  - [ ] 實作腳本：`PY_OLD="${PY_OLD:-python3}"`、`PY_NEW="${PY_NEW:-python3}"`；印出兩者 `sys.version_info`，低於 3.9 即非零結束。
  - [ ] `--require-distinct-minors`：兩者 `major.minor` 相同即非零結束。
  - [ ] 每支直譯器依序執行全測試探索與 `verify_arch.py --all`；帶 `--require-clean-git` 時改轉傳 `--require-clean-git`。
  - [ ] 遞迴防護：以環境變數標記防止腳本在自身測試內再次被巢狀呼叫，偵測到即拒絕。
  - [ ] 測試以暫存目錄內的假直譯器腳本驅動（並於子程序環境顯式隔離遞迴防護變數，單獨為巢狀拒絕分支測試注入該變數），驗證旗標轉傳、版本拒絕與串聯順序，不啟動真實全套測試。
  - [ ] 新增案例僅登記腳本全新行為（`MCTS_S12_1`～`S12_3`）。重驗既有基線（如 `dependencies = []`）的案例若列入，一律標 `行為狀態 = 既有`，不偽造紅燈。
- **允許修改檔案**：`scripts/run_dual_python.sh`、`tests/test_p2_regression.py`
- **禁止修改檔案**：`schemas/**`、`features/**`、`config/**`、`fixtures/**`、`docs/**`、`scripts/archcheck/**`、`scripts/verify_arch.py`、`README.md`、`.gitignore`、`tests/helpers.py`、`pyproject.toml`、`src/mcts_engine/__init__.py`、`src/mcts_engine/engine.py`、`src/mcts_engine/config.py`
- **建議 Builder Tier**：`default`
- **自動化驗收指令**：`PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_p2_regression.py" -v && PYTHONDONTWRITEBYTECODE=1 PY_OLD="${PY_OLD:-python3}" PY_NEW="${PY_NEW:-python3}" bash scripts/run_dual_python.sh`
- **對應驗收標準**：AC-5

### M11: BDD 雙向追溯檢查器

- **目標**：提供 `scripts/verify_bdd_trace.py`，機械核對 `.tests.md`、測試檔的 `AC-ASSERT` 與 5 份 `.feature` 的 9 個 `@core:*` 標籤，三者雙向一致。
- **前置依賴**：M10
- **子任務**：
  - [ ] 空殼先行：提交未實作的 `scripts/verify_bdd_trace.py` 簽名與 `tests/test_bdd_trace.py`，取得真實行為紅燈。
  - [ ] 實作 CLI `--root <dir>`：結束碼 0 表示 0 findings，非零表示有缺漏，輸出逐項 finding。
  - [ ] 檢查一：`.tests.md` 每個案例 ID 恰有一個含對應 `AC-ASSERT: <CASE_ID>` 的測試方法，反向亦然。
  - [ ] 檢查二：`features/*.feature` 恰為 5 份、`@core:*` 標籤共 9 個且不重複，每個標籤都出現在 `tests/test_bdd_scenarios.py` 的固定標記註解中。
  - [ ] 變異測試：在暫存複本中刪除一個 `AC-ASSERT`、改一個標籤、重複一個案例 ID，各自須被偵測。
  - [ ] 正例測試：對目前 repo 執行得 0 findings。因 M1–M10 已全數合入基準分支，此測試必然可達。
  - [ ] 腳本零外部相依、Python 3.9 相容；不修改 `scripts/verify_arch.py`。
- **允許修改檔案**：`scripts/verify_bdd_trace.py`、`tests/test_bdd_trace.py`
- **禁止修改檔案**：`schemas/**`、`features/**`、`config/**`、`fixtures/**`、`docs/**`、`scripts/archcheck/**`、`scripts/verify_arch.py`、`scripts/run_dual_python.sh`、`README.md`、`.gitignore`、`tests/helpers.py`、`pyproject.toml`、`src/mcts_engine/__init__.py`
- **建議 Builder Tier**：`default`
- **自動化驗收指令**：`PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_bdd_trace.py" -v && PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_bdd_trace.py --root . && PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -v && PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_arch.py --all`
- **對應驗收標準**：AC-4、AC-5

## 平行工作軌與風險控管

### 高風險切片說明

- 本案無金流、無批次刪除。涉及私密資料外洩防護的寫入只在 M8，且為獨立里程碑。
- M8 不執行任何刪除，也不覆寫無關檔案。
- 回滾與 Shadow 晉升判定獨立於 M7，不夾帶在 M9 一般功能中。

### 整合者與階段紅綠燈閘門

**每個階段 `p<K>`（`M<K>`）Builder 的責任**

1. 建立被測模組的最小簽名空殼（禁止以 `ImportError` 或語法錯誤當假紅），並撰寫含 `AC-ASSERT: <CASE_ID>` 與 `record_data_source` 的測試檔。commit 訊息最後連續 trailer 段附 `Phase: mcts-engine-p2-p<K>`。
2. 執行完整參數之紅燈檢核：`PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 "$AC_TRACE_PY" --red <本階段案例 ID...> --phase mcts-engine-p2-p<K> --spec docs/acceptance/mcts-engine-p2.md --approval ../mcts-dual-system-records/mcts-engine-p2/acceptance-approval-v1.md --manifest docs/acceptance/mcts-engine-p2.tests.md --tests tests --cmd "PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 \"$JUNIT_RUNNER_PY\" --out {junit_dir} --pattern \"test_*.py\" tests" --report ../mcts-dual-system-records/mcts-engine-p2/red-p<K>.md`，留下真實紅燈證據。
3. 完成實作使測試全綠，通過帶 `--red-evidence ../mcts-dual-system-records/mcts-engine-p2/red-p<K>.md` 之部分驗收 `ac_trace.py --run --cases <本階段案例 ID...>`（結束碼 `3`）與 `verify_arch.py --all` 後推送送審。

**每個里程碑進入 4.5 squash 前的三道關卡（須綁定同一個遠端階段分支頂端 SHA）**

1. `pre-audit.sh` 零 Token 機械邊界與驗收指令檢查（結束碼 `0`，產出 `review-pack-m<K>-r<R>.md`）。
2. `invoke-auditor.sh --mode milestone --milestone M<K> --round <R> ...`，須達 `審計結論：通過`。
3. `invoke-reviewer.sh --workdir ../mcts-dual-system-p<K> --base-sha <feat/mcts-engine-p2 SHA> --review-sha <遠端階段頂端 SHA> --topic mcts-engine-p2 --phase p<K> --round <R> ...`，須達 `審查結論：通過`。

任一關卡判 `需修正`：

1. 派新 Builder 在 `feat/mcts-engine-p2-p<K>` 修正並推送新 SHA，輪次加 1。
2. 三道關卡針對新 SHA 全部重跑。
3. 通過後，以該 SHA 作為 `Reviewed-SHA` 執行 4.5 squash（連續 trailers：`Refs`、`Phase`、`Reviewed-SHA`）與 4.6 `chore(verify)`，並更新 `progress.md`。

**預先登記與兩階段核准鏈**

- `v1`（4.2）：M1 案例不設例外。M2 以後案例暫列 `延後驗證`，並寫明剩餘風險：前序階段 4.6 時對應階段尚未合入，各階段仍須先提交紅燈，最終以 `v2` 全數撤銷。
- 前序階段 `p1`～`p10` 的 4.6：以 `acceptance-approval-v1.md` 與累積的 `--red-evidence red-p1.md ... red-p<K>.md` 執行完整 `ac_trace.py --run`（無 `--cases`、無 `--regression`）加 `--verify-chain`，並核對報告中所有已合入階段案例均實際執行通過、零缺漏且零跳過。
- 最終收尾順序：
  1. `p11` 合併並通過 4.6。
  2. `ac_trace.py --diff --prev` 呈交使用者核准 `acceptance-approval-v2.md`（清空例外表）。
  3. commit 至 `workflow-records` 後，執行 `--verify-chain v1 v2` 與帶齊 `red-p1.md ... red-p11.md` 的零例外完整 `ac_trace.py --run`。
  4. 在 Final Success Audit 之前，整合者於乾淨整合分支以 `$PY_OLD`（Python 3.9 直譯器）與 `$PY_NEW`（Python 3.15 直譯器）執行 `PYTHONDONTWRITEBYTECODE=1 PY_OLD="$PY_OLD" PY_NEW="$PY_NEW" bash scripts/run_dual_python.sh --require-distinct-minors --require-clean-git`，並留存紀錄。
  5. 執行 `invoke-auditor.sh --mode final`。
  6. 徵得使用者確認後，依 4.7 合併推送 `main`。
  7. 徵得使用者確認後，依 4.8 清理遠端階段分支。
- 4.2 之後任何 `src/` 或 `scripts/` 變更只能經階段分支審查與 squash 合併，整合者不得另外單獨 commit 程式碼。

### 平行波次與檔案邊界

- 同一波次的里程碑「允許修改檔案」互不重疊，所有案例測試檔皆唯一。
- `.tests.md` 由整合者在 4.2 一次登記，各階段只新增自己的 `tests/test_*.py`，不改 `.tests.md`，避免平行 worktree 合併衝突。
- 階段 worktree 命名為 `../mcts-dual-system-p<N>`，每個波次從最新整合分支基準開出。

### 風險與對策

| 風險 | 對策 |
|---|---|
| Phase 1 邊界檢查零豁免（`Jev AI`、絕對路徑、禁用同義詞） | 規範 C12；每階段驗收指令含 `verify_arch.py --all`；本文件已避免任何系統路徑字面量 |
| 逾時執行緒拖慢單輪或回滾後仍發請求 | C7 的提前截止、取消旗標與 `RoundGate`；M6、M9 各有一條真實時鐘實測 |
| `Golden Trajectory` 誤選最高 `visits` | C3 顯式反例（M3）與端到端斷言 `FinalExecutor` 收到最高勝率路徑（M9） |
| 私密資料外洩或路徑競爭 | M8 獨立切片、雙層路徑驗證與 `dir_fd` 錨定，並有替換競爭測試 |
| 執行緒殘留造成測試不穩 | M5、M6、M9 的 `tearDown` 一律釋放事件、關閉伺服器與 executor |
| Python 3.9 與 3.15 行為差異 | M1 語法靜態測試；M10 腳本與整合者最終雙版本實跑（需 `--require-distinct-minors`） |
| 腳本測試遞迴 | M10 以假直譯器驅動與巢狀呼叫防護 |
| 假紅燈（`ImportError`、全新案例標既有） | 空殼先行規則；M10 明確區分 `新增` 與 `既有` |
| 本機未安裝 `kevh` | 以 `KevClientProtocol` 與 `FakeFastEvaluator` 離線執行；有安裝時可直接傳入真實 `KevClient` |

### 仍需使用者或整合者提供

- `AC_TRACE_PY`、`JUNIT_RUNNER_PY`、`PY_OLD`、`PY_NEW` 環境變數的實際值，只在整合者的執行環境設定，不寫入追蹤檔。
- 4.2 的 `v1` 核准、`v2` 核准、合併推送 `main` 與清理遠端階段分支，各需使用者明確確認。
- 待驗證假設 A1–A7 的確認結果，由各階段 Builder 在交接中回報。
