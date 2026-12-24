# Git Branch Workflow 試跑與流程紀錄（mcts-engine-p2）

- 主題：`mcts-engine-p2`（MCTS 雙系統決策引擎 Phase 2 執行期套件）
- 啟動日期：`2026-12-20`
- 整合分支：`feat/mcts-engine-p2`（基準 `main` @ `f5ef7842bad59d235a338652e528625f03ff5df3`）
- 紀錄說明：
  - Phase 1 歷史封存 `mcts-arch-p1/` 保留於本機紀錄目錄並以 `.gitignore` 隔離（避免將本機暫存目錄絕對路徑推送至公開遠端）。
  - Phase 2 之 BDD 核准紀錄（`mcts-engine-p2/acceptance-approval-v*.md`）、紅綠燈證據（`mcts-engine-p2/red-p*.md`、`mcts-engine-p2/acceptance-run-*.md`）、各階段交接檔（`mcts-engine-p2/handoff-p*.md`）與獨立唯讀審查報告（`mcts-engine-p2/review-p*-r*.md`）統一納管於本 `workflow-records` 孤立分支。

## 試跑觀察紀錄

- **2026-12-21｜整合者｜草案 4.4／C7 單輪硬時限操作包絡線**：`p6`（`M6`）第 3–4 輪獨立審查與審計指出 JSON Schema 允許 `per_round_ms >= 1` 且未限制 `top_k` 與候選描述字元上限，無界輸入規模下純記憶體 Python 物件建構與文字處理可能逼近微秒／毫秒級單輪上限；依審查建議詢問使用者確認（方案 A），於整合分支 `docs/plans/mcts-engine-p2.md`（`33a0811`）明定 C7 單輪硬時限操作包絡線（不動 `v1` 驗收規格指紋），並於實作端改用零正則配置目標詞比對與字元量感知收尾預算。
- **2026-12-21｜階段執行者（整合者轉記）｜草案 4.3／5.1 `git merge` 同步整合分支之 trailer 寫法**：階段分支以 `git merge origin/feat/<topic>` 同步整合分支更新時，Git 原生 `git merge` 不支援 `git commit` 的 `--trailer` 旗標；改以預先通過 `git interpret-trailers --parse` 驗證之外部訊息檔搭配 `git merge -F <msg-file>` 執行，即可在不改寫歷史紅燈 SHA 的前提下保留連續 `Refs` 與 `Phase` trailer。
- **2026-12-25｜整合者｜M6（`mcts-engine-p3-p6`）System 2 總時限扣抵與 Phase 2 傳統無 `timeout` 替身相容裁示**：`p6` R1 獨立審查 `review-p6-r1.md` 通過，獨立審計候選報告（因第 35 行未同行附 `路徑:行號` 被檢核器擋為 `.rejected`、exit 1）指出傳統無 `timeout` 簽章替身未套用新增呼叫中／執行器前置時限攔截，並建議先就與既有禁止修改測試（`tests/test_engine_decision.py:614-632`、`:1228-1295`、`:1589-1650`）之相容邊界取得明確裁示；經回報使用者確認採用方案 A，於 `request.md` 明載「豁免：」能力邊界裁示並重切 `slice-m6..m12.md` 後重送 M6 獨立審計。
