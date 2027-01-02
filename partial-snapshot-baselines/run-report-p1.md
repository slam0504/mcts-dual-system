# 完整驗收（--run）

## 結論與執行資訊

結論：通過

- 必驗案例 4 個（規格共 4 個案例，核准例外 0 個）：通過 4 個、未通過 0 個
- 指令：PYTHONPATH=src python3 /Users/eason/playground/workflow/bdd-acceptance/tools/junit_runner.py --out {junit_dir} --pattern test_partial_snapshot_baselines_bdd.py tests
- 開始：2027-01-02T14:21:11.247+08:00
- 結束：2027-01-02T14:35:49.470+08:00
- 測試指令結束碼：0
- HEAD：16cee5e3d2209bf0c1d93a849606c5d5ba5b833e
- 規格：docs/acceptance/partial-snapshot-baselines.md
- 規格雜湊：8bb5d4ec0808adb391dabd8ca95f3d134b337d72
- 核准紀錄版本：v1
- Python 版本：3.9.6
- 作業系統：Darwin
- ac_trace.py 路徑：/Users/eason/playground/workflow/bdd-acceptance/tools/ac_trace.py
- ac_trace.py 內容雜湊：2387219ccdf6e7a71a1372792325d8b18cc9857d
- ac_trace.py 所在 commit：a3c70e840fb8f8d8313e72078485fca9ca54b20f
- ac_trace.py 位於受測工作目錄之外：是
- 執行型態：事後回放
- 執行目錄：/Users/eason/playground/mcts-dual-system-p1/.scratch/ac-runs/4115b09e

## 未通過案例

- 無

## 核准例外

- 無

## 逐案例證據表

實際資料模式只是測試自己宣告的內容，宣告與程式碼是否一致需由審查核對。

### 紅燈證據綁定

- 紅燈 commit 057b8503e62aa55e688229a347ec6cbb46d8fc14 是 HEAD 的祖先；測試檔 git diff --stat（紅燈 commit 到 HEAD）：
     tests/test_partial_snapshot_baselines_bdd.py | 205 ++++++++++++++++++++++++++-
     1 file changed, 199 insertions(+), 6 deletions(-)

### 以 fake 通過

- MCTSSB_S01_1｜通過｜預期：三種故障情境皆維持原例外拋出（CLI 回傳非零）；`last_partial_search_tree_snapshot` 完整保留故障前 100% 已展開節點並通過 `search_tree` Schema 驗證；CLI 啟用 `--save-search-tree` 時成功寫出私密快照 JSON；下次 `run()` 開頭重置該屬性不殘留舊狀態｜關鍵斷言：tests/test_partial_snapshot_baselines_bdd.py:385 # AC-ASSERT: MCTSSB_S01_1 DecisionEngine preserves schema-valid partial snapshot on PolicyGenerator TimeoutError/RuntimeError and FinalExecutor RuntimeError, resets on next run(), and CLI --save-search-tree writes .private/ snapshot on failure｜紅燈證據：/Users/eason/playground/mcts-dual-system-records/partial-snapshot-baselines/red-evidence-p1.md｜紅燈 commit 057b8503e62aa55e688229a347ec6cbb46d8fc14｜規格雜湊 8bb5d4ec0808adb391dabd8ca95f3d134b337d72｜規格資料計畫：fake｜實際資料模式：fake
    - 紅燈失敗訊息：test_partial_snapshot_baselines_bdd.PartialSnapshotBaselinesBddTests::test_MCTSSB_S01_1_partial_snapshot_preserved_on_l2_faults_and_cli_save｜AttributeError｜'DecisionEngine' object has no attribute 'last_partial_search_tree_snapshot'
    - 測試 test_partial_snapshot_baselines_bdd.PartialSnapshotBaselinesBddTests::test_MCTSSB_S01_1_partial_snapshot_preserved_on_l2_faults_and_cli_save｜tests/test_partial_snapshot_baselines_bdd.py:357｜通過｜資料模式：fake
- MCTSSB_S01_2｜通過｜預期：(1) 強制公開模式 fail-closed 拒絕寫入，公開目錄零殘留檔；(2) `O_EXCL` 拒覆寫既有快照檔；(3) Shadow 故障零污染 L2 搜尋樹與 partial snapshot（與純 L2 基準樹完全一致）｜關鍵斷言：tests/test_partial_snapshot_baselines_bdd.py:655 # AC-ASSERT: MCTSSB_S01_2 forced public mode fails closed with zero public files, O_EXCL refuses overwrite of existing partial snapshot, and Shadow failure zero-pollutes L2 search tree｜紅燈證據：/Users/eason/playground/mcts-dual-system-records/partial-snapshot-baselines/red-evidence-p1.md｜紅燈 commit 057b8503e62aa55e688229a347ec6cbb46d8fc14｜規格雜湊 8bb5d4ec0808adb391dabd8ca95f3d134b337d72｜規格資料計畫：fake｜實際資料模式：fake
    - 紅燈失敗訊息：test_partial_snapshot_baselines_bdd.PartialSnapshotBaselinesBddTests::test_MCTSSB_S01_2_private_fail_closed_o_excl_and_shadow_isolation｜AttributeError｜'DecisionEngine' object has no attribute 'last_partial_search_tree_snapshot'
    - 測試 test_partial_snapshot_baselines_bdd.PartialSnapshotBaselinesBddTests::test_MCTSSB_S01_2_private_fail_closed_o_excl_and_shadow_isolation｜tests/test_partial_snapshot_baselines_bdd.py:599｜通過｜資料模式：fake
- MCTSSB_S02_1｜通過｜預期：兩次正常執行皆回傳 exit `0` 且 JSON 輸出完全一致；包含 `schema_version="mcts-baseline-bench/1"`、三地形 × 四基線指標（`mean_best_score`/`win_rate`/`mean_convergence_step`/`mean_budget_used`）及 `l2_only_isolation=true`、`zero_l1_calls=true`；非法參數回傳非零退出碼｜關鍵斷言：tests/test_partial_snapshot_baselines_bdd.py:862 # AC-ASSERT: MCTSSB_S02_1 benchmark_baselines.py emits deterministic mcts-baseline-bench/1 JSON with l2_only_isolation=true, zero_l1_calls=true, 3x4 metrics, and rejects invalid --trials/--budgets with non-zero exit｜紅燈證據：/Users/eason/playground/mcts-dual-system-records/partial-snapshot-baselines/red-evidence-p1.md｜紅燈 commit 057b8503e62aa55e688229a347ec6cbb46d8fc14｜規格雜湊 8bb5d4ec0808adb391dabd8ca95f3d134b337d72｜規格資料計畫：fake｜實際資料模式：fake
    - 紅燈失敗訊息：test_partial_snapshot_baselines_bdd.PartialSnapshotBaselinesBddTests::test_MCTSSB_S02_1_benchmark_baselines_deterministic_and_rejects_invalid_args｜AssertionError｜2 != 0 : /Applications/Xcode.app/Contents/Developer/usr/bin/python3: can't open file '/Users/eason/playground/mcts-dual-system-p1/scripts/benchmark_baselines.py…
    - 測試 test_partial_snapshot_baselines_bdd.PartialSnapshotBaselinesBddTests::test_MCTSSB_S02_1_benchmark_baselines_deterministic_and_rejects_invalid_args｜tests/test_partial_snapshot_baselines_bdd.py:819｜通過｜資料模式：fake
- MCTSSB_S03_1｜通過｜預期：兩者皆回傳 exit `0`，既有測試與架構邊界檢查無任何失敗或退化｜關鍵斷言：tests/test_partial_snapshot_baselines_bdd.py:1089 # AC-ASSERT: MCTSSB_S03_1 existing unittest suite and scripts/verify_arch.py --all both exit 0 without regression｜紅燈證據：既有案例，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_partial_snapshot_baselines_bdd.PartialSnapshotBaselinesBddTests::test_MCTSSB_S03_1_existing_suite_and_verify_arch_pass｜tests/test_partial_snapshot_baselines_bdd.py:1015｜通過｜資料模式：fake

### 以 sandbox／real 通過

- 無

### 未通過或核准例外（不計入通過）

- 無

本報告只保證規格、測試清單、本次結果與紅燈證據之間的對照；測試是否真的驗證了預期行為，需由審查核對交付證據。
