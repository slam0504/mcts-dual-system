# 交接紀錄：mcts-engine-p2-p7

- **一句話結論**：已完成 M7（`KEVH_L1_ENABLED` 秒級回滾與 Shadow Mode 閘門）R2 修正（`System1CallCounter` 多讀單寫派送圍欄消除競爭並通過回歸實測），雙版本全套測試與架構檢查皆通過且已推送 `feat/mcts-engine-p2-p7`，最新受審候選頂端 SHA 為 `31f2b9eb79965e95962d5f0cd1839f1e2ad0d077`。
- **關鍵事實（最多 5 行）**：
  1. **嚴格檔案邊界與零刪行測試增補**：`git diff --name-status 0074902212739b6e3bc0d8ef2f3803be9dc29731 31f2b9eb79965e95962d5f0cd1839f1e2ad0d077` 僅含 `src/mcts_engine/rollback.py`、`src/mcts_engine/shadow.py`、`tests/test_system1_rollback.py`、`tests/test_system1_shadow.py` 4 個允許檔案；`tests/` 相對 Beat 1 紅燈 `9fae2f50d997d20ec646d48245e6f3ae59ff923d` 為純新增斷言（`263` 增 / `0` 刪，無未登記 `def test_*`）。
  2. **Beat 1 紅燈證據與 trailer 驗證通過**：`verify-trailers.sh --red-commit HEAD --phase mcts-engine-p2-p7` exit `0`；`ac_trace.py --red`（`--pattern "test_*.py"`）於 `9fae2f50d997d20ec646d48245e6f3ae59ff923d` 產出 `../mcts-dual-system-records/mcts-engine-p2/red-p7.md`（結論：通過）。
  3. **`RollbackSwitch` 與 `System1CallCounter` 多讀單寫派送圍欄（C9，R2 修正）**：保留動態 `env` 參照並對 `"0"`／`" 0 "` 或非法值採 `fail-closed` 切為 `l2_only`；`System1CallCounter` 建構期快取底層簽名並以 `threading.Condition` 實作多讀單寫派送圍欄（`_active_dispatches`、`_reader_threads` 防重入死鎖、`_rollback_pending` 防新 reader 插隊），使 `mark_rolled_back()` 立即阻擋新呼叫並同步等待在途回滾前派送排水完成後才返回，確保 `mark_rolled_back()` 返回後底層 `client.system_one(...)` 啟動次數與 `system1_calls_after_rollback` 皆嚴格為 `0`，同時允許多執行緒回滾前真並行。
  4. **`ShadowGate` 與精確分箱 ECE（C9）**：`mode="shadow"` 鎖定 `FIXED_SHADOW_FLAGS`（`shadow_only=True`、`enables_l1_traffic=False`、`decision_applied=False`、`finding_c_permitted=False`）；`ece_max` 夾限 `min(ece_max, 0.05)` 並拒絕負數／`NaN`／`Inf`／`bool`；`compute_ece` 採 `Decimal` 累加等寬 `[0.0, 1.0]` 分箱避免二進位浮點誤差；`can_promote(ece, human_approved)` 須同時滿足 `ece <= ece_max` 與 `human_approved is True`，且不自動改變 `mode` 或旗標。
  5. **雙版本驗證與推送完成**：`/usr/bin/python3`（3.9.6）與 `/opt/homebrew/bin/python3`（3.15.2）執行 M7 專項測試各 6/6 `OK`（含鎖前 `sys.settrace` 交錯、在途派送排水、雙執行緒 `Barrier(2)` 真並行與重入回歸驗證）、全套測試各 182/182 `OK`、commit 後 `scripts/verify_arch.py --all --require-clean-git` 皆 `PASS`，`git status --porcelain --untracked-files=all` 全空且已推送至 `origin/feat/mcts-engine-p2-p7`。

- **目前狀態**：R2 修正完成待複審（分支：`feat/mcts-engine-p2-p7`，最新 SHA：`31f2b9eb79965e95962d5f0cd1839f1e2ad0d077`，R1 審查 `review-p7-r1.md` / 審計 `audit-m7-r1.md` 阻塞項已解除）
- **基準起點**：`mcts-engine-p2-base-v4`（`0074902212739b6e3bc0d8ef2f3803be9dc29731`）
- **相關連結**：規劃書 `mcts-engine-p2-plan-v1`（`docs/plans/mcts-engine-p2.md`） ｜ 票單 `mcts-engine-p2-plan-v1` ｜ 紅燈報告 `../mcts-dual-system-records/mcts-engine-p2/red-p7.md` ｜ 部分驗收 `../mcts-dual-system-records/mcts-engine-p2/partial-run-p7-r1.md`、`../mcts-dual-system-records/mcts-engine-p2/partial-run-p7-r2.md` ｜ R1 審查紀錄 `../mcts-dual-system-records/mcts-engine-p2/review-p7-r1.md`

## 1. 已做的決定
- **`RollbackSwitch` 保留原始 `Mapping` 參照**：不複製傳入之 `env` 字典，確保後續整合於搜尋迭代間動態變更 `env["KEVH_L1_ENABLED"] = "0"` 時於下一次檢查即時生效。
- **`System1CallCounter` 建構期簽名快取與多讀單寫派送圍欄（R2）**：於 `__init__` 預先解析 `_accepts_var_kw` 與 `_accepted_kwarg_names`，在取得 reader 派送許可前於鎖外完成 `forward_kwargs` 過濾；`system_one()` 在 `with self._cond:` 原子檢查未回滾後登記 `_active_dispatches` 與 `_reader_threads[tid]` 並維持 `try ... finally` 釋放；`mark_rolled_back()` 立即設 `_rollback_pending = True` 與 `_rolled_back = True` 阻擋新呼叫並等待 `(self._active_dispatches - own_depth) == 0` 排水完成才返回，同時以 `own_depth` 避免底層重入自死鎖。
- **`compute_ece` 採 `Decimal` 精確累加**：避免二進位浮點數減法誤差（如 `0.85 - 0.8 = 0.050000000000000044 > 0.05`）誤判邊界校準樣本。

## 2. 已驗證／未驗證
- **已驗證**：
  - Beat 1 紅燈 trailer：`bash /Users/eason/playground/workflow/git-branch-workflow/skill/scripts/verify-trailers.sh --red-commit HEAD --phase mcts-engine-p2-p7 --workdir /Users/eason/playground/mcts-dual-system-p7` → `OK`（紅燈 SHA：`9fae2f50d997d20ec646d48245e6f3ae59ff923d`，為目前 `HEAD` 祖先）
  - Beat 1 紅燈證據：`ac_trace.py --red MCTS_S07_1..MCTS_S07_6 --phase mcts-engine-p2-p7 ... --pattern "test_*.py" --report ../mcts-dual-system-records/mcts-engine-p2/red-p7.md` → exit `0`（結論：通過）
  - Python 3.9.6（`/usr/bin/python3`）：
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /usr/bin/python3 -m unittest discover -s tests -p "test_system1_rollback.py" -v` → 3/3 `OK`（與 `31f2b9eb79965e95962d5f0cd1839f1e2ad0d077` 相同程式內容）
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /usr/bin/python3 -m unittest discover -s tests -p "test_system1_shadow.py" -v` → 3/3 `OK`（與 `31f2b9eb79965e95962d5f0cd1839f1e2ad0d077` 相同程式內容）
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /usr/bin/python3 -m unittest discover -s tests -v` → 182/182 `OK`（與 `31f2b9eb79965e95962d5f0cd1839f1e2ad0d077` 相同程式內容）
    - `PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3 scripts/verify_arch.py --all --require-clean-git` → `PASS`（受測 SHA：`31f2b9eb79965e95962d5f0cd1839f1e2ad0d077`）
  - Python 3.15.2（`/opt/homebrew/bin/python3`）：
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /opt/homebrew/bin/python3 -m unittest discover -s tests -p "test_system1_rollback.py" -v` → 3/3 `OK`（與 `31f2b9eb79965e95962d5f0cd1839f1e2ad0d077` 相同程式內容）
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /opt/homebrew/bin/python3 -m unittest discover -s tests -p "test_system1_shadow.py" -v` → 3/3 `OK`（與 `31f2b9eb79965e95962d5f0cd1839f1e2ad0d077` 相同程式內容）
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /opt/homebrew/bin/python3 -m unittest discover -s tests -v` → 182/182 `OK`（與 `31f2b9eb79965e95962d5f0cd1839f1e2ad0d077` 相同程式內容）
    - `PYTHONDONTWRITEBYTECODE=1 /opt/homebrew/bin/python3 scripts/verify_arch.py --all --require-clean-git` → `PASS`（受測 SHA：`31f2b9eb79965e95962d5f0cd1839f1e2ad0d077`）
- **未驗證**：
  - M9 完整決策引擎整合回滾（待 M9 與 `DecisionEngine` 串接後以整合測試驗證）。

## 3. 下一步
1. 整合者對 `feat/mcts-engine-p2-p7`（R2 受審 SHA `31f2b9eb79965e95962d5f0cd1839f1e2ad0d077`，基準 `0074902212739b6e3bc0d8ef2f3803be9dc29731`）啟動 R2 獨立唯讀審查與 `ac_trace.py --run` 驗收。
2. 審查通過後提交 `mcts-dual-system-records` 紀錄分支，再依 `git-branch-workflow` 4.5／4.6 合併至 `feat/mcts-engine-p2` 並執行整合驗證。

## 4. 環境設定（嚴禁寫入密碼或 Token）
- 執行所有 Python 指令時必須設定 `PYTHONDONTWRITEBYTECODE=1`（勿用 `-B` 代替）並帶 `PYTHONPATH=src`。
- 雙版本直譯器：`/usr/bin/python3`（3.9.6）與 `/opt/homebrew/bin/python3`（3.15.2）。
