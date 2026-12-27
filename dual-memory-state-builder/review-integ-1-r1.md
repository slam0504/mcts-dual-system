基準 SHA：311164bb4edb025694e854a383d95bc2d8c838a3
受審 SHA：510d38a1ebb3a1e13a5d7273d28ecc9b549dc08b

本輪需修正：原始 `../other-repo` 案例已被拒絕，但 `ac_root` 仍可透過 `PYTHONPATH` 分隔符繞過相同護欄。

**問題清單**

- **[阻塞] B1：`ac_root="safe:../other-repo"` 仍可引入含 `..` 的 Python 搜尋路徑。**  
  `src/mcts_engine/memory_bridge.py:263` 僅依 `/`、`\` 切割路徑，因此未識別 `safe:..`；`:579` 將此值組成 `safe:../other-repo/src`，`:581` 再直接寫入 `PYTHONPATH`。Python 將冒號解讀為搜尋路徑分隔符，實際產生 `../other-repo/src` 這個搜尋位置。

  獨立實測在 `require_memory=False`、`True` 下皆得到：
  ```text
  status=ok
  runner_calls=1
  PYTHONPATH=safe:../other-repo/src
  ```
  另以真實 Python 子程序執行 `-B -S` 並列印 `sys.path`，exit **0**，確認包含：
  ```text
  /Users/eason/playground/mcts-dual-system-fix1/../other-repo/src
  ```
  以「應拋出 `ContractViolation`」為斷言的記憶體內測試，exit **1**，兩個子案例均為 `ContractViolation not raised`。

  此結果違反 `/Users/eason/playground/mcts-dual-system-records/dual-memory-state-builder/request.md:16` 的結構性拒絕要求，屬第一層「規格未達／安全缺陷」，不需另套重大三條件。應確保 `ac_root` 作為單一路徑時無法注入額外 `PYTHONPATH` 項目，並補上分隔符案例；目前新增測試僅涵蓋一般穿越字串（`tests/test_memory_bridge.py:332`）。

- **[建議] 修正交接紀錄的範圍描述。**  
  `/Users/eason/playground/mcts-dual-system-records/dual-memory-state-builder/handoff-integ-1.md:23` 寫「未修改任何核心檔案或既有測試」，但本輪修改載入器及兩份既有測試檔。`git diff --numstat` exit **0**，顯示分別為 `32/1`、`41/0`、`34/0`。建議改為「既有測試案例與斷言未刪改，另新增回歸案例」，並明列載入器變更。

**驗證結果**

| 檢查 | 本次實測結果 |
|---|---|
| 記憶載入器純唯讀測試，加既有 CLI 記憶體內測試 | exit **0**，**11 tests OK**；排除需建立檔案的 script-resolution 測試 |
| 環境變數 `WORKFLOW_AC_ROOT`、CLI `--ac-root`／`--ac-cwd` 的原始穿越案例，分別測兩種 require 設定 | 檢查程式 exit **0**；6 案例皆回傳 CLI exit **1**、含 `ContractViolation`，runner 與推演呼叫皆為 0 |
| 上述分隔符反例 | **未通過**；兩種 require 設定均未拒絕 |
| `PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/verify_arch.py --all` | exit **0**，`PASS` |
| `git diff --check`（指定範圍） | exit **0**，無差異格式問題 |
| `git grep -nE 'shell\s*=\s*True' -- src tests` | exit **1**，無匹配，符合負向檢查預期 |
| 基準為受審版本祖先 | `git merge-base --is-ancestor` exit **0** |
| commit trailers | 解析命令 exit **0**；`Refs`、`Phase` 與交接相符 |
| 工作樹狀態 | 審查前後 `git status --porcelain` exit **0**，均無狀態項目 |

差異僅涉及載入器與兩份測試，符合規劃允許範圍（`/Users/eason/playground/mcts-dual-system-records/dual-memory-state-builder/milestones.md:90`）。測試差異只有新增案例，未刪改原有案例；但新增案例通過不能排除上述反例。

**未驗證項目與原因**

- 未重跑交接所列完整 24 項命令：其中測試會建立 `.scratch/`、stub 與其他檔案，超出嚴格唯讀限制。具體位置包括 `tests/test_memory_bridge.py:52`、`tests/test_memory_bridge_subprocess.py:24`、`tests/test_memory_cli.py:43`、`tests/test_p3_cli.py:229`。交接第 17 行的成功紀錄未視為本次獨立實測。
- 未執行 `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v`；完整套件包含寫檔與變異測試，不能在本輪唯讀條件下完成。因此未確認完整 AC-3。
- 未重跑實機雙層記憶與 M2 推演；該流程須啟動服務、寫入 `.private/`，超出本輪權限。記憶體內 CLI 檢查不能取代完整 HTTP 整合驗證。
- 未即時查詢遠端；僅確認本機 `origin/fix/dual-memory-state-builder-integ-1` 追蹤 ref 與受審版本相同。

**試跑觀察**

- macOS Git 啟動時嘗試建立 `/tmp/xcrun_db-*`，被沙盒拒絕；上述 Git 命令仍回傳所列結果，未提升權限。
- 首次使用 heredoc 的測試啟動因 shell 無法建立暫存檔而 exit **1**，測試未執行；改用 `python3 -B -c` 後完成唯讀測試。此環境問題未列為產品缺陷。

審查結論：需修正