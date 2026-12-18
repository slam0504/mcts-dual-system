# ADR-008：L4 `Trajectory Store` 與 Local Overlay fail-closed 隔離

## 狀態
已核准（Accepted）

## 背景
L4 軌跡層收集的搜尋決策分支包含業務上下文、領域約束與模型偏好訊號，屬於私密資料，不得意外流入公開版控倉庫；同時，這批結構化軌跡必須能同時支撐後續監督式蒸餾與偏好對齊兩種離線訓練管線。

## 決策
1. **L4 雙用途結構化軌跡儲存**：
   - `Trajectory Logger` 透過 `Trajectory Store` 結構化紀錄保留分支 `Chosen` 與剪枝／淘汰分支 `Rejected`（對齊 [trajectory.schema.json](../../schemas/trajectory.schema.json)），同時供 Expert Iteration 監督式蒸餾微調與 DPO 直接偏好優化使用。
   - **Expert Iteration**：篩選高勝率 `Golden Trajectory` 與 `Chosen` 路徑進行監督式蒸餾微調。
   - **DPO（Direct Preference Optimization，直接偏好優化）**：以同一父節點 `parent_node_id` 下的 `Chosen` 與 `Rejected` 分支配對進行直接偏好優化訓練，並透過選填欄位 `tree_id` 關聯 `Search Tree` 快照以還原完整決策上下文。
2. **Local Overlay 三態解析與 fail-closed 原則**：
   - 私密儲存位置由環境變數 `KEV_HARNESS_PRIVATE_DIR` 控制：已設定非空路徑時使用該路徑；未設定時預設解析至 `.private/`（並由 `.gitignore` 排除追蹤）。
   - 當設定為空字串 `KEV_HARNESS_PRIVATE_DIR=""`（強制公開模式）時，或私密目錄不可用（未掛載或無法使用）時，必須採 `fail-closed`，僅能不落盤或明確報錯。
   - 禁止將真實軌跡降級寫入 `public_sample` 或任何公開追蹤目錄。`public_sample` 僅供人工去識別化的合成範例（對應 Schema 強制要求 `synthetic == true`）。

## 後果
- 單份結構化軌跡即可同時驅動 Expert Iteration 監督式蒸餾與 DPO 偏好學習，無須維護兩套獨立紀錄格式，且同 `parent_node_id` 設計保證偏好對比來自相同前置上下文。
- `fail-closed` 與 `public_sample` 僅限人工去識別化的合成範例之隔離鐵律，從根源防止非合成業務資料外洩至公開 Git 表面。

## 替代方案
- **私密目錄不可用時允許自動降級寫入公開區（fail-open）**：已否決；該做法會使未掛載環境或設定失誤時將真實資料寫入公開路徑，造成嚴重資料外洩風險。
- **分別建立兩份分離的訓練日誌（一份僅存 `Chosen`，另一份獨立存偏好對）**：增加儲存與同步一致性維護成本，故統一由單一 `Trajectory Store` 同時承載雙用途。
