M3（p3，`L2 純演算法 Tree Manager`）已完成 R2 修正輪實作並通過雙版本 Python（`PY_OLD` 3.9.6 / `PY_NEW` 3.15.2）單元測試、完整測試套件與架構邊界驗證，最新 R2 受審頂端 SHA 為 `d290b09a5397b70382c4f292b384a61d0358c096`。

- **嚴格檔案邊界**：階段分支 `feat/mcts-engine-p2-p3` 僅新增與修改 `src/mcts_engine/tree.py` 與 `tests/test_engine_tree.py`，未改動任何其他追蹤中檔案，零外部／網路／AI 匯入。
- **Beat 1 真紅燈採證（`cfe9ea2cb3cd398f58bd1b8772ca6522f025e85d`）**：附 `Phase: mcts-engine-p2-p3` trailer，經 `ac_trace.py --red MCTS_S03_1 ... MCTS_S03_7 --phase mcts-engine-p2-p3` 確認 7 支鎖定測試全數以 `NotImplementedError` 失敗（`red-p3.md` 結論：通過）。
- **R2 修正與零刪減行測試補強（`d290b09a5397b70382c4f292b384a61d0358c096`）**：`git diff --numstat cfe9ea2cb3cd398f58bd1b8772ca6522f025e85d d290b09a5397b70382c4f292b384a61d0358c096 -- tests/test_engine_tree.py` 為 `122 0`（刪除行數 `0`），完整解除 R1 審計與審查全部阻塞及建議：全迭代式 `_has_open_descendant()` 與 `select_node()` 消除深層搜尋樹 `RecursionError`（深度 1100、`max_iterations=2000`）、補齊公開 `TreeManager.add_children()` 批次介面、強制快照 `(node_id, depth)` 識別同步、禁止對 `terminal`／`pruned` 節點呼叫 `backpropagate_score()`，並補齊 UCB1 探索項反例、純全違規子節點案例、已造訪剪枝排除、深層樹回歸及匯出契約自我驗證反例。
- **雙版本測試與完整測試探索通過**：`PY_OLD` 與 `PY_NEW` 雙版本執行 `test_engine_*.py`（12/12 `OK`）、完整 `unittest discover -s tests -v`（155/155 `OK`）與 `scripts/verify_arch.py --all`（`PASS`）全數通過。

## 目前狀態

| 項目 | 內容 |
|---|---|
| 階段／里程碑 | `p3` / `M3: L2 純演算法 Tree Manager`（R2 待審） |
| 分支／Worktree | `feat/mcts-engine-p2-p3`（`../mcts-dual-system-p3`） |
| 基準 Commit SHA | `80f0a2be748e74d35a53c617a12bc83acebc3b4f`（`mcts-engine-p2-base-v2`） |
| Beat 1 紅燈 SHA | `cfe9ea2cb3cd398f58bd1b8772ca6522f025e85d`（`red-p3.md`） |
| R1 受審頂端 SHA | `414adec369795f2c0e96bc91a3bb2cf20f177593`（`review-p3-r1.md`：需修正） |
| 最新 R2 受審頂端 SHA | `d290b09a5397b70382c4f292b384a61d0358c096` |
| 變更檔案 | `src/mcts_engine/tree.py`、`tests/test_engine_tree.py` |

## 已做的決定

- **價值正規化與終止語意（C2）**：`normalize_score()` 拒絕 `bool`、非數值、`NaN`／`Inf` 與 `[1.0, 10.0]` 以外數值（拋出 `ContractViolation`），線性映射為 `(score - 1.0) / 9.0`；`terminal_value()` 將 `constraint_violated` 映射為 `0.0`、`goal_reached` 映射為 `1.0`。
- **全迭代式搜尋樹走訪與深樹安全**：`_has_open_descendant()` 改採明確 `stack` 迭代走訪（零遞迴呼叫），`select_node()` 保留單分支快速下探並附迴圈防護，實測 `max_iterations=2000`、深度 `1100` 單路徑與已耗盡深子樹皆零 `RecursionError`。
- **公開 `add_children()` 與共用批次規劃**：新增 `TreeManager.add_children(parent_node_id, candidates, snapshots=None, ranked_top_k=None, probabilities=None) -> Tuple[StateNode, ...]`，與 `expand_node()` 共用 `_build_batch_child_plans()` 驗證與節點計畫建構，同時維持 `add_child()` 與 `expand_node()` 既有簽名與行為 100% 相容。
- **快照識別同步與終止節點分數防護**：`TreeManager.__init__()` 將根節點快照同步為 `(root_id, 0)`，`add_child()`／`add_children()`／`expand_node()` 透過 `dataclasses.replace()` 強制子快照 `(node_id, depth)` 與節點一致；`backpropagate_score()` 禁止對 `terminal` 或 `pruned` 節點呼叫（拋出 `ContractViolation`）。
- **黃金軌跡選路（C3）與匯出契約檢查**：`extract_golden_trajectory()` 僅篩選 `visits > 0`、`status != "pruned"` 且 `terminal_reason != "constraint_violated"` 之子節點，依 `(win_rate, visits, -creation_index)` 最大者向下延伸；`export_search_tree()` 以 `schema_check.assert_valid` 驗證 `search-tree.schema.json`。

## 已驗證／未驗證

- **已驗證**：
  - Beat 1 紅燈證據：`ac_trace.py --red MCTS_S03_1 ... MCTS_S03_7 --phase mcts-engine-p2-p3` → exit `0`（`red-p3.md` 結論：通過）。
  - R2 雙版本測試：`PY_OLD`（Python 3.9.6）與 `PY_NEW`（Python 3.15.2）執行 `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_engine_*.py" -v` → 12/12 `OK`。
  - 完整測試探索：`PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -v` → 155/155 `OK`。
  - R2 架構邊界檢查：`PY_OLD` 與 `PY_NEW` 執行 `PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_arch.py --all` → `PASS`。
  - R2 部分驗收：`ac_trace.py --run --cases MCTS_S03_1 ... MCTS_S03_7 --red-evidence ../mcts-dual-system-records/mcts-engine-p2/red-p3.md`（`--pattern "test_*.py"`）→ exit `3`（`partial-run-p3-r2.md` 結論：通過）。
- **待執行（R2 審查與合併閘門）**：
  - R2 獨立里程碑審計（`audit-m3-r2.md`）與獨立階段程式碼審查（`review-p3-r2.md`）。
  - 審查通過後於整合分支 `feat/mcts-engine-p2` 執行 4.5 squash 合併與 4.6 完整 `ac_trace.py --run` 整合驗證。

## 下一步

1. 對 `d290b09a5397b70382c4f292b384a61d0358c096` 執行 R2 `invoke-auditor.sh` 與 `invoke-reviewer.sh`。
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
- `../mcts-dual-system-records/mcts-engine-p2/partial-run-p3-r2.md`
- `../mcts-dual-system-records/mcts-engine-p2/review-p3-r1.md`
