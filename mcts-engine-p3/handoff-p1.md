# 交接紀錄：mcts-engine-p3-p1

- **一句話結論**：待審查（分支 `feat/mcts-engine-p3-p1` 最新 R2 受審 SHA：`5973bb00e9487ae7d4e7b7e6c5f48566b76ec277`）
- **關鍵事實（最多 5 行）**：
  1. 僅修改 `scripts/verify_bdd_trace.py`（R1）與 `tests/test_bdd_trace.py`（R1+R2），移除 `BDD-MANIFEST-MULTIPLE` 硬限制並支援多 `*.tests.md` 聚合與跨檔唯一性查重。
  2. R2 回應 `audit-m1-r1.md` 阻塞項：保留紅燈 `86e4a6e8a6f2e10885757689bca6b104172d5dbf` 與 R1 `b7de696d067844b08ea0a332c4a2debabf8d1b5d` 祖先，追加 R2 commit `5973bb00e9487ae7d4e7b7e6c5f48566b76ec277`，將 7 支新增多清單測試改用 `./.scratch/`（`helpers.make_scratch_dir` ＋ `cleanup_scratch_dir`），既有第 1–1177 行完全不動。
  3. R2 雙版本針對性驗證於 `/usr/bin/python3`（3.9.6）與 `/opt/homebrew/bin/python3`（3.15.2）皆通過：`tests.test_bdd_trace`＋`tests.test_engine_pysyntax`＋`tests.test_common`（31 tests OK）、`verify_bdd_trace.py --root .`（0 findings）、`verify_arch.py --all --require-clean-git`（PASS），完整 log 存於 `../mcts-dual-system-records/mcts-engine-p3/verify-p1-r2.log`。
  4. R1 已於 `b7de696d067844b08ea0a332c4a2debabf8d1b5d` 通過全倉 `run_dual_python.sh --require-distinct-minors --require-clean-git`（PY_OLD 3.9.6 與 PY_NEW 3.15.2 各自 218 tests OK ＋ `verify_arch.py` PASS），R2 `scripts/verify_bdd_trace.py` 未異動。
  5. 阻塞風險：無（`git status --porcelain --untracked-files=all` 為空且測試後無 `.scratch/` 殘留）。

- **目前狀態**：待審查（分支：`feat/mcts-engine-p3-p1`，R2 最新 SHA：`5973bb00e9487ae7d4e7b7e6c5f48566b76ec277`，R1 SHA：`b7de696d067844b08ea0a332c4a2debabf8d1b5d`，紅燈 SHA：`86e4a6e8a6f2e10885757689bca6b104172d5dbf`）
- **基準起點**：`mcts-engine-p3-base-v1`（`8837bc63123b437b0dcedc724e5eedf197915fc4`）
- **相關連結**：規劃書 `mcts-engine-p3-plan-v1` ｜ 票單 `mcts-engine-p3-plan-v1` ｜ R2 驗證 log `../mcts-dual-system-records/mcts-engine-p3/verify-p1-r2.log`

## 1. 已做的決定
- **跨清單彙總與單檔檢查邊界**：`_parse_manifest` 逐檔解析排序後的 `docs/acceptance/*.tests.md`（不寫死檔名），每份清單各自維護 `fence_marker`、`saw_header` 與 `file_entries_count` 以獨立檢核 `BDD-MANIFEST-EMPTY`，同時共用 `entries`、`by_case` 與 `seen_idents` 跨檔檢核 `BDD-MANIFEST-DUP-CASE` 與 `BDD-MANIFEST-DUP-IDENT`。
- **讀取錯誤早退保護**：若任一份清單為 symlink、目錄或發生 `(OSError, UnicodeDecodeError)`，均回報 `BDD-MANIFEST-READ-ERROR` 並標記 `had_read_error=True`，於迴圈結束後回傳 `False, [], {}, set()`，避免因僅載入部分清單而於 `_scan_test_files`／`_cross_check_manifest_and_asserts` 產生大量 `BDD-UNREGISTERED-*` 假誤報。
- **測試命名與 `./.scratch/` 隔離（R2）**：`tests/test_bdd_trace.py` 新增之 7 支測試方法名稱避開 `MCTS_S`／`MCTSP3_S` 字樣，僅於暫存工作區字串常值寫入 `# AC-ASSERT:`；R2 新增 `_new_scratch_dir` 呼叫 `helpers.make_scratch_dir` 並以 `self.addCleanup(helpers.cleanup_scratch_dir, scratch_dir)` 清理，同時斷言暫存路徑位於 `helpers.SCRATCH_ROOT.resolve()` 之下，不更動既有第 1–1177 行測試。

## 2. 已驗證／未驗證
- **已驗證（R2，受測 SHA：`5973bb00e9487ae7d4e7b7e6c5f48566b76ec277`，完整輸出見 `../mcts-dual-system-records/mcts-engine-p3/verify-p1-r2.log`）**：
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /usr/bin/python3 -m unittest tests.test_bdd_trace tests.test_engine_pysyntax tests.test_common -v`（3.9.6）→ 通過（31 tests OK）
  - `PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3 scripts/verify_bdd_trace.py --root .`（3.9.6）→ 通過（0 findings）
  - `PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3 scripts/verify_arch.py --all --require-clean-git`（3.9.6）→ 通過（PASS）
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /opt/homebrew/bin/python3 -m unittest tests.test_bdd_trace tests.test_engine_pysyntax tests.test_common -v`（3.15.2）→ 通過（31 tests OK）
  - `PYTHONDONTWRITEBYTECODE=1 /opt/homebrew/bin/python3 scripts/verify_bdd_trace.py --root .`（3.15.2）→ 通過（0 findings）
  - `PYTHONDONTWRITEBYTECODE=1 /opt/homebrew/bin/python3 scripts/verify_arch.py --all --require-clean-git`（3.15.2）→ 通過（PASS）
  - `git status --porcelain --untracked-files=all` → 空（測試後無 `.scratch/` 殘留）
- **已驗證（R1 基線，受測 SHA：`b7de696d067844b08ea0a332c4a2debabf8d1b5d`，`scripts/verify_bdd_trace.py` 自 R1 後未異動）**：
  - `PYTHONDONTWRITEBYTECODE=1 PY_OLD=/usr/bin/python3 PY_NEW=/opt/homebrew/bin/python3 bash scripts/run_dual_python.sh --require-distinct-minors --require-clean-git` → 通過（PY_OLD 3.9.6 與 PY_NEW 3.15.2 各自 218 tests OK ＋ `verify_arch.py` PASS）
- **未驗證**：
  - 整合至 `feat/mcts-engine-p3` 後之 `chore(verify)` 與 M3 實際 `mcts-engine-p3.tests.md` 導入 → 原因：須由整合者執行審計／審查、squash 合併與後續階段接續。

## 3. 下一步
1. 整合者送審 `feat/mcts-engine-p3-p1` R2（基準 SHA：`8837bc63123b437b0dcedc724e5eedf197915fc4`，受審 SHA：`5973bb00e9487ae7d4e7b7e6c5f48566b76ec277`）並依審計／審查結論決定是否進入 4.5 squash 合併。
2. 合併後於整合分支執行 4.6 整合驗證，通過後建立 `chore(verify)` 與新 base tag 供後續里程碑使用。

## 4. 環境設定（嚴禁寫入密碼或 Token）
- 需準備 Python 3.9（`/usr/bin/python3`）與 Python 3.15（`/opt/homebrew/bin/python3`），執行時需設定 `PYTHONDONTWRITEBYTECODE=1` 與 `PYTHONPATH=src`（本專案為零外部依賴標準函式庫專案）。
