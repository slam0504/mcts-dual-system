# 部分驗收（僅指定案例，非完整驗收）

本次只判定指定的案例，非完整驗收；不能用於 4.6／4.7 合併驗收。

## 結論與執行資訊

結論：通過

- 指定案例（7 個）：MCTS_S03_1、MCTS_S03_2、MCTS_S03_3、MCTS_S03_4、MCTS_S03_5、MCTS_S03_6、MCTS_S03_7
- 必驗案例 0 個（指定共 7 個案例，核准例外 7 個；規格共 68 個案例）：通過 0 個、未通過 0 個
- 指令：PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /usr/bin/python3 /Users/eason/playground/workflow/bdd-acceptance/tools/junit_runner.py --out {junit_dir} --pattern "test_engine_tree.py" tests
- 開始：2026-12-20T23:42:48.235+08:00
- 結束：2026-12-20T23:42:48.315+08:00
- 測試指令結束碼：0
- HEAD：414adec369795f2c0e96bc91a3bb2cf20f177593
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
- 執行目錄：/Users/eason/playground/mcts-dual-system-p3/.scratch/ac-runs/ced56f90

## 未通過案例

- 無

## 核准例外

- MCTS_S02_1｜延後驗證｜剩餘風險：排定於階段 p2（M2）實作；前序階段 4.6 尚未合入，p2 仍必先提交紅燈 red-p2.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：本次未指定
- MCTS_S02_2｜延後驗證｜剩餘風險：排定於階段 p2（M2）實作；前序階段 4.6 尚未合入，p2 仍必先提交紅燈 red-p2.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：本次未指定
- MCTS_S02_3｜延後驗證｜剩餘風險：排定於階段 p2（M2）實作；前序階段 4.6 尚未合入，p2 仍必先提交紅燈 red-p2.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：本次未指定
- MCTS_S03_1｜延後驗證｜剩餘風險：排定於階段 p3（M3）實作；前序階段 4.6 尚未合入，p3 仍必先提交紅燈 red-p3.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S03_2｜延後驗證｜剩餘風險：排定於階段 p3（M3）實作；前序階段 4.6 尚未合入，p3 仍必先提交紅燈 red-p3.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S03_3｜延後驗證｜剩餘風險：排定於階段 p3（M3）實作；前序階段 4.6 尚未合入，p3 仍必先提交紅燈 red-p3.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S03_4｜延後驗證｜剩餘風險：排定於階段 p3（M3）實作；前序階段 4.6 尚未合入，p3 仍必先提交紅燈 red-p3.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S03_5｜延後驗證｜剩餘風險：排定於階段 p3（M3）實作；前序階段 4.6 尚未合入，p3 仍必先提交紅燈 red-p3.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S03_6｜延後驗證｜剩餘風險：排定於階段 p3（M3）實作；前序階段 4.6 尚未合入，p3 仍必先提交紅燈 red-p3.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S03_7｜延後驗證｜剩餘風險：排定於階段 p3（M3）實作；前序階段 4.6 尚未合入，p3 仍必先提交紅燈 red-p3.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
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

- MCTS_S03_1｜通過｜預期：未造訪非剪枝子節點優先選取，同分恆取建立索引較小者（重跑 100 次一致），並排除 `pruned` 與 `terminal` 節點｜關鍵斷言：tests/test_engine_tree.py:83 # AC-ASSERT: MCTS_S03_1 UCB1 selects lowest creation_index unvisited non-pruned non-terminal child first｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_engine_tree.TreeManagerTests::test_MCTS_S03_1_ucb1_unvisited_first_and_deterministic_tiebreak｜tests/test_engine_tree.py:66｜通過｜資料模式：fake
- MCTS_S03_2｜通過｜預期：`1.0 -> 0.0`、`10.0 -> 1.0`、`5.5 -> 0.5`、`constraint_violated -> 0.0`、`goal_reached -> 1.0`，沿祖先鏈正確累加 `visits` 與 `value_sum`｜關鍵斷言：tests/test_engine_tree.py:121 # AC-ASSERT: MCTS_S03_2 normalize_score and terminal_value map bounds accurately and backpropagate updates ancestors｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_engine_tree.TreeManagerTests::test_MCTS_S03_2_normalizes_score_and_backpropagates_along_ancestors｜tests/test_engine_tree.py:115｜通過｜資料模式：fake
- MCTS_S03_3｜通過｜預期：子節點 A `(visits=10, value_sum=6.0)` 對子節點 B `(visits=5, value_sum=4.5)` 選出平均勝率 `0.90` 的 B 而非 A｜關鍵斷言：tests/test_engine_tree.py:177 # AC-ASSERT: MCTS_S03_3 extract_golden_trajectory selects higher win_rate B (0.90) over higher visits A (0.60)｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_engine_tree.TreeManagerTests::test_MCTS_S03_3_golden_trajectory_prefers_highest_win_rate_over_visits｜tests/test_engine_tree.py:162｜通過｜資料模式：fake
- MCTS_S03_4｜通過｜預期：`extract_golden_trajectory()` 不納入任何違規或已剪枝節點，僅回傳 `[root_id]`｜關鍵斷言：tests/test_engine_tree.py:222 # AC-ASSERT: MCTS_S03_4 extract_golden_trajectory returns (root_id,) and has_viable_trajectory is False｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_engine_tree.TreeManagerTests::test_MCTS_S03_4_golden_trajectory_excludes_violated_and_pruned_paths｜tests/test_engine_tree.py:200｜通過｜資料模式：fake
- MCTS_S03_5｜通過｜預期：穩定回傳自根節點至最佳已造訪合規節點之路徑，遇到未造訪兄弟節點不發生除零錯誤｜關鍵斷言：tests/test_engine_tree.py:244 # AC-ASSERT: MCTS_S03_5 returns best visited compliant path without ZeroDivisionError on unvisited siblings｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_engine_tree.TreeManagerTests::test_MCTS_S03_5_budget_exhausted_without_terminal_returns_best_visited_path｜tests/test_engine_tree.py:226｜通過｜資料模式：fake
- MCTS_S03_6｜通過｜預期：達最大迭代次數或全樹無可展開節點時準確判定收斂原因｜關鍵斷言：tests/test_engine_tree.py:259 # AC-ASSERT: MCTS_S03_6 detects max_iterations, search_exhausted, and goal_reached convergence｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_engine_tree.TreeManagerTests::test_MCTS_S03_6_detects_max_iterations_and_search_exhausted｜tests/test_engine_tree.py:249｜通過｜資料模式：fake
- MCTS_S03_7｜通過｜預期：匯出字典通過 `schema_check` 驗證且模組匯入表不含網路或外部推論套件｜關鍵斷言：tests/test_engine_tree.py:311 # AC-ASSERT: MCTS_S03_7 exported search tree validates against search-tree.schema.json and tree.py has zero AI/network imports｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_engine_tree.TreeManagerTests::test_MCTS_S03_7_exports_valid_search_tree_schema_with_zero_ai_imports｜tests/test_engine_tree.py:283｜通過｜資料模式：fake

本報告只保證規格、測試清單、本次結果與紅燈證據之間的對照；測試是否真的驗證了預期行為，需由審查核對交付證據。
