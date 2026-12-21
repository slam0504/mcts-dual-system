本輪需修正：**兩項阻塞**。既有測試通過，但獨立反例分別重現批次備援崩潰及操作包絡線內超時。

基準 SHA：33a08110888f2be5d807c4a9041824ec4180e61c
受審 SHA：b9cd780cc4036285cbf6c5818dbc40f5b60cdd1f

依草案第 4.4 節審查指定完整差異，非確認輪 3C。以下程式路徑相對於目標工作目錄；紀錄路徑相對於 `../mcts-dual-system-records/mcts-engine-p2/`。

**1. 問題清單**

**[阻塞] 共用後綴命中全部目標詞、但部分候選使用不同後綴時，批次備援拋出 `AssertionError`。**

這是第一層硬阻塞：合法輸入無法完成評估，未達決定性備援要求（`docs/plans/mcts-engine-p2.md:339`、`docs/acceptance/mcts-engine-p2.md:129`）。

程式證據：

- `src/mcts_engine/heuristics.py:1288`：共用後綴命中全部剩餘目標詞時，將 `eff_rem_plan` 設為 `None`。
- `src/mcts_engine/heuristics.py:1366`：不同後綴的候選仍加入待評分清單。
- `src/mcts_engine/heuristics.py:1439`：處理待評分清單前，無條件斷言 `eff_rem_plan is not None`，導致整輪中止。
- 公開呼叫路徑為 `src/mcts_engine/parallel.py:1461`。

最小重現輸入：

```python
s = StateSnapshot(goal="report", history=("root-step",))
common = "x" * 100 + " report " + "z" * 500
candidates = tuple(
    Candidate(f"c{j}", "report different" if j == 3 else common)
    for j in range(8)
)
ParallelEvaluator(per_round_ms=2000).evaluate_round(s, candidates, 8)
```

以 `PYTHONPATH=src`、停用 bytecode 寫入，分別在 Python 3.9.6、3.15.2 的 `-B -c` 子程序執行，**兩版均 exit 1**，堆疊終點皆為 `heuristics.py:1439` 的 `AssertionError`。

對抗查證結果：同一輸入的 `HeuristicRules.choice()` 正常保留 `c0` 至 `c7`；逐節點呼叫 `HeuristicRules.score()`，八筆均正常回傳 **8.5**。因此問題出在批次最佳化分支，而非輸入不合契約。

修正須讓不同後綴候選仍可使用完整目標詞計畫評分，並補上「共用後綴全命中＋中間候選不同後綴」的公開介面回歸測試。

**[阻塞] 不同長描述搭配 512 個中文目標字時，整輪仍超過 20 ms。**

這是第一層硬阻塞：完成條件未達，不適用第二層重大三條件降級。

規格及實作證據：

- `docs/plans/mcts-engine-p2.md:181`：預算至少 20 ms、候選及 Top-K 不超過 256、單一描述加歷史不超過 4,096 字元時，整輪須符合硬時限。
- `docs/acceptance/mcts-engine-p2.md:126`：阻塞降級後整輪耗時仍須符合預算。
- `src/mcts_engine/heuristics.py:599`：密集命中情境逐區塊編碼完整批次文字，再逐筆建立集合計數。
- `src/mcts_engine/parallel.py:1461`：上述備援在主執行緒同步完成；`:972` 的收尾預算仍不足以涵蓋此反例。

反例沿用 `tests/test_system1_parallel.py:201` 的 `_BlockingNoulClient`、真實 `System1Adapter`、預設四個工作執行緒及 `time.monotonic`：

```python
rng = random.Random(700 + run)  # run = 0、1、2
goal = "".join(chr(0x4e00 + i) for i in range(512))
candidates = tuple(
    Candidate(f"c{j}", "".join(rng.choices(goal, k=4050)))
    for j in range(256)
)
snapshot = StateSnapshot(goal=goal, history=("root-step",))
# choice_probs 每個候選均為 1 / 256
# per_round_ms=20，top_k=256
```

描述與歷史合計 **4,059 字元**，符合核准包絡線。輸入在計時前建立；每次計時後釋放事件並回收執行緒。

| Python | 外部整輪耗時，ms | 回傳 `elapsed_ms` |
|---|---|---|
| 3.9.6 | 43.998、43.869、43.838 | 43.709、43.544、43.544 |
| 3.15.2 | 48.075、47.744、49.412 | 47.893、47.541、49.207 |

六次均確認 Choice 來源為 `system1`、Noul 確實進入阻塞、`timed_out=True`，且完整回傳 256 個節點。兩版子程序的時限斷言均 **exit 1**。

對照組改用 128 個目標字，其餘生成方式相同：Python 3.9.6 為 **12.681–17.447 ms**，3.15.2 為 **11.706–13.710 ms**，均符合 20 ms。這支持多區塊密集命中的同步成本仍未被目前修正涵蓋。

目前新增時限案例主要使用重複文字或重複目標字串（`tests/test_system1_parallel.py:1720`、`:1731`），未涵蓋上述不同長描述情境。修正須保留完整節點及評分語意，並補入此反例。

未另列建議。

**2. 完成條件與交接核對**

| 項目 | 判定及證據 |
|---|---|
| 修改範圍 | 符合。`git diff --name-only <基準> HEAD`，exit 0，僅四個允許檔案，對照 `docs/plans/mcts-engine-p2.md:349`。 |
| S06 案例登記 | AST 檢查取得 parallel 五項、fallback 兩項測試，與 `docs/acceptance/mcts-engine-p2.tests.md:31` 起七列一致。 |
| 既有測試異動 | 紅燈至 HEAD：fallback `+928/-0`、parallel `+1564/-1`。唯一替換將遲到 Choice 預期改為 `fallback`，並新增非阻塞回收斷言（`tests/test_system1_parallel.py:690`）；符合遲到結果丟棄要求 `docs/plans/mcts-engine-p2.md:177`，未認定為削弱測試。 |
| 前輪中文反例 | 本輪雙版本 S06 測試均通過，包含 `tests/test_system1_parallel.py:1688` 的三組新增 CJK 情境；原反例已有回歸保護，但不足以證明完整包絡線達標。 |
| 交接完成宣稱 | `handoff-p6.md:1`、`:7` 的完成敘述，不能據此判定 M6 已完成，因本輪兩項獨立反例均失敗。 |
| 部分驗收界線 | `partial-run-p6-r7.md:3` 明示不能代替 4.6／4.7 完整驗收，界線正確。 |

**3. 驗證結果**

所有測試均移除 `AC_RUN_DIR`，並設定 `PYTHONDONTWRITEBYTECODE=1`、使用 `-B`，避免證據紀錄及 bytecode 寫入。

| 執行項目 | 實測結果 |
|---|---|
| Python 3.9.6：`PYTHONPATH=src:tests python3 -B -m unittest test_system1_parallel test_system1_fallback test_system1_adapter -v` | 13/13，OK，exit 0 |
| Python 3.15.2：相同測試 | 13/13，OK，exit 0 |
| 雙版本：`python3 -B scripts/verify_arch.py --all --require-clean-git` | 各為 PASS，exit 0 |
| 共用後綴全命中反例 | 雙版本均 `AssertionError`，exit 1 |
| 512 個中文目標字時限反例 | 雙版本各三次超時，時限斷言均 exit 1 |
| `ac_trace.py --verify-chain …/acceptance-approval-v1.md` | 通過，exit 0 |
| `ac_trace.py --coverage-only --spec … --approval … --manifest … --tests tests` | exit 1；缺少 S07–S12 後續階段測試，未回報 S06 缺漏 |
| 基準及紅燈 SHA 的祖先檢查 | 各 exit 0 |
| `git diff --check <基準> HEAD`、`git diff --quiet HEAD` | 各 exit 0 |
| 審查結束時 `git status --porcelain --untracked-files=all` | 空白，exit 0 |

`--coverage-only` 的失敗如實保留；後續階段屬 `acceptance-approval-v1.md:8` 的已核准延後驗證範圍，未另列為 p6 越界補作要求。

另以唯讀解析核對既有執行證據：

- `.scratch/ac-runs/5b7d9d77/junit.xml`：171 項，七個 S06 error，與 `red-p6.md:28` 起的紅燈紀錄一致。
- `.scratch/ac-runs/b7b00edf/junit.xml`：176 項，零 failure、error、skip；對應 `partial-run-p6-r7.md:26`。
- R7 的 `data-sources.jsonl` 含七筆 S06 `fake` 宣告。

以上是既有證據檢讀，**不是本輪重跑全套**。

**4. 未驗證項目與原因**

- 未重跑 `python3 -m unittest discover -s tests -v`：全套含建立及刪除測試檔案，`tests/helpers.py:37`、`:41`、`:84` 明確執行寫入與清理，違反嚴格唯讀要求。
- 未執行 `ac_trace.py --red`／`--run`：會建立執行目錄及證據檔。
- 未重跑 S05 HTTP 串接及真實外部服務；本輪 13 項測試不等同交接宣稱的全部 18 項。
- 未獨立重跑交接所述各 20 次子程序壓力測試及變異測試；`handoff-p6.md:37`、`:38`、`:43`、`:44` 為交接宣稱。
- 未執行 fetch、push、合併、4.6 整合驗證或 4.7 完整驗收；遠端目前狀態及最終整合結果未驗證。

**5. 試跑觀察**

系統 `/usr/bin/git`、`/usr/bin/python3` 入口出現建立 `/tmp/xcrun_db-*` 快取遭拒訊息；後續檢查改用實際 Command Line Tools 執行檔，未要求解除唯讀限制。所有反例以 `python -B -c` 在記憶體內執行，未修改檔案、未執行 git 寫入。

審查結論：需修正