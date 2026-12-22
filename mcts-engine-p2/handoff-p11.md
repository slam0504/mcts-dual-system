# 交接紀錄：mcts-engine-p2-p11

- **一句話結論**：已完成 M11（`BDD 雙向追溯檢查器`）R4 收斂修正並推送至 `origin/feat/mcts-engine-p2-p11`，全面封閉 `unittest.TestCase` 繼承收集資格、停用／跳過狀態（`__unittest_skip__`／`skipTest`）、`async`／generator 測試方法與不可達標記盲區（紅燈 SHA `29f9d8bd20dab38f87178f0a406bd49b25286b10`，R1 SHA `5656034972b483a9402d2dd7404ae2847ff6593a`，R2 SHA `4b5cb08206fe329c87aff15e1e459067d0d74483`，R3 SHA `2c61a58fc09fa029ee99d17e9471d694ef2a0a0f`，最新受審 SHA `22442b64c9028d77cba89542492311b639af27a3`）。
- **關鍵事實（最多 5 行）**：
  1. **嚴格檔案邊界與 R3 斷言零刪改**：相對於基準 `f58acfefe5d52510b981c07d27325bc1d829bc3f` 僅異動 `scripts/verify_bdd_trace.py` 與 `tests/test_bdd_trace.py`；R4 對 `tests/test_bdd_trace.py` 為純附加（`+223/-0` 行，AST 核對 `R3_assertions_removed_or_changed == 0`、新增 47 條斷言），既有 3 支 `test_MCTS_S12_4`～`MCTS_S12_6` 方法名稱與既有斷言 100% 不變。
  2. **祖先鏈完整保留**：`29f9d8bd20dab38f87178f0a406bd49b25286b10`（紅燈）、`5656034972b483a9402d2dd7404ae2847ff6593a`（R1）、`4b5cb08206fe329c87aff15e1e459067d0d74483`（R2）與 `2c61a58fc09fa029ee99d17e9471d694ef2a0a0f`（R3）全數保留為 `22442b64c9028d77cba89542492311b639af27a3` 祖先，未執行 rebase、amend 或 force push。
  3. **`unittest.TestCase` 收集資格與匯入別名追蹤**：依頂層順序追蹤合法 `unittest`／`unittest.case`／`TestCase` 別名與本檔已驗證 `TestCase` 子類別，任何後續重綁、遮蔽、刪除或別名屬性竄改皆即時失效；未通過 `TestCase` 繼承驗證之測試類別發出 `BDD-NON-TESTCASE-CLASS` 並標為非 active，一般非測試輔助類別不受影響。
  4. **停用／跳過、`async`／generator 與不可達標記封閉**：擴充模組探索污染鉤子（`load_tests`／`__dir__`／`__getattr__`）、`TestCase` 執行鉤子與 skip 屬性（`__unittest_skip__*`／`__unittest_expecting_failure__`／`_outcome`），遞迴掃描生命週期方法與 `test*` 方法（含輔助函式／方法）內的 `skipTest`／`SkipTest`／`unittest.skip*`／受保護接收者動態竄改（`BDD-SKIPPED-TEST-DEF`／`BDD-DYNAMIC-TEST-MUTATION`），拒絕 `async def`（`BDD-ASYNC-TEST-METHOD`）與 generator（`BDD-GENERATOR-TEST-METHOD`），並攔截不可達區間內的 `AC-ASSERT`／`BDD-CORE-TAG`。
  5. **雙版本驗證與推送完成**：Python 3.9.6 與 3.15.2 皆通過 `test_bdd_trace.py`（3/3 `OK`）、`verify_bdd_trace.py --root .`（`PASS: verify_bdd_trace (0 findings)`）、`test_engine_pysyntax.py`（1/1 `OK`）與 commit 後 `verify_arch.py --all --require-clean-git`（`PASS`），工作樹乾淨並已推送 `22442b64c9028d77cba89542492311b639af27a3`。

- **目前狀態**：待 R4 獨立唯讀審查（分支：`feat/mcts-engine-p2-p11`，最新 SHA：`22442b64c9028d77cba89542492311b639af27a3`）
- **基準起點**：`mcts-engine-p2-base-v7`（`f58acfefe5d52510b981c07d27325bc1d829bc3f`）
- **相關連結**：規劃書 `mcts-engine-p2-plan-v1`（`docs/plans/mcts-engine-p2.md`） ｜ 票單 `mcts-engine-p2-plan-v1` ｜ 紅燈證據 `../mcts-dual-system-records/mcts-engine-p2/red-p11.md` ｜ R1 審查紀錄 `../mcts-dual-system-records/mcts-engine-p2/review-p11-r1.md` ｜ R2 審查紀錄 `../mcts-dual-system-records/mcts-engine-p2/review-p11-r2.md` ｜ R3 審查紀錄 `../mcts-dual-system-records/mcts-engine-p2/review-p11-r3.md`

## 1. 已做的決定
- **嚴格驗證 `unittest.TestCase` 繼承與有效匯入別名**：僅接受頂層無條件 `unittest`／`unittest.case`／`TestCase` 匯入及本檔已驗證 `TestCase` 子類別作為測試類別父類別，後續同名重綁、刪除、萬用字元匯入或別名屬性變異即刻使別名失效，對非 `TestCase` 測試類別發出 `BDD-NON-TESTCASE-CLASS` 並停用活性。
- **全面封閉 skip／執行鉤子、`async`／generator 與不可達死碼標記**：在保留 R3 所有重綁與動態命名空間防護且不影響合法受測物件 `setattr`／`vars` 使用的前提下，攔截類別與方法層級 `__unittest_skip__*`、`skipTest`、`SkipTest`、`unittest.skip*`、`async def`、generator `yield` 與 `return`／`raise`／`break`／`continue`／常數假值分支後的不可達 `AC-ASSERT` 及 `BDD-CORE-TAG`。
- **純附加保留 R3 測試基準**：於 `tests/test_bdd_trace.py` 既有 `MCTS_S12_5` 與 `MCTS_S12_6` 末尾純附加回歸子測試，維持 `R3_assertions_removed_or_changed == 0`。

## 2. 已驗證／未驗證
- **已驗證（受測 SHA：`22442b64c9028d77cba89542492311b639af27a3`）**：
  - 祖先鏈與 trailer 核對：
    - `git merge-base --is-ancestor 29f9d8bd20dab38f87178f0a406bd49b25286b10 HEAD` → exit `0`
    - `git merge-base --is-ancestor 5656034972b483a9402d2dd7404ae2847ff6593a HEAD` → exit `0`
    - `git merge-base --is-ancestor 4b5cb08206fe329c87aff15e1e459067d0d74483 HEAD` → exit `0`
    - `git merge-base --is-ancestor 2c61a58fc09fa029ee99d17e9471d694ef2a0a0f HEAD` → exit `0`
    - `Refs: mcts-engine-p2-plan-v1`、`Phase: mcts-engine-p2-p11` 位於最後連續 trailer 段
  - AST 斷言保留核對：
    - 對照 `2c61a58fc09fa029ee99d17e9471d694ef2a0a0f:tests/test_bdd_trace.py` 與新版 AST：`R3_assertions_removed_or_changed = 0`（純新增 47 條斷言、`+223/-0` 行）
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
    - `git push origin feat/mcts-engine-p2-p11` → 已推送 `22442b64c9028d77cba89542492311b639af27a3`
- **未驗證**：
  - 全專案全套 `unittest`、`scripts/run_dual_python.sh`、R4 獨立唯讀審查，以及整合分支 squash 合併後完整 `ac_trace.py --run` 驗收（由審查者與整合者執行）。

## 3. 下一步
1. 整合者對 `feat/mcts-engine-p2-p11` 最新受審頂端 SHA `22442b64c9028d77cba89542492311b639af27a3`（基準 `f58acfefe5d52510b981c07d27325bc1d829bc3f`）啟動 R4 獨立唯讀審查。
2. 審查通過後由整合者 commit 紀錄分支，並依流程進行整合合併與驗收。

## 4. 環境設定（嚴禁寫入密碼或 Token）
- 所有 Python 測試與工具執行均須前置設定環境變數 `PYTHONDONTWRITEBYTECODE=1`（勿以 `-B` 代替）。
- `scripts/verify_bdd_trace.py --root <dir>` 僅使用 Python 3.9+ 標準函式庫，無任何外部相依或機密環境變數需求。
