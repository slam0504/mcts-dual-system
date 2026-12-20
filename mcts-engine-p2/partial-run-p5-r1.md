# 部分驗收（僅指定案例，非完整驗收）

本次只判定指定的案例，非完整驗收；不能用於 4.6／4.7 合併驗收。

## 結論與執行資訊

結論：通過

- 指定案例（5 個）：MCTS_S05_1、MCTS_S05_2、MCTS_S05_3、MCTS_S05_4、MCTS_S05_5
- 必驗案例 0 個（指定共 5 個案例，核准例外 5 個；規格共 68 個案例）：通過 0 個、未通過 0 個
- 指令：PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 /Users/eason/playground/workflow/bdd-acceptance/tools/junit_runner.py --out {junit_dir} --pattern "test_*.py" tests
- 開始：2026-12-21T03:08:12.340+08:00
- 結束：2026-12-21T03:15:14.269+08:00
- 測試指令結束碼：0
- HEAD：5880286f6dcc1bc207342c482b67b6301147bd31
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
- 執行目錄：/Users/eason/playground/mcts-dual-system-p5/.scratch/ac-runs/f2a4c382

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
- MCTS_S05_1｜延後驗證｜剩餘風險：排定於階段 p5（M5）實作；前序階段 4.6 尚未合入，p5 仍必先提交紅燈 red-p5.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S05_2｜延後驗證｜剩餘風險：排定於階段 p5（M5）實作；前序階段 4.6 尚未合入，p5 仍必先提交紅燈 red-p5.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S05_3｜延後驗證｜剩餘風險：排定於階段 p5（M5）實作；前序階段 4.6 尚未合入，p5 仍必先提交紅燈 red-p5.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S05_4｜延後驗證｜剩餘風險：排定於階段 p5（M5）實作；前序階段 4.6 尚未合入，p5 仍必先提交紅燈 red-p5.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S05_5｜延後驗證｜剩餘風險：排定於階段 p5（M5）實作；前序階段 4.6 尚未合入，p5 仍必先提交紅燈 red-p5.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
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

- MCTS_S05_1｜通過｜預期：Payload 符合 `{"state", "model", "questions"}` 並正確解析回應，`tearDown` 關閉伺服器零殘留執行緒｜關鍵斷言：tests/test_system1_transport.py:161 # AC-ASSERT: MCTS_S05_1 HttpSystemOneTransport completes Choice/Noul/Score roundtrip, preserves unrounded floats, and cleans up server threads｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_system1_transport.System1TransportTests::test_MCTS_S05_1_http_transport_roundtrip_against_loopback_server｜tests/test_system1_transport.py:119｜通過｜資料模式：fake
- MCTS_S05_2｜通過｜預期：`Noul` 雙命題拆為兩個獨立單題 HTTP 請求，伺服器端記錄每筆請求 `questions` 長度皆為 `1`｜關鍵斷言：tests/test_system1_transport.py:227 # AC-ASSERT: MCTS_S05_2 Noul splits into two single-question HTTP requests and rejects one_question_per_request=False｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_system1_transport.System1TransportTests::test_MCTS_S05_2_enforces_single_question_per_http_request｜tests/test_system1_transport.py:192｜通過｜資料模式：fake
- MCTS_S05_3｜通過｜預期：透過伺服器端 `threading.Barrier(2, timeout=2.0)` 與在途請求峰值 `>= 2` 證明兩題同時在途而非循序阻塞｜關鍵斷言：tests/test_system1_transport.py:276 # AC-ASSERT: MCTS_S05_3 Both isolated Noul requests reach the server barrier concurrently with peak_in_flight >= 2｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_system1_transport.System1TransportTests::test_MCTS_S05_3_dispatches_isolated_noul_requests_in_parallel｜tests/test_system1_transport.py:240｜通過｜資料模式：fake
- MCTS_S05_4｜通過｜預期：逾時、連線失敗與 500 狀態轉為 `System1Unavailable`，損毀載荷轉為對應例外且不洩漏未捕獲錯誤｜關鍵斷言：tests/test_system1_transport.py:301 # AC-ASSERT: MCTS_S05_4 Timeout, connection refused, and HTTP 500 map to System1Unavailable while malformed payloads and non-127.0.0.1 URLs raise ContractViolation｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_system1_transport.System1TransportTests::test_MCTS_S05_4_maps_timeout_connection_and_http_errors｜tests/test_system1_transport.py:282｜通過｜資料模式：fake
- MCTS_S05_5｜通過｜預期：多執行緒並行橋接呼叫成功完成，共用鴨子型別 client 實例之 `timeout` 屬性全程維持原值不變｜關鍵斷言：tests/test_system1_transport.py:381 # AC-ASSERT: MCTS_S05_5 KevClientBridge creates per-thread factory instances and calls shared client concurrently without mutating timeout｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_system1_transport.System1TransportTests::test_MCTS_S05_5_kev_client_bridge_thread_safe_without_mutating_timeout｜tests/test_system1_transport.py:340｜通過｜資料模式：fake

本報告只保證規格、測試清單、本次結果與紅燈證據之間的對照；測試是否真的驗證了預期行為，需由審查核對交付證據。
