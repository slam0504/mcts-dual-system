# mcts-engine-p2-p2 第 2 輪獨立審查紀錄

基準 SHA：80f0a2be748e74d35a53c617a12bc83acebc3b4f
受審 SHA：30d2a0d2117a860af272308dfd0bd89912cdd6dd

## 一、審查摘要

**通過。前輪 B1 已解除，本輪無阻塞問題，另有 3 項建議。**

依 `git-branch-workflow` 草案第 4.4 節及 `bdd-acceptance` 第 9 節，完成基準版本至受審版本的完整審查。

雙版本 Python 階段測試、架構檢查及核准紀錄逐版核對均通過。將新版測試套用至前輪實作，成功重現 B1，確認新增斷言具有回歸保護能力。

全域 ID 對照仍有 60 項後續階段缺檔，均屬已核准的分階段延後驗證範圍，詳見第五節。

## 二、問題清單

### [建議] S1　修正 commit 的 subject 未標明審查輪次

草案 `git-branch-workflow-draft.md:158` 要求小修正的 subject 標明對應審查輪次。

實測 `git log -1 --format='%s%n%b'`，exit 0，取得 subject：

```text
fix(mcts-engine-p2-p2): 省略必要參數時統一拋出 ContractViolation 並補強併發屏障測試
```

commit body 已記載「解除 R1 B1 阻塞」，可以追溯修正原因，且 `Refs`、`Phase` 正確。

此項屬紀錄格式偏差，不符合第二層重大三條件。建議後續修正 commit 在 subject 標明輪次，現有 commit 無須改寫歷史。

### [建議] S2　交接紀錄對內部函式預設參數的描述不精確

- `handoff-p2.md:22` 記載 `_assemble_snapshot` 與四個公開方法將缺少的必要參數預設為 `None`。
- `src/mcts_engine/context.py:40-41` 實際宣告為 `goal: Optional[str]`，內部函式仍要求傳入參數。
- `src/mcts_engine/context.py:76-78、102-104、122-127、150-153` 的公開方法已有相應預設值。

公開介面行為符合規格。建議交接紀錄改寫為「公開方法提供預設值，內部 `_assemble_snapshot` 接受 `Optional[str]` 並執行契約驗證」。

### [建議] S3　原始紅燈證據仍未直接到達非法目標斷言

前輪 S1 的事實仍成立。

- `.scratch/ac-runs/eb9a6ddc/junit.xml:42-46` 顯示第三項紅燈測試在建立合法根節點時中止。
- `tests/test_engine_context.py:273-282` 仍先建立合法根節點，再執行非法目標斷言。
- 本輪記憶體回放 `99cc7bb`，三項測試均重現 `NotImplementedError`，雙版本探測命令均 exit 0。

本輪另以新版測試對前輪實作進行回歸查證，已直接證明省略目標的斷言能抓到原缺陷，因此此項證據限制不影響 B1 解除判定。

建議後續新增錯誤情境時，將必要的合法前置資料建立移到實際使用之前，讓紅燈更直接呈現目標行為尚未實作的原因。

## 三、前輪問題複核

### B1　省略必要目標參數時的例外類型

**已解除。**

規格依據為 `docs/acceptance/mcts-engine-p2.md:57` 與 `docs/plans/mcts-engine-p2.md:258`。

實作已讓公開方法在省略參數時進入契約驗證。

- `src/mcts_engine/context.py:10-13、51` 拒絕缺少、空白及非字串目標。
- `src/mcts_engine/context.py:76-96、102-120` 處理快照與根節點建構。
- `src/mcts_engine/context.py:122-148、150-180` 處理子節點及路徑建構。
- `tests/test_engine_context.py:314-327` 新增七項實際省略參數的回歸斷言。

使用 `git show` 取得各版本原始碼，在記憶體中載入並直接呼叫。Python 3.9.6 與 3.15.2 的結果一致，兩次探測命令均 exit 0。

| 呼叫 | R1 `2035a1f` | R2 `30d2a0d` |
|---|---|---|
| `build_snapshot()` | `TypeError` | `ContractViolation` |
| `build_root()` | `TypeError` | `ContractViolation` |
| `build_from_path()` | `TypeError` | `ContractViolation` |
| `build_from_path(actions=[])` | `TypeError` | `ContractViolation` |
| `build_child()` | `TypeError` | `ContractViolation` |
| `build_child(valid_root)` | `TypeError` | `ContractViolation` |
| `build_child(valid_root, "step")` | `TypeError` | `ContractViolation` |

另將 R2 測試套用至不同版本實作，確認測試確實能區分修正前後的行為。

| 實作版本 | 測試版本 | 雙版本實測結果 |
|---|---|---|
| `99cc7bb` | 原始紅燈測試 | 3 項 `NotImplementedError` |
| `2035a1f` | R2 測試 | 2 項通過，S02_3 因 `TypeError` 失敗 |
| `30d2a0d` | R2 測試 | 3/3 通過 |

原有測試斷言沒有刪減。`git diff --numstat 99cc7bb 30d2a0d -- tests` 實測輸出：

```text
55  0  tests/test_engine_context.py
```

### 前輪兩項建議

| 項目 | 複核結果 | 證據 |
|---|---|---|
| S1 紅燈未直接到達非法目標斷言 | 原始證據限制仍在，已補足 B1 回歸查證 | 本輪 S3、雙版本記憶體回放 exit 0 |
| S2 完整測試探索證據不足 | 已補充，部分獨立查證 | `handoff-p2.md:6、29-33`、`.scratch/ac-runs/b7c70374/junit.xml:3` |

完整 JUnit 紀錄顯示 151 項測試、零失敗、零錯誤、零跳過。Python 3.15.2 完整套件仍受唯讀限制，未獨立重跑。

## 四、變更範圍與完成條件

| 審查項目 | 判定 | 證據 |
|---|---|---|
| 基準與受審版本 | 通過 | `git rev-parse HEAD origin/feat/mcts-engine-p2-p2 origin/feat/mcts-engine-p2 'mcts-engine-p2-base-v2^{}'`，前兩項對應受審版本，後兩項對應基準版本 |
| 修改範圍 | 通過 | `git diff --name-status 80f0a2be 30d2a0d` 僅新增兩個允許檔案，符合 `docs/plans/mcts-engine-p2.md:264-265` |
| Commit 識別 | 通過，另見 S1 | `git log --format='%h %B' 80f0a2be..30d2a0d` 三筆均有正確 `Refs`、`Phase` |
| 五區段固定順序與空集合佔位文字 | 通過 | `src/mcts_engine/models.py:35-53`、`tests/test_engine_context.py:50-91` |
| 不可變快照與防禦性複製 | 通過 | `src/mcts_engine/context.py:22-37、54-70`、`src/mcts_engine/models.py:23-33`、`tests/test_engine_context.py:153-176、260-263` |
| 連續呼叫隔離 | 通過 | `tests/test_engine_context.py:149-186` |
| 多執行緒輸出一致 | 通過 | `tests/test_engine_context.py:188-258`，包含 32 次組裝及 8 個執行緒同步起跑測試 |
| 根節點、子節點與路徑建構 | 通過 | `src/mcts_engine/context.py:102-180`、`tests/test_engine_context.py:93-140` |
| 排除 Noul 固定命題 | 通過 | `tests/test_engine_context.py:24-25、71-72、90-91、124-125` |
| 缺少或空白目標拒絕契約 | 通過 | `tests/test_engine_context.py:275-282、314-327` 及第三節雙版本實測 |
| 無未實作空殼 | 通過 | `src/mcts_engine/context.py:40-180` 四個公開方法及共用組裝函式均有實作 |
| 交接紀錄 | 符合主要要求，另見 S2 | `handoff-p2.md:12-18、29-36、45-46` |

## 五、BDD 第 9 節完整審查

以下紀錄檔路徑均相對於 `../mcts-dual-system-records/mcts-engine-p2/`。

### 5.1 既有七項（v4 6.2）

| 項次 | 判定 | 審查證據 |
|---|---|---|
| 1. 案例對應實際使用情境 | 通過 | `docs/acceptance/mcts-engine-p2.md:44-57` 與 `docs/plans/mcts-engine-p2.md:254-263` 對應完整組裝、並行隔離及目標拒絕。 |
| 2. 關鍵斷言確實驗證預期結果 | 通過 | `tests/test_engine_context.py:66-91、172-186、219-263、275-327`。新版測試套用前輪實作時，S02_3 確實失敗。 |
| 3. 紅燈原因為目標行為尚未實作 | 通過，證據限制見 S3 | `red-p2.md:12-16、28-30` 及 `99cc7bb` 雙版本回放，三項均因功能空殼拋出 `NotImplementedError`。 |
| 4. 規格與核准版本一致 | 通過 | `acceptance-approval-v1.md:3-9`、`red-p2.md:14-16`、`partial-run-p2-r2.md:15-18` 雜湊一致。`git diff --exit-code dc69c36 30d2a0d -- docs/acceptance`，exit 0。 |
| 5. 資料來源宣告與程式碼相符 | 通過 | `tests/test_engine_context.py:28-35、41-46、142-147、265-270` 與 `.scratch/ac-runs/eb9a6ddc/data-sources.jsonl:1-3`、`.scratch/ac-runs/b7c70374/data-sources.jsonl:5-7` 均為固定測試資料 `fake`。 |
| 6. 測試清單完整 | 本階段通過 | `docs/acceptance/mcts-engine-p2.tests.md:10-12` 對應 `tests/test_engine_context.py:41、142、265`，三項名稱及類別均相符。全域結果見下方。 |
| 7. 紅燈後修改未削弱斷言 | 通過 | `git diff --numstat 99cc7bb 30d2a0d -- tests` 為新增 55 行、刪除 0 行。新增內容為並行同步與省略參數驗證，原有斷言保留。 |

### 5.2 新增六項（v5 6.8）

| 項次 | 判定 | 審查證據 |
|---|---|---|
| 1. 全部核准版本逐版核對 | 通過 | 紀錄目錄目前只有 `acceptance-approval-v1.md`。實際執行 `ac_trace.py --verify-chain .../acceptance-approval-v*.md`，exit 0，輸出 v1 通過。 |
| 2. 非情境區段沒有帶入改變判定的規則 | 通過 | `docs/acceptance/mcts-engine-p2.md:1-25` 為檢查清單及例外、索取清單。核准版本至受審版本的 `docs/acceptance` 差異為空，exit 0。 |
| 3. 4.6／4.7 完整驗證指令 | 規劃符合，實際執行待驗證 | `docs/plans/mcts-engine-p2.md:478-486` 要求完整 `--run`、累積紅燈及逐版核對，未見改寫結束碼的包裝。`handoff-p2.md:34-36` 明列整合驗證待執行。 |
| 4. 跨階段測試修改未削弱斷言 | 通過 | `git log -3 80f0a2be --format='%h %(trailers:key=Reviewed-SHA)'` 取得 P1 的 `2eedd89`。`git diff --name-status 2eedd89 30d2a0d -- tests` 僅新增 `test_engine_context.py`。 |
| 5. 修改後仍標為既有的案例 | 不適用 | `acceptance-approval-v1.md:8-9` 為初版新增 68 項、修改 0 項。`docs/acceptance/mcts-engine-p2.md:55-57` 三項均標為新增。 |
| 6. 核准紀錄來源與延後驗證 | 通過 | 紀錄分支為 `workflow-records`，v1 的 `git ls-files --error-unmatch`、`git diff --quiet HEAD` 均成功，`git log` 僅有 `98d0c66`。三項延後驗證案例均有實際通過證據，見 `partial-run-p2-r2.md:34-36、112-117` 及 JUnit 第 74–76 行。 |

### 5.3 全域 ID 對照結果

`ac_trace.py --coverage-only` 實測 **exit 1**，輸出「不通過」。

逐行檢查結果共 60 項，全部是 `MCTS_S03` 至 `MCTS_S12` 找不到尚未交付的測試原始檔，未發現 M1、M2 對照錯誤。

判定依據：

- `acceptance-approval-v1.md:8、15-17` 已核准分階段延後驗證。
- `docs/plans/mcts-engine-p2.md:478-483` 明定後續階段分批實作，最終以 v2 撤銷例外。
- `bdd-acceptance/SKILL.md:242` 將 `--coverage-only` 定義為原始碼 ID 對照，並明列非驗收。
- `docs/plans/mcts-engine-p2.md:462` 規定本階段送審條件為部分驗收及架構檢查。

因此，此結果記為全專案尚未完成的對照項目，不列為 M2 階段驗收失敗。後續仍須依規劃完成全域對照及零例外驗收。

## 六、驗證結果

本輪執行 Python 檢查時設定 `PYTHONDONTWRITEBYTECODE=1`、`PYTHONPATH=src`，並取消 `AC_RUN_DIR`，避免寫入測試產物。

| 實際執行項目 | 實測結果 |
|---|---|
| `git diff --check 80f0a2be 30d2a0d` | exit 0 |
| `git diff --quiet HEAD` | exit 0 |
| `git status --porcelain` | exit 0，無輸出 |
| `git merge-base --is-ancestor dc69c36 HEAD` | exit 0 |
| `git diff --exit-code dc69c36 30d2a0d -- docs/acceptance` | exit 0 |
| Python 3.9.6 `-m unittest discover -s tests -p 'test_engine_context.py' -v` | 3/3 OK，exit 0 |
| Python 3.15.2 同上 | 3/3 OK，exit 0 |
| Python 3.9.6 `scripts/verify_arch.py --all` | PASS，exit 0 |
| Python 3.15.2 同上 | PASS，exit 0 |
| 雙版本原始紅燈記憶體回放 | 各重現 3 項預期錯誤，探測命令 exit 0 |
| 雙版本 R2 測試套用 R1 實作 | 各重現 S02_3 `TypeError`，探測命令 exit 0 |
| 雙版本七種省略參數直接探測 | R2 全部拋出 `ContractViolation`，探測命令 exit 0 |
| 核准紀錄追蹤、HEAD 差異及歷史核對 | exit 0，唯一 commit 為 `98d0c66` |
| `ac_trace.py --verify-chain` 全部現存版本 | 通過，exit 0 |
| `ac_trace.py --coverage-only` | exit 1，60 項後續階段缺檔，詳第五節 |

### 既有驗收產物查核

| 證據 | 查核結果 |
|---|---|
| `red-p2.md:9-16、28-30` | 原始測試命令 exit 1，三項均有真實紅燈 |
| `partial-run-p2-r2.md:9-19` | 綁定本輪受審版本，Python 3.9.6，測試命令 exit 0 |
| `partial-run-p2-r2.md:34-36、112-117` | M2 三項均實際執行通過 |
| `.scratch/ac-runs/b7c70374/junit.xml:3` | 151 項，failures 0、errors 0、skipped 0 |
| `.scratch/ac-runs/b7c70374/junit.xml:74-76` | M2 三項均有獨立 testcase 紀錄 |
| `handoff-p2.md:29-33` | 記載雙版本測試、架構檢查與部分驗收外層 exit 3 |

## 七、未驗證項目與原因

1. **完整測試套件與雙版本 8/8 重跑**

   未執行完整 `python3 -m unittest discover -s tests -v` 及 `-p 'test_engine_*.py'`。`tests/test_engine_config.py:223、253、271` 會建立暫存目錄並寫入設定檔，違反本次嚴格唯讀限制。

   已查核 Python 3.9.6 的 151 項 JUnit 結果。Python 3.15.2 完整套件結果依交接紀錄，未獨立重現。

2. **正式紅燈與部分驗收重跑**

   未重新執行 `ac_trace.py --red`、`ac_trace.py --run --cases`。依 `bdd-acceptance/SKILL.md:238`，這些模式會建立執行目錄及測試產物。

   已查核既有報告、JUnit、資料來源及歷史版本回放。部分驗收外層 exit 3 取自 `handoff-p2.md:33`。

3. **里程碑機械檢查及獨立審計**

   未執行 `pre-audit.sh` 與 `invoke-auditor.sh`，兩者會產出紀錄檔。本次指定的紀錄目錄中未見 M2 R2 的 `review-pack` 與獨立審計報告，無法獨立確認其結果。

   依 `docs/plans/mcts-engine-p2.md:464-474`，整合者仍須確認三道關卡均對應相同版本並通過，才能進入 squash。

4. **4.6／4.7 完整整合驗收**

   尚未進入整合階段，正式驗收亦會寫入檔案。依 `handoff-p2.md:34-36` 及 `docs/plans/mcts-engine-p2.md:478-486`，留待整合者執行。

5. **即時遠端狀態**

   僅核對本機現有遠端追蹤參照。未執行會更新 Git 參照的 `git fetch`。

## 八、試跑觀察

- `partial-run-p2-r2.md:10` 顯示必驗案例為 0，三項均屬核准例外。另行核對逐案例紀錄與 JUnit 第 74–76 行，確認三項均實際執行。
- `tests/test_engine_context.py:222-258` 新增執行緒同步屏障及個別工作執行緒的輸出檢查，補強原有並行測試。
- 本輪透過記憶體載入歷史實作，確認新增測試能抓到前輪缺陷，且未改動工作目錄或切換版本。
- 全程未修改任何檔案，未執行 Git 寫入操作。最後 `git status --porcelain` 為空，exit 0。

**本輪判定**：前輪 B1 已解除，M2 完成條件與本階段 BDD 驗收符合要求。三項建議均未達第二層重大三條件。本審查通過，其他合併前關卡仍須由整合者依規劃獨立核對。

審查結論：通過