# Handoff: enforce-active-promotion-gate-p1

## 基本狀態
- **階段分支**：`feat/enforce-active-promotion-gate-p1`（已推送至 `origin`）
- **Worktree 路徑**：`/Users/eason/playground/mcts-dual-system-p1`
- **基準 SHA（`enforce-active-promotion-gate-base-v1`）**：`3814fc709ca33b5eba10987230e9173dbfb76539`
- **受審 SHA（HEAD，R3）**：`239b9ecf31b4ff73eb3cdd88a4f21325a272245c`（前輪 R2：`98bb0a1184a4dc5f758244f2b839e12cddb41c56`；R1：`8e51df1efdc5772965f102cdedcf5a4fa3884732`）
- **狀態**：已完成 R2 阻塞項修正、指定驗收與推送，工作樹乾淨，待獨立覆審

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

## R2 修正與實測驗證結果（at `98bb0a1184a4dc5f758244f2b839e12cddb41c56`）
- **修正內容**：
  1. `src/mcts_engine/shadow.py`：`ShadowGate.can_promote()` 將 `float(ece)` 的 `OverflowError` / `ValueError` / `TypeError` 統一轉拋為 `ContractViolation`（連帶覆蓋 `ShadowGate.assert_active_promotion()` 呼叫路徑）。
  2. `tests/test_p3_promotion_gate.py`：補上 `ece = 10**400`、`ece = -10**400`、`Decimal("sNaN")`、`Decimal("1e1000")` 對 `ShadowGate.can_promote()`、`ShadowGate.assert_active_promotion()` 及 `DecisionEngine(..., require_promotion_gate=True)` 的回歸測試（斷言拋出 `ContractViolation`）。
- **實測結果**：
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest tests/test_p3_promotion_gate.py -v` → exit `0`（8 tests OK）
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -v` → exit `0`（319 tests OK）
  - `PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_arch.py --all` → exit `0`（PASS）
  - `git diff --check` → exit `0`；`git interpret-trailers --parse` 含 `Refs: enforce-active-promotion-gate-plan-v1` 與 `Phase: enforce-active-promotion-gate-p1`；`git ls-remote origin refs/heads/feat/enforce-active-promotion-gate-p1` 為 `98bb0a1184a4dc5f758244f2b839e12cddb41c56`

## R3 修正與實測驗證結果（at `239b9ecf31b4ff73eb3cdd88a4f21325a272245c`）
- **修正內容**：
  1. `src/mcts_engine/shadow.py`：新增 `_safe_repr(value: Any) -> str`（嘗試 `repr(value)`，若觸發 `Exception` 則回傳 `f"<{type(value).__name__}>"`），將 `ShadowGate.can_promote()` 與 `ShadowGate.assert_active_promotion()` 中格式化 `ece`／欄位值的 `{...!r}` 改用 `_safe_repr(...)`，避免 `ece = 10**5000` 等超長整數於錯誤訊息格式化時再次拋出 `ValueError: Exceeds the limit (4300 digits)`。
  2. `tests/test_p3_promotion_gate.py`：於 `ShadowGatePromotionTests.test_active_mode_rejects_overflow_and_signaling_nan_ece_as_contract_violation` 與 `DecisionEnginePromotionGateTests.test_active_engine_rejects_overflow_ece_as_contract_violation` 補上 `10**5000`（及 `-10**5000`）回歸測試，斷言皆拋出 `ContractViolation`。
- **實測結果（`/opt/homebrew/bin/python3` 3.15.2）**：
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /opt/homebrew/bin/python3 -B -m unittest tests/test_p3_promotion_gate.py tests/test_p3_calibration.py tests/test_engine_decision.py -v` → exit `0`（16 tests OK）
  - `PYTHONDONTWRITEBYTECODE=1 /opt/homebrew/bin/python3 -B scripts/verify_arch.py --all` → exit `0`（PASS）
  - `ShadowGate("active", ece_max=0.04).assert_active_promotion({"sample_count": 1, "human_approved": True, "ece": 10**5000})` → 拋出 `ContractViolation: ece must be finite and within [0.0, 1.0], got <int>`
  - `git diff --check` → exit `0`；`git interpret-trailers --parse` 含 `Refs: enforce-active-promotion-gate-plan-v1` 與 `Phase: enforce-active-promotion-gate-p1`；`git ls-remote origin refs/heads/feat/enforce-active-promotion-gate-p1` 為 `239b9ecf31b4ff73eb3cdd88a4f21325a272245c`；工作樹乾淨（`git status --porcelain --untracked-files=all` 無輸出）
