# 交接紀錄：mcts-engine-p3-p1

- **一句話結論**：待審查（分支 `feat/mcts-engine-p3-p1` 最新受審 SHA：`b7de696d067844b08ea0a332c4a2debabf8d1b5d`）
- **關鍵事實（最多 5 行）**：
  1. 僅修改 `scripts/verify_bdd_trace.py` 與 `tests/test_bdd_trace.py`，移除 `BDD-MANIFEST-MULTIPLE` 硬限制並支援多 `*.tests.md` 聚合與跨檔唯一性查重。
  2. 先以 commit `86e4a6e8a6f2e10885757689bca6b104172d5dbf` 提交 7 支新增單元測試確認紅燈，再以 commit `b7de696d067844b08ea0a332c4a2debabf8d1b5d` 完成 `_parse_manifest` 實作轉綠。
  3. `/usr/bin/python3`（3.9.6）與 `/opt/homebrew/bin/python3`（3.15.2）下 `tests.test_bdd_trace`（10 tests OK）、`verify_bdd_trace.py --root .`（0 findings）及 `run_dual_python.sh --require-distinct-minors --require-clean-git`（218 tests OK + `verify_arch.py` PASS）皆通過。
  4. 遇到 symlink 或非一般檔案之 `*.tests.md` 會回報 `BDD-MANIFEST-READ-ERROR` 並回傳 `False, [], {}, set()`，避免下游產生假孤兒級聯誤報；既有 68 筆 Phase 2 案例與 5 份 `.feature`／9 個 `@core:*` 檢查完全保留。
  5. 阻塞風險：無。

- **目前狀態**：待審查（分支：`feat/mcts-engine-p3-p1`，最新 SHA：`b7de696d067844b08ea0a332c4a2debabf8d1b5d`，紅燈 SHA：`86e4a6e8a6f2e10885757689bca6b104172d5dbf`）
- **基準起點**：`mcts-engine-p3-base-v1`（`8837bc63123b437b0dcedc724e5eedf197915fc4`）
- **相關連結**：規劃書 `mcts-engine-p3-plan-v1` ｜ 票單 `mcts-engine-p3-plan-v1` ｜ 審查／免審紀錄 待整合者送審

## 1. 已做的決定
- **跨清單彙總與單檔檢查邊界**：`_parse_manifest` 逐檔解析排序後的 `docs/acceptance/*.tests.md`（不寫死檔名），每份清單各自維護 `fence_marker`、`saw_header` 與 `file_entries_count` 以獨立檢核 `BDD-MANIFEST-EMPTY`，同時共用 `entries`、`by_case` 與 `seen_idents` 跨檔檢核 `BDD-MANIFEST-DUP-CASE` 與 `BDD-MANIFEST-DUP-IDENT`。
- **讀取錯誤早退保護**：若任一份清單為 symlink、目錄或發生 `(OSError, UnicodeDecodeError)`，均回報 `BDD-MANIFEST-READ-ERROR` 並標記 `had_read_error=True`，於迴圈結束後回傳 `False, [], {}, set()`，避免因僅載入部分清單而於 `_scan_test_files`／`_cross_check_manifest_and_asserts` 產生大量 `BDD-UNREGISTERED-*` 假誤報。
- **測試命名與註解隔離**：`tests/test_bdd_trace.py` 新增之 7 支測試方法名稱避開 `MCTS_S`／`MCTSP3_S` 字樣，且僅於 `tempfile.TemporaryDirectory` 暫存工作區字串常值中寫入 `# AC-ASSERT:`，不觸發主倉未登記測試 ID 誤判，亦不更動既有 `test_MCTS_S12_4`..`test_MCTS_S12_6`。

## 2. 已驗證／未驗證
- **已驗證**：
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /usr/bin/python3 -m unittest tests.test_bdd_trace -v` → 通過（10 tests OK，受測 SHA：`b7de696d067844b08ea0a332c4a2debabf8d1b5d`）
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /opt/homebrew/bin/python3 -m unittest tests.test_bdd_trace -v` → 通過（10 tests OK，受測 SHA：`b7de696d067844b08ea0a332c4a2debabf8d1b5d`）
  - `PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3 scripts/verify_bdd_trace.py --root .` → 通過（0 findings，受測 SHA：`b7de696d067844b08ea0a332c4a2debabf8d1b5d`）
  - `PYTHONDONTWRITEBYTECODE=1 /opt/homebrew/bin/python3 scripts/verify_bdd_trace.py --root .` → 通過（0 findings，受測 SHA：`b7de696d067844b08ea0a332c4a2debabf8d1b5d`）
  - `PYTHONDONTWRITEBYTECODE=1 PY_OLD=/usr/bin/python3 PY_NEW=/opt/homebrew/bin/python3 bash scripts/run_dual_python.sh --require-distinct-minors --require-clean-git` → 通過（PY_OLD 3.9.6 與 PY_NEW 3.15.2 各自 218 tests OK ＋ `verify_arch.py` PASS，受測 SHA：`b7de696d067844b08ea0a332c4a2debabf8d1b5d`）
- **未驗證**：
  - 整合至 `feat/mcts-engine-p3` 後之 `chore(verify)` 與 M3 實際 `mcts-engine-p3.tests.md` 導入 → 原因：須由整合者執行審查、squash 合併與後續階段接續。

## 3. 下一步
1. 整合者送審 `feat/mcts-engine-p3-p1`（基準 SHA：`8837bc63123b437b0dcedc724e5eedf197915fc4`，受審 SHA：`b7de696d067844b08ea0a332c4a2debabf8d1b5d`）並依審查結論決定是否進入 4.5 squash 合併。
2. 合併後於整合分支執行 4.6 整合驗證，通過後建立 `chore(verify)` 與新 base tag 供後續里程碑使用。

## 4. 環境設定（嚴禁寫入密碼或 Token）
- 需準備 Python 3.9（`/usr/bin/python3`）與 Python 3.15（`/opt/homebrew/bin/python3`），執行時需設定 `PYTHONDONTWRITEBYTECODE=1` 與 `PYTHONPATH=src`（本專案為零外部依賴標準函式庫專案）。
