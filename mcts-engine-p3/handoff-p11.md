# 交接紀錄：mcts-engine-p3-p11

- **一句話結論**：待 R2 審查（分支 `feat/mcts-engine-p3-p11` 已完成 R1 `[阻塞]` 跳脫憑證繞過遮罩修正與審計兩項 `[建議]` 斷言強化，雙版本 Python 3.9.6／3.15.2 與全倉 260 項測試全數通過；最新受審 SHA：`d245995e0f6e528769212e99cf12fdb9e9f0193d`，紅燈 SHA：`412f2f055be3df23f7c430251212bb0981d97a20`）
- **關鍵事實（最多 5 行）**：
  1. 本輪（R2）於 R1 頂端 `efcfaeafdeef0879cfc7ac34a7cba31191d9cd76` 之上新增兩筆一般修正 commit（`42d3474`、`d245995`），僅修改白名單內 `src/mcts_engine/__main__.py`、`tests/test_p3_cli.py` 與 `tests/test_p3_e2e.py`，完整保留紅燈祖先 `412f2f055be3df23f7c430251212bb0981d97a20` 與 R1 歷史，未刪除或削弱任何既有測試斷言。
  2. `src/mcts_engine/__main__.py` 新增 `_expand_secret_variants`（依長度由長到短展開原值、`repr`、單／雙／雙重引號跳脫、`ascii`、`json.dumps` ASCII／非 ASCII、`unicode_escape` 與 URL 編碼變體）與 `_redact_payload`（於 `json.dumps` 前遞迴遮罩 `dict` 鍵值、`list`、`tuple` 中所有字串，序列化後再跑 `_redact_text` 雙重保險），實測 `review-p11-r1.md` 反例與含反斜線／引號／非 ASCII 合成憑證皆不再洩漏並確實呈現 `[REDACTED]`。
  3. `tests/test_p3_cli.py` 新增含反斜線與引號（及記憶體測試中的 Unicode 複合憑證）之用法錯誤（exit `2`）、上游候選欄位回顯錯誤（exit `1`，含 `ContractViolation`、`[REDACTED]` 與 `request_count == 1`）及成功 JSON 輸出（exit `0`）回歸測試，並強化 `timeout_proc`（`ContractViolation`、`request_count == 1`）與 `err_proc`（HTTP 500 僅含 `ContractViolation`／`status 500`、`request_count == 1`，因 `HttpChatGateway` 不讀取 500 body 故改以上游候選未知欄位測試涵蓋執行期 `[REDACTED]`）。
  4. `tests/test_p3_e2e.py` 保留 `http_sys1_eval = FakeFastEvaluator(model="kev-4b")` 並斷言 `len(http_sys1_eval.calls) > 0`（驗證 `--system1 http` 實際經 HTTP 呼叫本地 System 1 伺服器），同時讀回 `cal_file` 驗證其 JSON 內容與 `cal_report` 完全一致。
  5. 雙版本 Python（3.9.6 與 3.15.2）通過 `test_p3_*.py`（12 tests OK）、`test_in_memory_*`（2 tests OK）、`verify_bdd_trace.py`（0 findings）、`verify_arch.py --all --require-clean-git`（PASS）與全倉 260 tests OK（`1073.712s`，見 `../mcts-dual-system-records/mcts-engine-p3/verify-p11-r2.log`）；`ac_trace.py --run` 結論通過（見 `../mcts-dual-system-records/mcts-engine-p3/acceptance-run-p11.md`），已推送 `origin/feat/mcts-engine-p3-p11` 且工作樹乾淨。

- **目前狀態**：待 R2 審查（分支：`feat/mcts-engine-p3-p11`，最新受審 SHA：`d245995e0f6e528769212e99cf12fdb9e9f0193d`，紅燈 SHA：`412f2f055be3df23f7c430251212bb0981d97a20`）
- **基準起點**：`mcts-engine-p3-base-v11`（`81890c9f98871117dbf3defcba903c5580ea9bc2`）
- **相關連結**：規劃書 `mcts-engine-p3-plan-v1` ｜ 票單 `mcts-engine-p3-plan-v1` ｜ R1 審查報告 `../mcts-dual-system-records/mcts-engine-p3/review-p11-r1.md` ｜ 紅燈證據 `../mcts-dual-system-records/mcts-engine-p3/red-p11.md` ｜ R2 驗證 log `../mcts-dual-system-records/mcts-engine-p3/verify-p11-r2.log` ｜ 階段完整驗收報告 `../mcts-dual-system-records/mcts-engine-p3/acceptance-run-p11.md`

## 1. 已做的決定
- **跳脫憑證雙層遮罩與長度優先替換（`src/mcts_engine/__main__.py`）**：
  - 由 `_expand_secret_variants` 展開所有非空原值及 `strip()` 值的跳脫表示法（`repr`、`ascii`、單／雙引號跳脫、`json.dumps` ASCII／非 ASCII、`unicode_escape`、URL 編碼），依字串長度降冪排列後替換，避免較短原值先替換而遺留跳脫反斜線。
  - `_redact_payload` 在 `json.dumps` 之前遞迴走訪 `dict` 鍵值、`list` 與 `tuple` 遮罩所有字串，確保含雙引號、反斜線或 Unicode 的憑證不會破壞輸出 JSON 結構或以跳脫形式殘留於 `stdout`。
- **HTTP 500 與執行期 `[REDACTED]` 回歸測試區分（`tests/test_p3_cli.py`）**：
  - 既有 `err_proc`（HTTP 500）依 `system2_gateway.py` 契約僅拋出 `System 2 HTTP request failed with status 500` 而不讀入 500 回應主體，因此補強 `ContractViolation`、`status 500` 與 `request_count == 1` 斷言；另新增上游 200 惡意未知欄位回顯跳脫憑證案例 `esc_echo_proc`，驗證 `PolicyGenerator` 錯誤訊息中的 `repr` 跳脫憑證於 CLI `stderr` 被遮罩為 `[REDACTED]` 且 `request_count == 1`。

## 2. 已驗證／未驗證
- **已驗證（受測 SHA：`d245995e0f6e528769212e99cf12fdb9e9f0193d`，基準 SHA：`81890c9f98871117dbf3defcba903c5580ea9bc2`，完整輸出見 `../mcts-dual-system-records/mcts-engine-p3/verify-p11-r2.log`）**：
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /usr/bin/python3 -m unittest discover -s tests -p "test_p3_*.py" -v`（3.9.6）→ 通過（12 tests OK）
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /opt/homebrew/bin/python3 -m unittest discover -s tests -p "test_p3_*.py" -v`（3.15.2）→ 通過（12 tests OK）
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src:tests /usr/bin/python3` 與 `/opt/homebrew/bin/python3` 執行 `test_in_memory_cli_parser_and_error_redaction` 及 `test_in_memory_e2e_module_wiring_without_disk_or_network` → 雙版皆通過（2 tests OK）
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /opt/homebrew/bin/python3 -m unittest discover -s tests -v`（3.15.2 全倉）→ 通過（260 tests OK，`1073.712s`）
  - `PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3` 與 `/opt/homebrew/bin/python3` 執行 `scripts/verify_bdd_trace.py --root .` → 雙版皆通過（`PASS: verify_bdd_trace (0 findings)`）
  - `PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3` 與 `/opt/homebrew/bin/python3` 執行 `scripts/verify_arch.py --all --require-clean-git` → 雙版皆通過（`PASS`）
  - `review-p11-r1.md` 反例實測（雙版本 Python）→ `cli_exit=2`、`escaped_secret_visible=False`、`redaction_marker_present=True`
  - `ac_trace.py --run ... --red-evidence red-p3.md..red-p11.md --report ../mcts-dual-system-records/mcts-engine-p3/acceptance-run-p11.md` → 通過（exit `0`，`結論：通過`，必驗 4 案通過、核准例外 24 案結果皆為通過，HEAD `d245995e0f6e528769212e99cf12fdb9e9f0193d`）
- **未驗證**：
  - 無（M11 全部子任務與 R1 阻塞／審計建議皆已實作並通過自動化驗收；M12 整合階段將依核准流程執行 `v2` 撤銷延後例外與完整雙版本全套回歸）。

## 3. 下一步
1. 整合者依基準 `81890c9f98871117dbf3defcba903c5580ea9bc2` 與最新受審 SHA `d245995e0f6e528769212e99cf12fdb9e9f0193d` 送審 R2（`review-p11-r2.md`）。
2. R2 審查通過後依 4.5／4.6 squash 合併回 `feat/mcts-engine-p3` 並推進 M12 最終撤銷例外與整合收尾。

## 4. 環境設定（嚴禁寫入密碼或 Token）
- 需準備 Python 3.9（`/usr/bin/python3`）與 Python 3.15（`/opt/homebrew/bin/python3`），執行時需設定 `PYTHONDONTWRITEBYTECODE=1` 與 `PYTHONPATH=src`；CLI 與 E2E 整合測試於 `.scratch/` 建立隔離環境並啟動本地 `127.0.0.1` 測試伺服器，而 `test_in_memory_cli_parser_and_error_redaction` 與 `test_in_memory_e2e_module_wiring_without_disk_or_network` 可於無寫檔與無網路之唯讀沙盒直接執行。
