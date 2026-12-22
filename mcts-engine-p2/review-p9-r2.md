本輪未發現必須修正的問題；第 1 輪影子評估耗用正式搜尋預算的案例已重驗通過。完整測試及 HTTP 串接的本輪驗證限制如下。

基準 SHA：cb32ca39d1c875eabeef38ffaee77aed20dbeb34
受審 SHA：d683783ea1e49f8078a6320e89bfb9a840c9a816

**審查結論與問題清單**

- 第 1 輪問題可結案：正式搜尋改用扣除影子耗時的時鐘，影子評估使用獨立截止時間，結束後停止背景執行緒讀取底層時鐘。依據：`src/mcts_engine/engine.py:552`、`:559`、`:748`、`:780`，以及下述雙版本回歸實測。
- 修改範圍符合 M9：`git diff --name-status <基準> <受審>` exit 0，只有規劃允許的五個新增檔案；允許範圍見 `docs/plans/mcts-engine-p2.md:415`。
- [建議] 保留影子評估失敗的診斷資訊。目前 `except Exception` 會隔離錯誤，但該次不留下觀測結果，較難區分服務故障與未執行觀測。可考慮加入不影響搜尋決策的錯誤紀錄。依據：`src/mcts_engine/engine.py:773`、`:774`、`:887`。此項未違反現有完成條件，不影響本輪結論。

**驗證結果**

所有 Python 檢查均設定 `PYTHONDONTWRITEBYTECODE=1`、`PYTHONPATH`，並移除 `AC_RUN_DIR`，避免寫入測試紀錄。

| 實測項目 | Python 3.9.6 | Python 3.15.2 |
|---|---|---|
| S09_1、S09_2、S09_3、S09_5、S10_1～S10_7 | 11 tests，OK，exit 0 | 11 tests，OK，exit 0 |
| S09_4 新增回歸段落，於記憶體內獨立執行 | OK，exit 0 | OK，exit 0 |
| `unittest discover -s tests -p test_engine_pysyntax.py -v` | 1 test，OK，exit 0 | 1 test，OK，exit 0 |
| `scripts/verify_arch.py --all --require-clean-git` | PASS，exit 0 | PASS，exit 0 |

S09_4 獨立執行保留原始新增段落的斷言，略過前半段寫檔流程，涵蓋：

- 兩種假時鐘：影子呼叫推進 1.01 秒、搜尋預算 1 秒，仍完成 3 輪。
- 影子服務拋出 `RuntimeError`：搜尋快照與 `l2_only` 相同。
- 真實時鐘：每輪候選生成約 12ms、影子服務阻塞 500ms，兩模式皆完成 15 輪，快照、路徑及最終輸出相同。

原始段落位置：`tests/test_engine_decision.py:849` 起。這項結果不代表完整 S09_4 已重跑。

其他核對：

- `git diff --check <基準> <受審>`：exit 0。
- 三次祖先核對：基準→紅燈提交、紅燈提交→HEAD、R1→HEAD，均 exit 0。
- `verify-trailers.sh --red-commit 85f272c… --phase mcts-engine-p2-p9`：exit 0，輸出 `OK: red commit Phase trailer verified`。
- AST／文字解析：測試方法與登記清單 **16／16 相符**；Feature 核心標籤與測試標記 **9／9 相符**，exit 0。
- R2 測試差異只有新增 236 行，未刪除原有測試內容；`git diff --numstat <R1> HEAD` exit 0。
- 審查前後 `git status --porcelain=v1` 均為空；未修改檔案，未執行 Git 寫入。

**未驗證項目與原因**

- 未執行完整三套 M9 測試及全專案 `unittest discover`：S09_4、S10_8、S10_9、S11_1 會建立目錄或寫入軌跡，違反嚴格唯讀限制。位置：`tests/test_engine_decision.py:718`、`tests/test_bdd_scenarios.py:692`、`:788`、`tests/test_engine_e2e_http.py:243`。
- 未重跑 S11_2：需要啟動本機 HTTP 伺服器，本輪未驗證網路繫結及完整串接行為；啟動位置為 `tests/test_engine_e2e_http.py:341`。
- 未執行 `ac_trace.py --red／--run`：會產生報告與執行產物。
- 已讀回既存 JUnit：三份各 205 testcase、0 failure/error；另保留一份 1 failure，以及紅燈階段 16 errors。此為既存證據，不能代替本輪完整回歸或證明其全部綁定受審版本。
- 未核驗遠端目前頂端，亦未執行合併、推送或使用者驗收。交接紀錄的雙版本完整測試主張見 `../mcts-dual-system-records/mcts-engine-p2/handoff-p9.md:28`，本輪僅獨立確認上述可唯讀執行部分。

**試跑觀察**

Git 與系統 Python 嘗試建立 `/tmp/xcrun_db-*` 快取時遭沙盒拒絕；相關查詢及已完成檢查仍回傳 exit 0。未升權，也未繞過唯讀限制。

審查結論：通過