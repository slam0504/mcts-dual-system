# mcts-engine-p2-p3 第 1 輪獨立審查紀錄

基準 SHA：80f0a2be748e74d35a53c617a12bc83acebc3b4f
受審 SHA：414adec369795f2c0e96bc91a3bb2cf20f177593

**本輪判定需修正，共 2 項阻塞、2 項建議。** 七項 BDD 測試均通過，但另行實測發現深層搜尋樹無法判定收斂，且缺少規劃書指定的 `add_children` 介面。

## 一、問題清單

### [阻塞] B1 深層搜尋樹觸發 RecursionError，無法判定搜尋耗盡

**判定依據為第一層硬阻塞，實測驗證失敗且未滿足 MCTS_S03_6。**

- `src/mcts_engine/tree.py:158-166` 的 `_has_open_descendant()` 使用遞迴走訪子樹。
- `src/mcts_engine/tree.py:177-181,463-464` 的節點選擇與收斂判定均依賴此函式。
- `src/mcts_engine/config.py:354` 的 `max_iterations` 未設定上限。
- `docs/acceptance/mcts-engine-p2.md:75` 要求全樹無可展開節點時準確判定收斂原因。

獨立重現時設定 `max_iterations=2000`，透過公開介面建立深度 1100 的單一路徑。

| 測試情境 | 預期 | 實測 |
|---|---|---|
| 最末節點仍為 `open` | `None` | Python 3.9.6、3.15.2 均 `RecursionError`，exit 1 |
| 最末節點為違規終止，全樹 `open` 數量為 0 | `search_exhausted` | Python 3.9.6 `RecursionError`，exit 1 |

實測堆疊指向 `tree.py:463 → 180 → 164`，其中第 164 行重複遞迴超過 990 次。

**修正要求**：改用不依賴 Python 遞迴深度的走訪方式，補上深層樹仍可搜尋與全部耗盡兩種回歸測試。

### [阻塞] B2 缺少規劃書指定的 `add_children` 介面

**判定依據為第一層硬阻塞，階段完成條件未達。**

`docs/plans/mcts-engine-p2.md:278` 明列須實作 `add_children`。

實際提供的介面為：

- `src/mcts_engine/tree.py:201-211` 的 `add_child()`。
- `src/mcts_engine/tree.py:297-305` 的 `expand_node()`。

雙版本 Python 實測 `hasattr(TreeManager, "add_children")` 均回傳 `False`。`git grep -n 'add_children'` 也只有規劃書第 278 行命中。

已確認 `expand_node()` 具備批次建立子節點的能力，但 `handoff-p3.md:21-24` 未記錄介面替換決議，現有證據不足以認定規劃書指定的介面已正式變更。

**修正要求**：提供指定介面並驗證其批次建立行為，或由整合者取得介面替換的明確決議並更新規劃依據。

### [建議] S1 UCB1 探索項缺少能辨識公式錯誤的測試

`tests/test_engine_tree.py:83-113` 已驗證未造訪優先、100 次平手裁決及子樹耗盡切換，但尚未驗證探索項會改變選擇結果。

我在獨立 Python 行程的記憶體內，將 `src/mcts_engine/tree.py:195-196` 的探索項替換為 `0.0`，未修改任何檔案。

實測結果：

```text
original B
mutant A
Ran 7 tests
OK
```

反例使用 A 造訪 10 次、平均值 0.8，B 造訪 1 次、平均值 0.4。原實作選 B，移除探索項後選 A，現有七項測試仍全部通過。

建議將此反例納入 `MCTS_S03_1`。目前正式實作有使用規劃書第 277 行指定的公式，因此列為測試覆蓋建議。

### [建議] S2 自動配置節點 ID 時，快照識別資訊可能與節點不一致

- `src/mcts_engine/models.py:32-33` 的快照預設為 `node_id="root"`、`depth=0`。
- `src/mcts_engine/tree.py:278-295,366-384` 會配置新的子節點 ID，但已有快照時保留原快照。
- `src/mcts_engine/tree.py:243-248` 直接將該快照存入子節點。

以預設 `StateSnapshot("g")` 呼叫 `expand_node()`，兩個 Python 版本均得到：

```text
node.node_id        root:a
node.depth          1
node.snapshot.node_id  root
node.snapshot.depth    0
```

建議明確規定快照識別資訊的契約，於配置節點時同步或拒絕不一致輸入。目前尚未取得後續階段必然依賴該欄位的證據，未達第二層重大三條件。

## 二、變更範圍與交接核對

| 檢查項目 | 結果與證據 |
|---|---|
| 基準與受審版本 | `git rev-parse HEAD`、`git rev-parse origin/feat/mcts-engine-p2`、base-v2 tag 均符合指定版本 |
| 階段分支 | `git branch -r --points-at HEAD` 顯示 `origin/feat/mcts-engine-p2-p3` |
| 修改邊界 | `git diff --name-status` 僅新增 `src/mcts_engine/tree.py`、`tests/test_engine_tree.py`，符合規劃書第 285–286 行 |
| 變更規模 | `git diff --stat` 顯示 2 個檔案、919 行新增 |
| 提交順序 | `git log` 確認先提交測試與空殼 `cfe9ea2`，再提交正式實作 `414adec` |
| 紅燈 trailer | `git interpret-trailers --parse` 取得 `Phase: mcts-engine-p2-p3` 及正確 `Refs` |
| 交接紀錄 | `handoff-p3.md:12-17` 的版本、檔案及紅燈提交資訊相符，完成宣告仍須處理 B1、B2 |

正式實作的價值正規化、終止態映射、祖先累加及黃金軌跡排序，分別符合 `docs/plans/mcts-engine-p2.md:114-135`，實作見 `tree.py:58-72,421-451,467-519`。

## 三、BDD 既有七項審查（v4 6.2）

### 1. 案例與實際使用情境

七案涵蓋搜尋、反向傳播、路徑選擇、收斂與匯出，符合 `docs/acceptance/mcts-engine-p2.md:59-76` 的 M3 使用情境。深層樹的收斂缺陷另列 B1。

### 2. 關鍵斷言有效性

下表行號均指 `tests/test_engine_tree.py`。

| 案例 | 實際檢查內容 | 判定 |
|---|---|---|
| S03_1 | 83–113，未造訪優先、100 次同分裁決、耗盡切換 | 已驗證所列情境，探索項缺口見 S1 |
| S03_2 | 121–160，三個分數、兩種終止值、非法輸入、祖先累加 | 通過 |
| S03_3 | 172–198，最高平均勝率反例與兩層平手裁決 | 通過 |
| S03_4 | 210–224，違規及剪枝後僅回傳根節點 | 通過 |
| S03_5 | 232–247，預算耗盡、未造訪兄弟及最佳多層路徑 | 通過 |
| S03_6 | 255–281，迭代上限、搜尋耗盡、達成目標 | 既有情境通過，額外驗證失敗見 B1 |
| S03_7 | 308–357，Schema、四種狀態、黃金軌跡及 AST 匯入檢查 | 通過 |

### 3. 紅燈原因

`red-p3.md:28-34` 記錄七案均因 `NotImplementedError` 失敗。

另核對 `.scratch/ac-runs/570c43db/junit.xml:14,29,44,59,74,89,104`，六案停在紅燈版本的建構子，第 2 案停在 `normalize_score()`。

對照紅燈版本 `src/mcts_engine/tree.py:36,81`，可確認是目標實作尚未提供，未見匯入或環境錯誤。這些紅燈只能證明空殼尚未實作，不能單獨證明各演算法斷言具備辨錯能力。

### 4. 規格與核准版本

`acceptance-approval-v1.md:3-9` 與 `partial-run-p3-r1.md:15-18` 的規格雜湊一致。

`git diff --quiet dc69c36 HEAD -- docs/acceptance/mcts-engine-p2.md` exit 0。

### 5. 資料來源宣告

`.scratch/ac-runs/ced56f90/data-sources.jsonl:1-7` 七筆均為 `fake`，符合 `tests/test_engine_tree.py:40-60` 的記憶體內資料建立方式。測試直接呼叫正式 `TreeManager`，未替換其核心演算法。

### 6. 測試清單完整性

`docs/acceptance/mcts-engine-p2.tests.md:13-19` 七筆登記與實際測試名稱一致。`partial-run-p3-r1.md:112-125` 逐案列出通過結果，JUnit 第 3 行記錄 `tests="7"`、`failures="0"`、`errors="0"`、`skipped="0"`。

### 7. 紅燈後測試異動

`git diff --quiet cfe9ea2 HEAD -- tests` exit 0。紅燈後未修改測試，未發現削弱斷言或刪除測試。

## 四、BDD 新增六項審查（v5 6.8）

| 項目 | 審查結果 |
|---|---|
| 1. 全版本逐版核對 | 紀錄目錄僅有 `acceptance-approval-v1.md`。實跑 `ac_trace.py --verify-chain`，v1 通過，exit 0 |
| 2. 非情境區段 | `docs/acceptance/mcts-engine-p2.md:1-26` 為檢查清單、人工例外與索取清單。核准後規格 diff 為空，未見新增判定規則 |
| 3. 4.6／4.7 驗證方式 | `docs/plans/mcts-engine-p2.md:479-486` 指定完整 `--run` 與逐版核對，未見改寫結束碼的包裝。實際整合指令尚未執行 |
| 4. 跨階段斷言保留 | `git diff --stat 2eedd89 HEAD -- tests` 僅新增本階段測試 361 行。P1 既有測試無異動 |
| 5. 既有案例重新分類 | `acceptance-approval-v1.md:9` 記載新增 68、修改 0。規格第 70–76 行七案均標為新增，無修改後仍標既有的案例 |
| 6. 核准紀錄可信度與延後驗證 | 紀錄分支為 `workflow-records`。`git ls-files --error-unmatch` 與 `git diff --quiet HEAD` 均 exit 0，`git log` 僅有 `98d0c66` 一筆。七項延後驗證案例均有實際通過紀錄，見 `partial-run-p3-r1.md:37-43,112-125` |

## 五、實測驗證結果

所有 Python 檢查均停用 bytecode 寫入，測試未設定 `AC_RUN_DIR`。

| 命令／檢查 | Python 3.9.6 | Python 3.15.2 |
|---|---|---|
| `python3 -m unittest discover -s tests -p test_engine_tree.py` | 7/7，exit 0 | 7/7，exit 0 |
| `python3 scripts/verify_arch.py --all` | PASS，exit 0 | PASS，exit 0 |
| 深度 1100、末端仍開放的收斂檢查 | exit 1 | exit 1 |
| 深度 1100、全樹耗盡的收斂檢查 | exit 1 | 未重跑 |
| `hasattr(TreeManager, "add_children")` | False | False |
| 預設子快照識別資訊核對 | 不一致 | 不一致 |

其他檢查：

- `git diff --check` 指定版本區間，exit 0。
- `git diff --quiet HEAD`，exit 0。
- `ac_trace.py --verify-chain ../mcts-dual-system-records/mcts-engine-p2/acceptance-approval-v1.md`，exit 0。
- 記憶體內 UCB1 變異測試，確認選擇結果由 B 變為 A，七項測試仍通過。

## 六、未驗證項目與原因

- **全套 unittest 與全部 `test_engine_*.py`**：`tests/test_engine_config.py:223,253,271` 會建立暫存目錄及寫入設定檔，受嚴格唯讀限制未執行。交接紀錄第 30 行的雙版本 12/12 結果未獨立重跑。
- **重新產生 `ac_trace.py --red` 與 `--run --cases` 報告**：會寫入執行目錄、JUnit 與資料來源檔案，因此僅核對既有報告及原始產物。
- **4.5、4.6、4.7 實際整合驗證**：尚未進入整合階段，且涉及 Git 寫入。`handoff-p3.md:33-35` 亦列為待執行。
- **遠端即時狀態**：未執行 `git fetch`，分支核對依本機現有遠端追蹤參照。

## 七、試跑觀察

1. `partial-run-p3-r1.md:9-10` 顯示七案全部屬核准例外，必驗案例為零。此次已另查逐案結果與 JUnit，確認實際執行七案且零跳過。
2. 紅燈六案在建構子即停止，配合 S1 的變異測試結果，建議後續審查持續核對核心演算法的辨錯能力。
3. 系統 Git 啟動時出現 `xcrun` 快取寫入遭唯讀沙箱拒絕的警告。後續改用 Command Line Tools 的 Git 執行唯讀核對，相關檢查均取得有效結果。

本輪未修改任何檔案，未執行 Git 寫入操作。B1、B2 修正後須以新的受審版本重新送審。

審查結論：需修正