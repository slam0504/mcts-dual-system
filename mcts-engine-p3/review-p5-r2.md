本輪需修正：確認一項共用截止時限未達規格的問題，屬第一層硬阻塞。

基準 SHA：17154ef9544a512ac610d65d0a88ea8b55912fa8
受審 SHA：730f5fd6aea8f76f57ace1ceaf7471bd670d6800

以下程式路徑相對於受審工作目錄；紀錄路徑相對於 `/Users/eason/playground/mcts-dual-system-records/mcts-engine-p3`。

**問題清單**

1. **[阻塞] 回應持續緩慢傳送時，截止時限無法中止等待。**  
   `src/mcts_engine/system2_gateway.py:427` 使用 `resp.read(65536)`，截止檢查位於讀取前後（`:418`、`:428`）。單次讀取可能持續接收零星資料，超過總時限後仍未返回，因此無法執行截止檢查。這不符合 `docs/plans/mcts-engine-p3.md:217` 的「耗盡即停」與 `docs/acceptance/mcts-engine-p3.md:107` 的「時限耗盡立即拋出」。

   本輪以真正的 `http.client.HTTPResponse`、socket pair 與實際 socket timeout 查證；僅替換 opener，未替換 `read()`。設定預算 0.08 秒、每 0.01 秒傳送一個位元組，並斷言應在 0.16 秒內結束：
   
   - Python 3.9：`python3 -B -c '<socketpair 截止探針>'` → exit 1，實測 **0.544 秒**。
   - Python 3.15：同探針 → exit 1，實測 **0.529 秒**。
   - 兩者最後均拋出 `ContractViolation`，但已超過截止時間。

   修正須讓阻塞讀取本身受剩餘總時限約束，並加入持續緩慢傳送回應的回歸測試。交接紀錄 `handoff-p5.md:9` 的「阻塞風險：無」亦須隨結果更新。

無其他建議項目。

**修復與交接查核**

- 非有限數修復成立：內外層皆使用有限浮點數解析，見 `src/mcts_engine/system2_gateway.py:485`、`:536`。本輪記憶體探針驗證 `NaN`、`Infinity`、`1e999`、`-1e999`，內外層各 4/4 拒絕，exit 0。
- 超大整數修復成立：溢位轉為 `ContractViolation`，見 `src/mcts_engine/system2_gateway.py:596`。本輪驗證 `10**400` 後重試恢復，以及連續溢位於兩次請求後停止，exit 0。
- 超時成功結果會被拒絕：見 `src/mcts_engine/system2_gateway.py:718`、`:814`；本輪分別隔離驗證策略生成器與最終執行器，皆拒絕，exit 0。此結果不代表等待時間已受限。
- 修改範圍符合 M5 六檔白名單：`git diff --name-status` → exit 0，對照 `docs/plans/mcts-engine-p3.md:223`，未見越界檔案。
- 紅燈 commit 為受審版本祖先：`git merge-base --is-ancestor d7e8f6774955d816c6196081a74ca2996edad135 HEAD` → exit 0；紅燈至受審版本的 `git diff --exit-code … -- tests/` → exit 0，測試無差異。
- 已讀取 `red-p5.md:28`–`:33` 的六項 `AssertionError` 與 `verify-p5-r2.log:280` 的 231 tests 紀錄；這些屬交付證據，並非本輪獨立重跑結果。

**本輪驗證結果**

- `git diff --check`：exit 0。
- `git --no-optional-locks status --porcelain --untracked-files=all`：exit 0，無工作樹變更。
- Python 3.15 執行 `scripts/verify_bdd_trace.py --root .`：exit 0，`PASS: verify_bdd_trace (0 findings)`。
- Python 3.15 執行 `scripts/verify_arch.py --all --require-clean-git --root .`：exit 0，`PASS`。
- 非有限數、超大整數重試、超時成功結果拒絕探針：exit 0。
- 雙版本緩慢傳送截止探針：均 exit 1，結果如上述阻塞項目。
- Python 3.15 執行 `unittest discover -s tests -p 'test_system2_*.py' -v`：exit 1，六項 ERROR，均因 `local_llm_server.py:325` 啟動時的 socket bind 遭沙箱拒絕，未完成 HTTP 行為驗證。

**未驗證項目與原因**

- 本機 HTTP 往返、實際伺服器逾時及停止後執行緒回收：沙箱禁止 bind；申請沙箱外重跑時，工具回覆 `Rejected("approval request failed")`，未執行。
- 全套 discover、wheel 建置、`ac_trace.py --red/--run`：會建立測試資料、建置產物或報告，本輪嚴格唯讀，未重跑。
- 遠端推送狀態：未連線核對；僅有 `handoff-p5.md:9` 的聲明。
- S08–S18：後續階段範圍，交接紀錄亦於 `handoff-p5.md:34` 列明。

**試跑觀察**

Git 與系統 Python 啟動時嘗試建立 `/tmp/xcrun_db-*` 快取，均遭沙箱拒絕；上述查詢及探針仍取得結果。本輪未修改檔案，未執行 git 寫入。

審查結論：需修正