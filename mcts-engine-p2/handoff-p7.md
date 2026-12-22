# 交接紀錄：mcts-engine-p2-p7

- **一句話結論**：已完成 M7（`KEVH_L1_ENABLED` 秒級回滾與 Shadow Mode 閘門）R7 修正（以 `git merge` 同步整合分支 C9 邊界澄清基準 `a1771213c5cb165c9c5cf55129edb886bb42ea4e`，於消耗單次 `tuple_iterator` 許可前透過無剖析事件之 `_GcPreFlush` 預先排空待處理循環 GC，並將標準與具名 `timeout` 呼叫升級為單行 `True in permit_iter` + `CALL_FUNCTION_KW` 零容器配置快速路徑，消除許可消耗後容器配置觸發 `gc.callbacks` 之回滾空窗，補齊 GC 壓力回歸測試並對齊 C9 更正保證陳述），雙版本 M7 專項測試、語法檢查與架構檢查皆通過且已推送 `feat/mcts-engine-p2-p7`，最新受審候選頂端 SHA 為 `189683698173fefba0dfd56f494fb7d3984349b4`。
- **關鍵事實（最多 5 行）**：
  1. **嚴格檔案邊界與零刪行測試增補**：`git diff --name-status a1771213c5cb165c9c5cf55129edb886bb42ea4e 189683698173fefba0dfd56f494fb7d3984349b4` 僅含 `src/mcts_engine/rollback.py`、`src/mcts_engine/shadow.py`、`tests/test_system1_rollback.py`、`tests/test_system1_shadow.py` 4 個允許檔案；`tests/` 相對紅燈 `9fae2f50d997d20ec646d48245e6f3ae59ff923d`（`1869` 增 / `0` 刪）與 R6 `49634018108fb7d7b206e361938688014cb6f75c`（`271` 增 / `0` 刪）皆為純新增斷言，無未登記 `def test_*`。
  2. **Beat 1 紅燈證據與完整祖先鏈保留**：`a1771213c5cb165c9c5cf55129edb886bb42ea4e`、`1f9dea2224a3a53217144af10aa8937f0e8ca452`、`9fae2f50d997d20ec646d48245e6f3ae59ff923d`、`7607c9abd40827bb432dc5a970bfcde31db10d4c`、`31f2b9eb79965e95962d5f0cd1839f1e2ad0d077`、`1e455ef295a64533cd6929b3438013deadb53ef3`、`d095cda67669119e0b7f11409d3a85178e4bc6a6`、`573ef32a469470e39694879ea3412614220de660`、`49634018108fb7d7b206e361938688014cb6f75c` 皆保持為 `HEAD` 祖先；`ac_trace.py --red` 於 `9fae2f50d997d20ec646d48245e6f3ae59ff923d` 產出 `../mcts-dual-system-records/mcts-engine-p2/red-p7.md`（結論：通過）。
  3. **`System1CallCounter` 零容器配置快速路徑與 C9 併發保證邊界對齊（R7 修正）**：保留 R6 `_normalize_exact_kwarg_key` 關鍵字原生 `str` 預先正規化，並於 `_enter_dispatch()` 返回後、消耗單次 `tuple_iterator` 許可前透過無 `__init__` 之 `_GcPreFlush` 預先排空待處理循環 GC，再對標準與具名 `timeout` 呼叫以單行 `True in permit_iter`（C `tp_iternext`）搭配 `CALL_FUNCTION_KW` 消除許可消耗後之 `list`／`tuple`／`dict` 容器配置；依規劃書 C9（`a177121`），併發回滾保證涵蓋作業系統執行緒排程以及單次許可消耗前之標準 `sys.settrace`／`sys.setprofile` 交錯與關鍵字原生 `str` 正規化，排除於許可消耗後至底層 `system_one` 首條指令前透過 `frame.f_trace_opcodes = True`、變更 GC 門檻或註冊 `gc.callbacks`、`__del__`／`weakref`、`sys.addaudithook`、非同步 `signal` 或竄改底層可呼叫物件屬性／描述器／`__kwdefaults__` 在 CPython `CALL` 內部建置 frame／參數字典期間將執行緒人工阻塞超過 `drain_timeout` 之情境。
  4. **`ShadowGate` 與精確分箱 ECE（C9）**：`mode="shadow"` 鎖定 `FIXED_SHADOW_FLAGS`（`shadow_only=True`、`enables_l1_traffic=False`、`decision_applied=False`、`finding_c_permitted=False`）；`ece_max` 夾限 `min(ece_max, 0.05)` 並拒絕負數／`NaN`／`Inf`／`bool`；`compute_ece` 採 `Decimal` 累加等寬 `[0.0, 1.0]` 分箱；`can_promote(ece, human_approved)` 須同時滿足 `ece <= ece_max` 與 `human_approved is True`，且不自動改變 `mode` 或旗標。
  5. **雙版本精準驗證與推送完成**：Python 3.9.6 與 Python 3.15.2 執行 M7 專項測試各 6/6 `OK`（含 `review-p7-r6.md` 同款 `gc.callbacks` + `gc.set_threshold(1, 1, 1)` 壓力探針於標準與具名 `timeout` client 皆 `failures == [0, 0, 0]`）、`test_engine_pysyntax.py` 各 1/1 `OK`、commit 後 `scripts/verify_arch.py --all --require-clean-git` 皆 `PASS`，工作樹全空且已推送至 `origin/feat/mcts-engine-p2-p7`（全套 182 項回歸由整合者 `pre-audit.sh` 接著驗證）。

- **目前狀態**：R7 修正完成待複審（分支：`feat/mcts-engine-p2-p7`，最新 SHA：`189683698173fefba0dfd56f494fb7d3984349b4`，R6 審查 `review-p7-r6.md` 唯一阻塞已解除）
- **基準起點**：`origin/feat/mcts-engine-p2`（`a1771213c5cb165c9c5cf55129edb886bb42ea4e`）
- **相關連結**：規劃書 `mcts-engine-p2-plan-v1`（`docs/plans/mcts-engine-p2.md`） ｜ 票單 `mcts-engine-p2-plan-v1` ｜ 紅燈報告 `../mcts-dual-system-records/mcts-engine-p2/red-p7.md` ｜ 部分驗收 `../mcts-dual-system-records/mcts-engine-p2/partial-run-p7-r1.md`、`../mcts-dual-system-records/mcts-engine-p2/partial-run-p7-r2.md`、`../mcts-dual-system-records/mcts-engine-p2/partial-run-p7-r3.md`、`../mcts-dual-system-records/mcts-engine-p2/partial-run-p7-r4.md`、`../mcts-dual-system-records/mcts-engine-p2/partial-run-p7-r5.md`、`../mcts-dual-system-records/mcts-engine-p2/partial-run-p7-r6.md`、`../mcts-dual-system-records/mcts-engine-p2/partial-run-p7-r7.md` ｜ 審查紀錄 `../mcts-dual-system-records/mcts-engine-p2/review-p7-r1.md`、`../mcts-dual-system-records/mcts-engine-p2/review-p7-r2.md`、`../mcts-dual-system-records/mcts-engine-p2/review-p7-r3.md`、`../mcts-dual-system-records/mcts-engine-p2/review-p7-r4.md`、`../mcts-dual-system-records/mcts-engine-p2/review-p7-r5.md`、`../mcts-dual-system-records/mcts-engine-p2/review-p7-r6.md`

## 1. 已做的決定
- **`RollbackSwitch` 保留原始 `Mapping` 參照**：不複製傳入之 `env` 字典，確保後續整合於搜尋迭代間動態變更 `env["KEVH_L1_ENABLED"] = "0"` 時於下一次檢查即時生效。
- **`System1CallCounter` 關鍵字預先正規化、許可前 `_GcPreFlush` 排空、零容器配置 `CALL_FUNCTION_KW` 快速路徑與逾時撤銷（R7，精準對齊規劃書 C9 `a177121`）**：
  - 於進入 `_enter_dispatch()` 前先取得 `fn = self._client.system_one`（比對快取函式目標，若被動態替換或為動態 property 則即時重新檢視簽章），並透過 `_normalize_exact_kwarg_key` 以純 C 層 `str.__getitem__(raw_key, slice(None))` 與 `sys.intern(...)` 將所有傳入關鍵字正規化為內駐原生 `str`（不觸發子類別 `__str__`、`__getitem__`、`__hash__` 或 `__eq__`，且對偽造 `__eq__` 偷渡之重複／保留關鍵字於派送前立即拋出 `TypeError`），同時依過濾後額外關鍵字決定 `dispatch_kind`（`0`：無額外關鍵字；`1`：單一具名 `timeout`；`2`：其他額外關鍵字組合）。
  - 於 `_enter_dispatch()` 鎖內建立單次許可 `permit_iter: Iterator[bool] = iter((True,))`（以單調遞增序號 `_next_permit_seq` 登記於 `_unstarted_permits`）。在 `_enter_dispatch()` 返回後、消耗 `permit_iter` **之前**，先以無 `__init__` 之空類別 `_GcPreFlush` 預先排空待處理循環 GC（若此刻觸發 `gc.callbacks`，`permit_iter` 仍未消耗而可被完整撤銷，且不產生額外 `sys.settrace`／`sys.setprofile` 事件），再由同一物理行 `True in permit_iter`（C 層 `tp_iternext`）消耗單次許可，並於 `dispatch_kind` 為 `0` 與 `1` 時直接以 `CALL_FUNCTION_KW` 呼叫底層 `fn(...)`，消除許可消耗後建立 `list`／`tuple`／`dict` 容器所造成之循環 GC 配置空窗。
  - `poll_rollback()` 與 `mark_rolled_back()` 共用 `_drain_for_rollback_locked(tid)`：在 `drain_timeout` 內等待回滾前已放行之在途派送正常排空（並以 `_acknowledged_reentrant` 避免多執行緒同時重入死鎖）；一旦排水結束或 `drain_timeout` 屆滿返回前，立即呼叫 `_revoke_unstarted_permits_locked()` 以 `next(permit_iter, False)` 原子排空並撤銷所有尚未消耗許可之派送（無活動排水者時 `is_rolled_back` 與 `_enter_dispatch` 觀察到回滾亦同步撤銷），且 `_exit_dispatch()` 恆清理 `_unstarted_permits` 維持 $O(1)$ 零殘留。依規劃書 C9（`a1771213c5cb165c9c5cf55129edb886bb42ea4e`）明定之執行期併發邊界，本元件保證涵蓋作業系統執行緒排程以及在單次許可（`tuple_iterator`）被消耗前之標準追蹤／剖析交錯（含 `_enter_dispatch` 返回前與返回當下之 `sys.settrace` `call`／`line`／`return` 及 `sys.setprofile` `call`／`return`／`c_call`／`c_return`，並於派送前完成關鍵字原生 `str` 正規化）；於單次許可消耗後至底層 `KevClientProtocol.system_one` 首條指令執行前，透過直譯器除錯或全域執行期回呼機制（如 `frame.f_trace_opcodes = True`、變更 GC 門檻或註冊 `gc.callbacks`、物件終結器 `__del__`／`weakref` 回呼、`sys.addaudithook`、非同步 `signal` 處理器，或竄改底層可呼叫物件屬性／描述器／`__kwdefaults__`）在 CPython `CALL` 內部建置 frame／參數字典期間將執行緒人工阻塞超過 `drain_timeout`，屬強制凍結虛擬機內部呼叫建置流程，不在純 Python 包裝器之執行期併發保證範圍內。
- **`compute_ece` 採 `Decimal` 精確累加**：避免二進位浮點數減法誤差（如 `0.85 - 0.8 = 0.050000000000000044 > 0.05`）誤判邊界校準樣本。

## 2. 已驗證／未驗證
- **已驗證**：
  - Beat 1 紅燈 trailer：`verify-trailers.sh --red-commit 9fae2f50d997d20ec646d48245e6f3ae59ff923d --phase mcts-engine-p2-p7` → `OK`（紅燈 SHA：`9fae2f50d997d20ec646d48245e6f3ae59ff923d`，為目前 `HEAD` 祖先）
  - Beat 1 紅燈證據：`ac_trace.py --red MCTS_S07_1..MCTS_S07_6 --phase mcts-engine-p2-p7 ... --pattern "test_*.py" --report ../mcts-dual-system-records/mcts-engine-p2/red-p7.md` → exit `0`（結論：通過）
  - Python 3.9.6（受測 SHA：`189683698173fefba0dfd56f494fb7d3984349b4`）：
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_system1_rollback.py" -v` → 3/3 `OK`
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_system1_shadow.py" -v` → 3/3 `OK`
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_engine_pysyntax.py" -v` → 1/1 `OK`
    - `review-p7-r6.md` 同款獨立 `gc.callbacks` + `gc.set_threshold(1, 1, 1)` 併發回滾探針（含 `0.05s`、`0.2s` 與 `5.0s`）→ `failures = [0, 0, 0]`（exit `0`）
    - `PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_arch.py --all --require-clean-git` → `PASS`
  - Python 3.15.2（受測 SHA：`189683698173fefba0dfd56f494fb7d3984349b4`）：
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_system1_rollback.py" -v` → 3/3 `OK`
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_system1_shadow.py" -v` → 3/3 `OK`
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_engine_pysyntax.py" -v` → 1/1 `OK`
    - `review-p7-r6.md` 同款獨立 `gc.callbacks` + `gc.set_threshold(1, 1, 1)` 併發回滾探針（含 `0.05s`、`0.2s` 與 `5.0s`）→ `failures = [0, 0, 0]`（exit `0`）
    - `PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_arch.py --all --require-clean-git` → `PASS`
- **未驗證**：
  - R7 commit `189683698173fefba0dfd56f494fb7d3984349b4` 之雙版本全套 182 項回歸測試與部分／完整 `ac_trace.py --run` 驗收（由整合者 `pre-audit.sh` 接著執行驗證）。
  - M9 完整決策引擎整合回滾（待 M9 與 `DecisionEngine` 串接後以整合測試驗證）。

## 3. 下一步
1. 整合者對 `feat/mcts-engine-p2-p7`（R7 受審 SHA `189683698173fefba0dfd56f494fb7d3984349b4`，基準 `a1771213c5cb165c9c5cf55129edb886bb42ea4e`）執行 `pre-audit.sh` 全套 182 項回歸驗證、啟動 R7 獨立唯讀審查與 `ac_trace.py --run` 驗收。
2. 審查通過後提交 `mcts-dual-system-records` 紀錄分支，再依 `git-branch-workflow` 4.5／4.6 合併至 `feat/mcts-engine-p2` 並執行整合驗證。

## 4. 環境設定（嚴禁寫入密碼或 Token）
- 執行所有 Python 指令時必須設定 `PYTHONDONTWRITEBYTECODE=1`（勿用 `-B` 代替）並帶 `PYTHONPATH=src`。
- 雙版本直譯器：系統 Python 3.9.6 與 Homebrew Python 3.15.2。
