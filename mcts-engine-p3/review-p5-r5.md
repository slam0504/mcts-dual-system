本輪未確認需修正的問題；前輪 trailer 截斷問題已由讀碼及獨立探針確認修正。完整 TCP 測試仍有本輪環境限制，詳列如下。

基準 SHA：17154ef9544a512ac610d65d0a88ea8b55912fa8
受審 SHA：d6e0bdd83345af3d17ae4de596940c1138e597ab

依草案第 4.4 節審查完整指定差異、M5 完成條件與交接紀錄，本輪不是確認輪 3C。程式路徑相對於目標工作目錄；紀錄路徑相對於 `/Users/eason/playground/mcts-dual-system-records/mcts-engine-p3`。

**問題清單與完成條件**

問題清單：無；無其他建議項目。

- **修改範圍符合白名單。** 指定版本間 `git diff --name-status` 僅列出 M5 允許的六檔，對照 `docs/plans/mcts-engine-p3.md:223`；`git diff --check` → exit 0。
- **前輪截斷問題已修正。** `src/mcts_engine/system2_gateway.py:835` 直接讀取 trailer，`:844` 拒絕提前 EOF，僅在 `:846` 收到完整空白終止行後成功。回歸測試包含三種截斷及完整對照，見 `tests/test_system2_retry.py:705`、`:742`；本輪雙版本測試及獨立探針皆通過。
- **背景 worker 上限與釋放路徑符合交接內容。** `src/mcts_engine/system2_gateway.py:584` 建立 32 槽位，`:1122` 非阻塞取得，`:1143`、`:1154` 分別處理正常結束與啟動失敗的釋放。測試確認第 33 次請求遭拒且執行緒完成回收，見 `tests/test_system2_retry.py:994`、`:1005`、`:1027`；本輪雙版本通過。
- **測試未遭刪除或削弱。** `git merge-base --is-ancestor` 核對 R2 紅燈版本 → exit 0；紅燈至受審版本的 `git diff --numstat -- tests` 僅輸出 `808 0 tests/test_system2_retry.py`，與 `handoff-p5.md:5` 相符。紅燈紀錄六案均因行為斷言失敗，見 `red-p5.md:28–33`。
- **S05–S07 六案已登記並有交付驗證紀錄。** 測試清單見 `docs/acceptance/mcts-engine-p3.tests.md:11–16`。保存 log 記載雙版本各八項通過及全倉 233 項通過，見 `verify-p5-r5.log:59`、`:74`、`:313`；驗收報告綁定本次版本、測試 exit 0，並列出六案通過，見 `acceptance-run-p5.md:11–12`、`:33–38`。這些屬交付證據，與本輪獨立實測分開判讀。

**本輪驗證結果**

Python 均以 `-B`、`PYTHONDONTWRITEBYTECODE=1` 執行；測試另移除 `AC_RUN_DIR`，避免寫入驗收紀錄。

- `/usr/bin/python3`（3.9.6）、`/opt/homebrew/bin/python3`（3.15.2）各執行以下兩項測試：均 **exit 0**，分別 `Ran 2 tests in 0.335s`、`0.345s`，結果 `OK`：
  - `tests.test_system2_retry.System2RetryTests.test_slow_drip_socketpair_and_response_size_cap_enforce_deadline`
  - `tests.test_system2_retry.System2RetryTests.test_truncated_http_body_and_slow_dns_enforce_contract_in_sandbox`
- 獨立記憶體探針使用真正的 socket pair、`HTTPResponse` 與正式 gateway，未替換解析器。雙版本均 **exit 0，8/8 framing probes passed**：正常、完整 trailer、多 chunk 回應成功；三種 trailer 截斷、非法十六進位及錯誤 payload CRLF 均遭拒。
- 雙版本 `scripts/verify_bdd_trace.py --root .`：均 **exit 0**，`PASS: verify_bdd_trace (0 findings)`。
- 雙版本 `scripts/verify_arch.py --all --require-clean-git --root .`：均 **exit 0**，`PASS`。
- 審查前後 `git --no-optional-locks status --porcelain --untracked-files=all`：**exit 0，無變更輸出**；本機 HEAD 與受審版本相符。

**未驗證項目與原因**

- Python 3.15 完整 `unittest discover -s tests -p 'test_system2_*.py' -v` 已嘗試：**exit 1，兩項通過、六項 ERROR**。六項均在 `LocalChatServer` 建立 loopback socket 時遭 `PermissionError: Operation not permitted`，尚未進入相應行為驗證；列為環境阻擋，未將它們報為通過。
- 全倉 `unittest discover -s tests -v` 未重跑：含建立測試檔案及封裝產物，不符合嚴格唯讀限制。
- `ac_trace.py --run … --report …` 未重跑：會寫入驗收產物與報告；本輪僅查閱保存結果。
- 真實遠端 HTTPS、TCP 與 TLS 交握未實測；慢速 DNS 使用外部相依注入，見 `tests/test_system2_retry.py:872`、`:889`。
- S08–S18 屬後續階段，延後依據見 `acceptance-approval-v1.md:23–38`。遠端推送狀態未查詢。

**試跑觀察**

- 初次 heredoc 探針因 shell 嘗試建立暫存檔遭拒，exit 1；改用不建立檔案的 `python -c` 後，雙版本探針均通過。
- Apple 啟動器曾回報無法建立 `xcrun` 快取；相關 Python 檢查仍完成並取得明確結束碼。全程未修改檔案，未執行 git 寫入。

自動核准機制拒絕了「在沙盒外重跑不寫檔的 System 2 測試」申請，未提供進一步理由，因此六項 TCP 測試保留為本輪未完成的獨立驗證。

審查結論：通過