發現一項憑證遮罩缺陷，屬第一層硬阻塞；本輪需修正。

基準 SHA：81890c9f98871117dbf3defcba903c5580ea9bc2
受審 SHA：efcfaeafdeef0879cfc7ac34a7cba31191d9cd76

**1. 問題清單**

- **[阻塞] 跳脫後的憑證可繞過輸出遮罩。**  
  [src/mcts_engine/__main__.py:361](/Users/eason/playground/mcts-dual-system-p11/src/mcts_engine/__main__.py:361) 僅以原始字串執行 `replace()`；[同檔:687](/Users/eason/playground/mcts-dual-system-p11/src/mcts_engine/__main__.py:687) 將此方式套用於 `argparse` 已格式化的錯誤訊息。憑證含反斜線時，`argparse` 會將它跳脫，導致完整、可還原的憑證留在 `stderr`。Gateway 並未禁止此類憑證字元，見 [system2_gateway.py:639](/Users/eason/playground/mcts-dual-system-p11/src/mcts_engine/system2_gateway.py:639)。

  以下唯讀反例在 Python 3.9.6、3.15.2 均得到：CLI 回傳 `2`、`escaped_secret_visible=True`、`redaction_marker_present=False`，最後斷言失敗，**測試程序 exit 1**。全程使用合成憑證，未連線或寫檔。

  ```sh
  PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /opt/homebrew/bin/python3 -B -c '
  import io
  from mcts_engine import __main__ as cli
  secret = "review-only-" + chr(92) + "credential"
  out, err = io.StringIO(), io.StringIO()
  rc = cli.main(
      ["run", "--goal", "review",
       "--system2-url", "http://127.0.0.1:1",
       "--system2-timeout", secret],
      stdout=out, stderr=err,
      env={"MCTS_SYSTEM2_API_KEY": secret},
  )
  print("cli_exit=", rc)
  print("escaped_secret_visible=", repr(secret)[1:-1] in err.getvalue())
  print("redaction_marker_present=", "[REDACTED]" in err.getvalue())
  assert "[REDACTED]" in err.getvalue()
  '
  ```

  成功 JSON 也有相同處理順序：[同檔:708](/Users/eason/playground/mcts-dual-system-p11/src/mcts_engine/__main__.py:708) 先序列化、再遮罩。直接以同一合成憑證檢查，遮罩後的 JSON 仍可解析回完整原值。此部分為函式層實測，未重跑成功 CLI 子程序。

  此缺陷違反 [驗收規格:256](/Users/eason/playground/mcts-dual-system-p11/docs/acceptance/mcts-engine-p3.md:256) 的憑證隔離要求，亦與 [README.md:111](/Users/eason/playground/mcts-dual-system-p11/README.md:111) 的承諾不符。請修正原值、格式化錯誤與 JSON 跳脫值的遮罩，並增加對應回歸測試。

**2. 驗證結果**

以下為本輪獨立執行結果：

| 檢查 | 實測結果 |
|---|---|
| 兩版 Python 執行 `test_in_memory_cli_parser_and_error_redaction`、`test_in_memory_e2e_module_wiring_without_disk_or_network` | 各 `Ran 2 tests`、`OK`，exit 0 |
| 兩版 Python 執行 `scripts/verify_bdd_trace.py --root .` | 各 `PASS: verify_bdd_trace (0 findings)`，exit 0 |
| 兩版 Python 執行 `scripts/verify_arch.py --all --require-clean-git` | 各 `PASS`，exit 0 |
| `git diff --check 81890c9..efcfaea` | 無輸出，exit 0 |
| `git diff --exit-code 412f2f0..efcfaea -- tests/` | 無差異，exit 0；紅燈之後未修改測試 |
| `git diff --name-status 81890c9..efcfaea` | 僅五個白名單檔案，符合 [規劃書:353](/Users/eason/playground/mcts-dual-system-p11/docs/plans/mcts-engine-p3.md:353) |
| `GIT_OPTIONAL_LOCKS=0 git status --porcelain` | 無輸出，exit 0 |
| 上述憑證遮罩反例 | 兩版均斷言失敗，exit 1 |

交接證據另已讀取：

- [verify-p11-r1.log:336](/Users/eason/playground/mcts-dual-system-records/mcts-engine-p3/verify-p11-r1.log:336) 記錄全倉 `260 tests`、`1070.707s`、`OK`；這是執行者證據，非本輪重跑結果。
- [red-p11.md:28](/Users/eason/playground/mcts-dual-system-records/mcts-engine-p3/red-p11.md:28) 記錄 S17、S18 因入口 stub 回傳 `99` 而失敗，與所讀紅燈版本相符。
- [acceptance-run-p11.md:7](/Users/eason/playground/mcts-dual-system-records/mcts-engine-p3/acceptance-run-p11.md:7) 明列 **4 個必驗案例、24 個核准例外**；S17、S18 實際結果列為通過，見同檔第 129、131 行。不能將此報告視為 M12 撤銷例外後的驗收。

**3. 未驗證項目與原因**

- 未重跑 `unittest discover -s tests -p "test_p3_*.py" -v`、全倉 `unittest discover -s tests -v`：其中包含建立 `.scratch/`、寫入產物及啟動測試伺服器的案例，與本輪嚴格唯讀限制不符，見 [test_p3_cli.py:194](/Users/eason/playground/mcts-dual-system-p11/tests/test_p3_cli.py:194)。
- 未執行 `ac_trace.py --run ... --report ...`：會建立驗收產物及報告；僅核對既有報告。
- 未重新建置 wheel、驗證遠端即時狀態或真實服務；未執行 fetch、push 或任何 git 寫入。

**4. 試跑觀察**

- 曾懷疑軌跡與搜尋樹指定相同路徑會覆寫資料；追查後發現 [overlay.py:505](/Users/eason/playground/mcts-dual-system-p11/src/mcts_engine/overlay.py:505) 會拒絕既有檔案，因此撤回該疑慮，未列為缺陷。
- 系統 git／Python launcher 嘗試建立快取時遭唯讀沙盒拒絕，但上述檢查仍完成並取得退出碼。首次 heredoc 診斷亦遭拒，已改用不需暫存檔的 `python -c` 完成，未提升權限。

審查結論：需修正