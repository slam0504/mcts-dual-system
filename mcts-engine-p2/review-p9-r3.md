本輪發現 1 項規格未達，需修正；既有回歸測試通過，但未涵蓋此截止時間反例。

基準 SHA：cb32ca39d1c875eabeef38ffaee77aed20dbeb34
受審 SHA：18b2b5c389782a2c8d0ee0738dd1b26f30e0c094

本次依草案第 4.4 節進行完整第 3 輪審查，非確認輪 3C。

**問題清單**

- [阻塞] **注入時鐘的 Shadow 分支仍會在原始截止時間後派發遠端工作。** 延後執行的影子評估只在每輪開始檢查注入時鐘，接著改用 `time.monotonic`，且未將原始 `run_deadline` 傳入評估器。因此，Choice 執行期間若注入時鐘已超過截止時間，後續 Noul、Score 仍會啟動。位置：`src/mcts_engine/engine.py:960`、`src/mcts_engine/engine.py:976`、`src/mcts_engine/engine.py:980`；未提供截止時間時會另建期限，見 `src/mcts_engine/parallel.py:1049`。這違反 C7「預算耗盡後不再提交任何遠端工作」，見 `docs/plans/mcts-engine-p2.md:160`、`docs/plans/mcts-engine-p2.md:169`，屬第一層規格未達。

  已用既有 `_make_config`、`_ActionRoutedClient` 建立記憶體內對抗案例：時鐘從 `100.0` 開始、預算 `1.0s`、一輪兩個候選，首次 Choice 呼叫將時鐘推進 `1.01s`。同一案例比較 active 與 shadow，實測輸出：

  ```text
  active original_deadline=101.0
  dispatches=[('choice', 100.0)] late=0

  shadow original_deadline=101.0
  dispatches=[('choice', 100.0),
              ('noul', 101.01), ('noul', 101.01),
              ('score', 101.01), ('score', 101.01)] late=4

  AssertionError: new remote dispatch after original run_deadline
  ```

  Python 3.15.2 執行此對抗檢查，exit **1**。需讓延後執行的 Shadow 評估各階段持續遵守原始時鐘與截止時間，並補上「截止後不得新增遠端呼叫」斷言。交接紀錄第 19 行的截止時間主張亦須同步修正。

其餘已確認事項：

- 修改範圍符合 M9：`git diff --name-status <基準> <受審>` exit 0，僅新增允許的五個檔案；範圍依據為 `docs/plans/mcts-engine-p2.md:415`。
- R3 未移除或改變 R2 的既有斷言：AST 比對結果 `R2_assertions_removed_or_changed=0`，exit 0。
- 搜尋迴圈已直接檢查未偏移的原始截止時間，見 `src/mcts_engine/engine.py:769`；這項修正與上述 Shadow 派發問題分別判定。

**驗證結果**

所有 Python 檢查均設定 `PYTHONDONTWRITEBYTECODE=1`、`PYTHONPATH`，並移除 `AC_RUN_DIR`，避免寫入紀錄。

| 執行項目 | Python 3.9.6 | Python 3.15.2 |
|---|---|---|
| S09_1、S09_2、S09_3、S09_5、S10_1～S10_7 | 11 tests，OK，exit 0 | 11 tests，OK，exit 0 |
| S09_4 第 849～1400 行於記憶體內獨立執行 | OK，exit 0 | OK，exit 0 |
| `unittest discover -s tests -p test_engine_pysyntax.py -v` | 1 test，OK，exit 0 | 1 test，OK，exit 0 |
| `scripts/verify_arch.py --all --require-clean-git` | PASS，exit 0 | PASS，exit 0 |

S09_4 獨立執行保留該段原始斷言，涵蓋假時鐘、異常診斷、慢速影子服務，以及新增的展開起點與搜尋結果隔離案例；**不代表完整 S09_4 已重跑**。

其他核對：

- `git diff --check <基準> <受審>`：exit 0。
- 基準→紅燈提交，以及紅燈、R1、R2 提交→HEAD 的祖先核對：全部 exit 0。
- `verify-trailers.sh --red-commit 85f272c… --phase mcts-engine-p2-p9`：輸出 `OK: red commit Phase trailer verified`，exit 0。
- AST／文字核對：測試方法與登記清單 **16／16 相符**，核心 Feature 標籤與測試標記 **9／9 相符**，exit 0。
- 審查前後 `git --no-optional-locks status --porcelain=v1` 輸出皆為空；未修改檔案、未執行 Git 寫入。

**未驗證項目與原因**

- 未執行完整三套 M9 測試及全專案 `unittest discover`：其中案例會建立目錄、寫入軌跡，違反本次嚴格唯讀限制。位置：`tests/test_engine_decision.py:718`、`tests/test_bdd_scenarios.py:692`、`tests/test_bdd_scenarios.py:788`、`tests/test_engine_e2e_http.py:243`。
- 未執行 S11_2：需啟動本機 HTTP 伺服器，本輪未驗證網路繫結及完整 HTTP 串接；啟動位置為 `tests/test_engine_e2e_http.py:341`。
- 未執行 `ac_trace.py --red／--run`：會產生報告及執行產物。
- 交接紀錄第 29～40 行的完整測試主張未全部獨立重跑；本輪確認範圍以上表為限。
- 未核驗遠端即時頂端，未執行合併、推送或使用者驗收。

**試跑觀察**

Git 與系統 Python 嘗試建立 `/tmp/xcrun_db-*` 快取時遭沙盒拒絕，已完成的檢查仍取得上述結果。首次 here-document 因 shell 暫存寫入遭拒，改用 `python -c` 完成；首次測試選取的類別名稱錯誤亦已修正重跑。這些屬審查工具執行問題，未列為產品缺陷。

審查結論：需修正