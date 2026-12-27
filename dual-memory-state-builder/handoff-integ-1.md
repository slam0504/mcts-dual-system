# Handoff: dual-memory-state-builder-integ-1 (Round 2)

## 基本狀態
- **修正分支**：`fix/dual-memory-state-builder-integ-1`（已推送至 `origin`）
- **Worktree 路徑**：`/Users/eason/playground/mcts-dual-system-fix1`
- **基準 SHA（`feat/dual-memory-state-builder`）**：`311164bb4edb025694e854a383d95bc2d8c838a3`
- **受審 SHA（HEAD）**：`c4d7c7ad6035e6e2ca58650cc793910c4cab15de`
- **規劃書與審計依據**：
  - `dual-memory-state-builder-plan-v1`（`/Users/eason/playground/mcts-dual-system-records/dual-memory-state-builder/milestones.md`）
  - `/Users/eason/playground/mcts-dual-system-records/dual-memory-state-builder/review-integ-1-r1.md`

## 本輪（r2）修正摘要
1. **[阻塞 B1]** `src/mcts_engine/memory_bridge.py`：於 `_validate_config_paths` 與 `_build_ac_subprocess_env` 拒絕 `ac_root` 包含 `os.pathsep`、`":"`、`";"` 與 `"\x00"`，防止透過 `PYTHONPATH` 分隔符（如 `safe:../other-repo`）注入額外搜尋路徑；違規立即拋出 `ContractViolation` 且不呼叫 runner。
2. **回歸測試**：於 `tests/test_memory_bridge.py` 與 `tests/test_memory_cli.py` 補上 `safe:../other-repo`、`safe;../other-repo`、`os.pathsep`、`"\x00"` 回歸案例（涵蓋直接設定、`WORKFLOW_AC_ROOT`、`--ac-root` 與兩種 `require_memory` 設定）。
3. **[建議] 範圍描述**：本輪僅異動 `src/mcts_engine/memory_bridge.py`、`tests/test_memory_bridge.py`、`tests/test_memory_cli.py`（既有測試案例與斷言未刪改，另新增回歸案例）。

## 實測驗證結果（at `c4d7c7ad6035e6e2ca58650cc793910c4cab15de`）
- `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest tests.test_memory_bridge tests.test_memory_bridge_subprocess tests.test_memory_cli tests.test_p3_cli -v` → exit `0`（24 tests OK）
- `PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_arch.py --all` → exit `0`（PASS）
- `! git grep -nE 'shell\s*=\s*True' -- src tests` → exit `0`
- Trailer 檢查：兩筆 commit（`510d38a`、`c4d7c7a`）皆含 `Refs: dual-memory-state-builder-plan-v1` 與 `Phase: dual-memory-state-builder-integ-1`

## 未驗證項目與原因
- 全套 `unittest discover -s tests` 耗時約 22 分鐘（`test_bdd_trace.py` 變異測試），未於本次短修正重跑；未修改任何禁止檔案或既有測試斷言。
