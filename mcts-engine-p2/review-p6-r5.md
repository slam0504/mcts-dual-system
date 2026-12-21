# mcts-engine-p2-p6 第 5 輪獨立審查紀錄

基準 SHA：33a08110888f2be5d807c4a9041824ec4180e61c
受審 SHA：1e2d7d79a83ed7a11691cb24fde46a8f9adfa3cd

**本輪需修正，共 2 項阻塞、1 項建議。** 第 4 輪的本地模型門檻問題已修正，原長描述反例也已通過，但在使用者核准的 C7 操作包絡線內，仍能穩定重現單輪超時。此外，遠端評估器與引擎設定不一致時，仍可能提前判定達標。

本輪依草案第 4.4 節進行完整審查，未採用確認輪 `3C` 的限縮範圍。

## 一、問題清單

### 1. [阻塞] C7 操作包絡線內，重複出現的部分詞彙仍使同步降級超過單輪硬時限

**第一層硬阻塞。** `MCTS_S06_3` 完成條件未達。

**規格依據**

- `docs/plans/mcts-engine-p2.md:179–182` 明定單輪預算至少 20 ms、候選數與 Top-K 均不超過 256、單一候選描述加既有歷史文字不超過 4,096 字元時，整輪耗時須符合硬時限。
- `docs/acceptance/mcts-engine-p2.md:126` 要求遠端阻塞降級後，單輪總耗時仍不得超過預算。

**程式證據**

- `src/mcts_engine/parallel.py:851–863` 依節點數與文字總量估算同步收尾時間。
- `src/mcts_engine/parallel.py:1312–1325` 在預設子節點快照及逾時降級路徑呼叫 `_evaluate_default_siblings_fast`。
- `src/mcts_engine/heuristics.py:238–258` 的 `_count_exact_tokens` 對每個目標詞反覆執行 `find()`，遇到部分匹配但不符合詞邊界時，從下一個字元繼續搜尋。
- `src/mcts_engine/heuristics.py:724–737` 對各個尚未終止的子節點執行上述比對。

因此，即使描述長度相同，目標詞在描述中出現的頻率及詞邊界分布仍會影響同步計算成本。

**獨立實測反例**

沿用 `tests/test_system1_parallel.py:201–263` 的 `_BlockingNoulClient`、實際 `System1Adapter`、預設四個工作執行緒與 `time.monotonic`。

```python
goal = "Record a data sample"
history = ("root-step",)

candidates = tuple(
    Candidate(
        f"mn_long_{j}",
        f"Multi-node branch {i} {j} "
        + "validate data and append metadata " * 90,
    )
    for j in range(256)
)
```

- `per_round_ms=20`
- `top_k=256`
- 單一描述加既有歷史最多 **3,093 字元**
- 每輪更換索引，避免沿用完全相同的描述。
- 每輪均確認 `Choice` 來源為 `system1`、已進入阻塞的 `Noul`、`timed_out=True`、完整回傳 256 個節點。
- 量測結束後釋放事件並回收工作執行緒。

| Python | 外部實測耗時（ms） | 回傳 elapsed_ms（ms） | 結果 |
|---|---|---|---|
| 3.9.6 | 46.990、47.079、46.492 | 46.742、46.822、46.126 | 3/3 超時 |
| 3.15.2 | 23.882、24.457、24.143 | 23.730、24.287、23.973 | 3/3 超時 |

雙版本執行 `assert elapsed_ms <= 20` 均為 exit 1。

**對照實驗**

保持候選描述、節點數與預算不變，將目標改為 `"Enforce 20ms budget across 256 long-description nodes"`。

| Python | 外部實測耗時（ms） | 結果 |
|---|---|---|
| 3.9.6 | 14.411、12.531、12.039 | 3/3 通過 |
| 3.15.2 | 13.223、11.725、11.380 | 3/3 通過 |

對照結果支持文字匹配內容會影響收尾成本的判斷。兩組輸入均在核准包絡線內，不能以超出操作範圍排除此反例。

**修正要求**

改善重複部分匹配的最壞情況成本，並將上述反例加入 `MCTS_S06_3`。保留既有詞邊界語意、完整節點回傳與雙版本真實時鐘斷言。

### 2. [阻塞] 遠端 Noul 未核對引擎設定的門檻，仍可提前終止並取得滿分

**第一層硬阻塞。** 引擎設定的早停判定未確實套用，會產生錯誤終止結果。

**規格依據**

- `features/early-stopping.feature:11–25` 依引擎設定的達標門檻區分提前終止與繼續評估。
- `docs/plans/mcts-engine-p2.md:145–148、305` 要求 `Noul` 依早停設定執行三態裁決。
- `fixtures/engine-config/valid-shadow.json:9–10` 的合規門檻為 `0.10`，達標門檻為 `0.95`。

**程式證據**

- `src/mcts_engine/adapter.py:192–193` 的預設達標門檻為 `0.90`。
- `src/mcts_engine/parallel.py:635–661` 的 `ParallelEvaluator.from_config()` 接受已建立的 adapter，並依引擎設定建立備援規則。
- `src/mcts_engine/parallel.py:313–349` 呼叫 `adapter.noul()` 時未傳入引擎設定的兩項門檻。
- `src/mcts_engine/parallel.py:444–484` 只依遠端結果自行宣告的 `applied_thresholds` 重算三態，未與引擎設定交叉核對。
- `src/mcts_engine/parallel.py:1596–1601` 將 `goal_reached` 直接轉成終止節點及滿分 `1.0`。

**獨立實測反例**

使用既有 `_StateRoutedClient`、真實 `System1Adapter` 與 `valid-shadow.json`，注入以下回應。

| 欄位 | 值 |
|---|---:|
| 引擎達標門檻 | 0.95 |
| Adapter 預設達標門檻 | 0.90 |
| 合規可行性 | 0.94 |
| 目標達成機率 | 0.92 |
| 後續 Score | 6.4 |

比較兩種公開建構方式，兩者均透過 `ParallelEvaluator.from_config(adapter, cfg)` 執行。

| Adapter 建構方式 | 實際結果 | normalized_value | Score 呼叫 |
|---|---|---:|---|
| `System1Adapter.from_config(client, cfg)` | `continue` | 0.6 | `['x']` |
| `System1Adapter(client, model_id=...)` | `goal_reached` | 1.0 | `[]` |

Python 3.9.6 與 3.15.2 均重現，`assert not r.is_terminal` 均為 exit 1。

本輪新增的本地模型門檻檢查確實有效，但相同的設定一致性要求仍未涵蓋遠端路徑。

**修正要求**

確保透過 `ParallelEvaluator.from_config()` 建立的評估器，在遠端 `Noul` 路徑也遵循引擎設定的雙門檻。補上 adapter 與引擎門檻不一致的測試，驗證不會錯誤終止、跳過 Score 或取得滿分。

### 3. [建議] 長描述測試的情境名稱與實際字元量不一致

`tests/test_system1_parallel.py:1469–1477` 將情境命名為 `long_descriptions_256x1800_20ms`，實際描述使用 `"check input and record outcome " * 45`。

本輪依相同公式實測，最長描述加 `"root-step"` 合計 **1,428 字元**。

`handoff-p6.md:7、37、43` 另提及 1,800 字元壓力驗證，但現有追蹤測試的輸入無法直接支持該字元量。

建議以實際長度命名，或直接斷言測試輸入長度，方便後續審查辨識涵蓋範圍。此項本身不影響既有測試結果。

## 二、第 4 輪修正收斂情形

| 前輪問題 | 本輪判定 | 查證證據 |
|---|---|---|
| 長描述逾時 | 部分修正，仍阻塞 | `review-p6-r4.md:21–52` 的原描述公式，雙版本重新量測均通過。但本輪問題 1 在核准包絡線內仍失敗。 |
| 本地模型降低達標門檻 | 已修正 | `src/mcts_engine/heuristics.py:852–866、950–963` 依引擎兩項門檻重算裁決。`tests/test_system1_fallback.py:924–969` 涵蓋兩組反例，雙版本通過。 |
| 本地及遠端 Choice 同機率排序 | 已修正 | `src/mcts_engine/heuristics.py:789–799`、`src/mcts_engine/parallel.py:430–440` 均依原始候選索引裁決。`tests/test_system1_fallback.py:854–922` 驗證反向平手遭攔截。 |
| 單步歷史目標詞重疊 | 已修正 | `src/mcts_engine/heuristics.py:318–322` 保留空前綴的目標詞數。`tests/test_system1_fallback.py:975–997` 固定驗證 8.0、7.0、6.0。 |
| 移除 worker 未使用的截止時間參數 | 已修正 | `src/mcts_engine/parallel.py:244–257、274–387` 已移除相關參數。 |

另外，前輪使用的 1,024 節點反例超過目前核准的 256 節點上限，本輪未將其列為硬時限違規。判定依據為 `docs/plans/mcts-engine-p2.md:181–182`。

## 三、變更範圍與交接核對

### 3.1 Git 與檔案邊界

實測 `git diff --name-status` 僅有以下四個新增檔案。

```text
A  src/mcts_engine/heuristics.py
A  src/mcts_engine/parallel.py
A  tests/test_system1_fallback.py
A  tests/test_system1_parallel.py
```

符合 `docs/plans/mcts-engine-p2.md:349–350` 的允許修改範圍。

| 檢查 | 實測結果 |
|---|---|
| `git rev-parse HEAD` | 與送審版本相符 |
| `git rev-parse origin/feat/mcts-engine-p2-p6` | 本機遠端追蹤分支與送審版本相符 |
| `git merge-base --is-ancestor 33a0811 HEAD` | exit 0 |
| `git merge-base --is-ancestor 7c4a8b4 HEAD` | exit 0 |
| `git diff --check 33a0811 HEAD` | exit 0 |
| `git diff --quiet HEAD` | exit 0 |
| `git status --porcelain --untracked-files=all` | 無輸出 |

`git log --format` 實測基準至受審版本共八筆階段 commit，均含 `Phase: mcts-engine-p2-p6`。

### 3.2 交接紀錄

`handoff-p6.md:13–23、46–51` 所載階段版本、紅燈祖先、變更檔案與本機狀態均與本輪查證一致。

`handoff-p6.md:4–6` 的同分排序、本地雙門檻及單步計分修正均有實作與測試支持。

`handoff-p6.md:1、7` 對全部阻塞已修正及單輪預算保障的描述，超出本輪獨立實測支持的範圍。

## 四、BDD 驗收審查

依 `bdd-acceptance` 第 9 節核對既有七項與新增六項。

以下紀錄檔均位於 `../mcts-dual-system-records/mcts-engine-p2/`。

### 4.1 既有七項

**1、2. 使用情境與關鍵斷言**

| 案例 | 查證結果 | 證據 |
|---|---|---|
| `MCTS_S06_1` | 有驗證階段順序、保序、終止節點跳過 Score，以及實際平行執行 | `tests/test_system1_parallel.py:327–369、463–475` |
| `MCTS_S06_2` | 有驗證預算耗盡時零提交及遲到 Choice 捨棄 | `tests/test_system1_parallel.py:550–635` |
| `MCTS_S06_3` | 有使用真實時鐘、事件阻塞及非阻塞關閉。既有測試通過，完成條件仍有問題 1 | `tests/test_system1_parallel.py:1148–1165、1403–1523` |
| `MCTS_S06_4` | 有驗證取消與回滾後的呼叫數、派發數、共享狀態及在途結果 | `tests/test_system1_parallel.py:1541–1651、1661–1692` |
| `MCTS_S06_5` | 有驗證個別連線失敗及越界分數的局部降級 | `tests/test_system1_fallback.py:280–350` |
| `MCTS_S06_6` | 有驗證決定性、策略切換、固定分數、同分排序及本地門檻 | `tests/test_system1_fallback.py:607–719、854–1029` |
| `MCTS_S06_7` | 有驗證 `shutdown(wait=True)` 與執行緒集合相同 | `tests/test_system1_parallel.py:2015–2024` |

`tests/test_system1_parallel.py:57–80、368–369` 使用真正的 `ThreadPoolExecutor` 與同步屏障。未發現以 mock 取代主要平行執行邏輯的情況。

**3. 紅燈原因**

`red-p6.md:12–23、28–34` 記錄七案全部因 `NotImplementedError` 失敗。

本輪另解析 `.scratch/ac-runs/5b7d9d77/junit.xml`，實測共 171 項測試，七項錯誤均為 S06。

- S06_1～5、S06_7 的 traceback 指向紅燈版本 `src/mcts_engine/parallel.py:252`。
- S06_6 指向紅燈版本 `src/mcts_engine/heuristics.py:143`。

以 `git show 7c4a8b4:<檔案>` 核對，對應方法確實尚未實作。未發現因匯入、環境或測試資料缺漏造成的假紅燈。

**4. 規格與核准版本**

`git rev-parse HEAD:docs/acceptance/mcts-engine-p2.md` 實測輸出：

```text
4deab446c5b95bd479db7a4718c5fe026c3ff2f2
```

與 `red-p6.md:14–16`、`partial-run-p6-r5.md:16–18` 一致。

`git diff --quiet 7c4a8b4 HEAD -- docs/acceptance/mcts-engine-p2.md` 為 exit 0。

**5. 資料來源宣告**

實際解析兩份 `data-sources.jsonl`。

| 執行目錄 | S06 筆數 | 資料模式 | 測試識別核對 |
|---|---:|---|---|
| `.scratch/ac-runs/5b7d9d77` | 7 | 全部 `fake` | 相符 |
| `.scratch/ac-runs/081c9a78` | 7 | 全部 `fake` | 相符 |

宣告與 `tests/test_system1_parallel.py:28–37、201–263`、`tests/test_system1_fallback.py:39–48、514–529` 的測試方式一致。

**6. 測試清單完整性**

`docs/acceptance/mcts-engine-p2.tests.md:31–37` 登記七個測試。

以 Python 解析測試清單、紅燈及本輪 JUnit、資料來源紀錄，七個測試識別集合完全相符，核對 exit 0。

**7. 紅燈後的測試修改**

`git diff --numstat 7c4a8b4 HEAD -- tests/test_system1_{fallback,parallel}.py` 實測：

```text
544   0   tests/test_system1_fallback.py
1282  1   tests/test_system1_parallel.py
```

唯一刪除的原始斷言要求遲到 Choice 保留 `system1`。目前 `tests/test_system1_parallel.py:596、635` 已改為超過截止時間後採用 `fallback`，符合 C7 遲到結果丟棄要求。

`git diff --numstat f99a037 HEAD` 對上述兩檔分別為 `+205 -0`、`+103 -0`。

未發現本輪削弱既有斷言或刪除既有案例。

### 4.2 新增六項

| 項目 | 核對結果 |
|---|---|
| 1. 逐版核對 | 紀錄目錄僅有 `acceptance-approval-v1.md`。實際執行 `ac_trace.py --verify-chain` 載入全部版本，結論通過，exit 0。 |
| 2. 非情境區段變動 | 基準至受審版本未修改 `docs/**`。C7 操作包絡線已存在於基準版本，依 `docs/plans/mcts-engine-p2.md:179–182` 判定。 |
| 3. 4.6／4.7 驗證指令 | `docs/plans/mcts-engine-p2.md:484–489` 要求完整 `--run`、逐版核對及最終撤銷例外。`partial-run-p6-r5.md:1–3` 明確標示部分驗收。實際合併驗證尚未執行。 |
| 4. 紅燈後跨階段測試變動 | 本階段兩份測試均為新增檔案。紅燈後差異已核對，未發現削弱斷言。尚未進入本階段 squash 後的跨階段追溯。 |
| 5. 既有案例分類 | `docs/acceptance/mcts-engine-p2.md:124–130` 與 `acceptance-approval-v1.md:111–117` 均將七案列為新增，未發現變更行為仍標為既有。 |
| 6. 核准紀錄來源及延後驗證 | 核准紀錄已追蹤、與 HEAD 一致，僅有一筆建立紀錄。七個延後驗證案例均有實際執行及通過證據，詳見下列核對。 |

核准紀錄 worktree 實測：

```text
git branch --show-current
workflow-records

git ls-files --error-unmatch -- acceptance-approval-v1.md
exit 0

git diff --quiet HEAD -- acceptance-approval-v1.md
exit 0

git log --oneline -- acceptance-approval-v1.md
98d0c66 docs(records): 寫入 mcts-engine-p2 v1 使用者驗收規格核准紀錄
```

`acceptance-approval-v1.md:36–42` 將七案列為延後驗證。雖然 `partial-run-p6-r5.md:10` 顯示必驗案例為零，第 55–61、112–125 行及原始 JUnit 均證明七案實際執行通過。

本輪解析 `.scratch/ac-runs/081c9a78/junit.xml`，共 **176 項，零失敗、零錯誤、零跳過**。這是既有驗收產物的查證結果。

## 五、本輪實際驗證結果

| 實際執行項目 | Python 3.9.6 | Python 3.15.2 |
|---|---|---|
| `python3 -B -m unittest test_system1_parallel test_system1_fallback` | 7/7 OK，exit 0 | 7/7 OK，exit 0 |
| `python3 -B scripts/verify_arch.py --all --require-clean-git` | PASS，exit 0 | PASS，exit 0 |
| `python3 -B -m unittest discover -s tests -p 'test_system1_*.py'` | 14 通過、4 環境錯誤，exit 1 | 14 通過、4 環境錯誤，exit 1 |
| 第 4 輪長描述公式重測 | 6/6 未超時，exit 0 | 6/6 未超時，exit 0 |
| 3,093 字元、重複部分詞彙反例 | 3/3 超時，exit 1 | 3/3 超時，exit 1 |
| 遠端與引擎達標門檻不一致反例 | 錯誤提前終止，exit 1 | 錯誤提前終止，exit 1 |
| `ac_trace.py --verify-chain` | 未重跑 | 通過，exit 0 |

兩個版本的四項環境錯誤均為 `MCTS_S05_1`～`MCTS_S05_4` 在 `src/mcts_engine/local_server.py:261` 建立本機 HTTP server 時，遭沙箱拒絕 `socket.bind()`。

該環境限制與本輪兩項可獨立重現的功能缺陷分開判定。

## 六、未驗證項目與原因

1. **完整 176 項 unittest 獨立重跑**  
   `python3 -m unittest discover -s tests -v` 包含建立暫存目錄、寫入測試檔及操作測試 Git repo，見 `tests/helpers.py:41–43`、`tests/test_cli.py:257–267`。受嚴格唯讀限制未執行。

2. **S05 本機 HTTP 整合測試完整重跑**  
   沙箱禁止綁定本機連接埠。沙箱外重跑的核准請求遭拒，工具回覆 `approval request failed`，未能獨立重現交接所載的雙版本 18/18 結果。

3. **重新產生紅燈與部分驗收報告**  
   `ac_trace.py --red`、`ac_trace.py --run --cases` 會建立執行目錄及寫入證據，見 `../workflow/bdd-acceptance/tools/ac_trace.py:999–1012、2301–2302`。本輪改為直接解析既有 JUnit 及資料來源紀錄。

4. **交接所載的完整壓力測試與常數變異組合**  
   未逐次重跑 `handoff-p6.md:37–38、43` 所列全部組合。本輪另執行雙版本原始 S06 測試、前輪公式重測及獨立反例。

5. **遠端即時狀態與合併驗證**  
   未執行 `git fetch`、4.5 squash、4.6 整合驗證及 4.7 最終驗證。僅核對本機遠端追蹤分支與既有證據。

## 七、試跑觀察

- 本輪原始 S06 七項測試及雙版本架構檢查均通過，但獨立反例仍發現兩項會改變實際結果的缺陷。後續應將反例納入既有案例，避免只依原測試結果判定修正完成。
- 唯讀環境允許直接執行 S06 的記憶體內測試及 `--verify-chain`，但禁止 S05 本機 HTTP server 綁定連接埠。建議整合者在試跑紀錄保留此環境差異。
- 本輪全程未修改檔案、未執行 Git 寫入操作。最後 `git status --porcelain --untracked-files=all` 無輸出。
- 兩項阻塞均涉及完成條件或功能正確性，依草案第 4.4 節第一層判定，尚不符合確認輪 `3C` 的適用前提。

審查結論：需修正