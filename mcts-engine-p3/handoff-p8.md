# 交接紀錄：mcts-engine-p3-p8

- **一句話結論**：待審查（分支 `feat/mcts-engine-p3-p8` 已完成 `distill.py` L4 Expert Iteration 與 DPO 資料集匯出器，通過雙版本 Python 3.9.6／3.15.2 免寫檔單測、`test_distill_*.py` 12 項、全倉 248 項測試、`verify_bdd_trace.py`、`verify_arch.py` 與完整 `ac_trace.py --run`；受審 SHA：`bcff52e98cf4dc98939479b1556094ab1787f8b4`，紅燈 SHA：`f16234d476e59066a18db5c1b1fca9a51b2a2560`）
- **關鍵事實（最多 5 行）**：
  1. 僅異動 M8 允許白名單 6 檔：`src/mcts_engine/distill.py`、`tests/test_distill_expert.py`、`tests/test_distill_dpo.py`、`tests/test_distill_split.py`、`tests/test_distill_private_write.py`、`docs/acceptance/mcts-engine-p3.tests.md`；紅燈 `f16234d476e59066a18db5c1b1fca9a51b2a2560` 至 HEAD 之 `git diff ... -- tests/` 完全空白。
  2. `distill.py` 僅依賴 Python 3.9+ 標準函式庫與 `errors`、`overlay`、`schema_check`，將純記憶體建構（`build_distill_datasets`）與私密原子落盤（`export_distill_datasets`）分離，支援 `id_only` 標示與選填 `search-tree` 關聯脈絡。
  3. 實作關鍵不變條件：`Decimal(str(float(...)))` 精確計算 DPO `chosen - rejected > min_margin`（排除 `0.8 - 0.6 == 0.2`）、同 `parent_node_id` 配對、`sha256(normalized_task_id)` 切分與雙交集零洩漏驗證、`object_pairs_hook`＋`parse_constant` 嚴格 JSON 與 `os.lstat` 拒收 symlink。
  4. 雙版本實測與完整驗收全過：免寫檔單測（3.9.6／3.15.2 各 4 OK）、`test_distill_*.py`（3.9.6／3.15.2 各 12 OK）、Python 3.15.2 全倉 248 tests OK（`981.939s`）、`verify_bdd_trace.py`（0 findings）、`verify_arch.py --all --require-clean-git`（PASS），完整 log 見 `../mcts-dual-system-records/mcts-engine-p3/verify-p8-r1.log`。
  5. `ac_trace.py --red` 產出 `../mcts-dual-system-records/mcts-engine-p3/red-p8.md`（exit 0，5 案皆 `failure｜AssertionError`）；完整 `ac_trace.py --run` 產出 `../mcts-dual-system-records/mcts-engine-p3/acceptance-run-p8.md`（exit 0，`結論：通過`）；已推送 `origin/feat/mcts-engine-p3-p8` 且工作樹乾淨。

- **目前狀態**：待審查（分支：`feat/mcts-engine-p3-p8`，最新受審 SHA：`bcff52e98cf4dc98939479b1556094ab1787f8b4`，紅燈 SHA：`f16234d476e59066a18db5c1b1fca9a51b2a2560`）
- **基準起點**：`mcts-engine-p3-base-v8`（`f849dd3d773baa6c5d4874f6dca11d8ead9d437d`）
- **相關連結**：規劃書 `mcts-engine-p3-plan-v1` ｜ 票單 `mcts-engine-p3-plan-v1` ｜ 紅燈證據 `../mcts-dual-system-records/mcts-engine-p3/red-p8.md` ｜ R1 驗證 log `../mcts-dual-system-records/mcts-engine-p3/verify-p8-r1.log` ｜ 階段完整驗收報告 `../mcts-dual-system-records/mcts-engine-p3/acceptance-run-p8.md`

## 1. 已做的決定
- **純記憶體與私密 I/O 雙層分離（`src/mcts_engine/distill.py`）**：
  - `build_distill_datasets` 執行所有輸入解析、Schema 驗證（`trajectory.schema.json` 與選填 `search-tree.schema.json`）、顯式 `task_by_tree_id` 核對、DPO 同父節點與 `Decimal` 嚴格大於過濾、`sha256(normalized_task_id)` 切分、雙交集零洩漏確認與 JSONL bytes 序列化，便於單元測試與 M11 CLI 重用。
  - `export_distill_datasets` 第一步呼叫 `overlay.require_private_dir`，檢查輸出相對路徑與目標檔尚未存在且不落入公開 repo 追蹤樹後，待 `build_distill_datasets` 在記憶體 100% 通過驗證才呼叫 `overlay.atomic_write_private_bytes`，確保任何違規時私密目錄零殘缺檔案落盤。
- **測試設計與無磁碟唯讀沙盒相容**：
  - `tests/test_distill_expert.py`（`MCTSP3_S10_1`）、`tests/test_distill_dpo.py`（`MCTSP3_S11_1`）、`tests/test_distill_split.py`（`MCTSP3_S12_1`、`MCTSP3_S12_2`）、`tests/test_distill_private_write.py`（`MCTSP3_S13_1`）各含 1 個不含 `MCTSP3_` 字樣的 `test_in_memory_*` 單測，可在唯讀無寫檔沙盒直接執行並 `exit 0`。

## 2. 已驗證／未驗證
- **已驗證（受測 SHA：`bcff52e98cf4dc98939479b1556094ab1787f8b4`，基準 SHA：`f849dd3d773baa6c5d4874f6dca11d8ead9d437d`，完整輸出見 `../mcts-dual-system-records/mcts-engine-p3/verify-p8-r1.log`）**：
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /usr/bin/python3` 與 `/opt/homebrew/bin/python3` 執行 4 個 `test_in_memory_*` 單測 → 各通過（4 tests OK）
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /usr/bin/python3` 與 `/opt/homebrew/bin/python3` 執行 `unittest discover -s tests -p "test_distill_*.py" -v` → 各通過（12 tests OK）
  - `PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3` 與 `/opt/homebrew/bin/python3` 執行 `scripts/verify_bdd_trace.py --root .` → 通過（`PASS: verify_bdd_trace (0 findings)`）
  - `PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3` 與 `/opt/homebrew/bin/python3` 執行 `scripts/verify_arch.py --all --require-clean-git --root .` → 通過（`PASS`）
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /opt/homebrew/bin/python3 -m unittest discover -s tests -v` → 通過（248 tests OK，`981.939s`）
  - `ac_trace.py --red MCTSP3_S10_1 MCTSP3_S11_1 MCTSP3_S12_1 MCTSP3_S12_2 MCTSP3_S13_1 --phase mcts-engine-p3-p8 ... --report ../mcts-dual-system-records/mcts-engine-p3/red-p8.md` → 通過（exit 0，紅燈 SHA `f16234d476e59066a18db5c1b1fca9a51b2a2560`，5 筆皆 `failure｜AssertionError`）
  - `ac_trace.py --run ... --red-evidence red-p3.md..red-p8.md --report ../mcts-dual-system-records/mcts-engine-p3/acceptance-run-p8.md` → 通過（exit 0，`結論：通過`，HEAD `bcff52e98cf4dc98939479b1556094ab1787f8b4`，必驗 4/4 與 `MCTSP3_S04_1`–`MCTSP3_S13_1` 全數通過）
- **未驗證**：
  - `S14`–`S18` 後續里程碑案例 → 原因：已列入 `acceptance-approval-v1.md` 核准延後項目，屬 M9–M11 範圍。

## 3. 下一步
1. 整合者將 `workflow-records` 紀錄分支之 `red-p8.md`、`verify-p8-r1.log`、`acceptance-run-p8.md`、`handoff-p8.md` 提交並推送後，依基準 `f849dd3d773baa6c5d4874f6dca11d8ead9d437d` 與受審 SHA `bcff52e98cf4dc98939479b1556094ab1787f8b4` 啟動三關卡審查。
2. 審查與審計通過後依 4.5／4.6 squash 合併回 `feat/mcts-engine-p3` 並推進後續里程碑。

## 4. 環境設定（嚴禁寫入密碼或 Token）
- 需準備 Python 3.9（`/usr/bin/python3`）與 Python 3.15（`/opt/homebrew/bin/python3`），執行時需設定 `PYTHONDONTWRITEBYTECODE=1` 與 `PYTHONPATH=src`；磁碟寫入測試於 `.scratch/` 建立隔離暫存目錄，而 4 個 `test_in_memory_*` 測試可於無寫檔唯讀沙盒內直接執行。
