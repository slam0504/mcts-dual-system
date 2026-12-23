# 交接紀錄：mcts-engine-p3-p2-5

- **一句話結論**：待審查（分支 `feat/mcts-engine-p3-p2-5` 最新 R2 受審 SHA：`5b9e997e6f7253e0f1f9656cefa4dd967d0b67ec`）
- **關鍵事實（最多 5 行）**：
  1. 僅修改 `tests/test_bdd_trace.py` 第 1182 行以後之多清單測試區塊（第 1–1181 行完全不動），將 7 支多清單測試的合成夾具全面改為 `docs/acceptance/synthetic-extra.tests.md`、`docs/acceptance/synthetic-extra.md`、`tests/test_synthetic_sample.py`（`SyntheticSampleTests`）與 `SYNTH_S01_1`。
  2. `test_manifest_missing_reports_error_when_no_tests_md_exists` 改為以 `glob("*.tests.md")` 清空暫存工作區所有清單檔，確保未來 M2＋M3 雙正式清單並存時仍能真正測得 `BDD-MANIFEST-MISSING`。
  3. 新增 `test_multi_manifest_coexists_when_p3_manifest_already_present`，驗證暫存工作區同時存在 `mcts-engine-p2.tests.md` 與 `mcts-engine-p3.tests.md`（若尚無則於 `tests/test_package_sim.py` 建立模擬清單）時，疊加 `synthetic-extra.tests.md` 通過、目錄型與 symlink 型 `synthetic-extra.tests.md` 皆回報 `BDD-MANIFEST-READ-ERROR` 且無 `FileExistsError`、清空全部 `*.tests.md` 回報 `BDD-MANIFEST-MISSING`。
  4. 雙版本 Python（`/usr/bin/python3` 3.9.6 與 `/opt/homebrew/bin/python3` 3.15.2）針對 `tests.test_bdd_trace`＋`tests.test_engine_pysyntax`（各自 12 tests OK）、`verify_bdd_trace.py --root .`（0 findings）及 `verify_arch.py --all --require-clean-git`（PASS）皆通過（全結束碼 0），完整輸出見 `../mcts-dual-system-records/mcts-engine-p3/verify-p2-5-r2.log`。
  5. 阻塞風險：無（`git status --porcelain --untracked-files=all` 為空且無 `.scratch/` 殘留）。

- **目前狀態**：待審查（分支：`feat/mcts-engine-p3-p2-5`，R2 最新 SHA：`5b9e997e6f7253e0f1f9656cefa4dd967d0b67ec`）
- **基準起點**：`mcts-engine-p3-base-v2-5`（`517b7a91ffe569660706f0b0c0bde69cd650034d`）
- **相關連結**：規劃書 `mcts-engine-p3-plan-v1` ｜ 票單 `mcts-engine-p3-plan-v1` ｜ R2 驗證 log `../mcts-dual-system-records/mcts-engine-p3/verify-p2-5-r2.log`（R1 log：`../mcts-dual-system-records/mcts-engine-p3/verify-p2-5-r1.log`）

## 1. 已做的決定
- **合成夾具命名與共用 helper**：將原本 `_write_p3_sample_test` 泛化為 `_write_sample_test`（預設寫入 `tests/test_synthetic_sample.py` 與 `SYNTH_` + `S01_1`），並抽離 `_ensure_simulated_p3_manifest` 僅在暫存工作區尚無 `docs/acceptance/mcts-engine-p3.tests.md` 時補寫模擬清單與 `tests/test_package_sim.py`；如此在 M2.5 期間與 M3 正式導入 `mcts-engine-p3.tests.md` 後皆可正確通過共存測試而不互相覆寫。
- **未登記測試掃描防護**：所有新增與修改測試方法名稱均不含 `_CASE_ID_RE` 樣式，且測試字串中 `SYNTH_` / `MCTSP3_` / `MCTS_` 皆維持動態拼接，確保 `verify_bdd_trace.py` 掃描主倉測試時零誤報。

## 2. 已驗證／未驗證
- **已驗證（R2，受測 SHA：`5b9e997e6f7253e0f1f9656cefa4dd967d0b67ec`，完整輸出見 `../mcts-dual-system-records/mcts-engine-p3/verify-p2-5-r2.log`）**：
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /usr/bin/python3 -m unittest tests.test_bdd_trace tests.test_engine_pysyntax -v`（3.9.6）→ 通過（12 tests OK，exit 0）
  - `PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3 scripts/verify_bdd_trace.py --root .`（3.9.6）→ 通過（0 findings，exit 0）
  - `PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3 scripts/verify_arch.py --all --require-clean-git`（3.9.6）→ 通過（PASS，exit 0）
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /opt/homebrew/bin/python3 -m unittest tests.test_bdd_trace tests.test_engine_pysyntax -v`（3.15.2）→ 通過（12 tests OK，exit 0）
  - `PYTHONDONTWRITEBYTECODE=1 /opt/homebrew/bin/python3 scripts/verify_bdd_trace.py --root .`（3.15.2）→ 通過（0 findings，exit 0）
  - `PYTHONDONTWRITEBYTECODE=1 /opt/homebrew/bin/python3 scripts/verify_arch.py --all --require-clean-git`（3.15.2）→ 通過（PASS，exit 0）
  - `git status --porcelain --untracked-files=all` → 空（無 `.scratch/` 殘留，exit 0）
- **未驗證**：
  - 整合至 `feat/mcts-engine-p3` 後之全套回歸與 M3 正式導入 `mcts-engine-p3.tests.md` 後之共存 → 原因：須由整合者審查、squash 合併並推進 M3。

## 3. 下一步
1. 整合者送審 `feat/mcts-engine-p3-p2-5` R2（基準 SHA：`517b7a91ffe569660706f0b0c0bde69cd650034d`，受審 SHA：`5b9e997e6f7253e0f1f9656cefa4dd967d0b67ec`）。
2. 審查通過後依 4.5–4.6 合併至 `feat/mcts-engine-p3` 並接續 M3。

## 4. 環境設定（嚴禁寫入密碼或 Token）
- 需準備 Python 3.9（`/usr/bin/python3`）與 Python 3.15（`/opt/homebrew/bin/python3`），執行時設定 `PYTHONDONTWRITEBYTECODE=1` 與 `PYTHONPATH=src`（零外部依賴標準函式庫專案）。
