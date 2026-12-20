# mcts-engine-p2-p6 第 3 輪獨立審查紀錄

本輪需修正。第 2 輪的三項阻塞均已收斂，但本輪另外重現兩項違反規格的缺陷，雙版本均可重現。

基準 SHA：adb96b42d832fa38d5c41b4004018b35b44c4907  
受審 SHA：44431bff648f7cb51124cb47517e9bb1e9095757

本輪依草案第 4.4 節及 `bdd-acceptance` 第 9 節執行完整審查，非確認輪 3C。全程唯讀，未修改檔案或執行 Git 寫入操作。

## 一、問題清單

### 1. [阻塞] 多節點逾時後的同步降級超過單輪預算

**判定依據**：第一層硬阻塞，`MCTS_S06_3` 完成條件未達。

`src/mcts_engine/parallel.py:737–746` 保留固定比例的收尾時間，但在遠端階段逾時之後，仍須依序完成所有未取得結果的節點。

- `parallel.py:923–927` 關閉逾時的 executor。
- `parallel.py:954–969` 逐節點同步補算 `Noul`。
- `parallel.py:1061–1074` 逐節點同步補算 `Score`。
- `parallel.py:1077–1119` 組裝全部結果，最後才檢查是否超過截止時間。

因此，遠端等待雖然受到限制，整輪收尾時間仍可能超過預算。

`schemas/engine-config.schema.json:40–43、91–95` 允許 `top_k >= 1`，未設定最大值，且允許 `per_round_ms` 為 1 至 2000。

#### 唯讀反例

沿用 `tests/test_system1_parallel.py:201–264` 的 `_BlockingNoulClient`，搭配正式 `System1Adapter`、`ParallelEvaluator`，使用以下條件。

- 256 個候選節點，`top_k=256`。
- `per_round_ms=20`，使用預設工作執行緒數。
- `Choice` 正常完成，`Noul` 以 `threading.Event` 阻塞。
- 使用真實 `time.monotonic()` 量測完整 `evaluate_round()` 呼叫。
- 每輪結束後釋放並回收阻塞的執行緒。

兩個版本各執行五次。

| Python | 實測整輪耗時（ms） | 超時次數 | 結束碼 |
|---|---|---:|---:|
| 3.9.6 | 25.364、28.037、25.441、23.520、25.333 | 5/5 | 1 |
| 3.15.2 | 25.027、25.485、23.233、26.297、20.121 | 5/5 | 1 |

十次均確認已進入阻塞的 `Noul`、`timed_out=True`，且回傳 256 個節點。九次連評估器自身的 `elapsed_ms` 都已超過預算。

另以 Python 3.15.2 測試 64 個節點、10 ms 預算，三次實測分別為 10.716、11.063、10.899 ms。

違反以下規格。

- `docs/acceptance/mcts-engine-p2.md:119、126` 明定整輪耗時不得超過 `per_round_ms`。
- `docs/plans/mcts-engine-p2.md:341` 要求真實單調時鐘下驗證整輪預算。
- `features/system1-degradation-rollback.feature:5–8` 要求降級後仍在預算內完成。

**修正要求**

將同步備援與結果組裝成本納入預算控制，補上多節點阻塞的真實時鐘回歸測試。若現有契約無法保證所有合法組態均符合期限，應由整合者提出規格調整，不能直接縮小測試範圍或放寬耗時斷言。

### 2. [阻塞] 本地輕量模型可將違規節點判為達標並取得滿分

**判定依據**：第一層硬阻塞，`MCTS_S06_6` 的合規備援結果要求未達。

`src/mcts_engine/heuristics.py:431–462` 的 `_normalize_fallback_noul()` 已檢查機率範圍、門檻範圍、結果列舉值及 `early_stop` 一致性，但未檢查 `outcome` 是否符合機率及門檻的裁決結果。

`src/mcts_engine/parallel.py:1080–1091` 隨後直接依 `outcome` 判定終止原因及正規化價值。

#### 唯讀反例

繼承既有 `tests/test_system1_fallback.py:159–204` 的 `_StubLocalEvaluator`，只覆寫 `noul()` 回傳內容。

```python
class Conflict(t._StubLocalEvaluator):
    def noul(self, state):
        return replace(
            super().noul(state),
            viability_probability=0.01,
            goal_probability=0.99,
            outcome="goal_reached",
            early_stop=True,
        )
```

沿用既有門檻 `0.10`、`0.90`，透過正式 `ParallelEvaluator` 選用 `local_lightweight_model`，執行單一候選節點評估。

| Python | 實際終止原因 | 實際正規化價值 | 結束碼 |
|---|---|---:|---:|
| 3.9.6 | `goal_reached` | 1.0 | 1 |
| 3.15.2 | `goal_reached` | 1.0 | 1 |

實測斷言 `assert c.terminal_reason != "goal_reached"` 均失敗。

已交叉核對既有裁決規則。

- `docs/architecture.md:111–115` 明定違規終止優先，即使達標機率偏高，違規仍須優先處理。
- `src/mcts_engine/adapter.py:594–602` 正式 Adapter 已依此順序裁決。
- `src/mcts_engine/heuristics.py:316–324` 內建 `HeuristicRules` 亦採相同規則。
- `docs/plans/mcts-engine-p2.md:116–120` 規定違規價值為 0，達標價值為 1。
- `docs/acceptance/mcts-engine-p2.md:129` 要求本地輕量評估器產出合規三原語備援結果。

**修正要求**

驗證本地模型回傳的機率、門檻、`outcome` 與 `early_stop` 是否一致。遇到矛盾結果時，應依既有契約拒絕並切換至安全備援，或依明確規格重新裁決。補上違規與達標機率同時越過門檻的回歸案例，防止違規結果被採用為滿分。

### 3. [建議] 補查本地 Choice 的機率排序一致性

`src/mcts_engine/heuristics.py:397–415` 檢查排名長度、候選 ID、重複項目及首選一致性，但沒有核對排名與機率的關係。

目前 `tests/test_system1_fallback.py:167–186、628–633` 的本地替身刻意將同機率候選反向排列，並驗證採用第二個候選。`docs/architecture.md:100` 則記載同機率依原始候選索引裁決。

建議釐清本地模型是否允許自行決定平手順序。現有文件對本地模型是否完整沿用 Adapter 的排序限制仍有解讀空間，本項未列阻塞。

## 二、第 2 輪修正收斂情形

重新核對 `../mcts-dual-system-records/mcts-engine-p2/review-p6-r2.md:8–74` 的三項阻塞，以及交接紀錄列出的其他修正。

| 前輪問題 | 本輪查證 | 結果 |
|---|---|---|
| 單一逾時連帶丟棄正常兄弟結果 | `parallel.py:172–194、921–944、1029–1052` 已區分逾時與外部中止。`test_system1_fallback.py:475–507` 驗證正常 Noul 終止結果及 Score 9.5 均保留 | 原始情境通過 |
| 本地模型阻塞拖過單輪期限 | `parallel.py:618–699` 將本地評估放入獨立執行緒池。`test_system1_parallel.py:1045–1109` 驗證兩種遠端失敗後的本地阻塞及 150 ms 上限 | 原始情境通過 |
| `shared_state_audit` 未接觸受測流程 | `test_system1_parallel.py:1160–1179、1229–1238、1468、1498、1546` 已接入實際呼叫及結果採用檢查 | 已修正 |
| 外部 `RoundGate` 未綁定評估器回滾訊號 | `parallel.py:108–140、202–225、748–757` 已於鎖內檢查綁定的回滾回呼 | 已修正 |
| 三階段完成時間判定不一致 | `parallel.py:240–255` 共用截止時間判定。`test_system1_parallel.py:776–808` 涵蓋三階段超時與收尾區間 | 已修正 |

以上相關測試均已在 Python 3.9.6、3.15.2 實際執行通過。

前輪慢速本地模型的特定缺陷已修正，但 `handoff-p6.md:6、27` 所述整輪耗時保證，仍受本輪問題 1 的反例限制。

## 三、BDD 驗收審查

### 七項案例逐案核對

以下測試路徑均位於 `tests/`。

| 案例 | 關鍵斷言與證據 | 審查結果 |
|---|---|---|
| `MCTS_S06_1` | `test_system1_parallel.py:327–372、477–489` 驗證排名、剪枝、終止態跳過 Score，並以同步屏障驗證兩階段併發 | 通過 |
| `MCTS_S06_2` | `test_system1_parallel.py:571–613、776–808` 驗證預算耗盡不提交、備援來源與三階段截止時間 | 通過 |
| `MCTS_S06_3` | `test_system1_parallel.py:860–874、1088–1109` 驗證真實耗時、非阻塞關閉及慢速本地模型 | 既有測試通過，另有問題 1 |
| `MCTS_S06_4` | `test_system1_parallel.py:1219–1267、1468–1546` 驗證取消、回滾、呼叫數及遲到結果採用 | 通過 |
| `MCTS_S06_5` | `test_system1_fallback.py:298–347、475–507` 驗證連線失敗、分數越界及混合逾時局部降級 | 通過 |
| `MCTS_S06_6` | `test_system1_fallback.py:602–654` 驗證決定性、策略切換、分數範圍及異常備援 | 既有測試通過，另有問題 2 |
| `MCTS_S06_7` | `test_system1_parallel.py:1594–1610` 比對活動執行緒集合、關閉參數與提交數量 | 通過 |

### `bdd-acceptance` 第 9 節既有七項

1. **實際使用情境**  
   七項情境與 `docs/acceptance/mcts-engine-p2.md:116–130`、`docs/plans/mcts-engine-p2.md:332–344` 對應。多節點超時及本地模型矛盾裁決仍有缺口。

2. **關鍵斷言有效性**  
   七項 `AC-ASSERT` 均有實際結果檢查，詳見上表。前輪的共享狀態斷言已接入受測流程。

3. **紅燈原因**  
   `red-p6.md:12–34` 記錄七項均因 `NotImplementedError` 失敗。以 `git grep -n NotImplementedError 7c4a8b4` 核對歷史版本，確認 `parallel.py:252`、`heuristics.py:143` 等位置為當時尚未實作的目標方法。原始 JUnit 亦有七項 error。

4. **規格與核准版本**  
   `git hash-object docs/acceptance/mcts-engine-p2.md` 實測為 `4deab446c5b95bd479db7a4718c5fe026c3ff2f2`，與 `acceptance-approval-v1.md:6`、`red-p6.md:15`、`partial-run-p6-r3.md:17` 一致。

5. **資料來源宣告**  
   `.scratch/ac-runs/5b7d9d77/data-sources.jsonl` 與 `.scratch/ac-runs/28d296b3/data-sources.jsonl` 均有七項 S06 紀錄，全部為 `fake`。實際程式使用假 client、等待事件、注入時鐘及本地模型替身，與宣告一致。真實時鐘測量仍使用正式評估流程。

6. **測試清單完整性**  
   `docs/acceptance/mcts-engine-p2.tests.md:31–37` 登記七項。以 Python 逐筆比對清單、JUnit、JSONL 的完整測試名稱，兩次執行均輸出 `7 True`，未發現 S06 漏登記或不相干測試。

7. **紅燈後斷言是否削弱**  
   `git diff --numstat 7c4a8b4 44431bf -- tests/` 顯示兩檔分別新增 166、867 行，刪除均為零。另以 AST 比對既有斷言結構，結果如下。

   | 測試檔 | 紅燈版本 | 受審版本 | 遺失既有斷言 |
   |---|---:|---:|---:|
   | `test_system1_fallback.py` | 76 | 106 | 0 |
   | `test_system1_parallel.py` | 96 | 199 | 0 |

   未發現既有斷言遭移除或替換。

### `bdd-acceptance` 第 9 節新增六項

1. **逐版核對**  
   紀錄目錄目前只有 `acceptance-approval-v1.md`。實測 `ac_trace.py --verify-chain .../acceptance-approval-v1.md` 通過，exit 0。

2. **非情境區段變動**  
   `git diff --name-status adb96b42 44431bf` 僅新增四個階段允許檔案，未修改規格或其他規則區段。

3. **4.6／4.7 驗證指令**  
   `docs/plans/mcts-engine-p2.md:479、483–486` 已載明完整 `--run`、逐版核對及最終撤銷例外。`partial-run-p6-r3.md:1–3` 明確標示部分驗收用途。實際合併指令尚未執行，無法確認最終執行參數及結束碼處理。

4. **跨階段修改有無削弱測試**  
   本次測試檔均為階段新增。紅燈至目前版本的 AST 比對未遺失既有斷言。尚未進入 squash 後的跨階段追溯。

5. **修改既有案例的分類**  
   `docs/acceptance/mcts-engine-p2.md:124–130` 七案均為「新增」，核准紀錄 `acceptance-approval-v1.md:111–117` 亦有對應登記，未發現行為變更仍列既有案例的情況。

6. **核准紀錄來源及延後驗證案例**  
   在紀錄 worktree 實測以下檢查。

   - `git branch --show-current` 輸出 `workflow-records`。
   - `git ls-files --error-unmatch -- acceptance-approval-v1.md`，exit 0。
   - `git diff --quiet HEAD -- acceptance-approval-v1.md`，exit 0。
   - `git log --oneline -- acceptance-approval-v1.md` 僅有 `98d0c66` 一筆建立紀錄。

   `partial-run-p6-r3.md:55–61、112–125` 逐案記錄七項通過。原始 JUnit 解析確認七項全部執行，沒有 error、failure 或 skipped。

   因此，即使 `partial-run-p6-r3.md:10` 顯示必驗案例為零，仍有七項實際執行證據。

## 四、驗證結果

### 本輪實際執行

全程停用 Python bytecode 寫入、移除 `AC_RUN_DIR`，並停用 Git 選用鎖定。

| 檢查項目 | Python 3.9.6 | Python 3.15.2 |
|---|---|---|
| `unittest discover -s tests -p 'test_system1_*.py'` | 13/13，exit 0 | 13/13，exit 0 |
| `scripts/verify_arch.py --all --require-clean-git` | PASS，exit 0 | PASS，exit 0 |
| 256 節點、20 ms 阻塞反例 | 5/5 超時，exit 1 | 5/5 超時，exit 1 |
| 本地模型矛盾 Noul 反例 | 失敗，exit 1 | 失敗，exit 1 |
| `ac_trace.py --verify-chain` | 未重跑 | 通過，exit 0 |
| `ac_trace.py --coverage-only` | 未重跑 | 全域不通過，exit 1 |

`--coverage-only` 的全域失敗已進一步分類。

| 缺少測試原始檔的案例群組 | 數量 |
|---|---:|
| S05 | 5 |
| S07 | 6 |
| S08 | 7 |
| S09 | 5 |
| S10 | 9 |
| S11 | 2 |
| S12 | 6 |

沒有 S06 對照錯誤。上述缺檔位於本階段允許範圍之外，且目前為分階段開發，故不另歸責於 p6。全域對照仍須如實記錄為未通過。

### Git 與交接紀錄核對

- `git rev-parse HEAD` 與指定受審版本相同。
- `git rev-parse 'mcts-engine-p2-base-v3^{}' origin/feat/mcts-engine-p2-p6` 分別符合指定基準及受審版本。
- `git diff --check adb96b42 44431bf`，exit 0。
- `git diff --quiet 44431bf --`，exit 0。
- `git diff --name-status adb96b42 44431bf` 僅新增 `heuristics.py`、`parallel.py` 及兩個測試檔，符合 `docs/plans/mcts-engine-p2.md:344–345`。
- `git log` 確認五筆階段 commit 均有 `Phase: mcts-engine-p2-p6`，包含紅燈 commit `7c4a8b4`。
- `git diff --numstat 22dab19 44431bf` 確認本輪兩個測試檔分別新增 166、416 行，均未刪行。
- 審查結束時 `git status --porcelain` 無輸出，exit 0。

## 五、未驗證項目與原因

1. **完整 171 項 unittest 未重跑**  
   `tests/test_boundary.py:98–132` 等既有測試會建立目錄及寫入檔案，與嚴格唯讀限制衝突。`handoff-p6.md:33–42` 的雙版本完整測試結果僅作交接證據。

2. **未重新執行 `ac_trace.py --red`、部分 `--run --cases` 或完整 `--run`**  
   這些模式會建立執行目錄及測試產物。本輪改以既有報告、原始 JUnit、JSONL 與歷史程式碼交叉核對。

3. **未重建紅燈 worktree**  
   `red-p6.md:23–24` 標示為事後回放。已核對歷史目標方法及原始錯誤，未獨立重建當時執行環境。

4. **未重跑交接所列全部 30／50 次壓力測試及變異測試**  
   本輪實測為雙版本既有測試與新增唯讀反例。交接紀錄 `handoff-p6.md:28、36、41` 的全部重複執行結果未獨立複驗。

5. **未查詢遠端即時狀態**  
   僅核對本機遠端追蹤參照，未執行 `fetch`。

6. **4.6、4.7 整合驗證及最終使用者驗收尚未執行**  
   本輪為階段審查，且仍有第一層硬阻塞。

## 六、試跑觀察

- 部分驗收報告的「必驗案例 0 個」容易被誤解。此次透過 `partial-run-p6-r3.md:112–125` 及原始 JUnit，確認七案均有實際執行。
- 本輪雙版本既有測試雖然全部通過，擴大合法組態範圍後仍能穩定重現整輪逾時。後續驗證應涵蓋節點數量對同步降級成本的影響。
- 目前存在第一層硬阻塞，不符合草案第 4.4 節進入單次確認輪 3C 的前提。

審查結論：需修正