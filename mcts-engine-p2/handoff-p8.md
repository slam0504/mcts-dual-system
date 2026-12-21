M8（p8，`L4 私密軌跡紀錄與落盤` 高風險獨立切片）已完成 R2 修正（受審頂端 `9339562eade76b9619a1e66a5b669c60f897f8c6`）：以寫入前存在檢查與核心原子 `O_CREAT | O_EXCL | O_NOFOLLOW` 目的檔獨占保留消除同名一般檔案覆寫與 TOCTOU 競爭，補齊後備分支覆蓋並通過雙版本 Python 全套 183/183 測試與架構檢查後推送遠端。

- **嚴格檔案邊界與零刪行測試核對**：`git diff --name-status 0074902212739b6e3bc0d8ef2f3803be9dc29731 9339562eade76b9619a1e66a5b669c60f897f8c6` 僅含 `src/mcts_engine/overlay.py`、`src/mcts_engine/trajectory.py`、`tests/test_trajectory_overlay.py`、`tests/test_trajectory_store.py` 四個允許檔案；`git diff --numstat dff37136fdb89bd63db9815667b39bc2d60ceb96 9339562eade76b9619a1e66a5b669c60f897f8c6 -- tests/` 為 `239` 新增／`0` 刪除行，保留 `dff3713` 與 `5684809` 完整祖先鏈，7 支測試方法與 `docs/acceptance/mcts-engine-p2.tests.md` 100% 一對一吻合。
- **R2 同名目的檔防覆寫與核心 `O_CREAT | O_EXCL` 競爭攔截（解決 `review-p8-r1.md`／`audit-m8-r1.md` 唯一阻塞項）**：`_atomic_write_with_dir_fd` 與 `_atomic_write_fallback` 於寫入暫存檔前先拒絕任何既有同名目的項目（含一般檔案、symlink、目錄與特殊檔，拋出 `UnsafePrivatePath` 且不建暫存檔）；於 `before_replace_hook` 與目錄／父區段 `(st_dev, st_ino)` 重驗通過後、`os.replace` 前，再以 `os.open(..., O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW, 0o600)` 原子獨占保留目的檔名並核對 `(st_dev, st_ino)` 後才執行 `os.replace`（`dir_fd` 分支完整保留 C10 `os.replace(src_dir_fd, dst_dir_fd)`），確保既有或競爭新建檔案的內容與 inode 100% 不被覆寫或誤刪。
- **純新增同名碰撞、競爭新建一般檔案與後備分支回歸測試（回應 `audit-m8-r1.md` `[建議]`）**：於 `test_MCTS_S08_4` 純新增預設檔名、`save_from_tree` 與自訂 `rel_path` 既有一般檔案碰撞保護斷言，並強制切入 `_atomic_write_fallback` 驗證正常落盤（通過 `trajectory.schema.json`）與同名碰撞保護；於 `test_MCTS_S08_7` 純新增 `dir_fd` 與後備分支下 `before_replace_hook` 競爭新建一般檔案、植入 leaf symlink 與替換目錄為外部 symlink 之攔截與零殘留／零洩漏斷言。
- **C10 三態解析、公開邊界與同父 `Chosen`／`Rejected` 配對契約**：完整維持 `KEV_HARNESS_PRIVATE_DIR` 三態解析、`repo_root` 與公開子目錄／symlink 拒絕、C10 檢查優先序（公開或不可用時優先拋出 `ForcedPublicMode`／`UnsafePrivatePath`／`PrivateDirUnavailable`，無同父 `Rejected` 時回傳 `no_rejected_branches` 不寫檔）及 `storage_mode="private"`、`synthetic=False` Schema 驗證。
- **雙版本 Python 全套回歸與乾淨工作樹架構檢查通過**：於 `PY_OLD`（Python 3.9.6）與 `PY_NEW`（Python 3.15.2）執行專項測試（`3/3` 與 `4/4` `OK`）、全套測試（`183/183` `OK`）與 `scripts/verify_arch.py --all --require-clean-git`（`PASS`）皆通過，工作樹 `git status --porcelain --untracked-files=all` 為空，並已推送 `origin/feat/mcts-engine-p2-p8`。

## 目前狀態

| 項目 | 內容 |
|---|---|
| 階段／里程碑 | `p8` / `M8: L4 私密軌跡紀錄與落盤`（高風險獨立切片，R2 待審） |
| 分支／Worktree | `feat/mcts-engine-p2-p8`（`../mcts-dual-system-p8`） |
| 基準 Commit SHA | `0074902212739b6e3bc0d8ef2f3803be9dc29731`（`mcts-engine-p2-base-v4`） |
| Beat 1 紅燈 SHA | `dff37136fdb89bd63db9815667b39bc2d60ceb96`（`red-p8.md`，`--pattern "test_*.py"`） |
| R1 受審 SHA | `56848093e1bdb6748e95c01790ac9cdfda601c50`（`review-p8-r1.md`） |
| 最新受審頂端 SHA（R2） | `9339562eade76b9619a1e66a5b669c60f897f8c6` |
| 變更檔案 | `src/mcts_engine/overlay.py`、`src/mcts_engine/trajectory.py`、`tests/test_trajectory_overlay.py`、`tests/test_trajectory_store.py` |

## 已做的決定

- **雙階段防覆寫與核心 `O_CREAT | O_EXCL | O_NOFOLLOW` 目的檔獨占保留（R2）**：寫入暫存檔前先透過 `os.stat(..., dir_fd=target_dir_fd, follow_symlinks=False)`（`dir_fd` 分支）與 `os.path.lexists`（後備分支）阻擋任何既有目的項目；替換前再以核心原子 `O_CREAT | O_EXCL | O_NOFOLLOW` 建立 `0o600` 獨占佔位檔、核對 `(st_dev, st_ino)` 一致後執行 `os.replace`，`finally` 僅於 `(st_dev, st_ino)` 吻合本行程佔位檔（且後備分支確認目錄鏈未遭替換）時才清理佔位檔，澈底消除 TOCTOU 覆寫與誤刪風險。
- **macOS 系統頂層 symlink 前綴正規化與末段 symlink 保留**：透過 `_anchor_leaf_path` 先解析父目錄前綴（相容 macOS 暫存目錄頂層系統 symlink），同時保留私密根目錄末段與詞法正規化目標本身的 symlink 身分供 `is_symlink()`、`os.lstat` 與 `O_NOFOLLOW` 檢查，確保指向公開目錄或外部目錄的 symlink 私密根一律拋出 `UnsafePrivatePath`。
- **跨 Python 3.9／3.15 之 POSIX `dir_fd` 錨定寫入與後備分支雙軌覆蓋**：統一採用 `os.stat(name, dir_fd=..., follow_symlinks=False)` 搭配 `os.open(..., O_RDONLY | O_DIRECTORY | O_NOFOLLOW)` 與 `os.replace(..., src_dir_fd=..., dst_dir_fd=...)`，並於測試顯式驗證 `_supports_anchored_dir_fd -> False` 時 `_atomic_write_fallback` 之正常落盤、同名碰撞與競爭防護。

## 已驗證／未驗證

- **已驗證（於 `9339562eade76b9619a1e66a5b669c60f897f8c6`）**：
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
  - 邊界與紅燈追溯核對：
    - `git diff --name-status 0074902212739b6e3bc0d8ef2f3803be9dc29731 9339562eade76b9619a1e66a5b669c60f897f8c6` → 僅 M8 允許之 4 檔。
    - `git diff --numstat dff37136fdb89bd63db9815667b39bc2d60ceb96 9339562eade76b9619a1e66a5b669c60f897f8c6 -- tests/` → `239 0 tests/test_trajectory_store.py`（刪除行數 `0`）。
    - Beat 1 紅燈證據：`../mcts-dual-system-records/mcts-engine-p2/red-p8.md`（於 `dff37136fdb89bd63db9815667b39bc2d60ceb96`，exit `0`，`結論：通過`）。
- **待執行（審查與整合合併閘門）**：
  - 由整合者對 `9339562eade76b9619a1e66a5b669c60f897f8c6` 執行第 2 輪獨立唯讀審查（`review-p8-r2.md`）與里程碑審計，通過後 commit 紀錄分支並於整合分支 `feat/mcts-engine-p2` 執行 4.5 squash 合併與 4.6 完整 `ac_trace.py --run` 驗證。

## 下一步

1. 對受審 SHA `9339562eade76b9619a1e66a5b669c60f897f8c6` 執行第 2 輪獨立唯讀審查（`review-p8-r2.md`）。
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
- `../mcts-dual-system-records/mcts-engine-p2/partial-run-p8-r2.md`
- `../mcts-dual-system-records/mcts-engine-p2/review-p8-r1.md`
