# mcts-engine-p2-p3 第 2 輪獨立審查紀錄

基準 SHA：80f0a2be748e74d35a53c617a12bc83acebc3b4f
受審 SHA：d290b09a5397b70382c4f292b384a61d0358c096

**前輪 B1、B2 均已解除，S1、S2 也已補強。本輪另發現 1 項阻塞、1 項建議。** 雙版本七項單元測試與架構檢查均通過，但批次展開失敗後會留下不完整的搜尋樹，且無法直接重試。

本輪依草案第 4.4 節審查完整階段差異，未套用 3C 確認輪的縮限範圍。

## 一、問題清單

### [阻塞] B3 批次展開驗證失敗後，搜尋樹仍保留部分修改

**判定為第一層硬阻塞，已有可重現的搜尋樹資料一致性缺陷。**

`src/mcts_engine/tree.py:376-377,413-436` 接受 `Candidate` 物件時，未預先驗證 `description` 型別。相同函式處理字典輸入時，則在第 385–386 行檢查其型別。

後續寫入順序如下。

- `tree.py:595-606` 的 `expand_node()` 先修改父節點的 `candidate_actions`，再逐一建立子節點。
- `tree.py:554-565` 的 `add_children()` 同樣逐一建立子節點。
- `tree.py:246-247` 直到 `add_child()` 才拒絕非字串描述。
- `tree.py:284-287` 已成功建立的前序子節點與父節點狀態不會復原。

使用正式公開介面，在記憶體內建立以下反例，未修改檔案。

```python
s = StateSnapshot("g")
t = TreeManager("t", s)

t.expand_node(
    "root",
    [Candidate("a"), Candidate("b", None)],
    ["a", "b"],
    {"a": s, "b": s},
)
```

Python 3.9.6、3.15.2 均重現下列結果。

| 檢查項目 | 實測結果 |
|---|---|
| 拋出例外 | `ContractViolation: action_description must be a string` |
| 父節點狀態 | `expanded` |
| 已建立子節點 | `['root:a']` |
| 父節點候選清單 | `['a', 'b']` |
| `add_children()` 相同反例 | 同樣殘留 `root:a` |

另以 Python 3.9.6 將第二筆描述修正為合法字串後，對同一棵樹重新執行 `expand_node()`，實測輸出為：

```text
action_description must be a string
cannot expand node 'root' in status 'expanded'
```

接著呼叫 `export_search_tree()` 仍通過 Schema 驗證，輸出含兩個候選動作，實際只有一個子節點。上述觀察程式捕捉例外後正常結束，exit 0。

這項問題的影響已超出非法輸入的錯誤訊息處理。操作遭拒後，原本可展開的父節點已被修改，後續合法重試也遭拒絕。

**修正要求**：在共用 `_build_batch_child_plans()` 階段完成 `Candidate.description` 驗證，確保首次修改搜尋樹前已驗證完整批次。補上 `add_children()` 與 `expand_node()` 的回歸測試，確認第二筆輸入非法時，父節點、候選清單、子節點及建立索引均維持原狀，修正輸入後可成功重試。

### [建議] S3 已剪枝節點仍可透過終止態介面重新進入黃金軌跡

`src/mcts_engine/tree.py:649-655` 已禁止對 `pruned`、`terminal` 節點執行 `backpropagate_score()`，但第 621–628、660–665 行的 `mark_terminal()` 與 `backpropagate_terminal()` 沒有相同的狀態轉換限制。

雙版本 Python 以 `add_children()` 建立兩個候選、僅保留 `x`，再對已剪枝的 `y` 呼叫 `backpropagate_terminal(y.node_id, "goal_reached")`，實測輸出均為：

```text
pruned
terminal goal_reached ('root', 'root:y')
```

觀察程式 exit 0。

`docs/plans/mcts-engine-p2.md:118-120,399` 規定 Top-K 淘汰節點為 `pruned`，後續流程再進行評估。現有介面允許呼叫端覆寫淘汰結果。

建議明確限制已剪枝節點的終止態轉換，並補上反例測試。目前尚未取得後續正式引擎會對已淘汰節點執行此操作的證據，因此未達第二層重大三條件。

## 二、前輪問題複核

| 前輪項目 | 判定 | 本輪獨立證據 |
|---|---|---|
| B1 深層樹遞迴失敗 | 已解除 | `tree.py:166-220` 改為迭代走訪，`tests/test_engine_tree.py:379-397` 補上深度 1100 回歸測試。雙版本獨立重現均正常 |
| B2 缺少 `add_children()` | 已解除 | `tree.py:529-566` 已提供公開介面，`tests/test_engine_tree.py:136-179` 驗證批次建立、Top-K、機率與第二層子節點 |
| S1 UCB1 探索項測試不足 | 已解除 | `tests/test_engine_tree.py:116-134` 以相同造訪分布分別設定 `ucb1_c=1.414`、`0.0`，確認選擇結果分別為 B、A |
| S2 快照識別資訊不一致 | 已解除 | `tree.py:131-136,264-271,513-524` 同步節點識別資訊，`tests/test_engine_tree.py:137-179` 覆蓋根節點及兩層子節點 |

B1 額外使用根節點包含一條深度 1100 的開放分支及一條已剪枝分支，確保實際經過 `_has_open_descendant()`。雙版本均得到：

```text
1100 None
None search_exhausted
```

兩次觀察程式均 exit 0，未發生 `RecursionError`。

## 三、變更範圍、完成條件與交接紀錄

| 項目 | 核對結果 |
|---|---|
| 基準與受審版本 | `git rev-parse HEAD`、`git rev-parse origin/feat/mcts-engine-p2 mcts-engine-p2-base-v2^{}` 均符合指定版本 |
| 階段分支 | `git branch -r --points-at HEAD` 顯示 `origin/feat/mcts-engine-p2-p3` |
| 修改邊界 | `git diff --name-status` 僅新增 `src/mcts_engine/tree.py`、`tests/test_engine_tree.py`，符合規劃書第 285–286 行 |
| 完整差異 | `git diff --stat` 顯示兩個檔案，共新增 1,255 行 |
| R2 修正差異 | `git diff --numstat 414adec HEAD` 顯示正式程式新增 266 行、刪除 52 行，測試新增 122 行、刪除 0 行 |
| 提交順序 | `git log` 確認 `cfe9ea2` 紅燈測試 → `414adec` 正式實作 → `d290b09` 修正 |
| 階段識別 | 三筆 commit 均含 `Phase: mcts-engine-p2-p3` 與 `Refs: mcts-engine-p2-plan-v1` |
| 工作目錄 | `git diff --quiet HEAD` exit 0，`git status --short --untracked-files=no` 無輸出 |

`docs/plans/mcts-engine-p2.md:274-288` 所列 M3 介面、演算法、匯出及指定測試均已有對應實作。正式程式的價值正規化、祖先累加、路徑排序與匯出驗證分別見 `src/mcts_engine/tree.py:58-72,630-665,703-733,735-772`。

交接紀錄 `handoff-p3.md:3-6,12-17,22-26` 的版本、修改範圍與前輪修正內容大致相符。第 24 行關於共用批次驗證的描述，仍須處理本輪 B3。

## 四、BDD 既有七項審查（v4 6.2）

### 1. 案例是否對應實際使用情境

通過。`docs/acceptance/mcts-engine-p2.md:59-76` 的七案涵蓋搜尋、反向傳播、最佳路徑、收斂與匯出，符合 `docs/plans/mcts-engine-p2.md:274-284` 的 M3 範圍。

批次操作失敗後的狀態一致性未受這七案完整覆蓋，另列 B3。

### 2. 關鍵斷言是否確實驗證預期結果

以下行號均指 `tests/test_engine_tree.py`。

| 案例 | 查核範圍 | 結果 |
|---|---|---|
| MCTS_S03_1 | 83–179，未造訪優先、100 次平手裁決、耗盡切換、探索項與批次建立 | 通過 |
| MCTS_S03_2 | 187–229，分數映射、非法輸入、終止值、祖先累加與終止節點拒絕打分 | 通過 |
| MCTS_S03_3 | 237–267，高造訪低勝率反例及兩層平手裁決 | 通過 |
| MCTS_S03_4 | 291–319，違規與剪枝混合、全部違規、已造訪剪枝節點排除 | 通過 |
| MCTS_S03_5 | 327–342，預算耗盡、未造訪兄弟與最佳多層路徑 | 通過 |
| MCTS_S03_6 | 351–397，迭代上限、搜尋耗盡、達成目標與深度 1100 | 通過 |
| MCTS_S03_7 | 424–479，Schema、四種狀態、匯入限制與非法匯出反例 | 通過 |

測試直接呼叫正式 `TreeManager`，未以 mock 替換核心演算法。

### 3. 紅燈是否因目標行為尚未實作

通過。

- `red-p3.md:12-23,28-34` 記錄原始測試 exit 1，七案均為 `NotImplementedError`。
- `.scratch/ac-runs/570c43db/junit.xml` 經 XML 解析，六案停在建構子，第 2 案停在 `normalize_score()`。
- `git show cfe9ea2:src/mcts_engine/tree.py` 第 36、81 行確實為對應空殼。

未見環境錯誤或匯入失敗冒充紅燈。這些證據能證明當時尚未提供實作，各演算法的辨錯能力另依本輪斷言審查判定。

### 4. 規格與核准版本是否一致

通過。

`acceptance-approval-v1.md:3-9`、`red-p3.md:13-16`、`partial-run-p3-r2.md:15-18` 使用相同規格雜湊。

`git diff --quiet dc69c36 HEAD -- docs/acceptance/mcts-engine-p2.md` exit 0。

### 5. 資料來源宣告是否與測試相符

通過。

- 紅燈 `.scratch/ac-runs/570c43db/data-sources.jsonl:1-7`。
- 綠燈 `.scratch/ac-runs/d443e8cc/data-sources.jsonl:6-12`。

實際解析兩組資料，七案均為 `fake`，測試識別名稱均能對應清單，符合 `tests/test_engine_tree.py:40-60` 的記憶體內資料建構方式。

### 6. 測試清單是否完整

通過。

`docs/acceptance/mcts-engine-p2.tests.md:13-19` 的七筆登記，與 `tests/test_engine_tree.py:66,181,231,269,321,344,399` 的測試方法及 `.scratch/ac-runs/d443e8cc/junit.xml:75-81` 一致。

未發現本階段漏登記或不相干的測試。

### 7. 紅燈後測試修改是否削弱斷言

通過。

`git diff --numstat cfe9ea2 HEAD -- tests` 實測輸出：

```text
122  0  tests/test_engine_tree.py
```

另檢視新增內容，涵蓋 UCB1、批次介面、快照同步、終止節點、全違規、已造訪剪枝、深層走訪及非法匯出，未見刪除既有斷言、提前返回、跳過測試或替換正式實作。

## 五、BDD 新增六項審查（v5 6.8）

| 項目 | 審查結果與證據 |
|---|---|
| 1. 全版本逐版核對 | 通過。紀錄目錄僅有 `acceptance-approval-v1.md`。實跑 `ac_trace.py --verify-chain`，v1 通過，exit 0 |
| 2. 非情境區段變動 | 通過。`docs/acceptance/mcts-engine-p2.md:1-26` 為檢查清單、人工例外與索取清單。核准後規格差異為空，未見新增判定規則 |
| 3. 4.6／4.7 驗證方式 | 規劃符合。`docs/plans/mcts-engine-p2.md:479-486` 指定完整 `--run`、逐版核對及最終撤銷例外，未見改寫結束碼的包裝。實際整合命令尚待執行 |
| 4. 跨階段斷言保留 | 通過。`git show -s --format=%B 7c293c9` 取得 P1 的 `Reviewed-SHA`。`git diff --stat 2eedd89 HEAD -- tests` 僅新增本階段測試 483 行，P1 測試未異動 |
| 5. 既有案例重新分類 | 通過。`acceptance-approval-v1.md:9` 記載新增 68、修改 0。規格第 70–76 行七案均標為新增，無修改後仍標既有的案例 |
| 6. 核准紀錄可信度與延後驗證 | 通過。紀錄分支為 `workflow-records`，`git ls-files --error-unmatch`、`git diff --quiet HEAD` 均 exit 0，`git log` 僅有 `98d0c66`。七項延後驗證案例均已實際執行，證據見下段 |

`acceptance-approval-v1.md:18-24` 所列七項例外，均在 `partial-run-p3-r2.md:37-43,112-125` 記錄通過。另查 `.scratch/ac-runs/d443e8cc/junit.xml:3,75-81`，確認七案實際執行，整份 JUnit 為 155 項、零失敗、零錯誤、零跳過。

## 六、實測驗證結果

所有 Python 檢查均停用 bytecode 寫入。獨立單元測試未設定 `AC_RUN_DIR`。

| 命令／檢查 | Python 3.9.6 | Python 3.15.2 |
|---|---|---|
| `python3 -B -m unittest discover -s tests -p test_engine_tree.py` | 7/7，exit 0 | 7/7，exit 0 |
| `python3 -B scripts/verify_arch.py --all` | PASS，exit 0 | PASS，exit 0 |
| 深度 1100、末端開放及耗盡 | 正常，exit 0 | 正常，exit 0 |
| `add_children()`、Top-K 與快照同步 | 正常，exit 0 | 正常，exit 0 |
| 批次非法描述反例 | 重現 B3，exit 0 | 重現 B3，exit 0 |
| 已剪枝節點終止態反例 | 重現 S3，exit 0 | 重現 S3，exit 0 |

其他唯讀檢查：

- `git diff --check` 指定版本區間，exit 0。
- `git diff --quiet HEAD`，exit 0。
- `ac_trace.py --verify-chain`，exit 0。
- 紅燈及綠燈 JUnit、資料來源 JSONL 解析，exit 0。
- B3 修正輸入後重試及匯出觀察，Python 3.9.6，exit 0，確認殘留狀態仍可通過 Schema。

反例觀察程式的 exit 0 表示程式成功執行並取得結果，缺陷判定依其實際狀態與輸出。

## 七、未驗證項目與原因

- **完整 unittest 與 `test_engine_*.py` 獨立重跑**：`tests/test_engine_config.py:223,253,271` 會建立暫存目錄及寫入設定檔，受嚴格唯讀限制未執行。已查核 Python 3.9.6 既有 155 項 JUnit，未獨立確認交接紀錄第 32–33 行的雙版本完整套件結果。
- **重新產生 `ac_trace.py --red`、`--run --cases` 或完整 `--run` 報告**：會寫入執行目錄、JUnit 及資料來源檔案，僅核對既有產物。
- **4.5、4.6、4.7 實際整合驗證**：尚未進入整合階段，且涉及 Git 寫入。`handoff-p3.md:36-38` 亦列為待執行。
- **遠端即時狀態**：未執行 `git fetch`，分支核對依本機現有遠端追蹤參照。

## 八、試跑觀察

1. `partial-run-p3-r2.md:9-10` 顯示七案全部屬核准例外，必驗案例為零。已另查逐案結果與 JUnit，確認七案皆有執行。
2. `handoff-p3.md:35` 記載部分驗收 exit 3，符合 `bdd-acceptance/SKILL.md:67,247` 的預期結束碼。該報告不能用於完整合併驗收。
3. `red-p3.md:23` 標記為事後回放。查核 `bdd-acceptance/tools/ac_trace.py:2269`，工具位於受測工作目錄外即會使用此標記。紅燈執行時間位於測試提交與正式實作提交之間，未據此認定存在事後補造紅燈。
4. 系統 Git 啟動時出現 `xcrun` 快取寫入遭唯讀沙箱拒絕的警告，後續改用 Command Line Tools 的 Git 完成核對。

本輪未修改任何檔案，未執行 Git 寫入操作。前輪兩項阻塞已解除，仍須修正本輪 B3 並以最新提交重新送審。

審查結論：需修正