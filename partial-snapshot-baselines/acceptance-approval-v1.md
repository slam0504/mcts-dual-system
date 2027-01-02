# 核准紀錄：MCTS 失敗節點 Partial Snapshot 與同預算四基線離線基準（MCTSSB） v1

- 版本：v1
- 規格路徑：docs/acceptance/partial-snapshot-baselines.md
- 規格 commit：72e7d469ff9af039bc283b479285aaf43f8cc094
- 規格雜湊：8bb5d4ec0808adb391dabd8ca95f3d134b337d72
- 核准日期：2027-01-02
- 使用者原話：「核准 MCTSSB v1（72e7d46）」
- 核准範圍：新增 4、修改 0、移除 0、未變 0；區段變動：開頭、案例展開檢查清單、人工例外申請、索取清單

## 接受的例外

| 案例 ID | 例外種類 | 剩餘風險 |
|---|---|---|

## 本版差異

- 摘要：新增 4、修改 0、移除 0、未變 0；區段變動：開頭、案例展開檢查清單、人工例外申請、索取清單

| 異動 | 項目 | 說明 | 來源 |
|---|---|---|---|
| 新增 | MCTSSB_S01_1 | 對真實 `DecisionEngine` 注入 `PolicyGenerator` 第 k 輪 `TimeoutError`、`RuntimeError` 與 `FinalExecutor` `RuntimeError`，驗證 `engine.last_partial_search_tree_snapshot` 與 CLI `run --save-search-tree` 行為 | 方案 2（候選 D 實測結論） |
| 新增 | MCTSSB_S01_2 | 驗證三項紅線：(1) `KEV_HARNESS_PRIVATE_DIR=""` 強制公開模式；(2) 私密目標檔已存在時重複寫入；(3) Shadow Mode 注入連續失敗與降級 | 方案 2（`.private/` 與 Shadow 紅線） |
| 新增 | MCTSSB_S02_1 | 以子程序執行 `python3 scripts/benchmark_baselines.py --seed 42 --budgets 8,16 --trials 5 --json` 兩次，並測試非法參數（如 `--trials 0` 或 `--budgets 0`） | 方案 2（候選 C 離線回歸基準） |
| 新增 | MCTSSB_S03_1 | 執行 `python3 -m unittest discover -s tests -v` 與 `python3 scripts/verify_arch.py --all` | 方案 2（回歸防退化） |
| 區段新增 | 區段：開頭 | 不影響案例指紋 | 初版建置 |
| 區段新增 | 區段：案例展開檢查清單 | 不影響案例指紋 | 初版建置 |
| 區段新增 | 區段：人工例外申請 | 不影響案例指紋 | 初版建置 |
| 區段新增 | 區段：索取清單 | 不影響案例指紋 | 初版建置 |

## 指紋表

| 項目 | 指紋 | 狀態 | 核准於 |
|---|---|---|---|
| MCTSSB_S01_1 | 065535b3a89a2d66a205660da2c0e62860c9f78ab92c6f77aafd4627a8758246 | 有效 | v1 |
| MCTSSB_S01_2 | 283f8fd2bad9d6007271555b0a951f72c677e5d2935f5dad4690197798dbb9dc | 有效 | v1 |
| MCTSSB_S02_1 | 4c7917d775ddd47cc50541b9e0d053a16a020fd9650964b4901c3b221fe4b7d7 | 有效 | v1 |
| MCTSSB_S03_1 | e5a1acfd7b675b02d311ef518ddecfdb5197d3c7a8cc5ae6bff72e86abdb6bcf | 有效 | v1 |
| 區段：開頭 | 783ac6905a8873efacc91ee05e2f8c1593419653c31072c88188966e5b505ab9 | 有效 | v1 |
| 區段：案例展開檢查清單 | d59b36f1609dc2c9bddaa9606cbebe2425af1ad3ee95092fb100722f987909f9 | 有效 | v1 |
| 區段：人工例外申請 | ee5a7cd22f00fc36baa7315e1f84824c87342c8698b20e1d7b9b4d66ae417014 | 有效 | v1 |
| 區段：索取清單 | 3b602908d5c46182acf6abcc7f4643fcdc1033bbf378f628847eac3ae30a85b7 | 有效 | v1 |
