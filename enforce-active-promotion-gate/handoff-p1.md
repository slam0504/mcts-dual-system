# Handoff: enforce-active-promotion-gate-p1

## 基本狀態
- **階段分支**：`feat/enforce-active-promotion-gate-p1`（已推送至 `origin`）
- **Worktree 路徑**：`/Users/eason/playground/mcts-dual-system-p1`
- **基準 SHA（`enforce-active-promotion-gate-base-v1`）**：`3814fc709ca33b5eba10987230e9173dbfb76539`
- **受審 SHA（HEAD）**：`8e51df1efdc5772965f102cdedcf5a4fa3884732`
- **狀態**：已完成 TDD 紅燈驗證、實作與全量驗收，工作樹乾淨並推送，待獨立審查

## 規劃書依據
- **規劃書**：`/Users/eason/playground/mcts-dual-system-records/enforce-active-promotion-gate/plan.md`（`enforce-active-promotion-gate-plan-v1`）

## 變更檔案（僅限允許清單 4 檔）
1. `src/mcts_engine/shadow.py`：新增 `ShadowGate.assert_active_promotion(self, report: Any) -> None`，在 `active` 模式 fail-closed 檢查 `sample_count`（非 bool `int >= 1`）、`human_approved is True`、`can_promote(ece, human_approved=True)`、以及選填 `can_promote`/`recommendation` 防竄改欄位；`shadow`/`l2_only` 模式直接放行。
2. `src/mcts_engine/engine.py`：`DecisionEngine.__init__` 新增選填關鍵字參數 `promotion_report: Optional[Any] = None` 與 `require_promotion_gate: bool = False`，於 `active` 模式且（`require_promotion_gate` 為 `True` 或 `promotion_report is not None`）時呼叫 `shadow_gate.assert_active_promotion(promotion_report)`。
3. `src/mcts_engine/__main__.py`：`run` 子命令新增 `--promotion-report <path>`，以 `_load_promotion_report` 嚴格讀取 UTF-8 非 symlink JSON object（支援頂層欄位或 `calibrate` 輸出之 `report` 包裝鍵），並在 `cfg.shadow_mode.mode == "active"` 時強制以 `promotion_report=loaded_report, require_promotion_gate=True` 建構 `DecisionEngine`（缺檔、壞檔、未過閘門一律拋出 `ContractViolation` 並以 exit `1` 退出）。
4. `tests/test_p3_promotion_gate.py`：新增 6 項測試函式（含子測試）覆蓋 `ShadowGate.assert_active_promotion`、`DecisionEngine` 閘門契約與 CLI `run` 子命令。

## 實測驗證結果（at `8e51df1efdc5772965f102cdedcf5a4fa3884732`）
- 紅燈前測：`PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest tests/test_p3_promotion_gate.py -v` → exit `1`（1 failure, 33 errors）
- 新增閘門測試：`PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest tests/test_p3_promotion_gate.py -v` → exit `0`（6 tests OK）
- 全量單元測試：`PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -v` → exit `0`（317 tests OK）
- 架構與邊界驗證：`PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_arch.py --all` → exit `0`（PASS）
- Trailer 檢查：`git interpret-trailers --parse` 確認含 `Refs: enforce-active-promotion-gate-plan-v1` 與 `Phase: enforce-active-promotion-gate-p1`
