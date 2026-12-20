M5（p5，`/v1/systemone HTTP Transport、本地伺服器與 KevClient Bridge`）已完成第 2 輪（R2）審查修正、雙版本 Python 驗證與遠端推送，最新受審頂端 SHA 為 `e8e56c87f9434bbc92cde43e8a999ea72e93eeb0`。

- **嚴格檔案邊界**：階段分支 `feat/mcts-engine-p2-p5` 僅新增 `src/mcts_engine/local_server.py`、`src/mcts_engine/transport.py` 與 `tests/test_system1_transport.py`，未改動任何其他追蹤中檔案。
- **Beat 1 真紅燈採證（`2d84deca4a2d18b3918e7f323905329ec92e2c08`）**：保留 `LocalSystemOneServer` 與建構子完整驗證，僅讓 `HttpSystemOneTransport.system_one` 與 `KevClientBridge.system_one` 拋出 `NotImplementedError("M5 system_one not yet implemented")`，以 `--pattern "test_*.py"` 執行 `ac_trace.py --red`（`red-p5.md` 結論：通過，5 案皆因 `NotImplementedError` 失敗）。
- **R2 修正與零刪改測試增量（`e8e56c87f9434bbc92cde43e8a999ea72e93eeb0`）**：測試檔 `git diff --numstat 2d84deca4a2d18b3918e7f323905329ec92e2c08 HEAD -- tests/test_system1_transport.py` 為 `152` 新增／`0` 刪除行，`git diff --numstat 5880286f6dcc1bc207342c482b67b6301147bd31 HEAD -- tests/test_system1_transport.py` 為 `117` 新增／`0` 刪除行，已完成 `git push origin feat/mcts-engine-p2-p5`。
- **雙版本 Python 驗證通過**：`PY_OLD`（3.9.6）與 `PY_NEW`（3.15.2）於最新提交 `e8e56c87f9434bbc92cde43e8a999ea72e93eeb0` 執行 `test_system1_*.py`（11/11 `OK`）與 `scripts/verify_arch.py --all --require-clean-git`（`PASS`）全數通過且零警告。

## 目前狀態

| 項目 | 內容 |
|---|---|
| 階段／里程碑 | `p5` / `M5: /v1/systemone HTTP Transport、本地伺服器與 KevClient Bridge`（R2 修正待複審） |
| 分支／Worktree | `feat/mcts-engine-p2-p5`（`../mcts-dual-system-p5`） |
| 基準 Commit SHA | `adb96b42d832fa38d5c41b4004018b35b44c4907`（`mcts-engine-p2-base-v3`） |
| Beat 1 紅燈 SHA | `2d84deca4a2d18b3918e7f323905329ec92e2c08`（`red-p5.md`，`--pattern "test_*.py"`） |
| 前輪受審 SHA（R1） | `5880286f6dcc1bc207342c482b67b6301147bd31` |
| 最新受審頂端 SHA（R2） | `e8e56c87f9434bbc92cde43e8a999ea72e93eeb0` |
| 變更檔案 | `src/mcts_engine/local_server.py`、`src/mcts_engine/transport.py`、`tests/test_system1_transport.py` |

## 已做的決定

- **封鎖所有 HTTP 3xx 自動重新導向（R2）**：於 `src/mcts_engine/transport.py` 新增 `_NoRedirectHandler(urllib.request.HTTPRedirectHandler)`，覆寫 `redirect_request` 與 `http_error_301`/`302`/`303`/`307`/`308` 直接拋出 `urllib.error.HTTPError(req.full_url, code, msg, headers, fp)`，並由 `HttpSystemOneTransport.__init__` 注入 `build_opener(ProxyHandler({}), _NoRedirectHandler())`，確保 3xx 絕不產生第二筆跟隨請求且由 `HTTPError` 分支關閉 `fp` 後轉拋 `System1Unavailable`。
- **截斷 body 讀取逾時、主動連線中斷與 handler worker 回收（R2）**：於 `src/mcts_engine/local_server.py` 設定 `_SystemOneHandler.timeout = 1.0` 並在 `setup()` 套用 `connection.settimeout(1.0)`、處理截斷／逾時讀取與 `queue_http_redirect(status=302, location=...)`；於 `_LoopbackThreadingHTTPServer` 與 `LocalSystemOneServer` 追蹤活動中客戶端連線與 worker 執行緒，`stop()` 於 `shutdown()` 後主動對在途連線呼叫 `shutdown(socket.SHUT_RDWR)` 與 `close()`、再執行 `server_close()`、`join` 所有 worker 執行緒並確認 `in_flight == 0`。
- **無 socket 記憶體重新導向與真實截斷回收回歸斷言（R2）**：於 `test_MCTS_S05_4_maps_timeout_connection_and_http_errors` 末尾追加記憶體內 `_InMemoryRedirectHandler`（`302` 外部保留位址 `192.0.2.1` 與 `307` 同主機，斷言僅 1 筆請求且拋出 `System1Unavailable`）及真實 `LocalSystemOneServer.queue_http_redirect` 測試；於 `test_MCTS_S05_1_http_transport_roundtrip_against_loopback_server` 末尾追加真實截斷 `Content-Length: 128` 僅送 `4` bytes 後呼叫 `stop()` 的快速回收與全量 `threading.enumerate()` 零遺留斷言。
- **離線迴圈、不四捨五入與執行緒安全橋接（R1 延續）**：維持 `127.0.0.1` 限制、單題隔離、`parse_constant` 拒絕非有限 JSON、保留浮點精度交由 `System1Adapter` 驗證及 `KevClientBridge` `threading.local()` 隔離。

## 已驗證／未驗證

- **已驗證（於 `e8e56c87f9434bbc92cde43e8a999ea72e93eeb0`）**：
  - `PY_OLD`（3.9.6）執行 `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_system1_*.py" -v` → 11/11 `OK`。
  - `PY_NEW`（3.15.2）執行 `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_system1_*.py" -v` → 11/11 `OK`。
  - `PY_OLD` 與 `PY_NEW` 執行 `PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_arch.py --all --require-clean-git` → 皆為 `PASS`。
  - R2 完整測試套件與部分驗收：`PY_NEW` 執行全套 `unittest discover -s tests -v` → 169/169 `OK`，且 `ac_trace.py --run --cases MCTS_S05_1 ... MCTS_S05_5 --red-evidence ../mcts-dual-system-records/mcts-engine-p2/red-p5.md`（`--pattern "test_*.py"`）→ exit `3`（`partial-run-p5-r2.md` 結論：通過）。
  - 測試增量核對：`git diff --numstat 2d84deca4a2d18b3918e7f323905329ec92e2c08 HEAD -- tests/test_system1_transport.py` → `152` 新增／`0` 刪除；`git diff --numstat 5880286f6dcc1bc207342c482b67b6301147bd31 HEAD -- tests/test_system1_transport.py` → `117` 新增／`0` 刪除。
- **既存前置證據**：
  - Beat 1 紅燈證據：`red-p5.md`（於 `2d84deca4a2d18b3918e7f323905329ec92e2c08`，結論：通過）。
- **待執行（審查與整合合併閘門）**：
  - 對 `e8e56c87f9434bbc92cde43e8a999ea72e93eeb0` 執行第 2 輪獨立審計與唯讀程式碼審查，通過後於整合分支執行 squash 合併與完整 `ac_trace.py --run` 驗證。

## 下一步

1. 對 `e8e56c87f9434bbc92cde43e8a999ea72e93eeb0` 執行第 2 輪獨立里程碑審計與獨立階段程式碼審查。
2. 審查通過後依序執行整合分支 squash 合併與完整驗收。

## 環境設定

- 必要環境變數：`PYTHONDONTWRITEBYTECODE=1`、`PYTHONPATH=src`
- 雙版本直譯器：`PY_OLD`（Python 3.9.6）與 `PY_NEW`（Python 3.15.2）

## 相關連結

- `docs/acceptance/mcts-engine-p2.md`
- `docs/acceptance/mcts-engine-p2.tests.md`
- `src/mcts_engine/local_server.py`
- `src/mcts_engine/transport.py`
- `tests/test_system1_transport.py`
- `../mcts-dual-system-records/mcts-engine-p2/red-p5.md`
- `../mcts-dual-system-records/mcts-engine-p2/partial-run-p5-r2.md`
- `../mcts-dual-system-records/mcts-engine-p2/review-p5-r1.md`
