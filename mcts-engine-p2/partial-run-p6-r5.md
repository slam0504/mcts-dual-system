# 部分驗收（僅指定案例，非完整驗收）

本次只判定指定的案例，非完整驗收；不能用於 4.6／4.7 合併驗收。

## 結論與執行資訊

結論：通過

- 指定案例（7 個）：MCTS_S06_1、MCTS_S06_2、MCTS_S06_3、MCTS_S06_4、MCTS_S06_5、MCTS_S06_6、MCTS_S06_7
- 必驗案例 0 個（指定共 7 個案例，核准例外 7 個；規格共 68 個案例）：通過 0 個、未通過 0 個
- 指令：PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /opt/homebrew/bin/python3 /Users/eason/playground/workflow/bdd-acceptance/tools/junit_runner.py --out {junit_dir} --pattern "test_*.py" tests
- 開始：2026-12-21T11:55:41.164+08:00
- 結束：2026-12-21T12:03:53.013+08:00
- 測試指令結束碼：0
- HEAD：1e2d7d79a83ed7a11691cb24fde46a8f9adfa3cd
- 規格：docs/acceptance/mcts-engine-p2.md
- 規格雜湊：4deab446c5b95bd479db7a4718c5fe026c3ff2f2
- 核准紀錄版本：v1
- Python 版本：3.15.2
- 作業系統：Darwin
- ac_trace.py 路徑：/Users/eason/playground/workflow/bdd-acceptance/tools/ac_trace.py
- ac_trace.py 內容雜湊：2387219ccdf6e7a71a1372792325d8b18cc9857d
- ac_trace.py 所在 commit：5308f2ef0e4ba3ec9d140403220869fb265239ef
- ac_trace.py 位於受測工作目錄之外：是
- 執行型態：事後回放
- 執行目錄：/Users/eason/playground/mcts-dual-system-p6/.scratch/ac-runs/081c9a78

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
- MCTS_S06_1｜延後驗證｜剩餘風險：排定於階段 p6（M6）實作；前序階段 4.6 尚未合入，p6 仍必先提交紅燈 red-p6.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S06_2｜延後驗證｜剩餘風險：排定於階段 p6（M6）實作；前序階段 4.6 尚未合入，p6 仍必先提交紅燈 red-p6.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S06_3｜延後驗證｜剩餘風險：排定於階段 p6（M6）實作；前序階段 4.6 尚未合入，p6 仍必先提交紅燈 red-p6.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S06_4｜延後驗證｜剩餘風險：排定於階段 p6（M6）實作；前序階段 4.6 尚未合入，p6 仍必先提交紅燈 red-p6.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S06_5｜延後驗證｜剩餘風險：排定於階段 p6（M6）實作；前序階段 4.6 尚未合入，p6 仍必先提交紅燈 red-p6.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S06_6｜延後驗證｜剩餘風險：排定於階段 p6（M6）實作；前序階段 4.6 尚未合入，p6 仍必先提交紅燈 red-p6.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S06_7｜延後驗證｜剩餘風險：排定於階段 p6（M6）實作；前序階段 4.6 尚未合入，p6 仍必先提交紅燈 red-p6.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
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
- MCTS_S09_1｜延後驗證｜剩餘風險：排定於階段 p9（M9）實作；前序階段 4.6 尚未合入，p9 仍必先提交紅燈 red-p9.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：本次未指定
- MCTS_S09_2｜延後驗證｜剩餘風險：排定於階段 p9（M9）實作；前序階段 4.6 尚未合入，p9 仍必先提交紅燈 red-p9.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：本次未指定
- MCTS_S09_3｜延後驗證｜剩餘風險：排定於階段 p9（M9）實作；前序階段 4.6 尚未合入，p9 仍必先提交紅燈 red-p9.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：本次未指定
- MCTS_S09_4｜延後驗證｜剩餘風險：排定於階段 p9（M9）實作；前序階段 4.6 尚未合入，p9 仍必先提交紅燈 red-p9.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：本次未指定
- MCTS_S09_5｜延後驗證｜剩餘風險：排定於階段 p9（M9）實作；前序階段 4.6 尚未合入，p9 仍必先提交紅燈 red-p9.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：本次未指定
- MCTS_S10_1｜延後驗證｜剩餘風險：排定於階段 p9（M9）實作；前序階段 4.6 尚未合入，p9 仍必先提交紅燈 red-p9.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：本次未指定
- MCTS_S10_2｜延後驗證｜剩餘風險：排定於階段 p9（M9）實作；前序階段 4.6 尚未合入，p9 仍必先提交紅燈 red-p9.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：本次未指定
- MCTS_S10_3｜延後驗證｜剩餘風險：排定於階段 p9（M9）實作；前序階段 4.6 尚未合入，p9 仍必先提交紅燈 red-p9.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：本次未指定
- MCTS_S10_4｜延後驗證｜剩餘風險：排定於階段 p9（M9）實作；前序階段 4.6 尚未合入，p9 仍必先提交紅燈 red-p9.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：本次未指定
- MCTS_S10_5｜延後驗證｜剩餘風險：排定於階段 p9（M9）實作；前序階段 4.6 尚未合入，p9 仍必先提交紅燈 red-p9.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：本次未指定
- MCTS_S10_6｜延後驗證｜剩餘風險：排定於階段 p9（M9）實作；前序階段 4.6 尚未合入，p9 仍必先提交紅燈 red-p9.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：本次未指定
- MCTS_S10_7｜延後驗證｜剩餘風險：排定於階段 p9（M9）實作；前序階段 4.6 尚未合入，p9 仍必先提交紅燈 red-p9.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：本次未指定
- MCTS_S10_8｜延後驗證｜剩餘風險：排定於階段 p9（M9）實作；前序階段 4.6 尚未合入，p9 仍必先提交紅燈 red-p9.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：本次未指定
- MCTS_S10_9｜延後驗證｜剩餘風險：排定於階段 p9（M9）實作；前序階段 4.6 尚未合入，p9 仍必先提交紅燈 red-p9.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：本次未指定
- MCTS_S11_1｜延後驗證｜剩餘風險：排定於階段 p9（M9）實作；前序階段 4.6 尚未合入，p9 仍必先提交紅燈 red-p9.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：本次未指定
- MCTS_S11_2｜延後驗證｜剩餘風險：排定於階段 p9（M9）實作；前序階段 4.6 尚未合入，p9 仍必先提交紅燈 red-p9.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：本次未指定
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

- MCTS_S06_1｜通過｜預期：`constraint_violated` 與 `goal_reached` 節點皆不觸發 `Score`，輸出順序與子節點索引嚴格一致｜關鍵斷言：tests/test_system1_parallel.py:327 # AC-ASSERT: MCTS_S06_1 constraint_violated and goal_reached skip Score while surviving nodes run Score and preserve Top-K index order｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_system1_parallel.ParallelEvaluatorTests::test_MCTS_S06_1_parallel_stages_skip_terminal_score_and_preserve_order｜tests/test_system1_parallel.py:269｜通過｜資料模式：fake
- MCTS_S06_2｜通過｜預期：當 `eval_deadline - clock() <= 0` 時不向 executor 提交任務，直接由 `HeuristicRules` 同步回傳並標記 `source="fallback"`｜關鍵斷言：tests/test_system1_parallel.py:610 # AC-ASSERT: MCTS_S06_2 exhausted eval_deadline submits zero tasks to executor and returns synchronous HeuristicRules fallback｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_system1_parallel.ParallelEvaluatorTests::test_MCTS_S06_2_skips_executor_submission_when_eval_deadline_exhausted｜tests/test_system1_parallel.py:530｜通過｜資料模式：fake
- MCTS_S06_3｜通過｜預期：扣除 `reserve_s` 提前截止並執行 `shutdown(wait=False, cancel_futures=True)`，單輪總耗時嚴格 `<= per_round_ms`｜關鍵斷言：tests/test_system1_parallel.py:1152 # AC-ASSERT: MCTS_S06_3 hung remote evaluation cuts off at eval_deadline with shutdown(wait=False, cancel_futures=True) within per_round_ms｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_system1_parallel.ParallelEvaluatorTests::test_MCTS_S06_3_real_monotonic_timeout_finishes_within_per_round_budget｜tests/test_system1_parallel.py:1102｜通過｜資料模式：fake
- MCTS_S06_4｜通過｜預期：取消或回滾觸發後釋放遲到 worker，新增 System 1 呼叫數為 `0` 且共享狀態零改寫｜關鍵斷言：tests/test_system1_parallel.py:1661 # AC-ASSERT: MCTS_S06_4 RoundGate atomically blocks late workers after cancel or rollback with zero new System 1 calls and zero state mutation｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_system1_parallel.ParallelEvaluatorTests::test_MCTS_S06_4_round_gate_blocks_late_workers_after_cancel_or_rollback｜tests/test_system1_parallel.py:1525｜通過｜資料模式：fake
- MCTS_S06_5｜通過｜預期：僅失敗子節點切換為 `HeuristicRules`（`source="fallback"`），同批其餘正常子節點保留 `source="system1"`｜關鍵斷言：tests/test_system1_fallback.py:303 # AC-ASSERT: MCTS_S06_5 single-node network errors or ContractViolation out-of-range scores degrade only the failing node to fallback while healthy siblings keep system1 results｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_system1_fallback.FallbackRulesTests::test_MCTS_S06_5_partial_node_failure_degrades_locally_without_aborting_batch｜tests/test_system1_fallback.py:226｜通過｜資料模式：fake
- MCTS_S06_6｜通過｜預期：依 `fallback.strategy` 決定性產出合規三原語備援結果｜關鍵斷言：tests/test_system1_fallback.py:607 # AC-ASSERT: MCTS_S06_6 HeuristicRules produces deterministic compliant fallback outputs and fallback.strategy switches cleanly to injected LocalEvaluatorProtocol｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_system1_fallback.FallbackRulesTests::test_MCTS_S06_6_deterministic_heuristics_and_injectable_local_evaluator｜tests/test_system1_fallback.py:514｜通過｜資料模式：fake
- MCTS_S06_7｜通過｜預期：批次評估返回後無任何未回收之背景工作執行緒｜關鍵斷言：tests/test_system1_parallel.py:2019 # AC-ASSERT: MCTS_S06_7 clean round completion invokes executor.shutdown(wait=True) and leaves zero stray worker threads｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_system1_parallel.ParallelEvaluatorTests::test_MCTS_S06_7_clean_completion_leaves_no_stray_worker_threads｜tests/test_system1_parallel.py:1962｜通過｜資料模式：fake

本報告只保證規格、測試清單、本次結果與紅燈證據之間的對照；測試是否真的驗證了預期行為，需由審查核對交付證據。
