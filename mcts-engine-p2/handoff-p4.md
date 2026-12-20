M4（p4，`L3 System 1 Gateway Adapter 與離線假評估器`）已完成兩拍式 TDD 實作並通過雙版本 Python（3.9.6 / 3.15.2）單元測試與架構邊界驗證，最新受審頂端 SHA 為 `98bad3e49373a64fd705b0b4ca1ef37c5ec89acd`。

- **嚴格檔案邊界**：階段分支 `feat/mcts-engine-p2-p4` 僅新增 `src/mcts_engine/adapter.py`、`src/mcts_engine/fake_evaluator.py` 與 `tests/test_system1_adapter.py`，未改動任何其他追蹤中檔案。
- **Beat 1 真紅燈採證（`5e68d822f2175f24ab175c142e798d3cdfe8bead`）**：附 `Phase: mcts-engine-p2-p4` trailer，經 `ac_trace.py --red MCTS_S04_1 ... MCTS_S04_6 --phase mcts-engine-p2-p4` 確認 6 支鎖定測試全數以 `NotImplementedError` 失敗（`red-p4.md` 結論：通過）。
- **Beat 2 綠燈實作（`98bad3e49373a64fd705b0b4ca1ef37c5ec89acd`）**：紅燈後零修改測試檔（`git diff 5e68d82..98bad3e -- tests` 為空），完成 `KevClientProtocol`、`System1Adapter`（請求／回應執行期 Schema 驗證、`Choice` `min(M, K)` 與原始索引平手裁決、`Noul` 雙固定正向命題與 `constraint_violated -> goal_reached -> continue` 優先序、`Score` `[1, 10]` 閉區間 `fail-closed` 防護）與執行緒安全之 `FakeFastEvaluator`。
- **雙版本測試與架構邊界通過**：Python 3.9.6 與 3.15.2 雙版本執行 `test_system1_adapter.py` + `test_engine_pysyntax.py`（7/7 `OK`）與 `scripts/verify_arch.py --all`（`PASS`）全數通過。

## 目前狀態

| 項目 | 內容 |
|---|---|
| 階段／里程碑 | `p4` / `M4: L3 System 1 Gateway Adapter 與離線假評估器`（R1 待審） |
| 分支／Worktree | `feat/mcts-engine-p2-p4`（`../mcts-dual-system-p4`） |
| 基準 Commit SHA | `80f0a2be748e74d35a53c617a12bc83acebc3b4f`（`mcts-engine-p2-base-v2`） |
| Beat 1 紅燈 SHA | `5e68d822f2175f24ab175c142e798d3cdfe8bead`（`red-p4.md`） |
| 最新受審頂端 SHA | `98bad3e49373a64fd705b0b4ca1ef37c5ec89acd` |
| 變更檔案 | `src/mcts_engine/adapter.py`、`src/mcts_engine/fake_evaluator.py`、`tests/test_system1_adapter.py` |

## 已做的決定

- **A1 `KevClientProtocol` 與 M5 `timeout` 前瞻相容**：對齊 `KevClient.system_one(state, questions, *, model=None, one_question_per_request=None)` 簽名，內部透過 `inspect.signature(client.system_one)` 動態偵測是否支援 `timeout` 關鍵字參數（同時相容標準 `KevClient` 與後續 `HttpSystemOneTransport`），並將連線／逾時錯誤轉譯為 `System1Unavailable`、結構違規轉為 `ContractViolation`。
- **A2 `Noul` 三態優先序**：`viability_probability <= viability_fail_threshold` 優先判定 `constraint_violated`（`early_stop=True`），即使 `goal_probability >= goal_reached_threshold` 亦不覆蓋；其次為 `goal_reached`，其餘為 `continue`（`early_stop=False`）。
- **共用模型字典唯讀約定**：`ChoiceResult.probabilities` 與 `NoulResult.applied_thresholds` 均傳入全新淺拷貝 `dict(...)`，避免外部可變字典污染不可變結果實例。
- **空白狀態字串與模型不符防護**：除 `Schema` 驗證外，針對僅含空白字元之 `state_text`／`request_id` 與回應 `model` 不一致情況一律以 `ContractViolation` 攔截。

## 已驗證／未驗證

- **已驗證**：
  - Beat 1 紅燈證據：`ac_trace.py --red MCTS_S04_1 ... MCTS_S04_6 --phase mcts-engine-p2-p4` → exit `0`（`red-p4.md` 結論：通過）。
  - Python 3.9.6（`PY_OLD`）與 Python 3.15.2（`PY_NEW`）執行 `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest tests/test_system1_adapter.py tests/test_engine_pysyntax.py -v` → 7/7 `OK`。
  - Python 3.9.6 與 Python 3.15.2 執行 `PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_arch.py --all` → `PASS`。
  - 部分驗收：`ac_trace.py --run --cases MCTS_S04_1 ... MCTS_S04_6 --red-evidence ../mcts-dual-system-records/mcts-engine-p2/red-p4.md` → exit `3`（`partial-run-p4-r1.md` 結論：通過）。
- **待執行（本輪審查與合併閘門）**：
  - 獨立里程碑審計（`audit-m4-r1.md`）與獨立階段程式碼審查（`review-p4-r1.md`）。
  - 審查通過後於整合分支 `feat/mcts-engine-p2` 執行 4.5 squash 合併與 4.6 完整 `ac_trace.py --run` 整合驗證。

## 下一步

1. 執行 `pre-audit.sh`、`invoke-auditor.sh` 與 `invoke-reviewer.sh` 對 `98bad3e49373a64fd705b0b4ca1ef37c5ec89acd` 進行 R1 獨立審計與審查。
2. 通過後依序執行 4.5 squash 合併與 4.6 整合分支完整驗收。

## 環境設定

- 必要環境變數：`PYTHONDONTWRITEBYTECODE=1`、`PYTHONPATH=src`
- 雙版本直譯器：`PY_OLD`（Python 3.9.6）與 `PY_NEW`（Python 3.15.2）

## 相關連結

- `docs/plans/mcts-engine-p2.md`
- `docs/acceptance/mcts-engine-p2.md`
- `docs/acceptance/mcts-engine-p2.tests.md`
- `schemas/system1-request.schema.json`
- `schemas/system1-response.schema.json`
- `features/early-stopping.feature`
- `src/mcts_engine/adapter.py`
- `src/mcts_engine/fake_evaluator.py`
- `tests/test_system1_adapter.py`
- `../mcts-dual-system-records/mcts-engine-p2/red-p4.md`
- `../mcts-dual-system-records/mcts-engine-p2/partial-run-p4-r1.md`
