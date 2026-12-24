本輪需修正：上一輪的整數精度反例已通過，但仍有一項合法數值輸入導致匯出失敗。

基準 SHA：f849dd3d773baa6c5d4874f6dca11d8ead9d437d
受審 SHA：ab667579a1db58f5a0c2ffd36fa14ee8b47898a6

**問題清單**

1. **[阻塞] 大整數與小數混合配對時，合法差值仍可能因 `float` 溢位而無法匯出。**

   [distill.py:754](/Users/eason/playground/mcts-dual-system-p8/src/mcts_engine/distill.py:754) 將精確差值轉回 `float`；溢位後僅允許整數差值改用 `int`，非整數差值會於 [distill.py:768](/Users/eason/playground/mcts-dual-system-p8/src/mcts_engine/distill.py:768) 拋出 `ContractViolation`。

   實測同父節點的 `chosen.value=10**400`、`rejected.value=0.5` 通過 Schema，且差距嚴格大於 `min_margin=0`，卻無法輸出配對。Schema 未限制數值範圍：[trajectory.schema.json:105](/Users/eason/playground/mcts-dual-system-p8/schemas/trajectory.schema.json:105)。這違反 [驗收規格:175](/Users/eason/playground/mcts-dual-system-p8/docs/acceptance/mcts-engine-p3.md:175) 與 [M8 計畫:284](/Users/eason/playground/mcts-dual-system-p8/docs/plans/mcts-engine-p3.md:284)，屬第一層「規格未達」。

   以下唯讀反例分別使用 `/usr/bin/python3`、`/opt/homebrew/bin/python3` 執行，均輸出 `Schema PASS; same parent: True`，隨後以 **exit 1／`ContractViolation: margin overflowed float range`** 結束：

   ```sh
   PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src:tests /opt/homebrew/bin/python3 -B -c '
   from mcts_engine.distill import build_distill_datasets
   from mcts_engine.schema_check import assert_valid
   from test_distill_split import _sample_traj
   t = _sample_traj("tree-review-mixed")
   t["chosen"][0]["value"] = 10**400
   t["rejected"][0]["value"] = 0.5
   assert_valid(t, "trajectory.schema.json")
   print("Schema PASS; same parent:",
         t["chosen"][0]["parent_node_id"] == t["rejected"][0]["parent_node_id"],
         flush=True)
   b = build_distill_datasets(
       [t], {"tree-review-mixed": "task-001"}, min_margin=0)
   assert len(b.dpo_train_records + b.dpo_val_records) == 1
   '
   ```

   須修正合法混合數值差值的輸出處理，並追加回歸測試。交接紀錄所述「消除……溢位風險」亦須隨修正更新：[handoff-p8.md:3](/Users/eason/playground/mcts-dual-system-records/mcts-engine-p3/handoff-p8.md:3)。

建議項目：無。

**驗證結果**

- Python **3.9.6／3.15.2** 分別執行四個 `test_in_memory_*`：均 **4 tests OK、exit 0**，包含上一輪 `2**53` 精度反例、嚴格門檻及巨大整數相減案例；斷言見 [test_distill_dpo.py:329](/Users/eason/playground/mcts-dual-system-p8/tests/test_distill_dpo.py:329)、[第 383 行](/Users/eason/playground/mcts-dual-system-p8/tests/test_distill_dpo.py:383)。
- 兩版執行 `scripts/verify_bdd_trace.py --root .`：均 **PASS、0 findings、exit 0**。
- 兩版執行 `scripts/verify_arch.py --all --require-clean-git --root .`：均 **PASS、exit 0**。
- `git diff --check`、`git merge-base --is-ancestor` 對指定版本檢查：均 **exit 0**。
- 白名單自核：變更恰為 [計畫:292](/Users/eason/playground/mcts-dual-system-p8/docs/plans/mcts-engine-p3.md:292) 允許的六檔，**exit 0**。紅燈版本至受審版本的測試差異只有新增：DPO **196 行**、split **13 行**，刪除均為 **0 行**。
- 保存紀錄記載兩版各 **12 tests OK**、全倉 **248 tests OK**；這是讀取既有證據，並非本輪重跑：[verify-p8-r2.log:47](/Users/eason/playground/mcts-dual-system-records/mcts-engine-p3/verify-p8-r2.log:47)、[第 65 行](/Users/eason/playground/mcts-dual-system-records/mcts-engine-p3/verify-p8-r2.log:65)、[第 328 行](/Users/eason/playground/mcts-dual-system-records/mcts-engine-p3/verify-p8-r2.log:328)。
- 完整驗收報告記載的 HEAD 與受審版本相符、測試 exit 0；其中必驗案例為 **4/4**，S10–S13 另列為核准例外下的本次通過結果：[acceptance-run-p8.md:7](/Users/eason/playground/mcts-dual-system-records/mcts-engine-p3/acceptance-run-p8.md:7)、[第 43 行](/Users/eason/playground/mcts-dual-system-records/mcts-engine-p3/acceptance-run-p8.md:43)。上述紀錄未涵蓋本輪混合數值反例。
- 最後 `git status --porcelain` 無輸出、**exit 0**。

**未驗證項目與原因**

- 未重跑 `unittest discover -s tests -p "test_distill_*.py" -v`、全倉 `unittest discover`、`ac_trace.py --red／--run`：會建立測試目錄、輸出檔或報告，不符合嚴格唯讀限制。
- 驗收報告指向的 `.scratch/ac-runs/a9beb7b1` 實測不存在，無法檢查該次原始 JUnit 與資料來源檔；路徑見 [acceptance-run-p8.md:23](/Users/eason/playground/mcts-dual-system-records/mcts-engine-p3/acceptance-run-p8.md:23)。
- 未連線確認遠端推送狀態，交接所載「已推送」未獨立驗證。
- S14–S18 屬後續階段，本輪不驗收；延後依據見 [acceptance-approval-v1.md:32](/Users/eason/playground/mcts-dual-system-records/mcts-engine-p3/acceptance-approval-v1.md:32)。

**試跑觀察**

系統 Git／Python 啟動器嘗試建立 `/tmp/xcrun_db-*` 快取時遭沙盒拒絕，但相關檢查仍取得上述結果。本輪未要求放寬權限、未修改檔案、未執行 git 寫入操作。

審查結論：需修正