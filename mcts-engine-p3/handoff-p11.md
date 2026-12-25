# 交接紀錄：mcts-engine-p3-p11

- **一句話結論**：待 R1 審查（分支 `feat/mcts-engine-p3-p11` 已完成 M11 統一 CLI 組合根 `src/mcts_engine/__main__.py`、`README.md` 更新與 S17／S18 端到端測試，雙版本 Python 3.9.6／3.15.2 與全倉 260 項測試全數通過；最新受審 SHA：`efcfaeafdeef0879cfc7ac34a7cba31191d9cd76`，紅燈 SHA：`412f2f055be3df23f7c430251212bb0981d97a20`）
- **關鍵事實（最多 5 行）**：
  1. 本階段僅新增／修改白名單 5 檔：`src/mcts_engine/__main__.py`、`README.md`、`tests/test_p3_cli.py`、`tests/test_p3_e2e.py`、`docs/acceptance/mcts-engine-p3.tests.md`，且 `git diff 412f2f055be3df23f7c430251212bb0981d97a20..HEAD -- tests/` 完全為空。
  2. `src/mcts_engine/__main__.py` 作為唯一組合根，以 `argparse` 提供 `run`、`export`、`calibrate` 三子命令、固定退出碼（正常 `0`、用法錯誤 `2`、契約／`fail-closed`／執行錯誤 `1`）及涵蓋 `argparse` 與執行期的憑證遮罩（`[REDACTED]`）。
  3. `run` 嚴守前置順序：有 `--node-id` 時最優先執行 `KevhRedlineGuard` 攔截非 L1（零下放呼叫），落盤前先以 `overlay.require_private_dir` 與相對路徑邊界檢查把關再呼叫 System 1／System 2；`README.md` 補齊隨包 Schema／wheel、CLI 三子命令、環境變數名稱與 `id_only` 用途限制，無禁詞或明文金鑰。
  4. 雙版本 Python（3.9.6 與 3.15.2）通過 `test_p3_*.py`（12 tests OK）、`test_in_memory_*`（2 tests OK）、`verify_bdd_trace.py`（0 findings）與 `verify_arch.py --all --require-clean-git`（PASS），全倉 `unittest discover` 260 tests OK（`1070.707s`，詳見 `../mcts-dual-system-records/mcts-engine-p3/verify-p11-r1.log`）。
  5. `ac_trace.py --run`（帶 `red-p3.md` 至 `red-p11.md`）結論通過且全規格 28 筆案例皆為通過（零 `缺少測試`，見 `../mcts-dual-system-records/mcts-engine-p3/acceptance-run-p11.md`），已推送 `origin/feat/mcts-engine-p3-p11` 且工作樹乾淨。

- **目前狀態**：待 R1 審查（分支：`feat/mcts-engine-p3-p11`，最新受審 SHA：`efcfaeafdeef0879cfc7ac34a7cba31191d9cd76`，紅燈 SHA：`412f2f055be3df23f7c430251212bb0981d97a20`）
- **基準起點**：`mcts-engine-p3-base-v11`（`81890c9f98871117dbf3defcba903c5580ea9bc2`）
- **相關連結**：規劃書 `mcts-engine-p3-plan-v1` ｜ 票單 `mcts-engine-p3-plan-v1` ｜ 紅燈證據 `../mcts-dual-system-records/mcts-engine-p3/red-p11.md` ｜ R1 驗證 log `../mcts-dual-system-records/mcts-engine-p3/verify-p11-r1.log` ｜ 階段完整驗收報告 `../mcts-dual-system-records/mcts-engine-p3/acceptance-run-p11.md`

## 1. 已做的決定
- **唯一組合根與前置 `fail-closed` 順序（`src/mcts_engine/__main__.py`）**：
  - 保留 Core Kernel 與 L1–L4 各轉接模組零反向依賴，僅於 `__main__.py` 組裝 `FakeFastEvaluator`／`HttpSystemOneTransport`、`HttpChatGateway`／`HttpPolicyGenerator`／`HttpFinalExecutor`、`TrajectoryStore`、`DecisionEngine`、`KevhRedlineGuard`、`distill.export_distill_datasets` 與 `calibration.run_batch_calibration`。
  - 所有 `argparse` 訊息、成功 JSON 與錯誤摘要寫往 `stdout`／`stderr` 前均掃描 `os.environ` 與傳入 `env` 中 `MCTS_SYSTEM2_API_KEY`／`--api-key-env` 之原值與 `strip()` 值並替換為 `[REDACTED]`。
- **文件與公開邊界治理（`README.md`）**：
  - 保留 Phase 1 既有章節與連結，於文末以無編號標題補齊 `mcts_engine.schemas` 隨包資源、離線 wheel 建置、CLI 三子命令與退出碼契約、環境變數名稱（不含賦值字面量）及 `id_only` 純識別碼紀錄限制，通過 `verify_arch.py --all --require-clean-git`。

## 2. 已驗證／未驗證
- **已驗證（受測 SHA：`efcfaeafdeef0879cfc7ac34a7cba31191d9cd76`，基準 SHA：`81890c9f98871117dbf3defcba903c5580ea9bc2`，完整輸出見 `../mcts-dual-system-records/mcts-engine-p3/verify-p11-r1.log`）**：
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /usr/bin/python3 -m unittest discover -s tests -p "test_p3_*.py" -v`（3.9.6）→ 通過（12 tests OK）
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /opt/homebrew/bin/python3 -m unittest discover -s tests -p "test_p3_*.py" -v`（3.15.2）→ 通過（12 tests OK）
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /usr/bin/python3` 與 `/opt/homebrew/bin/python3` 執行 `test_in_memory_cli_parser_and_error_redaction` 及 `test_in_memory_e2e_module_wiring_without_disk_or_network` → 雙版皆通過（2 tests OK）
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /opt/homebrew/bin/python3 -m unittest discover -s tests -v`（3.15.2 全倉）→ 通過（260 tests OK，`1070.707s`）
  - `PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3` 與 `/opt/homebrew/bin/python3` 執行 `scripts/verify_bdd_trace.py --root .` → 雙版皆通過（`PASS: verify_bdd_trace (0 findings)`）
  - `PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3` 與 `/opt/homebrew/bin/python3` 執行 `scripts/verify_arch.py --all --require-clean-git` → 雙版皆通過（`PASS`）
  - `ac_trace.py --red MCTSP3_S17_1 MCTSP3_S18_1 --phase mcts-engine-p3-p11 ... --report ../mcts-dual-system-records/mcts-engine-p3/red-p11.md` → 通過（exit `0`，紅燈 SHA `412f2f055be3df23f7c430251212bb0981d97a20`，2 案皆為 `failure｜AssertionError`）
  - `ac_trace.py --run ... --red-evidence red-p3.md..red-p11.md --report ../mcts-dual-system-records/mcts-engine-p3/acceptance-run-p11.md` → 通過（exit `0`，`結論：通過`，全 28 案通過，HEAD `efcfaeafdeef0879cfc7ac34a7cba31191d9cd76`）
- **未驗證**：
  - 無（Phase 3 全 28 筆 BDD 案例已於本階段實作並通過自動化驗收；M12 整合階段將依核准流程執行 `v2` 撤銷延後例外與完整整合驗證）。

## 3. 下一步
1. 整合者於紀錄分支處理 `red-p11.md`、`verify-p11-r1.log`、`acceptance-run-p11.md`、`handoff-p11.md` 後，依基準 `81890c9f98871117dbf3defcba903c5580ea9bc2` 與受審 SHA `efcfaeafdeef0879cfc7ac34a7cba31191d9cd76` 送審 R1。
2. 審查通過後依 4.5／4.6 squash 合併回 `feat/mcts-engine-p3` 並推進 M12 最終撤銷例外與整合收尾。

## 4. 環境設定（嚴禁寫入密碼或 Token）
- 需準備 Python 3.9（`/usr/bin/python3`）與 Python 3.15（`/opt/homebrew/bin/python3`），執行時需設定 `PYTHONDONTWRITEBYTECODE=1` 與 `PYTHONPATH=src`；CLI 與 E2E 整合測試於 `.scratch/` 建立隔離環境並啟動本地 `127.0.0.1` 測試伺服器，而 `test_in_memory_cli_parser_and_error_redaction` 與 `test_in_memory_e2e_module_wiring_without_disk_or_network` 可於無寫檔與無網路之唯讀沙盒直接執行。
