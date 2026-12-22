本輪有 1 項截止時間規格未達，需修正。新增回歸案例通過，但仍可重現預檢後超時卻派發 Choice 的情況。本次為第 4 輪完整審查，非確認輪 3C。

基準 SHA：cb32ca39d1c875eabeef38ffaee77aed20dbeb34
受審 SHA：686b08f5e8697570ed9a44848bb4e6d5f9472e61

**問題清單**

- [阻塞] **Shadow 首筆呼叫的預檢權杖會略過派發時的截止時間檢查。** `src/mcts_engine/engine.py:1138` 檢查剩餘時間後，於 `engine.py:1147` 核發權杖；首筆遠端呼叫在 `engine.py:256` 消耗權杖並直接放行，未重新讀取原始時鐘。若預檢與派發之間已超時，仍會啟動 Choice。worker 的派發前 hook 位於 `src/mcts_engine/parallel.py:317`，延後 Shadow 評估則使用另一個時鐘（`engine.py:1156`），因此該層無法攔截原始時鐘超時。

  實測使用既有 `_make_config`、`_ActionRoutedClient` 與完整 `DecisionEngine.run()`：注入時鐘起點為 `100.0`、預算 `1.0s`、一輪兩候選；在 `pre_acquire_hook("choice", …)` 將時鐘推進至 `101.01`，底層 client 記錄實際派發時間。Python 3.9.6、3.15.2 結果相同：

  ```text
  active deadline=101.0 dispatches=[] late=0
  shadow deadline=101.0 dispatches=[('choice', 101.01)] late=1
  AssertionError: late Choice dispatch after precheck
  exit 1
  ```

  此結果違反 `docs/plans/mcts-engine-p2.md:169`「預算耗盡就不再提交任何遠端工作」，屬第一層硬阻塞。需讓首筆呼叫也遵守派發當下的原始截止時間，補上此回歸案例，並同步修正 `/Users/eason/playground/mcts-dual-system-records/mcts-engine-p2/handoff-p9.md:19` 的保證敘述。

**驗證結果**

所有 Python 檢查均設定 `PYTHONDONTWRITEBYTECODE=1`、`PYTHONPATH`，並移除 `AC_RUN_DIR`，避免寫入追溯紀錄。

| 執行項目 | Python 3.9.6 | Python 3.15.2 |
|---|---|---|
| S09_1、S09_2、S09_3、S09_5、S10_1～S10_7 | 11 tests，OK，exit 0 | 11 tests，OK，exit 0 |
| S09_4 第 849～1580 行，原始程式於記憶體內獨立執行 | OK，exit 0 | OK，exit 0 |
| `unittest discover -s tests -p test_engine_pysyntax.py -v` | 1 test，OK，exit 0 | 1 test，OK，exit 0 |
| `scripts/verify_arch.py --all --require-clean-git` | PASS，exit 0 | PASS，exit 0 |
| 上述預檢後超時對抗案例 | 斷言失敗，exit 1 | 斷言失敗，exit 1 |

S09_4 的部分執行涵蓋 R4 新增的 Choice、Noul 跨階段截止案例（`tests/test_engine_decision.py:1402`）；**不代表完整 S09_4 已重跑**。

其他核對結果：

- `git diff --name-status <基準> <受審>`：exit 0，僅新增 M9 允許的五個檔案，符合 `docs/plans/mcts-engine-p2.md:415`。
- `git diff --check <基準> <受審>`：exit 0。
- R3→R4 AST 比對：三個測試檔原有斷言分別為 146、86、25 項，移除或變更皆為 **0**；exit 0。
- 測試方法與登記清單核對：**16／16 相符**；Feature 核心標籤與測試標記 **9／9 相符**；exit 0。
- 基準、紅燈提交、R1、R2、R3→HEAD 的 `git merge-base --is-ancestor`：全部 exit 0。
- `verify-trailers.sh --red-commit 85f272c… --phase mcts-engine-p2-p9`：`OK: red commit Phase trailer verified`，exit 0。
- 審查前後 `git --no-optional-locks status --porcelain=v1` 輸出均為空；HEAD 與指定受審版本相符。未修改檔案、未執行 Git 寫入。

**未驗證項目與原因**

- 未執行完整 `test_engine_decision.py`、`test_bdd_scenarios.py`、`test_engine_e2e_http.py` 及全專案 `unittest discover`：部分案例會建立目錄與寫入軌跡，違反嚴格唯讀限制。位置：`tests/test_engine_decision.py:718`、`tests/test_bdd_scenarios.py:692`、`:788`、`tests/test_engine_e2e_http.py:243`。
- 未執行 S11_2 的 HTTP 串接：需啟動本機伺服器（`tests/test_engine_e2e_http.py:341`），本輪未驗證網路繫結及伺服器實收請求。
- 未執行 `ac_trace.py --red／--run`：會產生報告與執行產物；交接紀錄所述完整測試結果未全部獨立重跑。
- 未核驗遠端即時頂端；未執行合併、推送、整合後驗證或使用者驗收。

**試跑觀察**

Git 與系統 Python 嘗試建立 `/tmp/xcrun_db-*` 快取時遭沙盒拒絕；相關檢查仍取得上述輸出與結束碼。未為此放寬唯讀權限，亦未將快取錯誤列為產品缺陷。

審查結論：需修正