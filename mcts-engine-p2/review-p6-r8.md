本輪需修正：發現一項備援門檻不一致，雙版本均可重現提前終止。既有測試通過，但未涵蓋此組態。

基準 SHA：7de81f44405f5da553fa7115b2183cf3ed5bdf23
受審 SHA：5077f76e0a6f0941a38a1a99193fcd7397b13b72

依草案第 4.4 節審查完整指定差異，非確認輪 3C。以下路徑相對於目標工作目錄；交接及驗收紀錄位於 `../mcts-dual-system-records/mcts-engine-p2/`。

**1. 問題清單**

**[阻塞] 注入 `HeuristicRules` 時，備援可以忽略引擎設定的達標門檻。**

屬第一層「規格／完成條件未達」，不適用第二層重大三條件降級。

- `src/mcts_engine/parallel.py:740`、`:743`：`from_config()` 同時接受注入規則與設定中的早停門檻。
- `src/mcts_engine/parallel.py:717`、`:721`：注入規則只檢查型別，未檢查其門檻與引擎設定一致。
- `src/mcts_engine/heuristics.py:1057`、`:1096`：批次備援依注入規則的門檻判定終止。
- `src/mcts_engine/parallel.py:1779`：直接將 `goal_reached` 轉為終止節點、跳過 Score。
- `features/early-stopping.feature:21`、`:24`、`:25`：未達引擎門檻應繼續評估及執行 Score。

最小重現：

```python
import json
from pathlib import Path
from mcts_engine.config import load_config
from mcts_engine.heuristics import HeuristicRules
from mcts_engine.models import Candidate, StateSnapshot
from mcts_engine.parallel import ParallelEvaluator

raw = json.loads(Path("fixtures/engine-config/valid-active.json").read_text())
raw["early_stopping"]["goal_reached_threshold"] = 0.99
cfg = load_config(raw, schema_dir=Path("schemas"))

evaluator = ParallelEvaluator.from_config(
    None, cfg, heuristic_rules=HeuristicRules()
)
child = evaluator.evaluate_round(
    StateSnapshot(goal="report"),
    (Candidate("x", "[goal_reached]"),),
    1,
).retained_evaluations[0]

assert child.noul_result.outcome == "continue"
```

以 `PYTHONPATH=src <python> -B -c '<上述內容>'` 執行，Python 3.9.6、3.15.2 **均 exit 1，斷言失敗**：

```text
config goal threshold = 0.99
goal_probability = 0.96
applied goal threshold = 0.90
outcome = goal_reached
score_result = None
```

對抗查證：同一設定與輸入，僅移除 `heuristic_rules=HeuristicRules()`，即回傳 `continue` 並執行 Score。因此問題在兩套門檻未統一，並非設定載入失敗。

修正要求：統一引擎與備援門檻，或明確拒絕門檻不一致的注入規則；補入此公開介面回歸案例。

**2. 驗證結果**

測試均停用 bytecode 寫入，並移除 `AC_RUN_DIR`，避免測試寫入資料來源紀錄。

| 實測項目 | 結果 |
|---|---|
| 兩版執行 `-B -m unittest test_system1_parallel test_system1_fallback test_system1_adapter -v`，`PYTHONPATH=src:tests` | 各 13 項，全部通過，exit 0 |
| 兩版執行 `scripts/verify_arch.py --all --require-clean-git` | 各 `PASS`，exit 0 |
| 上述門檻不一致反例 | 兩版斷言失敗，各 exit 1 |
| Python 3.15 記憶體內標記掃描對照全文 `.lower()` oracle | 5,000／5,000 相符，exit 0 |
| Python 3.15 隨機批次與單筆比較 | 1,200 個子節點的 Noul／適用 Score 相符，exit 0 |
| R7 異質共用後綴公開介面反例 | 8 個節點均回傳 Score 8.5，無例外，exit 0 |
| 額外 20ms 包絡線試跑：一般文字、密集括號、底線及混合文字，各三次 | 12 次皆進入阻塞 Noul，外部量測 8.353–14.238ms，exit 0 |
| `git diff --check <基準> <受審>` | 無輸出，exit 0 |
| 基準及紅燈 commit 的祖先檢查 | 各 exit 0 |
| `git diff --quiet HEAD`、結束時 `git status --porcelain --untracked-files=all` | 各 exit 0；狀態空白 |

範圍核對：`git diff --name-status <基準> <受審>` 只列出四個允許新增檔案，符合 `docs/plans/mcts-engine-p2.md:352`。

測試變更核對：相對紅燈版本，fallback 測試為 `+1232/-0`；parallel 測試為 `+1894/-1`。唯一替換斷言位於 `tests/test_system1_parallel.py:690`，將逾期 Choice 來源改為 fallback，符合 `src/mcts_engine/parallel.py:256` 的逾期結果捨棄規則，未據此判定為弱化測試。

交接證據核對：`partial-run-p6-r8.md:26` 指向的 JUnit 實際包含 **18 項、零 failure／error／skip**，資料來源紀錄包含七筆 S06 `fake` 宣告；解析命令 exit 0。這是既有證據檢讀，不是本輪重跑 18 項。

**3. 未驗證項目與原因**

- 未執行全套 `python3 -m unittest discover -s tests -v`：`tests/helpers.py:37`、`:41`、`:84` 會建立及刪除測試目錄，違反嚴格唯讀限制。交接宣稱的 176 項通過不能視為本輪實測。
- 未執行 `ac_trace.py --red`／`--run`：會建立驗收證據檔；未重新驗證完整核准鏈。
- 未重跑 S05 HTTP 測試、雙版本各 20 次子程序壓力測試及交接所述兩項變異測試。相關主張見 `handoff-p6.md:37`、`:38`、`:42`、`:43`、`:44`。
- 未執行 fetch、push、合併或 4.6 整合驗證；未確認目前遠端狀態。交接亦將合併後驗證列為待執行，見 `handoff-p6.md:55`。

**4. 試跑觀察**

初始系統 Git 入口曾輸出 `/tmp/xcrun_db-*` 快取建立遭拒；後續改用 Command Line Tools 的實際 Git 執行檔完成唯讀檢查，未提升權限。反例與額外檢查均在記憶體內執行；未修改檔案或執行 git 寫入。

審查結論：需修正