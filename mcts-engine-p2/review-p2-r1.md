# mcts-engine-p2-p2 第 1 輪獨立審查紀錄

基準 SHA：80f0a2be748e74d35a53c617a12bc83acebc3b4f
受審 SHA：2035a1f2b5365b7308542e8dcc629791bdbbf8d8

## 一、審查摘要

**需修正。共 1 項阻塞、2 項建議。**

M2 的五區段渲染、快照不可變性、跨呼叫隔離及子節點組裝均有實作與測試證據。兩個 Python 版本的階段測試與架構檢查皆通過，但缺少任務目標時的例外類型未完全符合核准規格。

本輪依 `git-branch-workflow` 草案第 4.4 節及 `bdd-acceptance` 第 9 節執行，採嚴格唯讀審查。

## 二、問題清單

### [阻塞] B1　省略必要目標參數時，拋出的例外不符合 MCTS_S02_3

**判定依據：第一層硬阻塞，規格與完成條件未達。**

- `docs/acceptance/mcts-engine-p2.md:57` 明定缺少必要任務目標或傳入純空白目標時應拋出 `ContractViolation`。
- `docs/plans/mcts-engine-p2.md:258` 同樣明定缺目標時應拋出 `ContractViolation`。
- `src/mcts_engine/context.py:76-85、102-110` 將 `goal` 宣告為無預設值的必要參數。
- `tests/test_engine_context.py:235-242` 僅測試明確傳入空字串、空白、`None` 及整數，漏掉省略參數的情境。

使用 Python 3.9.6 與 3.15.2 直接呼叫，兩版實測結果一致。探測命令正常結束，exit 0。

| 呼叫 | 實際例外 | 符合規格 |
|---|---|---|
| `ContextAssembler().build_snapshot()` | `TypeError` | 否 |
| `StateBuilder().build_root()` | `TypeError` | 否 |
| `build_snapshot(goal=None)` | `ContractViolation` | 是 |
| `build_snapshot(goal=" ")` | `ContractViolation` | 是 |

Python 在進入函式本體前即拒絕缺少必要參數的呼叫，因此 `context.py:10-13、51` 的驗證邏輯沒有執行機會。

**修正要求**：讓省略目標的呼叫也能依契約拋出 `ContractViolation`，並在 `MCTS_S02_3` 增加實際省略參數的回歸斷言，保留既有測試。

### [建議] S1　MCTS_S02_3 的紅燈證據未直接驗證目標拒絕行為

- `tests/test_engine_context.py:233` 先建立合法根節點。
- `tests/test_engine_context.py:235-242` 才開始驗證非法目標。
- `.scratch/ac-runs/eb9a6ddc/junit.xml:42-46` 顯示紅燈停在合法根節點的 `build_root()`。
- `99cc7bb:src/mcts_engine/context.py:40` 為對應的 `NotImplementedError`。

另以記憶體載入紅燈版本重新執行，三項測試均重現原始失敗，命令 exit 0。第三項確實在第 233 行中止。

紅燈是真實的功能尚未實作錯誤，但證據不足以單獨證明非法目標已受到測試保護。建議將合法根節點的建立移到實際需要使用它的子節點測試之前，並補強 B1 的回歸證據。

### [建議] S2　交接紀錄未提供完整測試探索的結果

- `docs/plans/mcts-engine-p2.md:267` 列出的 M2 自動化驗收指令包含完整 `unittest discover -s tests -v`。
- `handoff-p2.md:29-32` 記載的雙版本結果限定於 `test_engine_*.py`，另有架構檢查與部分驗收。
- `docs/plans/mcts-engine-p2.md:462` 將階段送審條件列為部分驗收及架構檢查。

目前證據可以支持階段測試通過，無法據此確認完整測試套件已執行。建議修正輪補列完整測試結果，或說明執行限制。本項沒有實測失敗證據，不另列硬阻塞。

## 三、變更範圍與完成條件

| 審查項目 | 判定 | 證據 |
|---|---|---|
| 基準與受審版本 | 通過 | `git rev-parse HEAD origin/feat/mcts-engine-p2-p2` 結果一致；整合分支與 `mcts-engine-p2-base-v2^{}` 均對應指定基準 |
| 修改範圍 | 通過 | `git diff --name-status 80f0a2be 2035a1f2` 僅新增兩個允許檔案，符合 `docs/plans/mcts-engine-p2.md:264-265` |
| Commit 與階段識別 | 通過 | `git log --format='%h %B' 80f0a2be..2035a1f2` 顯示兩筆 commit 均具 `Refs` 與正確 `Phase` |
| 五區段固定輸出 | 通過 | `src/mcts_engine/models.py:35-53`、`tests/test_engine_context.py:57-89` |
| 不可變快照與防禦性複製 | 通過 | `src/mcts_engine/context.py:22-37、54-70`、`src/mcts_engine/models.py:23-33`、`tests/test_engine_context.py:151-174、220-223` |
| 連續呼叫與並行隔離 | 通過 | `tests/test_engine_context.py:176-218`，使用 8 個工作執行緒處理 32 次組裝 |
| 根節點、子節點及路徑建構 | 通過 | `src/mcts_engine/context.py:102-180`、`tests/test_engine_context.py:91-138` |
| 排除 Noul 固定命題 | 通過 | `tests/test_engine_context.py:22-23、69-70、88-89、122-123` |
| 缺少目標時的契約 | 未通過 | B1 的雙版本實測結果 |
| 紅燈後未削弱測試 | 通過 | `git diff --exit-code 99cc7bb 2035a1f2 -- tests`，exit 0 |
| 交接紀錄 | 部分符合 | `handoff-p2.md:14-17、21-24、29-35`，完整測試證據缺口見 S2 |

## 四、BDD 既有七項審查（v4 6.2）

以下紀錄檔路徑均相對於 `../mcts-dual-system-records/mcts-engine-p2/`。

| 項次 | 判定 | 審查證據 |
|---|---|---|
| 1. 案例對應實際情境 | 通過 | `docs/acceptance/mcts-engine-p2.md:44-57` 與 `docs/plans/mcts-engine-p2.md:254-263` 對應完整組裝、並行隔離及非法目標三種情境。 |
| 2. 關鍵斷言驗證預期結果 | 部分未通過 | `tests/test_engine_context.py:64-70、170-184、214-223` 有實質斷言。第 235-242 行漏測省略目標，詳 B1。 |
| 3. 紅燈失敗原因 | 部分符合 | `red-p2.md:28-30` 三項均為 `NotImplementedError`。重新載入紅燈版本重現相同結果，第三項的證據限制見 S1。 |
| 4. 規格與核准版本一致 | 通過 | `acceptance-approval-v1.md:3-9`、`red-p2.md:14-16`、`partial-run-p2-r1.md:15-18` 的規格雜湊一致。`git diff --exit-code dc69c36 2035a1f2 -- docs/acceptance/mcts-engine-p2.md`，exit 0。 |
| 5. 資料來源宣告 | 通過 | `tests/test_engine_context.py:26-33、39-44、140-145、225-230` 與 `.scratch/ac-runs/{eb9a6ddc,3cf1cfc6}/data-sources.jsonl:1-3` 相符，三項均使用固定測試資料 `fake`。 |
| 6. 測試清單完整性 | 本階段通過 | `docs/acceptance/mcts-engine-p2.tests.md:10-12` 對應 `tests/test_engine_context.py:39、140、225`。全域對照結果另見第五節。 |
| 7. 紅燈後測試是否削弱 | 通過 | `git diff --exit-code 99cc7bb 2035a1f2 -- tests`，exit 0，紅燈後只修改 `context.py`。 |

## 五、BDD 新增六項審查（v5 6.8）

| 項次 | 判定 | 審查證據 |
|---|---|---|
| 1. 全部核准版本逐版核對 | 通過 | 紀錄目錄目前只有 v1。實際執行 `ac_trace.py --verify-chain .../acceptance-approval-v*.md`，exit 0，輸出 v1 通過。 |
| 2. 非情境區段未改變判定 | 通過 | `docs/acceptance/mcts-engine-p2.md:1-25` 為檢查清單、人工例外及索取清單。核准 commit 到受審版本的規格差異為空，exit 0。 |
| 3. 4.6／4.7 驗證指令 | 規劃符合，實際執行待驗證 | `docs/plans/mcts-engine-p2.md:478-486` 要求完整 `--run`、累積紅燈與逐版核對，未見改寫結束碼的包裝。`handoff-p2.md:33-35` 明列整合驗證尚待執行。 |
| 4. 跨階段修改未削弱斷言 | 通過 | `git diff --stat 2eedd89 2035a1f2 -- tests` 僅新增本階段測試 278 行。既有兩份 P1 測試的 `git diff --quiet` 為 exit 0。 |
| 5. 修改後仍標既有的案例 | 不適用 | `acceptance-approval-v1.md:9、90-92` 顯示初版新增 68 項，M2 三項均標為新增。本輪未修改規格。 |
| 6. 核准紀錄來源及延後驗證 | 通過 | 紀錄分支為 `workflow-records`，v1 的 `git ls-files --error-unmatch` 與 `git diff --quiet HEAD` 均成功，`git log -- acceptance-approval-v1.md` 僅有 `98d0c66`。三項延後驗證案例的實際通過證據見 `partial-run-p2-r1.md:34-36、112-117`。 |

### 全域 ID 對照結果

`ac_trace.py --coverage-only` 實測 **exit 1**，輸出「不通過」。

逐項分類後，60 項發現全部為 `MCTS_S03` 至 `MCTS_S12` 的測試原始檔尚不存在，沒有 M1、M2 的對照錯誤。

`acceptance-approval-v1.md:8、15-17` 與 `docs/plans/mcts-engine-p2.md:478-479` 已核准分階段延後驗證安排。此項為全域原始碼對照，依工具輸出本身也不屬於驗收，因此不將後續階段尚未交付的檔案另列為 M2 阻塞。完整專案對照目前仍未通過。

## 六、實際驗證結果

執行 Python 檢查時停用 bytecode 寫入，並取消 `AC_RUN_DIR`，避免測試建立資料來源紀錄。

| 檢查 | 實測結果 |
|---|---|
| `git diff --check 80f0a2be 2035a1f2` | exit 0 |
| `git diff --quiet HEAD` | exit 0 |
| `git merge-base --is-ancestor dc69c36 HEAD` | exit 0 |
| Python 3.9.6 `-m unittest discover -s tests -p 'test_engine_context.py' -v` | 3/3 OK，exit 0 |
| Python 3.15.2 同上 | 3/3 OK，exit 0 |
| Python 3.9.6 `scripts/verify_arch.py --all` | PASS，exit 0 |
| Python 3.15.2 同上 | PASS，exit 0 |
| `ac_trace.py --verify-chain` 全部現存版本 | 通過，exit 0 |
| `ac_trace.py --coverage-only` | exit 1，60 項後續階段缺檔 |
| 記憶體重現紅燈版本 | 3 項 `NotImplementedError`，符合原始紀錄，探測命令 exit 0 |
| 雙版本缺少目標參數探測 | 均重現 B1，探測命令 exit 0 |

## 七、未驗證項目與原因

1. **完整單元測試及雙版本 8/8 重跑**：`tests/test_engine_config.py:223、253、271` 會建立暫存目錄並寫入設定檔，受嚴格唯讀限制未執行。交接紀錄的 8/8 結果未由本輪獨立重現。
2. **正式 `ac_trace.py --red` 與 `--run --cases` 重跑**：會建立執行目錄、JUnit XML 與資料來源紀錄，因此改讀既存證據並以記憶體重現紅燈。部分驗收外層 exit 3 來自 `handoff-p2.md:32`，本輪未重新取得該結束碼。
3. **4.6／4.7 完整整合驗收**：尚未進入合併階段，且正式驗收會寫入檔案。依 `handoff-p2.md:33-35` 留待整合者執行。
4. **即時遠端狀態**：僅核對現有遠端追蹤參照，未執行會更新 Git 參照的 `git fetch`。

## 八、試跑觀察

- `partial-run-p2-r1.md:112-117` 因核准延後驗證而顯示「紅燈證據：核准例外，免填」。因此本輪另行查驗紅燈 commit、原始 JUnit 與測試差異，確認三項測試確實曾失敗。
- `.scratch/ac-runs/3cf1cfc6/junit.xml:3-6` 顯示三項測試均實際執行，零失敗、零錯誤、零跳過。B1 仍能在雙版本重現，顯示現有測試對缺少必要參數的情境覆蓋不足。
- 全程未修改檔案，未執行 Git 寫入操作。

**下一輪必要驗證**：修正 B1，補上省略目標參數的回歸測試，保留原有斷言，重新執行雙版本階段測試、架構檢查及部分驗收，並以修正後的 SHA 重新送審。

審查結論：需修正