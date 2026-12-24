# 交接紀錄：mcts-engine-p3-p8

- **一句話結論**：待 R3 審查（分支 `feat/mcts-engine-p3-p8` 已依 `review-p8-r2.md` 與 `audit-m8-r2.md` 徹底封閉大整數與小數混合差值、超大浮點相減、53-bit 混合精度及 `> 4300` 位數超大整數之無溢位 `Decimal` 轉換與無損 RFC 8259 JSONL 序列化；雙版本 Python 3.9.6／3.15.2 全數通過；最新受審 SHA：`8fe25ff07b7100fd8efca2bcd8f20603aae30fcf`，紅燈 SHA：`f16234d476e59066a18db5c1b1fca9a51b2a2560`）
- **關鍵事實（最多 5 行）**：
  1. 本輪（R3）僅修改 2 檔：`src/mcts_engine/distill.py` 與純增量追加 `tests/test_distill_dpo.py`（自紅燈 `f16234d476e59066a18db5c1b1fca9a51b2a2560` 起 `tests/` 僅純新增 `744+13` 行、刪除 `0` 行，零刪減既有斷言，基準至 `HEAD` 嚴守 M8 白名單 6 檔）。
  2. `distill.py` 以 `as_tuple()` 實作不依賴 28 位 context 精度的 `_is_exact_integral_decimal`、尾零消除與 `_decimal_to_record_number`：凡超出 IEEE-754 `float` 上限或損失 53-bit 精度之非整數差值（如 `10**400 - 0.5`、`9007199254740992.5`）直接保留精確 `Decimal`，不再拋 `float` 溢位錯誤。
  3. `serialize_jsonl_records` 改用決定性遞迴 RFC 8259 JSON 編碼器 `_encode_canonical_json`（`int` 經 `str(Decimal(int(v)))`、有限 `Decimal` 經正則檢驗直接輸出合法 JSON number token），並在 `parse_strict_json` 注入 `parse_int=lambda s: int(Decimal(s))`，讀寫 `10**5000` 等 `> 4300` 位整數皆不觸發 `int_max_str_digits`。
  4. R3 實測全過：`review-p8-r2.md` 混合數值反例（`10**400` vs `0.5`）雙版 exit `0`、免寫檔單測（3.9.6／3.15.2 各 5 OK）、`test_distill_*.py`（3.9.6／3.15.2 各 12 OK）、`verify_bdd_trace.py`（雙版 0 findings）、`verify_arch.py --all --require-clean-git`（雙版 PASS）、Python 3.15.2 全倉 248 tests OK（`999.072s`），詳見 `../mcts-dual-system-records/mcts-engine-p3/verify-p8-r3.log`。
  5. 完整 `ac_trace.py --run`（累計 `red-p3.md`..`red-p8.md`）更新 `../mcts-dual-system-records/mcts-engine-p3/acceptance-run-p8.md`（exit `0`、`結論：通過`、`HEAD 8fe25ff07b7100fd8efca2bcd8f20603aae30fcf`）；已推送 `origin/feat/mcts-engine-p3-p8` 且 `.scratch` 已清除、工作樹乾淨。

- **目前狀態**：待 R3 審查（分支：`feat/mcts-engine-p3-p8`，最新受審 SHA：`8fe25ff07b7100fd8efca2bcd8f20603aae30fcf`，R2 受審 SHA：`ab667579a1db58f5a0c2ffd36fa14ee8b47898a6`，R1 受審 SHA：`bcff52e98cf4dc98939479b1556094ab1787f8b4`，紅燈 SHA：`f16234d476e59066a18db5c1b1fca9a51b2a2560`）
- **基準起點**：`mcts-engine-p3-base-v8`（`f849dd3d773baa6c5d4874f6dca11d8ead9d437d`）
- **相關連結**：規劃書 `mcts-engine-p3-plan-v1` ｜ 票單 `mcts-engine-p3-plan-v1` ｜ R1 審查紀錄 `../mcts-dual-system-records/mcts-engine-p3/review-p8-r1.md` ｜ R2 審查紀錄 `../mcts-dual-system-records/mcts-engine-p3/review-p8-r2.md` ｜ 紅燈證據 `../mcts-dual-system-records/mcts-engine-p3/red-p8.md` ｜ R3 驗證 log `../mcts-dual-system-records/mcts-engine-p3/verify-p8-r3.log` ｜ 階段完整驗收報告 `../mcts-dual-system-records/mcts-engine-p3/acceptance-run-p8.md`

## 1. 已做的決定
- **純記憶體與私密 I/O 雙層分離（`src/mcts_engine/distill.py`）**：
  - `build_distill_datasets` 執行所有輸入解析、Schema 驗證（`trajectory.schema.json` 與選填 `search-tree.schema.json`）、顯式 `task_by_tree_id` 核對、DPO 同父節點與精確 `Decimal` 嚴格大於過濾、`sha256(normalized_task_id)` 切分、雙交集零洩漏確認與 JSONL bytes 序列化，便於單元測試與 M11 CLI 重用。
  - `export_distill_datasets` 第一步呼叫 `overlay.require_private_dir`，檢查輸出相對路徑與目標檔尚未存在且不落入公開 repo 追蹤樹後，待 `build_distill_datasets` 在記憶體 100% 通過驗證才呼叫 `overlay.atomic_write_private_bytes`，確保任何違規時私密目錄零殘缺檔案落盤。
- **R3 無溢位、無損精度 `Decimal` 轉換與決定性 RFC 8259 JSONL 序列化（`src/mcts_engine/distill.py`）**：
  - 以 `Decimal.as_tuple()` 實作 `_is_exact_integral_decimal` 與 `_strip_trailing_fraction_zeros`，完全不依賴預設 28 位 context（避免 `to_integral_value()` 或 `normalize()` 對 `10**400 + 2` 等大數四捨五入失真）。
  - 新增 `_decimal_to_record_number(dec, prefer_int=...)` 統一處理 `_normalize_branch`、`min_margin_out` 與 DPO `margin_out`：一般有限浮點數若可無損往返 `Decimal(str(float(dec))) == dec` 則維持 `float` 相容；精確整數超出 `float` 精度或範圍時轉為精確 `int`；含非零小數且超出 IEEE-754 `float` 精度或範圍（如 `10**400 - 0.5`、`9007199254740992.5`）時直接保留去除多餘尾零之精確 `Decimal`。
  - `serialize_jsonl_records` 內建遞迴決定性 RFC 8259 編碼器 `_encode_canonical_json`：`int` 以 `str(Decimal(int(value)))` 編碼（繞過 Python 3.11+ `int_max_str_digits=4300`），有限 `Decimal` 直接輸出經驗證符合 RFC 8259 number 語法的數值 token（不加引號），映射鍵強制 `str` 並依字典序排序，循環參照與非有限數一律拋 `ContractViolation`；同時 `parse_strict_json` 注入 `parse_int=lambda s: int(Decimal(s))` 支援從磁碟讀取 `> 4300` 位超大整數軌跡檔。
- **純增量測試補強（`tests/test_distill_dpo.py`、`tests/test_distill_split.py`）**：
  - `tests/test_distill_dpo.py` 保留全部既有斷言（零刪除行），於 `test_MCTSP3_S11_1_*` 與 `test_in_memory_*` 同時涵蓋：`10**400` vs `0.5`（`review-p8-r2.md` 反例，`json.loads(..., parse_float=Decimal)` 無損讀回 `999...999.5`）、`1.7e308` vs `-1.7e308`（雙大浮點超 `float` 上限）、`9007199254740993` vs `0.5`（`9007199254740992.5` 等於排除／小於收錄）、`10**400 + 1` vs `0` 對 `min_margin=10**400`／`10**400 + 1`（`audit-m8-r2.md` 動態精度建議）及 `10**5000` 超 4300 位數磁碟與記憶體 JSONL 讀寫往返。

## 2. 已驗證／未驗證
- **已驗證（受測 SHA：`8fe25ff07b7100fd8efca2bcd8f20603aae30fcf`，基準 SHA：`f849dd3d773baa6c5d4874f6dca11d8ead9d437d`，完整輸出見 `../mcts-dual-system-records/mcts-engine-p3/verify-p8-r3.log`）**：
  - `review-p8-r2.md` 混合數值反例單行檢查（`10**400` vs `0.5`、`min_margin=0`）→ `/usr/bin/python3`（3.9.6）與 `/opt/homebrew/bin/python3`（3.15.2）皆 exit `0`
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /usr/bin/python3` 與 `/opt/homebrew/bin/python3` 執行 `unittest discover -s tests -p "test_distill_*.py" -k in_memory -v` → 各通過（5 tests OK）
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /usr/bin/python3` 與 `/opt/homebrew/bin/python3` 執行 `unittest discover -s tests -p "test_distill_*.py" -v` → 各通過（12 tests OK）
  - `PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3` 與 `/opt/homebrew/bin/python3` 執行 `scripts/verify_bdd_trace.py --root .` → 雙版通過（`PASS: verify_bdd_trace (0 findings)`）
  - `PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3` 與 `/opt/homebrew/bin/python3` 執行 `scripts/verify_arch.py --all --require-clean-git --root .` → 雙版通過（`PASS`）
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /opt/homebrew/bin/python3 -m unittest discover -s tests -v` → 通過（248 tests OK，`999.072s`）
  - `ac_trace.py --red MCTSP3_S10_1 MCTSP3_S11_1 MCTSP3_S12_1 MCTSP3_S12_2 MCTSP3_S13_1 --phase mcts-engine-p3-p8 ... --report ../mcts-dual-system-records/mcts-engine-p3/red-p8.md` → 既定紅燈證據（exit 0，紅燈 SHA `f16234d476e59066a18db5c1b1fca9a51b2a2560`，5 筆皆 `failure｜AssertionError`）
  - `ac_trace.py --run ... --red-evidence red-p3.md..red-p8.md --report ../mcts-dual-system-records/mcts-engine-p3/acceptance-run-p8.md` → 通過（exit 0，`結論：通過`，HEAD `8fe25ff07b7100fd8efca2bcd8f20603aae30fcf`，必驗 4/4 與 `MCTSP3_S04_1`–`MCTSP3_S13_1` 全數通過）
- **未驗證**：
  - `S14`–`S18` 後續里程碑案例 → 原因：已列入 `acceptance-approval-v1.md` 核准延後項目，屬 M9–M11 範圍。

## 3. 下一步
1. 整合者將 `workflow-records` 紀錄分支之 `verify-p8-r3.log`、`acceptance-run-p8.md`、`handoff-p8.md` 提交並推送後，依基準 `f849dd3d773baa6c5d4874f6dca11d8ead9d437d` 與 R3 受審 SHA `8fe25ff07b7100fd8efca2bcd8f20603aae30fcf` 送審 R3。
2. 審查通過後依 4.5／4.6 squash 合併回 `feat/mcts-engine-p3` 並推進後續里程碑。

## 4. 環境設定（嚴禁寫入密碼或 Token）
- 需準備 Python 3.9（`/usr/bin/python3`）與 Python 3.15（`/opt/homebrew/bin/python3`），執行時需設定 `PYTHONDONTWRITEBYTECODE=1` 與 `PYTHONPATH=src`；磁碟寫入測試於 `.scratch/` 建立隔離暫存目錄，而 5 個 `test_in_memory_*` 測試可於無寫檔唯讀沙盒內直接執行。
