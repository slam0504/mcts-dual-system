# 交接紀錄：mcts-engine-p3-p4

- **一句話結論**：待審查（分支 `feat/mcts-engine-p3-p4` 已完成 M4 實作與雙版本全套及 `ac_trace.py --run` 驗收；最新受審 SHA：`64c0329c47b1213fbb3d65f8f5651fe2c1427413`，紅燈 SHA：`d9f17e64f1e8cad9c7b206432af0744d1e6b154a`）
- **關鍵事實（最多 5 行）**：
  1. 僅異動 M4 允許之 4 檔：`setup.cfg`、`pyproject.toml`、`tests/test_package_wheel.py`、`docs/acceptance/mcts-engine-p3.tests.md`（追加 `MCTSP3_S04_1`、`MCTSP3_S04_2`），`git merge-base --is-ancestor d9f17e64f1e8cad9c7b206432af0744d1e6b154a HEAD` 成立。
  2. Python 3.9.6（`test_package_*.py` 6 tests OK，0.464s）與 Python 3.15.2（`test_package_*.py` 6 tests OK，0.662s；全套 225 tests OK，904.713s）及雙版本 `verify_bdd_trace.py`（0 findings）、`verify_arch.py --all --require-clean-git`（PASS）皆已存入 `../mcts-dual-system-records/mcts-engine-p3/verify-p4-r1.log`。
  3. `ac_trace.py --red` 產生 `../mcts-dual-system-records/mcts-engine-p3/red-p4.md`（`結論：通過`）；完整 `ac_trace.py --run` 產生 `../mcts-dual-system-records/mcts-engine-p3/acceptance-run-p4.md`（`結論：通過`，必驗 4/4 通過，`MCTSP3_S04_1` 與 `MCTSP3_S04_2` 均通過）。
  4. `build_wheel` 與解壓測試全程於 `./.scratch/` 隔離執行並已清理，`git status --porcelain --untracked-files=all` 完全空白，無 `build/` 或 `*.egg-info/` 殘留。
  5. 阻塞風險：無（已推送 `64c0329c47b1213fbb3d65f8f5651fe2c1427413` 至 `origin/feat/mcts-engine-p3-p4`）。

- **目前狀態**：待審查（分支：`feat/mcts-engine-p3-p4`，最新受審 SHA：`64c0329c47b1213fbb3d65f8f5651fe2c1427413`，紅燈 SHA：`d9f17e64f1e8cad9c7b206432af0744d1e6b154a`）
- **基準起點**：`mcts-engine-p3-base-v4`（`83b22f26475e5639066406ee290bd8a99bc74a8c`）
- **相關連結**：規劃書 `mcts-engine-p3-plan-v1` ｜ 票單 `mcts-engine-p3-plan-v1` ｜ 紅燈證據 `../mcts-dual-system-records/mcts-engine-p3/red-p4.md` ｜ 驗證 log `../mcts-dual-system-records/mcts-engine-p3/verify-p4-r1.log` ｜ 階段完整驗收報告 `../mcts-dual-system-records/mcts-engine-p3/acceptance-run-p4.md`

## 1. 已做的決定
- **雙設定零漂移與 Python 3.9 相容解析**：新增宣告式 `setup.cfg`（含 `package_dir = \n = src`、`packages = find:`、`python_requires = >=3.9`、空 `install_requires`、`[options.packages.find] where = src` 與 `[options.package_data] mcts_engine.schemas = *.json`）以支援 `/usr/bin/python3`（setuptools 58.0.4），並於 `pyproject.toml` 補齊 `[tool.setuptools.package-data] "mcts_engine.schemas" = ["*.json"]`。`tests/test_package_wheel.py` 以純標準函式庫實作嚴謹 TOML 解析器與 `ConfigParser(interpolation=None)` 雙向比對，不使用 `skipTest`。
- **隔離式離線 `build_wheel` 與外部載入驗證**：測試將 `pyproject.toml`、`setup.cfg`（存在時才複製）與 `src/`（排除 `__pycache__`、`*.pyc`、`*.egg-info`）複製至 `./.scratch/` 子目錄執行 `setuptools.build_meta.build_wheel`，檢查 `.whl` 內 `mcts_engine/schemas/__init__.py` 與 5 份 `.schema.json` SHA-256 及無 `Requires-Dist:` 後，解壓至獨立 `.scratch/` 目錄並由不含 `src/` 之外部 `cwd` 子程序載入驗證全部 5 份 Schema。

## 2. 已驗證／未驗證
- **已驗證（受測 SHA：`64c0329c47b1213fbb3d65f8f5651fe2c1427413`，基準 SHA：`83b22f26475e5639066406ee290bd8a99bc74a8c`，完整輸出見 `../mcts-dual-system-records/mcts-engine-p3/verify-p4-r1.log`）**：
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /usr/bin/python3 -m unittest discover -s tests -p "test_package_*.py" -v`（3.9.6）→ 通過（6 tests OK，0.464s）
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /opt/homebrew/bin/python3 -m unittest discover -s tests -p "test_package_*.py" -v`（3.15.2）→ 通過（6 tests OK，0.662s）
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /opt/homebrew/bin/python3 -m unittest discover -s tests -v`（3.15.2）→ 通過（225 tests OK，904.713s）
  - `PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3 scripts/verify_bdd_trace.py --root .`（3.9.6）→ 通過（`PASS: verify_bdd_trace (0 findings)`）
  - `PYTHONDONTWRITEBYTECODE=1 /opt/homebrew/bin/python3 scripts/verify_bdd_trace.py --root .`（3.15.2）→ 通過（`PASS: verify_bdd_trace (0 findings)`）
  - `PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3 scripts/verify_arch.py --all --require-clean-git`（3.9.6）→ 通過（`PASS`）
  - `PYTHONDONTWRITEBYTECODE=1 /opt/homebrew/bin/python3 scripts/verify_arch.py --all --require-clean-git`（3.15.2）→ 通過（`PASS`）
  - `ac_trace.py --red MCTSP3_S04_1 MCTSP3_S04_2 --phase mcts-engine-p3-p4 ... --report ../mcts-dual-system-records/mcts-engine-p3/red-p4.md` → 通過（exit 0，紅燈 SHA `d9f17e64f1e8cad9c7b206432af0744d1e6b154a`）
  - `ac_trace.py --run ... --red-evidence ../mcts-dual-system-records/mcts-engine-p3/red-p3.md --red-evidence ../mcts-dual-system-records/mcts-engine-p3/red-p4.md --report ../mcts-dual-system-records/mcts-engine-p3/acceptance-run-p4.md` → 通過（exit 0，`結論：通過`，必驗 4/4 通過，`MCTSP3_S04_1`／`MCTSP3_S04_2` 皆通過）
- **未驗證**：
  - `S05`–`S18` 後續里程碑案例 → 原因：已列入 `acceptance-approval-v1.md` 核准延後項目，屬 M5–M11 範圍。

## 3. 下一步
1. 整合者將 `workflow-records` 紀錄分支新增之 `red-p4.md`、`verify-p4-r1.log`、`acceptance-run-p4.md`、`handoff-p4.md` 提交並推送後，依基準 `83b22f26475e5639066406ee290bd8a99bc74a8c` 與受審 SHA `64c0329c47b1213fbb3d65f8f5651fe2c1427413` 啟動審查與審計。
2. 審查通過後依 4.5／4.6 squash 合併回 `feat/mcts-engine-p3` 並完成整合驗證。

## 4. 環境設定（嚴禁寫入密碼或 Token）
- 需準備 Python 3.9（`/usr/bin/python3`，setuptools 58.0.4）與 Python 3.15（`/opt/homebrew/bin/python3`，setuptools 84.2.1），執行時需設定 `PYTHONDONTWRITEBYTECODE=1` 與 `PYTHONPATH=src`。
