# 交接紀錄：mcts-engine-p2-p10

- **一句話結論**：已完成 M10（`雙版本直譯器腳本與全專案回歸`）兩拍紅轉綠實作，交付可執行 `scripts/run_dual_python.sh` 與 `tests/test_p2_regression.py`（紅燈 SHA `3fbe6da98fbea76e7bd3be6c989de409a16d4256`，最新受審 SHA `2fb3a683a6496aa2e8c97c52ff2c4dbe1ad20f33`），通過雙版本 Python 全套 208 支測試與架構檢查並已推送至 `origin/feat/mcts-engine-p2-p10`。
- **關鍵事實（最多 5 行）**：
  1. **嚴格檔案邊界與零測試修改**：`git diff --name-status 67b1a3e1d45eceb580d4d9e9f4140b54447c73a9 2fb3a683a6496aa2e8c97c52ff2c4dbe1ad20f33` 僅含允許新增之 2 個檔案（`scripts/run_dual_python.sh` 模式 `100755`、`tests/test_p2_regression.py` 模式 `100644`）；測試檔僅定義與 `docs/acceptance/mcts-engine-p2.tests.md` 完全一致之 `DualPythonScriptTests` 與 3 支 `test_MCTS_S12_1`～`MCTS_S12_3` 方法，且紅燈後 `git diff 3fbe6da 2fb3a68 -- tests/test_p2_regression.py` 為空。
  2. **Beat 1 紅燈證據與祖先鏈保留**：紅燈 commit `3fbe6da98fbea76e7bd3be6c989de409a16d4256` 通過 `verify-trailers.sh --red-commit` 並以 `ac_trace.py --red` 於 `../mcts-dual-system-records/mcts-engine-p2/red-p10.md` 擷取 3 支真實失敗（`99 != 0`、`99 != 1`、`99 != 2`），且 `3fbe6da98fbea76e7bd3be6c989de409a16d4256` 保留為 `HEAD`（`2fb3a683a6496aa2e8c97c52ff2c4dbe1ad20f33`）祖先。
  3. **腳本防護與執行順序**：`scripts/run_dual_python.sh` 頂部以 `MCTS_DUAL_PYTHON_ACTIVE`（非空且非 `"0"`）攔截巢狀遞迴並回傳 `2`，未知旗標回傳 `2`；在執行任何 `unittest`／`verify_arch.py` 前先對 `PY_OLD` 與 `PY_NEW`（預設 `python3`）印出 `sys.version_info`、拒絕 `< 3.9`（回傳 `1`）並檢查 `--require-distinct-minors`（回傳 `1`），再依序執行兩支直譯器之全測試與 `verify_arch.py --all`（按需轉傳 `--require-clean-git`）。
  4. **測試環境隔離防呆**：`DualPythonScriptTests` 以 `tempfile.TemporaryDirectory()` 在工作樹外建立假直譯器並於 `_build_isolated_env()` 主動移除 `MCTS_DUAL_PYTHON_ACTIVE`（僅 `MCTS_S12_3` 顯式注入 `"1"`），確保以 `scripts/run_dual_python.sh` 實跑全套測試時 `test_p2_regression.py` 不會被外層防護誤傷且工作樹維持 100% 乾淨。
  5. **雙版本實測與下一步**：真實雙版本直譯器執行 `PYTHONDONTWRITEBYTECODE=1 PY_OLD=/usr/bin/python3 PY_NEW=/opt/homebrew/bin/python3 bash scripts/run_dual_python.sh --require-distinct-minors --require-clean-git` 結束碼 `0`（兩版本皆 208/208 `OK`、`verify_arch.py` `PASS`），待整合者對 `2fb3a683a6496aa2e8c97c52ff2c4dbe1ad20f33` 啟動獨立唯讀審查。

- **目前狀態**：待獨立唯讀審查（分支：`feat/mcts-engine-p2-p10`，最新 SHA：`2fb3a683a6496aa2e8c97c52ff2c4dbe1ad20f33`）
- **基準起點**：`mcts-engine-p2-base-v6`（`67b1a3e1d45eceb580d4d9e9f4140b54447c73a9`）
- **相關連結**：規劃書 `mcts-engine-p2-plan-v1`（`docs/plans/mcts-engine-p2.md`） ｜ 票單 `mcts-engine-p2-plan-v1` ｜ 紅燈證據 `../mcts-dual-system-records/mcts-engine-p2/red-p10.md`

## 1. 已做的決定
- **前置雙版本探測再執行套件**：在 `scripts/run_dual_python.sh` 中先對 `PY_OLD` 與 `PY_NEW` 完成可執行檢查、`sys.version_info` 探測／輸出、`< 3.9` 拒絕與 `--require-distinct-minors` 比對，確認兩者皆合規後才進入 `PY_OLD` 與 `PY_NEW` 之 `unittest` 與 `verify_arch.py` 執行；若 `PY_NEW < 3.9` 或兩者次版本相同，立即於任何測試執行前結束碼 `1` 停止。
- **測試隔離 `MCTS_DUAL_PYTHON_ACTIVE`**：`tests/test_p2_regression.py` 之 `_build_isolated_env()` 一律先從複製的 `os.environ` 移除 `MCTS_DUAL_PYTHON_ACTIVE`，避免在外層 `scripts/run_dual_python.sh` 設定 `MCTS_DUAL_PYTHON_ACTIVE=1` 執行全套探索測試時誤觸遞迴攔截，同時維持 `MCTS_S12_3` 顯式注入 `"1"` 驗證遞迴防護結束碼 `2`。
- **嚴格遵守 Python 3.9 與公開邊界**：`tests/test_p2_regression.py` 首行為 `from __future__ import annotations`，不使用任何 Python 3.10+ 語法，且兩個新增檔案皆不含本機絕對路徑、禁用同義詞或抽象模型字面量。

## 2. 已驗證／未驗證
- **已驗證（受測 SHA：`2fb3a683a6496aa2e8c97c52ff2c4dbe1ad20f33`）**：
  - 紅燈祖先鏈與紅燈證據：
    - `git merge-base --is-ancestor 3fbe6da98fbea76e7bd3be6c989de409a16d4256 HEAD` → exit `0`
    - `verify-trailers.sh --red-commit 3fbe6da98fbea76e7bd3be6c989de409a16d4256 --phase mcts-engine-p2-p10` → `OK`
    - `ac_trace.py --red MCTS_S12_1 MCTS_S12_2 MCTS_S12_3 --phase mcts-engine-p2-p10 ...` → exit `0`（`結論：通過`，輸出於 `../mcts-dual-system-records/mcts-engine-p2/red-p10.md`）
    - `git diff --quiet 3fbe6da98fbea76e7bd3be6c989de409a16d4256 2fb3a683a6496aa2e8c97c52ff2c4dbe1ad20f33 -- tests/test_p2_regression.py` → exit `0`（紅燈後測試差異為 0）
  - Python 3.9.6：
    - `env -u AC_RUN_DIR PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /usr/bin/python3 -m unittest discover -s tests -p "test_p2_regression.py" -v` → 3/3 `OK`（4.970s）
    - `env -u AC_RUN_DIR PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /usr/bin/python3 -m unittest discover -s tests -p "test_engine_pysyntax.py" -v` → 1/1 `OK`
    - `PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3 scripts/verify_arch.py --all` → `PASS`
  - Python 3.15.2：
    - `env -u AC_RUN_DIR PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /opt/homebrew/bin/python3 -m unittest discover -s tests -p "test_p2_regression.py" -v` → 3/3 `OK`（4.684s）
    - `PYTHONDONTWRITEBYTECODE=1 /opt/homebrew/bin/python3 scripts/verify_arch.py --all` → `PASS`
  - 雙版本直譯器端到端實跑：
    - `PYTHONDONTWRITEBYTECODE=1 PY_OLD=/usr/bin/python3 PY_NEW=/opt/homebrew/bin/python3 bash scripts/run_dual_python.sh --require-distinct-minors --require-clean-git` → exit `0`（`PY_OLD` 208/208 `OK` + `verify_arch.py --all --require-clean-git` `PASS`；`PY_NEW` 208/208 `OK` + `verify_arch.py --all --require-clean-git` `PASS`）
    - `git status --porcelain --untracked-files=all` → 空（工作樹乾淨）
    - `git push -u origin feat/mcts-engine-p2-p10` → 已推送 `2fb3a683a6496aa2e8c97c52ff2c4dbe1ad20f33`
- **未驗證**：
  - M10 獨立唯讀審查與整合分支 `feat/mcts-engine-p2` 4.5 squash 合併後之 4.6 完整 `ac_trace.py --run` 整合驗證（由整合者執行）。
  - M11 `scripts/verify_bdd_trace.py` CLI 腳本（排定於後續階段實作）。

## 3. 下一步
1. 整合者對 `feat/mcts-engine-p2-p10` 受審頂端 SHA `2fb3a683a6496aa2e8c97c52ff2c4dbe1ad20f33`（基準 `67b1a3e1d45eceb580d4d9e9f4140b54447c73a9`）啟動獨立唯讀審查。
2. 審查通過後由整合者 commit 紀錄分支（`red-p10.md`、`handoff-p10.md`、`review-p10-r1.md`），並於整合分支 `feat/mcts-engine-p2` 執行 4.5 squash 合併與 4.6 整合驗證。

## 4. 環境設定（嚴禁寫入密碼或 Token）
- 所有 Python 測試與工具執行均須前置設定環境變數 `PYTHONDONTWRITEBYTECODE=1`（勿以 `-B` 代替）；`scripts/run_dual_python.sh` 亦自動匯出 `PYTHONDONTWRITEBYTECODE=1`、`MCTS_DUAL_PYTHON_ACTIVE=1` 與包含 `src` 之 `PYTHONPATH`。
- 雙版本直譯器環境可透過環境變數 `PY_OLD` 與 `PY_NEW` 指定（未指定時預設採用 `PATH` 中的 `python3`）。
