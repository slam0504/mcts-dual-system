# 交接紀錄：mcts-engine-p3-p10

- **一句話結論**：待 R1 審查（分支 `feat/mcts-engine-p3-p10` 已完成 M10 Shadow 批次 ECE 校準與私密晉升建議報告 `calibration.py` 與 S16 測試，雙版本 Python 3.9.6／3.15.2 與全倉 256 項測試全數通過；最新受審 SHA：`d6d764c398d8515fe338085a2f21e233259e5ade`，紅燈 SHA：`ee2553b3199572f59aa74ff783c1a3a1ce58cff2`）
- **關鍵事實（最多 5 行）**：
  1. 本階段僅新增／修改白名單 3 檔：`src/mcts_engine/calibration.py`、`tests/test_p3_calibration.py`、`docs/acceptance/mcts-engine-p3.tests.md`；紅燈至綠燈間 `tests/test_p3_calibration.py` 僅修正第 250–252 行算術期望值筆誤（`0.8` 改為 `0.9`，因 `(|0-0.9|+|1-0.1|)/2 = 0.9`），未削弱任何斷言。
  2. `calibration.py` 僅依賴 Python 3.9+ 標準函式庫與 `errors`、`config`、`shadow`、`overlay`；以 `os.lstat` + `O_NOFOLLOW` 與嚴格 JSON 解析（禁重複 key、`NaN`/`Infinity`、>32 位整數轉 `Decimal`）載入 JSON 陣列／`{"observations": [...]}`／JSONL 與三格式外部真值表（mapping / array / JSONL）。
  3. `evaluate_calibration` 以精確 `Decimal` 驗證 `predicted_probability ∈ [0, 1]` 與 `ece_max ∈ [0, 0.05]`（嚴禁靜默截斷），要求嚴格 `int` `{0, 1}` 真值標籤且絕不由預測值推導，依 `sample_id` 字典序排序後呼叫 `shadow.compute_ece` 與 `ShadowGate.can_promote`，並鎖定四項 Shadow 安全旗標與 `human_approved=True` 晉升門檻。
  4. `run_batch_calibration`／`write_calibration_report` 先以 `overlay.require_private_dir` 與路徑檢核把關，於記憶體完成計算後才經 `overlay.atomic_write_private_bytes` 寫入私密目錄（異常時零落盤、公開模式或缺私密目錄 `fail-closed`），重跑輸出位元組完全一致。
  5. 雙版本（3.9.6 與 3.15.2）通過 `tests.test_p3_calibration`（3 tests OK）、`test_in_memory_calibration_without_disk_or_network`、`verify_bdd_trace.py`（0 findings）與 `verify_arch.py --all --require-clean-git`（PASS）；全倉 `unittest discover` 256 tests OK（`1047.852s`，見 `../mcts-dual-system-records/mcts-engine-p3/verify-p10-r1.log`）與 `ac_trace.py --run` 通過（見 `../mcts-dual-system-records/mcts-engine-p3/acceptance-run-p10.md`），已推送 `origin/feat/mcts-engine-p3-p10` 且工作樹乾淨。

- **目前狀態**：待 R1 審查（分支：`feat/mcts-engine-p3-p10`，最新受審 SHA：`d6d764c398d8515fe338085a2f21e233259e5ade`，紅燈 SHA：`ee2553b3199572f59aa74ff783c1a3a1ce58cff2`）
- **基準起點**：`mcts-engine-p3-base-v10`（`177d0322f0f30ca08db5ae7346a28ceb82b1f530`）
- **相關連結**：規劃書 `mcts-engine-p3-plan-v1` ｜ 票單 `mcts-engine-p3-plan-v1` ｜ 紅燈證據 `../mcts-dual-system-records/mcts-engine-p3/red-p10.md` ｜ R1 驗證 log `../mcts-dual-system-records/mcts-engine-p3/verify-p10-r1.log` ｜ 階段完整驗收報告 `../mcts-dual-system-records/mcts-engine-p3/acceptance-run-p10.md`

## 1. 已做的決定
- **Clean Architecture 與精確 Decimal 驗證（`src/mcts_engine/calibration.py`）**：
  - 嚴守僅匯入標準函式庫與 `errors`、`config`、`shadow`、`overlay`，提供 `CalibrationSample`、`CalibrationReport`、`CalibrationWriteOutcome` 與 `evaluate_calibration`／`run_batch_calibration`／`write_calibration_report` 供 M11 `__main__.py` `calibrate` 子命令直接組合呼叫。
  - 所有機率與 `ece_max` 均先透過 `Decimal` 精確檢核有限性與閉區間邊界，避免 `Decimal("1.00000000000000004")`、`Decimal("-1e-400")` 或 `10**500` 在 `float` 轉換時繞過或觸發未攔截例外，並拒絕 `ShadowGate` 對 `ece_max > 0.05` 的靜默截斷，改為直接拋出 `ContractViolation`。
- **失敗零落盤與原子寫入順序**：
  - `run_batch_calibration` 依序執行：(1) `overlay.require_private_dir` 與目標路徑檢核；(2) `evaluate_calibration` 記憶體檢核與計算；(3) `overlay.atomic_write_private_bytes` 原子落盤，確保任何契約違規不在私密目錄建立任何檔案或子目錄。

## 2. 已驗證／未驗證
- **已驗證（受測 SHA：`d6d764c398d8515fe338085a2f21e233259e5ade`，基準 SHA：`177d0322f0f30ca08db5ae7346a28ceb82b1f530`，完整輸出見 `../mcts-dual-system-records/mcts-engine-p3/verify-p10-r1.log`）**：
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /usr/bin/python3 -m unittest tests.test_p3_calibration -v`（3.9.6）→ 通過（3 tests OK）
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /opt/homebrew/bin/python3 -m unittest tests.test_p3_calibration -v`（3.15.2）→ 通過（3 tests OK）
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /usr/bin/python3` 與 `/opt/homebrew/bin/python3` 執行 `test_in_memory_calibration_without_disk_or_network` → 雙版皆通過（1 test OK）
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /opt/homebrew/bin/python3 -m unittest discover -s tests -v`（3.15.2 全倉）→ 通過（256 tests OK，`1047.852s`）
  - `PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3` 與 `/opt/homebrew/bin/python3` 執行 `scripts/verify_bdd_trace.py --root .` → 雙版皆通過（`PASS: verify_bdd_trace (0 findings)`）
  - `PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3` 與 `/opt/homebrew/bin/python3` 執行 `scripts/verify_arch.py --all --require-clean-git` → 雙版皆通過（`PASS`）
  - `ac_trace.py --red MCTSP3_S16_1 MCTSP3_S16_2 --phase mcts-engine-p3-p10 ... --report ../mcts-dual-system-records/mcts-engine-p3/red-p10.md` → 通過（exit `0`，紅燈 SHA `ee2553b3199572f59aa74ff783c1a3a1ce58cff2`，2 案皆為 `failure｜AssertionError`）
  - `ac_trace.py --run ... --red-evidence red-p3.md..red-p10.md --report ../mcts-dual-system-records/mcts-engine-p3/acceptance-run-p10.md` → 通過（exit `0`，`結論：通過`，HEAD `d6d764c398d8515fe338085a2f21e233259e5ade`）
- **未驗證**：
  - `S17`–`S18` 後續里程碑案例 → 原因：已列入 `acceptance-approval-v1.md` 核准延後項目，屬 M11 範圍。

## 3. 下一步
1. 整合者於紀錄分支處理 `red-p10.md`、`verify-p10-r1.log`、`acceptance-run-p10.md`、`handoff-p10.md` 後，依基準 `177d0322f0f30ca08db5ae7346a28ceb82b1f530` 與受審 SHA `d6d764c398d8515fe338085a2f21e233259e5ade` 送審 R1。
2. 審查通過後依 4.5／4.6 squash 合併回 `feat/mcts-engine-p3` 並推進 M11。

## 4. 環境設定（嚴禁寫入密碼或 Token）
- 需準備 Python 3.9（`/usr/bin/python3`）與 Python 3.15（`/opt/homebrew/bin/python3`），執行時需設定 `PYTHONDONTWRITEBYTECODE=1` 與 `PYTHONPATH=src`；磁碟隔離測試使用 `.scratch/` 暫存目錄，而 `test_in_memory_calibration_without_disk_or_network` 可於無寫檔與無網路之唯讀沙盒直接執行。
