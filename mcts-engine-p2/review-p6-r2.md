第 2 輪審查需修正。前輪兩項阻塞的原始情境已修正，但本輪另重現兩項行為缺陷，並發現一項未實際驗證共享狀態的斷言。

基準 SHA：adb96b42d832fa38d5c41b4004018b35b44c4907  
受審 SHA：22dab19ce2a555cb349ce5886d5f7b457a92091f

## 一、問題清單

### 1. [阻塞] 單一節點逾時，連帶丟棄其他已完成的正常結果

`src/mcts_engine/parallel.py:726–738`、`:810–822` 在 `wait()` 回傳未完成項目時，先執行 `gate.cancel()`，再逐一處理已完成的 future。此時 `gate.is_closed` 必然成立，因此已完成的正常結果也會被清除。

這違反 `docs/acceptance/mcts-engine-p2.md:128` 的局部降級要求，以及 `docs/plans/mcts-engine-p2.md:177` 對遲到結果的處理原則。

**唯讀反例**

使用既有 `_MixedBatchFailureClient`、正式 `System1Adapter` 與 `ParallelEvaluator`，設定兩個子節點、單輪預算 150 ms。節點 A 正常回傳 9.5，節點 B 以 `threading.Event` 阻塞。另包裝原始 `concurrent.futures.wait` 觀察完成集合，不改變其回傳值。

`python3.15 -B -c …` 實測，exit 1。

```text
a returned 9.5 at ms 5.72
done [('system1', 9.5)] pending 1
ms 123.308 timeout True
[('a', 'fallback', 6.0), ('b', 'fallback', 6.0)]
AssertionError
```

已確認 A 的結果在 `wait()` 返回時存在於完成集合，仍遭覆蓋。

**修正要求**：區分逾時前已完成的有效結果、逾時後才返回的結果，以及外部取消或回滾的結果。補上混合正常與阻塞節點的 `Noul`、`Score` 測試，確認正常節點保留原始結果與來源。

### 2. [阻塞] 本地模型在預算耗盡前啟動，仍可能拖過整輪截止時間

`src/mcts_engine/parallel.py:516–524` 僅在選擇備援評估器時檢查剩餘預算。只要當下仍有餘裕，就可能同步呼叫本地模型。

`src/mcts_engine/heuristics.py:526`、`:535`、`:544` 的本地模型呼叫沒有等待上限。`src/mcts_engine/parallel.py:885–896` 回傳結果時，也未依實際超時狀態修正 `timed_out`。

`docs/acceptance/mcts-engine-p2.md:116–119` 明定整輪耗時不得超過 `per_round_ms`。

**唯讀反例**

設定單輪預算 150 ms，正常節點 A 回傳 9.5，節點 B 的遠端 `Score` 發生連線錯誤。注入的 `local_lightweight_model.score()` 耗時 250 ms，回傳合法分數。

`python3.15 -B -c …` 實測，exit 1。

```text
a returned 9.5 at ms 6.21
ms 263.05 timeout False
[('a', 'system1', 9.5), ('b', 'fallback', 9.1)]
AssertionError
```

實際耗時超出預算 113.05 ms，結果仍標示 `timed_out=False`。

**修正要求**：讓本地評估也受整輪截止時間約束，逾時後使用 `HeuristicRules`，並正確標記逾時。補上「預算尚有餘裕時發生局部錯誤，本地模型隨後阻塞」的測試。

### 3. [阻塞] MCTS_S06_4 的共享狀態斷言未接觸受測程式

`tests/test_system1_parallel.py:823` 建立：

```python
shared_state_audit: List[str] = ["clean-initial-marker"]
```

`:931` 再驗證該串列仍等於初始值。

實測 `rg -n 'shared_state_audit' tests/test_system1_parallel.py`，exit 0，僅找到上述兩處。該串列沒有傳入評估器、worker、回呼或任何可能改寫它的執行路徑。

即使受測程式發生共享狀態污染，此斷言仍會通過。其他派發計數與在途結果斷言具有驗證價值，但這一項無法證明 `docs/acceptance/mcts-engine-p2.md:127`、`docs/plans/mcts-engine-p2.md:342` 要求的共享狀態零改寫。

依草案第 4.4 節假測試判定，列為第一層阻塞。

**修正要求**：改以實際參與受測流程的可觀察狀態驗證，例如取消前後的有效結果、可變狀態寫入紀錄或實際回呼副作用，並確認引入錯誤寫入時測試確實會失敗。

## 二、前輪問題收斂情形

| 前輪項目 | 本輪判定 | 查證證據 |
|---|---|---|
| 預算已耗盡仍呼叫本地模型 | 原始反例已修正，另有阻塞 2 | `parallel.py:516–524`、`test_system1_parallel.py:647–674` |
| 取消後才完成的遠端結果仍被採用 | 原始反例已修正，另有阻塞 1 | `parallel.py:228、252、276、640–642、736–738、820–822`，測試 `:1093–1130` |
| 包裝單調時鐘的等待時間計算 | 已移除時鐘身分判斷，新增測試通過 | `parallel.py:526–538`、`test_system1_parallel.py:741–805` |
| 實際跨節點平行度 | 已補強並通過 | `test_system1_parallel.py:368–369、410–412、438–440、484–485` |

前輪審查紀錄 `../mcts-dual-system-records/mcts-engine-p2/review-p6-r1.md:8–30` 所列兩項原始缺陷，均已重新對照程式與新增測試。交接紀錄 `handoff-p6.md:23–25` 對整輪預算及結果處理的保證，仍須依本輪反例修正。

## 三、BDD 驗收審查

### 七項案例逐案核對

以下 `parallel`、`fallback` 分別指 `tests/test_system1_parallel.py`、`tests/test_system1_fallback.py`。

| 案例 | 關鍵斷言與查證結果 |
|---|---|
| MCTS_S06_1 | `parallel:327–367、368–485` 驗證終止節點跳過 Score、順序及雙階段實際平行度。通過。 |
| MCTS_S06_2 | `parallel:571–606、659–674` 驗證耗盡時零提交、零本地模型呼叫及備援來源。通過。 |
| MCTS_S06_3 | `parallel:726–739、800–805` 驗證遠端阻塞、包裝時鐘及非等待式關閉。既有情境通過，整輪預算仍有阻塞 2。 |
| MCTS_S06_4 | `parallel:911–931、1093–1130` 驗證取消、回滾與在途結果。共享狀態斷言存在阻塞 3。 |
| MCTS_S06_5 | `fallback:298–341` 驗證連線例外及越界分數的局部降級。未涵蓋正常節點與逾時節點並存，見阻塞 1。 |
| MCTS_S06_6 | `fallback:436–490` 驗證決定性、策略切換與本地模型呼叫。既有情境通過。 |
| MCTS_S06_7 | `parallel:1179–1194` 比對執行緒集合、提交次數及 `shutdown(wait=True)`。通過。 |

### bdd-acceptance 第 9 節既有七項

1. **實際使用情境**：七案與 `docs/acceptance/mcts-engine-p2.md:124–130` 對應，另有兩項本輪重現的情境缺口。
2. **關鍵斷言**：逐案結果如上，S06_4 有無效斷言。
3. **紅燈原因**：`red-p6.md:12–23、28–34` 記錄七案均因 `NotImplementedError` 失敗。另解析原始 `5b7d9d77/junit.xml`，確認六案落在紅燈版本 `parallel.py:252`，一案落在 `heuristics.py:143`，符合目標方法尚未實作。
4. **規格與核准版本**：`git hash-object docs/acceptance/mcts-engine-p2.md` 實測為 `4deab446c5b95bd479db7a4718c5fe026c3ff2f2`，與 `acceptance-approval-v1.md:6`、`red-p6.md:15`、`partial-run-p6-r2.md:17` 一致。
5. **資料來源**：解析 `.scratch/ac-runs/{5b7d9d77,f43461b3}/data-sources.jsonl`，兩次各七筆，全部為 `fake`，與測試使用的替身、時鐘及事件同步機制一致。
6. **測試清單**：`docs/acceptance/mcts-engine-p2.tests.md:31–37` 登記七項。以 Python 逐筆對照兩次執行資料，七項名稱均匹配。
7. **紅燈後測試修改**：`git diff --numstat 7c4a8b45 HEAD -- tests` 實測僅 `451 0 tests/test_system1_parallel.py`。四處新增區塊均為補強，沒有刪除原有斷言。阻塞 3 為原有斷言本身的問題。

### bdd-acceptance 第 9 節新增六項

1. **逐版核對**：紀錄目錄只有 v1。以完整 `acceptance-approval-v*.md` 清單執行 `ac_trace.py --verify-chain`，exit 0，輸出 `v1：通過`。
2. **非情境區段**：`git diff --exit-code adb96b42 HEAD -- docs/acceptance`，exit 0，未修改規格或測試清單。
3. **4.6／4.7 驗證規劃**：`docs/plans/mcts-engine-p2.md:479–483` 要求完整驗收及逐版核對。`partial-run-p6-r2.md:1–3` 明確標記部分驗收不得用於合併驗收。後續實際執行指令尚待整合階段查證。
4. **跨階段斷言完整性**：分別以 p1 至 p4 的 `Reviewed-SHA` 對 HEAD 執行 `git diff --exit-code --stat --diff-filter=MD … HEAD -- tests`，全部 exit 0，未發現既有測試遭修改或刪除。
5. **既有案例重新分類**：`docs/acceptance/mcts-engine-p2.md:124–130` 七案皆標為新增，本輪沒有重分類。
6. **核准紀錄與延後驗證**：紀錄 worktree 的 `git ls-files --error-unmatch`、`git diff --quiet HEAD` 均通過，`git log -- acceptance-approval-v1.md` 僅有 `98d0c66`。`partial-run-p6-r2.md:112–125` 七案例均實際執行通過，原始 `f43461b3/junit.xml` 亦確認七案均無失敗、錯誤或跳過。

須注意 `partial-run-p6-r2.md:9–10` 記錄的是指定七案、必驗零案、核准例外七案。因此可以確認七項測試實際通過，但不能據此認定完整驗收已通過。

## 四、驗證結果

本輪停用 Python bytecode 寫入、移除 `AC_RUN_DIR`，並停用 Git 選用鎖定。

| 實測項目 | Python 3.9.6 | Python 3.15.2 |
|---|---|---|
| `unittest discover -s tests -p 'test_system1_*.py'` | 13/13，exit 0 | 13/13，exit 0 |
| `unittest discover -s tests -p test_engine_pysyntax.py` | 1/1，exit 0 | 1/1，exit 0 |
| `scripts/verify_arch.py --all --require-clean-git` | PASS，exit 0 | PASS，exit 0 |
| S06_2 獨立程序連跑 50 次 | 50/50，exit 0 | 50/50，exit 0 |
| 正常與逾時節點混合反例 | 未執行 | 失敗，exit 1 |
| 慢速本地模型反例 | 未執行 | 失敗，exit 1 |

其他查證結果：

- `git diff --check adb96b42 HEAD`，exit 0。
- `git diff --name-status adb96b42 HEAD`，exit 0，僅新增規劃書 `docs/plans/mcts-engine-p2.md:344` 允許的四個檔案。
- `git rev-parse 'mcts-engine-p2-base-v3^{}'` 與指定基準一致。本機 `origin/feat/mcts-engine-p2-p6` 追蹤參照與受審版本一致。
- `git log` 確認四筆階段 commit 均有 `Phase: mcts-engine-p2-p6`，包含紅燈 commit `7c4a8b4`。
- `git status --porcelain` 審查結束時無輸出，exit 0。

## 五、未驗證項目與原因

- 未重跑完整 `unittest discover -s tests -v`。既有測試包含建立測試 repository 及寫檔操作，例如 `tests/test_boundary.py:121–129`、`tests/test_docs_content.py:262`，受嚴格唯讀限制。
- 未重跑 `ac_trace.py --red`、`ac_trace.py --run --cases …` 或完整 `--run`。這些指令會建立執行證據與報告，本輪改讀既有報告及原始 JUnit、JSONL。
- 未獨立重建紅燈版本的 worktree。紅燈報告標記為事後回放，已核對歷史原始碼及保留的執行結果。
- 未重跑交接所列 Python 3.15 全部 `test_engine_*.py`，本輪實測限於語法檢查及 System 1 測試。
- 未連線查詢遠端即時分支狀態，僅核對本機遠端追蹤參照。
- 4.6、4.7 完整整合驗收及最終使用者驗收尚未執行。

## 六、試跑觀察

系統 Git 啟動器嘗試建立 `/tmp/xcrun_db-*` 快取時遭唯讀環境拒絕。後續直接使用 Command Line Tools 的 Git 執行檔完成查證，未提升權限。

既有七案、雙版本測試及架構檢查均通過，但額外反例確認局部降級與單輪預算仍有缺陷。上述三項均符合草案第 4.4 節第一層阻塞條件，本輪不適用確認輪 3C。

審查結論：需修正