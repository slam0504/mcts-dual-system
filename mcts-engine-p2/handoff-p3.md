M3（p3，`L2 純演算法 Tree Manager`）已完成 R3 修正輪實作並通過雙版本 Python（`PY_OLD` 3.9.6 / `PY_NEW` 3.15.2）單元測試、完整測試套件與架構邊界驗證，最新 R3 受審頂端 SHA 為 `545252ece35b2fdc32baa95eefd276a28dd760d2`。

- **嚴格檔案邊界**：階段分支 `feat/mcts-engine-p2-p3` 僅新增與修改 `src/mcts_engine/tree.py` 與 `tests/test_engine_tree.py`，未改動任何其他追蹤中檔案，零外部／網路／AI 匯入。
- **Beat 1 真紅燈採證（`cfe9ea2cb3cd398f58bd1b8772ca6522f025e85d`）**：附 `Phase: mcts-engine-p2-p3` trailer，經 `ac_trace.py --red MCTS_S03_1 ... MCTS_S03_7 --phase mcts-engine-p2-p3` 確認 7 支鎖定測試全數以 `NotImplementedError` 失敗（`red-p3.md` 結論：通過）。
- **R2 修正（`d290b09a5397b70382c4f292b384a61d0358c096`）**：已通過 `audit-m3-r2.md` 里程碑審計，解除全迭代深樹走訪、`add_children()` 公開介面、快照 `(node_id, depth)` 同步與 `backpropagate_score()` 終止／剪枝防護。
- **R3 精準收斂（`545252ece35b2fdc32baa95eefd276a28dd760d2`，解除 `review-p3-r2.md` 阻塞 `B3` 與建議 `S3`）**：`_build_batch_child_plans()` 在首次寫入搜尋樹前 100% 完成整批 `Candidate`／映射規格（含 `description` 字串型別、`action_id`、`probability`、子快照、`retained_action_ids` 與 `node_id` 碰撞）預驗證，再由 `_commit_batch_children()` 原子提交，任何一筆失敗皆維持父節點 `open`、空候選清單、零殘留子節點與原 `creation_index` 且可直接重試；`mark_terminal()`、`backpropagate_terminal()`、`backpropagate()` 與 `mark_pruned()` 嚴格封鎖 `pruned -> terminal`、`terminal/expanded -> pruned` 及終止節點重複／矛盾反向傳播；`tests/test_engine_tree.py` 相對紅燈與 R2 皆維持 `0` 刪除行（`270 0`／`148 0`）。
- **雙版本測試與完整測試探索通過**：`PY_OLD` 與 `PY_NEW` 雙版本執行 `test_engine_*.py`（12/12 `OK`）、完整 `unittest discover -s tests -v`（155/155 `OK`）與 `scripts/verify_arch.py --all`（`PASS`）全數通過。

## 目前狀態

| 項目 | 內容 |
|---|---|
| 階段／里程碑 | `p3` / `M3: L2 純演算法 Tree Manager`（R3 待審） |
| 分支／Worktree | `feat/mcts-engine-p2-p3`（`../mcts-dual-system-p3`） |
| 基準 Commit SHA | `80f0a2be748e74d35a53c617a12bc83acebc3b4f`（`mcts-engine-p2-base-v2`） |
| Beat 1 紅燈 SHA | `cfe9ea2cb3cd398f58bd1b8772ca6522f025e85d`（`red-p3.md`） |
| R1 受審頂端 SHA | `414adec369795f2c0e96bc91a3bb2cf20f177593`（`review-p3-r1.md`：需修正） |
| R2 受審頂端 SHA | `d290b09a5397b70382c4f292b384a61d0358c096`（`audit-m3-r2.md`：通過；`review-p3-r2.md`：需修正） |
| 最新 R3 受審頂端 SHA | `545252ece35b2fdc32baa95eefd276a28dd760d2` |
| 變更檔案 | `src/mcts_engine/tree.py`、`tests/test_engine_tree.py` |

## 已做的決定

- **價值正規化與終止語意（C2）**：`normalize_score()` 拒絕 `bool`、非數值、`NaN`／`Inf` 與 `[1.0, 10.0]` 以外數值（拋出 `ContractViolation`），線性映射為 `(score - 1.0) / 9.0`；`terminal_value()` 將 `constraint_violated` 映射為 `0.0`、`goal_reached` 映射為 `1.0`。
- **全迭代式搜尋樹走訪與深樹安全**：`_has_open_descendant()` 採明確 `stack` 迭代走訪（零遞迴呼叫），`select_node()` 保留單分支快速下探並附迴圈防護，實測 `max_iterations=2000`、深度 `1100` 單路徑與已耗盡深子樹皆零 `RecursionError`。
- **強原子性批次新增與展開（`B3` 解除）**：`add_children()` 與 `expand_node()` 先於 `_build_batch_child_plans()` 完整驗證整批輸入（含 `Candidate.description` 字串檢查、機率區間、快照型別與保留項覆蓋、重複 `action_id`／`node_id` 碰撞及同步快照建構），全數通過後才由 `_commit_batch_children()` 一次性寫入 `_nodes`、`children_ids`、`candidate_actions`、`status` 與 `_next_creation_index`；任一筆驗證失敗時搜尋樹零變動，修正輸入後對同一棵樹重試與全新樹之 `export_search_tree()` 完全一致。
- **嚴格節點狀態轉換防護（`S3` 與審計提醒解除）**：禁止 `pruned` 或 `expanded` 節點經 `mark_terminal()`／`backpropagate_terminal()` 轉為 `terminal`，禁止從 `pruned` 節點執行 `backpropagate()`／`backpropagate_score()`，禁止對已 `terminal` 節點重複呼叫 `backpropagate_terminal()` 或以矛盾 `terminal_reason` 覆寫，並禁止將 `terminal`／`expanded` 節點轉為 `pruned`（保留已造訪 `open` 葉節點轉 `pruned` 之相容性）。
- **黃金軌跡選路（C3）與匯出契約檢查**：`extract_golden_trajectory()` 僅篩選 `visits > 0`、`status != "pruned"` 且 `terminal_reason != "constraint_violated"` 之子節點，依 `(win_rate, visits, -creation_index)` 最大者向下延伸；`export_search_tree()` 以 `schema_check.assert_valid` 驗證 `search-tree.schema.json`。

## 已驗證／未驗證

- **已驗證**：
  - Beat 1 紅燈證據：`ac_trace.py --red MCTS_S03_1 ... MCTS_S03_7 --phase mcts-engine-p2-p3` → exit `0`（`red-p3.md` 結論：通過）。
  - R3 雙版本測試：`PY_OLD`（Python 3.9.6）與 `PY_NEW`（Python 3.15.2）執行 `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_engine_*.py" -v` → 12/12 `OK`。
  - 完整測試探索：`PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -v` → 155/155 `OK`。
  - R3 架構邊界檢查：`PY_OLD` 與 `PY_NEW` 執行 `PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_arch.py --all` → `PASS`。
  - R3 部分驗收：`ac_trace.py --run --cases MCTS_S03_1 ... MCTS_S03_7 --red-evidence ../mcts-dual-system-records/mcts-engine-p2/red-p3.md`（`--pattern "test_*.py"`）→ exit `3`（`partial-run-p3-r3.md` 結論：通過）。
- **待執行（R3 審查與合併閘門）**：
  - R3 獨立里程碑審計（`audit-m3-r3.md`）與獨立階段程式碼審查（`review-p3-r3.md`）。
  - 審查通過後於整合分支 `feat/mcts-engine-p2` 執行 4.5 squash 合併與 4.6 完整 `ac_trace.py --run` 整合驗證。

## 下一步

1. 對 `545252ece35b2fdc32baa95eefd276a28dd760d2` 執行 R3 `invoke-auditor.sh` 與 `invoke-reviewer.sh`。
2. 通過後依序執行 4.5 squash 合併與 4.6 整合分支完整驗收。

## 環境設定

- 必要環境變數：`PYTHONDONTWRITEBYTECODE=1`、`PYTHONPATH=src`
- 雙版本直譯器：`PY_OLD`（Python 3.9.6）與 `PY_NEW`（Python 3.15.2）

## 相關連結

- `docs/plans/mcts-engine-p2.md`
- `docs/acceptance/mcts-engine-p2.md`
- `docs/acceptance/mcts-engine-p2.tests.md`
- `schemas/search-tree.schema.json`
- `src/mcts_engine/models.py`
- `src/mcts_engine/errors.py`
- `src/mcts_engine/schema_check.py`
- `src/mcts_engine/tree.py`
- `tests/test_engine_tree.py`
- `../mcts-dual-system-records/mcts-engine-p2/red-p3.md`
- `../mcts-dual-system-records/mcts-engine-p2/partial-run-p3-r3.md`
- `../mcts-dual-system-records/mcts-engine-p2/review-p3-r1.md`
- `../mcts-dual-system-records/mcts-engine-p2/review-p3-r2.md`
