# Plan: enforce-active-promotion-gate

- **Topic**: `enforce-active-promotion-gate`
- **Base**: `origin/main` (`3814fc7`)
- **目標**：將 `ShadowGate.can_promote()`（校準達標 `ece <= ece_max` 且 `human_approved=True`）綁定為 `mcts_engine` 進入 `active` 執行期的強制閘門（fail-closed），消除「校準報告僅為建議、執行期未強制核驗」的 Wave 2 安全缺口。
- **範圍（單一階段 `p1`）**：
  - 允許修改檔案：
    - `src/mcts_engine/shadow.py`
    - `src/mcts_engine/engine.py`
    - `src/mcts_engine/__main__.py`
    - `tests/test_p3_promotion_gate.py`（新增）
  - 禁止修改檔案：`schemas/**`、`docs/**`、`README.md`、既有測試檔（不可刪改既有斷言）。
- **設計契約**：
  1. `ShadowGate.assert_active_promotion(report)`（`src/mcts_engine/shadow.py`）：
     - 若 `self._mode != "active"` 直接回傳（不影響 `shadow` / `l2_only`）。
     - 驗證 `report` 非 `None`（支援 `Mapping` 或含 `ece`/`human_approved`/`sample_count`/`can_promote`/`recommendation` 屬性之物件，例如 `CalibrationReport`）。
     - 強制檢查：`sample_count` 為整數且 `>= 1`、`human_approved is True`、`ece` 為有限數且 `self.can_promote(ece, human_approved=True)` 為 `True`；若欄位含 `can_promote` 則須為 `True`，若含 `recommendation` 則須為 `"promote"`（防竄改）。
     - 任一條件不符即拋出 `ContractViolation`（fail-closed）。
  2. `DecisionEngine.__init__`（`src/mcts_engine/engine.py`）：
     - 新增選填參數 `promotion_report: Optional[Any] = None` 與 `require_promotion_gate: bool = False`。
     - 當 `valid_cfg.shadow_mode.mode == MODE_ACTIVE` 且（`require_promotion_gate=True` 或 `promotion_report is not None`）時，必呼叫 `shadow_gate.assert_active_promotion(promotion_report)`（失敗即拋出 `ContractViolation`）。
  3. CLI `python -m mcts_engine run`（`src/mcts_engine/__main__.py`）：
     - 新增 `--promotion-report <path>` 選填旗標。
     - 載入 `engine-config` 後，若 `cfg.shadow_mode.mode == "active"`，強制以 `require_promotion_gate=True` 建構 `DecisionEngine`；若未傳 `--promotion-report`、檔案不存在／非合法 JSON 或未通過 `assert_active_promotion()`，一律 fail-closed（exit `1`）。
- **自動化驗收指令**：
  - `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest tests/test_p3_promotion_gate.py -v`
  - `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v`
  - `PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_arch.py --all`
