# 交接紀錄：mcts-engine-p2-p7

- **一句話結論**：已完成 M7（`KEVH_L1_ENABLED` 秒級回滾與 Shadow Mode 閘門）R3 修正（消除 `system_one` 派送前單行呼叫空窗、`poll_rollback()` 與 `mark_rolled_back()` 共用帶逾時上限之在途排水、並以 `_acknowledged_reentrant` 消除多執行緒同時重入死鎖），雙版本全套測試與架構檢查皆通過且已推送 `feat/mcts-engine-p2-p7`，最新受審候選頂端 SHA 為 `1e455ef295a64533cd6929b3438013deadb53ef3`。
- **關鍵事實（最多 5 行）**：
  1. **嚴格檔案邊界與零刪行測試增補**：`git diff --name-status 0074902212739b6e3bc0d8ef2f3803be9dc29731 1e455ef295a64533cd6929b3438013deadb53ef3` 僅含 `src/mcts_engine/rollback.py`、`src/mcts_engine/shadow.py`、`tests/test_system1_rollback.py`、`tests/test_system1_shadow.py` 4 個允許檔案；`tests/` 相對紅燈 `9fae2f50d997d20ec646d48245e6f3ae59ff923d`（`685` 增 / `0` 刪）與 R2 `31f2b9eb79965e95962d5f0cd1839f1e2ad0d077`（`422` 增 / `0` 刪）皆為純新增斷言，無未登記 `def test_*`。
  2. **Beat 1 紅燈證據與祖先鏈保留**：`9fae2f50d997d20ec646d48245e6f3ae59ff923d`、`7607c9a`、`31f2b9eb79965e95962d5f0cd1839f1e2ad0d077` 皆保持為 `HEAD` 祖先；`ac_trace.py --red` 於 `9fae2f50d997d20ec646d48245e6f3ae59ff923d` 產出 `../mcts-dual-system-records/mcts-engine-p2/red-p7.md`（結論：通過）。
  3. **`System1CallCounter` 單行派送、環境變數／手動統一排水與多執行緒重入無死鎖（C9，R3 修正）**：`system_one()` 以單行 `return fn(state, questions, **self._enter_dispatch(tid, call_kwargs, entered))` 消除取得許可後進入 `client.system_one` 前的 `'line'` trace 空窗；`poll_rollback()` 與 `mark_rolled_back()` 共用 `_drain_for_rollback_locked(tid)`（含 `_draining_writers` 封鎖新進派送及選填 `drain_timeout=5.0` 上限，而 `@property is_rolled_back` 維持非阻塞狀態查詢），並以 `_acknowledged_reentrant` 記錄所有重入確認回滾之在途執行緒深度（於 `_exit_dispatch` 依剩餘深度夾限／清除），確保 `poll_rollback()`／`mark_rolled_back()` 返回後底層新啟動呼叫數恆為 `0` 且多執行緒 `Barrier(2)` 同時重入絕不互相等待死鎖。
  4. **`ShadowGate` 與精確分箱 ECE（C9）**：`mode="shadow"` 鎖定 `FIXED_SHADOW_FLAGS`（`shadow_only=True`、`enables_l1_traffic=False`、`decision_applied=False`、`finding_c_permitted=False`）；`ece_max` 夾限 `min(ece_max, 0.05)` 並拒絕負數／`NaN`／`Inf`／`bool`；`compute_ece` 採 `Decimal` 累加等寬 `[0.0, 1.0]` 分箱；`can_promote(ece, human_approved)` 須同時滿足 `ece <= ece_max` 與 `human_approved is True`，且不自動改變 `mode` 或旗標。
  5. **雙版本驗證與推送完成**：Python 3.9.6 與 Python 3.15.2 執行 M7 專項測試各 6/6 `OK`（含 `system_one` 派送行與 `_enter_dispatch` `'return'` 之 `KEVH_L1_ENABLED=0` + `poll_rollback()` 交錯、雙執行緒雙道 `Barrier(2)` 同時重入 `mark_rolled_back()`／`poll_rollback()` 及 `drain_timeout` 上限回歸驗證）、全套測試各 182/182 `OK`、commit 後 `scripts/verify_arch.py --all --require-clean-git` 皆 `PASS`，工作樹全空且已推送至 `origin/feat/mcts-engine-p2-p7`。

- **目前狀態**：R3 修正完成待複審（分支：`feat/mcts-engine-p2-p7`，最新 SHA：`1e455ef295a64533cd6929b3438013deadb53ef3`，R2 審查 `review-p7-r2.md` 兩項阻塞與審計領域提醒已全數解除）
- **基準起點**：`mcts-engine-p2-base-v4`（`0074902212739b6e3bc0d8ef2f3803be9dc29731`）
- **相關連結**：規劃書 `mcts-engine-p2-plan-v1`（`docs/plans/mcts-engine-p2.md`） ｜ 票單 `mcts-engine-p2-plan-v1` ｜ 紅燈報告 `../mcts-dual-system-records/mcts-engine-p2/red-p7.md` ｜ 部分驗收 `../mcts-dual-system-records/mcts-engine-p2/partial-run-p7-r1.md`、`../mcts-dual-system-records/mcts-engine-p2/partial-run-p7-r2.md`、`../mcts-dual-system-records/mcts-engine-p2/partial-run-p7-r3.md` ｜ 審查紀錄 `../mcts-dual-system-records/mcts-engine-p2/review-p7-r1.md`、`../mcts-dual-system-records/mcts-engine-p2/review-p7-r2.md`

## 1. 已做的決定
- **`RollbackSwitch` 保留原始 `Mapping` 參照**：不複製傳入之 `env` 字典，確保後續整合於搜尋迭代間動態變更 `env["KEVH_L1_ENABLED"] = "0"` 時於下一次檢查即時生效。
- **`System1CallCounter` 單行派送、統一排水與跨執行緒重入確認（R3）**：於鎖外預先組裝 `call_kwargs`，在 `system_one()` 的 `try:` 內以單一物理行 `return fn(state, questions, **self._enter_dispatch(tid, call_kwargs, entered))` 搭配 `finally: self._exit_dispatch(tid, entered)` 消除派送前 `'line'` 空窗與同執行緒失敗呼叫誤扣深度；`poll_rollback()` 與 `mark_rolled_back()` 共用 `_drain_for_rollback_locked(tid)`（以 `_draining_writers` 在排水期間封鎖新進 reader，並支援 `drain_timeout: Optional[float] = 5.0` 防範卡住的底層 client 無限期阻塞主執行緒；`@property is_rolled_back` 則維持非阻塞狀態查詢）；對在途重入呼叫者（`own_depth > 0`），以 `_acknowledged_reentrant[tid] = own_depth` 登記並通知等待者，僅等待尚未確認回滾之其餘在途派送 `(self._active_dispatches - sum(self._acknowledged_reentrant.values())) == 0`，且於外層 `_exit_dispatch` 才隨剩餘深度夾限或移除確認紀錄，徹底消除多執行緒同時重入 `mark_rolled_back()`／`poll_rollback()` 之互相等待死鎖。
- **`compute_ece` 採 `Decimal` 精確累加**：避免二進位浮點數減法誤差（如 `0.85 - 0.8 = 0.050000000000000044 > 0.05`）誤判邊界校準樣本。

## 2. 已驗證／未驗證
- **已驗證**：
  - Beat 1 紅燈 trailer：`verify-trailers.sh --red-commit 9fae2f50d997d20ec646d48245e6f3ae59ff923d --phase mcts-engine-p2-p7` → `OK`（紅燈 SHA：`9fae2f50d997d20ec646d48245e6f3ae59ff923d`，為目前 `HEAD` 祖先）
  - Beat 1 紅燈證據：`ac_trace.py --red MCTS_S07_1..MCTS_S07_6 --phase mcts-engine-p2-p7 ... --pattern "test_*.py" --report ../mcts-dual-system-records/mcts-engine-p2/red-p7.md` → exit `0`（結論：通過）
  - Python 3.9.6：
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_system1_rollback.py" -v` → 3/3 `OK`（與 `1e455ef295a64533cd6929b3438013deadb53ef3` 相同程式內容）
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_system1_shadow.py" -v` → 3/3 `OK`（與 `1e455ef295a64533cd6929b3438013deadb53ef3` 相同程式內容）
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -v` → 182/182 `OK`（與 `1e455ef295a64533cd6929b3438013deadb53ef3` 相同程式內容）
    - `PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_arch.py --all --require-clean-git` → `PASS`（受測 SHA：`1e455ef295a64533cd6929b3438013deadb53ef3`）
  - Python 3.15.2：
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_system1_rollback.py" -v` → 3/3 `OK`（與 `1e455ef295a64533cd6929b3438013deadb53ef3` 相同程式內容）
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_system1_shadow.py" -v` → 3/3 `OK`（與 `1e455ef295a64533cd6929b3438013deadb53ef3` 相同程式內容）
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -v` → 182/182 `OK`（與 `1e455ef295a64533cd6929b3438013deadb53ef3` 相同程式內容）
    - `PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_arch.py --all --require-clean-git` → `PASS`（受測 SHA：`1e455ef295a64533cd6929b3438013deadb53ef3`）
- **未驗證**：
  - M9 完整決策引擎整合回滾（待 M9 與 `DecisionEngine` 串接後以整合測試驗證）。

## 3. 下一步
1. 整合者對 `feat/mcts-engine-p2-p7`（R3 受審 SHA `1e455ef295a64533cd6929b3438013deadb53ef3`，基準 `0074902212739b6e3bc0d8ef2f3803be9dc29731`）啟動 R3 獨立唯讀審查與 `ac_trace.py --run` 驗收。
2. 審查通過後提交 `mcts-dual-system-records` 紀錄分支，再依 `git-branch-workflow` 4.5／4.6 合併至 `feat/mcts-engine-p2` 並執行整合驗證。

## 4. 環境設定（嚴禁寫入密碼或 Token）
- 執行所有 Python 指令時必須設定 `PYTHONDONTWRITEBYTECODE=1`（勿用 `-B` 代替）並帶 `PYTHONPATH=src`。
- 雙版本直譯器：系統 Python 3.9.6 與 Homebrew Python 3.15.2。
