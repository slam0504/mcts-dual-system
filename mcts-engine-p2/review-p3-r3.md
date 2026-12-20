# mcts-engine-p2-p3 第 3 輪獨立審查紀錄

基準 SHA：80f0a2be748e74d35a53c617a12bc83acebc3b4f
受審 SHA：545252ece35b2fdc32baa95eefd276a28dd760d2

**前輪 B3、S3 均已解除。本輪另發現 1 項阻塞、2 項建議。** 雙版本單元測試與架構檢查均通過，但一般反向傳播介面仍能對違規終止節點累加正值，實測會改變黃金軌跡。

本輪依草案第 4.4 節審查完整階段差異，未套用 3C 確認輪的縮限範圍。

## 一、問題清單

### [阻塞] B4 一般反向傳播可覆寫終止態的價值語意，造成錯誤選路

**判定為第一層硬阻塞。已重現違反 C2 價值契約且影響搜尋樹累計資料與選路結果的缺陷。**

`docs/plans/mcts-engine-p2.md:114-121` 明定 `constraint_violated` 的反向傳播值為 `0.0`，`goal_reached` 為 `1.0`。

目前各公開介面的防護不一致。

| 位置 | 實際行為 |
|---|---|
| `src/mcts_engine/tree.py:707-728` | `backpropagate()` 僅拒絕已剪枝節點，允許終止節點累加任意 `[0, 1]` 數值 |
| `src/mcts_engine/tree.py:730-739` | `backpropagate_score()` 拒絕終止與剪枝節點 |
| `src/mcts_engine/tree.py:741-751` | `backpropagate_terminal()` 限制來源為開放葉節點，並依原因計算終止值 |
| `src/mcts_engine/tree.py:809-818` | 黃金軌跡依累計平均勝率選路 |

使用正式公開介面建立下列反例，未直接修改節點內部欄位。

```python
s = StateSnapshot("g")
t = TreeManager("t", s)

for parent, child in [
    ("root", "A"),
    ("root", "B"),
    ("A", "bad"),
]:
    t.add_child(parent, child, s)

t.backpropagate("B", 0.4)
t.backpropagate_terminal("bad", "constraint_violated")

print(t.extract_golden_trajectory())

t.backpropagate("bad", 1.0)

print(t.extract_golden_trajectory())
```

Python 3.15.2 實測結果如下，觀察程式 exit 0。

| 項目 | 額外反向傳播前 | 額外反向傳播後 |
|---|---:|---:|
| `bad.terminal_reason` | `constraint_violated` | `constraint_violated` |
| `bad.visits` | 1 | 2 |
| `bad.value_sum` | 0.0 | 1.0 |
| `A` 平均勝率 | 0.0 | 0.5 |
| `B` 平均勝率 | 0.4 | 0.4 |
| 根節點 `value_sum` | 0.4 | 1.4 |
| 黃金軌跡 | `root → B` | `root → A` |

兩次 `export_search_tree()` 均通過 Schema 驗證。

另以 Python 3.9.6、3.15.2 分別對單一違規終止節點執行相同操作，均得到：

```text
before 1 0.0
after constraint_violated 2 1.0 1.0
```

現有 `tests/test_engine_tree.py:443-467` 已驗證終止專用介面的重複呼叫與矛盾原因，但未涵蓋從一般 `backpropagate()` 傳入矛盾數值的路徑。

`handoff-p3.md:6,27` 所述防護因此尚未完整成立。

**修正要求**

- 確保一般反向傳播介面無法對已終止節點累加與終止原因矛盾的數值，並防止已完成的終止結果遭重複計入。
- 保留合法終止反向傳播的原有行為，可將實際祖先累加操作集中於內部函式。
- 補上上述多層樹反例，驗證遭拒後葉節點、祖先累計資料、黃金軌跡及匯出結果均維持原狀。

### [建議] S4 建立子節點時可產生缺少終止原因的終止節點

`src/mcts_engine/tree.py:257-258,286-296` 允許 `add_child()` 直接指定 `status="terminal"`，建立節點時未提供 `terminal_reason`。

批次映射輸入亦有相同行為，見 `src/mcts_engine/tree.py:472-478,527-531,595-605`。

雙版本實測下列兩種輸入。

```python
t.add_child("root", "z", s, status="terminal")
```

```python
t.add_children("root", [
    {"action_id": "z", "status": "terminal"}
])
```

均得到：

```text
single terminal None search_exhausted
batch terminal None search_exhausted
```

後續執行 `mark_terminal(node_id, "goal_reached")` 會因既有原因為 `None` 而遭拒，見 `src/mcts_engine/tree.py:699-702`。

建議限制建立介面直接指定 `terminal`，或要求同時提供有效終止原因。

目前規劃的正式引擎流程會先建立候選節點，再處理終止結果，見 `docs/plans/mcts-engine-p2.md:399`。尚無證據顯示正式流程會直接建立此類終止節點，未達第二層重大三條件。

### [建議] S5 修正 commit subject 未標明對應審查輪次

草案 `git-branch-workflow-draft.md:157-159` 要求小修正的 commit subject 標明對應審查輪次。

`git log --format='%h %s'` 實測兩筆修正提交為：

```text
545252e fix(mcts-engine-p2-p3): 強化批次新增與展開整批預驗證原子性並封鎖非法終止狀態轉換
d290b09 fix(mcts-engine-p2-p3): 改用全迭代子樹走訪消除深樹遞迴上限並補齊 add_children 介面
```

兩筆均未在 subject 標明對應輪次。交接紀錄仍可追溯版本，見 `handoff-p3.md:16-19`。

建議後續修正提交補上輪次，不需為此改寫已送審歷史。

## 二、前輪 B3、S3 複核

### B3 批次展開失敗後殘留部分修改

**已解除。**

重新檢查正式程式的驗證與寫入順序。

| 證據 | 查核結果 |
|---|---|
| `src/mcts_engine/tree.py:415-439` | `Candidate` 與映射輸入均在寫入前檢查描述型別 |
| `src/mcts_engine/tree.py:482-518` | 檢查候選識別碼及保留項目 |
| `src/mcts_engine/tree.py:536-580` | 驗證快照、節點識別碼並準備同步後的快照 |
| `src/mcts_engine/tree.py:584-614` | 在整批準備完成後執行節點與父節點寫入 |
| `src/mcts_engine/tree.py:632-641,668-678` | 兩個公開批次介面均走相同的預先驗證流程 |
| `tests/test_engine_tree.py:181-276` | 補上非法輸入、狀態保留、建立索引及重試結果比較 |

獨立重跑 `review-p3-r2.md:25-48` 的第二筆描述為 `None` 反例，並比較重試後的整份匯出資料與全新搜尋樹。

Python 3.9.6、3.15.2 均得到：

```text
expand_node unchanged; retry identical [0, 1, 2]
add_children unchanged; retry identical [0, 1, 2]
```

兩次觀察程式均 exit 0。非法輸入遭拒後，節點集合與全新搜尋樹相同，下一個建立索引仍為 1。

### S3 已剪枝節點可重新進入終止態

**已解除。**

- `src/mcts_engine/tree.py:690-705` 拒絕將已剪枝節點標為終止。
- `src/mcts_engine/tree.py:707-713,730-736` 拒絕從已剪枝節點執行一般及分數反向傳播。
- `src/mcts_engine/tree.py:741-751` 要求終止反向傳播的來源為開放葉節點。
- `tests/test_engine_tree.py:416-467` 補上剪枝及終止狀態轉換反例。

獨立建立 Top-K 僅保留 `x`、淘汰 `y` 的搜尋樹，對 `y` 分別執行：

- `mark_terminal(..., "goal_reached")`
- `backpropagate_terminal(..., "goal_reached")`
- `backpropagate(..., 1.0)`
- `backpropagate_score(..., 10.0)`

雙版本均拋出 `ContractViolation`，操作前後完整匯出資料相同。實測輸出為：

```text
pruned None ('root',)
```

觀察程式均 exit 0。S3 原始反例已無法重現。

## 三、變更範圍、完成條件與交接紀錄

| 項目 | 查核結果 |
|---|---|
| 基準版本 | `git rev-parse origin/feat/mcts-engine-p2 'mcts-engine-p2-base-v2^{}'` 均符合指定基準 |
| 受審版本 | `git rev-parse HEAD` 符合指定版本，`git branch -r --points-at HEAD` 顯示 `origin/feat/mcts-engine-p2-p3` |
| 祖先關係 | `git merge-base --is-ancestor` exit 0 |
| 修改邊界 | `git diff --stat` 僅新增 `src/mcts_engine/tree.py` 858 行、`tests/test_engine_tree.py` 631 行，符合 `docs/plans/mcts-engine-p2.md:285-286` |
| 完整差異 | 2 個檔案，共新增 1,489 行 |
| 本輪修正 | `git diff --numstat d290b09 HEAD` 顯示正式程式增加 194 行、刪除 108 行，測試增加 148 行、刪除 0 行 |
| 提交順序 | `cfe9ea2` → `414adec` → `d290b09` → `545252e` |
| 提交識別 | `git log --format='%h %s %(trailers:only)'` 確認四筆均有正確 `Phase` 與 `Refs` |
| 追蹤檔案一致性 | `git diff --quiet HEAD` exit 0 |
| 差異格式 | 指定版本區間 `git diff --check` exit 0 |

### M3 完成條件

依 `docs/plans/mcts-engine-p2.md:270-289` 查核。

| 完成條件 | 結果與證據 |
|---|---|
| StateNode 與 TreeManager | 已實作，`tree.py:84-177` |
| UCB1、未造訪優先、建立順序裁決 | 通過，`tree.py:179-233`、`tests/test_engine_tree.py:73-134` |
| 批次建立、剪枝、終止標記 | 前輪反例通過，`tree.py:616-705`，另見 S4 |
| 價值正規化與反向傳播 | 正常案例通過，`tree.py:67-81,707-751`，終止值防護仍有 B4 |
| 收斂與搜尋耗盡 | 通過，`tree.py:753-765`、`tests/test_engine_tree.py:492-545` |
| 最高勝率黃金軌跡 | 正常累計資料下通過，`tree.py:767-819`、`tests/test_engine_tree.py:328-365` |
| 全違規與預算耗盡反例 | 通過，`tests/test_engine_tree.py:366-412,469-490` |
| 匯出與 Schema 驗證 | 通過，`tree.py:821-858`、`tests/test_engine_tree.py:575-627` |
| 零 AI／網路匯入 | 通過，`tree.py:1-16`、`tests/test_engine_tree.py:586-621` |

交接紀錄 `handoff-p3.md:3-6,13-20,24-28` 的版本、檔案範圍、批次修正及剪枝防護均有對應證據。第 6 行對終止節點重複與矛盾反向傳播的描述仍需依 B4 修正。

## 四、BDD 既有七項審查（v4 6.2）

### 1. 案例是否對應實際使用情境

通過。

`docs/acceptance/mcts-engine-p2.md:59-76` 七案涵蓋搜尋、反向傳播、最高勝率選路、違規排除、預算耗盡、收斂與匯出，符合 `docs/plans/mcts-engine-p2.md:54,270-289` 的 M3 範圍。

B4 的跨介面矛盾反向傳播尚未被既有情境完整涵蓋。

### 2. 關鍵斷言是否確實檢查預期結果

逐案檢查結果如下。行號均指 `tests/test_engine_tree.py`。

| 案例 | 查核行號 | 判定 |
|---|---|---|
| MCTS_S03_1 | 73-276 | 通過。未造訪優先、100 次平手裁決、探索項、耗盡切換、批次失敗與重試均有實際斷言 |
| MCTS_S03_2 | 284-326 | 指定映射與祖先累加斷言有效，另缺 B4 反例 |
| MCTS_S03_3 | 328-365 | 通過。明確比較高造訪低勝率與低造訪高勝率，另驗證兩層平手裁決 |
| MCTS_S03_4 | 366-467 | 通過。違規、剪枝、全部違規及非法狀態轉換均有反例 |
| MCTS_S03_5 | 469-490 | 通過。預算耗盡、未造訪兄弟及多層最高勝率路徑 |
| MCTS_S03_6 | 492-545 | 通過。迭代上限、搜尋耗盡、達成目標及深度 1100 |
| MCTS_S03_7 | 547-627 | 通過。Schema、四種節點狀態、匯入限制及非法匯出 |

測試使用正式 `TreeManager`。檢視 `tests/test_engine_tree.py:1-60` 與各測試方法，未見以 mock 取代核心演算法。

### 3. 紅燈是否因目標行為尚未實作

通過。

- `red-p3.md:9-24,28-34` 記錄原始測試 exit 1，七案均為 `NotImplementedError`。
- 實際解析 `.scratch/ac-runs/570c43db/junit.xml`，結果為 7 項、7 errors、零跳過。
- 六案停在建構子，第 2 案停在 `normalize_score()`。
- `git show cfe9ea2:src/mcts_engine/tree.py` 第 36、81 行確認當時為對應的 `NotImplementedError` 空殼。

未見匯入失敗或環境錯誤充當目標行為紅燈。

### 4. 規格與核准版本是否一致

通過。

`acceptance-approval-v1.md:3-9`、`red-p3.md:13-16`、`partial-run-p3-r3.md:15-18` 均記錄相同規格雜湊：

```text
4deab446c5b95bd479db7a4718c5fe026c3ff2f2
```

`git diff --quiet dc69c36 HEAD -- docs/acceptance/mcts-engine-p2.md` exit 0。

### 5. 資料來源宣告是否與測試程式碼相符

通過。

- 紅燈 `.scratch/ac-runs/570c43db/data-sources.jsonl:1-7`。
- 綠燈 `.scratch/ac-runs/d26c8646/data-sources.jsonl:6-12`。
- 測試資料建立與登記程式 `tests/test_engine_tree.py:40-60`。

以 Python 實際解析兩份 JSONL，七案均為 `fake`，案例 ID 與完整測試名稱均符合測試清單。測試使用記憶體內建立的搜尋樹與快照，符合規格資料計畫。

### 6. 測試清單是否完整

通過。

使用 Python AST、JSONL 與 JUnit XML 交叉比對：

- `docs/acceptance/mcts-engine-p2.tests.md:13-19` 的七筆登記。
- `tests/test_engine_tree.py:66,278,328,366,469,492,547` 的七個測試方法。
- `.scratch/ac-runs/d26c8646/junit.xml:75-81` 的七筆執行結果。

實測比對程式 exit 0，三者完整測試名稱集合相同，未發現漏登記或不相干的測試。

### 7. 紅燈後測試修改是否削弱斷言

通過。

`git diff --numstat cfe9ea2 HEAD -- tests`：

```text
270  0  tests/test_engine_tree.py
```

`git diff --numstat d290b09 HEAD -- tests`：

```text
148  0  tests/test_engine_tree.py
```

本輪新增內容主要位於 `tests/test_engine_tree.py:181-276,416-467`，包含批次失敗狀態保留、合法重試以及非法終止狀態轉換。未見刪除原有斷言、跳過測試或提前結束測試的修改。

## 五、BDD 新增六項審查（v5 6.8）

| 項目 | 查核結果與證據 |
|---|---|
| 1. 全版本逐版核對 | 通過。紀錄目錄僅有 `acceptance-approval-v1.md`，實跑 `ac_trace.py --verify-chain`，v1 通過，exit 0 |
| 2. 非情境區段變動 | 通過。`docs/acceptance/mcts-engine-p2.md:1-26` 為檢查清單、人工例外申請與索取清單。核准後規格差異為空，未見增訂案例判定規則 |
| 3. 4.6／4.7 驗證方式 | 規劃符合。`docs/plans/mcts-engine-p2.md:479-486` 指定完整 `--run`、逐版核對及最終撤銷例外，未見改寫結束碼的包裝。實際整合命令待執行 |
| 4. 跨階段斷言保留 | 通過。`git show -s --format=%B 7c293c9` 取得 P1 的 `Reviewed-SHA`，`git diff --stat 2eedd89 HEAD -- tests` 僅新增本階段測試 631 行，P1 測試未異動 |
| 5. 既有案例重新分類 | 通過。`acceptance-approval-v1.md:9` 記錄新增 68、修改 0。規格第 70-76 行七案均標為新增 |
| 6. 核准紀錄可信度與延後驗證 | 通過。紀錄分支為 `workflow-records`，`git ls-files --error-unmatch` 與 `git diff --quiet HEAD` 均 exit 0，該核准檔的 `git log` 僅有 `98d0c66`。七項延後驗證案例均實際執行通過 |

### 延後驗證的額外查核

`acceptance-approval-v1.md:18-24` 將本階段七案列為延後驗證。

`partial-run-p3-r3.md:37-43,112-125` 逐案記錄通過。另實際解析 `.scratch/ac-runs/d26c8646/junit.xml:3,75-81`，取得：

```text
tests=155
failures=0
errors=0
skipped=0
MCTS_S03 實際執行數=7
```

七筆測試均無 failure、error 或 skipped 子項目。

## 六、實測驗證結果

所有 Python 檢查均使用 `-B` 停用 bytecode 寫入。獨立單元測試以 `env -u AC_RUN_DIR` 執行，避免產生資料來源紀錄。

| 命令／檢查 | Python 3.9.6 | Python 3.15.2 |
|---|---|---|
| `python3 -B -m unittest discover -s tests -p test_engine_tree.py` | 7/7，exit 0 | 7/7，exit 0 |
| `python3 -B scripts/verify_arch.py --all` | PASS，exit 0 | PASS，exit 0 |
| B3 兩種批次介面失敗與重試 | 通過，exit 0 | 通過，exit 0 |
| S3 已剪枝節點四種非法操作 | 通過，exit 0 | 通過，exit 0 |
| B4 違規終止節點累加正值 | 重現，exit 0 | 重現，exit 0 |
| B4 多層樹選路改變 | 未另跑 | 重現，exit 0 |
| S4 缺少終止原因的直接建立 | 重現，exit 0 | 重現，exit 0 |

其他唯讀驗證：

| 檢查 | 結果 |
|---|---|
| 指定版本區間 `git diff --check` | exit 0 |
| `git diff --quiet HEAD` | exit 0 |
| `git merge-base --is-ancestor` | exit 0 |
| 核准版本至受審版本規格差異 | exit 0 |
| 核准紀錄追蹤與工作目錄一致性 | exit 0 |
| `ac_trace.py --verify-chain` | 通過，exit 0 |
| 紅燈與綠燈 JUnit、JSONL、測試方法及清單比對 | exit 0 |

反例觀察程式的 exit 0 表示成功執行並取得可供判斷的結果。B4 與 S4 均依實際輸出及程式碼判定。

## 七、未驗證項目與原因

- **獨立重跑完整 unittest 與 `test_engine_*.py`**  
  `tests/test_engine_config.py:223,253,271` 會建立暫存目錄及寫入設定檔，受嚴格唯讀限制未執行。已查核 Python 3.15.2 的既有 155 項 JUnit，未獨立確認 `handoff-p3.md:34-35` 所述雙版本完整套件結果。

- **重新產生 `ac_trace.py --red`、`--run --cases` 或完整 `--run` 報告**  
  執行時會建立執行目錄、JUnit 及資料來源檔案，本輪僅核對既有產物及執行唯讀逐版核對。

- **4.5、4.6、4.7 實際整合驗證**  
  尚未進入對應整合階段，部分操作涉及 Git 寫入。`handoff-p3.md:38-40` 亦列為待執行。

- **遠端即時狀態**  
  未執行 `git fetch`。遠端分支與基準的一致性依本機現有遠端追蹤參照判定。

- **本輪獨立里程碑審計**  
  `handoff-p3.md:39` 將 `audit-m3-r3.md` 列為待執行，本輪未取得該審計結果。

## 八、試跑觀察

1. `partial-run-p3-r3.md:9-10` 的七案全部屬核准例外，必驗案例為零。本輪另逐筆查核 JUnit 與資料來源，確認七案確有執行。

2. `handoff-p3.md:37` 記錄部分驗收 exit 3，符合 `bdd-acceptance/SKILL.md:67,247` 的部分驗收結束碼規則。該報告不能用於完整合併驗收。

3. `red-p3.md:22-23` 標記為事後回放。`workflow/bdd-acceptance/tools/ac_trace.py:2269` 顯示工具位於受測工作目錄外即採用此標記。紅燈開始時間為 23:29:32，介於測試提交 23:28:50 與正式實作提交 23:40:03 之間，未據此判定紅燈證據有問題。

4. B4 的反例顯示 `search-tree.schema.json` 驗證通過仍可能伴隨錯誤的價值累計與黃金軌跡。後續回歸測試應直接檢查祖先累計資料及選路結果。

本輪未修改任何檔案，未執行 Git 寫入操作。前輪 B3、S3 已解除，仍須修正 B4 並以最新提交重新送審。由於仍有第一層硬阻塞，目前不符合草案第 4.4 節的 3C 進入條件。

審查結論：需修正