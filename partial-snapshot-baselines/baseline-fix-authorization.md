# 整合者與使用者授權紀錄：選項 B 既有測試基線修復（R2-01 授權依據）

- 授權日期：2027-01-02
- 適用階段：`partial-snapshot-baselines-p1`（整合分支 `feat/partial-snapshot-baselines`，受審 SHA `16cee5e3d2209bf0c1d93a849606c5d5ba5b833e`）
- 觸發原因：在未改動之 `main` 基線（`72e7d46`）上，既有 3 支測試檔已於 Python 3.9.6 與 `verify_arch.py --all` / `verify_bdd_trace.py --root .` 失敗，導致 `MCTSSB_S03_1` 無法達成綠燈。
- 使用者明確決策原話：「B」（對應整合者呈交之「選項 B（順手清舊債）：擴大範圍先修完這 3 個既有測試檔的邊界與 Py3.9 問題，再照原 `MCTSSB_S03_1` 跑全倉綠燈」）
- 明確授權修改範圍（限以下 3 個既有測試檔，**嚴禁刪除或削弱任何既有斷言**，已於 `review-p1-r1.md` 與 `review-p1-r2.md` 實測確認零斷言削弱）：
  1. `tests/test_active_gate.py`（`1800-1839`, `2834-2860`：消除 `BDD-DYNAMIC-TEST-MUTATION`）
  2. `tests/test_memory_bridge.py`（`1087`, `1128`, `1158`, `1328`, `1372`, `1436`, `1468`：消除 `BND-ABS-PATH` 與 `BND-SECRET` 靜態誤報）
  3. `tests/test_memory_bridge_tw_adapter_integration.py`（`23-27`, `53-54`：消除 `BND-SECRET` 與 Python 3.9 `write_text(..., newline="\n")` 相容性問題）
- 審查判定指引：上述 3 檔之等價基線修復屬使用者明確授權範圍，不構成「未經授權刪改既有測試」之第一層硬阻塞（仍須確認未削弱任何斷言）。
