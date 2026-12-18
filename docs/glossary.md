# BDD 共同語言與術語表（Ubiquitous Language Glossary）

本術語表嚴格對齊 [terms.json](../config/terms.json) 的 `canonical_terms` 與 `model_mapping` 定義。所有架構文件、ADR、BDD 規格與驗證規則皆須統一採用下列標準中英文對照詞彙，嚴禁混用未定義之同義詞。

## 標準術語對照表（15 個核心術語）

| 英文標準詞（Canonical EN） | 中文標準詞（Canonical ZH） | 分類（Category） | 對應原語 / 角色說明 |
|---|---|---|---|
| Decision Engine | 決策引擎 | `actor_component` | L2 搜尋控制核心，統籌 MCTS 迴圈與預算控制 |
| Context Assembler | 上下文組裝器 | `actor_component` | L1 介面組裝器，透過 `State Builder` 產出無狀態文字快照 |
| Policy Generator | 策略生成器 | `actor_component` | L3 System 2 高溫度策略模型，負責擴展候選行動 |
| Fast Evaluator | 快思考評估器 | `actor_component` | L3 System 1 低延遲非同步平行評估通道 |
| Final Executor | 最終執行器 | `actor_component` | L3 System 2 低溫度收斂模型，產出最終確定行動或回應 |
| Search Tree | 搜尋樹 | `tree_state_entity` | 記錄整輪 MCTS 探索狀態與拓撲的樹狀結構實體 |
| State Node | 狀態節點 | `tree_state_entity` | 搜尋樹中單一決策狀態之節點，含造訪次數與累積價值 |
| Candidate Action | 候選行動 | `tree_state_entity` | 由 `Policy Generator` 擴展產生之待評估行動項目 |
| Golden Trajectory | 黃金軌跡 | `tree_state_entity` | 搜尋收斂後獲選之最佳路徑序列 |
| Node Selection | 節點選擇 | `action_primitive` | 依 UCB1 演算法自搜尋樹挑選下一待探索狀態節點 |
| Action Expansion | 行動擴展 | `action_primitive` | 呼叫 `Policy Generator` 針對當前狀態節點展開候選行動 |
| Dynamic Pruning | 動態剪枝 | `action_primitive` | 對應 System 1 原語 `Choice`，保留前 Top-K 個候選並淘汰低機率分支 |
| Early Stopping | 早停檢查 | `action_primitive` | 對應 System 1 原語 `Noul`，平行檢驗合規可行性與目標達成兩項正向命題 |
| Value Scoring | 價值打分 | `action_primitive` | 對應 System 1 原語 `Score`，對未終止存活節點進行 `[1, 10]` 序數標尺評分 |
| Backpropagation | 反向傳播 | `action_primitive` | 沿搜尋樹父節點鏈向上更新造訪次數與累積價值 |

## 模型映射（`Jev AI` → 實體安裝模型）

`Jev AI` 源自首家 System 1 模型廠商命名，為本架構對 System 1 快思考模型所定義之**抽象概念名稱**，僅用於 `README.md`、`docs/**` 與 `config/terms.json` 的架構概念層描述；在實際組態、Schema 契約與推論呼叫中，`Jev AI` 一律映射至下列三個實體安裝模型：

| 抽象概念 | 實體安裝模型 | 角色與使用場景說明 |
|---|---|---|
| Jev AI | `kev-0.8b` | 輕量超低延遲 System 1 評估模型，適用高併發 `Choice` 與 `Noul` 通道 |
| Jev AI | `kev-4b` | 中等容量 System 1 評估模型，適用高精度 `Score` 與複雜領域約束檢驗 |
| Jev AI | `laya-multilingual` | 多語系 System 1 評估模型，適用中英混排狀態快照與跨語言領域規則判斷 |

## 術語治理原則

1. **單一詞彙**：跨文件提及角色、實體與動作時，須逐字使用上表中英文標準詞；其中 `Dynamic Pruning` 對應 `Choice`、`Early Stopping` 對應 `Noul`、`Value Scoring` 對應 `Score`。
2. **範圍限制**：抽象詞 `Jev AI` 僅能出現於文件與詞庫定義層；所有 `schemas/*.schema.json`、`features/*.feature`、`fixtures/**` 與落地組態皆須直接引用 `kev-0.8b`、`kev-4b` 或 `laya-multilingual`。
