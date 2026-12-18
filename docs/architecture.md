# MCTS 雙系統決策引擎系統架構

本文件定義 MCTS 雙系統決策引擎（Dual-System MCTS Decision Engine）的四層架構、System 1 Gateway Adapter 雙向映射契約、效能與安全預算、降級回滾策略及核心視覺化圖表。所有術語皆遵循 [術語表](glossary.md) 與 [terms.json](../config/terms.json)。

## 1. 四層分層架構（L1–L4）

本系統依職責分離劃分為 L1 至 L4 四個層級，僅允許上層向相鄰下層或定義明確之閘道介面發起單向依賴：

- **L1 介面與上下文層（Interface & Context Layer）**：包含 `Context Assembler` 與其內部的 `State Builder`。`State Builder` 負責將當前狀態組裝為**無狀態文字快照**（stateless text snapshot），每次推論請求均攜帶獨立完整快照，不依賴模型跨請求隱式狀態。由於 System 1 模型不具世界知識，每次呼叫前必須將領域規則、約束條件與檢索資料完整注入快照。
- **L2 搜尋控制層（MCTS Orchestration Layer）**：包含 `Decision Engine` 與純演算法、零 AI 依賴的 `Tree Manager`。負責維護 `Search Tree` 與 `State Node` 拓撲、以 UCB1（`ucb1_c`）執行 `Node Selection`、控管 `max_iterations` 迭代預算、執行 `Backpropagation`，並在搜尋結束時產出 `Golden Trajectory`。
- **L3 雙系統推論層（Dual-Process Inference Layer）**：整合兩條異質推論路徑：
  - **System 2 `LLM Gateway`**：由 `Policy Generator` 以高溫度採樣執行 `Action Expansion` 生成多樣化 `Candidate Action`，並由 `Final Executor` 以低溫度穩定收斂最終決策輸出。
  - **System 1 `Fast Evaluator`**：透過 70–500ms 非同步平行通道，對齊 `Jev AI` 抽象概念並落地呼叫 `kev-0.8b`、`kev-4b` 或 `laya-multilingual`，提供 `Choice`（`Dynamic Pruning`）、`Noul`（`Early Stopping`）與 `Score`（`Value Scoring`）三個原語。
- **L4 軌跡紀錄與演進層（Telemetry & Distillation Layer）**：由 `Trajectory Logger` 讀取並透過 `Trajectory Store` 將保留分支 `Chosen` 與剪枝或淘汰分支 `Rejected` 結構化儲存至 `.private/` 私密目錄（由 `KEV_HARNESS_PRIVATE_DIR` 指定），同時供以下兩種用途：
  1. **Expert Iteration**：篩選高勝率 `Golden Trajectory` 與 `Chosen` 路徑進行監督式蒸餾（supervised distillation）微調。
  2. **DPO（Direct Preference Optimization，直接偏好優化）**：以同一父節點 `parent_node_id` 下的 `Chosen` 與 `Rejected` 分支配對進行偏好學習，並透過選填欄位 `tree_id` 關聯 `Search Tree` 快照以還原完整決策上下文。

真實軌跡禁止降級寫入 `public_sample`，私密目錄不可用或 `KEV_HARNESS_PRIVATE_DIR=""` 時一律採 `fail-closed`（不落盤或明確報錯）。`public_sample` 僅供人工去識別化的合成範例。

## 2. 系統架構與互動圖表（Mermaid）

### 2.1 L1–L4 四層資料流與 Adapter 邊界

```mermaid
flowchart TD
    L1["L1: Context Assembler / State Builder (Stateless Snapshot)"] --> L2["L2: Decision Engine / Tree Manager (Pure MCTS)"]
    subgraph SG1["L3: Dual-System Inference Layer"]
        S2P["Policy Generator (System 2 High-Temp)"] --> L2
        L2 -->|"Adapter (system1-request)"| S1A["System 1 Gateway Adapter"]
        S1A <-->|"system_one(state, questions)"| KEV["KevClient / Fast Evaluator (kev-0.8b / kev-4b / laya-multilingual)"]
        S1A -->|"Choice / Noul / Score (system1-response)"| L2
        L2 --> S2F["Final Executor (System 2 Low-Temp)"]
    end
    L2 -->|"Chosen & Rejected + parent_node_id"| L4["L4: Trajectory Logger / Trajectory Store (.private/)"]
    L4 -->|"Golden Trajectory"| EI["Expert Iteration (Supervised Distillation)"]
    L4 -->|"Same parent_node_id Pairs"| DPO["DPO Training"]
```

### 2.2 單輪 MCTS 平行評估互動圖

單輪評估嚴格遵循三階段次序：先執行 `Choice` 保留 Top-K 個候選，接著對 Top-K 子節點跨節點非同步平行執行 `Noul` 雙命題早停檢查，最後僅對未觸發終止的存活子節點平行執行 `Score`。

```mermaid
sequenceDiagram
    participant Engine as Decision Engine
    participant Sys1 as Fast Evaluator
    Engine->>Sys1: Choice(Top-K)
    alt Top-K candidates remain
        par Parallel Noul Check
            Engine->>Sys1: Noul(q_viability & q_goal)
            Sys1-->>Engine: viability_probability & goal_probability
        end
        opt Survived nodes
            par Parallel Score Evaluation
                Engine->>Sys1: Score(1..10)
                Sys1-->>Engine: score
            end
        end
    end
```

### 2.3 單一 `State Node` 生命週期狀態機

```mermaid
stateDiagram-v2
    [*] --> NodeSelection
    NodeSelection --> ActionExpansion : expand
    ActionExpansion --> DynamicPruning : Choice
    DynamicPruning --> EarlyStopping : Noul
    state "Early Stopping Gate" as EarlyStopping {
        [*] --> ViabilityCheck
        ViabilityCheck --> GoalCheck : viable
        ViabilityCheck --> Backpropagation : constraint_violated
        GoalCheck --> [*] : evaluated
    }
    EarlyStopping --> ValueScoring : continue
    EarlyStopping --> Backpropagation : early_stop
    ValueScoring --> Backpropagation : score
    Backpropagation --> [*]
```

## 3. System 1 Gateway Adapter 雙向映射契約

本系統以 [system1-request.schema.json](../schemas/system1-request.schema.json) 與 [system1-response.schema.json](../schemas/system1-response.schema.json) 作為 **MCTS System 1 Gateway Adapter 抽象契約層**，對齊 `@kev-harness/docs/workflow-rag-integration-spec.md:52-181` 與 `@kev-harness/src/kevh/clients/kev_client.py:264-279,371-415`，並排除 `answer_confidence`、棄權門檻與 L0 拆分。

### 3.1 請求端雙向映射（Adapter ↔ `KevClient.system_one`）

| Adapter 請求欄位（`system1-request`） | `KevClient.system_one(state, questions)` 映射 | 結構約束與說明 |
|---|---|---|
| `state_text` | `state` | 由 L1 `State Builder` 產出之無狀態文字快照，完整注入領域規則、約束條件與檢索資料 |
| `model_id` | 目標執行模型 | 僅允許具體模型 `kev-0.8b`、`kev-4b`、`laya-multilingual` |
| `primitive = "choice"` + `options` | `questions[qid]`（`type: "choice"`, `criteria`） | 底層 `choice.criteria` 為非空物件映射；Adapter 傳入 `options.candidates` 與 `options.top_k` |
| `primitive = "noul"` + `propositions` | 共用同一 `state` 的兩個獨立 `noul` 問題 | `questions = {"q_viability": {"type": "noul", "text": viability.statement}, "q_goal": {"type": "noul", "text": goal_completion.statement}}` |
| `primitive = "score"` + `scale` | `questions[qid]`（`type: "score"`, `criteria`） | 底層 `score.criteria` 為非空陣列；Adapter 固定使用 10 級序數標尺 `scale: {"min": 1, "max": 10}` |

### 3.2 回應端雙向映射（`answers[qid]` ↔ Adapter `result`）

| `KevClient` 回應欄位（`answers[qid]`） | Adapter 回應欄位（`system1-response` `result`） | 轉換與邊界規則 |
|---|---|---|
| `answers[qid].probabilities` / `choice` | `probabilities`、`ranked_top_k`、`selected_choice` | 依機率降序排列，取前 `min(M, K)` 個候選（當候選數 `M < K` 時保留全部 `M` 個）；機率平手時依原始候選索引（candidate index）決定性裁決；`selected_choice` 為 top-1 字串 |
| `answers["q_viability"].noul` 與 `answers["q_goal"].noul` | `viability_probability`、`goal_probability`、`early_stop`、`outcome`、`applied_thresholds` | 門檻取自 `engine-config.early_stopping`；依下述三態順序判定 `outcome` 與 `early_stop` |
| `answers[qid].score` | `score`、`scale` | 映射至 `[1, 10]`；若上游回傳 `< 1`、`< 0`、`> 10` 或非有限數值，於 Adapter 邊界 `fail-closed` 拒絕並觸發降級 |

### 3.3 `Noul` 雙命題與三態判定順序

`system1-request` 之 `propositions` 僅接受兩個以 JSON Schema `const` 鎖定標準字串的正向二元命題，結構上拒絕任何反向違規提問，且呼叫端不得在 `propositions.*.statement` 自創或改寫自由命題文字（任何字元差異皆會遭 `const` 驗證拒絕）：

- `propositions.viability`：`kind` 固定為 `const: "path_viability"`，`statement` 鎖定為 `const` 固定標準字串 `"當前狀態路徑完全遵守所有領域規則與限制條件，且可安全繼續推進。"`
- `propositions.goal_completion`：`kind` 固定為 `const: "goal_completion"`，`statement` 鎖定為 `const` 固定標準字串 `"當前狀態節點已完整達成任務最終目標。"`

動態的領域規則、限制條件、檢索資料與任務目標一律由 L1 `State Builder` 組裝進 `state_text` 統一承載，與上述固定正向命題形成明確分工。Adapter 取得 `viability_probability` 與 `goal_probability` 後，嚴格依**先驗合規可行性、再驗是否已達標**順序判定：

1. **違規終止優先**：若 `viability_probability <= viability_fail_threshold`，一律判定 `outcome = "constraint_violated"`、`early_stop = true`（即使 `goal_probability` 偏高亦同），跳過 `Score` 並以 `0` 分執行 `Backpropagation`。
2. **合規且達標終止**：否則若 `goal_probability >= goal_reached_threshold`，判定 `outcome = "goal_reached"`、`early_stop = true`，跳過 `Score` 並以滿分執行 `Backpropagation`。
3. **合規未達標繼續**：否則（例如第 1 步合規但尚未完成目標：`viability_probability = 0.94`、`goal_probability = 0.01`），判定 `outcome = "continue"`、`early_stop = false`，不得早停，必須繼續對存活節點平行執行 `Score`。

## 4. 延遲預算、Shadow Mode、降級與回滾

- **延遲預算**：
  - 單輪 MCTS 迭代延遲預算控制在 <= 2 秒（2000ms），對應 [engine-config.schema.json](../schemas/engine-config.schema.json) 的 `latency_budget.per_round_ms`。
  - 30 輪總決策時間控制在 45–60 秒（<= 60 秒），對應 `latency_budget.full_run_max_seconds`。
- **Shadow Mode 校準放行閘門**：
  - Shadow Mode 校準閘門要求 ECE <= 0.05（引用 `@kev-harness/config/thresholds.json:1-5`）。
  - 在 `shadow` 模式下鎖定四個固定安全旗標（對齊 `@kev-harness/src/kevh/shadow/gate.py:57-64` 與 `engine-config.schema.json`）：
    ```json
    {
      "mode": "shadow",
      "shadow_only": true,
      "enables_l1_traffic": false,
      "decision_applied": false,
      "finding_c_permitted": false,
      "calibration_gate": {
        "ece_max": 0.05
      }
    }
    ```
  - ECE <= 0.05 僅為晉升放行的必要條件，不得自動放行 L1 流量，須經人工審核確認後方可手動切換至 `active` 模式。
- **降級容錯策略**：當 System 1 `Fast Evaluator` 逾時或發生異常時，系統自動切換並採用 `Heuristic Rules`（`heuristic_rules`）與本地端輕量模型（`local_lightweight_model`）作為雙重降級策略。
- **秒級手動回滾與 Local Overlay**：
  - 設定環境變數 `KEVH_L1_ENABLED=0` 執行秒級回滾，於 <= 5 秒（下一輪迭代前）生效並使 `system1_calls_after_rollback == 0`。詳細操作模型見 [overlay-and-rollback.md](overlay-and-rollback.md)。
  - 所有實機軌跡統一寫入由 `KEV_HARNESS_PRIVATE_DIR` 管控的 `.private/` 目錄，與公開版控表面隔離。

## 5. 相關規格與 ADR 索引

- 契約檔案：[system1-request](../schemas/system1-request.schema.json)、[system1-response](../schemas/system1-response.schema.json)、[search-tree](../schemas/search-tree.schema.json)、[trajectory](../schemas/trajectory.schema.json)、[engine-config](../schemas/engine-config.schema.json)
- 組態定義：[terms.json](../config/terms.json)、[public_boundary.json](../config/public_boundary.json)
- 決策紀錄：[ADR-001](adr/ADR-001-layered-architecture.md) ～ [ADR-010](adr/ADR-010-public-boundary-verification.md)
