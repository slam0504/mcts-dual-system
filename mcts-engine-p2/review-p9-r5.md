本輪未發現需修正問題；前輪 Shadow 首筆逾限派發缺陷已由實測確認修復。本次依 git-branch-workflow 草案第 4.4 節審查完整指定差異，非確認輪 3C。

基準 SHA：cb32ca39d1c875eabeef38ffaee77aed20dbeb34
受審 SHA：67998b40db8ea30ed021369f94e92b5d90abe012

**審查結果與問題清單**

問題清單：無。

- 修改範圍符合 M9：`git diff --name-status <基準> <受審>` exit 0，僅新增規劃允許的五個檔案；依據為 `docs/plans/mcts-engine-p2.md:415`。
- 首筆與後續 Shadow 派發均重新檢查原始截止時間；耗盡時關閉該輪並拒絕呼叫。位置：`src/mcts_engine/engine.py:223`、`:275`。
- Shadow 本地備援也檢查截止時間，且僅包裝旁路評估器；搜尋使用的 L2 評估器維持獨立。位置：`src/mcts_engine/engine.py:334`、`:845`、`:870`。新增案例確認逾限後沒有遠端或本地備援呼叫，並標記 `timed_out=True`；見 `tests/test_engine_decision.py:1650`、`:1803`。
- 交接紀錄的修正說明與程式相符；完整測試及遠端推送主張則未全部獨立核驗。來源：`/Users/eason/playground/mcts-dual-system-records/mcts-engine-p2/handoff-p9.md:7`、`:33`、`:44`。

**驗證結果**

所有 Python 檢查均移除 `AC_RUN_DIR`，設定 `PYTHONDONTWRITEBYTECODE=1` 與 `PYTHONPATH`。

| 執行項目 | Python 3.9.6 | Python 3.15.2 |
|---|---|---|
| S09_1、S09_2、S09_3、S09_5、S10_1～S10_7 | 11 tests，OK，exit 0 | 11 tests，OK，exit 0 |
| S09_4 第 849～1810 行，原始 AST 於記憶體內部分執行 | PASS，exit 0 | PASS，exit 0 |
| `unittest discover -s tests -p test_engine_pysyntax.py -v` | 1 test，OK，exit 0 | 1 test，OK，exit 0 |
| `scripts/verify_arch.py --all --require-clean-git` | PASS，exit 0 | PASS，exit 0 |

S09_4 的部分執行涵蓋本輪新增案例，**不代表完整 S09_4 已重跑**。

另以 Python 3.15.2 將 R4 引擎載入記憶體，執行相同回歸片段，確認新增斷言確實能抓到原缺陷：

```text
R4 rejected by R5 regression at tests/test_engine_decision.py:1650
[('choice', 101.01)] != []
Historical-defect sensitivity check: PASS
exit 0
```

此處斷言失敗來自歷史 R4 實作；本輪實作通過相同檢查。

其他實測核對：

- R4→R5 三個測試檔 AST 斷言比對：原有斷言分別為 160、86、25 項，移除或變更均為 **0**；exit 0。
- M9 測試方法與登記清單 **16／16 相符**；Feature 核心標籤與測試標記 **9／9 相符**；exit 0。
- 基準、紅燈提交及 R1～R4 提交皆為受審版本祖先；`git merge-base --is-ancestor` 全部 exit 0。
- `verify-trailers.sh --red-commit 85f272c… --phase mcts-engine-p2-p9`：`OK: red commit Phase trailer verified`，exit 0。
- `git diff --check <基準> <受審>`：exit 0。
- 審查前後 `git --no-optional-locks status --porcelain=v1` 均無狀態項目，HEAD 與指定受審版本相符；exit 0。未修改檔案或執行 Git 寫入。

**未驗證項目與原因**

- 未執行完整 `test_engine_decision.py`、`test_bdd_scenarios.py`、`test_engine_e2e_http.py` 及全專案 `unittest discover`：其中案例會建立目錄、寫入軌跡，違反嚴格唯讀限制。位置：`tests/test_engine_decision.py:718`、`tests/test_bdd_scenarios.py:692`、`:788`、`tests/test_engine_e2e_http.py:243`。
- 未執行 S11_2 本機 HTTP 串接；本輪未驗證伺服器繫結及實收請求。啟動位置：`tests/test_engine_e2e_http.py:341`。
- 未執行 `ac_trace.py --red／--run`：會產生報告與執行產物。交接所述雙版本完整 205 tests 結果未全部獨立重跑。
- 未核驗遠端即時頂端，未執行合併後整合驗證或使用者驗收。

**試跑觀察**

Git 與系統 Python 嘗試建立 `/tmp/xcrun_db-*` 快取時遭沙盒拒絕，但上述檢查仍取得所列結果與結束碼。首次 here-document 因 shell 暫存寫入遭拒，改用 `python -c` 完成；未放寬唯讀權限，亦未列為產品缺陷。

審查結論：通過