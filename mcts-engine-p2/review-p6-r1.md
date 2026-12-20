本輪需修正：既有測試通過，但額外唯讀查證重現兩項 C7 完成條件缺陷，均屬第一層硬阻塞。

基準 SHA：adb96b42d832fa38d5c41b4004018b35b44c4907
受審 SHA：fc8c69fd476ed7fbebd24327723cdf749d86c85c

**問題清單**

1. **[阻塞] 預算耗盡後仍呼叫本地模型，可能超出單輪預算。**  
   C7 明定耗盡時直接同步使用記憶體內 `HeuristicRules`（`docs/plans/mcts-engine-p2.md:169`）。實作卻統一呼叫 `self._fallback`（`src/mcts_engine/parallel.py:617`、`:706`、`:780`）；當策略為 `local_lightweight_model`，會同步執行注入的評估器（`src/mcts_engine/heuristics.py:526`、`:535`、`:544`），沒有等待上限。

   唯讀反例設定 `per_round_ms=50`、`run_deadline=開始時間+5ms`，使預算於第一階段前耗盡；注入每個方法耗時 30ms 的本地評估器。`python3 -B -c …` 實測：
   ```text
   local_calls=['choice', 'noul', 'score']
   elapsed_ms=105.58 budget_ms=50 timed_out=True dispatched=0
   AssertionError: C7 exhausted budget must use HeuristicRules
   exit 1
   ```
   請讓預算耗盡路徑直接使用 `HeuristicRules`，並補上本地模型策略下的預算耗盡測試。

2. **[阻塞] 取消後才完成的遠端結果仍被採用。**  
   C7 要求丟棄遲到 worker 的回傳值（`docs/plans/mcts-engine-p2.md:177`）。目前接收完成的 `Noul` future 時，未確認取消狀態就寫入結果（`src/mcts_engine/parallel.py:686`），隨後可將節點判為達成目標（`:794`）。

   唯讀反例讓 `Noul` 在取得派發許可後呼叫 `gate.cancel()`，再回傳合法的 `goal_reached` 結果；相同節點的 heuristic 結果為 `continue`。`python3 -B -c …` 實測：
   ```text
   closed=True source=system1 terminal=True
   reason=goal_reached degraded=False
   AssertionError: C7 late worker result must be discarded after cancel
   exit 1
   ```
   請處理取消後才完成之結果的接收條件，並補上「取得許可後、回傳前取消」的案例。目前測試只涵蓋取得許可前取消（`tests/test_system1_parallel.py:575`、`:637`）。

**驗證結果**

以下測試均停用 bytecode 寫入，並移除 `AC_RUN_DIR`，避免測試追加證據檔。

| 檢查 | 實測結果 |
|---|---|
| `unittest discover -s tests -p 'test_system1_*.py' -v` | Python 3.9.6、3.15.2 各 13/13 通過，exit 0 |
| `test_MCTS_S06_2` 連續執行 50 次 | 兩個 Python 版本各 50/50 通過，exit 0 |
| `unittest discover -s tests -p 'test_engine_pysyntax.py' -v` | Python 3.15.2，1/1 通過，exit 0 |
| `scripts/verify_arch.py --all --require-clean-git` | `PASS`，exit 0 |
| `git diff --check`，指定基準至受審版本 | 無差異格式問題，exit 0 |
| `git diff --name-status`，相同範圍 | 僅新增四個允許檔案，符合 `docs/plans/mcts-engine-p2.md:344`，exit 0 |
| 紅燈 commit 至受審版本的 `git diff --numstat … -- tests/` | 無測試變更，exit 0 |
| `git status --porcelain` | 無狀態項目，exit 0 |

交接的檔案範圍與紅燈後未修改測試之敘述，與本次 Git 輸出一致。已讀紅燈紀錄及部分驗收紀錄；後者明確限定不能取代完整合併驗收（`../mcts-dual-system-records/mcts-engine-p2/partial-run-p6-r1.md:3`），其中七個 S06 案例均記為通過（`:55`–`:61`）。

**未驗證項目與原因**

- 未執行完整 `unittest discover -s tests -v`：包含寫檔及建立測試 repository 的案例，違反本輪嚴格唯讀限制；例如 `tests/test_boundary.py:120`、`tests/test_docs_content.py:262`。
- 未重跑 `ac_trace.py --red`、`ac_trace.py --run`：會產生執行證據與報告；本輪僅讀取既有紀錄，未重新建立紅燈環境。
- 未獨立驗證遠端已推送狀態；交接中的推送敘述仍屬交接證據（`../mcts-dual-system-records/mcts-engine-p2/handoff-p6.md:6`）。

**試跑觀察**

Git 與系統 Python 啟動器出現 `/tmp/xcrun_db-*` 快取建立遭拒訊息，但上述指令仍完成並回傳所列結果。首次以 heredoc 執行反例時亦因 shell 需要暫存檔而失敗，exit 1；改用 `python3 -B -c` 後成功執行。未提升權限，未修改檔案或執行 Git 寫入操作。

審查結論：需修正