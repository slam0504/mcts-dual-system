# ADR-002：雙系統分工、`Jev AI` 抽象命名與 L1 無狀態快照注入

## 狀態
已核准（Accepted）

## 背景
在複雜多步驟決策問題中，單靠大型語言模型（System 2）逐層生成與自我反思容易面臨高延遲與探索發散成本；然而若讓輕量級快思考模型（System 1）跨請求記憶隱式對話狀態或假設其具備完整領域常識，則會因模型不具世界知識而導致合規誤判與不可重現的評估結果。此外，架構文件與落地組態對 System 1 模型名稱的指涉亦需統一規範。

## 決策
1. **雙系統明確分工**：
   - **System 2（慢思考，L3 `LLM Gateway`）**：由 `Policy Generator` 以高溫度採樣執行 `Action Expansion` 生成多樣化 `Candidate Action`，並由 `Final Executor` 以低溫度穩定收斂最終行動或回覆。
   - **System 1（快思考，L3 `Fast Evaluator`）**：透過 70–500ms 非同步平行通道執行 `Choice`（`Dynamic Pruning`）、`Noul`（`Early Stopping`）與 `Score`（`Value Scoring`）。
2. **`Jev AI` 抽象命名與實體模型映射**：
   - `Jev AI` 源自首家 System 1 模型廠商命名，僅用於架構概念層之 System 1 抽象概念詞，允許出現範圍嚴格限定於 `README.md`、`docs/**` 與 `config/terms.json`。
   - 所有 Schema 契約、Gherkin 規格、測試夾具與落地執行組態一律正向映射並使用具體安裝模型名稱：`kev-0.8b`、`kev-4b`、`laya-multilingual`。
3. **L1 `State Builder` 無狀態文字快照與領域規則完整注入**：
   - L1 `Context Assembler` 內的 `State Builder` 一律產出**無狀態文字快照**（stateless text snapshot），每次推論請求均攜帶獨立完整快照，不依賴模型跨請求隱式狀態。
   - 因 System 1 模型不具世界知識，每次呼叫前必須將領域規則、約束條件與檢索資料完整注入快照，確保評估基準完全自包含且可重現。

## 後果
- 每次 System 1 呼叫皆為純函數式、無跨請求隱式狀態之推論，大幅簡化平行排程、重試與降級切換。
- 透過 `Jev AI` 範圍治理與具體模型映射，兼顧文件概念溝通清晰度與組態層的零歧義落地。
- 每次推論請求的 `state_text` 承載完整規則與檢索內容，單次輸入 token 長度略增，須配合 L1 摘要與上下文裁切控制在 System 1 70–500ms 通道預算內。

## 替代方案
- **有狀態 Session 快取推論**：由模型端維護跨輪對話與 KV 隱式狀態；因難以支援跨節點平行評估且回滾／重試時易發生狀態漂移而未採用。
- **僅於首輪注入領域規則**：假設模型於後續回合仍記得初始系統提示；因無狀態快照與平行呼叫機制不相容，且易導致合規漏判而未採用。
