# Milestones: mcts-dual-system Phase 3 生產化推論閘道與 L4 蒸餾管線
Plan-Audit-Status: reviewed

## 規劃總覽

**目標**：在 `main`（`6ea2958`）上以零外部相依 Python 3.9+ 完成五項工作，打通 L1–L4 全鏈路：隨包 Schema 與防漂移、L3 System 2 HTTP Gateway 與總時限扣抵、L4 Expert Iteration／DPO 資料集匯出、Shadow 批次 ECE 校準與 `kevh` 選填橋接、`python -m mcts_engine` CLI。

**規劃前提**：
- 本規劃依 `request.md` 與 `context-map.md` 撰寫。超過 300 行的程式檔（`engine.py`、`overlay.py`、`verify_bdd_trace.py`）只引用 context-map 已實證的行號。各里程碑的 Builder 必須先以 Grep 定位再局部讀取，單次讀取 ≤ 150 行。
- 需求面無關鍵缺漏，不退回補問（Need-Clarification 不適用）。
- 無金流、權限控管、批次刪除。最接近高風險的是 `.private/` 原子寫檔與 `overlay.py` 底層重構，已獨立成 **M7**，不與功能里程碑混合。

**里程碑總表**：

| 里程碑 | 主題 | 涵蓋 AC | Tier |
|---|---|---|---|
| M1 | `verify_bdd_trace.py` 多 `.tests.md` 聚合 | AC-5 | high |
| M2 | 驗收規格 `mcts-engine-p3.md` 與使用者核准 v1 | AC-1～5（規格） | default |
| M2.5 | 隔離 `test_bdd_trace` 多清單合成夾具檔名與前綴 | AC-5 | fast |
| M3 | 隨包 Schema、零漂移、`save_tree` hook 補測 | AC-1 | high |
| M4 | `setup.cfg`、wheel 離線建置與 repo 外載入 | AC-1 | high |
| M5 | System 2 HTTP Gateway 與本地測試伺服器 | AC-2 | high |
| M6 | `DecisionEngine` System 2 總時限扣抵 | AC-2 | high |
| M7 | `overlay.py` 原子寫檔底層抽離（高風險獨立切片） | AC-3 | high |
| M8 | L4 Expert Iteration／DPO 匯出器 | AC-3 | high |
| M9 | `kevh` 選填橋接與零下放整合攔截 | AC-4 | default |
| M10 | Shadow 批次 ECE 校準與晉升建議報告 | AC-4 | default |
| M11 | 統一 CLI、README 與端到端 | AC-4 | default |
| M12 | `v2` 零例外驗收、雙版本回歸與收尾 | AC-4、AC-5 | default |

**依賴圖**：`M1 → M2 → M2.5 → {M3→M4 | M5→M6 | M7→M8 | M9 | M10} → M11 → M12`。其中 M9 依賴 M6，M10 依賴 M3，M8 依賴 M3 與 M7。

## 介面契約與共用規範

### 1. 分層與依賴方向
- Core Kernel（`errors`、`models`、`schema_check`、`config`）、L1（`context`）、L2（`tree`、`engine`）不得匯入 `system2_gateway`、`distill`、`calibration`、`kevh_bridge`、`__main__`、`local_llm_server`。
- 新增 Adapter 模組：
  - `system2_gateway.py`：依賴 `errors`、`models`、`generators`。
  - `local_llm_server.py`：只依賴標準函式庫與 `errors`，不混入 `local_server.py`，也不修改 `transport.py`。
  - `distill.py`：依賴 `errors`、`overlay`、`schema_check`。
  - `calibration.py`：依賴 `errors`、`config`、`shadow`、`overlay`。
  - `kevh_bridge.py`：只依賴 `errors`。
  - `__main__.py`：組合根。
- `verify_arch.py` 的公開邊界規則不放寬。

### 2. 共用語法與環境規範（所有里程碑）
- 所有 `.py` 首行為 `from __future__ import annotations`。禁用 3.10+ 語法、`dataclass(slots=...)`、`zip(strict=...)`、執行期 `X | Y`。
- 一律以 `PYTHONDONTWRITEBYTECODE=1` 執行，禁用 `python3 -B`。
- `src/**` 與 `tests/**`（含註解與 docstring）嚴禁出現 `Jev AI`、本機絕對路徑、明文金鑰。
- 測試中的假金鑰須於執行期以字串拼接組合，且不得命中 `config/public_boundary.json` 的 `secret_patterns`（例如 授權標頭字面量、供應商金鑰前綴、環境變數硬編碼指派）。
- BDD 測試禁用 `skipTest`（`verify_bdd_trace.py:106-111` 禁止）。
- 暫存與 wheel 建置輸出一律放在工作目錄內 `./.scratch/`，並加入 `.git/info/exclude`，不改追蹤檔。

### 3. 契約定義
- **System 2 Gateway**：
  - `HttpChatGateway(base_url, *, model, api_key_env="MCTS_SYSTEM2_API_KEY", timeout, max_retries=1, allow_remote=False)`。金鑰只讀 `os.environ`，缺金鑰且目標為遠端時 `fail-closed`。
  - 沿用 `transport.py` 的無重導向 `urllib` 與嚴格 JSON（`parse_constant` 拒絕 NaN/Infinity）慣例，但不 import `HttpSystemOneTransport`。
  - 解析失敗重試次數 `<= max_retries`，所有重試共用單一呼叫截止時限，每次扣除已耗時，耗盡即停。超限一律拋 `ContractViolation`。
  - `PolicyGenerator`（高溫）與 `FinalExecutor`（低溫）的 `generate_candidates`／`execute` 新增選填 keyword `timeout`。
  - `max_retries` 以建構參數提供，不改 `engine-config.schema.json`，避免兩份 Schema 漂移。
- **Engine 時限扣抵**：沿用 `parallel.py:264-279` 的 `_supports_timeout_kwarg`（`inspect.signature`）模式。僅當實作端接受 `timeout` 或 `**kwargs` 時傳入 `timeout=max(0.0, run_deadline - clock())`，既有測試替身與 Phase 2 測試不得被破壞。
- **匯出器任務歸屬**：`trajectory.schema.json` 無任務欄位，因此匯出必須顯式提供 `task_by_tree_id` 映射（CLI `--task-map <json>`，放於私有目錄）。
  - 缺映射、空值或同一 `tree_id` 映射矛盾，一律拋 `ContractViolation`。
  - 切分對正規化 `task_id` 做穩定 `sha256`，同任務多棵樹落同一 split。匯出前強制驗證 train／val 的 `task_id` 與 `tree_id` 交集皆為空。
- **DPO 邊界**：`chosen_value - rejected_value > min_margin`（`min_margin >= 0.0`），等於邊界時不收。僅配對同 `parent_node_id` 下的 chosen／rejected。
- **純 ID 紀錄標示**：無 `search-tree` 狀態脈絡時，每筆 JSONL 與 README 必須標 `"record_level": "id_only"` 與 `"has_state_context": false`，並註明用途限制：僅供 ID 層級追溯與離線配對，下游文字級微調須先關聯狀態脈絡。
- **校準真值契約**：輸入為每筆含唯一 `sample_id`、`predicted_probability ∈ [0,1]`、獨立 `outcome_label ∈ {0,1}` 的觀測紀錄，或 Shadow 預測紀錄加 `--labels <json/jsonl>` 外部真值表。缺標籤、重複 ID、非二元、越界、空集合一律 `fail-closed`，絕不由預測值推導標籤。`can_promote` 必須有 `human_approved=True`，且 ECE 不得超過 `0.05`。
- **`kevh` 橋接**：以 `importlib.import_module("kevh.redline")` 動態載入。呼叫 `assert_l1` 時必須顯式傳入 `repo_root` 或 `path`，不得依賴 `find_repo_root()`（本 repo 同時有 `pyproject.toml` 與 `config/`，會被誤判為 kev-harness 根目錄）。未安裝 `kevh` 時維持離線零相依運作。測試一律使用 `./.scratch/` 內自建的假 `kevh` 套件，不碰唯讀的 `@kev-harness`。
- **BDD ID 規範**：前綴嚴格為 `MCTSP3`（情境 `MCTSP3_S01`..`MCTSP3_S18`，案例 `MCTSP3_S01_1`）。前綴不得含底線，且不得超過 6 碼。

### 4. 情境對照（M2 規格依此撰寫）

| 情境 | 主題 | 對應里程碑 | 測試檔 |
|---|---|---|---|
| S01 | 隨包 Schema 載入（脫離 repo 目錄） | M3 | `test_package_schema_resources.py` |
| S02 | 隨包 Schema 與根目錄 SHA-256 零漂移 | M3 | `test_package_schema_drift.py` |
| S03 | `save_tree`／`save_from_tree` 的 `before_write_hook` 透傳 | M3（標 `既有`） | `test_package_save_tree_hook.py` |
| S04 | wheel 建置與外部目錄載入 | M4 | `test_package_wheel.py` |
| S05 | PolicyGenerator 結構化解析 | M5 | `test_system2_policy.py` |
| S06 | 有界重試與共用時限 | M5 | `test_system2_retry.py` |
| S07 | FinalExecutor 與環境變數金鑰 | M5 | `test_system2_executor.py` |
| S08 | Engine 總時限扣抵 | M6 | `test_system2_deadline.py` |
| S09 | overlay 原子寫檔底層 | M7 | `test_distill_overlay_write.py` |
| S10 | Expert Iteration 匯出 | M8 | `test_distill_expert.py` |
| S11 | DPO margin 過濾 | M8 | `test_distill_dpo.py` |
| S12 | 任務／樹雜湊切分零洩漏 | M8 | `test_distill_split.py` |
| S13 | 私密落盤 `fail-closed` | M8 | `test_distill_private_write.py` |
| S14 | `kevh` 橋接與離線相容 | M9 | `test_p3_kevh_bridge.py` |
| S15 | L0/L2 零下放整合攔截 | M9 | `test_p3_kevh_integration.py` |
| S16 | Shadow 批次校準 | M10 | `test_p3_calibration.py` |
| S17 | CLI 三子命令 | M11 | `test_p3_cli.py` |
| S18 | 全鏈路端到端 | M11 | `test_p3_e2e.py` |

### 5. 多 `.tests.md` 聚合契約（M1 實作、M3 起使用）
- `scripts/verify_bdd_trace.py` 掃描 `docs/acceptance/*.tests.md`（不寫死檔名）。每份清單須非空（`BDD-MANIFEST-EMPTY`）。
- 跨檔彙總後檢查 `BDD-MANIFEST-DUP-CASE` 與 `BDD-MANIFEST-DUP-IDENT`。Phase 2 的 68 筆案例的雙向追溯與 5 份 `.feature`／9 個 `@core:*` 不得削弱。
- 檔案數由「恰好 1」改為「至少 1」。保留 `BDD-MANIFEST-MISSING`（0 份）診斷。

### 6. 工作流規範
- 階段分支命名 `mcts-engine-p3-p<N>`，worktree 為 `../mcts-dual-system-p<N>`，階段名與紅燈 commit `Phase:` trailer 一律 `mcts-engine-p3-p<N>`（N 等於里程碑編號）。
- 階段分支禁止 `rebase` 與 `cherry-pick`，跨階段同步只用 `git merge origin/feat/mcts-engine-p3`。
- 紀錄檔放在 `../mcts-dual-system-records/mcts-engine-p3/`：`red-p<N>.md`、`acceptance-run-p<N>.md`、`acceptance-approval-v1.md`、`acceptance-approval-v2.md`。
- `ac_trace` 通用指令（`AC=<bdd-acceptance-tools>`，`REC=../mcts-dual-system-records/mcts-engine-p3`）：
  - 紅燈（只傳該階段真正 `新增` 的案例 ID）：`PYTHONDONTWRITEBYTECODE=1 python3 $AC/ac_trace.py --red <IDs...> --phase mcts-engine-p3-p<N> --spec docs/acceptance/mcts-engine-p3.md --approval $REC/acceptance-approval-v1.md --manifest docs/acceptance/mcts-engine-p3.tests.md --tests tests --cmd 'PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 <bdd-acceptance-tools>/junit_runner.py --out {junit_dir} --pattern "test_*.py" tests' --report $REC/red-p<N>.md`
  - 階段完整驗收：`... ac_trace.py --run --spec ... --approval $REC/acceptance-approval-v1.md --manifest ... --tests tests --red-evidence $REC/red-p<k>.md（累計各階段）--cmd '<同上>' --report $REC/acceptance-run-p<N>.md`
- **共享檔例外**：`docs/acceptance/mcts-engine-p3.tests.md` 為只追加的序列化共享檔，由 M3 首次建立，M4–M11 依序追加列。各里程碑的「允許修改檔案」互不重疊，僅此檔例外：它在平行軌之間以 `git merge origin/feat/mcts-engine-p3` 序列化整合，絕不同時由兩個階段編輯。

## 里程碑清單

### M1: 驗收檢查器多 `.tests.md` 聚合
- **目標**：把 `verify_bdd_trace.py` 由「恰好 1 份 `*.tests.md`」改為多清單聚合，保留 Phase 2 全部 68 筆案例的雙向追溯，並使新增 `mcts-engine-p3.tests.md` 不再觸發 `BDD-MANIFEST-MULTIPLE`。
- **前置依賴**：無（基線 `verify_arch.py --all --require-clean-git` 與 `verify_bdd_trace.py --root .` 皆 PASS）。
- **子任務**：
  - [ ] 以 Grep 定位 `BDD-MANIFEST-MULTIPLE`、`_parse_manifest`（約 L224-244）、`_EXPECTED_*`、`_SCENARIO_TEST_REL`，只做局部讀取。
  - [ ] 先寫失敗測試：在 `tests/test_bdd_trace.py` 以暫存 fixture 複製 repo，加入第二份合法 `*.tests.md`，期望通過。
  - [ ] 改為逐檔解析再彙總。每檔仍檢查非空，跨檔檢查重複 `case_id` 與 `test_ident`（勿寫死檔名）。
  - [ ] 確認案例對應測試檔的解析不綁死 `tests/test_bdd_scenarios.py`，Phase 3 案例可對應 `tests/test_package_*.py` 等任意測試檔。
  - [ ] 補測：重複 case 跨檔、空清單、零清單、Phase 2 單清單行為不變。
  - [ ] 不得放寬 `AC-ASSERT` 雙向對照、`skipTest` 禁令與 ID 正規式。
- **允許修改檔案**：`scripts/verify_bdd_trace.py`、`tests/test_bdd_trace.py`
- **禁止修改檔案**：`src/**`、`schemas/**`、`docs/acceptance/**`、`features/**`、`scripts/archcheck/**`、`pyproject.toml`、`config/**`
- **建議 Builder Tier**：high
- **自動化驗收指令**：
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest tests.test_bdd_trace -v`
  - `PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_bdd_trace.py --root .`
  - `PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_arch.py --all --require-clean-git`
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -v`
- **對應驗收標準**：AC-5（前置工具鏈，使 Phase 3 清單可被追溯檢查）

### M2: Phase 3 驗收規格與使用者核准 v1
- **目標**：撰寫 `docs/acceptance/mcts-engine-p3.md`（`MCTSP3_S01`..`S18`），直接 commit 在整合分支 `feat/mcts-engine-p3`，經 `ac_trace.py --diff` 由使用者核准產出 `acceptance-approval-v1.md`。
- **前置依賴**：M1 已合入整合分支。
- **子任務**：
  - [ ] 依「介面契約 §4」建立 18 個情境與案例。
  - [ ] S03 的 `save_tree`／`save_from_tree` hook 補測案例，`行為狀態` 標 `既有`（不送 `--red`）；其餘為 `新增`。
  - [ ] 對尚未實作階段的案例，於 `延後驗證` 欄登記過渡例外，使 M3–M11 各階段能跑完整 `--run`。M12 以 `v2` 撤銷。
  - [ ] 只提交規格，不建立空白 `mcts-engine-p3.tests.md`（避免 `BDD-MANIFEST-EMPTY`）。
  - [ ] 規格 commit 後執行 `--diff`，交使用者核准並寫出 `v1`。核准屬使用者閘門，整合者不得代為核准。
- **允許修改檔案**：`docs/acceptance/mcts-engine-p3.md`
- **禁止修改檔案**：`src/**`、`tests/**`、`scripts/**`、`schemas/**`、`docs/acceptance/mcts-engine-p2*.md`、`docs/acceptance/mcts-engine-p3.tests.md`
- **建議 Builder Tier**：default
- **自動化驗收指令**：
  - `PYTHONDONTWRITEBYTECODE=1 python3 <bdd-acceptance-tools>/ac_trace.py --diff --spec docs/acceptance/mcts-engine-p3.md`
  - `PYTHONDONTWRITEBYTECODE=1 python3 <bdd-acceptance-tools>/ac_trace.py --verify-chain ../mcts-dual-system-records/mcts-engine-p3/acceptance-approval-v1.md`
  - `PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_arch.py --all --require-clean-git`
  - `PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_bdd_trace.py --root .`
- **對應驗收標準**：AC-1、AC-2、AC-3、AC-4、AC-5（規格涵蓋與核准鏈）

### M2.5: 隔離 `test_bdd_trace` 多清單合成夾具檔名與案例前綴
- **目標**：修正 M1 於 `tests/test_bdd_trace.py` 新增之 7 支多清單測試硬編碼使用 `mcts-engine-p3.tests.md` 與 `MCTSP3_S01_1` 的命名碰撞，改用獨立合成清單檔名（`synthetic-extra.tests.md`）與獨立合成前綴（`SYNTH_S01_1`），並於零清單測試刪除全部 `*.tests.md`，使 M3 起正式落盤 `mcts-engine-p3.tests.md` 後全套回歸互不干擾。
- **前置依賴**：M2。
- **子任務**：
  - [ ] 將 `tests/test_bdd_trace.py:1178-1383` 之合成次要清單與規格檔名由 `mcts-engine-p3.tests.md`／`mcts-engine-p3.md` 改為 `synthetic-extra.tests.md`／`synthetic-extra.md`，合成案例 ID 改為 `SYNTH_S01_1`（方法名 `test_SYNTH_S01_1_loads_sample`）。
  - [ ] 將 `test_manifest_missing_reports_error_when_no_tests_md_exists` 改為走訪刪除暫存工作區 `docs/acceptance/*.tests.md` 全部清單檔，而非僅刪除 `mcts-engine-p2.tests.md`。
  - [ ] 驗證暫存工作區已同時存在兩份正式清單（如 `mcts-engine-p2.tests.md` 與模擬之 `mcts-engine-p3.tests.md`）時，疊加第三份合成清單、目錄／symlink 讀取錯誤及清空全部清單仍完全符合預期。
  - [ ] 維持第 1–1177 行既有測試完全不變，所有暫存目錄繼續使用 `helpers.make_scratch_dir` 落於 `./.scratch/`。
- **允許修改檔案**：`tests/test_bdd_trace.py`
- **禁止修改檔案**：`scripts/**`、`src/**`、`schemas/**`、`docs/acceptance/**`、`features/**`、`pyproject.toml`、`config/**`
- **建議 Builder Tier**：fast
- **自動化驗收指令**：
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /usr/bin/python3 -m unittest tests.test_bdd_trace tests.test_engine_pysyntax -v`
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /opt/homebrew/bin/python3 -m unittest tests.test_bdd_trace tests.test_engine_pysyntax -v`
  - `PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_bdd_trace.py --root .`
  - `PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_arch.py --all --require-clean-git`
- **對應驗收標準**：AC-5

### M3: 隨包 Schema、零漂移檢查與 `save_tree` hook 補測
- **目標**：`schema_check` 能以 `importlib.resources` 載入套件內隨包 Schema，使其於 repo 外可運作；隨包 Schema 與根目錄 `schemas/*.schema.json` 的 SHA-256 零漂移；補齊 `save_tree` 與 `save_from_tree` 的 `before_write_hook` 直接測試。
- **前置依賴**：M2、M2.5。
- **子任務**：
  - [ ] 建立 `src/mcts_engine/schemas/__init__.py`（首行 `from __future__ import annotations`），以及 5 份 `src/mcts_engine/schemas/*.schema.json` 實體副本（禁止 symlink）。必須有 `__init__.py`，否則 3.9 的 `importlib.resources.files` 對 namespace package 會 `TypeError`，且 setuptools 58 的 `find:` 也不會收錄。
  - [ ] `schema_check.py`：`load_schema` 在 `schema_dir=None` 時優先走 `importlib.resources.files("mcts_engine.schemas").joinpath(name + ".schema.json").read_text(encoding="utf-8")`（3.9.6 與 3.15.2 皆零警告）。顯式傳入 `schema_dir` 時行為不變。
  - [ ] `default_schema_dir()` 維持向後相容。
  - [ ] 先寫紅燈測試並以 `--red` 取證，再實作：載入、在 `cwd` 為 repo 外目錄的子行程中載入、5 份 Schema 逐份 SHA-256 與根目錄一致（含檔案集合相等）。
  - [ ] 補 `save_tree(..., before_write_hook=...)` 與 `save_from_tree(..., before_write_hook=...)` 直接測試（標 `既有`，免紅燈）。
  - [ ] 建立 `docs/acceptance/mcts-engine-p3.tests.md` 並加入 S01–S03 案例列。
  - [ ] 驗證 `verify_arch.py --check-schemas` 不因隨包副本誤報；若誤報，回報而不放寬檢查器。
- **允許修改檔案**：`src/mcts_engine/schema_check.py`、`src/mcts_engine/schemas/__init__.py`、`src/mcts_engine/schemas/*.schema.json`、`tests/test_package_schema_resources.py`、`tests/test_package_schema_drift.py`、`tests/test_package_save_tree_hook.py`、`docs/acceptance/mcts-engine-p3.tests.md`
- **禁止修改檔案**：根目錄 `schemas/**`、`pyproject.toml`、`setup.cfg`、`src/mcts_engine/trajectory.py`、`src/mcts_engine/engine.py`、`scripts/**`、`config/public_boundary.json`
- **建議 Builder Tier**：high
- **自動化驗收指令**：
  - `PYTHONDONTWRITEBYTECODE=1 python3 <bdd-acceptance-tools>/ac_trace.py --red MCTSP3_S01_1 MCTSP3_S01_2 MCTSP3_S02_1 --phase mcts-engine-p3-p3 --spec docs/acceptance/mcts-engine-p3.md --approval ../mcts-dual-system-records/mcts-engine-p3/acceptance-approval-v1.md --manifest docs/acceptance/mcts-engine-p3.tests.md --tests tests --cmd '<通用 junit_runner 指令>' --report ../mcts-dual-system-records/mcts-engine-p3/red-p3.md`（案例 ID 以 M2 實際編號為準）
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_package_*.py" -v`
  - `PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_arch.py --all --require-clean-git`
  - `PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_bdd_trace.py --root .`
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -v`
- **對應驗收標準**：AC-1、AC-5

### M4: wheel 離線建置與 repo 外載入
- **目標**：讓兩個目標 Python 都能離線建出含 5 份 Schema 的完整 wheel，並於 repo 外獨立目錄載入驗證。
- **前置依賴**：M3。
- **子任務**：
  - [ ] 新增宣告式 `setup.cfg`：`[options] packages = find:`、`package_dir = =src`、`[options.packages.find] where = src`、`[options.package_data] mcts_engine.schemas = *.json`、`install_requires` 空。與 `pyproject.toml` 的 name／version／`requires-python` 同步。
  - [ ] 更新 `pyproject.toml`，加入 `[tool.setuptools.package-data]`，維持 `dependencies = []`。
  - [ ] 補測：`setup.cfg` 與 `pyproject.toml` 元資料零漂移。
  - [ ] 補測：呼叫 `setuptools.build_meta.build_wheel` 於 `./.scratch/` 建 wheel，確認含 5 份 Schema，解壓到 repo 外的 `./.scratch/` 子目錄，用外部子行程（`cwd` 不在 repo、`PYTHONPATH` 只指向解壓目錄）載入全部 5 份 Schema。
  - [ ] 禁止 `skipTest`；`/usr/bin/python3`（setuptools 58）必須靠 `setup.cfg` 成功建置。
  - [ ] 追加 S04 案例列至 `.tests.md`。
- **允許修改檔案**：`setup.cfg`、`pyproject.toml`、`tests/test_package_wheel.py`、`docs/acceptance/mcts-engine-p3.tests.md`
- **禁止修改檔案**：`src/**`、`schemas/**`、`scripts/**`、`config/**`
- **建議 Builder Tier**：high
- **自動化驗收指令**：
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /usr/bin/python3 -m unittest tests.test_package_wheel -v`
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /opt/homebrew/bin/python3 -m unittest tests.test_package_wheel -v`
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_package_*.py" -v`
  - `PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_arch.py --all --require-clean-git`
  - `PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_bdd_trace.py --root .`
- **對應驗收標準**：AC-1、AC-5

### M5: L3 System 2 HTTP Gateway 與本地測試伺服器
- **目標**：實作相容 `/v1/chat/completions` 的 `PolicyGenerator`（高溫、結構化解析、有界重試）與 `FinalExecutor`（低溫），以及獨立的 `127.0.0.1` 測試伺服器。
- **前置依賴**：M2。
- **子任務**：
  - [ ] `local_llm_server.py`：`LocalChatServer`，僅綁 `127.0.0.1`，可腳本化回應序列、延遲與狀態碼，可記錄請求，`stop()` 後零殘留執行緒（參考 `local_server.py:68-250` 的連線與執行緒管理，不混入其 route）。
  - [ ] `system2_gateway.py`：`HttpChatGateway` 以無重導向 `urllib`，請求含 `model`、`temperature`、`messages`。回應用 `json.loads(..., parse_constant=...)` 拒絕非有限數。
  - [ ] `PolicyGenerator`：解析 `choices[0].message.content` 為 JSON 結構，經 `validate_candidate_sequence` 驗證為 `Candidate`。
  - [ ] 重試：`max_retries` 預設 1，所有嘗試共用單一截止時限，耗盡即停。超限拋 `ContractViolation`，絕不回傳部分結果。
  - [ ] `FinalExecutor`：低溫，回傳非空字串，空內容或畸形回應 `fail-closed`。
  - [ ] 金鑰：只由 `os.environ[api_key_env]` 讀取。測試以 `unittest.mock.patch.dict(os.environ, ...)` 注入。斷言金鑰不出現於例外訊息、`repr` 或任何落盤內容。
  - [ ] 遠端網址須 HTTPS 且明示 `allow_remote=True`。非 loopback 的 HTTP 一律拒絕。
  - [ ] 測試涵蓋：成功解析、第一次畸形第二次成功、兩次皆畸形 `fail-closed`、HTTP 5xx、逾時、重導向被拒、重試共用時限。
  - [ ] 追加 S05–S07 案例列至 `.tests.md`。
- **允許修改檔案**：`src/mcts_engine/system2_gateway.py`、`src/mcts_engine/local_llm_server.py`、`tests/test_system2_policy.py`、`tests/test_system2_retry.py`、`tests/test_system2_executor.py`、`docs/acceptance/mcts-engine-p3.tests.md`
- **禁止修改檔案**：`src/mcts_engine/engine.py`、`src/mcts_engine/transport.py`、`src/mcts_engine/local_server.py`、`src/mcts_engine/generators.py`、`src/mcts_engine/schema_check.py`、`schemas/**`、`scripts/**`
- **建議 Builder Tier**：high
- **自動化驗收指令**：
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_system2_*.py" -v`
  - `PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_arch.py --all --require-clean-git`
  - `PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_bdd_trace.py --root .`
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -v`
- **對應驗收標準**：AC-2、AC-5

### M6: `DecisionEngine` System 2 總時限扣抵
- **目標**：System 2 呼叫耗時與剩餘 timeout 納入 `full_run_max_seconds`，同時不破壞既有 Protocol、測試替身與 `STOP_LATENCY_BUDGET_EXHAUSTED` 行為。
- **前置依賴**：M5。
- **子任務**：
  - [ ] 以 Grep 定位 `engine.py` 的 `run_deadline`（約 L728-746）、`generate_candidates` 呼叫（約 L1012）、`execute` 呼叫（約 L1284），單次讀取 ≤ 150 行。
  - [ ] 新增 `_supports_timeout_kwarg`（沿用 `parallel.py:264-279` 模式）。
  - [ ] PolicyGenerator 呼叫前：預算已耗盡則走既有 `STOP_LATENCY_BUDGET_EXHAUSTED`，不呼叫。呼叫時僅對支援者傳 `timeout=max(0.0, run_deadline - clock())`。呼叫返回後若已超限，同樣收斂為既有停止原因。
  - [ ] FinalExecutor 呼叫前：預算耗盡則以 `fail-closed` 或既有停止收斂，不呼叫。執行逾時與返回後超限皆須處理。
  - [ ] `generators.py` 測試替身若需補選填 `timeout`，必須保持預設值向後相容。Protocol 簽章不改為必要參數。
  - [ ] 以假時鐘驗證四種情境：呼叫前耗盡、呼叫後耗盡、FinalExecutor 前耗盡、FinalExecutor 自身逾時。
  - [ ] 以 `HttpChatGateway` 加 `LocalChatServer` 的整合測試，驗證剩餘 timeout 實際縮短單次請求等待。
  - [ ] Phase 2 全部既有 engine 測試必須零修改通過。
  - [ ] 追加 S08 案例列至 `.tests.md`。
- **允許修改檔案**：`src/mcts_engine/engine.py`、`src/mcts_engine/generators.py`、`tests/test_system2_deadline.py`、`docs/acceptance/mcts-engine-p3.tests.md`
- **禁止修改檔案**：`src/mcts_engine/system2_gateway.py`、`src/mcts_engine/parallel.py`、`src/mcts_engine/adapter.py`、`src/mcts_engine/tree.py`、`schemas/**`、`scripts/**`、`tests/test_engine_*.py`（既有檔不得改）
- **建議 Builder Tier**：high
- **自動化驗收指令**：
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_system2_*.py" -v`
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_engine_*.py" -v`
  - `PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_arch.py --all --require-clean-git`
  - `PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_bdd_trace.py --root .`
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -v`
- **對應驗收標準**：AC-2、AC-5

### M7: `overlay.py` 原子寫檔底層抽離（高風險獨立切片）
- **目標**：抽出可寫入 `.jsonl` 位元組的共用原子寫檔函式，與 `atomic_write_private_json` 共用底層 `dir_fd`／`O_NOFOLLOW`／fallback 邏輯，不複製安全程式碼，且 Phase 2 行為零變動。
- **前置依賴**：M2。
- **子任務**：
  - [ ] 以 Grep 定位 `atomic_write_private_json`（約 L1257-1313）及其底層，局部讀取。
  - [ ] 抽出 `atomic_write_private_bytes(private_root, rel_path, data: bytes, *, hooks...)`，`atomic_write_private_json` 改為序列化後委派。
  - [ ] 保留既有四個 hook（`before_open_hook`、`before_write_hook`、`before_replace_hook`、`before_commit_hook`）語義與順序。
  - [ ] 測試涵蓋：成功寫入 `.jsonl` 位元組、路徑穿越被拒、symlink 被拒、公開模式與目錄不可用 `fail-closed`、hook 失敗不留殘檔、既有 JSON 寫入測試不變。
  - [ ] 追加 S09 案例列至 `.tests.md`。
- **允許修改檔案**：`src/mcts_engine/overlay.py`、`tests/test_distill_overlay_write.py`、`docs/acceptance/mcts-engine-p3.tests.md`
- **禁止修改檔案**：`src/mcts_engine/trajectory.py`、`src/mcts_engine/distill.py`、`src/mcts_engine/engine.py`、`schemas/**`、`scripts/**`、`tests/test_overlay*.py`（既有檔不得改）
- **建議 Builder Tier**：high
- **自動化驗收指令**：
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_distill_overlay_write.py" -v`
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_overlay*.py" -v`
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_trajectory*.py" -v`
  - `PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_arch.py --all --require-clean-git`
  - `PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_bdd_trace.py --root .`
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -v`
- **對應驗收標準**：AC-3、AC-5

### M8: L4 Expert Iteration 與 DPO 資料集匯出器
- **目標**：讀取 `.private/` 內通過 Schema 的軌跡，匯出 Expert Iteration 與 DPO JSONL，並確保跨任務與跨樹零洩漏、DPO 邊界嚴格大於、強制私密落盤。
- **前置依賴**：M3（Schema 載入）、M7（原子寫入）。
- **子任務**：
  - [ ] `distill.py`：以 `schema_check.assert_valid` 驗證 `trajectory.schema.json`，選填驗證 `search-tree.schema.json`。不合 Schema 的檔案 `fail-closed`。
  - [ ] Expert Iteration：每棵樹輸出 `golden_trajectory` 與 chosen 序列。
  - [ ] DPO：僅配對同 `parent_node_id` 下的 chosen 與 rejected，且 `chosen.value - rejected.value > min_margin`（等於邊界不收；`min_margin < 0` 拋 `ContractViolation`）。
  - [ ] 任務映射 `task_by_tree_id`：缺、空、矛盾一律 `fail-closed`。
  - [ ] 切分：`sha256(normalized_task_id)` 取模決定 `train`／`val`。同任務多樹必同集。輸出前驗證 `task_id` 與 `tree_id` 雙交集為空。
  - [ ] 無 `search-tree` 時每筆標 `record_level: id_only`、`has_state_context: false`。
  - [ ] 落盤：只經 `overlay.require_private_dir`（`KEV_HARNESS_PRIVATE_DIR` 三態）與 M7 的原子寫入函式，寫入 `.private/` 下相對路徑。公開模式或目錄不可用拋既有 `ForcedPublicMode`／`PrivateDirUnavailable`，不落任何檔案。
  - [ ] 決定性：相同輸入兩次匯出位元組一致（排序與序列化固定）。
  - [ ] 測試涵蓋：Expert 匯出、DPO margin 邊界（等於、略高、略低）、同任務多樹不跨集、缺任務映射、公開模式 `fail-closed`、決定性、匯出檔不落入追蹤目錄。
  - [ ] 追加 S10–S13 案例列至 `.tests.md`。
- **允許修改檔案**：`src/mcts_engine/distill.py`、`tests/test_distill_expert.py`、`tests/test_distill_dpo.py`、`tests/test_distill_split.py`、`tests/test_distill_private_write.py`、`docs/acceptance/mcts-engine-p3.tests.md`
- **禁止修改檔案**：`src/mcts_engine/overlay.py`、`src/mcts_engine/trajectory.py`、`src/mcts_engine/tree.py`、`src/mcts_engine/engine.py`、`schemas/**`、`public_sample/**`、`scripts/**`
- **建議 Builder Tier**：high
- **自動化驗收指令**：
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_distill_*.py" -v`
  - `PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_arch.py --all --require-clean-git`
  - `PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_bdd_trace.py --root .`
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -v`
- **對應驗收標準**：AC-3、AC-5

### M9: `kev-harness` 選填橋接與零下放整合攔截
- **目標**：以動態載入實作 `kevh.redline.assert_l1` 紅線攔截，未安裝 `kevh` 時零相依離線可用，且 L0/L2 節點被拒後不觸發任何 System 1、Shadow、System 2 呼叫。
- **前置依賴**：M6。
- **子任務**：
  - [ ] `kevh_bridge.py`：`KevhRedlineGuard`，以 `importlib.import_module("kevh.redline")` 動態載入，失敗時進入「未安裝」模式（可配置為 `allow_unavailable` 或 `fail-closed`，預設行為於 M2 規格明載）。
  - [ ] 呼叫 `assert_l1(node_id, repo_root=<顯式>)`，不依賴 `find_repo_root()`。將 `RedlineViolation` 轉譯為 `ContractViolation`。
  - [ ] 提供包裝入口，在進入 `DecisionEngine.run` 之前檢查節點層級，拒絕時不建立任何下游呼叫。
  - [ ] 測試使用 `./.scratch/` 內自建的假 `kevh` 套件（含 L0、L1、L2 `WF-09` 節點表）以 `sys.path` 注入。「未安裝」情境以 import 攔截器模擬。不依賴也不修改 `@kev-harness`。
  - [ ] 整合測試以計數用假 System 1、假 Shadow、`HttpChatGateway`＋`LocalChatServer` 驗證：L0、L2（`WF-09`）、未知節點被拒後三者呼叫次數皆為 `0`；L1 放行時正常執行。
  - [ ] 追加 S14、S15 案例列至 `.tests.md`。
- **允許修改檔案**：`src/mcts_engine/kevh_bridge.py`、`tests/test_p3_kevh_bridge.py`、`tests/test_p3_kevh_integration.py`、`docs/acceptance/mcts-engine-p3.tests.md`
- **禁止修改檔案**：`src/mcts_engine/engine.py`、`src/mcts_engine/tree.py`、`pyproject.toml`、`setup.cfg`、`@kev-harness/**`、`scripts/**`
- **建議 Builder Tier**：default
- **自動化驗收指令**：
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest tests.test_p3_kevh_bridge tests.test_p3_kevh_integration -v`
  - `PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_arch.py --all --require-clean-git`
  - `PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_bdd_trace.py --root .`
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -v`
- **對應驗收標準**：AC-4、AC-5

### M10: Shadow 批次 ECE 校準與晉升建議報告
- **目標**：離線批次計算 ECE 並產出需人工核准的晉升建議報告，且真值來源獨立、缺漏即 `fail-closed`。
- **前置依賴**：M3、M7。
- **子任務**：
  - [ ] `calibration.py`：讀取觀測紀錄（`sample_id`、`predicted_probability`、`outcome_label`）或預測紀錄加外部真值表，以 `shadow.compute_ece` 計算，並以 `ShadowGate.can_promote(ece, human_approved)` 產出建議（`ece_max` 取自組態且不得超過 `0.05`）。
  - [ ] 驗證：缺標籤、重複 `sample_id`、非二元標籤、機率越界或非有限數、空集合，一律拋 `ContractViolation`。
  - [ ] 報告含樣本數、ECE、門檻、建議、`human_approved`、固定四個 Shadow 安全旗標。報告落盤只經 `overlay`（私密目錄）。
  - [ ] 測試涵蓋：完全校準、嚴重失準、剛好等於 `0.05`、未核准時不得晉升、各種輸入違規 `fail-closed`、報告決定性。
  - [ ] 追加 S16 案例列至 `.tests.md`。
- **允許修改檔案**：`src/mcts_engine/calibration.py`、`tests/test_p3_calibration.py`、`docs/acceptance/mcts-engine-p3.tests.md`
- **禁止修改檔案**：`src/mcts_engine/shadow.py`、`src/mcts_engine/parallel.py`、`src/mcts_engine/overlay.py`、`schemas/**`、`scripts/**`
- **建議 Builder Tier**：default
- **自動化驗收指令**：
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest tests.test_p3_calibration -v`
  - `PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_arch.py --all --require-clean-git`
  - `PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_bdd_trace.py --root .`
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -v`
- **對應驗收標準**：AC-4、AC-5

### M11: 統一 CLI、README 與全鏈路端到端
- **目標**：提供 `python -m mcts_engine` 的 `run`、`export`、`calibrate` 三子命令，更新 `README.md`，並以端到端測試證明 L1–L4 閉環。
- **前置依賴**：M6、M8、M9、M10。
- **子任務**：
  - [ ] `__main__.py`：`argparse` 三子命令，作為組合根，以依賴注入組裝 Gateway、Engine、Distill、Calibration、Bridge。核心模組不匯入 CLI。
  - [ ] `run`：選項含 `--system1 fake|http`、`--system2-url`、`--node-id`（經 `kevh_bridge` 檢查）、`--config`。`fake` 使用既有 `FakeFastEvaluator`。測試只連 `127.0.0.1`。
  - [ ] `export`：`--kind expert|dpo|both`、`--min-margin`、`--task-map`。輸出只寫 `.private/`。
  - [ ] `calibrate`：`--observations`、`--labels`、`--human-approved`。
  - [ ] 退出碼固定（成功 0、契約違規與 `fail-closed` 非 0、用法錯誤 2），錯誤訊息不洩漏金鑰。
  - [ ] 以子行程呼叫 CLI 的端到端測試：`run` 寫軌跡到私密目錄 → `export` 產出 train／val → `calibrate` 產出報告。同時涵蓋公開模式 `fail-closed`、L2 節點被拒、System 2 逾時。
  - [ ] 更新 `README.md`：CLI 用法、環境變數（`KEV_HARNESS_PRIVATE_DIR`、System 2 金鑰變數名稱，不含範例金鑰值）、`id_only` 用途限制、隨包 Schema 與 wheel 說明。避免本機絕對路徑與禁用同義詞（對照 `config/terms.json`）。
  - [ ] 追加 S17、S18 案例列至 `.tests.md`。
- **允許修改檔案**：`src/mcts_engine/__main__.py`、`README.md`、`tests/test_p3_cli.py`、`tests/test_p3_e2e.py`、`docs/acceptance/mcts-engine-p3.tests.md`
- **禁止修改檔案**：`src/mcts_engine/engine.py`、`src/mcts_engine/tree.py`、`src/mcts_engine/distill.py`、`src/mcts_engine/calibration.py`、`src/mcts_engine/kevh_bridge.py`、`src/mcts_engine/system2_gateway.py`、`schemas/**`、`scripts/**`
- **建議 Builder Tier**：default
- **自動化驗收指令**：
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_p3_*.py" -v`
  - `PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_arch.py --all --require-clean-git`
  - `PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_bdd_trace.py --root .`
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -v`
- **對應驗收標準**：AC-4、AC-5

### M12: `v2` 零例外驗收、雙版本回歸與收尾
- **目標**：撤銷全部過渡例外，取得 `acceptance-approval-v2.md`，完成零例外 `ac_trace.py --run`、歷史鏈核對與雙版本回歸，並在使用者確認後合併推送。
- **前置依賴**：M1–M11 全數合入整合分支。
- **子任務**：
  - [ ] 以 `--diff --spec ... --prev ../mcts-dual-system-records/mcts-engine-p3/acceptance-approval-v1.md` 產生差異，交使用者核准 `v2`（撤銷全部 `延後驗證` 例外）。核准屬使用者閘門。
  - [ ] 以 `v2` 執行零例外 `--run`，累計傳入 M3–M11 各階段的 `--red-evidence`（M3 不含 `既有` 案例，M3 之外僅含各階段真正 `新增` 者）。
  - [ ] 執行 `--verify-chain v1 v2`（位置參數，不搭配 `--spec`、`--approval`、`--manifest`、`--tests`）。
  - [ ] 執行雙版本回歸腳本。
  - [ ] 確認工作樹乾淨，且無外部 CLI 殘留的未追蹤 `.agent/`。
  - [ ] 本里程碑不修改任何追蹤檔（紀錄檔位於 `../mcts-dual-system-records`，由 `workflow-records` worktree 管理）。
  - [ ] 合併推送 `main` 與刪除遠端階段分支前，必須先徵得使用者確認。
- **允許修改檔案**：`../mcts-dual-system-records/mcts-engine-p3/**`（不屬於本 repo 追蹤檔）
- **禁止修改檔案**：repo 內所有追蹤檔（`src/**`、`tests/**`、`scripts/**`、`schemas/**`、`docs/**`、`README.md`、`pyproject.toml`、`setup.cfg`）
- **建議 Builder Tier**：default
- **自動化驗收指令**：
  - `PYTHONDONTWRITEBYTECODE=1 python3 <bdd-acceptance-tools>/ac_trace.py --diff --spec docs/acceptance/mcts-engine-p3.md --prev ../mcts-dual-system-records/mcts-engine-p3/acceptance-approval-v1.md`
  - `PYTHONDONTWRITEBYTECODE=1 python3 <bdd-acceptance-tools>/ac_trace.py --run --spec docs/acceptance/mcts-engine-p3.md --approval ../mcts-dual-system-records/mcts-engine-p3/acceptance-approval-v2.md --manifest docs/acceptance/mcts-engine-p3.tests.md --tests tests --red-evidence ../mcts-dual-system-records/mcts-engine-p3/red-p3.md --red-evidence ../mcts-dual-system-records/mcts-engine-p3/red-p4.md ...（累計 M3–M11 各階段）--cmd 'PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 <bdd-acceptance-tools>/junit_runner.py --out {junit_dir} --pattern "test_*.py" tests' --report ../mcts-dual-system-records/mcts-engine-p3/acceptance-run-final-v2.md`
  - `PYTHONDONTWRITEBYTECODE=1 python3 <bdd-acceptance-tools>/ac_trace.py --verify-chain ../mcts-dual-system-records/mcts-engine-p3/acceptance-approval-v1.md ../mcts-dual-system-records/mcts-engine-p3/acceptance-approval-v2.md`
  - `PYTHONDONTWRITEBYTECODE=1 PY_OLD=/usr/bin/python3 PY_NEW=/opt/homebrew/bin/python3 bash scripts/run_dual_python.sh --require-distinct-minors --require-clean-git`
  - `PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_bdd_trace.py --root .`
- **對應驗收標準**：AC-4、AC-5

## 平行工作軌與風險控管

### 平行工作軌
- **軌 A（封裝）**：M3 → M4。
- **軌 B（System 2）**：M5 → M6 → M9。
- **軌 C（L4 私密寫入與匯出）**：M7 → M8，M8 另需 M3。
- **軌 D（校準）**：M10，需 M3 與 M7。
- M1 → M2 為串行起點；M11 匯合四軌；M12 收尾。
- 各軌的原始碼檔案互不重疊。`docs/acceptance/mcts-engine-p3.tests.md` 是唯一共享檔，只追加，且各軌在合入整合分支時以 `git merge origin/feat/mcts-engine-p3` 序列化，絕不 `rebase`。
- 建議合入順序：M3 → M4 → M5 → M6 → M7 → M8 → M9 → M10 → M11，以降低 `.tests.md` 合併衝突面。

### 風險與對策

| 風險 | 對策 |
|---|---|
| M1 多清單改造破壞 Phase 2 追溯 | 先寫失敗測試；全套件含 `test_bdd_trace.py` 與 `verify_bdd_trace.py --root .` 必須維持 0 findings |
| 隨包 Schema 缺 `__init__.py` | M3 明列 `src/mcts_engine/schemas/__init__.py`；M4 以 3.9.6 實測 wheel |
| 3.9.6 的 setuptools 58 讓 `pyproject.toml` 建出空 wheel | M4 補 `setup.cfg` 並測兩者元資料零漂移；禁用 `skipTest` |
| 隨包副本被 `verify_arch --check-schemas` 誤報 | M3 先實跑；若誤報則回報規劃者調整，不放寬檢查器 |
| 修改 Protocol 破壞既有測試替身 | M6 只用 `_supports_timeout_kwarg`，不改 Protocol 必要簽章；Phase 2 engine 測試零修改 |
| 紅燈證據斷鏈 | 階段分支禁 `rebase` 與 `cherry-pick`；`save_tree` hook 補測標 `既有`，免跑 `--red` |
| `kevh` 的 `find_repo_root()` 誤判本 repo 根目錄 | M9 顯式傳 `repo_root`；測試用假 `kevh`，不碰 `@kev-harness` |
| 假金鑰命中 `BND-SECRET` | 測試於執行期拼接，不寫連續字面量，並在 `verify_arch` 實跑確認 |
| 資料集洩漏到公開目錄 | M7／M8 只經 `overlay`；公開模式 `fail-closed`；測試斷言追蹤目錄無新增 `.jsonl` |
| 校準以預測推導標籤造成偽數值 | M10 強制獨立真值；缺漏即 `ContractViolation` |
| `.agent/` 殘留觸發 `BND-ABS-PATH` | 開工前與每次外部 CLI 執行後確認清除未追蹤 `.agent/`，維持基線 PASS |
| `ac_trace` 旗標誤用導致 `UsageError`（exit 2） | `--diff` 不傳 `--manifest`／`--report`；`--verify-chain` 不搭配其他旗標；紀錄路徑統一為 `mcts-dual-system-records` |
| `v1` 的過渡例外遺留至收尾 | M12 必經 `v2` 核准並以 `v2` 跑零例外 `--run` |

### 尚未驗證項目（需在實作期確認）
- `verify_bdd_trace.py` 對案例對應測試檔的解析是否綁死 `tests/test_bdd_scenarios.py`：只有 context-map 的間接證據，M1 須先以 Grep 查證。
- 隨包 Schema 副本是否被 `verify_arch.py --check-schemas` 誤報：待 M3 實跑。
- 各里程碑的具體案例編號以 M2 核准後的規格為準，上列 `--red` 指令中的案例 ID 僅為示意。
