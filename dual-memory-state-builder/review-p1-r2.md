基準 SHA：92eb7a1668690b0148ea762a1705b8a718531186
受審 SHA：faca84474f46449a7b6f146b385d4b485827732e

本輪需修正：前輪主要介面問題已有修正，但 RAG 整合測試仍以過度寬鬆的 stub 驗證錯誤的成功情境，依第 4.4 節第一層規則列為阻塞。

**問題清單**

1. **[阻塞] RAG stub 放寬真實介面的必填參數，使不完整設定也能通過整合測試。**

   `tests/test_memory_bridge_subprocess.py:57`、`tests/test_memory_cli.py:107` 將 `--db` 設為選填；真實介面則在 `/Users/eason/playground/rag-harness/setup/rag-lib/teamwork/tw_adapter.py:220`、`:231` 明定為必填。

   這項差異確實影響測試：`tests/test_memory_bridge_subprocess.py:121` 建立未提供 `rag_db` 的設定，卻在 `:134` 斷言 RAG 成功；`tests/test_memory_cli.py:217` 的環境啟用案例同樣未提供資料庫，卻在 `:239` 斷言成功。正式程式僅在設定存在時附加 `--db`，見 `src/mcts_engine/memory_bridge.py:386`。

   本輪抽取真實 parser 的參數定義，在記憶體內核對生成的 argv：完整設定可接受，缺少資料庫的測試設定則被拒絕，顯示 `the following arguments are required: --db`。檢查程序 exit 0；其中標準 argparse 的預期拒絕為 exit 2，並非實際呼叫外部 adapter 的結束碼。

   **修正要求：**兩份 stub 均改為要求 `--db`，成功案例明確提供測試資料庫路徑，並補驗缺少設定時的軟降級與 `--require-memory` 中止行為。這是測試代表性缺陷；完整設定下的正式 argv 本輪核對通過。

**前輪修正核對**

- 環境變數自動啟用及 CLI 優先序：已修正，見 `src/mcts_engine/memory_bridge.py:167`、`:202`；對應單元測試實測通過。
- RAG 入口及兩層 `--text` 參數：已修正，見 `src/mcts_engine/memory_bridge.py:357`、`:373`、`:393`；完整設定的 explorer／planner argv 均通過來源 parser 定義核對。
- AC 回傳欄位：已支援 `hits`、`constraints`、`results`，見 `src/mcts_engine/memory_bridge.py:519`；對應單元測試通過。
- BDD 路徑及六個場景綁定：目前規格已允許該路徑，見 `/Users/eason/playground/mcts-dual-system-records/dual-memory-state-builder/slice-m1.md:90`；新增綁定檢查實測通過，見 `tests/test_memory_bridge.py:553`。
- 禁止 shell 執行的掃描衝突已消除；受審版本 `git grep` 無命中，exit 1，符合負向檢查預期。
- 暫存目錄已改到工作目錄內，見 `tests/test_memory_bridge.py:50`、`tests/test_memory_bridge_subprocess.py:22`、`tests/test_memory_cli.py:43`；`git check-ignore .scratch/dual-memory-tests/probe` exit 0。

**驗證結果**

所有 Python 檢查均使用 `PYTHONDONTWRITEBYTECODE=1` 與 `-B`。

| 執行項目 | 實測結果 |
|---|---|
| `MemoryBridgeUnitTests` 中不寫檔的九個方法 | exit 0，9 tests OK；排除會建立檔案的路徑解析測試 |
| `tests.test_p3_cli.CliTests.test_in_memory_cli_parser_and_error_redaction` | exit 0，1 test OK |
| `scripts/verify_arch.py --all` | exit 0，PASS |
| 使用受審 commit 的 feature 內容，在記憶體內替換讀取輸入後重跑架構檢查 | exit 0，PASS |
| `scripts/verify_bdd_trace.py --root .` | exit 0，0 findings；新增場景另由上述綁定測試核對 |
| 真實 RAG／AC parser 參數定義核對 | exit 0；完整設定均接受，缺少 RAG `--db` 時如預期拒絕 |
| 基準至受審版本 `git diff --check` | exit 0 |
| `git diff --name-status` | 八個變更檔案，均在目前規格允許清單內 |
| 禁止修改檔案及既有指定測試、feature 的版本間 `git diff --exit-code` | exit 0，無差異 |
| `git log --format=full` | 兩筆 commit 均含對應 `Refs`、`Phase` trailer |
| HEAD 與本機 remote-tracking ref | 均符合受審版本 |

**未驗證項目與原因**

- 未執行完整記憶測試指令及 `python3 -m unittest discover -s tests -v`：路徑解析、子程序及 CLI 測試會建立目錄、stub 與紀錄檔，違反嚴格唯讀限制。交接紀錄 `handoff-p1.md:26` 的「20 tests OK」未由本輪完整重現，也未列出本版全套 discovery 結果。
- 未執行真實 RAG／AC explorer／planner 查詢：本輪採讀檔及記憶體內介面核對，未擴張指定的外部操作範圍。
- 未執行 M2 實機煙霧測試：明訂於 M1 合併後進行，見 `milestones.md:110`。
- 未確認遠端即時推送狀態：僅核對本機 remote-tracking ref，未執行 fetch。
- 未驗證 TDD 先失敗再通過的歷程：交接未附可核對的失敗輸出。

**試跑觀察**

審查前後工作樹均有相同的未提交變更：`features/memory/dual-memory-readonly.feature:37` 補上「與環境變數」。本輪未將它視為受審 commit 的內容，並另以 commit 內原始內容重跑架構檢查通過。

初始系統 git 啟動器嘗試建立快取而被唯讀環境拒絕，後續改用 CommandLineTools 的 git。一次記憶體內 AST 檢查因缺少行號資訊失敗，補齊後重跑成功。全程未修改檔案，未執行 git 寫入。

審查結論：需修正