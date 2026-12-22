# 部分驗收（僅指定案例，非完整驗收）

本次只判定指定的案例，非完整驗收；不能用於 4.6／4.7 合併驗收。

## 結論與執行資訊

結論：通過

- 指定案例（16 個）：MCTS_S09_1、MCTS_S09_2、MCTS_S09_3、MCTS_S09_4、MCTS_S09_5、MCTS_S10_1、MCTS_S10_2、MCTS_S10_3、MCTS_S10_4、MCTS_S10_5、MCTS_S10_6、MCTS_S10_7、MCTS_S10_8、MCTS_S10_9、MCTS_S11_1、MCTS_S11_2
- 必驗案例 0 個（指定共 16 個案例，核准例外 16 個；規格共 68 個案例）：通過 0 個、未通過 0 個
- 指令：PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /usr/bin/python3 /Users/eason/playground/workflow/bdd-acceptance/tools/junit_runner.py --out {junit_dir} --pattern "test_*.py" tests
- 開始：2026-12-22T15:23:07.772+08:00
- 結束：2026-12-22T15:37:06.242+08:00
- 測試指令結束碼：0
- HEAD：686b08f5e8697570ed9a44848bb4e6d5f9472e61
- 規格：docs/acceptance/mcts-engine-p2.md
- 規格雜湊：4deab446c5b95bd479db7a4718c5fe026c3ff2f2
- 核准紀錄版本：v1
- Python 版本：3.9.6
- 作業系統：Darwin
- ac_trace.py 路徑：/Users/eason/playground/workflow/bdd-acceptance/tools/ac_trace.py
- ac_trace.py 內容雜湊：2387219ccdf6e7a71a1372792325d8b18cc9857d
- ac_trace.py 所在 commit：5308f2ef0e4ba3ec9d140403220869fb265239ef
- ac_trace.py 位於受測工作目錄之外：是
- 執行型態：事後回放
- 執行目錄：/Users/eason/playground/mcts-dual-system-p9/.scratch/ac-runs/ccfdac11

## 未通過案例

- 無

## 核准例外

- MCTS_S02_1｜延後驗證｜剩餘風險：排定於階段 p2（M2）實作；前序階段 4.6 尚未合入，p2 仍必先提交紅燈 red-p2.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：本次未指定
- MCTS_S02_2｜延後驗證｜剩餘風險：排定於階段 p2（M2）實作；前序階段 4.6 尚未合入，p2 仍必先提交紅燈 red-p2.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：本次未指定
- MCTS_S02_3｜延後驗證｜剩餘風險：排定於階段 p2（M2）實作；前序階段 4.6 尚未合入，p2 仍必先提交紅燈 red-p2.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：本次未指定
- MCTS_S03_1｜延後驗證｜剩餘風險：排定於階段 p3（M3）實作；前序階段 4.6 尚未合入，p3 仍必先提交紅燈 red-p3.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：本次未指定
- MCTS_S03_2｜延後驗證｜剩餘風險：排定於階段 p3（M3）實作；前序階段 4.6 尚未合入，p3 仍必先提交紅燈 red-p3.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：本次未指定
- MCTS_S03_3｜延後驗證｜剩餘風險：排定於階段 p3（M3）實作；前序階段 4.6 尚未合入，p3 仍必先提交紅燈 red-p3.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：本次未指定
- MCTS_S03_4｜延後驗證｜剩餘風險：排定於階段 p3（M3）實作；前序階段 4.6 尚未合入，p3 仍必先提交紅燈 red-p3.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：本次未指定
- MCTS_S03_5｜延後驗證｜剩餘風險：排定於階段 p3（M3）實作；前序階段 4.6 尚未合入，p3 仍必先提交紅燈 red-p3.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：本次未指定
- MCTS_S03_6｜延後驗證｜剩餘風險：排定於階段 p3（M3）實作；前序階段 4.6 尚未合入，p3 仍必先提交紅燈 red-p3.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：本次未指定
- MCTS_S03_7｜延後驗證｜剩餘風險：排定於階段 p3（M3）實作；前序階段 4.6 尚未合入，p3 仍必先提交紅燈 red-p3.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：本次未指定
- MCTS_S04_1｜延後驗證｜剩餘風險：排定於階段 p4（M4）實作；前序階段 4.6 尚未合入，p4 仍必先提交紅燈 red-p4.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：本次未指定
- MCTS_S04_2｜延後驗證｜剩餘風險：排定於階段 p4（M4）實作；前序階段 4.6 尚未合入，p4 仍必先提交紅燈 red-p4.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：本次未指定
- MCTS_S04_3｜延後驗證｜剩餘風險：排定於階段 p4（M4）實作；前序階段 4.6 尚未合入，p4 仍必先提交紅燈 red-p4.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：本次未指定
- MCTS_S04_4｜延後驗證｜剩餘風險：排定於階段 p4（M4）實作；前序階段 4.6 尚未合入，p4 仍必先提交紅燈 red-p4.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：本次未指定
- MCTS_S04_5｜延後驗證｜剩餘風險：排定於階段 p4（M4）實作；前序階段 4.6 尚未合入，p4 仍必先提交紅燈 red-p4.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：本次未指定
- MCTS_S04_6｜延後驗證｜剩餘風險：排定於階段 p4（M4）實作；前序階段 4.6 尚未合入，p4 仍必先提交紅燈 red-p4.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：本次未指定
- MCTS_S05_1｜延後驗證｜剩餘風險：排定於階段 p5（M5）實作；前序階段 4.6 尚未合入，p5 仍必先提交紅燈 red-p5.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：本次未指定
- MCTS_S05_2｜延後驗證｜剩餘風險：排定於階段 p5（M5）實作；前序階段 4.6 尚未合入，p5 仍必先提交紅燈 red-p5.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：本次未指定
- MCTS_S05_3｜延後驗證｜剩餘風險：排定於階段 p5（M5）實作；前序階段 4.6 尚未合入，p5 仍必先提交紅燈 red-p5.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：本次未指定
- MCTS_S05_4｜延後驗證｜剩餘風險：排定於階段 p5（M5）實作；前序階段 4.6 尚未合入，p5 仍必先提交紅燈 red-p5.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：本次未指定
- MCTS_S05_5｜延後驗證｜剩餘風險：排定於階段 p5（M5）實作；前序階段 4.6 尚未合入，p5 仍必先提交紅燈 red-p5.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：本次未指定
- MCTS_S06_1｜延後驗證｜剩餘風險：排定於階段 p6（M6）實作；前序階段 4.6 尚未合入，p6 仍必先提交紅燈 red-p6.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：本次未指定
- MCTS_S06_2｜延後驗證｜剩餘風險：排定於階段 p6（M6）實作；前序階段 4.6 尚未合入，p6 仍必先提交紅燈 red-p6.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：本次未指定
- MCTS_S06_3｜延後驗證｜剩餘風險：排定於階段 p6（M6）實作；前序階段 4.6 尚未合入，p6 仍必先提交紅燈 red-p6.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：本次未指定
- MCTS_S06_4｜延後驗證｜剩餘風險：排定於階段 p6（M6）實作；前序階段 4.6 尚未合入，p6 仍必先提交紅燈 red-p6.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：本次未指定
- MCTS_S06_5｜延後驗證｜剩餘風險：排定於階段 p6（M6）實作；前序階段 4.6 尚未合入，p6 仍必先提交紅燈 red-p6.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：本次未指定
- MCTS_S06_6｜延後驗證｜剩餘風險：排定於階段 p6（M6）實作；前序階段 4.6 尚未合入，p6 仍必先提交紅燈 red-p6.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：本次未指定
- MCTS_S06_7｜延後驗證｜剩餘風險：排定於階段 p6（M6）實作；前序階段 4.6 尚未合入，p6 仍必先提交紅燈 red-p6.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：本次未指定
- MCTS_S07_1｜延後驗證｜剩餘風險：排定於階段 p7（M7）實作；前序階段 4.6 尚未合入，p7 仍必先提交紅燈 red-p7.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：本次未指定
- MCTS_S07_2｜延後驗證｜剩餘風險：排定於階段 p7（M7）實作；前序階段 4.6 尚未合入，p7 仍必先提交紅燈 red-p7.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：本次未指定
- MCTS_S07_3｜延後驗證｜剩餘風險：排定於階段 p7（M7）實作；前序階段 4.6 尚未合入，p7 仍必先提交紅燈 red-p7.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：本次未指定
- MCTS_S07_4｜延後驗證｜剩餘風險：排定於階段 p7（M7）實作；前序階段 4.6 尚未合入，p7 仍必先提交紅燈 red-p7.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：本次未指定
- MCTS_S07_5｜延後驗證｜剩餘風險：排定於階段 p7（M7）實作；前序階段 4.6 尚未合入，p7 仍必先提交紅燈 red-p7.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：本次未指定
- MCTS_S07_6｜延後驗證｜剩餘風險：排定於階段 p7（M7）實作；前序階段 4.6 尚未合入，p7 仍必先提交紅燈 red-p7.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：本次未指定
- MCTS_S08_1｜延後驗證｜剩餘風險：排定於階段 p8（M8）實作；前序階段 4.6 尚未合入，p8 仍必先提交紅燈 red-p8.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：本次未指定
- MCTS_S08_2｜延後驗證｜剩餘風險：排定於階段 p8（M8）實作；前序階段 4.6 尚未合入，p8 仍必先提交紅燈 red-p8.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：本次未指定
- MCTS_S08_3｜延後驗證｜剩餘風險：排定於階段 p8（M8）實作；前序階段 4.6 尚未合入，p8 仍必先提交紅燈 red-p8.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：本次未指定
- MCTS_S08_4｜延後驗證｜剩餘風險：排定於階段 p8（M8）實作；前序階段 4.6 尚未合入，p8 仍必先提交紅燈 red-p8.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：本次未指定
- MCTS_S08_5｜延後驗證｜剩餘風險：排定於階段 p8（M8）實作；前序階段 4.6 尚未合入，p8 仍必先提交紅燈 red-p8.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：本次未指定
- MCTS_S08_6｜延後驗證｜剩餘風險：排定於階段 p8（M8）實作；前序階段 4.6 尚未合入，p8 仍必先提交紅燈 red-p8.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：本次未指定
- MCTS_S08_7｜延後驗證｜剩餘風險：排定於階段 p8（M8）實作；前序階段 4.6 尚未合入，p8 仍必先提交紅燈 red-p8.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：本次未指定
- MCTS_S09_1｜延後驗證｜剩餘風險：排定於階段 p9（M9）實作；前序階段 4.6 尚未合入，p9 仍必先提交紅燈 red-p9.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S09_2｜延後驗證｜剩餘風險：排定於階段 p9（M9）實作；前序階段 4.6 尚未合入，p9 仍必先提交紅燈 red-p9.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S09_3｜延後驗證｜剩餘風險：排定於階段 p9（M9）實作；前序階段 4.6 尚未合入，p9 仍必先提交紅燈 red-p9.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S09_4｜延後驗證｜剩餘風險：排定於階段 p9（M9）實作；前序階段 4.6 尚未合入，p9 仍必先提交紅燈 red-p9.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S09_5｜延後驗證｜剩餘風險：排定於階段 p9（M9）實作；前序階段 4.6 尚未合入，p9 仍必先提交紅燈 red-p9.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S10_1｜延後驗證｜剩餘風險：排定於階段 p9（M9）實作；前序階段 4.6 尚未合入，p9 仍必先提交紅燈 red-p9.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S10_2｜延後驗證｜剩餘風險：排定於階段 p9（M9）實作；前序階段 4.6 尚未合入，p9 仍必先提交紅燈 red-p9.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S10_3｜延後驗證｜剩餘風險：排定於階段 p9（M9）實作；前序階段 4.6 尚未合入，p9 仍必先提交紅燈 red-p9.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S10_4｜延後驗證｜剩餘風險：排定於階段 p9（M9）實作；前序階段 4.6 尚未合入，p9 仍必先提交紅燈 red-p9.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S10_5｜延後驗證｜剩餘風險：排定於階段 p9（M9）實作；前序階段 4.6 尚未合入，p9 仍必先提交紅燈 red-p9.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S10_6｜延後驗證｜剩餘風險：排定於階段 p9（M9）實作；前序階段 4.6 尚未合入，p9 仍必先提交紅燈 red-p9.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S10_7｜延後驗證｜剩餘風險：排定於階段 p9（M9）實作；前序階段 4.6 尚未合入，p9 仍必先提交紅燈 red-p9.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S10_8｜延後驗證｜剩餘風險：排定於階段 p9（M9）實作；前序階段 4.6 尚未合入，p9 仍必先提交紅燈 red-p9.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S10_9｜延後驗證｜剩餘風險：排定於階段 p9（M9）實作；前序階段 4.6 尚未合入，p9 仍必先提交紅燈 red-p9.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S11_1｜延後驗證｜剩餘風險：排定於階段 p9（M9）實作；前序階段 4.6 尚未合入，p9 仍必先提交紅燈 red-p9.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S11_2｜延後驗證｜剩餘風險：排定於階段 p9（M9）實作；前序階段 4.6 尚未合入，p9 仍必先提交紅燈 red-p9.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S12_1｜延後驗證｜剩餘風險：排定於階段 p10（M10）實作；前序階段 4.6 尚未合入，p10 仍必先提交紅燈 red-p10.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：本次未指定
- MCTS_S12_2｜延後驗證｜剩餘風險：排定於階段 p10（M10）實作；前序階段 4.6 尚未合入，p10 仍必先提交紅燈 red-p10.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：本次未指定
- MCTS_S12_3｜延後驗證｜剩餘風險：排定於階段 p10（M10）實作；前序階段 4.6 尚未合入，p10 仍必先提交紅燈 red-p10.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：本次未指定
- MCTS_S12_4｜延後驗證｜剩餘風險：排定於階段 p11（M11）實作；前序階段 4.6 尚未合入，p11 仍必先提交紅燈 red-p11.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：本次未指定
- MCTS_S12_5｜延後驗證｜剩餘風險：排定於階段 p11（M11）實作；前序階段 4.6 尚未合入，p11 仍必先提交紅燈 red-p11.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：本次未指定
- MCTS_S12_6｜延後驗證｜剩餘風險：排定於階段 p11（M11）實作；前序階段 4.6 尚未合入，p11 仍必先提交紅燈 red-p11.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：本次未指定

## 逐案例證據表

實際資料模式只是測試自己宣告的內容，宣告與程式碼是否一致需由審查核對。

### 以 fake 通過

- 無

### 以 sandbox／real 通過

- 無

### 未通過或核准例外（不計入通過）

- MCTS_S09_1｜通過｜預期：`FinalExecutor` 實際收到最高平均勝率路徑而非高造訪低勝率路徑，且 `EngineResult` 欄位完整｜關鍵斷言：tests/test_engine_decision.py:407 # AC-ASSERT: MCTS_S09_1 DecisionEngine orchestrates 8-round loop and passes highest win-rate Golden Trajectory B (5, 4.5) over higher-visit A (10, 6.0) to FinalExecutor｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_engine_decision.DecisionEngineTests::test_MCTS_S09_1_orchestrates_loop_and_passes_highest_win_rate_path_to_executor｜tests/test_engine_decision.py:298｜通過｜資料模式：fake
- MCTS_S09_2｜通過｜預期：迭代前偵測 `run_deadline - clock() <= 0` 即停止迭代並將已探索最佳合規路徑交給 `FinalExecutor`｜關鍵斷言：tests/test_engine_decision.py:614 # AC-ASSERT: MCTS_S09_2 DecisionEngine stops with latency_budget_exhausted when run_deadline is reached and passes best visited path to FinalExecutor｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_engine_decision.DecisionEngineTests::test_MCTS_S09_2_converges_with_latency_budget_exhausted_when_run_deadline_reached｜tests/test_engine_decision.py:500｜通過｜資料模式：fake
- MCTS_S09_3｜通過｜預期：`EngineResult` 為 `stop_reason="no_viable_trajectory"`、`viable=False`、`final_output=None`，`FinalExecutor` 呼叫次數為 `0`｜關鍵斷言：tests/test_engine_decision.py:682 # AC-ASSERT: MCTS_S09_3 all constraint_violated candidates converge with stop_reason='no_viable_trajectory', viable=False, final_output=None, and zero FinalExecutor or Score calls｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_engine_decision.DecisionEngineTests::test_MCTS_S09_3_all_violated_candidates_yield_no_viable_trajectory_without_executor｜tests/test_engine_decision.py:634｜通過｜資料模式：fake
- MCTS_S09_4｜通過｜預期：影子評估不影響剪枝、早停與反向傳播決策（與 `l2_only` 搜尋樹結果一致）｜關鍵斷言：tests/test_engine_decision.py:825 # AC-ASSERT: MCTS_S09_4 shadow mode locks all four safety flags, produces search_tree_snapshot identical to l2_only despite adversarial System 1 outputs, and exposes trajectory_outcome｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_engine_decision.DecisionEngineTests::test_MCTS_S09_4_shadow_mode_isolates_search_decisions_and_exposes_trajectory_outcome｜tests/test_engine_decision.py:691｜通過｜資料模式：fake
- MCTS_S09_5｜通過｜預期：切換後下一輪立即停用 System 1 改由 `HeuristicRules` 完成剩餘搜尋，回滾後呼叫數為 `0`｜關鍵斷言：tests/test_engine_decision.py:1657 # AC-ASSERT: MCTS_S09_5 switching KEVH_L1_ENABLED=0 mid-search latches l2_only within <=5s with system1_calls_after_rollback == 0 and zero post-flip client calls｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_engine_decision.DecisionEngineTests::test_MCTS_S09_5_mid_search_rollback_takes_effect_before_next_round_with_zero_calls｜tests/test_engine_decision.py:1581｜通過｜資料模式：fake
- MCTS_S10_1｜通過｜預期：5 個候選行動依機率保留 Top-K 子節點，其餘未入選節點標記為 `pruned`｜關鍵斷言：tests/test_bdd_scenarios.py:302 # AC-ASSERT: MCTS_S10_1 Choice retains Top-3 of 5 candidates sorted by probability, marks unchosen 2 as pruned, and injects full 5-section context｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_bdd_scenarios.CoreBddScenarioTests::test_MCTS_S10_1_core_pruning_topk｜tests/test_bdd_scenarios.py:247｜通過｜資料模式：fake
- MCTS_S10_2｜通過｜預期：`viability=0.04 < 0.10` 且 `goal=0.98 > 0.95` 時標記 `terminal`、跳過 `Score` 並以 `0.0` 執行反向傳播｜關鍵斷言：tests/test_bdd_scenarios.py:354 # AC-ASSERT: MCTS_S10_2 viability=0.04 < 0.10 overrides goal=0.98 > 0.95 as constraint_violated, marks terminal, skips Score, and backpropagates 0.0｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_bdd_scenarios.CoreBddScenarioTests::test_MCTS_S10_2_core_early_stop_constraint_violated｜tests/test_bdd_scenarios.py:314｜通過｜資料模式：fake
- MCTS_S10_3｜通過｜預期：`viability=0.96`、`goal=0.97 > 0.95` 時判定 `goal_reached`、跳過 `Score` 並以 `1.0` 執行反向傳播｜關鍵斷言：tests/test_bdd_scenarios.py:406 # AC-ASSERT: MCTS_S10_3 viability=0.96 and goal=0.97 > 0.95 triggers goal_reached, skips Score, backpropagates 1.0, and converges immediately｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_bdd_scenarios.CoreBddScenarioTests::test_MCTS_S10_3_core_early_stop_goal_reached｜tests/test_bdd_scenarios.py:366｜通過｜資料模式：fake
- MCTS_S10_4｜通過｜預期：`viability=0.94`、`goal=0.01 < 0.95` 時判定 `continue`，對存活節點執行 `Score` 價值打分與反向傳播｜關鍵斷言：tests/test_bdd_scenarios.py:460 # AC-ASSERT: MCTS_S10_4 viability=0.94 and goal=0.01 < 0.95 yields continue, invokes Score, and backpropagates normalized score 0.80｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_bdd_scenarios.CoreBddScenarioTests::test_MCTS_S10_4_core_early_stop_compliant_continue｜tests/test_bdd_scenarios.py:419｜通過｜資料模式：fake
- MCTS_S10_5｜通過｜預期：存活節點完成 `[1, 10]` 價值打分與正規化反向傳播，收斂後將最高勝率黃金軌跡交由 `FinalExecutor` 執行｜關鍵斷言：tests/test_bdd_scenarios.py:524 # AC-ASSERT: MCTS_S10_5 surviving nodes normalize [1,10] scores, accumulate visits/value_sum along ancestors, and deliver Golden Trajectory to FinalExecutor｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_bdd_scenarios.CoreBddScenarioTests::test_MCTS_S10_5_core_score_backprop_golden｜tests/test_bdd_scenarios.py:469｜通過｜資料模式：fake
- MCTS_S10_6｜通過｜預期：自動切換至 `HeuristicRules` 維持安全搜尋，且當輪決策延遲維持於 `2000` 毫秒預算上限內｜關鍵斷言：tests/test_bdd_scenarios.py:610 # AC-ASSERT: MCTS_S10_6 FastEvaluator timeout or unavailability auto-degrades to HeuristicRules and finishes strictly within per-round and 2000ms budget｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_bdd_scenarios.CoreBddScenarioTests::test_MCTS_S10_6_core_system1_auto_degrade｜tests/test_bdd_scenarios.py:537｜通過｜資料模式：fake
- MCTS_S10_7｜通過｜預期：於 `5` 秒內且下一輪迭代前停用快思考評估器、切換為 `l2_only` 由 `HeuristicRules` 接手，且 `system1_calls_after_rollback == 0`｜關鍵斷言：tests/test_bdd_scenarios.py:669 # AC-ASSERT: MCTS_S10_7 KEVH_L1_ENABLED=0 disables FastEvaluator within <=5s, switches effective_mode to l2_only with HeuristicRules, and keeps system1_calls_after_rollback == 0｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_bdd_scenarios.CoreBddScenarioTests::test_MCTS_S10_7_core_manual_rollback_env｜tests/test_bdd_scenarios.py:620｜通過｜資料模式：fake
- MCTS_S10_8｜通過｜預期：有效 `KEV_HARNESS_PRIVATE_DIR` 下將同父配對分支與黃金軌跡寫入 `.private/`，公開目錄與 `public_sample` 零寫入｜關鍵斷言：tests/test_bdd_scenarios.py:756 # AC-ASSERT: MCTS_S10_8 paired Chosen/Rejected branches and Golden Trajectory are written strictly inside .private/ with storage_mode='private' and zero public or public_sample files｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_bdd_scenarios.CoreBddScenarioTests::test_MCTS_S10_8_core_trajectory_private_isolation｜tests/test_bdd_scenarios.py:680｜通過｜資料模式：fake
- MCTS_S10_9｜通過｜預期：`KEV_HARNESS_PRIVATE_DIR=""` 或目錄未掛載時拒絕落盤並拋出明確例外，禁止降級寫入任何公開路徑｜關鍵斷言：tests/test_bdd_scenarios.py:841 # AC-ASSERT: MCTS_S10_9 forced public mode and unmounted private directory fail closed with ForcedPublicMode/PrivateDirUnavailable and zero files written anywhere｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_bdd_scenarios.CoreBddScenarioTests::test_MCTS_S10_9_core_trajectory_fail_closed｜tests/test_bdd_scenarios.py:771｜通過｜資料模式：fake
- MCTS_S11_1｜通過｜預期：完成多輪搜尋、伺服器每請求僅收單題、`FinalExecutor` 產出解答且 `.private/` 寫入通過 Schema 之軌跡檔｜關鍵斷言：tests/test_engine_e2e_http.py:305 # AC-ASSERT: MCTS_S11_1 full 127.0.0.1 HTTP loop enforces single-question requests, skips Score on goal_reached, runs FinalExecutor, and persists valid .private trajectory｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_engine_e2e_http.EngineHttpE2ETests::test_MCTS_S11_1_full_loopback_http_decision_engine_and_private_trajectory｜tests/test_engine_e2e_http.py:191｜通過｜資料模式：fake
- MCTS_S11_2｜通過｜預期：真實 `time.monotonic` 單輪耗時 `<= per_round_ms`，且取消／回滾後釋放同步屏障時伺服器端實收新增請求數為 `0`｜關鍵斷言：tests/test_engine_e2e_http.py:441 # AC-ASSERT: MCTS_S11_2 stalled HTTP request degrades within real monotonic per_round_ms and mid-round rollback yields zero new HTTP requests at LocalSystemOneServer｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_engine_e2e_http.EngineHttpE2ETests::test_MCTS_S11_2_http_timeout_degradation_and_zero_server_requests_after_rollback｜tests/test_engine_e2e_http.py:320｜通過｜資料模式：fake

本報告只保證規格、測試清單、本次結果與紅燈證據之間的對照；測試是否真的驗證了預期行為，需由審查核對交付證據。
