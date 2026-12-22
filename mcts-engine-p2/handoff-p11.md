# 交接紀錄：mcts-engine-p2-p11

- **一句話結論**：已完成 M11（`BDD 雙向追溯檢查器`）R3 最終收斂修正並推送至 `origin/feat/mcts-engine-p2-p11`，徹底封閉同作用域複合陳述式與海象運算子重綁、屬性賦值／刪除、動態命名空間覆寫及測試裝飾器包裝盲區（紅燈 SHA `29f9d8bd20dab38f87178f0a406bd49b25286b10`，R1 SHA `5656034972b483a9402d2dd7404ae2847ff6593a`，R2 SHA `4b5cb08206fe329c87aff15e1e459067d0d74483`，最新受審 SHA `2c61a58fc09fa029ee99d17e9471d694ef2a0a0f`）。
- **關鍵事實（最多 5 行）**：
  1. **嚴格檔案邊界與 R2 斷言零刪改**：相對於基準 `f58acfefe5d52510b981c07d27325bc1d829bc3f` 僅異動 `scripts/verify_bdd_trace.py` 與 `tests/test_bdd_trace.py`；R3 對 `tests/test_bdd_trace.py` 為純附加（`+199/-0` 行，AST 核對 `R2_assertions_removed_or_changed == 0`），既有 3 支 `test_MCTS_S12_4`～`MCTS_S12_6` 方法名稱與既有斷言 100% 不變。
  2. **祖先鏈完整保留**：`29f9d8bd20dab38f87178f0a406bd49b25286b10`（紅燈）、`5656034972b483a9402d2dd7404ae2847ff6593a`（R1）與 `4b5cb08206fe329c87aff15e1e459067d0d74483`（R2）全數保留為 `2c61a58fc09fa029ee99d17e9471d694ef2a0a0f` 祖先，未執行 rebase、amend 或 force push。
  3. **同作用域複合陳述式與海象運算子遞迴綁定擷取**：`_extract_stmt_bound_name_locs`／`_extract_stmt_bound_names` 遞迴展開 `If`、`For`／`AsyncFor`、`While`、`With`／`AsyncWith`、`Try`／`TryStar`、`Match`、`TypeAlias` 及同作用域（含函式與類別標頭預設值／裝飾器／推導式，不跨入函式體或 `Lambda.body` 局部作用域）之 `NamedExpr` 綁定名稱。
  4. **屬性覆寫、動態字典竄改與裝飾器封閉及回歸測試**：模組與類別作用域新增檢出 `BDD-MUTATED-TEST-ATTR`（對測試類別或 `test*` 屬性賦值／刪除）、`BDD-DYNAMIC-TEST-MUTATION`（`setattr`／`delattr`／`exec`／`eval`、`globals()`／`locals()`／`vars()`／`*.__dict__` 下標或字典變異、`load_tests`／`TestCase` 鉤子覆寫）與 `BDD-DECORATED-TEST-DEF` 並標為非 active；`MCTS_S12_5` 與 `MCTS_S12_6` 已補齊條件重綁（含 `@core:pruning-topk`）、`try/finally` 屬性覆寫、`setattr`／`globals()` 與裝飾器回歸測試。
  5. **雙版本驗證與推送完成**：Python 3.9.6 與 3.15.2 皆通過 `test_bdd_trace.py`（3/3 `OK`）、`verify_bdd_trace.py --root .`（`PASS: verify_bdd_trace (0 findings)`）、`test_engine_pysyntax.py`（1/1 `OK`）與 commit 後 `verify_arch.py --all --require-clean-git`（`PASS`），工作樹乾淨並已推送 `2c61a58fc09fa029ee99d17e9471d694ef2a0a0f`。

- **目前狀態**：待 R3 獨立唯讀審查（分支：`feat/mcts-engine-p2-p11`，最新 SHA：`2c61a58fc09fa029ee99d17e9471d694ef2a0a0f`）
- **基準起點**：`mcts-engine-p2-base-v7`（`f58acfefe5d52510b981c07d27325bc1d829bc3f`）
- **相關連結**：規劃書 `mcts-engine-p2-plan-v1`（`docs/plans/mcts-engine-p2.md`） ｜ 票單 `mcts-engine-p2-plan-v1` ｜ 紅燈證據 `../mcts-dual-system-records/mcts-engine-p2/red-p11.md` ｜ R1 審查紀錄 `../mcts-dual-system-records/mcts-engine-p2/review-p11-r1.md` ｜ R2 審查紀錄 `../mcts-dual-system-records/mcts-engine-p2/review-p11-r2.md`

## 1. 已做的決定
- **嚴守同作用域邊界遞迴展開複合陳述式與海象運算子**：在不進入 `FunctionDef`／`AsyncFunctionDef`／`ClassDef` 內部函式體與 `Lambda.body` 局部作用域的前提下，遞迴擷取同作用域所有複合陳述式分支、例外變數、模式比對與標頭表達式／推導式海象運算子綁定名稱，維持全專案真實測試檔 `0 findings`。
- **封閉屬性與命名空間動態覆寫及裝飾器包裝**：對模組與類別層級之測試屬性賦值／刪除（`BDD-MUTATED-TEST-ATTR`）、動態內建函式與命名空間字典竄改及 `unittest` 執行鉤子覆寫（`BDD-DYNAMIC-TEST-MUTATION`）、測試類別／`test*` 方法裝飾器（`BDD-DECORATED-TEST-DEF`）一律通報 finding 並取消對應測試活性，使失效區間內的 `AC-ASSERT` 與 `BDD-CORE-TAG` 不被計入有效對照。
- **純附加保留 R2 測試基準**：於 `tests/test_bdd_trace.py` 既有 `MCTS_S12_5` 與 `MCTS_S12_6` 末尾純附加回歸子測試，維持 `R2_assertions_removed_or_changed == 0`。

## 2. 已驗證／未驗證
- **已驗證（受測 SHA：`2c61a58fc09fa029ee99d17e9471d694ef2a0a0f`）**：
  - 祖先鏈與 trailer 核對：
    - `git merge-base --is-ancestor 29f9d8bd20dab38f87178f0a406bd49b25286b10 HEAD` → exit `0`
    - `git merge-base --is-ancestor 5656034972b483a9402d2dd7404ae2847ff6593a HEAD` → exit `0`
    - `git merge-base --is-ancestor 4b5cb08206fe329c87aff15e1e459067d0d74483 HEAD` → exit `0`
    - `Refs: mcts-engine-p2-plan-v1`、`Phase: mcts-engine-p2-p11` 位於最後連續 trailer 段
  - AST 斷言保留核對：
    - 對照 `4b5cb08206fe329c87aff15e1e459067d0d74483:tests/test_bdd_trace.py` 與新版 AST：`R2_assertions_removed_or_changed = 0`（純新增 50 條斷言、`+199/-0` 行）
  - Python 3.9.6：
    - `env -u AC_RUN_DIR PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src <python3.9> -m unittest discover -s tests -p "test_bdd_trace.py" -v` → 3/3 `OK`
    - `PYTHONDONTWRITEBYTECODE=1 <python3.9> scripts/verify_bdd_trace.py --root .` → `PASS: verify_bdd_trace (0 findings)`（exit `0`）
    - `env -u AC_RUN_DIR PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src <python3.9> -m unittest discover -s tests -p "test_engine_pysyntax.py" -v` → 1/1 `OK`
    - `PYTHONDONTWRITEBYTECODE=1 <python3.9> scripts/verify_arch.py --all --require-clean-git` → `PASS`（commit 後實測）
  - Python 3.15.2：
    - `env -u AC_RUN_DIR PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src <python3.15> -m unittest discover -s tests -p "test_bdd_trace.py" -v` → 3/3 `OK`
    - `PYTHONDONTWRITEBYTECODE=1 <python3.15> scripts/verify_bdd_trace.py --root .` → `PASS: verify_bdd_trace (0 findings)`（exit `0`）
    - `env -u AC_RUN_DIR PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src <python3.15> -m unittest discover -s tests -p "test_engine_pysyntax.py" -v` → 1/1 `OK`
    - `PYTHONDONTWRITEBYTECODE=1 <python3.15> scripts/verify_arch.py --all --require-clean-git` → `PASS`（commit 後實測）
  - Git 與遠端推送：
    - `git status --porcelain --untracked-files=all` → 空（工作樹乾淨）
    - `git push origin feat/mcts-engine-p2-p11` → 已推送 `2c61a58fc09fa029ee99d17e9471d694ef2a0a0f`
- **未驗證**：
  - 全專案全套 `unittest`、`scripts/run_dual_python.sh`、R3 獨立唯讀審查，以及整合分支 squash 合併後完整 `ac_trace.py --run` 驗收（由審查者與整合者執行）。

## 3. 下一步
1. 整合者對 `feat/mcts-engine-p2-p11` 最新受審頂端 SHA `2c61a58fc09fa029ee99d17e9471d694ef2a0a0f`（基準 `f58acfefe5d52510b981c07d27325bc1d829bc3f`）啟動 R3 獨立唯讀審查。
2. 審查通過後由整合者 commit 紀錄分支，並依流程進行整合合併與驗收。

## 4. 環境設定（嚴禁寫入密碼或 Token）
- 所有 Python 測試與工具執行均須前置設定環境變數 `PYTHONDONTWRITEBYTECODE=1`（勿以 `-B` 代替）。
- `scripts/verify_bdd_trace.py --root <dir>` 僅使用 Python 3.9+ 標準函式庫，無任何外部相依或機密環境變數需求。
