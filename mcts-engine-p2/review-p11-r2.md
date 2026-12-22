本輪有 1 項阻塞：條件區塊內的重新綁定仍可讓失效測試通過追溯檢查。

基準 SHA：f58acfefe5d52510b981c07d27325bc1d829bc3f
受審 SHA：4b5cb08206fe329c87aff15e1e459067d0d74483

**問題清單**

1. **[阻塞] `if` 區塊內覆蓋測試方法或類別時，仍計入原定義的標記。**

   `scripts/verify_bdd_trace.py:325` 的 `_extract_stmt_bound_names` 未處理複合陳述式；類別與模組掃描分別於 `:704`、`:732` 呼叫它。後續子樹掃描僅檢查測試定義（`:375`、`:433`），未偵測條件區塊內的賦值，導致原方法仍於 `:762` 被判定有效。

   唯讀重現：僅在記憶體替換 `Path.read_text` 回傳的 `tests/test_engine_config.py`，在類別末尾、主程式判斷之前插入：

   ```python
       if True:
           test_MCTS_S01_1_loads_valid_engine_config = lambda self: None
   ```

   Python 3.9.6 實測：

   ```text
   conditional_method findings 0 cli_exit 0 codes []
   runtime_method <lambda> testsRun 1 successful True
   PASS: verify_bdd_trace (0 findings)
   ```

   改為在模組層級插入：

   ```python
   if True:
       EngineConfigTests = None
   ```

   實測仍為 `findings 0`、CLI exit `0`，但執行後 `EngineConfigTests` 已是 `None`。上述兩種情況在 Python 3.15.2 亦重現。

   同樣以條件賦值覆蓋 `test_MCTS_S10_1_core_pruning_topk`，Python 3.9.6 仍回報 `0 findings`、CLI exit `0`，失效方法中的核心標籤未被拒絕。

   探測命令均 exit `0`；未寫檔、未替換檢查器判定邏輯。這違反 `docs/plans/mcts-engine-p2.md:446` 的案例與測試方法雙向一致要求，屬第一層「規格未達」硬阻塞。應補齊複合陳述式內重新綁定的處理與回歸測試。

無另外列出的建議。

**驗證結果**

所有 Python 指令均設定 `PYTHONDONTWRITEBYTECODE=1`；unittest 與記憶體探測另移除 `AC_RUN_DIR`。

| 檢查項目 | 實測結果 |
|---|---|
| `git diff --name-status`，指定審查範圍 | exit `0`；僅新增兩個允許檔案，符合 `docs/plans/mcts-engine-p2.md:451` |
| `git diff --check`，指定審查範圍 | exit `0`，無輸出 |
| 紅燈版本至 R1：`git diff --quiet … -- tests/test_bdd_trace.py` | exit `0`；測試未變更 |
| R1 至本輪：`git diff --unified=0 … -- tests/test_bdd_trace.py` | exit `0`；純新增 `121` 行，無刪除或修改既有斷言 |
| 紅燈版本與 R1 的 `git merge-base --is-ancestor … HEAD` | 各 exit `0` |
| `verify-trailers.sh --red-commit … --phase mcts-engine-p2-p11` | exit `0`；`Phase trailer verified` |
| 兩個 Python 版本：`scripts/verify_bdd_trace.py --root .` | 各 exit `0`；`0 findings` |
| 兩版本：`unittest discover -s tests -p test_engine_pysyntax.py -v` | 各 exit `0`；1 個測試 `OK` |
| 兩版本：`scripts/verify_arch.py --all --require-clean-git` | 各 exit `0`；`PASS` |
| 記憶體變異：直接同名方法覆蓋、直接屬性重綁 | 正確檢出；CLI exit `1`，分別產生 3、4 項 finding |
| 記憶體變異：直接同名方法覆蓋核心標籤 | 正確檢出；CLI exit `1`，5 項 finding |
| 結束時 `git --no-optional-locks status --porcelain=v1 --untracked-files=all` | exit `0`，無輸出 |

因此，第一輪提出的**直接同名方法覆蓋**案例已修正；本輪阻塞來自上述獨立重現的條件賦值情況。

已讀取交接紀錄與紅燈證據。交接的檔案邊界、祖先鏈及純附加測試主張經本輪核對；紅燈紀錄列出三個案例因未實作而失敗，見 `../mcts-dual-system-records/mcts-engine-p2/red-p11.md:28`。

**未驗證項目與原因**

- 未重跑 `unittest discover -s tests -p test_bdd_trace.py -v`：會建立暫存目錄與寫入複本，見 `tests/test_bdd_trace.py:99`、`:129`、`:320`。交接所述兩版本各 3/3 通過，仍屬既有執行紀錄，見 `../mcts-dual-system-records/mcts-engine-p2/handoff-p11.md:26`。
- 未執行全套 unittest、`scripts/run_dual_python.sh`、`ac_trace.py --red`／`--run`：涉及暫存資料或報告寫入。記憶體探測不替代完整驗收。
- 未即時查證遠端推送狀態。
- 未執行 squash、合併或任何 git 寫入；本輪未修改任何檔案。

**試跑觀察**

系統 `git` 入口嘗試建立 xcrun 快取，被唯讀環境拒絕；改用 CommandLineTools 實際執行檔後完成檢查。首次 trailer 檢查使用的路徑不存在；改用已安裝 skill 內的腳本後 exit `0`。這兩項均為審查工具執行問題，未列為受審程式缺陷。

審查結論：需修正