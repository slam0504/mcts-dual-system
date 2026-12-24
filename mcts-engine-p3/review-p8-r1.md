本輪需修正：找到 1 項可重現的 DPO 配對規格缺陷。

基準 SHA：f849dd3d773baa6c5d4874f6dca11d8ead9d437d
受審 SHA：bcff52e98cf4dc98939479b1556094ab1787f8b4

**問題清單**

1. **[阻塞] DPO 比較先轉成 `float`，會靜默遺失合法整數配對。**  
   [distill.py:694](/Users/eason/playground/mcts-dual-system-p8/src/mcts_engine/distill.py:694) 與第 698 行先執行 `float(value)`，才建立 `Decimal`；精度已在轉換時遺失。

   同父節點的 `chosen.value=9007199254740993`、`rejected.value=9007199254740992` 通過 Schema，原始差距為 `1`，但在 `min_margin=0` 時實際輸出 **0 筆**配對。Schema 的 `value` 僅限定為 number，沒有排除這類整數：[trajectory.schema.json:105](/Users/eason/playground/mcts-dual-system-p8/schemas/trajectory.schema.json:105)。

   這違反「差距嚴格大於門檻者輸出配對」：[驗收規格:175](/Users/eason/playground/mcts-dual-system-p8/docs/acceptance/mcts-engine-p3.md:175)、[M8 計畫:284](/Users/eason/playground/mcts-dual-system-p8/docs/plans/mcts-engine-p3.md:284)。屬第一層「規格未達」，須修正數值比較並補上回歸測試。

   以下唯讀反例在兩個 Python 版本均以 **exit 1／AssertionError** 結束：

   ```sh
   PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src:tests /opt/homebrew/bin/python3 -B -c '
   from mcts_engine.distill import build_distill_datasets
   from mcts_engine.schema_check import assert_valid
   from test_distill_split import _sample_traj
   t = _sample_traj("tree-review-int")
   t["chosen"][0]["value"] = 9007199254740993
   t["rejected"][0]["value"] = 9007199254740992
   assert_valid(t, "trajectory.schema.json")
   b = build_distill_datasets([t], {"tree-review-int": "task-001"}, min_margin=0)
   assert len(b.dpo_train_records) + len(b.dpo_val_records) == 1
   '
   ```

建議項目：無。

**驗證結果**

- 四個 `test_in_memory_*` 單測：以 `/usr/bin/python3`、`/opt/homebrew/bin/python3` 分別執行，均為 **4 tests OK、exit 0**；上述額外反例則兩版均失敗。
- `scripts/verify_bdd_trace.py --root .`：**PASS，0 findings，exit 0**。
- `scripts/verify_arch.py --all --require-clean-git --root .`：**PASS，exit 0**。
- `git diff --check`：**exit 0**；基準為受審版本祖先的檢查：**exit 0**。
- 變更恰為 M8 允許的六個檔案，對照 [計畫:292](/Users/eason/playground/mcts-dual-system-p8/docs/plans/mcts-engine-p3.md:292) 相符。既有測試未修改；紅燈版本至受審版本的 `git diff --exit-code … -- tests/` 無輸出、**exit 0**。
- 最後執行 `git status --porcelain`：無輸出、**exit 0**。
- 已核對保存紀錄：雙版本各 12 項測試通過、全倉 248 項通過，見 [verify-p8-r1.log:24](/Users/eason/playground/mcts-dual-system-records/mcts-engine-p3/verify-p8-r1.log:24)、[第 320 行](/Users/eason/playground/mcts-dual-system-records/mcts-engine-p3/verify-p8-r1.log:320)；五案紅燈失敗見 [red-p8.md:28](/Users/eason/playground/mcts-dual-system-records/mcts-engine-p3/red-p8.md:28)，完整驗收記載測試 exit 0，見 [acceptance-run-p8.md:7](/Users/eason/playground/mcts-dual-system-records/mcts-engine-p3/acceptance-run-p8.md:7)。這些既有結果未涵蓋本次整數反例。

**未驗證項目與原因**

- 未重跑 `unittest discover -s tests -p "test_distill_*.py" -v`、全倉 `unittest discover`、`ac_trace.py --red／--run`：會建立測試目錄、輸出檔或報告，不符合本次嚴格唯讀限制；僅核對上述保存紀錄。
- 完整驗收報告指向的 `.scratch/ac-runs/2d27a7cf` 本機不存在，無法進一步檢查該次原始 JUnit 與資料來源檔。
- 未連線確認遠端推送狀態；交接所載「已推送」未獨立驗證。
- S14–S18 屬後續階段，核准延後依據見 [acceptance-approval-v1.md:32](/Users/eason/playground/mcts-dual-system-records/mcts-engine-p3/acceptance-approval-v1.md:32)，本輪不驗收。

**試跑觀察**

系統 Git／Python 啟動器曾輸出 `/tmp/xcrun_db-*` 快取建立遭拒訊息，但命令仍回傳上述結果。首次 heredoc 反例因 shell 嘗試建立暫存檔而遭拒，已改用 `python -B -c` 完成驗證，沒有要求放寬權限。本次未修改檔案，未執行 git 寫入操作。

審查結論：需修正