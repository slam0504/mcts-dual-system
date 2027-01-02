# partial-snapshot-baselines-p1 第 3 輪審查紀錄

基準 SHA：72e7d469ff9af039bc283b479285aaf43f8cc094
受審 SHA：16cee5e3d2209bf0c1d93a849606c5d5ba5b833e

**本輪需修正。** 功能實作、預算計算、Shadow 隔離及遠端版本核對均符合本輪可驗證的要求。第 2 輪缺少的選項 B 授權紀錄也已補齊，但授權內容與本次明定的無條件硬阻塞規則仍有衝突。

## 一、問題清單

### [阻塞] R3-01　既有測試修改與本輪硬阻塞規則衝突

依據 `git-branch-workflow-draft.md:148-155` 及本次明確指示，刪改既有測試屬第一層無條件硬阻塞。

實測 `git diff --numstat 72e7d469 16cee5e3`，exit `0`，確認以下異動仍包含在完整受審範圍。

| 檔案 | 新增／刪除 | 實際修改 |
|---|---:|---|
| `tests/test_active_gate.py:1800-1839、2834-2860` | +62／−10 | 動態屬性設定改為明確初始化及指派函式 |
| `tests/test_memory_bridge.py:1087、1128、1158、1328、1372、1436、1468` | +8／−7 | 調整虛構路徑與測試字串的建構方式 |
| `tests/test_memory_bridge_tw_adapter_integration.py:23-27、53-54` | +7／−2 | 調整測試 token 建構方式及 Python 3.9 檔案寫入相容性 |

**對抗查證結果**

- `baseline-fix-authorization.md:3-11` 已記載使用者選擇 B、授權原因、三個檔案的範圍及禁止削弱斷言的限制，並明確主張這些修改不構成未授權修改。第 2 輪指出的授權證據缺口已補齊。
- 本輪獨立使用 Python AST（抽象語法樹）比對基準版本與目前版本的測試方法名稱及斷言結構，exit `0`。

| 檔案 | 測試方法數 | 斷言數 | 比對結果 |
|---|---:|---:|---|
| `test_active_gate.py` | 21 | 274 | 一致 |
| `test_memory_bridge.py` | 18 | 202 | 一致 |
| `test_memory_bridge_tw_adapter_integration.py` | 2 | 32 | 一致 |

另行核對 `_BoxClient` 的實際呼叫參數及五項異常容器注入，未發現既有測試意圖被削弱。證據見 `tests/test_active_gate.py:1959-1994、2834-2864`。

**判定理由**

本輪可以確認三個檔案具有授權依據，且未發現刪除或削弱斷言。然而，本次直接指定的硬阻塞條件為「刪改既有測試」，未限定為「未經授權刪改既有測試」。交接附件中的判定指引無法自行覆寫當前對話的明確要求。

**修正要求**

若維持選項 B，需由使用者在送審指示中明確排除上述三個檔案已授權且未削弱斷言的等價修復。若維持目前無條件規則，則須將基線修復獨立處理後重新建立審查基準。

目前沒有證據支持要求重寫這三項修復的技術內容。

## 二、完成條件與前輪問題複核

| 項目 | 複核結果與證據 |
|---|---|
| MCTSSB_S01_1 | 引擎故障快照、Schema、節點數、狀態重置及原例外保留的唯讀測試片段通過。`src/mcts_engine/engine.py:1953-1959、2114-2115、2144-2163`，`tests/test_partial_snapshot_baselines_bdd.py:366-479` |
| MCTSSB_S01_2 | Shadow 故障、降級與純 L2 快照一致性實測通過。私密寫入及拒覆寫完成靜態查核。`tests/test_partial_snapshot_baselines_bdd.py:702-705、708-818` |
| MCTSSB_S02_1 | 決定性輸出、指標、非法參數、實際評分次數及零 L1 呼叫實測通過。`tests/test_partial_snapshot_baselines_bdd.py:828-892、920-1013` |
| MCTSSB_S03_1 | 架構檢查本輪通過。全套回歸依交接與驗收報告確認先前執行結果，本輪未完整重跑。`handoff-p1.md:48-50`、`run-report-p1.md:5-16` |
| R1-01 | Sequential 已保留 `current_score`，實測評分次數符合預算。`scripts/benchmark_baselines.py:323-356` |
| R1-02 | 組合故障測試確實驗證 Shadow 呼叫、降級及快照一致。`tests/test_partial_snapshot_baselines_bdd.py:774-817` |
| R1-03 | GitHub 唯讀介面查詢整合與階段分支，分別回傳 `72e7d469`、`16cee5e3` 開頭的完整版本，與指定版本一致。 |
| R1-04 | 實際監測基準評測期間的 L1 呼叫數為 `0`。`tests/test_partial_snapshot_baselines_bdd.py:943-1013` |
| R1-05 | 寫入失敗時僅輸出例外類型並重新拋出原例外。`src/mcts_engine/__main__.py:834-854`。本輪未重跑需要寫檔的故障測試。 |
| R2-01 | 授權證據已補齊，測試斷言未發現削弱。硬阻塞規則衝突詳見 R3-01。 |

未發現其他符合雙層阻塞判定的問題。

## 三、驗證結果

### 本輪獨立實測

| 命令／檢查 | 結果 |
|---|---|
| `git diff --check 72e7d469 16cee5e3` | exit `0`，無輸出 |
| `git diff --stat 72e7d469 16cee5e3` | exit `0`，8 個檔案，新增 1,923 行、刪除 41 行 |
| `git log --format='%s%n%b' 72e7d469..16cee5e3` | exit `0`，5 個 commit 均有對應 `Refs`、`Phase` |
| `git rev-parse HEAD:docs/acceptance/partial-snapshot-baselines.md` | exit `0`，規格雜湊 `8bb5d4ec0808adb391dabd8ca95f3d134b337d72`，與 `acceptance-approval-v1.md:5-8` 一致 |
| `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -B scripts/verify_arch.py --all` | exit `0`，`PASS` |
| `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -B scripts/verify_bdd_trace.py --root .` | exit `0`，`PASS: verify_bdd_trace (0 findings)` |
| Python AST 既有測試比對 | exit `0`，41 個測試方法及 508 個斷言結構一致 |
| `git --no-optional-locks status --porcelain --untracked-files=all` | exit `0`，無輸出 |

### 唯讀功能試跑

以 `python3 -B -c` 在記憶體中執行新增驗收測試內不涉及檔案寫入的原始程式片段，涵蓋 `tests/test_partial_snapshot_baselines_bdd.py:366-479、708-818、828-892、920-1013`。

最終執行 exit `0`，實測輸出如下。

```text
366 479 PASS
708 818 PASS
828 892 PASS
920 1013 PASS
1200 0
6518 identical
```

- 三類引擎故障及快照狀態重置斷言通過。
- Shadow 故障降級與純 L2 快照一致性斷言通過。
- 基準評測實際評分 1,200 次，監測到的 L1 呼叫為 0 次。
- 固定 seed 的兩次 CLI 輸出均為 6,518 bytes，逐位元組一致。
- 六組非法參數皆符合非零退出碼要求。

首次擷取測試片段時因起始行選錯產生 `IndentationError`，exit `1`。更正擷取範圍後重新執行上述全部片段，exit `0`。未修改受審程式碼。

## 四、未驗證項目與原因

| 未執行項目 | 原因及替代證據 |
|---|---|
| `PYTHONPATH=src python3 -m unittest discover -s tests -v` | 完整套件會建立暫存目錄及測試檔案，違反嚴格唯讀要求。`handoff-p1.md:48` 記載先前 353 tests `OK`。 |
| `ac_trace.py --run --red-evidence ...` | 會建立驗收報告、JUnit 與資料來源紀錄。已讀取 `run-report-p1.md:5-23`，受審版本記載 4 個案例全部通過、exit `0`。 |
| `ac_trace.py --red ...` | 需要對先前版本執行並產生證據檔。已讀取 `red-evidence-p1.md:3-15、28-30`。 |
| CLI 私密快照寫入、公開模式拒寫、既有檔案拒覆寫、唯讀子目錄故障 | 測試會建立檔案、目錄及修改權限。相關位置為 `tests/test_partial_snapshot_baselines_bdd.py:481-597、599-705`。已核對 `src/mcts_engine/__main__.py:697-730、834-854` 與 `src/mcts_engine/overlay.py:919、1311-1343`。 |
| 基準腳本 `--out` | 會實際建立 JSON 檔案。`scripts/benchmark_baselines.py:627-633`、`tests/test_partial_snapshot_baselines_bdd.py:894-918`。 |
| Python 3.9.6 完整環境回歸 | 本輪未重建指定環境。既有驗收環境記載於 `run-report-p1.md:16-17`。 |

上述未執行項目均未計入本輪獨立實測通過項目。

## 五、試跑觀察

- **授權紀錄與審查指示需要一致。** `baseline-fix-authorization.md:6-11` 已提供第 2 輪要求補充的證據。後續若允許此類例外，送審指示應同步載明適用範圍，避免在相同版本重複遇到規則衝突。
- **唯讀 Git 執行環境。** 系統預設 Git 啟動時嘗試建立 `xcrun_db` 快取，遭沙箱拒絕。後續使用 `/Library/Developer/CommandLineTools/usr/bin/git` 完成唯讀核對，最終工作樹檢查 exit `0` 且無輸出。
- 本輪為一般第 3 輪，依 `git-branch-workflow-draft.md:150-156` 審查完整差異。由於仍有第一層硬阻塞，目前不符合 `3C` 確認輪的前提。

本輪未執行任何 Git 寫入操作，未修改專案檔案或交接紀錄。

審查結論：需修正