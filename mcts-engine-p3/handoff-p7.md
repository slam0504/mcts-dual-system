# 交接紀錄：mcts-engine-p3-p7

- **一句話結論**：待審查（分支 `feat/mcts-engine-p3-p7` 已完成 `overlay.py` 共用底層 `atomic_write_private_bytes` 抽離與 `atomic_write_private_json` 委派，通過雙版本 `test_distill_overlay_write.py`、`test_trajectory*.py`、`test_package_save_tree_hook.py`、免寫檔沙盒單測、Python 3.15.2 全倉 239 項測試與完整 `ac_trace.py --run` 驗收；最新受審 SHA：`4733c68bcd71744a9f744fd6bb6821329d486b96`，紅燈 SHA：`f547544fd7ca04d5b5ca579c418d3a88d7839809`）
- **關鍵事實（最多 5 行）**：
  1. 僅異動 M7 允許白名單 3 檔：`src/mcts_engine/overlay.py`、`tests/test_distill_overlay_write.py`、`docs/acceptance/mcts-engine-p3.tests.md`；紅燈至 HEAD 之 `git diff f547544fd7ca04d5b5ca579c418d3a88d7839809 HEAD -- tests/` 完全空白（綠燈僅改 `src/mcts_engine/overlay.py`）。
  2. 完成共用原子寫檔底層抽離：`atomic_write_private_bytes` 依序驗證 `validate_relative_private_path(rel_path)`、`isinstance(data, (bytes, bytearray, memoryview))`（非位元組拋 `ContractViolation`）、四個 hook callable 檢查（非 callable 拋 `ContractViolation`），轉為 `bytes(data)` 後共用 `_validate_private_root_dir`、`resolve_private_file_path`、`before_open_hook` 及 `_supports_anchored_dir_fd()` 分派 `_atomic_write_with_dir_fd`／`_atomic_write_fallback`（零複製底層安全邏輯）；`atomic_write_private_json` 驗證 `rel_path`、`Mapping` 與有限 JSON 序列化後直接委派 `atomic_write_private_bytes`。
  3. 雙版本與全倉實測全數通過：免寫檔沙盒單測 `test_in_memory_validation_guards_without_disk_writes`（3.9.6 與 3.15.2 均 OK）、`test_distill_overlay_write.py`（雙版本 3 tests OK）、`test_trajectory*.py`（雙版本 7 tests OK）、`test_package_save_tree_hook.py`（雙版本 1 test OK）、Python 3.15.2 全倉 `unittest discover -s tests -v`（239 tests OK，`967.206s`）、雙版本 `verify_bdd_trace.py`（`0 findings`）與 `verify_arch.py --all --require-clean-git`（`PASS`），完整輸出見 `../mcts-dual-system-records/mcts-engine-p3/verify-p7-r1.log`。
  4. `ac_trace.py --red` 產生 `../mcts-dual-system-records/mcts-engine-p3/red-p7.md`（exit `0`、`結論：通過`，`MCTSP3_S09_1` 與 `MCTSP3_S09_2` 皆 `failure｜AssertionError`）；完整 `ac_trace.py --run`（累計 `red-p3.md`..`red-p7.md`）產生 `../mcts-dual-system-records/mcts-engine-p3/acceptance-run-p7.md`（exit `0`、`結論：通過`，HEAD `4733c68bcd71744a9f744fd6bb6821329d486b96`，必驗 4/4 與 `MCTSP3_S04_1`–`MCTSP3_S09_2` 全數通過）。
  5. 已推送 `4733c68bcd71744a9f744fd6bb6821329d486b96` 至 `origin/feat/mcts-engine-p3-p7`，工作樹完全乾淨；唯讀無寫檔沙盒可直接執行 `tests.test_distill_overlay_write.DistillOverlayWriteTests.test_in_memory_validation_guards_without_disk_writes`（exit `0`）。

- **目前狀態**：待審查（分支：`feat/mcts-engine-p3-p7`，最新受審 SHA：`4733c68bcd71744a9f744fd6bb6821329d486b96`，紅燈 SHA：`f547544fd7ca04d5b5ca579c418d3a88d7839809`）
- **基準起點**：`mcts-engine-p3-base-v7`（`4bbe9382f109c52f9b5cc8a6b56c700c50364787`）
- **相關連結**：規劃書 `mcts-engine-p3-plan-v1` ｜ 票單 `mcts-engine-p3-plan-v1` ｜ 紅燈證據 `../mcts-dual-system-records/mcts-engine-p3/red-p7.md` ｜ R1 驗證 log `../mcts-dual-system-records/mcts-engine-p3/verify-p7-r1.log` ｜ 階段完整驗收報告 `../mcts-dual-system-records/mcts-engine-p3/acceptance-run-p7.md`

## 1. 已做的決定
- **`overlay.py` 單一共用底層抽離（零複製）**：
  - 新增 `atomic_write_private_bytes(private_root, rel_path, data, *, before_open_hook=None, before_write_hook=None, before_replace_hook=None, before_commit_hook=None) -> Path`，接受 `bytes`/`bytearray`/`memoryview`，集中處理相對路徑檢查、hook callable 驗證、`_validate_private_root_dir`、`resolve_private_file_path`、`before_open_hook` 與 `dir_fd`／`fallback` 分派。
  - `atomic_write_private_json` 先做 `validate_relative_private_path(rel_path)`、`isinstance(payload, Mapping)` 與 `json.dumps(..., allow_nan=False) + "\n"` 序列化後，直接委派 `atomic_write_private_bytes(...)`，維持 Phase 2 錯誤類型、檢查順序與 4 階段 hook 行為 100% 一致。
- **測試設計（`tests/test_distill_overlay_write.py`）**：
  - `MCTSP3_S09_1` 涵蓋 `bytes`/`bytearray`/`memoryview`/空位元組寫入巢狀 `.jsonl` 讀回一致、`atomic_write_private_json` `wraps` 委派確認、`dir_fd` 與 `_supports_anchored_dir_fd=False` fallback 雙路徑之四階段 hook 順序、既有檔不覆寫與四階段 hook 拋 `RuntimeError` 時零目標檔／零 `.tmp` 殘留。
  - `MCTSP3_S09_2` 涵蓋非位元組輸入與非 callable hook（`ContractViolation`）、路徑穿越／絕對路徑／`~`／隱藏檔（`UnsafePrivatePath`）、symlink `private_root`／中間目錄／目標葉節點於 `dir_fd` 與 fallback 雙路徑攔截且公開目錄零寫入，以及 `require_private_dir` 強制公開模式（`ForcedPublicMode`）與缺失私密目錄（`PrivateDirUnavailable`）。
  - 另附無磁碟寫入之 `test_in_memory_validation_guards_without_disk_writes`（不含 `MCTSP3_` 前綴）供唯讀沙盒直接驗證記憶體前置守衛。

## 2. 已驗證／未驗證
- **已驗證（受測 SHA：`4733c68bcd71744a9f744fd6bb6821329d486b96`，基準 SHA：`4bbe9382f109c52f9b5cc8a6b56c700c50364787`，完整輸出見 `../mcts-dual-system-records/mcts-engine-p3/verify-p7-r1.log`）**：
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /usr/bin/python3 -m unittest tests.test_distill_overlay_write.DistillOverlayWriteTests.test_in_memory_validation_guards_without_disk_writes -v`（3.9.6）→ 通過（1 test OK）
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /opt/homebrew/bin/python3 -m unittest tests.test_distill_overlay_write.DistillOverlayWriteTests.test_in_memory_validation_guards_without_disk_writes -v`（3.15.2，標準唯讀沙盒可執行）→ 通過（1 test OK）
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /usr/bin/python3 -m unittest discover -s tests -p "test_distill_overlay_write.py" -v`（3.9.6）→ 通過（3 tests OK）
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /opt/homebrew/bin/python3 -m unittest discover -s tests -p "test_distill_overlay_write.py" -v`（3.15.2）→ 通過（3 tests OK）
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /usr/bin/python3 -m unittest discover -s tests -p "test_trajectory*.py" -v`（3.9.6）→ 通過（7 tests OK）
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /opt/homebrew/bin/python3 -m unittest discover -s tests -p "test_trajectory*.py" -v`（3.15.2）→ 通過（7 tests OK）
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /usr/bin/python3 -m unittest discover -s tests -p "test_package_save_tree_hook.py" -v`（3.9.6 與 3.15.2）→ 各通過（1 test OK）
  - `PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3 scripts/verify_bdd_trace.py --root .` 與 `/opt/homebrew/bin/python3 scripts/verify_bdd_trace.py --root .` → 通過（`PASS: verify_bdd_trace (0 findings)`）
  - `PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3 scripts/verify_arch.py --all --require-clean-git --root .` 與 `/opt/homebrew/bin/python3 scripts/verify_arch.py --all --require-clean-git --root .` → 通過（`PASS`）
  - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /opt/homebrew/bin/python3 -m unittest discover -s tests -v`（3.15.2 全套 discover）→ 通過（239 tests OK，967.206s）
  - `ac_trace.py --red MCTSP3_S09_1 MCTSP3_S09_2 --phase mcts-engine-p3-p7 ... --report ../mcts-dual-system-records/mcts-engine-p3/red-p7.md` → 通過（exit 0，紅燈 SHA `f547544fd7ca04d5b5ca579c418d3a88d7839809`，2 筆皆 `failure｜AssertionError`）
  - `ac_trace.py --run ... --red-evidence red-p3.md..red-p7.md --report ../mcts-dual-system-records/mcts-engine-p3/acceptance-run-p7.md` → 通過（exit 0，`結論：通過`，HEAD `4733c68bcd71744a9f744fd6bb6821329d486b96`，必驗 4/4 與 `MCTSP3_S04_1`–`MCTSP3_S09_2` 全數通過）
- **未驗證**：
  - `S10`–`S18` 後續里程碑案例 → 原因：已列入 `acceptance-approval-v1.md` 核准延後項目，屬 M8–M11 範圍。

## 3. 下一步
1. 整合者將 `workflow-records` 紀錄分支之 `red-p7.md`、`verify-p7-r1.log`、`acceptance-run-p7.md`、`handoff-p7.md` 提交並推送後，依基準 `4bbe9382f109c52f9b5cc8a6b56c700c50364787` 與受審 SHA `4733c68bcd71744a9f744fd6bb6821329d486b96` 啟動三關卡審查。
2. 審查與審計通過後依 4.5／4.6 squash 合併回 `feat/mcts-engine-p3` 並推進 M8（`p8`）。

## 4. 環境設定（嚴禁寫入密碼或 Token）
- 需準備 Python 3.9（`/usr/bin/python3`）與 Python 3.15（`/opt/homebrew/bin/python3`），執行時需設定 `PYTHONDONTWRITEBYTECODE=1` 與 `PYTHONPATH=src`；磁碟寫入測試於 `.scratch/` 建立隔離暫存目錄，而 `test_in_memory_validation_guards_without_disk_writes` 可於無寫檔唯讀沙盒內直接執行。
