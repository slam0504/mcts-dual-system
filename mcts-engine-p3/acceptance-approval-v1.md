# 核准紀錄：mcts-engine-p3 v1

- 版本：v1
- 規格路徑：docs/acceptance/mcts-engine-p3.md
- 規格 commit：a3aa4ed5dd0e83f0f0e1363893c7d1e8f75bf318
- 規格雜湊：db2acad884b57984493c853d3742a669ff0d2445
- 核准日期：2026-12-23
- 使用者原話：「核准 v1 規格（commit a3aa4ed）：同意 docs/acceptance/mcts-engine-p3.md 全部 28 筆案例（含 MCTSP3_S03_1 既有行為補測）與 MCTSP3_S04_1 至 MCTSP3_S18_1 階段過渡延後驗證設定。」
- 核准範圍：新增 28、修改 0、移除 0、未變 0；區段變動：開頭、案例展開檢查清單、人工例外申請、索取清單

## 接受的例外

| 案例 ID | 例外種類 | 剩餘風險 |
|---|---|---|
| MCTSP3_S04_1 | 延後驗證 | 排定於階段 p4（M4）實作；前序階段 4.6 尚未合入，p4 仍必先提交紅燈 red-p4.md 並於 M12 v2 撤銷例外強制驗收 |
| MCTSP3_S04_2 | 延後驗證 | 排定於階段 p4（M4）實作；前序階段 4.6 尚未合入，p4 仍必先提交紅燈 red-p4.md 並於 M12 v2 撤銷例外強制驗收 |
| MCTSP3_S05_1 | 延後驗證 | 排定於階段 p5（M5）實作；前序階段 4.6 尚未合入，p5 仍必先提交紅燈 red-p5.md 並於 M12 v2 撤銷例外強制驗收 |
| MCTSP3_S05_2 | 延後驗證 | 排定於階段 p5（M5）實作；前序階段 4.6 尚未合入，p5 仍必先提交紅燈 red-p5.md 並於 M12 v2 撤銷例外強制驗收 |
| MCTSP3_S06_1 | 延後驗證 | 排定於階段 p5（M5）實作；前序階段 4.6 尚未合入，p5 仍必先提交紅燈 red-p5.md 並於 M12 v2 撤銷例外強制驗收 |
| MCTSP3_S06_2 | 延後驗證 | 排定於階段 p5（M5）實作；前序階段 4.6 尚未合入，p5 仍必先提交紅燈 red-p5.md 並於 M12 v2 撤銷例外強制驗收 |
| MCTSP3_S07_1 | 延後驗證 | 排定於階段 p5（M5）實作；前序階段 4.6 尚未合入，p5 仍必先提交紅燈 red-p5.md 並於 M12 v2 撤銷例外強制驗收 |
| MCTSP3_S07_2 | 延後驗證 | 排定於階段 p5（M5）實作；前序階段 4.6 尚未合入，p5 仍必先提交紅燈 red-p5.md 並於 M12 v2 撤銷例外強制驗收 |
| MCTSP3_S08_1 | 延後驗證 | 排定於階段 p6（M6）實作；前序階段 4.6 尚未合入，p6 仍必先提交紅燈 red-p6.md 並於 M12 v2 撤銷例外強制驗收 |
| MCTSP3_S08_2 | 延後驗證 | 排定於階段 p6（M6）實作；前序階段 4.6 尚未合入，p6 仍必先提交紅燈 red-p6.md 並於 M12 v2 撤銷例外強制驗收 |
| MCTSP3_S09_1 | 延後驗證 | 排定於階段 p7（M7）實作；前序階段 4.6 尚未合入，p7 仍必先提交紅燈 red-p7.md 並於 M12 v2 撤銷例外強制驗收 |
| MCTSP3_S09_2 | 延後驗證 | 排定於階段 p7（M7）實作；前序階段 4.6 尚未合入，p7 仍必先提交紅燈 red-p7.md 並於 M12 v2 撤銷例外強制驗收 |
| MCTSP3_S10_1 | 延後驗證 | 排定於階段 p8（M8）實作；前序階段 4.6 尚未合入，p8 仍必先提交紅燈 red-p8.md 並於 M12 v2 撤銷例外強制驗收 |
| MCTSP3_S11_1 | 延後驗證 | 排定於階段 p8（M8）實作；前序階段 4.6 尚未合入，p8 仍必先提交紅燈 red-p8.md 並於 M12 v2 撤銷例外強制驗收 |
| MCTSP3_S12_1 | 延後驗證 | 排定於階段 p8（M8）實作；前序階段 4.6 尚未合入，p8 仍必先提交紅燈 red-p8.md 並於 M12 v2 撤銷例外強制驗收 |
| MCTSP3_S12_2 | 延後驗證 | 排定於階段 p8（M8）實作；前序階段 4.6 尚未合入，p8 仍必先提交紅燈 red-p8.md 並於 M12 v2 撤銷例外強制驗收 |
| MCTSP3_S13_1 | 延後驗證 | 排定於階段 p8（M8）實作；前序階段 4.6 尚未合入，p8 仍必先提交紅燈 red-p8.md 並於 M12 v2 撤銷例外強制驗收 |
| MCTSP3_S14_1 | 延後驗證 | 排定於階段 p9（M9）實作；前序階段 4.6 尚未合入，p9 仍必先提交紅燈 red-p9.md 並於 M12 v2 撤銷例外強制驗收 |
| MCTSP3_S14_2 | 延後驗證 | 排定於階段 p9（M9）實作；前序階段 4.6 尚未合入，p9 仍必先提交紅燈 red-p9.md 並於 M12 v2 撤銷例外強制驗收 |
| MCTSP3_S15_1 | 延後驗證 | 排定於階段 p9（M9）實作；前序階段 4.6 尚未合入，p9 仍必先提交紅燈 red-p9.md 並於 M12 v2 撤銷例外強制驗收 |
| MCTSP3_S16_1 | 延後驗證 | 排定於階段 p10（M10）實作；前序階段 4.6 尚未合入，p10 仍必先提交紅燈 red-p10.md 並於 M12 v2 撤銷例外強制驗收 |
| MCTSP3_S16_2 | 延後驗證 | 排定於階段 p10（M10）實作；前序階段 4.6 尚未合入，p10 仍必先提交紅燈 red-p10.md 並於 M12 v2 撤銷例外強制驗收 |
| MCTSP3_S17_1 | 延後驗證 | 排定於階段 p11（M11）實作；前序階段 4.6 尚未合入，p11 仍必先提交紅燈 red-p11.md 並於 M12 v2 撤銷例外強制驗收 |
| MCTSP3_S18_1 | 延後驗證 | 排定於階段 p11（M11）實作；前序階段 4.6 尚未合入，p11 仍必先提交紅燈 red-p11.md 並於 M12 v2 撤銷例外強制驗收 |

## 本版差異

- 摘要：新增 28、修改 0、移除 0、未變 0；區段變動：開頭、案例展開檢查清單、人工例外申請、索取清單

| 異動 | 項目 | 說明 | 來源 |
|---|---|---|---|
| 新增 | MCTSP3_S01_1 | `schema_check.load_schema` 於 `schema_dir=None` 時透過 `importlib.resources.files("mcts_engine.schemas")` 載入全部 5 份隨包 Schema 並保留顯式 `schema_dir` 相容性 | `docs/plans/mcts-engine-p3.md` M3 / AC-1 |
| 新增 | MCTSP3_S01_2 | 子程序將工作目錄切換至儲存庫外獨立 `.scratch/` 目錄且不傳入 `schema_dir` 時載入並驗證全部 5 份 Schema | `docs/plans/mcts-engine-p3.md` M3 / AC-1 |
| 新增 | MCTSP3_S02_1 | 比對 `src/mcts_engine/schemas/*.schema.json` 與根目錄 `schemas/*.schema.json` 之檔案集合、非 symlink 一般檔案屬性與逐檔 SHA-256 雜湊 | `docs/plans/mcts-engine-p3.md` M3 / AC-1 |
| 新增 | MCTSP3_S03_1 | `TrajectoryStore.save_tree` 與 `save_from_tree` 將 `before_write_hook` 透傳至私密原子寫入層並於回呼拋錯時清理暫存檔 | `docs/plans/mcts-engine-p3.md` M3 / AC-1（既有行為補測） |
| 新增 | MCTSP3_S04_1 | 檢核 `setup.cfg` 與 `pyproject.toml` 之套件名稱、版本、`requires-python`、零執行期外部相依與隨包 Schema 規則同步性 | `docs/plans/mcts-engine-p3.md` M4 / AC-1、AC-5 |
| 新增 | MCTSP3_S04_2 | 透過 `setuptools.build_meta.build_wheel` 於 `.scratch/` 離線建置 wheel 並解壓至獨立目錄，以脫離 `src/` 之外部子程序匯入驗證 | `docs/plans/mcts-engine-p3.md` M4 / AC-1、AC-5 |
| 新增 | MCTSP3_S05_1 | 高溫策略生成器（`PolicyGenerator`）經 `HttpChatGateway` 呼叫本地 `127.0.0.1` `/v1/chat/completions` 並將回應解析為候選行動（`Candidate Action`）序列 | `docs/plans/mcts-engine-p3.md` M5 / AC-2、`docs/architecture.md` L3 |
| 新增 | MCTSP3_S05_2 | `HttpChatGateway` 攔截未啟用 `allow_remote=True` 或非 HTTPS 之遠端網址、HTTP 3xx 重導向、HTTP 5xx 與含 `NaN`／`Infinity` 回應 | `docs/plans/mcts-engine-p3.md` M5 / AC-2 |
| 新增 | MCTSP3_S06_1 | 首次回應內容為畸形 JSON、第 2 次（`max_retries=1` 內）為合規候選行動結構時完成重試並解析成功 | `docs/plans/mcts-engine-p3.md` M5 / AC-2 |
| 新增 | MCTSP3_S06_2 | 連續畸形回應超過 `max_retries` 或首次嘗試延遲耗盡共用呼叫截止時限時中止後續重試並 `fail-closed` | `docs/plans/mcts-engine-p3.md` M5 / AC-2 |
| 新增 | MCTSP3_S07_1 | 低溫最終執行器（`FinalExecutor`）經 `HttpChatGateway` 提交黃金軌跡（`Golden Trajectory`）脈絡取得非空解答，遇空白或畸形回應時 `fail-closed` | `docs/plans/mcts-engine-p3.md` M5 / AC-2、`docs/architecture.md` L3 |
| 新增 | MCTSP3_S07_2 | 閘道器僅由 `os.environ[api_key_env]` 讀取憑證，遠端目標缺憑證時 `fail-closed`，且憑證字串不出現於 `repr()` 或任何例外訊息 | `docs/plans/mcts-engine-p3.md` M5 / AC-2、`config/public_boundary.json` |
| 新增 | MCTSP3_S08_1 | 決策引擎（`DecisionEngine`）於呼叫策略生成器前後核對 `run_deadline`，並對支援 `timeout` 參數之實作傳入剩餘秒數 | `docs/plans/mcts-engine-p3.md` M6 / AC-2、ADR-005 |
| 新增 | MCTSP3_S08_2 | 決策引擎於呼叫最終執行器前已耗盡總時限、執行期間逾時或返回後超限時嚴格受 `full_run_max_seconds` 拘束 | `docs/plans/mcts-engine-p3.md` M6 / AC-2、ADR-005 |
| 新增 | MCTSP3_S09_1 | `atomic_write_private_bytes` 與 `atomic_write_private_json` 共用底層安全寫檔邏輯並維持四階段 hook 順序與異常清理 | `docs/plans/mcts-engine-p3.md` M7 / AC-3、ADR-008 |
| 新增 | MCTSP3_S09_2 | `atomic_write_private_bytes` 攔截路徑穿越（`..`、絕對路徑）、symlink 目標或中間目錄、強制公開模式與缺失私密目錄 | `docs/plans/mcts-engine-p3.md` M7 / AC-3、ADR-008 |
| 新增 | MCTSP3_S10_1 | `distill.py` 以 `schema_check.assert_valid` 驗證軌跡（及選填搜尋樹）並決定性匯出 Expert Iteration JSONL，無搜尋樹脈絡時標註 `id_only` | `docs/plans/mcts-engine-p3.md` M8 / AC-3、`schemas/trajectory.schema.json` |
| 新增 | MCTSP3_S11_1 | DPO 匯出僅配對同 `parent_node_id` 下之保留與剪枝分支並強制 `chosen_value - rejected_value > min_margin`（等於邊界不收） | `docs/plans/mcts-engine-p3.md` M8 / AC-3 |
| 新增 | MCTSP3_S12_1 | 依正規化 `task_id` 之穩定 `sha256` 雜湊切分 `train`／`val`，確保同任務多棵搜尋樹不跨集且雙交集為空 | `docs/plans/mcts-engine-p3.md` M8 / AC-3 |
| 新增 | MCTSP3_S12_2 | `task_by_tree_id` 缺少任一受匯出 `tree_id`、映射 `task_id` 為空白字串或同一 `tree_id` 映射矛盾時嚴格 `fail-closed` | `docs/plans/mcts-engine-p3.md` M8 / AC-3 |
| 新增 | MCTSP3_S13_1 | Expert Iteration 與 DPO 匯出僅經 `overlay.require_private_dir` 與原子寫入落盤至私密目錄，於公開模式或目錄不可用時 `fail-closed` | `docs/plans/mcts-engine-p3.md` M8 / AC-3、ADR-008 |
| 新增 | MCTSP3_S14_1 | `KevhRedlineGuard` 動態載入 `kevh.redline.assert_l1` 並顯式傳入 `repo_root`，放行 L1 並將非 L1 之 `RedlineViolation` 轉譯為 `ContractViolation` | `docs/plans/mcts-engine-p3.md` M9 / AC-4、ADR-002 |
| 新增 | MCTSP3_S14_2 | 區分頂層未安裝 `kevh`（預設離線相容或強制要求時 `fail-closed`）與已安裝 `kevh` 但內部匯入錯誤（一律 `fail-closed`） | `docs/plans/mcts-engine-p3.md` M9 / AC-4、`audit-plan-r3.md` 領域提醒 |
| 新增 | MCTSP3_S15_1 | 包裝紅線守衛之執行入口於拒絕 L0、L2（`WF-09`）與未知節點時確保快思考評估器、Shadow 與慢思考閘道呼叫次數皆為 `0` | `docs/plans/mcts-engine-p3.md` M9 / AC-4、ADR-002 |
| 新增 | MCTSP3_S16_1 | `calibration.py` 以獨立真值呼叫 `shadow.compute_ece` 與 `ShadowGate.can_promote` 產出私密校準報告並鎖定人工核准門檻 | `docs/plans/mcts-engine-p3.md` M10 / AC-4、ADR-007 |
| 新增 | MCTSP3_S16_2 | 校準輸入缺漏獨立真值、含重複 `sample_id`、非 `{0, 1}` 標籤、越界或非有限機率、或為空集合時嚴格 `fail-closed` | `docs/plans/mcts-engine-p3.md` M10 / AC-4 |
| 新增 | MCTSP3_S17_1 | 子程序呼叫 `python -m mcts_engine` 之 `run`、`export`、`calibrate` 驗證組合根參數解析、退出碼契約與錯誤訊息憑證隔離 | `docs/plans/mcts-engine-p3.md` M11 / AC-4 |
| 新增 | MCTSP3_S18_1 | 以 CLI 子程序端到端串聯 `run`（寫入私密軌跡與搜尋樹）→ `export`（產出 Expert Iteration 與 DPO `train`／`val`）→ `calibrate`（產出 ECE 校準報告） | `docs/plans/mcts-engine-p3.md` M11 / AC-4 |
| 區段新增 | 區段：開頭 | 不影響案例指紋 | `bdd-acceptance` 驗收規格骨架 |
| 區段新增 | 區段：案例展開檢查清單 | 不影響案例指紋 | `bdd-acceptance` 4.2 八項案例展開檢查清單 |
| 區段新增 | 區段：人工例外申請 | 不影響案例指紋 | `bdd-acceptance` 4.2 人工例外申請（無人工案例） |
| 區段新增 | 區段：索取清單 | 不影響案例指紋 | `bdd-acceptance` 4.2 索取清單（全數 `fake` 無外部索取） |

## 指紋表

| 項目 | 指紋 | 狀態 | 核准於 |
|---|---|---|---|
| MCTSP3_S01_1 | 41416a9e3721dcf5ef4e4196de6e8bed4798de7f38f9f4a34ad3107d55351ed1 | 有效 | v1 |
| MCTSP3_S01_2 | 9710462d85342523dabbbd343f5d9118ac8789ead4cd9e958b939688d0803210 | 有效 | v1 |
| MCTSP3_S02_1 | 1aaebcba6eafafbef51bf837b452e7e55ac04e6e7df717a9473cc2788d2215aa | 有效 | v1 |
| MCTSP3_S03_1 | a2c0fcdd09b5e52c26fafcb5728dc9abf9490c0fcec13f41691da76884da0bfb | 有效 | v1 |
| MCTSP3_S04_1 | 269ce1ca2ca9e2d3235e78bb804ebff21e9d7794256e97802f8ec2f187cafdc7 | 有效 | v1 |
| MCTSP3_S04_2 | 7530c75c908c80b49cf2acadaf4a476074d52fc16a826146b06446ab7a9ed0cf | 有效 | v1 |
| MCTSP3_S05_1 | f4eb5ca66707cb2184107890b71778d222b49c0785863b620a579ea17969e5ab | 有效 | v1 |
| MCTSP3_S05_2 | 8ddc9be01b0bed52bad3cf2589b89e9cda5373b648f422ce825665d8f344af12 | 有效 | v1 |
| MCTSP3_S06_1 | e612205a6210b06a0f7b6e6690740efdd731ecc31f0e627fee1c610a36d23955 | 有效 | v1 |
| MCTSP3_S06_2 | b754cad92513cee77642818fa3aeac7cf5a9726060cd34e80255b3b58aaeeef4 | 有效 | v1 |
| MCTSP3_S07_1 | 9b10edde4d613614ee43c593e98cdaf9473f32fd131d90ff8539abbf60a2a6a5 | 有效 | v1 |
| MCTSP3_S07_2 | 1e7c4beab5b68319be3de54c184ff301741b742bca9ba43be2e550cc246170a1 | 有效 | v1 |
| MCTSP3_S08_1 | a9c360097966f07a81a0a8f11270abdb8cd50769ffa360fb0bc5f0443f09ef62 | 有效 | v1 |
| MCTSP3_S08_2 | fbb0443128e890edb9582d8ceb3b552632f23e273480a4409beb6a9d012b9b76 | 有效 | v1 |
| MCTSP3_S09_1 | d1e1ebbcc15f629ffcac1ca010412fc175e6bc2aaedb6cc4c50255c1870a472d | 有效 | v1 |
| MCTSP3_S09_2 | 38120ee857160e61dff2d7137e06ccc4bc661cbe91b79f9ff938d8a7dec6f017 | 有效 | v1 |
| MCTSP3_S10_1 | 83fcaa1b72293d6a4b7d73b26e582e589b895a80e706a67f16822363ba237d94 | 有效 | v1 |
| MCTSP3_S11_1 | 1f17df0925c142a741265cf605f9b6010efeb38b4a227f243e828e8e8a27ec56 | 有效 | v1 |
| MCTSP3_S12_1 | 7becd2f65f4933c99f3b193823c55589a689971ce674bfe6e5d0d9f3361edefc | 有效 | v1 |
| MCTSP3_S12_2 | fbe53742fc0ea5ed98c8693e7f86385ec784380dcff294c6f4970571e689ddb0 | 有效 | v1 |
| MCTSP3_S13_1 | 0fece79feb02555e881dbe20ebc1aec51f0585ae92c926e5d9e2a0be5d6db742 | 有效 | v1 |
| MCTSP3_S14_1 | 11176fb5ad6ba82d2701b8c72a77df4a679ea341c4297d13e475a7fadb720ee4 | 有效 | v1 |
| MCTSP3_S14_2 | 455f812e894726d7df3754b42af5a10808751514a4add5bce512654a31664fc6 | 有效 | v1 |
| MCTSP3_S15_1 | b2433f919d2fd9096315a7eb0c80218bf508785009bba94034658eca11342f31 | 有效 | v1 |
| MCTSP3_S16_1 | 20a874821b6c762ba38d3905e47241d749f578c161af21528f7d4dfcd241937c | 有效 | v1 |
| MCTSP3_S16_2 | 68d2fd3cb2646f03b1f107060196da4ed03415c2b2c456e9fcf5509a11636282 | 有效 | v1 |
| MCTSP3_S17_1 | be4222e5b769b653377a30c30f797877bb522dc425fa622ec0d686d875109cd4 | 有效 | v1 |
| MCTSP3_S18_1 | cc95b1474b08d29c30efc118e4a1f15b4def51b19df0ad3b9659923297981396 | 有效 | v1 |
| 區段：開頭 | 346aab612907d7024a883b5d4dd980d714642c0ac2f10050ac20295ec5556de5 | 有效 | v1 |
| 區段：案例展開檢查清單 | edc278ab8abc039576f3189108fec1f93e238c75162bdad8e4767abb5083f4d0 | 有效 | v1 |
| 區段：人工例外申請 | ee5a7cd22f00fc36baa7315e1f84824c87342c8698b20e1d7b9b4d66ae417014 | 有效 | v1 |
| 區段：索取清單 | 08d703314c0213e6ed881f4e041c9612ac8e16ceefea3f1a8309b5625e8c901a | 有效 | v1 |
