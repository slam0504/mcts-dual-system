# ADR-009：System 1 Gateway Adapter 契約與 `Noul` 雙命題判定順序

## 狀態
已核准（Accepted）

## 背景
底層 `KevClient.system_one(state, questions)`（參見 `@kev-harness/src/kevh/clients/kev_client.py:264-279,371-415` 與 `@kev-harness/docs/workflow-rag-integration-spec.md:52-181`）為通用型 Fast Evaluator 介面，其問題結構與回傳格式並未針對 MCTS 決策樹的 Top-K 剪枝、合規與目標雙重早停、以及 10 級打分邊界提供強型別保護。若讓 MCTS 搜尋控制層直接依賴底層客戶端格式，將產生 `Noul` 反向提問歧義、邊界值溢位與排序不確定性。

## 決策
建立 **MCTS System 1 Gateway Adapter 抽象契約層**（對應 [system1-request.schema.json](../../schemas/system1-request.schema.json) 與 [system1-response.schema.json](../../schemas/system1-response.schema.json)），排除 `answer_confidence`、棄權門檻與 L0 拆分，並強制執行下列映射與邊界規則：
1. **請求與回應雙向映射**：
   - `Choice` 請求端映射至 `choice.criteria`（非空物件映射）；回應端自 `answers[qid]` 轉換為 `probabilities`、`ranked_top_k` 與 `selected_choice`。當候選數 `M < K` 時保留全部 `M` 個候選（即 `min(M, K)`）；當候選機率平手時，一律以原始候選索引（candidate index）進行決定性裁決。
   - `Score` 請求端映射至 `score.criteria`（非空陣列）與固定 10 級序數標尺 `scale: {"min": 1, "max": 10}`。回應端將分數映射至 `[1, 10]`；若上游回傳 `< 1`、`< 0`、`> 10` 或非有限值（`NaN`／`Inf`），Adapter 邊界必須採 `fail-closed` 拒絕該回應並觸發降級策略（見 ADR-006）。
2. **`Noul` 正向雙命題固定 `const` 契約與 `state_text` 分工**：
   - 請求端 `propositions` 僅接受兩個固定正向二元命題，兩者 `kind` 與 `statement` 皆以 JSON Schema `const` 嚴格鎖定為固定標準字串（任何字元差異皆會遭 `schemas/system1-request.schema.json` 拒絕），結構上禁止傳入任何反向「是否違反規則？」命題，亦禁止呼叫端自創或改寫自由命題文字：
     - `propositions.viability`：`kind` 鎖定 `const: "path_viability"`，`statement` 鎖定 `const: "當前狀態路徑完全遵守所有領域規則與限制條件，且可安全繼續推進。"`
     - `propositions.goal_completion`：`kind` 鎖定 `const: "goal_completion"`，`statement` 鎖定 `const: "當前狀態節點已完整達成任務最終目標。"`
   - **動態上下文與固定命題之分工**：所有動態的領域規則、限制條件、檢索資料與任務目標一律由 L1 `State Builder` 組裝進 `state_text` 統一承載；`propositions.*.statement` 僅負責以固定正向語意觸發評估器之二元機率輸出。
   - Adapter 將兩者映射為共用同一 `state` 的兩個獨立 `noul` 問題：`questions = {"q_viability": {"type": "noul", "text": viability.statement}, "q_goal": {"type": "noul", "text": goal_completion.statement}}`，並取回 `viability_probability = answers["q_viability"].noul` 與 `goal_probability = answers["q_goal"].noul`。
3. **雙門檻與「先驗合規可行性、再驗是否已達標」三態判定順序**：
   - `viability_fail_threshold`（`[0.05, 0.49]`）與 `goal_reached_threshold`（`[0.51, 0.99]`）來源為 `engine-config.early_stopping`，兩區間互不重疊且恆成立 `viability_fail_threshold < goal_reached_threshold`。
   - 判定順序嚴格為：
     1. 若 `viability_probability <= viability_fail_threshold` → 判定 `outcome = "constraint_violated"`、`early_stop = true`（即使 `goal_probability` 偏高仍優先判定違規終止；跳過 `Score` 並以 `0` 分執行 `Backpropagation`）。
     2. 否則若 `goal_probability >= goal_reached_threshold` → 判定 `outcome = "goal_reached"`、`early_stop = true`（合規且已達標終止；跳過 `Score` 並以滿分執行 `Backpropagation`）。
     3. 否則（例：`viability_probability = 0.94`、`goal_probability = 0.01`）→ 判定 `outcome = "continue"`、`early_stop = false`（不得早停，必須繼續執行 `Score`）。

## 後果
- 完全消除反向提問造成的機率語意反轉錯誤，並透過互不重疊門檻區間保證三態判定零歧義。
- 平手索引裁決與上游異常 `fail-closed` 攔截確保 MCTS 搜尋結果具備可重現性與強健性。

## 替代方案
- **允許自由字串 `proposition` 欄位**：由呼叫端自行撰寫任意正向或反向命題文字；因易發生極性誤寫且無法在 JSON Schema 層靜態攔截而未採用。
- **先檢查 `goal_probability` 再檢查 `viability_probability`**：當模型對同時違規與看似達標的狀態皆給出高分時會錯誤放行違規解，故明訂先驗合規可行性、再驗是否已達標。
