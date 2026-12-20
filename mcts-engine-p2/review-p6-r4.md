本輪需修正。第 3 輪的原始反例已通過回歸測試，但擴大輸入情境後，雙版本均重現兩項規格缺陷，涉及單輪預算與本地備援早停判定。

基準 SHA：adb96b42d832fa38d5c41b4004018b35b44c4907
受審 SHA：f99a03726906a9d7539dac222d08c445e448bfca

## 一、審查範圍

本輪為第 4 輪完整審查，未採用確認輪 `3C`。依 `git-branch-workflow-draft.md:131–165` 與 `bdd-acceptance/SKILL.md:328–350` 執行。

實測 `git merge-base --is-ancestor`、`git diff --check`、`git diff --quiet HEAD` 均為 exit 0。受審版本與本機遠端追蹤分支頂端一致。

`git diff --name-status` 僅列出以下四個新增檔案，符合 `docs/plans/mcts-engine-p2.md:344–345` 的修改範圍。

- `src/mcts_engine/heuristics.py`
- `src/mcts_engine/parallel.py`
- `tests/test_system1_parallel.py`
- `tests/test_system1_fallback.py`

## 二、問題清單

### 1. [阻塞] 合法的較長候選描述仍使逾時降級超過單輪預算

**第一層硬阻塞**，`MCTS_S06_3` 完成條件未達。

規格 `docs/acceptance/mcts-engine-p2.md:126` 與規劃書 `docs/plans/mcts-engine-p2.md:341` 均要求真實時鐘下整輪耗時 `<= per_round_ms`。

本輪實作依節點數估算同步收尾時間，但未納入候選描述的處理成本。

- `src/mcts_engine/parallel.py:848–853` 只依節點數和單輪預算計算 `sync_finish_s`。
- `src/mcts_engine/parallel.py:517–539` 將完整候選描述加入子節點歷史。
- `src/mcts_engine/heuristics.py:205–219、427–455` 在降級時執行字串掃描、轉小寫與正規表示式分詞。
- `src/mcts_engine/heuristics.py:147–183` 接受任意長度的字串描述，未限制候選數量上限。
- `tests/test_system1_parallel.py:1364–1420` 新增的回歸測試只使用短描述。

**實測反例**

沿用既有 `_BlockingNoulClient`、`System1Adapter`、真實 `time.monotonic` 與預設四個工作執行緒，設定 256 個候選、`top_k=256`、單輪 20 ms。將候選描述改為以下合法字串，每輪使用不同索引避免直接命中前輪快取。

```python
f"Multi-node branch {i} {j} " + "check input and record outcome " * 40
```

每輪均確認 `Choice` 來源為 `system1`、已進入阻塞的 `Noul`、`timed_out=True`、完整回傳 256 個節點，並於量測結束後釋放及回收工作執行緒。

| Python | 外部實測耗時（ms） | 回傳 elapsed_ms（ms） | 超時 |
|---|---|---|---|
| 3.9.6 | 23.600、24.478、23.740 | 23.323、24.142、23.417 | 3/3 |
| 3.15.2 | 21.630、21.483、21.769 | 21.492、21.295、21.579 | 3/3 |

兩個版本的唯讀反例程式均因耗時斷言失敗，exit 1。

另以短描述、1,024 個節點、20 ms 測試，Python 3.9.6 三次量測為 31.596、33.845、29.216 ms，其中兩次確認進入阻塞的 `Noul`。

**修正要求**

將輸入規模造成的同步降級成本納入預算控制，並加入較長描述的真實時鐘回歸測試。若無法在現行合法輸入範圍內滿足嚴格期限，應由整合者提出規格調整，不可自行放寬斷言。

### 2. [阻塞] 本地輕量模型仍可降低達標門檻，提前終止並取得滿分

**第一層硬阻塞**，`MCTS_S06_6` 的合規備援結果要求未達。

第 3 輪修正已攔截合規可行性門檻遭繞過的情況，但達標門檻仍有相同問題。

- `features/early-stopping.feature:11–25` 明定依引擎設定的門檻區分達標與繼續評估。
- `fixtures/engine-config/valid-shadow.json:9–10` 設定合規門檻 `0.10`、達標門檻 `0.95`。
- `src/mcts_engine/heuristics.py:674–679` 將引擎的兩項門檻傳入正規化函式。
- `src/mcts_engine/heuristics.py:562–585` 先依模型自行宣告的門檻判定，再以 `cfg_v_fail, _ = expected_thresholds` 忽略引擎達標門檻。
- `src/mcts_engine/parallel.py:1260–1265` 將 `goal_reached` 直接轉為終止節點及滿分 `1.0`。

**實測反例**

沿用 `tests/test_system1_fallback.py:564–579` 的設定載入方式及 `_StubLocalEvaluator`，只覆寫本地 `noul()` 的回傳值。

| 欄位 | 值 |
|---|---:|
| 引擎合規門檻 | 0.10 |
| 引擎達標門檻 | 0.95 |
| 模型自行宣告達標門檻 | 0.55 |
| 合規可行性 | 0.96 |
| 目標達成機率 | 0.60 |
| 模型宣告結果 | `goal_reached` |

Python 3.9.6 與 3.15.2 均實際回傳：

```text
outcome='goal_reached'
early_stop=True
normalized_value=1.0
score_result=None
```

兩個版本執行 `assert r.terminal_reason != "goal_reached"` 均失敗，exit 1。

現有測試 `tests/test_system1_fallback.py:759–792` 已驗證降低合規門檻的反例，但未涵蓋降低達標門檻。

**修正要求**

依引擎設定的兩項門檻核對本地模型的三態判定。當模型自行宣告的門檻導致結果與引擎判定矛盾時，應拒絕該結果並退回 `HeuristicRules`。補上上述反例，驗證未達標節點不會提前取得滿分。

## 三、第 3 輪修正收斂情形

已重新核對 `../mcts-dual-system-records/mcts-engine-p2/review-p6-r3.md:12–109` 及 `handoff-p6.md:25–29`。

| 前輪項目 | 本輪查證結果 |
|---|---|
| 多節點同步降級超時 | 原始 256 節點／20 ms 短描述反例已通過。擴大描述長度後仍超時，見問題 1。`tests/test_system1_parallel.py:1364–1420` |
| 本地模型違規卻判達標 | 原始矛盾結果及降低合規門檻反例已攔截。達標門檻仍可繞過，見問題 2。`tests/test_system1_fallback.py:716–792` |
| Choice 機率排序 | 已補入遞減排序與遺漏高機率候選檢查。`src/mcts_engine/heuristics.py:516–525`、`tests/test_system1_fallback.py:794–827` |
| 超過評估截止時間的結果 | 遠端及本地結果均增加截止判定。`src/mcts_engine/parallel.py:252–256、783–793`、`tests/test_system1_parallel.py:847–854、995–1061` |
| 逾時執行緒回收 | 已集中執行取消及非阻塞關閉。`src/mcts_engine/parallel.py:872–878、1306–1312` |
| 啟發式分數固定值驗證 | 已加入手算分數和正規化結果的固定值斷言。`tests/test_system1_fallback.py:687–714` |

交接紀錄所述的原始修正有實作與測試支持，但 `handoff-p6.md:5–6` 對預算保證及備援契約完整性的描述超出本輪實測支持範圍。

## 四、BDD 驗收審查

以下紀錄檔均位於 `../mcts-dual-system-records/mcts-engine-p2/`。

### 既有七項

**1. 案例與實際使用情境、2. 關鍵斷言**

逐案核對 `docs/acceptance/mcts-engine-p2.md:113–130` 與測試程式。

| 案例 | 關鍵斷言與查證結果 |
|---|---|
| `MCTS_S06_1` | `tests/test_system1_parallel.py:327–366、484–485` 驗證保序、終止態跳過 Score、兩階段實際平行度。通過。 |
| `MCTS_S06_2` | `tests/test_system1_parallel.py:571–596、995–1061` 驗證零提交、截止時間、降級及回收。通過。 |
| `MCTS_S06_3` | `tests/test_system1_parallel.py:1113–1130、1364–1420` 使用真實時鐘與阻塞事件。既有測試通過，另有問題 1。 |
| `MCTS_S06_4` | `tests/test_system1_parallel.py:1558–1578` 驗證取消、回滾後呼叫數、攔截計數及共享狀態。通過。 |
| `MCTS_S06_5` | `tests/test_system1_fallback.py:298–325` 驗證連線錯誤、越界分數及正常兄弟節點保留。通過。 |
| `MCTS_S06_6` | `tests/test_system1_fallback.py:602–714、716–827` 驗證策略、固定分數及異常恢復。既有測試通過，另有問題 2。 |
| `MCTS_S06_7` | `tests/test_system1_parallel.py:1916–1921` 驗證正常關閉及前後執行緒集合一致。通過。 |

**3. 紅燈原因**

`red-p6.md:12–23、28–34` 記載七案均因 `NotImplementedError` 失敗。

以 `git grep -n NotImplementedError 7c4a8b4` 核對歷史版本，確認 `heuristics.py:143–193` 與 `parallel.py:117、252` 存在對應的目標方法空殼。原始 `.scratch/ac-runs/5b7d9d77/junit.xml` 解析結果亦為七案全部 `NotImplementedError`。

紅燈 commit 的 `Phase: mcts-engine-p2-p6` trailer 已實測確認。

**4. 規格與核准版本**

`git rev-parse HEAD:docs/acceptance/mcts-engine-p2.md` 輸出 `4deab446c5b95bd479db7a4718c5fe026c3ff2f2`，與 `red-p6.md:14–16`、`partial-run-p6-r4.md:16–18` 相同。逐版核對 exit 0。

**5. 資料來源宣告**

解析紅燈及本輪 `.scratch/ac-runs/5b7d9d77/data-sources.jsonl`、`.scratch/ac-runs/5caeac88/data-sources.jsonl`，兩次均有七筆 S06 紀錄，全部為 `fake`，測試識別均與 JUnit 相符。

測試確實使用替身評估器、注入時鐘及阻塞事件，與 `tests/test_system1_parallel.py:28–37、201–263`、`tests/test_system1_fallback.py:39–48、159–204` 一致。

**6. 測試清單完整性**

`docs/acceptance/mcts-engine-p2.tests.md:31–37` 登記七案，與 `partial-run-p6-r4.md:112–125` 及原始 JUnit 七個測試識別一致，未發現漏登記。

**7. 紅燈後測試修改**

實測 `git diff --numstat 7c4a8b4 HEAD -- tests`：

```text
339   0   tests/test_system1_fallback.py
1179  1   tests/test_system1_parallel.py
```

唯一刪除的原始斷言為 `round_b.choice_result.source == "system1"`。目前 `tests/test_system1_parallel.py:557、596` 將超過截止時間的結果改判為 `fallback`，符合 C7 的遲到結果捨棄要求。

另核對第 3 輪至本輪差異，原先緩衝時間內的 Score 預期值亦改為固定備援分數 `6.8333`，見 `tests/test_system1_parallel.py:847–854`。未發現藉此削弱斷言。

### 新增六項

1. **逐版核對**  
   紀錄目錄只有 `acceptance-approval-v1.md`。實測 `ac_trace.py --verify-chain` 載入該版，結論通過，exit 0。

2. **非情境區段變動**  
   基準至受審版本的 `git diff --stat -- docs` 無輸出，未修改規格或非情境規則。

3. **4.6／4.7 驗證指令**  
   `docs/plans/mcts-engine-p2.md:478–486` 明定完整 `--run`、逐版核對及最終撤銷例外。`partial-run-p6-r4.md:1–3` 明確標示僅供部分驗收。實際合併驗證尚未執行，無法確認執行參數及結束碼處理。

4. **跨階段測試修改**  
   本輪兩份測試均為階段新增檔案。紅燈後的修改未發現削弱斷言，詳見既有第七項。尚未進入 squash 後的跨階段追溯。

5. **既有案例分類**  
   `docs/acceptance/mcts-engine-p2.md:124–130` 與 `acceptance-approval-v1.md:111–117` 均將七案列為新增，未發現變更行為仍標為既有的情況。

6. **核准紀錄來源與延後驗證**

   在紀錄 worktree 實測：

   - `git branch --show-current` 輸出 `workflow-records`。
   - `git ls-files --error-unmatch -- acceptance-approval-v1.md`，exit 0。
   - `git diff --quiet HEAD -- acceptance-approval-v1.md`，exit 0。
   - `git log --oneline -- acceptance-approval-v1.md` 僅有 `98d0c66` 一筆建立紀錄。

   `acceptance-approval-v1.md:36–42` 將七案列為延後驗證。雖然 `partial-run-p6-r4.md:10` 顯示必驗案例為零，該報告第 55–61、112–125 行及原始 JUnit 均證明七案實際執行通過，沒有失敗、錯誤或跳過。

## 五、驗證結果

| 本輪實際執行項目 | Python 3.9.6 | Python 3.15.2 |
|---|---|---|
| `python3 -B -m unittest discover -s tests -p 'test_system1_*.py'` | 13/13 OK，exit 0 | 13/13 OK，exit 0 |
| `python3 -B scripts/verify_arch.py --all --require-clean-git` | PASS，exit 0 | PASS，exit 0 |
| 256 節點、20 ms 短描述獨立量測 | 3/3 未超時 | 3/3 未超時 |
| 256 節點、20 ms 較長描述反例 | 3/3 超時，exit 1 | 3/3 超時，exit 1 |
| 本地模型降低達標門檻反例 | 失敗，exit 1 | 失敗，exit 1 |
| `ac_trace.py --verify-chain` | 未重跑 | 通過，exit 0 |

其他唯讀檢查：

- `git diff --check`，exit 0。
- `git merge-base --is-ancestor`，exit 0。
- 紅燈及本輪原始 JUnit 均解析出 171 個測試項目，S06 七案結果與各自報告一致。
- 全程未修改檔案、未執行 Git 寫入操作。

## 六、未驗證項目與原因

- **完整 171 項 unittest 重跑**：`python3 -m unittest discover -s tests -v` 包含建立暫存目錄、寫入測試檔案與操作測試 Git repo 的案例，見 `tests/helpers.py:37`、`tests/test_cli.py:257–267`、`tests/test_docs_content.py:262–307`。受嚴格唯讀限制未執行。交接紀錄 `handoff-p6.md:34–45` 所載雙版本全套結果未由本輪獨立重現。
- **重新產生紅燈及部分驗收報告**：`ac_trace.py --red`、`ac_trace.py --run --cases` 會建立執行目錄及寫入測試證據，見 `../workflow/bdd-acceptance/tools/ac_trace.py:1076–1098、2301–2302`。本輪改核對既有報告及原始資料。
- **30 次獨立程序壓力測試與固定分數變異測試**：未完整重跑交接紀錄所述次數及變異組合。本輪已執行雙版本原始測試與獨立反例。
- **遠端即時狀態**：未執行 `git fetch`。僅核對本機遠端追蹤分支。
- **4.5、4.6、4.7**：尚未合併，且審查者不得執行 Git 寫入。完整整合驗收及最終驗收待後續執行。

## 七、試跑觀察

1. `partial-run-p6-r4.md:10` 的必驗案例數為零，必須搭配逐案結果及原始 JUnit 判讀。本輪已確認七案確實執行。
2. 第 3 輪的短描述反例已收斂，但相同節點數及預算下，候選描述長度仍足以改變驗收結果。後續回歸測試應涵蓋輸入內容規模。
3. 兩項問題均符合第一層硬阻塞條件，依草案第 4.4 節，本輪不符合確認輪 `3C` 的適用前提。

審查結論：需修正