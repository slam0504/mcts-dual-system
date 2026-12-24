# 交接紀錄：mcts-engine-p3-p8

- **一句話結論**：待 R2 審查（分支 `feat/mcts-engine-p3-p8` 已依 `review-p8-r1.md` 消除大整數先轉 `float` 的精度塌縮／溢位風險，並以純增量測試補強 `> 2**53` 整數 DPO 配對與獨立 SHA-256 切分參考向量；雙版本 Python 3.9.6／3.15.2 全數通過；受審 SHA：`ab667579a1db58f5a0c2ffd36fa14ee8b47898a6`，紅燈 SHA：`f16234d476e59066a18db5c1b1fca9a51b2a2560`）
- **關鍵事實（最多 5 行）**：
  1. 本輪（R2）僅於允許白名單修改 3 檔：`src/mcts_engine/distill.py`、純增量追加 `tests/test_distill_dpo.py` 與純增量追加 `tests/test_distill_split.py`（未刪改任何既有斷言，未改寫歷史紅燈 `f16234d476e59066a18db5c1b1fca9a51b2a2560`）。
  2. `distill.py` 新增 `_to_exact_decimal`（`int` 直轉 `Decimal(value)`、不經 `float`）、`_exact_decimal_sub`（依數位範圍設定 `localcontext().prec` 防大整數減法進位截斷），並將 `_normalize_branch`、`_branch_sort_key`、`min_margin`、`pair_records` 排序鍵與 DPO 配對差值全面改為精確 `Decimal`／`int` 保留。
  3. 純增量回歸測試補強：`tests/test_distill_dpo.py` 同時於 `test_MCTSP3_S11_1_*` 與 `test_in_memory_*` 驗證 `9007199254740993` vs `9007199254740992`（`min_margin=0`/`0.5` 得 `margin == 1`、`min_margin=1` 嚴格排除）及 `10**400+1` vs `10**400`；`tests/test_distill_split.py` 依 `audit-m8-r1.md` `[建議]` 增列 `hashlib.sha256(b"task-alpha").digest()[:8]` 獨立公式比對。
  4. R2 實測全過：R1 大整數反例雙版 exit `0`、免寫檔單測（3.9.6／3.15.2 各 4 OK）、`test_distill_*.py`（3.9.6／3.15.2 各 12 OK）、`verify_bdd_trace.py`（雙版 0 findings）、`verify_arch.py --all --require-clean-git`（雙版 PASS）、Python 3.15.2 全倉 248 tests OK（`985.614s`），詳見 `../mcts-dual-system-records/mcts-engine-p3/verify-p8-r2.log`。
  5. 完整 `ac_trace.py --run`（累計 `red-p3.md`..`red-p8.md`）更新 `../mcts-dual-system-records/mcts-engine-p3/acceptance-run-p8.md`（exit `0`、`結論：通過`）；已推送 `origin/feat/mcts-engine-p3-p8` 且 `.scratch` 已清除、工作樹乾淨。

- **目前狀態**：待 R2 審查（分支：`feat/mcts-engine-p3-p8`，最新受審 SHA：`ab667579a1db58f5a0c2ffd36fa14ee8b47898a6`，R1 受審 SHA：`bcff52e98cf4dc98939479b1556094ab1787f8b4`，紅燈 SHA：`f16234d476e59066a18db5c1b1fca9a51b2a2560`）
- **基準起點**：`mcts-engine-p3-base-v8`（`f849dd3d773baa6c5d4874f6dca11d8ead9d437d`）
- **相關連結**：規劃書 `mcts-engine-p3-plan-v1` ｜ 票單 `mcts-engine-p3-plan-v1` ｜ R1 審查紀錄 `../mcts-dual-system-records/mcts-engine-p3/review-p8-r1.md` ｜ 紅燈證據 `../mcts-dual-system-records/mcts-engine-p3/red-p8.md` ｜ R2 驗證 log `../mcts-dual-system-records/mcts-engine-p3/verify-p8-r2.log` ｜ 階段完整驗收報告 `../mcts-dual-system-records/mcts-engine-p3/acceptance-run-p8.md`

## 1. 已做的決定
- **純記憶體與私密 I/O 雙層分離（`src/mcts_engine/distill.py`）**：
  - `build_distill_datasets` 執行所有輸入解析、Schema 驗證（`trajectory.schema.json` 與選填 `search-tree.schema.json`）、顯式 `task_by_tree_id` 核對、DPO 同父節點與精確 `Decimal` 嚴格大於過濾、`sha256(normalized_task_id)` 切分、雙交集零洩漏確認與 JSONL bytes 序列化，便於單元測試與 M11 CLI 重用。
  - `export_distill_datasets` 第一步呼叫 `overlay.require_private_dir`，檢查輸出相對路徑與目標檔尚未存在且不落入公開 repo 追蹤樹後，待 `build_distill_datasets` 在記憶體 100% 通過驗證才呼叫 `overlay.atomic_write_private_bytes`，確保任何違規時私密目錄零殘缺檔案落盤。
- **R2 精確 `Decimal` 轉換與排序／減法保護（`src/mcts_engine/distill.py`）**：
  - 新增 `_to_exact_decimal` 取代原本 `_validate_finite_real` 經 `float(...)` 轉換的路徑：拒絕 `bool` 與非有限值、`int` 直轉 `Decimal(value)`、`float` 經 `Decimal(str(value))`、`Decimal` 驗證 `is_finite()`；維持 `parse_strict_json` 的 `parse_float` 預設型別以相容 `schema_check.assert_valid`。
  - `_exact_decimal_sub` 動態計算 `localcontext().prec = max(28, high - low + 4)`，避免大於 28 位數整數在減法時被預設精度截斷；`_branch_sort_key` 與 DPO `pair_records` 排序鍵改用 `Decimal`，且 `margin`/`min_margin` 於整數可精確表達時輸出 `int`。
  - `_index_search_tree` 直接保存已通過 `search-tree.schema.json` 驗證的 `value_sum` 與 `probability`，不轉 `float(...)`。
- **純增量測試補強（`tests/test_distill_dpo.py`、`tests/test_distill_split.py`）**：
  - `tests/test_distill_dpo.py` 保留全部既有斷言，於 `test_MCTSP3_S11_1_*` 與 `test_in_memory_*` 尾端追加 `9007199254740993` vs `9007199254740992`（`min_margin=0`/`0.5`/`1`）與 `10**400+1` vs `10**400` 驗證。
  - `tests/test_distill_split.py` 保留全部既有斷言，於 `test_in_memory_*` 尾端追加以 `hashlib.sha256(b"task-alpha").digest()[:8]` 獨立公式比對 `assign_task_split("  task-alpha  ", val_ratio=0.2)`。

## 2. 已驗證／未驗證
- **已驗證（受測 SHA：`ab667579a1db58f5a0c2ffd36fa14ee8b47898a6`，基準 SHA：`f849dd3d773baa6c5d4874f6dca11d8ead9d437d`，完整輸出見 `../mcts-dual-system-records/mcts-engine-p3/verify-p8-r2.log`）**：
  - `review-p8-r1.md` 大整數反例單行檢查（`9007199254740993` vs `9007199254740992`、`min_margin=0`）→ `/usr/bin/python3`（3.9.6）與 `/opt/homebrew/bin/python3`（3.15.2）皆 exit `0`
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /usr/bin/python3` 與 `/opt/homebrew/bin/python3` 執行 4 個 `test_in_memory_*` 單測 → 各通過（4 tests OK）
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /usr/bin/python3` 與 `/opt/homebrew/bin/python3` 執行 `unittest discover -s tests -p "test_distill_*.py" -v` → 各通過（12 tests OK）
  - `PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3` 與 `/opt/homebrew/bin/python3` 執行 `scripts/verify_bdd_trace.py --root .` → 雙版通過（`PASS: verify_bdd_trace (0 findings)`）
  - `PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3` 與 `/opt/homebrew/bin/python3` 執行 `scripts/verify_arch.py --all --require-clean-git --root .` → 雙版通過（`PASS`）
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /opt/homebrew/bin/python3 -m unittest discover -s tests -v` → 通過（248 tests OK，`985.614s`）
  - `ac_trace.py --red MCTSP3_S10_1 MCTSP3_S11_1 MCTSP3_S12_1 MCTSP3_S12_2 MCTSP3_S13_1 --phase mcts-engine-p3-p8 ... --report ../mcts-dual-system-records/mcts-engine-p3/red-p8.md` → 既定紅燈證據（exit 0，紅燈 SHA `f16234d476e59066a18db5c1b1fca9a51b2a2560`，5 筆皆 `failure｜AssertionError`）
  - `ac_trace.py --run ... --red-evidence red-p3.md..red-p8.md --report ../mcts-dual-system-records/mcts-engine-p3/acceptance-run-p8.md` → 通過（exit 0，`結論：通過`，HEAD `ab667579a1db58f5a0c2ffd36fa14ee8b47898a6`，必驗 4/4 與 `MCTSP3_S04_1`–`MCTSP3_S13_1` 全數通過）
- **未驗證**：
  - `S14`–`S18` 後續里程碑案例 → 原因：已列入 `acceptance-approval-v1.md` 核准延後項目，屬 M9–M11 範圍。

## 3. 下一步
1. 整合者將 `workflow-records` 紀錄分支之 `verify-p8-r2.log`、`acceptance-run-p8.md`、`handoff-p8.md` 提交並推送後，依基準 `f849dd3d773baa6c5d4874f6dca11d8ead9d437d` 與 R2 受審 SHA `ab667579a1db58f5a0c2ffd36fa14ee8b47898a6` 送審 R2。
2. 審查通過後依 4.5／4.6 squash 合併回 `feat/mcts-engine-p3` 並推進後續里程碑。

## 4. 環境設定（嚴禁寫入密碼或 Token）
- 需準備 Python 3.9（`/usr/bin/python3`）與 Python 3.15（`/opt/homebrew/bin/python3`），執行時需設定 `PYTHONDONTWRITEBYTECODE=1` 與 `PYTHONPATH=src`；磁碟寫入測試於 `.scratch/` 建立隔離暫存目錄，而 4 個 `test_in_memory_*` 測試可於無寫檔唯讀沙盒內直接執行。
