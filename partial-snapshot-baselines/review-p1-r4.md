# partial-snapshot-baselines-p1 第 4 輪審查紀錄

基準 SHA：e9111a17a8db036ddcc70b8c35f09c32d890e6e0
受審 SHA：16cee5e3d2209bf0c1d93a849606c5d5ba5b833e

**本輪通過。** 第 3 輪的既有測試修改問題已排除於本輪差異範圍之外。獨立實測的故障快照、Shadow 隔離、評測預算、決定性輸出及架構檢查均通過。需要寫檔的驗收項目已核對既有執行證據，本輪未重新執行。

## 一、問題清單

本輪未發現符合第一層硬阻塞或第二層重大三條件的問題。

### [建議] R4-01　交接紀錄補充本輪實際審查基準

`handoff-p1.md:6-9、21-25、37-43` 仍以原始 base tag 描述開發起點，狀態停留在第 1 輪修正完成。

本輪實測 `git rev-parse origin/feat/partial-snapshot-baselines origin/feat/partial-snapshot-baselines-p1`，exit `0`，兩者分別符合本輪指定的基準與受審版本。GitHub 唯讀介面查詢結果亦一致。

建議交接紀錄保留原始開發起點，另外註明第 4 輪審查基準已包含選項 B 的基線修復，避免後續接手者誤用前輪比較範圍。現有紀錄足以追溯版本，不影響本輪判定。

## 二、前輪問題與完成條件複核

### R3-01　既有測試修改

本輪重新執行 `git diff --name-status e9111a17 16cee5e3`，exit `0`，取得完整差異清單。

```text
A  docs/acceptance/partial-snapshot-baselines.tests.md
A  scripts/benchmark_baselines.py
M  src/mcts_engine/__main__.py
M  src/mcts_engine/engine.py
A  tests/test_partial_snapshot_baselines_bdd.py
```

第 3 輪指出的三支既有測試均未出現在本輪差異中。另執行 `git merge-base --is-ancestor e9111a17 16cee5e3`，exit `0`，確認基準版本為受審版本的祖先。

因此，R3-01 在本輪指定範圍內已消除，無須放寬草案第 4.4 節的硬阻塞規則。

### BDD 完成條件

已核對 `acceptance-approval-v1.md:5-9` 與 `docs/acceptance/partial-snapshot-baselines.md:38-39、52、65`。受審版本的規格雜湊為 `8bb5d4ec0808adb391dabd8ca95f3d134b337d72`，與核准紀錄一致。

| 案例 | 複核結果與證據 |
|---|---|
| MCTSSB_S01_1 | 三種故障的原例外、節點保留、Schema、狀態重置及匯出失敗處理實測通過。另驗證外部修改快照不影響引擎內部狀態。`src/mcts_engine/engine.py:1953-1959、2114-2115、2144-2163`，`tests/test_partial_snapshot_baselines_bdd.py:366-479` |
| MCTSSB_S01_2 | Shadow 故障降級與純 L2 快照一致性實測通過。公開模式拒寫及既有檔案拒覆寫已核對實作與既有驗收證據。`src/mcts_engine/__main__.py:708-730、834-854`，`src/mcts_engine/overlay.py:919、1311-1346`，`tests/test_partial_snapshot_baselines_bdd.py:655-705、708-817` |
| MCTSSB_S02_1 | 三地形、四基線、指標、非法參數、實際評分次數、零 L1 呼叫及固定種子輸出一致性均實測通過。`scripts/benchmark_baselines.py:236-277、323-356、446-558`，`tests/test_partial_snapshot_baselines_bdd.py:828-892、920-1013` |
| MCTSSB_S03_1 | 架構檢查本輪實測通過。既有測試回歸依交接紀錄及受審版本驗收報告核對。`tests/test_partial_snapshot_baselines_bdd.py:1022-1103`，`handoff-p1.md:48-50`，`run-report-p1.md:5-16` |

### 第 1 輪修正項目

| 項目 | 獨立複核結果 |
|---|---|
| R1-01 | Sequential 保留已計算的 `current_score`，實際評分次數符合回報預算。`scripts/benchmark_baselines.py:323-356` |
| R1-02 | Shadow 故障組合測試實際觸發 20 次呼叫，降級紀錄及快照一致性斷言通過。`tests/test_partial_snapshot_baselines_bdd.py:787-817` |
| R1-03 | GitHub 唯讀查詢整合與階段分支頂端，均符合本輪指定版本。 |
| R1-04 | 獨立監測評測期間的 L1 呼叫數為 `0`。`tests/test_partial_snapshot_baselines_bdd.py:943-1013` |
| R1-05 | 寫入失敗時僅輸出例外類型並重新拋出原例外。`src/mcts_engine/__main__.py:834-854`。寫檔故障情境本輪僅完成靜態查核。 |

## 三、驗證結果

### 本輪獨立執行

| 命令／檢查 | 實測結果 |
|---|---|
| `git diff --stat e9111a17 16cee5e3` | exit `0`，5 個檔案，新增 1,846 行、刪除 22 行 |
| `git diff --check e9111a17 16cee5e3` | exit `0`，無輸出 |
| `git merge-base --is-ancestor e9111a17 16cee5e3` | exit `0` |
| `git log --format='%h %s%n%(trailers)' e9111a17..16cee5e3` | exit `0`，4 個 commit 均有對應的 `Refs`、`Phase` |
| `git rev-parse HEAD:docs/acceptance/partial-snapshot-baselines.md` | exit `0`，規格雜湊符合核准紀錄 |
| `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -B scripts/verify_arch.py --all` | exit `0`，`PASS` |
| `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -B scripts/verify_bdd_trace.py --root .` | exit `0`，`PASS: verify_bdd_trace (0 findings)` |
| `git --no-optional-locks status --porcelain --untracked-files=all` | exit `0`，無輸出 |

### 唯讀功能驗證

使用 `python3 -B -c` 在記憶體中執行新增驗收測試的原始程式片段，分別以 Python 3.9.6、3.15.3 執行，兩次均為 exit `0`。

涵蓋 `tests/test_partial_snapshot_baselines_bdd.py:366-479、708-818、828-892、920-1013`，另加快照深拷貝檢查。

```text
366 479 PASS
708 818 PASS
828 892 PASS
920 1013 PASS
1200 0 6518 20
deepcopy PASS
```

實測結果如下。

- 三種引擎故障均保留符合預期的搜尋樹，狀態重置斷言通過。
- Shadow 故障及降級未改變純 L2 基準快照。
- 預算 `8,16`、各 5 trials 的完整評測實際評分 1,200 次，L1 呼叫 0 次。
- 預算 `8,16,32` 的各基線評分次數均符合回報值且未超過預算。
- 六組非法參數均回傳非零退出碼。
- 修改取出的快照內容後，再次讀取仍保留原本 10 個節點。

另使用子程序直接比較 CLI 原始輸出位元組，固定 `--seed 42 --trials 5 --json`，兩組預算各執行兩次，exit `0`。

```text
8,16 6518 identical bytes
8,16,32 9046 identical bytes
```

### 既有驗收證據

- `red-evidence-p1.md:9-16、25-30` 記載新增功能實作前，三項新增案例均因目標功能尚未具備而失敗。
- `run-report-p1.md:5-23、37-40` 記載受審版本完整 BDD 驗收 4 項通過、0 項失敗、0 項核准例外，測試指令 exit `0`。
- `handoff-p1.md:48-50` 記載受審版本完整單元測試 353 項 `OK`，架構及追蹤檢查均通過。

以上為既有執行紀錄，與本輪獨立實測分開認定。

## 四、未驗證項目與原因

| 未重新執行項目 | 原因及替代證據 |
|---|---|
| `PYTHONPATH=src python3 -m unittest discover -s tests -v` | 完整套件會建立暫存目錄與測試檔案，違反嚴格唯讀限制。既有結果見 `handoff-p1.md:48`。 |
| `ac_trace.py --run --red-evidence ...` | 會寫入驗收報告、JUnit 與資料來源紀錄。已核對 `run-report-p1.md:5-23`。 |
| `ac_trace.py --red ...` | 需要在先前版本執行並建立證據檔。已核對 `red-evidence-p1.md:9-16、25-30`。 |
| CLI 私密快照落盤、公開模式拒寫、拒覆寫及寫入權限故障 | 測試需要建立檔案、目錄或修改權限。已查核 `tests/test_partial_snapshot_baselines_bdd.py:481-597、608-705` 與對應實作。 |
| 基準腳本 `--out` | 會建立 JSON 檔案。已查核 `scripts/benchmark_baselines.py:628-632`、`tests/test_partial_snapshot_baselines_bdd.py:894-918`。 |

## 五、試跑觀察

- 本輪為一般第 4 輪，依草案 `git-branch-workflow-draft.md:131-165` 審查完整指定差異，未套用 `3C` 確認輪的範圍限制。
- 本輪指定基準已包含既有測試的基線修復，且與 GitHub 整合分支頂端一致，前輪規則衝突已解除。
- 系統預設 Git 啟動時嘗試建立 `xcrun_db` 快取，遭唯讀沙箱拒絕。後續改用 `/Library/Developer/CommandLineTools/usr/bin/git` 完成核對，最終工作樹檢查 exit `0` 且無輸出。

本輪未執行任何 Git 寫入操作，未修改專案檔案或交接紀錄。

審查結論：通過