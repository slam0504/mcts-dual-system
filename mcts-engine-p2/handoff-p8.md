M8（p8，`L4 私密軌跡紀錄與落盤` 高風險獨立切片）已完成 R4 修正（受審頂端 `dd19abf4a903e50acc363a8b1d9a4565c67e4357`）：將無 `dir_fd` 後備寫入分支 `_atomic_write_fallback` 改為隔離子行程逐層 `os.chdir` + `os.stat(".")` 核心 `cwd` vnode 錨定並全程僅以不含路徑分隔符之單段裸檔名執行 `open`／`lstat`／`link`／`unlink`，根治暫存檔寫入期間之父目錄替換穿透視窗並達成零外部寫入與零 `.tmp-*` 殘留，通過雙版本 Python 全套 183/183 測試與乾淨工作樹架構檢查後推送遠端。

- **嚴格檔案邊界與紅燈後零刪行核對**：`git diff --name-status 0074902212739b6e3bc0d8ef2f3803be9dc29731 dd19abf4a903e50acc363a8b1d9a4565c67e4357` 僅含 `src/mcts_engine/overlay.py`、`src/mcts_engine/trajectory.py`、`tests/test_trajectory_overlay.py`、`tests/test_trajectory_store.py` 四個允許檔案；`git diff --numstat dff37136fdb89bd63db9815667b39bc2d60ceb96 dd19abf4a903e50acc363a8b1d9a4565c67e4357 -- tests/` 為 `764` 新增／`0` 刪除行，保留 `dff3713`、`5684809`、`9339562`、`d2c546d` 完整祖先鏈，7 支測試方法與 `docs/acceptance/mcts-engine-p2.tests.md` 一對一吻合。
- **隔離子行程核心 `cwd` vnode 錨定加單段裸檔名操作（根治 `review-p8-r3.md` 唯一阻塞項）**：`_atomic_write_fallback` 不再以未錨定完整路徑開啟或寫入暫存檔，改以 `PYTHONDONTWRITEBYTECODE=1` 啟動 `overlay.py --fallback-worker` 隔離子行程（完全不變動父行程 `os.getcwd()`）；子行程於建檔寫入前先對私密根與每層子目錄逐層執行 `os.chdir` 並立即以 `os.stat(".")` 核對 `(st_dev, st_ino)` 與 `realpath` 將葉目錄鎖定於核心 `cwd` vnode，後續建檔、驗證、原子硬連結提交與清理一律僅對已拒絕任何路徑分隔符之單段裸檔名（`tmp_name`、`leaf_name`）呼叫 `os.open`、`os.lstat`、`os.link`、`os.unlink`，核心直接自已錨定之原私密目錄 vnode 解析而不再重走任何父層路徑或遭替換之外部 symlink，確保外部目錄恆為零建檔、零位元組寫入，且 `finally` 於原私密目錄 `cwd` vnode 內精準清理暫存檔達零 `.tmp-*` 殘留。
- **補齊暫存檔開啟前 `before_write_hook` 根目錄與巢狀子目錄替換實測及中段落點驗證**：同步於 `dir_fd` 與後備分支緊鄰 `os.open(tmp_name, ...)` 正上方支援選填 `before_write_hook`，在 `test_MCTS_S08_7` 分別對兩分支實測根私密目錄與巢狀子目錄（`nested/sub/trajectory.json`）於目錄錨定後、暫存檔建立寫入前即替換為外部 `honeypot_dir` symlink，並透過 `before_replace_hook` 於暫存檔寫完當下實證外部 `honeypot_dir` 恆僅有原 `keep.txt`（零建檔零寫入）、暫存檔確實落於已錨定之原私密目錄 vnode 內，且中止拋出 `UnsafePrivatePath` 後原私密目錄與後備 `tree-race-fb-dir` 皆為零 `.tmp-*` 殘留、父行程 `os.getcwd()` 前後完全不變。
- **完整保留 R3 已通過之單一核心 `os.link` 防覆寫與 C10 契約**：維持 `dir_fd` 與後備分支單一不可分割核心 `os.link` 原子不覆寫硬連結提交、`before_commit_hook` 提交瞬間碰撞防護、`KEV_HARNESS_PRIVATE_DIR` 三態解析、公開邊界拒絕、C10 檢查優先序及 `trajectory.schema.json` 驗證。
- **雙版本 Python 全套回歸與乾淨工作樹架構檢查通過**：於 `PY_OLD`（Python 3.9.6）與 `PY_NEW`（Python 3.15.2）實跑專項測試（`7/7` `OK`）、全套測試（`183/183` `OK`）與 `scripts/verify_arch.py --all --require-clean-git`（`PASS`）皆通過，工作樹 `git status --porcelain --untracked-files=all` 為空，並已推送 `origin/feat/mcts-engine-p2-p8`。

## 目前狀態

| 項目 | 內容 |
|---|---|
| 階段／里程碑 | `p8` / `M8: L4 私密軌跡紀錄與落盤`（高風險獨立切片，R4 待審） |
| 分支／Worktree | `feat/mcts-engine-p2-p8`（`../mcts-dual-system-p8`） |
| 基準 Commit SHA | `0074902212739b6e3bc0d8ef2f3803be9dc29731`（`mcts-engine-p2-base-v4`） |
| Beat 1 紅燈 SHA | `dff37136fdb89bd63db9815667b39bc2d60ceb96`（`red-p8.md`，`--pattern "test_*.py"`） |
| R1 受審 SHA | `56848093e1bdb6748e95c01790ac9cdfda601c50`（`review-p8-r1.md`） |
| R2 受審 SHA | `9339562eade76b9619a1e66a5b669c60f897f8c6`（`review-p8-r2.md`） |
| R3 受審 SHA | `d2c546d1b0c1092dc63e308b89b7811cbfbfe4b4`（`review-p8-r3.md`） |
| 最新受審頂端 SHA（R4） | `dd19abf4a903e50acc363a8b1d9a4565c67e4357` |
| 變更檔案 | `src/mcts_engine/overlay.py`、`src/mcts_engine/trajectory.py`、`tests/test_trajectory_overlay.py`、`tests/test_trajectory_store.py` |

## 已做的決定

- **以隔離子行程核心 `cwd` vnode 錨定加單段裸檔名操作實作無 `dir_fd` 後備分支（R4）**：為在不依賴 `dir_fd` 的平台上維持跨暫存檔寫入全週期的核心目錄身分錨定且不汙染父行程多執行緒共用工作目錄，`_atomic_write_fallback` 啟動自身 `--fallback-worker` 隔離子行程；子行程於建立任何檔案前先以 `os.chdir` 配合緊接之 `os.stat(".")` `(st_dev, st_ino)` 與 `realpath` 逐層錨定私密根與子目錄 vnode（若錨定前或當下目錄已遭替換為外部 symlink，於零建檔狀態即刻中止），錨定完成後不再呼叫 `chdir`，並以 `_assert_bare_entry_name` 強制所有 `os.open`、`os.lstat`、`os.link`、`os.unlink` 僅接收不含 `/` 與 `\` 之單段裸檔名，使核心直接對已錨定之原私密葉目錄 `cwd` vnode 解析，徹底消除完整路徑暫存檔寫入穿透遭替換父目錄之 TOCTOU 視窗，同時讓 `finally` 能在原私密目錄 vnode 內安全清理暫存檔達零 `.tmp-*` 殘留。
- **維持核心原子不覆寫硬連結發布（`os.link` + `os.unlink`，R3）**：`dir_fd` 與後備分支均以 `O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW`（`0o600`）建立暫存檔、記錄 `(st_dev, st_ino)`、寫入完整 UTF-8 JSON 並 `fsync`，重驗目錄鏈與暫存檔身分後，以單一核心 `os.link`（支援時帶 `follow_symlinks=False`）原子不覆寫掛載目的檔名並立即 `os.unlink` 暫存檔，`finally` 僅清理本行程暫存檔、絕不觸碰目的名稱。
- **macOS 系統頂層 symlink 前綴正規化與末段 symlink 保留**：透過 `_anchor_leaf_path` 先解析父目錄前綴（相容 macOS 暫存目錄頂層系統 symlink），同時保留私密根目錄末段與詞法正規化目標本身的 symlink 身分供 `is_symlink()`、`os.lstat` 與 `O_NOFOLLOW` 檢查，確保指向公開目錄或外部目錄的 symlink 私密根一律拋出 `UnsafePrivatePath`。

## 已驗證／未驗證

- **已驗證（於 `dd19abf4a903e50acc363a8b1d9a4565c67e4357`）**：
  - `PY_OLD`（Python 3.9.6）：
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src "$PY_OLD" -m unittest discover -s tests -p "test_trajectory_*.py" -v` → 7/7 `OK`。
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src "$PY_OLD" -m unittest discover -s tests -v` → 183/183 `OK`。
    - `PYTHONDONTWRITEBYTECODE=1 "$PY_OLD" scripts/verify_arch.py --all --require-clean-git` → `PASS`。
  - `PY_NEW`（Python 3.15.2）：
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src "$PY_NEW" -m unittest discover -s tests -p "test_trajectory_*.py" -v` → 7/7 `OK`。
    - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src "$PY_NEW" -m unittest discover -s tests -v` → 183/183 `OK`。
    - `PYTHONDONTWRITEBYTECODE=1 "$PY_NEW" scripts/verify_arch.py --all --require-clean-git` → `PASS`。
  - 邊界與紅燈追溯核對：
    - `git diff --name-status 0074902212739b6e3bc0d8ef2f3803be9dc29731 dd19abf4a903e50acc363a8b1d9a4565c67e4357` → 僅 M8 允許之 4 檔。
    - `git diff --numstat dff37136fdb89bd63db9815667b39bc2d60ceb96 dd19abf4a903e50acc363a8b1d9a4565c67e4357 -- tests/` → `764 0 tests/test_trajectory_store.py`（刪除行數 `0`）。
    - `git status --porcelain --untracked-files=all` → 空輸出，且 `HEAD` 與 `origin/feat/mcts-engine-p2-p8` 皆為 `dd19abf4a903e50acc363a8b1d9a4565c67e4357`。
- **待執行（審查與整合合併閘門）**：
  - 由整合者對 `dd19abf4a903e50acc363a8b1d9a4565c67e4357` 執行第 4 輪獨立唯讀審查（`review-p8-r4.md`）與里程碑審計，通過後 commit 紀錄分支並於整合分支 `feat/mcts-engine-p2` 執行 4.5 squash 合併與 4.6 完整 `ac_trace.py --run` 驗證。

## 下一步

1. 對受審 SHA `dd19abf4a903e50acc363a8b1d9a4565c67e4357` 執行第 4 輪獨立唯讀審查（`review-p8-r4.md`）。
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
- `../mcts-dual-system-records/mcts-engine-p2/partial-run-p8-r4.md`
- `../mcts-dual-system-records/mcts-engine-p2/review-p8-r1.md`
- `../mcts-dual-system-records/mcts-engine-p2/review-p8-r2.md`
- `../mcts-dual-system-records/mcts-engine-p2/review-p8-r3.md`
