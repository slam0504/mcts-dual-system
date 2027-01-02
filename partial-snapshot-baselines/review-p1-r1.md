# partial-snapshot-baselines-p1 第 1 輪審查紀錄

基準 SHA：72e7d469ff9af039bc283b479285aaf43f8cc094  
受審 SHA：0f42e22295b9b40eb9fb881a67a4f4e91ade4f06

**本輪需修正。** 確認兩項功能與驗收阻塞，以及一項階段交付條件未達。架構檢查、BDD 追蹤檢查及獨立快照故障注入均通過，但不足以消除上述阻塞。

## 一、問題清單

### [阻塞] R1-01　Sequential 實際評分次數超出共同預算

**判定依據：第一層，規格未達。**

- 規格要求同預算比較四種基線，見 `docs/acceptance/partial-snapshot-baselines.md:41-52`。
- `scripts/benchmark_baselines.py:267-277` 將一次評分定義為消耗一單位預算。
- `scripts/benchmark_baselines.py:346-353` 在局部搜尋時，先透過 `scorer.evaluate(mutated)` 評分，又直接呼叫 `evaluate_landscape_score(spec, current_path)`，後者未納入預算計數。
- `scripts/benchmark_baselines.py:516-518` 使用內部計數產生 `mean_budget_used`，因此低報實際評分成本。

以 Python 3.9.6 的 `sys.setprofile` 獨立計算評分函式呼叫次數，使用 `unimodal`、trial 0、seed 42，探測命令 exit `0`。

| 預算 | 基線 | 回報使用量 | 實際評分次數 |
|---:|---|---:|---:|
| 8 | Sequential | 8 | 8 |
| 16 | Sequential | 16 | 20 |
| 32 | Sequential | 32 | 52 |
| 32 | Best-of-N | 32 | 32 |
| 32 | MCTS | 32 | 32 |

現有驗收測試只確認指標欄位存在，未核對實際評分成本，見 `tests/test_partial_snapshot_baselines_bdd.py:783-790`。

**修正要求**：保留已計算的 `current_path` 分數，避免重複評分，並新增獨立計數測試，確認四種基線實際評分次數均符合預算及回報值。

### [阻塞] R1-02　Shadow 故障與 partial snapshot 的組合測試未實際觸發 Shadow 故障

**判定依據：第一層，驗收測試未到達規格要求的故障狀態。**

`docs/acceptance/partial-snapshot-baselines.md:39` 要求 Shadow 故障下的 partial snapshot 與純 L2 基準樹完全一致。

追查實際執行路徑：

1. `tests/test_partial_snapshot_baselines_bdd.py:699-715` 使用 `StepClock`，並於第三次 PolicyGenerator 呼叫拋出 `TimeoutError`。
2. `src/mcts_engine/engine.py:2117`、`:2520-2542` 在非真實 monotonic 時鐘下，將 Shadow 評估延後執行。
3. `src/mcts_engine/engine.py:2615-2624` 才開始處理延後的 Shadow 評估。第三輪 PolicyGenerator 例外已提前中斷搜尋。
4. 測試只比較快照，未確認 `shadow_fault_client.call_count`。

使用相同設定獨立重現，結果如下，命令 exit `0`。

| 情境 | Shadow 呼叫次數 | Shadow observations |
|---|---:|---:|
| 第三輪 PolicyGenerator 逾時，第一次 | 0 | 0 |
| 第三輪 PolicyGenerator 逾時，第二次 | 0 | 0 |
| 正常完成四輪 | 20 | 4 |

另以相同 Shadow 設定改在 FinalExecutor 注入例外，實測 Shadow 呼叫 20 次、產生 4 筆 observations，純 L2 與 Shadow 快照均為 13 個節點且完全相等，命令 exit `0`。

這項對照實驗證明現有引擎可以建立符合要求的驗收情境，但目前提交的組合測試沒有驗證到該情境。

**修正要求**：保留既有 PolicyGenerator 逾時案例，補上確實發生 Shadow 故障後再觸發 L2 例外的測試，明確斷言 Shadow 呼叫、降級或錯誤紀錄，以及快照與純 L2 基準一致。

### [阻塞] R1-03　階段分支推送完成條件未達

**判定依據：第一層，階段完成條件未達。**

草案 `git-branch-workflow-draft.md:117-119` 要求推送階段分支。交接紀錄 `handoff-p1.md:4-8` 列出階段分支及本機 HEAD，但未附遠端頂端核對結果。

本次實測：

- `git rev-parse --verify refs/remotes/origin/feat/partial-snapshot-baselines-p1` → exit `128`，`fatal: Needed a single revision`。
- `git show-ref | grep partial` → 僅列出本機整合分支、階段分支與 base tag。
- GitHub `search_branches` 查詢 `slam0504/mcts-dual-system` 的 `partial-snapshot-baselines` → `{"branches":[],"cursor":null}`。

本機 SHA 與送審資料一致，但目前遠端查詢沒有找到對應分支，無法滿足已推送及遠端版本綁定的交付要求。

**修正要求**：由具寫入權限的階段執行者完成推送，整合者重新核對遠端整合分支與階段分支頂端，再以最新 SHA 送審。

### [建議] R1-04　基準腳本的 L1 呼叫統計缺乏獨立觀測

`scripts/benchmark_baselines.py:297,319,361,439` 各自填入 `l1_calls=0`，再於 `:495,551-552` 加總並輸出隔離指標。

目前讀取四條執行路徑，未見實際 L1 呼叫，因此沒有證據判定現行隔離失效。但日後若新增 L1 相依而忘記更新計數，現有 `tests/test_partial_snapshot_baselines_bdd.py:767-769` 仍可能通過。

建議增加獨立的呼叫監測或禁止 L1 呼叫的回歸測試。此項未達第二層重大三條件。

### [建議] R1-05　快照寫入失敗缺少診斷資訊

`src/mcts_engine/__main__.py:832-845` 在私密快照寫入失敗時直接略過例外，再重新拋出原始故障。

保留原始例外符合規格，但寫入失敗時，使用者無法區分「沒有可用快照」與「快照存在但寫入失敗」。

建議保留原始例外與退出碼，另提供不含私密路徑及內容的診斷訊息。現有證據未顯示安全邊界遭破壞，故列建議。

## 二、驗證結果

### 版本、範圍與交接紀錄

| 檢查項目 | 實測結果 |
|---|---|
| 基準與受審版本的祖先關係 | `git merge-base --is-ancestor 72e7d46 0f42e22` exit `0` |
| 變更範圍 | `git diff --stat 72e7d46 0f42e22`，8 個檔案，新增 1,737 行、刪除 40 行 |
| 空白與差異格式 | `git diff --check 72e7d46 0f42e22` exit `0` |
| 工作樹 | `git --no-optional-locks status --porcelain --untracked-files=all` exit `0`，輸出為空 |
| 規格版本 | `git rev-parse HEAD:docs/acceptance/partial-snapshot-baselines.md` 回傳 `8bb5d4ec0808adb391dabd8ca95f3d134b337d72`，符合 `acceptance-approval-v1.md:5-8` |
| Commit trailer | `git log --format='%h %B' 72e7d46..0f42e22` 顯示四筆 commit 均具備交接所列 `Refs` 與 `Phase` |
| 測試清單 | `docs/acceptance/partial-snapshot-baselines.tests.md:5-8` 對應四個案例與測試方法 |

### 本輪獨立執行的程式檢查

使用 Python 3.9.6，停用 Python bytecode 寫入及 Git 非必要鎖定。

| 檢查項目 | 實測結果 |
|---|---|
| `python3 scripts/verify_arch.py --all` | exit `0`，`PASS` |
| `python3 scripts/verify_bdd_trace.py --root .` | exit `0`，`PASS: verify_bdd_trace (0 findings)` |
| Benchmark，seed 42、budgets 8,16、trials 5，執行兩次 | 均 exit `0`，各 6,518 bytes，逐位元組一致，24 組指標 |
| Benchmark，seed 42、budgets 8,16,32、trials 5，執行兩次 | 均 exit `0`，各 9,046 bytes，逐位元組一致，36 組指標 |
| `--trials 0` | exit `2`，符合拒絕非法參數的要求 |
| `--budgets 0` | exit `2`，符合拒絕非法參數的要求 |
| 實際評分次數獨立計數 | 探測命令 exit `0`，發現 R1-01 |
| Shadow 故障路徑獨立探測 | 探測命令 exit `0`，發現 R1-02 |

### 快照功能獨立驗證

使用真實 `DecisionEngine` 與測試提供的故障注入物件，於記憶體內執行，命令 exit `0`。

| 故障情境 | 完成迭代數 | 快照節點數 | 結果 |
|---|---:|---:|---|
| 第三輪 PolicyGenerator TimeoutError | 2 | 7 | 通過 |
| 第二輪 PolicyGenerator RuntimeError | 1 | 4 | 通過 |
| FinalExecutor RuntimeError | 3 | 10 | 通過 |

上述三種情境均驗證原始例外、Schema、深拷貝隔離，以及下一次 `run()` 開頭清除舊快照的行為。對應實作位於 `src/mcts_engine/engine.py:1953-1959,2114-2116,2144-2163`。

CLI 私密路徑預檢及寫入則經靜態查核，見 `src/mcts_engine/__main__.py:706-728,832-845`，本輪未實際寫檔。

### 既有測試變更與紅燈證據

已逐項閱讀既有測試差異。

- `tests/test_active_gate.py:1800-1839,2834-2860` 將動態屬性指派改為明確指派，保留原本的異常檢查。
- `tests/test_memory_bridge.py:1087,1128,1158,1328,1372,1436,1468` 調整測試字串組合方式。
- `tests/test_memory_bridge_tw_adapter_integration.py:23-29,51-55` 調整測試 token 建立方式及 Python 3.9 寫檔相容性。

交接紀錄 `handoff-p1.md:19-23` 將上述變更列為選項 B 的授權修復。實際 diff 未發現刪除斷言或降低預期結果的情況。選項 B 的原始授權紀錄未包含於本次提供的核准文件，授權範圍仍待核對。

`red-evidence-p1.md:26-30` 記載三個新增案例原先失敗，`run-report-p1.md:39-54` 記載紅燈版本至受審版本的差異與四案通過結果。另行執行 `git diff 057b850 HEAD -- tests`，確認紅燈後的測試差異為 fallback 設定調整，未發現刪除斷言。

## 三、未驗證項目與原因

| 項目 | 原因及現有證據 |
|---|---|
| `PYTHONPATH=src python3 -m unittest discover -s tests -v` | 測試會建立暫存目錄及檔案，違反本輪嚴格唯讀限制。交接紀錄 `handoff-p1.md:38` 記載 353 tests OK，未獨立重跑。 |
| `ac_trace.py --red`、`ac_trace.py --run --red-evidence ...` | 會產生執行目錄、JUnit 與驗收證據檔案。本輪僅核對既有 `red-evidence-p1.md:9-30`、`run-report-p1.md:5-23,39-54`。 |
| CLI `run --save-search-tree` 實際私密寫入、拒覆寫及強制公開模式 | 需要建立測試設定、私密目錄及既有目標檔，見 `tests/test_partial_snapshot_baselines_bdd.py:477-540,551-648`。 |
| Benchmark `--out` | 會建立輸出檔案，見 `scripts/benchmark_baselines.py:625-629`。 |
| `git fetch origin` | 會更新 Git 參照，嚴格唯讀禁止執行。已改用本機參照及 GitHub 唯讀分支查詢。 |
| 選項 B 的獨立授權核對 | `handoff-p1.md:19-23` 有授權說明，但 `acceptance-approval-v1.md:7-25` 僅列 MCTSSB 四項案例，未列既有測試修復授權。 |

本輪未修改任何專案檔案，未執行 Git 寫入操作。

## 四、試跑觀察

1. **2027-01-02，Reviewer，草案第 4.4 節**：既有 BDD 驗收報告四案通過，但獨立觀測實際評分次數與 Shadow 呼叫次數後，發現兩項驗收盲點。後續修正應以實際呼叫計數補強測試。
2. **草案第 4.3 至 4.4 節**：本機分支及 base tag 可核對，遠端分支查詢未取得對應結果。建議交接紀錄直接附上推送後的遠端頂端核對證據。
3. **唯讀環境**：系統預設 Git 啟動時嘗試建立 `xcrun` 快取，遭沙箱拒絕。後續使用 Command Line Tools 的 Git 執行唯讀核對，完成差異與工作樹檢查。

修正 R1-01、R1-02 並完成 R1-03 的遠端版本核對後，應依草案第 4.4 節，以最新受審版本重新送審。

審查結論：需修正