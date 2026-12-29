基準 SHA：610cdb9b37db5bb4a1acf21d1e909ef096f8dfd6
受審 SHA：0858c4dd72883c959780d95559029db375b0791a

本輪可通過，僅有一項措辭建議。已依草案第 4.4 節完成唯讀審查。

**審查結果與問題清單**

- 變更範圍符合規劃：`git diff --name-status <基準> <受審>` exit `0`，僅列出 `M README.md`；diff 為新增一行，符合 `/Users/eason/playground/mcts-dual-system-records/docs-readme-promotion-gate/plan.md:7` 的允許清單，未修改程式或測試。
- 新增說明的主要契約與實作一致：報告載入及巢狀格式見 `src/mcts_engine/__main__.py:574`；CLI 對 active 模式啟用強制檢查見 `src/mcts_engine/__main__.py:716`；欄位與門檻檢查見 `src/mcts_engine/shadow.py:269`；錯誤轉為 exit `1` 見 `src/mcts_engine/__main__.py:949`。
- [建議] `README.md:92` 末句改為：「`shadow` 與 `l2_only` 模式不強制要求晉升報告；若提供報告，仍須符合 CLI 的檔案與 JSON 格式要求。」目前「不受影響」可能被理解為忽略任何錯誤報告，但載入程序不依模式分流（`src/mcts_engine/__main__.py:619`），既有測試亦明列 shadow 模式傳入錯誤格式時回傳 `1`（`tests/test_p3_promotion_gate.py:673`）。此為可讀性建議，未達第二層重大三條件。
- 交接紀錄所述變更與本次 diff 相符（`/Users/eason/playground/mcts-dual-system-records/docs-readme-promotion-gate/handoff-p1.md:14`）；HEAD、本機遠端追蹤 ref 與 base tag 的 `git rev-parse` 結果均符合交接內容，exit `0`。

**驗證結果**

下列皆為本輪實測：

- `PYTHONDONTWRITEBYTECODE=1 /opt/homebrew/bin/python3 -B scripts/verify_arch.py --all`：exit `0`，輸出 `PASS`。
- `! grep -n '/Users/' README.md`：exit `0`，無符合內容。
- `git diff --check <基準> <受審>`：exit `0`，無格式問題。
- `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src:tests /opt/homebrew/bin/python3 -B -m unittest -v test_p3_promotion_gate.ShadowGatePromotionTests`：exit `0`，4 項測試全部通過。
- `git show -s --format=%B HEAD | git interpret-trailers --parse`：exit `0`，含正確的 `Refs` 與 `Phase`。
- 審查前後工作樹檢查：exit `0`，porcelain 均無變更輸出。

**未驗證項目與原因**

- 未執行完整 `unittest discover` 與 CLI 整合測試；CLI 測試會建立目錄及寫入設定、報告檔案，違反本次嚴格唯讀限制（`tests/test_p3_promotion_gate.py:417`、`:425`）。
- 未重新連線確認遠端分支；本輪僅確認本機 `origin/feat/docs-readme-promotion-gate-p1` 追蹤 ref，不能據此獨立證明遠端當下狀態。
- 未執行建置；本次僅修改 README，規劃書指定的兩項驗收均已完成（`/Users/eason/playground/mcts-dual-system-records/docs-readme-promotion-gate/plan.md:9`）。

**試跑觀察**

系統 Git 多次回報無法建立 `/tmp/xcrun_db-*` 快取，相關唯讀命令仍回傳 exit `0` 並產出結果；未提升權限或建立替代快取。全程未修改檔案或執行 git 寫入操作。

審查結論：通過