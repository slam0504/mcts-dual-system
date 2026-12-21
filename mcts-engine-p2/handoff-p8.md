M8（p8，`L4 私密軌跡紀錄與落盤` 高風險獨立切片）已完成 R3 修正（受審頂端 `d2c546d1b0c1092dc63e308b89b7811cbfbfe4b4`）：移除兩階段佔位檔與無條件覆寫之 `os.replace`，改以單一核心系統呼叫原子不覆寫硬連結（`os.link` + 暫存檔 `os.unlink`）完成最終提交，補齊緊鄰 `os.link` 前之 `before_commit_hook` 競爭實測與後備分支目錄替換隔離暫存檔斷言，並通過雙版本 Python 全套 183/183 測試與乾淨工作樹架構檢查後推送遠端。

- **嚴格檔案邊界與紅燈後零刪行核對**：`git diff --name-status 0074902212739b6e3bc0d8ef2f3803be9dc29731 d2c546d1b0c1092dc63e308b89b7811cbfbfe4b4` 僅含 `src/mcts_engine/overlay.py`、`src/mcts_engine/trajectory.py`、`tests/test_trajectory_overlay.py`、`tests/test_trajectory_store.py` 四個允許檔案；`git diff --numstat dff37136fdb89bd63db9815667b39bc2d60ceb96 d2c546d1b0c1092dc63e308b89b7811cbfbfe4b4 -- tests/` 為 `518` 新增／`0` 刪除行，保留 `dff3713`、`5684809`、`9339562` 完整祖先鏈，7 支測試方法與 `docs/acceptance/mcts-engine-p2.tests.md` 一對一吻合。
- **單一核心原子不覆寫硬連結發布（根治 `review-p8-r2.md`／`audit-m8-r2.md` 唯一阻塞項）**：`_supports_anchored_dir_fd()` 納入 `os.link in os.supports_dir_fd`；`_atomic_write_with_dir_fd` 與 `_atomic_write_fallback` 完全移除目的佔位檔建立、`os.replace` 及 `finally` 中任何對目的檔名的 `os.unlink`，改於暫存檔完整寫入、`fsync` 與目錄／暫存檔 `(st_dev, st_ino)` 核對後，透過單一不可分割核心 `os.link`（支援時帶 `follow_symlinks=False`；`dir_fd` 分支帶 `src_dir_fd=target_dir_fd, dst_dir_fd=target_dir_fd`）將暫存檔原子掛載至目的名稱，成功後立即 `os.unlink` 暫存檔（使正式檔 `st_nlink == 1`），若提交瞬間目的名稱已存在任何目錄項目（一般檔案、有效或懸空 symlink、子目錄），核心原子回傳 `EEXIST` 並轉拋 `UnsafePrivatePath`，`finally` 僅清理本行程暫存檔、絕不觸碰目的名稱。
- **緊鄰 `os.link` 前之 `before_commit_hook` 競爭實測與後備分支暫存檔殘留邊界（回應 `review-p8-r2.md` 阻塞與建議）**：於所有 Python `stat`/`lstat` 檢查結束後、`os.link` 正上方緊鄰處新增 `before_commit_hook`，在 `test_MCTS_S08_7` 分別對 `dir_fd` 與後備分支實測最終提交瞬間植入同名無關一般檔案、懸空 symlink 與指向既有外部檔案之 symlink，驗證均拋出 `UnsafePrivatePath` 且既有一般檔案／外部檔案內容、`(st_dev, st_ino)` 與 `st_nlink == 1` 完全不變且私密目錄無 `.tmp-*` 殘留；針對無 `dir_fd` 路徑式後備分支之目錄替換案例（`tree-race-fb-dir`），如實區分並斷言：外部 `honeypot_dir` 零寫入零洩漏、未提交正式軌跡檔，而遭移走的原私密目錄因後備分支拒絕跨遭替換之 symlink 路徑執行 `unlink` 以防誤刪外部檔案，僅隔離留存單一未提交之 `.tmp-trajectory-tree-race-fb-dir.json-*` 暫存檔（`dir_fd` 分支則由已開啟之 `target_dir_fd` 錨定清理達零 `.tmp-*` 殘留）。
- **C10 三態解析、公開邊界與同父 `Chosen`／`Rejected` 配對契約**：完整維持 `KEV_HARNESS_PRIVATE_DIR` 三態解析、`repo_root` 與公開子目錄／symlink 拒絕、C10 檢查優先序（公開或不可用時優先拋出 `ForcedPublicMode`／`UnsafePrivatePath`／`PrivateDirUnavailable`，無同父 `Rejected` 時回傳 `no_rejected_branches` 不寫檔）及 `storage_mode="private"`、`synthetic=False`、`st_nlink == 1` 與 `trajectory.schema.json` 驗證。
- **雙版本 Python 全套回歸與乾淨工作樹架構檢查通過**：於 `PY_OLD`（Python 3.9.6）與 `PY_NEW`（Python 3.15.2）實跑專項測試（`7/7` `OK`）、全套測試（`183/183` `OK`）與 `scripts/verify_arch.py --all --require-clean-git`（`PASS`）皆通過，工作樹 `git status --porcelain --untracked-files=all` 為空，並已推送 `origin/feat/mcts-engine-p2-p8`。

## 目前狀態

| 項目 | 內容 |
|---|---|
| 階段／里程碑 | `p8` / `M8: L4 私密軌跡紀錄與落盤`（高風險獨立切片，R3 待審） |
| 分支／Worktree | `feat/mcts-engine-p2-p8`（`../mcts-dual-system-p8`） |
| 基準 Commit SHA | `0074902212739b6e3bc0d8ef2f3803be9dc29731`（`mcts-engine-p2-base-v4`） |
| Beat 1 紅燈 SHA | `dff37136fdb89bd63db9815667b39bc2d60ceb96`（`red-p8.md`，`--pattern "test_*.py"`） |
| R1 受審 SHA | `56848093e1bdb6748e95c01790ac9cdfda601c50`（`review-p8-r1.md`） |
| R2 受審 SHA | `9339562eade76b9619a1e66a5b669c60f897f8c6`（`review-p8-r2.md`） |
| 最新受審頂端 SHA（R3） | `d2c546d1b0c1092dc63e308b89b7811cbfbfe4b4` |
| 變更檔案 | `src/mcts_engine/overlay.py`、`src/mcts_engine/trajectory.py`、`tests/test_trajectory_overlay.py`、`tests/test_trajectory_store.py` |

## 已做的決定

- **以核心原子不覆寫硬連結發布（`os.link` + `os.unlink`）取代佔位檔＋`os.replace`（R3）**：寫入前維持快速存在檢查避免無謂寫入暫存檔；暫存檔以 `O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW`（`0o600`）建立、記錄 `(st_dev, st_ino)`、寫入完整 UTF-8 JSON 並 `fsync` 後，直接呼叫核心原子不覆寫之 `os.link` 掛載目的檔名，成功後立即 `os.unlink` 暫存檔。因 POSIX `link`／`linkat` 在核心目錄鎖內原子拒絕任何已存在之目的項目（`EEXIST`），且 `finally` 完全不對目的檔名執行 `unlink`，從系統呼叫語意上保證最終提交瞬間亦不覆寫、不截斷、不誤刪任何既有無關檔案或外部 symlink 目標。
- **如實區分 `dir_fd` 分支與無 `dir_fd` 路徑式後備分支之暫存檔清理安全邊界（R3）**：`dir_fd` 分支全程以 `O_RDONLY | O_DIRECTORY | O_NOFOLLOW` 開啟並錨定目錄 descriptor，即使寫入中途私密根目錄在檔案系統名稱空間被移走並替換為外部 symlink，`finally` 仍透過原 `target_dir_fd` 精準清理該目錄內的 `.tmp-*` 暫存檔而達零殘留；無 `dir_fd` 的路徑式後備分支則必須以字串路徑操作，當 `_fallback_dir_chain_intact` 偵測到目錄鏈遭替換（如變為指向外部目錄的 symlink）時，刻意拒絕以原字串路徑呼叫 `os.unlink`，以防止跨 symlink 誤刪外部目錄檔案——此時外部與公開目錄保證零寫入零誤刪，僅於遭移走的原私密目錄內保留該筆未提交之隔離 `.tmp-*` 暫存檔。
- **macOS 系統頂層 symlink 前綴正規化與末段 symlink 保留**：透過 `_anchor_leaf_path` 先解析父目錄前綴（相容 macOS 暫存目錄頂層系統 symlink），同時保留私密根目錄末段與詞法正規化目標本身的 symlink 身分供 `is_symlink()`、`os.lstat` 與 `O_NOFOLLOW` 檢查，確保指向公開目錄或外部目錄的 symlink 私密根一律拋出 `UnsafePrivatePath`。

## 已驗證／未驗證

- **已驗證（於 `d2c546d1b0c1092dc63e308b89b7811cbfbfe4b4`）**：
  - `PY_OLD`（Python 3.9.6）：
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src "$PY_OLD" -m unittest discover -s tests -p "test_trajectory_*.py" -v` → 7/7 `OK`。
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src "$PY_OLD" -m unittest discover -s tests -v` → 183/183 `OK`。
    - `PYTHONDONTWRITEBYTECODE=1 "$PY_OLD" scripts/verify_arch.py --all --require-clean-git` → `PASS`。
  - `PY_NEW`（Python 3.15.2）：
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src "$PY_NEW" -m unittest discover -s tests -p "test_trajectory_*.py" -v` → 7/7 `OK`。
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src "$PY_NEW" -m unittest discover -s tests -v` → 183/183 `OK`。
    - `PYTHONDONTWRITEBYTECODE=1 "$PY_NEW" scripts/verify_arch.py --all --require-clean-git` → `PASS`。
  - 邊界與紅燈追溯核對：
    - `git diff --name-status 0074902212739b6e3bc0d8ef2f3803be9dc29731 d2c546d1b0c1092dc63e308b89b7811cbfbfe4b4` → 僅 M8 允許之 4 檔。
    - `git diff --numstat dff37136fdb89bd63db9815667b39bc2d60ceb96 d2c546d1b0c1092dc63e308b89b7811cbfbfe4b4 -- tests/` → `518 0 tests/test_trajectory_store.py`（刪除行數 `0`）。
    - `git status --porcelain --untracked-files=all` → 空輸出，且 `HEAD` 與 `origin/feat/mcts-engine-p2-p8` 皆為 `d2c546d1b0c1092dc63e308b89b7811cbfbfe4b4`。
- **待執行（審查與整合合併閘門）**：
  - 由整合者對 `d2c546d1b0c1092dc63e308b89b7811cbfbfe4b4` 執行第 3 輪獨立唯讀審查（`review-p8-r3.md`）與里程碑審計，通過後 commit 紀錄分支並於整合分支 `feat/mcts-engine-p2` 執行 4.5 squash 合併與 4.6 完整 `ac_trace.py --run` 驗證。

## 下一步

1. 對受審 SHA `d2c546d1b0c1092dc63e308b89b7811cbfbfe4b4` 執行第 3 輪獨立唯讀審查（`review-p8-r3.md`）。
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
- `../mcts-dual-system-records/mcts-engine-p2/partial-run-p8-r3.md`
- `../mcts-dual-system-records/mcts-engine-p2/review-p8-r1.md`
- `../mcts-dual-system-records/mcts-engine-p2/review-p8-r2.md`
