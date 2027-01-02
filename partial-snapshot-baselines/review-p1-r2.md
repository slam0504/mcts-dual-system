# partial-snapshot-baselines-p1 第 2 輪審查紀錄

基準 SHA：72e7d469ff9af039bc283b479285aaf43f8cc094
受審 SHA：16cee5e3d2209bf0c1d93a849606c5d5ba5b833e

**本輪需修正。** 第 1 輪提出的五項問題均已有對應修正，獨立實測也確認預算計算、Shadow 隔離及遠端版本符合要求。但完整差異仍包含三個既有測試檔的修改，依本次明定的第一層硬阻塞規則，尚不能判定通過。

## 一、問題清單

### [阻塞] R2-01　受審範圍包含既有測試修改

**判定依據**為草案 `git-branch-workflow-draft.md:150-151` 及本次明確指定的第一層硬阻塞規則。

實測 `git diff --numstat 72e7d469 16cee5e3`，exit `0`，確認以下異動。

| 檔案 | 新增／刪除 | 實際修改 |
|---|---:|---|
| `tests/test_active_gate.py:1800-1839、2834-2860` | +62／−10 | 將動態屬性設定改為顯式初始化與指派函式 |
| `tests/test_memory_bridge.py:1087、1128、1158、1328、1372、1436、1468` | +8／−7 | 改寫虛構路徑與測試字串的建構方式 |
| `tests/test_memory_bridge_tw_adapter_integration.py:23-27、53-54` | +7／−2 | 改寫測試 token 建構方式及檔案寫入方式 |

交接紀錄 `handoff-p1.md:21-25` 將這些修改列為已授權的「選項 B」。我重新比對差異，未發現移除既有斷言或放寬預期結果。

但 `acceptance-approval-v1.md:7-14` 僅記載 MCTSSB v1 的四項案例核准，未提供選項 B 的原始授權或本次硬阻塞規則的例外。第 1 輪紀錄 `review-p1-r1.md:143、156` 也留下相同的授權查證缺口。

本輪為完整第 2 輪審查，仍須涵蓋基準版本至受審版本的全部差異。依本次明定的無條件規則，即使修改目的合理且未削弱斷言，仍須列為阻塞。

**修正要求**：將既有測試的基線修復拆出本階段，先獨立處理並建立新的審查基準。若使用者決定保留選項 B，則須明確提供允許這三個既有測試檔修改、且適用於本輪硬阻塞判定的授權，再依該指示複審。

### [建議] R2-02　寫入失敗診斷測試在特定執行環境會略過

`tests/test_partial_snapshot_baselines_bdd.py:547-597` 以 `hasattr(os, "geteuid") and os.geteuid() != 0` 決定是否執行唯讀目錄寫入失敗測試。

因此以 root 執行或沒有 `geteuid` 的環境，即使整個案例通過，也無法從一般測試結果辨識該段診斷驗證是否執行。

建議將這段驗證拆成可辨識的子測試，於環境不適用時明確回報略過原因。

目前沒有證據顯示正式功能因此失效，未符合第二層重大三條件。

## 二、第 1 輪問題逐項複驗

| 編號 | 複驗結果 | 證據 |
|---|---|---|
| R1-01 Sequential 超出評分預算 | 已修正 | `scripts/benchmark_baselines.py:323-356`，獨立計數 180 組全部符合預算 |
| R1-02 Shadow 故障與 partial snapshot 缺乏共同驗證 | 已修正 | `tests/test_partial_snapshot_baselines_bdd.py:775-817`，獨立故障注入觀察到 20 次 Shadow 呼叫、4 筆降級，快照完全相等 |
| R1-03 遠端階段分支未確認 | 已修正 | GitHub `fetch_commit` 直接查詢兩個分支，分別回傳 `72e7d469…`、`16cee5e3…` |
| R1-04 零 L1 呼叫缺乏獨立驗證 | 已修正 | `tests/test_partial_snapshot_baselines_bdd.py:943-1013`，本輪獨立追蹤未觀察到 L1 呼叫 |
| R1-05 快照寫入失敗缺乏診斷 | 已實作，執行驗證有限制 | `src/mcts_engine/__main__.py:834-853`、`tests/test_partial_snapshot_baselines_bdd.py:547-597`，實際寫入失敗情境未於本輪重跑 |

## 三、驗證結果

### 3.1 Git、規格及交接紀錄

| 檢查項目 | 實測結果 |
|---|---|
| `git rev-parse` 核對 base tag、整合分支追蹤紀錄、階段分支追蹤紀錄及 HEAD | exit `0`，全部符合指定版本 |
| GitHub 遠端分支查詢 | `feat/partial-snapshot-baselines` 與 `feat/partial-snapshot-baselines-p1` 均符合指定版本 |
| `git diff --check 72e7d469 16cee5e3` | exit `0` |
| `git --no-optional-locks status --porcelain --untracked-files=all` | exit `0`，無輸出 |
| `git log --format='%h %(trailers)' 72e7d469..16cee5e3` | 五筆 commit 均包含正確 `Refs` 與 `Phase` |
| `git rev-parse HEAD:docs/acceptance/partial-snapshot-baselines.md` | `8bb5d4ec0808adb391dabd8ca95f3d134b337d72`，與核准紀錄及驗收報告一致 |

已核對規格 `docs/acceptance/partial-snapshot-baselines.md:38-39、52、65` 與測試清單 `docs/acceptance/partial-snapshot-baselines.tests.md:5-8`，四項案例均有對應測試。

### 3.2 架構與 BDD 追蹤

以下指令皆設定 `PYTHONDONTWRITEBYTECODE=1`，使用唯讀方式執行。

| 指令 | 實測結果 |
|---|---|
| `PYTHONPATH=src python3 -B scripts/verify_arch.py --all` | exit `0`，`PASS` |
| `PYTHONPATH=src python3 -B scripts/verify_bdd_trace.py --root .` | exit `0`，`PASS: verify_bdd_trace (0 findings)` |

### 3.3 Partial snapshot 獨立故障注入

使用 Python 3.9.6，以 `python3 -B -c` 執行記憶體內測試，直接建立真實 `DecisionEngine`，沿用受審測試的故障注入元件。命令 exit `0`。

| 故障情境 | 原例外 | 已完成迭代 | 快照節點數 |
|---|---|---:|---:|
| PolicyGenerator 第 3 輪逾時 | `TimeoutError` | 2 | 7 |
| PolicyGenerator 第 2 輪失敗 | `RuntimeError` | 1 | 4 |
| 純 L2 FinalExecutor 失敗 | `RuntimeError` | 4 | 13 |
| Shadow 降級後 FinalExecutor 失敗 | `RuntimeError` | 4 | 13 |

額外斷言均通過：

- 四份快照均通過 `search-tree.schema.json` 驗證。
- 原始例外類型及訊息均保留。
- 修改取得的快照副本不影響引擎內部資料。
- 下一次 `run()` 即使在輸入檢查階段失敗，舊快照仍已清除。
- Shadow 實際呼叫 20 次、降級 4 次，故障後快照與純 L2 快照完全相等。

實測輸出為 `schema, copy, reset and equality OK`。

對應實作位於 `src/mcts_engine/engine.py:1953-1959、2114-2116、2144-2163`。

### 3.4 四基線預算、決定性及隔離

使用 Python 3.9.6 執行下列基準參數兩次，並於記憶體內比對輸出。

```bash
python3 -B scripts/benchmark_baselines.py \
  --seed 42 --budgets 8,16,32 --trials 5 --json
```

兩次皆 exit `0`，輸出均為 9,046 bytes，位元組完全一致。

另以 `sys.setprofile` 獨立計算 `evaluate_landscape_score` 實際呼叫次數，涵蓋三地形、三組預算、五次試驗及四種基線。驗證命令 exit `0`。

| 檢查項目 | 實測結果 |
|---|---:|
| 個別基線執行組數 | 180 |
| 個別執行實際評分總數 | 2,700 |
| 完整 `run_benchmark` 實際評分總數 | 2,700 |
| 實際次數與 `budget_used` 不一致 | 0 |
| 超出預算 | 0 |
| 觀察到的 `system_one`／`FastEvaluator` 呼叫 | 0 |

輸出包含 `mcts-baseline-bench/1`、`l2_only_isolation=true`、`zero_l1_calls=true`。完整 `run_benchmark` 回傳值與 CLI JSON 解析結果相等。

非法參數驗證亦符合預期。

| 參數 | exit |
|---|---:|
| `--trials 0` | 2 |
| `--budgets 0` | 2 |
| `--budgets 8,8` | 2 |
| `--budgets 8,` | 2 |

對應實作位於 `scripts/benchmark_baselines.py:267-277、323-356、461-472、485-524、561-577`。

### 3.5 交接證據核對

以下為已讀取的既有驗收證據，未計入本輪獨立執行結果。

- `red-evidence-p1.md:3-15` 記錄紅燈測試退出碼 `1`，並綁定 `057b8503…`。
- `run-report-p1.md:5-23` 記錄受審版本四項案例全部通過、退出碼 `0`、Python 3.9.6。
- `run-report-p1.md:37-55` 記錄紅燈版本關係、四項案例及關鍵斷言。
- `handoff-p1.md:45-51` 記錄全套 353 項測試通過、架構與追蹤檢查通過。

另比對紅燈版本至受審版本的測試差異，確認新增預算計數、Shadow 組合故障及寫入失敗診斷驗證，未發現移除上述四項案例的關鍵斷言。

## 四、未驗證項目與原因

| 未執行項目 | 原因與剩餘風險 |
|---|---|
| `PYTHONPATH=src python3 -m unittest discover -s tests -v` | 測試會建立及清理暫存檔案，違反嚴格唯讀限制。353 項通過僅採交接紀錄，未獨立重跑。 |
| `ac_trace.py --run --red-evidence ...` | 會建立執行目錄、JUnit 報告及資料來源紀錄，見 `run-report-p1.md:8、23`。 |
| 完整 `MCTSSB_S01_1`、`MCTSSB_S01_2` | 需建立 `.scratch`、私密目錄、設定檔及變更目錄權限，見 `tests/test_partial_snapshot_baselines_bdd.py:72-94、482-597、608-705`。 |
| CLI 私密快照實際寫入、拒覆寫及寫入失敗診斷 | 會修改檔案系統。本輪僅核對實作與既有驗收證據，見 `src/mcts_engine/__main__.py:708-730、834-853`、`src/mcts_engine/overlay.py:1311-1340`。 |
| `benchmark_baselines.py --out ...` | 會建立目錄及輸出檔，見 `scripts/benchmark_baselines.py:628-632`。 |
| `git fetch origin` | 會修改 Git 追蹤紀錄，改以 GitHub 唯讀查詢核對遠端分支，已取得相符結果。 |
| 選項 B 原始授權 | 交接紀錄有授權說明，但提供的核准紀錄未包含該項例外，詳見 R2-01。 |

## 五、試跑觀察

1. **草案第 4.4 節的既有測試修改判定**：本次基線修復具有明確技術目的，實際差異也未發現削弱斷言，但與本次無條件禁止刪改既有測試的要求衝突。後續若允許此類修復，宜在送審前保存可供獨立核對的授權內容與適用範圍。證據見 `handoff-p1.md:21-25`、`git-branch-workflow-draft.md:150-151`。
2. **唯讀環境的 Git 執行方式**：系統預設 Git 啟動時嘗試建立 `xcrun_db` 快取，遭沙箱拒絕。改用 `/Library/Developer/CommandLineTools/usr/bin/git` 後完成唯讀核對，最終工作樹檢查 exit `0` 且無輸出。
3. **遠端版本核對**：本輪透過 GitHub 唯讀介面取得整合與階段分支的實際版本，已排除第 1 輪遠端分支查詢未取得結果的問題。

本輪未執行任何 Git 寫入操作，也未修改專案或交接紀錄檔案。

審查結論：需修正