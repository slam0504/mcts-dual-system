本輪需修正：確認三項規格未達，均屬第一層硬阻塞。

基準 SHA：17154ef9544a512ac610d65d0a88ea8b55912fa8
受審 SHA：58f217ae98a020295b4da042d4d8da6ff6298fd1

以下程式路徑相對於 `/Users/eason/playground/mcts-dual-system-p5`；紀錄路徑相對於 `/Users/eason/playground/mcts-dual-system-records/mcts-engine-p3`。

**問題清單**

1. **[阻塞] 有效結果可在共用截止時限耗盡後被接受。**  
   `src/mcts_engine/system2_gateway.py:632` 只在請求前檢查剩餘時間，`:645` 解析成功便直接回傳；`:650` 的再次檢查只適用於解析失敗。這不符合 `docs/acceptance/mcts-engine-p3.md:107`「時限耗盡立即拋出 ContractViolation」。
   
   唯讀探針保留原本 gateway、解析及重試程式，以記憶體回應在讀取時將注入時鐘從 100 推進至 102，預算為 1 秒，實測仍回傳：
   ```text
   deadline_probe: RETURNED (Candidate(action_id='late', description='', probability=None),) elapsed= 2.0 budget=1.0
   ```
   這是可控時鐘的邏輯反例，並非實際網路耗時量測。應補上成功回傳前的截止檢查，並確保傳輸等待也受整體截止時間拘束。

2. **[阻塞] 指數溢位產生的非有限數未被拒絕。**  
   `src/mcts_engine/system2_gateway.py:440` 只使用 `parse_constant`，無法攔截合法 JSON 數字文字 `1e999` 轉成的 `float('inf')`；後續未檢查整份回應。這不符合 `docs/acceptance/mcts-engine-p3.md:93` 對非有限數 JSON 的拒絕要求。
   
   記憶體回應包含：
   ```json
   {"usage":{"total_tokens":1e999},"choices":[{"message":{"content":"ok"}}]}
   ```
   實測輸出為 `nonfinite_probe: RETURNED 'ok'`。應涵蓋指數溢位，並新增對應反例測試。

3. **[阻塞] 超大整數機率繞過契約例外與有界重試。**  
   `src/mcts_engine/system2_gateway.py:538` 對整數直接呼叫 `float(probability)`，未處理 `OverflowError`；`:646` 又只捕捉 `ContractViolation`。因此候選內容驗證失敗時，不會依約重試或拋出契約例外，違反 `docs/plans/mcts-engine-p3.md:216`、`:217`。
   
   使用 400 位整數作為 `probability`，設定 `max_retries=1`，實測：
   ```text
   huge_integer_probe: OverflowError int too large to convert to float requests= 1
   ```
   應將數值轉換溢位納入候選驗證失敗處理，並驗證後續重試及耗盡行為。

上述三個探針均由 `/opt/homebrew/bin/python3 -B -c …` 執行，命令 exit 0；輸出是捕捉到的實際行為，不表示契約通過。僅替換 HTTP opener 為記憶體回應，未替換受查的解析與重試邏輯。

**範圍與交接核對**

- 變更恰為 M5 允許的六檔，未修改禁止範圍；依據為實測 `git diff --name-status` 與 `docs/plans/mcts-engine-p3.md:223`、`:224`。
- 紅燈 commit 是受審版本祖先：`git merge-base --is-ancestor` exit 0。檢查紅燈至受審版本的測試差異，為重試設定及伺服器情境隔離，未刪除斷言；與 `handoff-p5.md:19` 相符。
- 交接所述既有通過紀錄確實存在：`verify-p5-r1.log:15`、`:28` 記錄雙版本各六項通過，`:265` 記錄全套 231 項通過；`acceptance-run-p5.md:89` 至 `:100` 列出本階段六個案例通過。這些是既有交付證據，並非本輪獨立重跑結果，也未涵蓋上述反例。

**本輪驗證結果**

- `git diff --check`：exit 0，無差異格式問題。
- `git --no-optional-locks status --porcelain --untracked-files=all`：exit 0，輸出空白。
- `PYTHONDONTWRITEBYTECODE=1 /opt/homebrew/bin/python3 -B scripts/verify_bdd_trace.py --root .`：exit 0，`PASS: verify_bdd_trace (0 findings)`。
- 同環境執行 `scripts/verify_arch.py --all --require-clean-git --root .`：exit 0，`PASS`。
- Python 3.9 與 3.15 執行 `unittest discover -s tests -p 'test_system2_*.py' -v`：兩者均 exit 1、六項 ERROR，全部停在 `local_llm_server.py:325` 啟動伺服器的 socket bind，錯誤為 `PermissionError: [Errno 1] Operation not permitted`。因此未完成 HTTP 行為驗證，不能回報測試通過。

**未驗證項目與原因**

- HTTP 整合行為、實際逾時及停止後執行緒回收：受沙箱禁止 socket bind 限制。申請沙箱外重跑時，工具回覆 `Rejected("approval request failed")`，未執行。
- 全套 discover、wheel 建置及 `ac_trace.py --red/--run`：會建立測試資料、建置產物或驗收報告，本輪嚴格唯讀，未重跑。
- 遠端分支是否已推送：未連線核對，僅取得 `handoff-p5.md:9` 的聲明。
- S08–S18：屬後續階段，本輪未驗；交接亦於 `handoff-p5.md:33` 列明。

**試跑觀察**

Git 啟動時曾嘗試建立 `/tmp/xcrun_db-*` 快取並遭沙箱拒絕，但上述 Git 查詢仍完成。原先 heredoc 探針也因 shell 嘗試建立暫存檔而被拒，已改用不建立檔案的 `python -B -c` 完成查證。本輪未修改檔案，未執行 git 寫入。

審查結論：需修正