# 完整驗收（--run）

## 結論與執行資訊

結論：通過

- 必驗案例 5 個（規格共 68 個案例，核准例外 63 個）：通過 5 個、未通過 0 個
- 指令：PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /opt/homebrew/bin/python3 /Users/eason/playground/workflow/bdd-acceptance/tools/junit_runner.py --out {junit_dir} --pattern "test_*.py" tests
- 開始：2026-12-23T03:20:46.828+08:00
- 結束：2026-12-23T03:35:01.801+08:00
- 測試指令結束碼：0
- HEAD：99c59fce35399b023602f4d21a0d9024d746ab41
- 規格：docs/acceptance/mcts-engine-p2.md
- 規格雜湊：4deab446c5b95bd479db7a4718c5fe026c3ff2f2
- 核准紀錄版本：v1
- Python 版本：3.9.6
- 作業系統：Darwin
- ac_trace.py 路徑：/Users/eason/playground/workflow/bdd-acceptance/tools/ac_trace.py
- ac_trace.py 內容雜湊：2387219ccdf6e7a71a1372792325d8b18cc9857d
- ac_trace.py 所在 commit：b52b0ad4f05c39ead696d52f5f0808efad23b1ac
- ac_trace.py 位於受測工作目錄之外：是
- 執行型態：事後回放
- 執行目錄：/Users/eason/playground/mcts-dual-system/.scratch/ac-runs/67d23c9a

## 未通過案例

- 無

## 核准例外

- MCTS_S02_1｜延後驗證｜剩餘風險：排定於階段 p2（M2）實作；前序階段 4.6 尚未合入，p2 仍必先提交紅燈 red-p2.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S02_2｜延後驗證｜剩餘風險：排定於階段 p2（M2）實作；前序階段 4.6 尚未合入，p2 仍必先提交紅燈 red-p2.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S02_3｜延後驗證｜剩餘風險：排定於階段 p2（M2）實作；前序階段 4.6 尚未合入，p2 仍必先提交紅燈 red-p2.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S03_1｜延後驗證｜剩餘風險：排定於階段 p3（M3）實作；前序階段 4.6 尚未合入，p3 仍必先提交紅燈 red-p3.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S03_2｜延後驗證｜剩餘風險：排定於階段 p3（M3）實作；前序階段 4.6 尚未合入，p3 仍必先提交紅燈 red-p3.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S03_3｜延後驗證｜剩餘風險：排定於階段 p3（M3）實作；前序階段 4.6 尚未合入，p3 仍必先提交紅燈 red-p3.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S03_4｜延後驗證｜剩餘風險：排定於階段 p3（M3）實作；前序階段 4.6 尚未合入，p3 仍必先提交紅燈 red-p3.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S03_5｜延後驗證｜剩餘風險：排定於階段 p3（M3）實作；前序階段 4.6 尚未合入，p3 仍必先提交紅燈 red-p3.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S03_6｜延後驗證｜剩餘風險：排定於階段 p3（M3）實作；前序階段 4.6 尚未合入，p3 仍必先提交紅燈 red-p3.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S03_7｜延後驗證｜剩餘風險：排定於階段 p3（M3）實作；前序階段 4.6 尚未合入，p3 仍必先提交紅燈 red-p3.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S04_1｜延後驗證｜剩餘風險：排定於階段 p4（M4）實作；前序階段 4.6 尚未合入，p4 仍必先提交紅燈 red-p4.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S04_2｜延後驗證｜剩餘風險：排定於階段 p4（M4）實作；前序階段 4.6 尚未合入，p4 仍必先提交紅燈 red-p4.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S04_3｜延後驗證｜剩餘風險：排定於階段 p4（M4）實作；前序階段 4.6 尚未合入，p4 仍必先提交紅燈 red-p4.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S04_4｜延後驗證｜剩餘風險：排定於階段 p4（M4）實作；前序階段 4.6 尚未合入，p4 仍必先提交紅燈 red-p4.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S04_5｜延後驗證｜剩餘風險：排定於階段 p4（M4）實作；前序階段 4.6 尚未合入，p4 仍必先提交紅燈 red-p4.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S04_6｜延後驗證｜剩餘風險：排定於階段 p4（M4）實作；前序階段 4.6 尚未合入，p4 仍必先提交紅燈 red-p4.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S05_1｜延後驗證｜剩餘風險：排定於階段 p5（M5）實作；前序階段 4.6 尚未合入，p5 仍必先提交紅燈 red-p5.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S05_2｜延後驗證｜剩餘風險：排定於階段 p5（M5）實作；前序階段 4.6 尚未合入，p5 仍必先提交紅燈 red-p5.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S05_3｜延後驗證｜剩餘風險：排定於階段 p5（M5）實作；前序階段 4.6 尚未合入，p5 仍必先提交紅燈 red-p5.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S05_4｜延後驗證｜剩餘風險：排定於階段 p5（M5）實作；前序階段 4.6 尚未合入，p5 仍必先提交紅燈 red-p5.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S05_5｜延後驗證｜剩餘風險：排定於階段 p5（M5）實作；前序階段 4.6 尚未合入，p5 仍必先提交紅燈 red-p5.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S06_1｜延後驗證｜剩餘風險：排定於階段 p6（M6）實作；前序階段 4.6 尚未合入，p6 仍必先提交紅燈 red-p6.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S06_2｜延後驗證｜剩餘風險：排定於階段 p6（M6）實作；前序階段 4.6 尚未合入，p6 仍必先提交紅燈 red-p6.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S06_3｜延後驗證｜剩餘風險：排定於階段 p6（M6）實作；前序階段 4.6 尚未合入，p6 仍必先提交紅燈 red-p6.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S06_4｜延後驗證｜剩餘風險：排定於階段 p6（M6）實作；前序階段 4.6 尚未合入，p6 仍必先提交紅燈 red-p6.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S06_5｜延後驗證｜剩餘風險：排定於階段 p6（M6）實作；前序階段 4.6 尚未合入，p6 仍必先提交紅燈 red-p6.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S06_6｜延後驗證｜剩餘風險：排定於階段 p6（M6）實作；前序階段 4.6 尚未合入，p6 仍必先提交紅燈 red-p6.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S06_7｜延後驗證｜剩餘風險：排定於階段 p6（M6）實作；前序階段 4.6 尚未合入，p6 仍必先提交紅燈 red-p6.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S07_1｜延後驗證｜剩餘風險：排定於階段 p7（M7）實作；前序階段 4.6 尚未合入，p7 仍必先提交紅燈 red-p7.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S07_2｜延後驗證｜剩餘風險：排定於階段 p7（M7）實作；前序階段 4.6 尚未合入，p7 仍必先提交紅燈 red-p7.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S07_3｜延後驗證｜剩餘風險：排定於階段 p7（M7）實作；前序階段 4.6 尚未合入，p7 仍必先提交紅燈 red-p7.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S07_4｜延後驗證｜剩餘風險：排定於階段 p7（M7）實作；前序階段 4.6 尚未合入，p7 仍必先提交紅燈 red-p7.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S07_5｜延後驗證｜剩餘風險：排定於階段 p7（M7）實作；前序階段 4.6 尚未合入，p7 仍必先提交紅燈 red-p7.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S07_6｜延後驗證｜剩餘風險：排定於階段 p7（M7）實作；前序階段 4.6 尚未合入，p7 仍必先提交紅燈 red-p7.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S08_1｜延後驗證｜剩餘風險：排定於階段 p8（M8）實作；前序階段 4.6 尚未合入，p8 仍必先提交紅燈 red-p8.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S08_2｜延後驗證｜剩餘風險：排定於階段 p8（M8）實作；前序階段 4.6 尚未合入，p8 仍必先提交紅燈 red-p8.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S08_3｜延後驗證｜剩餘風險：排定於階段 p8（M8）實作；前序階段 4.6 尚未合入，p8 仍必先提交紅燈 red-p8.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S08_4｜延後驗證｜剩餘風險：排定於階段 p8（M8）實作；前序階段 4.6 尚未合入，p8 仍必先提交紅燈 red-p8.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S08_5｜延後驗證｜剩餘風險：排定於階段 p8（M8）實作；前序階段 4.6 尚未合入，p8 仍必先提交紅燈 red-p8.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S08_6｜延後驗證｜剩餘風險：排定於階段 p8（M8）實作；前序階段 4.6 尚未合入，p8 仍必先提交紅燈 red-p8.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S08_7｜延後驗證｜剩餘風險：排定於階段 p8（M8）實作；前序階段 4.6 尚未合入，p8 仍必先提交紅燈 red-p8.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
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
- MCTS_S12_1｜延後驗證｜剩餘風險：排定於階段 p10（M10）實作；前序階段 4.6 尚未合入，p10 仍必先提交紅燈 red-p10.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S12_2｜延後驗證｜剩餘風險：排定於階段 p10（M10）實作；前序階段 4.6 尚未合入，p10 仍必先提交紅燈 red-p10.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S12_3｜延後驗證｜剩餘風險：排定於階段 p10（M10）實作；前序階段 4.6 尚未合入，p10 仍必先提交紅燈 red-p10.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S12_4｜延後驗證｜剩餘風險：排定於階段 p11（M11）實作；前序階段 4.6 尚未合入，p11 仍必先提交紅燈 red-p11.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S12_5｜延後驗證｜剩餘風險：排定於階段 p11（M11）實作；前序階段 4.6 尚未合入，p11 仍必先提交紅燈 red-p11.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過
- MCTS_S12_6｜延後驗證｜剩餘風險：排定於階段 p11（M11）實作；前序階段 4.6 尚未合入，p11 仍必先提交紅燈 red-p11.md 並於收尾 v2 撤銷例外強制驗收｜本次結果：通過

## 逐案例證據表

實際資料模式只是測試自己宣告的內容，宣告與程式碼是否一致需由審查核對。

### 紅燈證據綁定

- 紅燈 commit 8f8c20f211106d0c913783a3cc4476468fafe6e3 不是 HEAD 的祖先；經 squash commit 7c293c9aa691cccf436e8fb37cba32f9d1ac86b9（Phase mcts-engine-p2-p1、Reviewed-SHA 2eedd89bdb2ca682ecb948a71948b3f27104df78）追溯，測試檔在 Reviewed-SHA 與 HEAD 相同
- 紅燈 commit 8f8c20f211106d0c913783a3cc4476468fafe6e3 不是 HEAD 的祖先；經 squash commit 7c293c9aa691cccf436e8fb37cba32f9d1ac86b9（Phase mcts-engine-p2-p1、Reviewed-SHA 2eedd89bdb2ca682ecb948a71948b3f27104df78）追溯，測試檔在 Reviewed-SHA 與 HEAD 相同

### 以 fake 通過

- MCTS_S01_1｜通過｜預期：回傳不可變 `EngineConfig` 實例且各區塊欄位與設定值一致｜關鍵斷言：tests/test_engine_config.py:126 # AC-ASSERT: MCTS_S01_1 load_config returns immutable EngineConfig matching engine-config.schema.json｜紅燈證據：../mcts-dual-system-records/mcts-engine-p2/red-p1.md｜紅燈 commit 8f8c20f211106d0c913783a3cc4476468fafe6e3｜規格雜湊 4deab446c5b95bd479db7a4718c5fe026c3ff2f2｜規格資料計畫：fake｜實際資料模式：fake
    - 紅燈失敗訊息：test_engine_config.EngineConfigTests::test_MCTS_S01_1_loads_valid_engine_config｜NotImplementedError｜M1 Beat 1 red stub
    - 測試 test_engine_config.EngineConfigTests::test_MCTS_S01_1_loads_valid_engine_config｜tests/test_engine_config.py:117｜通過｜資料模式：fake
- MCTS_S01_2｜通過｜預期：拋出 `ConfigError` 拒絕載入，不放行超限組態｜關鍵斷言：tests/test_engine_config.py:187 # AC-ASSERT: MCTS_S01_2 load_config rejects out-of-bounds ece_max and latency budgets with ConfigError｜紅燈證據：../mcts-dual-system-records/mcts-engine-p2/red-p1.md｜紅燈 commit 8f8c20f211106d0c913783a3cc4476468fafe6e3｜規格雜湊 4deab446c5b95bd479db7a4718c5fe026c3ff2f2｜規格資料計畫：fake｜實際資料模式：fake
    - 紅燈失敗訊息：test_engine_config.EngineConfigTests::test_MCTS_S01_2_rejects_out_of_bounds_ece_and_budgets｜NotImplementedError｜M1 Beat 1 red stub
    - 測試 test_engine_config.EngineConfigTests::test_MCTS_S01_2_rejects_out_of_bounds_ece_and_budgets｜tests/test_engine_config.py:154｜通過｜資料模式：fake
- MCTS_S01_3｜通過｜預期：45 筆正反例之通過與拒絕結論與 `jsonschema_lite` 完全一致｜關鍵斷言：tests/test_engine_config.py:309 # AC-ASSERT: MCTS_S01_3 schema_check matches jsonschema_lite and manifest expectations on all 45 fixtures｜紅燈證據：../mcts-dual-system-records/mcts-engine-p2/red-p1.md｜紅燈 commit 8f8c20f211106d0c913783a3cc4476468fafe6e3｜規格雜湊 4deab446c5b95bd479db7a4718c5fe026c3ff2f2｜規格資料計畫：fake｜實際資料模式：fake
    - 紅燈失敗訊息：test_engine_config.EngineConfigTests::test_MCTS_S01_3_schema_check_matches_manifest_fixtures｜NotImplementedError｜M1 Beat 1 red stub
    - 測試 test_engine_config.EngineConfigTests::test_MCTS_S01_3_schema_check_matches_manifest_fixtures｜tests/test_engine_config.py:285｜通過｜資料模式：fake
- MCTS_S01_4｜通過｜預期：`requires-python` 為 `>=3.9` 且執行期 `dependencies` 為空陣列 `[]`｜關鍵斷言：tests/test_engine_config.py:359 # AC-ASSERT: MCTS_S01_4 pyproject.toml declares requires-python >=3.9, dependencies = [], and src layout｜紅燈證據：../mcts-dual-system-records/mcts-engine-p2/red-p1.md｜紅燈 commit 8f8c20f211106d0c913783a3cc4476468fafe6e3｜規格雜湊 4deab446c5b95bd479db7a4718c5fe026c3ff2f2｜規格資料計畫：fake｜實際資料模式：fake
    - 紅燈失敗訊息：test_engine_config.EngineConfigTests::test_MCTS_S01_4_pyproject_declares_zero_runtime_dependencies｜AssertionError｜'>=3.8' != '>=3.9'
    - 測試 test_engine_config.EngineConfigTests::test_MCTS_S01_4_pyproject_declares_zero_runtime_dependencies｜tests/test_engine_config.py:353｜通過｜資料模式：fake
- MCTS_S01_5｜通過｜預期：`ast.parse(..., feature_version=(3, 9))` 全數通過且首行含 `from __future__ import annotations`，對 3.10+ 語法樣本可檢出失敗｜關鍵斷言：tests/test_engine_pysyntax.py:41 # AC-ASSERT: MCTS_S01_5 all src and test files pass Python 3.9 AST and future annotations check while 3.10+ syntax fails｜紅燈證據：../mcts-dual-system-records/mcts-engine-p2/red-p1.md｜紅燈 commit 8f8c20f211106d0c913783a3cc4476468fafe6e3｜規格雜湊 4deab446c5b95bd479db7a4718c5fe026c3ff2f2｜規格資料計畫：fake｜實際資料模式：fake
    - 紅燈失敗訊息：test_engine_pysyntax.Py39SyntaxTests::test_MCTS_S01_5_enforces_py39_ast_and_future_annotations｜NotImplementedError｜M1 Beat 1 red stub
    - 測試 test_engine_pysyntax.Py39SyntaxTests::test_MCTS_S01_5_enforces_py39_ast_and_future_annotations｜tests/test_engine_pysyntax.py:32｜通過｜資料模式：fake

### 以 sandbox／real 通過

- 無

### 未通過或核准例外（不計入通過）

- MCTS_S02_1｜通過｜預期：`StateSnapshot.to_text()` 完整包含目標、歷史、規則、約束與檢索資料（空集合顯示固定佔位文字），且不含 `Noul` 固定命題常數｜關鍵斷言：tests/test_engine_context.py:66 # AC-ASSERT: MCTS_S02_1 renders all five sections in fixed order with placeholders and zero Noul constants｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_engine_context.ContextAssemblerTests::test_MCTS_S02_1_renders_all_five_sections_deterministically｜tests/test_engine_context.py:41｜通過｜資料模式：fake
- MCTS_S02_2｜通過｜預期：不同輸入連續呼叫互不殘留、多執行緒同輸入輸出逐字相同，改寫凍結快照欄位拋出例外｜關鍵斷言：tests/test_engine_context.py:172 # AC-ASSERT: MCTS_S02_2 sequential calls, external list mutations, 8-worker concurrency, and frozen writes remain isolated and immutable｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_engine_context.ContextAssemblerTests::test_MCTS_S02_2_stateless_across_calls_threads_and_immutable｜tests/test_engine_context.py:142｜通過｜資料模式：fake
- MCTS_S02_3｜通過｜預期：拋出 `ContractViolation` 且不產出殘缺快照｜關鍵斷言：tests/test_engine_context.py:275 # AC-ASSERT: MCTS_S02_3 rejects missing/blank goals, bare string sequences, negative depth, and blank child inputs with ContractViolation｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_engine_context.ContextAssemblerTests::test_MCTS_S02_3_rejects_missing_or_blank_goal｜tests/test_engine_context.py:265｜通過｜資料模式：fake
- MCTS_S03_1｜通過｜預期：未造訪非剪枝子節點優先選取，同分恆取建立索引較小者（重跑 100 次一致），並排除 `pruned` 與 `terminal` 節點｜關鍵斷言：tests/test_engine_tree.py:83 # AC-ASSERT: MCTS_S03_1 UCB1 selects lowest creation_index unvisited non-pruned non-terminal child first｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_engine_tree.TreeManagerTests::test_MCTS_S03_1_ucb1_unvisited_first_and_deterministic_tiebreak｜tests/test_engine_tree.py:66｜通過｜資料模式：fake
- MCTS_S03_2｜通過｜預期：`1.0 -> 0.0`、`10.0 -> 1.0`、`5.5 -> 0.5`、`constraint_violated -> 0.0`、`goal_reached -> 1.0`，沿祖先鏈正確累加 `visits` 與 `value_sum`｜關鍵斷言：tests/test_engine_tree.py:284 # AC-ASSERT: MCTS_S03_2 normalize_score and terminal_value map bounds accurately and backpropagate updates ancestors｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_engine_tree.TreeManagerTests::test_MCTS_S03_2_normalizes_score_and_backpropagates_along_ancestors｜tests/test_engine_tree.py:278｜通過｜資料模式：fake
- MCTS_S03_3｜通過｜預期：子節點 A `(visits=10, value_sum=6.0)` 對子節點 B `(visits=5, value_sum=4.5)` 選出平均勝率 `0.90` 的 B 而非 A｜關鍵斷言：tests/test_engine_tree.py:426 # AC-ASSERT: MCTS_S03_3 extract_golden_trajectory selects higher win_rate B (0.90) over higher visits A (0.60)｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_engine_tree.TreeManagerTests::test_MCTS_S03_3_golden_trajectory_prefers_highest_win_rate_over_visits｜tests/test_engine_tree.py:411｜通過｜資料模式：fake
- MCTS_S03_4｜通過｜預期：`extract_golden_trajectory()` 不納入任何違規或已剪枝節點，僅回傳 `[root_id]`｜關鍵斷言：tests/test_engine_tree.py:471 # AC-ASSERT: MCTS_S03_4 extract_golden_trajectory returns (root_id,) and has_viable_trajectory is False｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_engine_tree.TreeManagerTests::test_MCTS_S03_4_golden_trajectory_excludes_violated_and_pruned_paths｜tests/test_engine_tree.py:449｜通過｜資料模式：fake
- MCTS_S03_5｜通過｜預期：穩定回傳自根節點至最佳已造訪合規節點之路徑，遇到未造訪兄弟節點不發生除零錯誤｜關鍵斷言：tests/test_engine_tree.py:621 # AC-ASSERT: MCTS_S03_5 returns best visited compliant path without ZeroDivisionError on unvisited siblings｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_engine_tree.TreeManagerTests::test_MCTS_S03_5_budget_exhausted_without_terminal_returns_best_visited_path｜tests/test_engine_tree.py:603｜通過｜資料模式：fake
- MCTS_S03_6｜通過｜預期：達最大迭代次數或全樹無可展開節點時準確判定收斂原因｜關鍵斷言：tests/test_engine_tree.py:636 # AC-ASSERT: MCTS_S03_6 detects max_iterations, search_exhausted, and goal_reached convergence｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_engine_tree.TreeManagerTests::test_MCTS_S03_6_detects_max_iterations_and_search_exhausted｜tests/test_engine_tree.py:626｜通過｜資料模式：fake
- MCTS_S03_7｜通過｜預期：匯出字典通過 `schema_check` 驗證且模組匯入表不含網路或外部推論套件｜關鍵斷言：tests/test_engine_tree.py:709 # AC-ASSERT: MCTS_S03_7 exported search tree validates against search-tree.schema.json and tree.py has zero AI/network imports｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_engine_tree.TreeManagerTests::test_MCTS_S03_7_exports_valid_search_tree_schema_with_zero_ai_imports｜tests/test_engine_tree.py:681｜通過｜資料模式：fake
- MCTS_S04_1｜通過｜預期：`M <= K` 與 `M > K` 均回傳正確 `ranked_top_k`，平手按原始候選索引排序，`selected_choice` 為首位｜關鍵斷言：tests/test_system1_adapter.py:115 # AC-ASSERT: MCTS_S04_1 Choice retains min(M, K) candidates sorted by descending probability and breaks ties by original index｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_system1_adapter.System1AdapterTests::test_MCTS_S04_1_choice_topk_and_index_tiebreak｜tests/test_system1_adapter.py:78｜通過｜資料模式：fake
- MCTS_S04_2｜通過｜預期：請求命題與 `system1-request.schema.json` `const` 逐字一致；當 `viability` 低於門檻且 `goal` 高於門檻時優先判定 `constraint_violated`｜關鍵斷言：tests/test_system1_adapter.py:182 # AC-ASSERT: MCTS_S04_2 Noul proposition constants match schema const verbatim and constraint_violated takes priority over goal_reached｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_system1_adapter.System1AdapterTests::test_MCTS_S04_2_noul_locked_propositions_and_viability_first_priority｜tests/test_system1_adapter.py:152｜通過｜資料模式：fake
- MCTS_S04_3｜通過｜預期：依 `early_stopping` 門檻正確輸出 `early_stop`、`outcome` 與 `applied_thresholds`｜關鍵斷言：tests/test_system1_adapter.py:292 # AC-ASSERT: MCTS_S04_3 Noul classifies compliant goal_reached and continue outcomes with exact applied_thresholds｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_system1_adapter.System1AdapterTests::test_MCTS_S04_3_noul_goal_reached_and_continue_outcomes｜tests/test_system1_adapter.py:269｜通過｜資料模式：fake
- MCTS_S04_4｜通過｜預期：`1.0` 與 `10.0` 均正常回傳 `ScoreResult` 並通過 `system1-response` 契約檢查｜關鍵斷言：tests/test_system1_adapter.py:360 # AC-ASSERT: MCTS_S04_4 Score accepts inclusive [1.0, 10.0] bounds and normalizes linearly to [0.0, 1.0]｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_system1_adapter.System1AdapterTests::test_MCTS_S04_4_score_accepts_inclusive_bounds_one_to_ten｜tests/test_system1_adapter.py:340｜通過｜資料模式：fake
- MCTS_S04_5｜通過｜預期：一律拋出 `ContractViolation` 拒絕回應，絕不夾限後放行｜關鍵斷言：tests/test_system1_adapter.py:413 # AC-ASSERT: MCTS_S04_5 Score rejects out-of-range, NaN/Inf, bool, and non-numeric values fail-closed with ContractViolation｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_system1_adapter.System1AdapterTests::test_MCTS_S04_5_score_out_of_range_or_non_finite_fails_closed｜tests/test_system1_adapter.py:390｜通過｜資料模式：fake
- MCTS_S04_6｜通過｜預期：執行期契約檢查拋出 `ContractViolation`｜關鍵斷言：tests/test_system1_adapter.py:428 # AC-ASSERT: MCTS_S04_6 malformed requests, malformed/mismatched responses, and schema helper violations raise ContractViolation｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_system1_adapter.System1AdapterTests::test_MCTS_S04_6_rejects_malformed_request_and_response_contracts｜tests/test_system1_adapter.py:419｜通過｜資料模式：fake
- MCTS_S05_1｜通過｜預期：Payload 符合 `{"state", "model", "questions"}` 並正確解析回應，`tearDown` 關閉伺服器零殘留執行緒｜關鍵斷言：tests/test_system1_transport.py:161 # AC-ASSERT: MCTS_S05_1 HttpSystemOneTransport completes Choice/Noul/Score roundtrip, preserves unrounded floats, and cleans up server threads｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_system1_transport.System1TransportTests::test_MCTS_S05_1_http_transport_roundtrip_against_loopback_server｜tests/test_system1_transport.py:119｜通過｜資料模式：fake
- MCTS_S05_2｜通過｜預期：`Noul` 雙命題拆為兩個獨立單題 HTTP 請求，伺服器端記錄每筆請求 `questions` 長度皆為 `1`｜關鍵斷言：tests/test_system1_transport.py:266 # AC-ASSERT: MCTS_S05_2 Noul splits into two single-question HTTP requests and rejects one_question_per_request=False｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_system1_transport.System1TransportTests::test_MCTS_S05_2_enforces_single_question_per_http_request｜tests/test_system1_transport.py:231｜通過｜資料模式：fake
- MCTS_S05_3｜通過｜預期：透過伺服器端 `threading.Barrier(2, timeout=2.0)` 與在途請求峰值 `>= 2` 證明兩題同時在途而非循序阻塞｜關鍵斷言：tests/test_system1_transport.py:315 # AC-ASSERT: MCTS_S05_3 Both isolated Noul requests reach the server barrier concurrently with peak_in_flight >= 2｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_system1_transport.System1TransportTests::test_MCTS_S05_3_dispatches_isolated_noul_requests_in_parallel｜tests/test_system1_transport.py:279｜通過｜資料模式：fake
- MCTS_S05_4｜通過｜預期：逾時、連線失敗與 500 狀態轉為 `System1Unavailable`，損毀載荷轉為對應例外且不洩漏未捕獲錯誤｜關鍵斷言：tests/test_system1_transport.py:340 # AC-ASSERT: MCTS_S05_4 Timeout, connection refused, and HTTP 500 map to System1Unavailable while malformed payloads and non-127.0.0.1 URLs raise ContractViolation｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_system1_transport.System1TransportTests::test_MCTS_S05_4_maps_timeout_connection_and_http_errors｜tests/test_system1_transport.py:321｜通過｜資料模式：fake
- MCTS_S05_5｜通過｜預期：多執行緒並行橋接呼叫成功完成，共用鴨子型別 client 實例之 `timeout` 屬性全程維持原值不變｜關鍵斷言：tests/test_system1_transport.py:498 # AC-ASSERT: MCTS_S05_5 KevClientBridge creates per-thread factory instances and calls shared client concurrently without mutating timeout｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_system1_transport.System1TransportTests::test_MCTS_S05_5_kev_client_bridge_thread_safe_without_mutating_timeout｜tests/test_system1_transport.py:457｜通過｜資料模式：fake
- MCTS_S06_1｜通過｜預期：`constraint_violated` 與 `goal_reached` 節點皆不觸發 `Score`，輸出順序與子節點索引嚴格一致｜關鍵斷言：tests/test_system1_parallel.py:327 # AC-ASSERT: MCTS_S06_1 constraint_violated and goal_reached skip Score while surviving nodes run Score and preserve Top-K index order｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_system1_parallel.ParallelEvaluatorTests::test_MCTS_S06_1_parallel_stages_skip_terminal_score_and_preserve_order｜tests/test_system1_parallel.py:269｜通過｜資料模式：fake
- MCTS_S06_2｜通過｜預期：當 `eval_deadline - clock() <= 0` 時不向 executor 提交任務，直接由 `HeuristicRules` 同步回傳並標記 `source="fallback"`｜關鍵斷言：tests/test_system1_parallel.py:665 # AC-ASSERT: MCTS_S06_2 exhausted eval_deadline submits zero tasks to executor and returns synchronous HeuristicRules fallback｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_system1_parallel.ParallelEvaluatorTests::test_MCTS_S06_2_skips_executor_submission_when_eval_deadline_exhausted｜tests/test_system1_parallel.py:585｜通過｜資料模式：fake
- MCTS_S06_3｜通過｜預期：扣除 `reserve_s` 提前截止並執行 `shutdown(wait=False, cancel_futures=True)`，單輪總耗時嚴格 `<= per_round_ms`｜關鍵斷言：tests/test_system1_parallel.py:1207 # AC-ASSERT: MCTS_S06_3 hung remote evaluation cuts off at eval_deadline with shutdown(wait=False, cancel_futures=True) within per_round_ms｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_system1_parallel.ParallelEvaluatorTests::test_MCTS_S06_3_real_monotonic_timeout_finishes_within_per_round_budget｜tests/test_system1_parallel.py:1157｜通過｜資料模式：fake
- MCTS_S06_4｜通過｜預期：取消或回滾觸發後釋放遲到 worker，新增 System 1 呼叫數為 `0` 且共享狀態零改寫｜關鍵斷言：tests/test_system1_parallel.py:2383 # AC-ASSERT: MCTS_S06_4 RoundGate atomically blocks late workers after cancel or rollback with zero new System 1 calls and zero state mutation｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_system1_parallel.ParallelEvaluatorTests::test_MCTS_S06_4_round_gate_blocks_late_workers_after_cancel_or_rollback｜tests/test_system1_parallel.py:2247｜通過｜資料模式：fake
- MCTS_S06_5｜通過｜預期：僅失敗子節點切換為 `HeuristicRules`（`source="fallback"`），同批其餘正常子節點保留 `source="system1"`｜關鍵斷言：tests/test_system1_fallback.py:303 # AC-ASSERT: MCTS_S06_5 single-node network errors or ContractViolation out-of-range scores degrade only the failing node to fallback while healthy siblings keep system1 results｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_system1_fallback.FallbackRulesTests::test_MCTS_S06_5_partial_node_failure_degrades_locally_without_aborting_batch｜tests/test_system1_fallback.py:226｜通過｜資料模式：fake
- MCTS_S06_6｜通過｜預期：依 `fallback.strategy` 決定性產出合規三原語備援結果｜關鍵斷言：tests/test_system1_fallback.py:607 # AC-ASSERT: MCTS_S06_6 HeuristicRules produces deterministic compliant fallback outputs and fallback.strategy switches cleanly to injected LocalEvaluatorProtocol｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_system1_fallback.FallbackRulesTests::test_MCTS_S06_6_deterministic_heuristics_and_injectable_local_evaluator｜tests/test_system1_fallback.py:514｜通過｜資料模式：fake
- MCTS_S06_7｜通過｜預期：批次評估返回後無任何未回收之背景工作執行緒｜關鍵斷言：tests/test_system1_parallel.py:2741 # AC-ASSERT: MCTS_S06_7 clean round completion invokes executor.shutdown(wait=True) and leaves zero stray worker threads｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_system1_parallel.ParallelEvaluatorTests::test_MCTS_S06_7_clean_completion_leaves_no_stray_worker_threads｜tests/test_system1_parallel.py:2684｜通過｜資料模式：fake
- MCTS_S07_1｜通過｜預期：回傳停用狀態與回滾原因，有效模式切為 `l2_only`｜關鍵斷言：tests/test_system1_rollback.py:133 # AC-ASSERT: MCTS_S07_1 RollbackSwitch disables L1 and sets effective_mode to l2_only on '0' and trimmed ' 0 '｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_system1_rollback.RollbackSwitchTests::test_MCTS_S07_1_rollback_switch_disables_l1_on_zero_and_trimmed_zero｜tests/test_system1_rollback.py:112｜通過｜資料模式：fake
- MCTS_S07_2｜通過｜預期：非法字串視同回滾停用 L1 並附明確告警原因，絕不誤放行流量｜關鍵斷言：tests/test_system1_rollback.py:219 # AC-ASSERT: MCTS_S07_2 RollbackSwitch fails closed to l2_only with explicit reason on invalid env values｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_system1_rollback.RollbackSwitchTests::test_MCTS_S07_2_rollback_switch_fails_closed_on_invalid_env_values｜tests/test_system1_rollback.py:168｜通過｜資料模式：fake
- MCTS_S07_3｜通過｜預期：回滾後對 System 1 之呼叫為 `0` 且不覆寫回滾前歷史呼叫統計｜關鍵斷言：tests/test_system1_rollback.py:286 # AC-ASSERT: MCTS_S07_3 System1CallCounter enforces system1_calls_after_rollback == 0 while preserving pre-rollback counts｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_system1_rollback.RollbackSwitchTests::test_MCTS_S07_3_call_counter_enforces_zero_calls_after_rollback｜tests/test_system1_rollback.py:239｜通過｜資料模式：fake
- MCTS_S07_4｜通過｜預期：恆輸出 `shadow_only=True`、`enables_l1_traffic=False`、`decision_applied=False`、`finding_c_permitted=False`，不自動改寫為 `active`｜關鍵斷言：tests/test_system1_shadow.py:69 # AC-ASSERT: MCTS_S07_4 ShadowGate locks all four safety flags in shadow mode and never auto-switches to active｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_system1_shadow.ShadowGateTests::test_MCTS_S07_4_shadow_mode_locks_all_four_safety_flags｜tests/test_system1_shadow.py:44｜通過｜資料模式：fake
- MCTS_S07_5｜通過｜預期：`ece_max=0.03` 時 `ece=0.04` 判定不通過；直接傳入超限 `0.10` 時夾限至 `0.05`；`ece=0.05` 於預設門檻通過校準項｜關鍵斷言：tests/test_system1_shadow.py:120 # AC-ASSERT: MCTS_S07_5 ShadowGate computes exact binned ECE, enforces stricter ece_max=0.03, and clamps 0.10 to 0.05｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_system1_shadow.ShadowGateTests::test_MCTS_S07_5_ece_computation_respects_stricter_config_and_clamps_ceiling｜tests/test_system1_shadow.py:106｜通過｜資料模式：fake
- MCTS_S07_6｜通過｜預期：當 `ece <= ece_max` 但 `human_approved=False` 時一律回傳 `False` 拒絕晉升｜關鍵斷言：tests/test_system1_shadow.py:207 # AC-ASSERT: MCTS_S07_6 can_promote enforces both ece <= ece_max and human_approved=True｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_system1_shadow.ShadowGateTests::test_MCTS_S07_6_promotion_requires_both_calibrated_ece_and_human_approval｜tests/test_system1_shadow.py:183｜通過｜資料模式：fake
- MCTS_S08_1｜通過｜預期：純空白經 `strip()` 視同 `""` 回傳 `None`（即使 `.private/` 存在亦強制公開），有效外部目錄與預設 `.private` 正確解析｜關鍵斷言：tests/test_trajectory_overlay.py:85 # AC-ASSERT: MCTS_S08_1 empty and whitespace KEV_HARNESS_PRIVATE_DIR force public mode even when .private exists while valid relative and external dirs resolve｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_trajectory_overlay.TrajectoryOverlayTests::test_MCTS_S08_1_resolves_tri_state_private_dir_and_whitespace_public_mode｜tests/test_trajectory_overlay.py:49｜通過｜資料模式：fake
- MCTS_S08_2｜通過｜預期：一律 `fail-closed` 拋出 `UnsafePrivatePath`｜關鍵斷言：tests/test_trajectory_overlay.py:149 # AC-ASSERT: MCTS_S08_2 pointing private root to repo_root, public subdirs, or symlinks fails closed with UnsafePrivatePath｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_trajectory_overlay.TrajectoryOverlayTests::test_MCTS_S08_2_rejects_repo_root_and_public_subdirs_or_symlinks｜tests/test_trajectory_overlay.py:116｜通過｜資料模式：fake
- MCTS_S08_3｜通過｜預期：拒絕空字串、`~`、絕對路徑、`..` 穿越、前導點、路徑分隔字元及逃出私密根目錄之 symlink｜關鍵斷言：tests/test_trajectory_overlay.py:208 # AC-ASSERT: MCTS_S08_3 unsafe tree_ids, relative paths with traversal/tilde/absolute prefixes, and escaping symlinks raise UnsafePrivatePath｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_trajectory_overlay.TrajectoryOverlayTests::test_MCTS_S08_3_rejects_traversal_tilde_absolute_and_escaping_symlinks｜tests/test_trajectory_overlay.py:173｜通過｜資料模式：fake
- MCTS_S08_4｜通過｜預期：落盤 JSON 通過 `trajectory.schema.json` 驗證（`storage_mode="private"`、`synthetic=False`），公開路徑零新增檔案｜關鍵斷言：tests/test_trajectory_store.py:207 # AC-ASSERT: MCTS_S08_4 saved trajectory inside .private passes trajectory.schema.json with paired parent_node_ids and zero public leakage｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_trajectory_store.TrajectoryStoreTests::test_MCTS_S08_4_writes_schema_valid_chosen_rejected_trajectory_to_private_dir｜tests/test_trajectory_store.py:173｜通過｜資料模式：fake
- MCTS_S08_5｜通過｜預期：無論有無 `Rejected` 分支皆優先拋出 `ForcedPublicMode` 或 `PrivateDirUnavailable`，公開目錄與 `public_sample` 零新檔｜關鍵斷言：tests/test_trajectory_store.py:470 # AC-ASSERT: MCTS_S08_5 forced public mode and unavailable private dirs fail closed ahead of branch checks with zero files created｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_trajectory_store.TrajectoryStoreTests::test_MCTS_S08_5_fails_closed_when_public_or_unavailable_with_zero_files_written｜tests/test_trajectory_store.py:431｜通過｜資料模式：fake
- MCTS_S08_6｜通過｜預期：回傳 `TrajectoryWriteOutcome(saved=False, reason="no_rejected_branches", path=None)` 且無殘留半成品檔案｜關鍵斷言：tests/test_trajectory_store.py:583 # AC-ASSERT: MCTS_S08_6 unpruned tree with available private dir returns saved=False and reason='no_rejected_branches' without writing files｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_trajectory_store.TrajectoryStoreTests::test_MCTS_S08_6_returns_no_rejected_branches_outcome_when_unpruned｜tests/test_trajectory_store.py:549｜通過｜資料模式：fake
- MCTS_S08_7｜通過｜預期：目錄被替換為外部 symlink 時拒絕寫入外部目標且外部目錄零新增檔案｜關鍵斷言：tests/test_trajectory_store.py:688 # AC-ASSERT: MCTS_S08_7 replacing private directory or target file with an external symlink mid-write raises UnsafePrivatePath with zero external files written｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_trajectory_store.TrajectoryStoreTests::test_MCTS_S08_7_prevents_symlink_swap_race_during_atomic_write｜tests/test_trajectory_store.py:647｜通過｜資料模式：fake
- MCTS_S09_1｜通過｜預期：`FinalExecutor` 實際收到最高平均勝率路徑而非高造訪低勝率路徑，且 `EngineResult` 欄位完整｜關鍵斷言：tests/test_engine_decision.py:407 # AC-ASSERT: MCTS_S09_1 DecisionEngine orchestrates 8-round loop and passes highest win-rate Golden Trajectory B (5, 4.5) over higher-visit A (10, 6.0) to FinalExecutor｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_engine_decision.DecisionEngineTests::test_MCTS_S09_1_orchestrates_loop_and_passes_highest_win_rate_path_to_executor｜tests/test_engine_decision.py:298｜通過｜資料模式：fake
- MCTS_S09_2｜通過｜預期：迭代前偵測 `run_deadline - clock() <= 0` 即停止迭代並將已探索最佳合規路徑交給 `FinalExecutor`｜關鍵斷言：tests/test_engine_decision.py:614 # AC-ASSERT: MCTS_S09_2 DecisionEngine stops with latency_budget_exhausted when run_deadline is reached and passes best visited path to FinalExecutor｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_engine_decision.DecisionEngineTests::test_MCTS_S09_2_converges_with_latency_budget_exhausted_when_run_deadline_reached｜tests/test_engine_decision.py:500｜通過｜資料模式：fake
- MCTS_S09_3｜通過｜預期：`EngineResult` 為 `stop_reason="no_viable_trajectory"`、`viable=False`、`final_output=None`，`FinalExecutor` 呼叫次數為 `0`｜關鍵斷言：tests/test_engine_decision.py:682 # AC-ASSERT: MCTS_S09_3 all constraint_violated candidates converge with stop_reason='no_viable_trajectory', viable=False, final_output=None, and zero FinalExecutor or Score calls｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_engine_decision.DecisionEngineTests::test_MCTS_S09_3_all_violated_candidates_yield_no_viable_trajectory_without_executor｜tests/test_engine_decision.py:634｜通過｜資料模式：fake
- MCTS_S09_4｜通過｜預期：影子評估不影響剪枝、早停與反向傳播決策（與 `l2_only` 搜尋樹結果一致）｜關鍵斷言：tests/test_engine_decision.py:825 # AC-ASSERT: MCTS_S09_4 shadow mode locks all four safety flags, produces search_tree_snapshot identical to l2_only despite adversarial System 1 outputs, and exposes trajectory_outcome｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_engine_decision.DecisionEngineTests::test_MCTS_S09_4_shadow_mode_isolates_search_decisions_and_exposes_trajectory_outcome｜tests/test_engine_decision.py:691｜通過｜資料模式：fake
- MCTS_S09_5｜通過｜預期：切換後下一輪立即停用 System 1 改由 `HeuristicRules` 完成剩餘搜尋，回滾後呼叫數為 `0`｜關鍵斷言：tests/test_engine_decision.py:1888 # AC-ASSERT: MCTS_S09_5 switching KEVH_L1_ENABLED=0 mid-search latches l2_only within <=5s with system1_calls_after_rollback == 0 and zero post-flip client calls｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_engine_decision.DecisionEngineTests::test_MCTS_S09_5_mid_search_rollback_takes_effect_before_next_round_with_zero_calls｜tests/test_engine_decision.py:1812｜通過｜資料模式：fake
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
- MCTS_S12_1｜通過｜預期：隔離環境下兩支假直譯器依序執行探索與架構檢查，帶 `--require-clean-git` 時準確轉傳該旗標｜關鍵斷言：tests/test_p2_regression.py:162 # AC-ASSERT: MCTS_S12_1 script runs both PY_OLD and PY_NEW in sequence with PYTHONDONTWRITEBYTECODE=1, PYTHONPATH=src, and prints sys.version_info｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_p2_regression.DualPythonScriptTests::test_MCTS_S12_1_runs_both_interpreters_and_forwards_clean_git_flag｜tests/test_p2_regression.py:139｜通過｜資料模式：fake
- MCTS_S12_2｜通過｜預期：直譯器版本 `< 3.9` 或啟用 `--require-distinct-minors` 但兩者 `major.minor` 相同時立即非零退出｜關鍵斷言：tests/test_p2_regression.py:289 # AC-ASSERT: MCTS_S12_2 rejects PY_OLD below Python 3.9 with exit code 1 before running tests or arch checks｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_p2_regression.DualPythonScriptTests::test_MCTS_S12_2_rejects_below_py39_and_identical_minors_when_required｜tests/test_p2_regression.py:273｜通過｜資料模式：fake
- MCTS_S12_3｜通過｜預期：當偵測到巢狀遞迴防護環境變數已設置時立即非零拒絕執行，防止無限遞迴｜關鍵斷言：tests/test_p2_regression.py:369 # AC-ASSERT: MCTS_S12_3 immediately blocks nested invocation with exit code 2 and zero interpreter calls when MCTS_DUAL_PYTHON_ACTIVE is set｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_p2_regression.DualPythonScriptTests::test_MCTS_S12_3_blocks_nested_recursive_invocation｜tests/test_p2_regression.py:349｜通過｜資料模式：fake
- MCTS_S12_4｜通過｜預期：`.tests.md` 全部案例 ID、`tests/test_*.py` 之 `AC-ASSERT` 與 5 份 `.feature` 之 9 個 `@core:*` 標籤雙向一致，結束碼 `0` 且 `0 findings`｜關鍵斷言：tests/test_bdd_trace.py:91 # AC-ASSERT: MCTS_S12_4 verify_bdd_trace returns empty findings and CLI --root . exits 0 with PASS and 0 findings｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_bdd_trace.BddTraceCheckerTests::test_MCTS_S12_4_verify_bdd_trace_passes_on_complete_repository｜tests/test_bdd_trace.py:82｜通過｜資料模式：fake
- MCTS_S12_5｜通過｜預期：於暫存複本刪除一筆 `AC-ASSERT` 或插入孤兒／重複案例時回傳非零結束碼並輸出具體 finding｜關鍵斷言：tests/test_bdd_trace.py:257 # AC-ASSERT: MCTS_S12_5 detects missing AC-ASSERT, duplicate case IDs in manifest or across methods, unregistered AC-ASSERT, and removed manifest rows｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_bdd_trace.BddTraceCheckerTests::test_MCTS_S12_5_detects_missing_ac_assert_and_duplicate_or_unregistered_ids｜tests/test_bdd_trace.py:168｜通過｜資料模式：fake
- MCTS_S12_6｜通過｜預期：於暫存複本移除或篡改任一 `@core:*` 對應標記註解時回傳非零結束碼並指出缺漏標籤｜關鍵斷言：tests/test_bdd_trace.py:934 # AC-ASSERT: MCTS_S12_6 detects drifted/missing/duplicated BDD-CORE-TAG comments, feature count != 5, and unique core tag count != 9｜紅燈證據：核准例外，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_bdd_trace.BddTraceCheckerTests::test_MCTS_S12_6_detects_missing_or_drifted_core_feature_tag_mappings｜tests/test_bdd_trace.py:817｜通過｜資料模式：fake

本報告只保證規格、測試清單、本次結果與紅燈證據之間的對照；測試是否真的驗證了預期行為，需由審查核對交付證據。
