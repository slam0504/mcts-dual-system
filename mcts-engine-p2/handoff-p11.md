# 交接紀錄：mcts-engine-p2-p11

- **一句話結論**：已完成 M11（`BDD 雙向追溯檢查器`）R2 修正並推送至 `origin/feat/mcts-engine-p2-p11`，修正同名類別／方法覆蓋、類別屬性重綁與非頂層 `test*` 定義的追溯盲區（紅燈 SHA `29f9d8bd20dab38f87178f0a406bd49b25286b10`，R1 SHA `5656034972b483a9402d2dd7404ae2847ff6593a`，最新受審 SHA `4b5cb08206fe329c87aff15e1e459067d0d74483`）。
- **關鍵事實（最多 5 行）**：
  1. **嚴格檔案邊界與 R1 斷言零刪改**：相對於基準 `f58acfefe5d52510b981c07d27325bc1d829bc3f` 僅異動 `scripts/verify_bdd_trace.py` 與 `tests/test_bdd_trace.py`；R2 對 `tests/test_bdd_trace.py` 為純附加（`+121/-0` 行），維持 R1 既有 3 支 `test_MCTS_S12_4`～`MCTS_S12_6` 名稱與全部既有斷言 100% 不變。
  2. **祖先鏈完整保留**：`29f9d8bd20dab38f87178f0a406bd49b25286b10`（紅燈）與 `5656034972b483a9402d2dd7404ae2847ff6593a`（R1）皆保留為 `4b5cb08206fe329c87aff15e1e459067d0d74483` 祖先，未執行 rebase 或 amend。
  3. **R2 活性區間與覆蓋偵測修正**：`scripts/verify_bdd_trace.py` 為每個 `_MethodSpan` 賦予檔案內遞增唯一 `span_id` 與 `is_active`；僅頂層 `tree.body` 最後未被覆寫之 `ClassDef` 內最後未被覆寫之直接 `test*` 方法為 active，對重複類／方法、類別屬性重綁／刪除與非頂層含 `test*` 定義分別發出 `BDD-DUPLICATE-TEST-CLASS`、`BDD-SHADOWED-TEST-CLASS`、`BDD-DUPLICATE-TEST-METHOD`、`BDD-REBOUND-TEST-ATTR`、`BDD-NON-TOPLEVEL-TEST-DEF`，同時不誤報純輔助巢狀類別。
  4. **被覆蓋區間標記拒絕計入與回歸測試**：被覆蓋或非頂層區間內的 `# AC-ASSERT:` 與 `# BDD-CORE-TAG:` 分別發出 `BDD-SHADOWED-AC-ASSERT`／`BDD-SHADOWED-CORE-TAG` 且不計入有效對照，跨方法重複改以 `(span_id, rel_path)` 與 `enclosing_span_id` 判定；`MCTS_S12_5` 與 `MCTS_S12_6` 已補齊同名空方法覆蓋（含 `@core:pruning-topk` 覆蓋）、同名類別覆蓋、屬性重綁與 `if False:` 藏匿變異回歸測試。
  5. **雙版本驗證與推送完成**：Python 3.9.6 與 3.15.2 皆通過 `test_bdd_trace.py`（3/3 `OK`）、`verify_bdd_trace.py --root .`（`PASS: verify_bdd_trace (0 findings)`）、`test_engine_pysyntax.py`（1/1 `OK`）與 commit 後 `verify_arch.py --all --require-clean-git`（`PASS`），工作樹乾淨並已推送 `4b5cb08206fe329c87aff15e1e459067d0d74483`。

- **目前狀態**：待 R2 獨立唯讀審查（分支：`feat/mcts-engine-p2-p11`，最新 SHA：`4b5cb08206fe329c87aff15e1e459067d0d74483`）
- **基準起點**：`mcts-engine-p2-base-v7`（`f58acfefe5d52510b981c07d27325bc1d829bc3f`）
- **相關連結**：規劃書 `mcts-engine-p2-plan-v1`（`docs/plans/mcts-engine-p2.md`） ｜ 票單 `mcts-engine-p2-plan-v1` ｜ 紅燈證據 `../mcts-dual-system-records/mcts-engine-p2/red-p11.md` ｜ R1 審查紀錄 `../mcts-dual-system-records/mcts-engine-p2/review-p11-r1.md`

## 1. 已做的決定
- **以模組頂層與類別體循序掃描取代扁平 `ast.walk`**：改走 `tree.body` 與頂層 `ClassDef.body` 順序，配合 `_extract_stmt_bound_names` 偵測重複定義與後續重綁／刪除；非頂層子樹檢查僅針對含 `test*` 方法之 `ClassDef` 與非頂層 `def test*`，避免誤報如 `_TickAndAdvanceClock` 等純輔助巢狀類別。
- **以檔案內遞增 `span_id` 隔離同名定義**：`ac_assert_by_case` 以 `(span_id, rel_path, test_ident, line_no)` 追蹤，`_CoreTagComment` 新增 `enclosing_span_id` 與 `enclosing_is_active`；同一 `span_id` 內多行同 `CASE_ID` 維持合法，已被覆蓋之舊定義內標記則立即通報 shadowed 且不計入有效集合。
- **純附加保留 R1 測試基準**：於 `tests/test_bdd_trace.py` 原 `if __name__ == "__main__":` 前附加 R2 變異測試，維持 `R1_assertions_removed_or_changed == 0`。

## 2. 已驗證／未驗證
- **已驗證（受測 SHA：`4b5cb08206fe329c87aff15e1e459067d0d74483`）**：
  - 祖先鏈與 trailer 核對：
    - `git merge-base --is-ancestor 29f9d8bd20dab38f87178f0a406bd49b25286b10 HEAD` → exit `0`
    - `git merge-base --is-ancestor 5656034972b483a9402d2dd7404ae2847ff6593a HEAD` → exit `0`
    - `Refs: mcts-engine-p2-plan-v1`、`Phase: mcts-engine-p2-p11` 位於最後連續 trailer 段
  - Python 3.9.6（`/usr/bin/python3`）：
    - `env -u AC_RUN_DIR PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /usr/bin/python3 -m unittest discover -s tests -p "test_bdd_trace.py" -v` → 3/3 `OK`
    - `PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3 scripts/verify_bdd_trace.py --root .` → `PASS: verify_bdd_trace (0 findings)`（exit `0`）
    - `env -u AC_RUN_DIR PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /usr/bin/python3 -m unittest discover -s tests -p "test_engine_pysyntax.py" -v` → 1/1 `OK`
    - `PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3 scripts/verify_arch.py --all --require-clean-git` → `PASS`（commit 後實測）
  - Python 3.15.2（`/opt/homebrew/bin/python3`）：
    - `env -u AC_RUN_DIR PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /opt/homebrew/bin/python3 -m unittest discover -s tests -p "test_bdd_trace.py" -v` → 3/3 `OK`
    - `PYTHONDONTWRITEBYTECODE=1 /opt/homebrew/bin/python3 scripts/verify_bdd_trace.py --root .` → `PASS: verify_bdd_trace (0 findings)`（exit `0`）
    - `env -u AC_RUN_DIR PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /opt/homebrew/bin/python3 -m unittest discover -s tests -p "test_engine_pysyntax.py" -v` → 1/1 `OK`
    - `PYTHONDONTWRITEBYTECODE=1 /opt/homebrew/bin/python3 scripts/verify_arch.py --all --require-clean-git` → `PASS`（commit 後實測）
  - Git 與遠端推送：
    - `git status --porcelain --untracked-files=all` → 空（工作樹乾淨）
    - `git push origin feat/mcts-engine-p2-p11` → 已推送 `4b5cb08206fe329c87aff15e1e459067d0d74483`
- **未驗證**：
  - 全專案全套 `unittest`、`scripts/run_dual_python.sh`、R2 獨立唯讀審查，以及整合分支 squash 合併後完整 `ac_trace.py --run` 驗收（由審查者與整合者執行）。

## 3. 下一步
1. 整合者對 `feat/mcts-engine-p2-p11` 最新受審頂端 SHA `4b5cb08206fe329c87aff15e1e459067d0d74483`（基準 `f58acfefe5d52510b981c07d27325bc1d829bc3f`）啟動 R2 獨立唯讀審查。
2. 審查通過後由整合者 commit 紀錄分支，並依流程進行整合合併與驗收。

## 4. 環境設定（嚴禁寫入密碼或 Token）
- 所有 Python 測試與工具執行均須前置設定環境變數 `PYTHONDONTWRITEBYTECODE=1`（勿以 `-B` 代替）。
- `scripts/verify_bdd_trace.py --root <dir>` 僅使用 Python 3.9+ 標準函式庫，無任何外部相依或機密環境變數需求。
