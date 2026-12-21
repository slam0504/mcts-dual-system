M8（p8，`L4 私密軌跡紀錄與落盤` 高風險獨立切片）已完成兩拍式 TDD（Beat 1 真紅燈 `dff37136fdb89bd63db9815667b39bc2d60ceb96` → Beat 2 完整實作 `56848093e1bdb6748e95c01790ac9cdfda601c50`）、雙版本 Python 全套 183/183 測試與架構檢查並推送遠端。

- **嚴格檔案邊界與零刪改測試核對**：`git diff --name-status 0074902212739b6e3bc0d8ef2f3803be9dc29731 56848093e1bdb6748e95c01790ac9cdfda601c50` 僅含 `src/mcts_engine/overlay.py`、`src/mcts_engine/trajectory.py`、`tests/test_trajectory_overlay.py`、`tests/test_trajectory_store.py` 四個允許檔案；`git diff --numstat dff37136fdb89bd63db9815667b39bc2d60ceb96 56848093e1bdb6748e95c01790ac9cdfda601c50 -- tests/` 為空（`0` 新增／`0` 刪除行），7 支測試方法與 `docs/acceptance/mcts-engine-p2.tests.md` 100% 一對一吻合。
- **Beat 1 真紅燈採證（`dff37136fdb89bd63db9815667b39bc2d60ceb96`）**：類別建構子與 `TrajectoryStore.from_config` 完整可建構，僅於目標行為方法拋出 `NotImplementedError("M8 Beat 1 red stub")`，執行 `ac_trace.py --red MCTS_S08_1..MCTS_S08_7 --phase mcts-engine-p2-p8`（`--pattern "test_*.py"`）通過並留存 `../mcts-dual-system-records/mcts-engine-p2/red-p8.md`。
- **C10 三態解析、公開邊界與 `dir_fd`／`O_NOFOLLOW` 防競爭原子落盤**：`overlay.py` 實作 `KEV_HARNESS_PRIVATE_DIR` 三態解析（空字串與純空白強制公開並忽略既有 `.private/`）、拒絕 `repo_root` 與非 `.private` 公開子目錄及各類 symlink、拒絕穿越／隱藏區段／逃逸 symlink，並以 `O_NOFOLLOW` 開啟 `dir_fd`、核對 `lstat`/`fstat` `(st_dev, st_ino)` 與 `os.replace(..., src_dir_fd=..., dst_dir_fd=...)` 防禦檢查後目錄或目標檔遭替換為外部 symlink 之競爭（失敗時於原 `dir_fd` 清除暫存檔，外部與公開目錄零殘留）。
- **C10 檢查優先序與同父 `Chosen`／`Rejected` 配對契約**：`TrajectoryLogger` 僅擷取同時具備 `>= 1` 筆合規 `Chosen` 與 `>= 1` 筆淘汰／違規 `Rejected` 之同父配對並輸出嚴格 4 欄位 branch 結構；`TrajectoryStore` 依序先驗 `tree_id`/相對路徑與 `require_private_dir`（公開或不可用時無論有無 `Rejected` 皆優先拋出 `ForcedPublicMode`、`UnsafePrivatePath` 或 `PrivateDirUnavailable`），再判定無 `Rejected` 回傳 `no_rejected_branches`、以及落盤前 `schema_check.assert_valid(..., "trajectory.schema.json")`（恆為 `storage_mode="private"`、`synthetic=False`）。
- **雙版本 Python 與唯讀沙盒相容驗證全數通過**：測試全程採用 `tempfile.TemporaryDirectory()`（零寫入工作樹 `.scratch/`），於 `PY_OLD`（Python 3.9.6）與 `PY_NEW`（Python 3.15.2）執行專項測試（7/7 `OK`）、全套測試（183/183 `OK`）與 `scripts/verify_arch.py --all --require-clean-git`（`PASS`）皆通過，並完成 `git push origin feat/mcts-engine-p2-p8`。

## 目前狀態

| 項目 | 內容 |
|---|---|
| 階段／里程碑 | `p8` / `M8: L4 私密軌跡紀錄與落盤`（高風險獨立切片，R1 待審） |
| 分支／Worktree | `feat/mcts-engine-p2-p8`（`../mcts-dual-system-p8`） |
| 基準 Commit SHA | `0074902212739b6e3bc0d8ef2f3803be9dc29731`（`mcts-engine-p2-base-v4`） |
| Beat 1 紅燈 SHA | `dff37136fdb89bd63db9815667b39bc2d60ceb96`（`red-p8.md`，`--pattern "test_*.py"`） |
| 最新受審頂端 SHA（R1） | `56848093e1bdb6748e95c01790ac9cdfda601c50` |
| 變更檔案 | `src/mcts_engine/overlay.py`、`src/mcts_engine/trajectory.py`、`tests/test_trajectory_overlay.py`、`tests/test_trajectory_store.py` |

## 已做的決定

- **macOS 系統頂層 symlink 前綴正規化與末段 symlink 保留**：透過 `_anchor_leaf_path` 先解析父目錄前綴（相容 macOS 暫存目錄頂層系統 symlink），同時保留私密根目錄末段與詞法正規化目標本身的 symlink 身分供 `is_symlink()`、`os.lstat` 與 `O_NOFOLLOW` 檢查，確保指向公開目錄或外部目錄的 symlink 私密根一律拋出 `UnsafePrivatePath`。
- **跨 Python 3.9／3.15 之 POSIX `dir_fd` 錨定寫入**：Python 3.9 的 `os.lstat` 未列入 `os.supports_dir_fd`，故統一採用 `os.stat(name, dir_fd=..., follow_symlinks=False)` 搭配 `os.open(..., O_RDONLY | O_DIRECTORY | O_NOFOLLOW)`（同時涵蓋 Linux `ELOOP`、macOS `ENOTDIR` 與 BSD `EMLINK`）及 `os.replace(..., src_dir_fd=..., dst_dir_fd=...)`，於 `before_open_hook` 與 `before_replace_hook` 替換競爭下均確保外部目錄零寫入、原目錄暫存檔零殘留且既有無關檔案零覆寫／零刪除；非 `dir_fd` 平台則退回 `lstat`＋`realpath` 雙重重驗後 `os.replace`。
- **待驗證假設 A7 與 C10 優先序對齊**：確認 `schemas/trajectory.schema.json` 之 `#/$defs/branch` 為 `additionalProperties: false` 且僅允許 `node_id`、`parent_node_id`、`action_id`、`value` 四欄（剝離 `TrajectoryStep` 之 `depth` 與 `visits`），且 `_check_trajectory_semantics` 要求每筆 `rejected.parent_node_id` 必出現在 `chosen.parent_node_id`；`TrajectoryStore` 嚴格在檢查 `rejected` 是否為空之前先執行 `validate_tree_id`、`require_private_dir` 與公開樹邊界檢查。

## 已驗證／未驗證

- **已驗證（於 `56848093e1bdb6748e95c01790ac9cdfda601c50`）**：
  - `PY_OLD`（Python 3.9.6）：
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src "$PY_OLD" -m unittest discover -s tests -p "test_trajectory_overlay.py" -v` → 3/3 `OK`。
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src "$PY_OLD" -m unittest discover -s tests -p "test_trajectory_store.py" -v` → 4/4 `OK`。
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src "$PY_OLD" -m unittest discover -s tests -v` → 183/183 `OK`。
    - `PYTHONDONTWRITEBYTECODE=1 "$PY_OLD" scripts/verify_arch.py --all --require-clean-git` → `PASS`。
  - `PY_NEW`（Python 3.15.2）：
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src "$PY_NEW" -m unittest discover -s tests -p "test_trajectory_overlay.py" -v` → 3/3 `OK`。
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src "$PY_NEW" -m unittest discover -s tests -p "test_trajectory_store.py" -v` → 4/4 `OK`。
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src "$PY_NEW" -m unittest discover -s tests -v` → 183/183 `OK`。
    - `PYTHONDONTWRITEBYTECODE=1 "$PY_NEW" scripts/verify_arch.py --all --require-clean-git` → `PASS`。
  - BDD 追溯對照：
    - Beat 1 紅燈證據：`../mcts-dual-system-records/mcts-engine-p2/red-p8.md`（於 `dff37136fdb89bd63db9815667b39bc2d60ceb96`，exit `0`，`結論：通過`）。
    - Beat 2 指定案例部分驗收：`../mcts-dual-system-records/mcts-engine-p2/partial-run-p8-r1.md`（於 `56848093e1bdb6748e95c01790ac9cdfda601c50`，exit `3`，`結論：通過`，7 案全過）。
- **待執行（審查與整合合併閘門）**：
  - 由整合者對 `56848093e1bdb6748e95c01790ac9cdfda601c50` 執行獨立唯讀審查與里程碑審計，通過後 commit 紀錄分支並於整合分支 `feat/mcts-engine-p2` 執行 4.5 squash 合併與 4.6 完整 `ac_trace.py --run` 驗證。

## 下一步

1. 對受審 SHA `56848093e1bdb6748e95c01790ac9cdfda601c50` 執行第 1 輪獨立唯讀審查（`review-p8-r1.md`）。
2. 審查通過後由整合者提交紀錄分支並於整合分支執行 4.5 squash 合併與 4.6 整合驗證。

## 環境設定

- 必要環境變數：`PYTHONDONTWRITEBYTECODE=1`、`PYTHONPATH=src`
- 雙版本直譯器：`PY_OLD`（Python 3.9.6）與 `PY_NEW`（Python 3.15.2）

## 相關連結

- `docs/acceptance/mcts-engine-p2.md`
- `docs/acceptance/mcts-engine-p2.tests.md`
- `docs/plans/mcts-engine-p2.md`
- `schemas/trajectory.schema.json`
- `features/trajectory-private-isolation.feature`
- `src/mcts_engine/overlay.py`
- `src/mcts_engine/trajectory.py`
- `tests/test_trajectory_overlay.py`
- `tests/test_trajectory_store.py`
- `../mcts-dual-system-records/mcts-engine-p2/red-p8.md`
- `../mcts-dual-system-records/mcts-engine-p2/partial-run-p8-r1.md`
