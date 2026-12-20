M4（p4，`L3 System 1 Gateway Adapter 與離線假評估器`）已完成 R2 修正輪實作、直達目標原語真紅燈重採與雙版本驗證，最新 R2 受審頂端 SHA 為 `0abe31f457a2f29f119e79eb98729a3afba28270`。

- **嚴格檔案邊界**：階段分支 `feat/mcts-engine-p2-p4` 僅新增與修改 `src/mcts_engine/adapter.py`、`src/mcts_engine/fake_evaluator.py` 與 `tests/test_system1_adapter.py`，未改動任何其他追蹤中檔案。
- **Beat 1 R2 直達原語真紅燈採證（`f44f773519b5aafe330c62f5e96241ced5f91e09`）**：保留 `FakeFastEvaluator` 與 `System1Adapter.__init__`／`from_config` 完整建構邏輯，僅將五個受測原語本體設為 `raise NotImplementedError("M4 target primitive not implemented")`，並依規劃書指定 `--pattern "test_*.py"` 執行 `ac_trace.py --red`（`red-p4.md` 結論：通過，6 案皆完成資料準備並精準停在受測原語方法）。
- **Beat 2 R2 綠燈實作（`0abe31f457a2f29f119e79eb98729a3afba28270`）**：新紅燈後零修改測試檔（`git diff f44f773 0abe31f -- tests` 為空），且對初始紅燈 `5e68d82` 為 `201` 新增／`0` 刪除行，完整解除 R1 審計與審查全部阻塞及建議。
- **雙版本測試與完整測試探索通過**：`PY_OLD`（Python 3.9.6）與 `PY_NEW`（Python 3.15.2）雙版本執行 `test_system1_adapter.py` + `test_engine_pysyntax.py`（7/7 `OK`）、完整 `unittest discover -s tests -v`（154/154 `OK`）與 `scripts/verify_arch.py --all`（`PASS`）全數通過。

## 目前狀態

| 項目 | 內容 |
|---|---|
| 階段／里程碑 | `p4` / `M4: L3 System 1 Gateway Adapter 與離線假評估器`（R2 待審） |
| 分支／Worktree | `feat/mcts-engine-p2-p4`（`../mcts-dual-system-p4`） |
| 基準 Commit SHA | `80f0a2be748e74d35a53c617a12bc83acebc3b4f`（`mcts-engine-p2-base-v2`） |
| R1 受審頂端 SHA | `98bad3e49373a64fd705b0b4ca1ef37c5ec89acd`（`review-p4-r1.md`：需修正） |
| R2 新紅燈 SHA | `f44f773519b5aafe330c62f5e96241ced5f91e09`（`red-p4.md`，`--pattern "test_*.py"`） |
| 最新 R2 受審頂端 SHA | `0abe31f457a2f29f119e79eb98729a3afba28270` |
| 變更檔案 | `src/mcts_engine/adapter.py`、`src/mcts_engine/fake_evaluator.py`、`tests/test_system1_adapter.py` |

## 已做的決定

- **強制 `Noul` 單題隔離（解除 `review B1`）**：`System1Adapter.__init__` 與 `from_config` 嚴格檢查 `isinstance(one_question_per_request, bool) and one_question_per_request is True`；`_call_system_one()` 強制傳遞 `"one_question_per_request": True`（無視屬性遭竄改），並在 `len(questions) > 1` 時拒絕 `isolation_mode == "server_packed_rows_batch"` 或 `request_count != len(questions)`。
- **跨題型答案防護與真實 `KevClient` 相容（解除 `audit B1`）**：新增 `_validate_answer_entry(ans, expected_qid, expected_type, forbidden_keys)` 驗證 `type`、`question_id` 與互斥禁止鍵（`choice` 禁 `("noul", "score")`；`noul` 禁 `("score", "choice")`；`score` 禁 `("noul", "choice")`），在攔截跨題型混入的同時相容 `KevClient.NormalizedAnswer.to_dict()` 對 `noul`/`score` 輸出之 `"probabilities"` 欄位。
- **有限非負延遲正規化（解除 `audit` 領域提醒與 `review S2`）**：`_extract_response_envelope()` 對 `"latency_ms"`、`"wall_latency_ms"`、`"server_latency_ms"` 一律以 `_require_finite_float()` 轉換並拒絕 `< 0.0`、`bool`、`NaN`、`Inf` 與 `10**400` 溢位（統一轉 `ContractViolation`）。
- **真紅燈可達性與完整測試採證（解除 `audit B2` 與 `review B2`/`S3`）**：保留 `FakeFastEvaluator` 完整實作與 `System1Adapter` 建構邏輯，使 6 案紅燈皆直接失敗在受測原語方法，並統一以 `--pattern "test_*.py"` 執行紅燈與部分驗收採證。

## 已驗證／未驗證

- **已驗證**：
  - Beat 1 R2 紅燈證據：`ac_trace.py --red MCTS_S04_1 ... MCTS_S04_6 --phase mcts-engine-p2-p4`（`--pattern "test_*.py"`）→ exit `0`（`red-p4.md` 結論：通過）。
  - `PY_OLD`（Python 3.9.6）與 `PY_NEW`（Python 3.15.2）執行 `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest tests/test_system1_adapter.py tests/test_engine_pysyntax.py -v` → 7/7 `OK`。
  - 完整測試探索：`PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -v` → 154/154 `OK`。
  - `PY_OLD` 與 `PY_NEW` 執行 `PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_arch.py --all` → `PASS`。
  - R2 部分驗收：`ac_trace.py --run --cases MCTS_S04_1 ... MCTS_S04_6 --red-evidence ../mcts-dual-system-records/mcts-engine-p2/red-p4.md`（`--pattern "test_*.py"`）→ exit `3`（`partial-run-p4-r2.md` 結論：通過）。
- **待執行（R2 審查與合併閘門）**：
  - R2 獨立里程碑審計（`audit-m4-r2.md`）與獨立階段程式碼審查（`review-p4-r2.md`）。
  - 審查通過後於整合分支 `feat/mcts-engine-p2` 執行 4.5 squash 合併與 4.6 完整 `ac_trace.py --run` 整合驗證。

## 下一步

1. 對 `0abe31f457a2f29f119e79eb98729a3afba28270` 執行 R2 `invoke-auditor.sh` 與 `invoke-reviewer.sh`。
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
- `../mcts-dual-system-records/mcts-engine-p2/partial-run-p4-r2.md`
- `../mcts-dual-system-records/mcts-engine-p2/review-p4-r1.md`
