M5（p5，`/v1/systemone HTTP Transport、本地伺服器與 KevClient Bridge`）已完成 Beat 1 直達目標原語真紅燈採證、Beat 2 綠燈實作、雙版本 Python 驗證與遠端推送，最新受審頂端 SHA 為 `5880286f6dcc1bc207342c482b67b6301147bd31`。

- **嚴格檔案邊界**：階段分支 `feat/mcts-engine-p2-p5` 僅新增 `src/mcts_engine/local_server.py`、`src/mcts_engine/transport.py` 與 `tests/test_system1_transport.py`，未改動任何其他追蹤中檔案。
- **Beat 1 真紅燈採證（`2d84deca4a2d18b3918e7f323905329ec92e2c08`）**：保留 `LocalSystemOneServer` 與建構子完整驗證，僅讓 `HttpSystemOneTransport.system_one` 與 `KevClientBridge.system_one` 拋出 `NotImplementedError("M5 system_one not yet implemented")`，以 `--pattern "test_*.py"` 執行 `ac_trace.py --red`（`red-p5.md` 結論：通過，5 案皆因 `NotImplementedError` 失敗）。
- **Beat 2 綠燈實作（`5880286f6dcc1bc207342c482b67b6301147bd31`）**：測試檔 `git diff --numstat 2d84deca4a2d18b3918e7f323905329ec92e2c08 HEAD -- tests/test_system1_transport.py` 為 `35` 新增／`0` 刪除行，已完成 `git push origin feat/mcts-engine-p2-p5`。
- **雙版本 Python 驗證通過**：`PY_OLD`（3.9.6）與 `PY_NEW`（3.15.2）於最新提交 `5880286` 執行 `test_system1_*.py`（11/11 `OK`）、`test_engine_pysyntax.py`（1/1 `OK`）、全套 `unittest discover -s tests -v`（169/169 `OK`，`review-pack-m5-r1.md` exit `0`）、`partial-run-p5-r1.md`（exit `3`，5/5 通過）與 `scripts/verify_arch.py --all --require-clean-git`（`PASS`）全數通過且零警告。

## 目前狀態

| 項目 | 內容 |
|---|---|
| 階段／里程碑 | `p5` / `M5: /v1/systemone HTTP Transport、本地伺服器與 KevClient Bridge`（待審） |
| 分支／Worktree | `feat/mcts-engine-p2-p5`（`../mcts-dual-system-p5`） |
| 基準 Commit SHA | `adb96b42d832fa38d5c41b4004018b35b44c4907`（`mcts-engine-p2-base-v3`） |
| Beat 1 紅燈 SHA | `2d84deca4a2d18b3918e7f323905329ec92e2c08`（`red-p5.md`，`--pattern "test_*.py"`） |
| 最新受審頂端 SHA | `5880286f6dcc1bc207342c482b67b6301147bd31` |
| 變更檔案 | `src/mcts_engine/local_server.py`、`src/mcts_engine/transport.py`、`tests/test_system1_transport.py` |

## 已做的決定

- **離線迴圈與單題隔離強制防護**：`LocalSystemOneServer` 僅允許綁定 `127.0.0.1`、`HttpSystemOneTransport` 僅允許 `http://127.0.0.1:<port>` 且使用無代理 `ProxyHandler({})`；強制 `one_question_per_request=True`，將 `Noul` 雙命題拆為兩筆單題 `POST /v1/systemone` 並以 `ThreadPoolExecutor` 平行送出。
- **不四捨五入與 `fail-closed` 錯誤轉換**：伺服器以 `json.dumps(..., ensure_ascii=False)` 原樣回傳浮點數，Transport 使用 `parse_constant` 拒絕 `NaN`/`Infinity` 並保留 `0.9999999`／`10.0000001` 交由 `System1Adapter` 拒絕為 `ContractViolation`；逾時、連線拒絕與非 200（並主動關閉 `HTTPError` 回應資源消除 3.15.2 `ResourceWarning`）轉為 `System1Unavailable`，損毀載荷／缺欄／`ok=False`／`model` 不一致轉為 `ContractViolation`。
- **零死結回收與執行緒安全橋接**：`LocalSystemOneServer` 於請求進入時原子取出延遲與故障佇列並以 `_shutdown_event`／`release_event`／`barrier.abort()` 喚醒所有阻塞處理緒後再 `shutdown()`、`server_close()`、`join(timeout=5.0)` 與等待 `in_flight == 0`；`KevClientBridge` 透過 `threading.local()` 支援每執行緒工廠實例且絕不改寫共用 client 的 `.timeout` 屬性。

## 已驗證／未驗證

- **已驗證（於 `5880286f6dcc1bc207342c482b67b6301147bd31`）**：
  - Beat 1 紅燈證據：`ac_trace.py --red MCTS_S05_1 MCTS_S05_2 MCTS_S05_3 MCTS_S05_4 MCTS_S05_5 --phase mcts-engine-p2-p5`（`--pattern "test_*.py"`）→ exit `0`（`red-p5.md` 結論：通過）。
  - `PY_OLD`（3.9.6）執行 `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_system1_*.py" -v` → 11/11 `OK`。
  - `PY_NEW`（3.15.2）執行 `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p "test_system1_*.py" -v` → 11/11 `OK`；全套 `unittest discover -s tests -v` → 169/169 `OK`（`review-pack-m5-r1.md` exit `0`）。
  - `PY_OLD` 與 `PY_NEW` 執行 `PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_arch.py --all --require-clean-git` → `PASS`；`test_engine_pysyntax.py` → 1/1 `OK`。
  - R1 部分驗收：`ac_trace.py --run --cases MCTS_S05_1 ... MCTS_S05_5 --red-evidence ../mcts-dual-system-records/mcts-engine-p2/red-p5.md`（`--pattern "test_*.py"`）→ exit `3`（`partial-run-p5-r1.md` 結論：通過）。
- **待執行（審查與整合合併閘門）**：
  - 對 `5880286f6dcc1bc207342c482b67b6301147bd31` 執行獨立審計與唯讀程式碼審查，通過後於整合分支執行 squash 合併與完整 `ac_trace.py --run` 驗證。

## 下一步

1. 對 `5880286f6dcc1bc207342c482b67b6301147bd31` 執行獨立里程碑審計與獨立階段程式碼審查。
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
- `../mcts-dual-system-records/mcts-engine-p2/partial-run-p5-r1.md`
