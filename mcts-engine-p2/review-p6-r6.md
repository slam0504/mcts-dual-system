本輪需修正：**一項阻塞**。前輪遠端門檻問題已修正，但 C7 核准範圍內仍能重現單輪超時。

基準 SHA：33a08110888f2be5d807c4a9041824ec4180e61c
受審 SHA：5ef83a399864ae8abc979f9c5f493bd934021ee3

本次依草案第 4.4 節審查完整變更，未採用確認輪 3C。以下程式路徑均相對於指定工作目錄；紀錄路徑相對於 `../mcts-dual-system-records/mcts-engine-p2/`。

**1. 問題清單**

**[阻塞] 中文目標詞逐字掃描仍使同步備援超過 20 ms，未達 MCTS_S06_3。**

這是第一層硬阻塞：完成條件未達，不適用第二層重大三條件的降級判定。

規格與實作證據：

- `docs/plans/mcts-engine-p2.md:181` 明定：預算至少 20 ms、候選數及 Top-K 不超過 256、單一描述加歷史不超過 4,096 字元時，整輪耗時須符合硬時限。
- `docs/acceptance/mcts-engine-p2.md:126` 要求阻塞降級後，整輪耗時仍不得超過預算。
- `src/mcts_engine/heuristics.py:313` 對每個中文字分別執行 `ctok in text_lower`；ASCII 詞集合的新處理方式未涵蓋此路徑。
- `src/mcts_engine/heuristics.py:830` 在各個待降級子節點呼叫上述比對；`src/mcts_engine/parallel.py:1423` 將此批次備援放在主執行緒同步執行。
- `src/mcts_engine/parallel.py:955` 的收尾成本估算使用節點數與文字量，未反映中文字目標詞數造成的成本差異。

獨立反例沿用 `tests/test_system1_parallel.py:201` 的 `_BlockingNoulClient`、真實 `System1Adapter`、預設四個工作執行緒及 `time.monotonic`：

```python
goal = "".join(chr(0x4e00 + i) for i in range(128))
history = ("root-step",)
candidates = tuple(
    Candidate(f"c{j}", f"{run}-{j} " + "驗證輸入並記錄結果" * 450)
    for j in range(256)
)
# per_round_ms=20，top_k=256，run 分別為 0、1、2
```

每個候選描述加歷史最多 **4,065 字元**，符合 C7 範圍。每次均確認：

- Choice 來源為 `system1`，確實進入阻塞 Noul。
- `timed_out=True`，完整回傳 256 個節點。
- 計時後釋放事件並回收工作執行緒。

| Python | 外部實測耗時，ms | 回傳 elapsed_ms | 時限斷言 |
|---|---|---|---|
| 3.9.6 | 27.392、23.328、23.554 | 27.218、23.070、23.276 | 子程序 exit 1 |
| 3.15.2 | 25.368、24.495、24.164 | 25.267、24.340、24.001 | 子程序 exit 1 |

斷言為 `all(external <= 20 and internal <= 20 ...)`；兩版均三次全部失敗。外層收集結果的程序為 exit 0，**不代表反例通過**。

對照組只將目標改為 `"Create a report"`，其餘輸入與流程相同：

| Python | 外部實測耗時，ms |
|---|---|
| 3.9.6 | 18.619、18.418、16.268 |
| 3.15.2 | 16.051、15.023、14.590 |

對照支持目標詞組成會影響同步收尾成本的判斷。修正應涵蓋中文字詞集合成本，並將反例加入 `MCTS_S06_3`；保留完整節點回傳、詞彙比對語意及雙版本真實時鐘斷言。

未另列建議。

**2. 前輪修正與交接核對**

| 項目 | 本輪判定與證據 |
|---|---|
| 遠端 Noul 與引擎門檻一致性 | 已修正。`parallel.py:361` 轉傳雙門檻、`:526` 依引擎門檻重算裁決、`:740` 從設定帶入門檻。`test_system1_parallel.py:534` 的兩種 Adapter 建構方式均通過。 |
| 自訂 Adapter 忽略門檻 | 已覆蓋。`test_system1_fallback.py:1166`、`:1195` 驗證矛盾結果降級，並繼續 Score。 |
| 前輪 ASCII 部分匹配反例 | 既有回歸通過。`test_system1_parallel.py:1587` 包含三組新增情境，雙版本 S06 測試均通過；本輪阻塞是另一條中文字掃描路徑。 |
| 長描述命名 | 已對齊。`test_system1_parallel.py:1524` 使用 `256x1428`，`:1567` 明確斷言實際長度。 |
| 檔案邊界 | `git diff --name-status 33a0811 HEAD`，exit 0，僅新增四個允許檔案，符合 `docs/plans/mcts-engine-p2.md:349`。 |
| 交接宣稱 | `handoff-p6.md:3` 的檔案及刪行數與 Git 結果相符；`:4` 所列 ASCII 改善有回歸支持，但不能據此判定整體 C7 完成條件已達。 |

**3. 驗證結果**

測試均設定 `PYTHONDONTWRITEBYTECODE=1` 並移除 `AC_RUN_DIR`，避免寫入 bytecode 或資料來源紀錄。

| 執行項目 | 實測結果 |
|---|---|
| Python 3.9.6：`-m unittest test_system1_parallel test_system1_fallback test_system1_adapter -v`，`PYTHONPATH=src:tests` | 13/13，OK，exit 0 |
| Python 3.15.2：相同指令 | 13/13，OK，exit 0 |
| 雙版本：`scripts/verify_arch.py --all --require-clean-git` | 各為 PASS，exit 0 |
| 中文目標詞反例 | 兩版各三次超時；時限斷言子程序各 exit 1 |
| 記憶體內停用門檻轉傳與引擎門檻核對 | S06_1、S06_6 出現 2 failures、0 errors，分別在測試 `:566`、`:1176` 攔截；確認修正有測試保護 |
| `ac_trace.py --verify-chain …/acceptance-approval-v1.md` | 通過，exit 0 |
| `ac_trace.py --coverage-only … --tests tests` | exit 1；缺少 S07–S12 後續階段測試，未回報 S06 缺漏 |
| Git 祖先、格式及工作目錄檢查 | 基準與紅燈皆為 HEAD 祖先；`diff --check`、`diff --quiet HEAD` 各 exit 0；審查前後 status 均空白 |

`--coverage-only` 的失敗已保留。缺少的後續階段測試屬 `acceptance-approval-v1.md:8` 所載延後驗證安排，不能將這次全規格對照稱為通過，也不要求 p6 越界實作後續階段。

BDD 證據另核對如下：

- 七個 S06 案例均登記於 `docs/acceptance/mcts-engine-p2.tests.md:31` 起的七列；關鍵斷言涵蓋順序、預算、取消、局部降級與回收，例如 `test_system1_parallel.py:665`、`:1207`、`:1818`、`:2176`。
- 解析 `.scratch/ac-runs/5b7d9d77/junit.xml`：171 項、七個 S06 `NotImplementedError`；以 `git show 7c4a8b4:…` 核對，確實指向紅燈版本 `parallel.py:252`、`heuristics.py:143` 的未實作方法。
- 解析 `.scratch/ac-runs/7dbcffd2/junit.xml`：176 項，零 failure、error、skip；這是**既有執行證據的檢讀**，不是本輪重跑全套。
- 上述兩個執行目錄的 `data-sources.jsonl` 均有七筆 S06 `fake` 宣告，符合測試替身設計。
- 紅燈後 fallback 測試為 `+724/-0`；parallel 測試為 `+1439/-1`。唯一替換將遲到 Choice 的來源預期改為 `fallback`，並新增非阻塞 shutdown 斷言，符合 `docs/plans/mcts-engine-p2.md:177` 的遲到結果捨棄要求，未認定為削弱測試。
- 核准紀錄僅有 v1；已追蹤、與紀錄分支 HEAD 相同，相關 Git 檢查皆 exit 0，檔案歷史只有原始登記 commit。規格自紅燈後未變，`git diff --quiet … -- docs/acceptance/mcts-engine-p2.md` 為 exit 0。

**4. 未驗證項目與原因**

- 未重跑 `python3 -m unittest discover -s tests -v`：全套包含建立、修改、清理檔案及建立測試 Git 倉庫的案例；`tests/helpers.py:31`、`:84` 明確包含檔案系統寫入與刪除，違反本次嚴格唯讀限制。
- 未重新執行 `ac_trace.py --red` 或 `--run`：會建立執行目錄及證據檔。本輪只讀既有證據，未更新報告。
- 未重跑 S05 HTTP 串接及真實外部服務；不能將本輪 13 項測試稱為交接所述的全部 18 項。
- 未執行遠端 fetch／push、4.5 合併或 4.6 整合驗證。本機遠端追蹤分支與受審版本相符，但未獨立確認伺服器目前狀態。
- 4.6／4.7 的完整驗收仍待整合者執行；`partial-run-p6-r6.md:3` 已明示部分驗收不得代替合併驗收。

**5. 試跑觀察**

此唯讀環境無法使用需建立暫存檔的 shell heredoc，反例改以 `python -c` 在記憶體內執行。Git 系統入口亦曾出現快取寫入遭拒訊息，後續改用實際 Command Line Tools Git 執行唯讀檢查。未修改任何檔案、未執行 git 寫入；最後 `git status --porcelain --untracked-files=all` 為空，exit 0。

審查結論：需修正