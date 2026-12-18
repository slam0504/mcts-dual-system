# ADR-010：公開邊界與零相依離線驗證策略

## 狀態
已核准（Accepted）

## 背景
本規格包須能在任何開發機或 CI 環境中離線、快速且無外部相依地驗證架構文件、術語一致性、Gherkin BDD 規格、JSON Schema 與公開／私密邊界；同時必須確保本機個人絕對路徑、明文憑證、系統暫存檔與私密軌跡不會進入 Git 追蹤範圍。

## 決策
1. **零第三方相依與離線可重現**：
   - 所有驗證工具（`scripts/verify_arch.py` 與 `scripts/archcheck/*.py`）與測試套件（`tests/*.py`）僅使用 Python 3.9+ 標準函式庫實作，零第三方套件且無須連網。
   - 執行驗證指令一律搭配 `PYTHONDONTWRITEBYTECODE=1`，防止 `__pycache__/` 與 `*.pyc` 污染工作樹。
2. **嚴格公開邊界掃描**：
   - `.gitignore` 至少排除 `.private/`、`__pycache__/`、`*.pyc`、`.DS_Store`、`.scratch/` 與 `.remember/`。
   - 由 [public_boundary.json](../../config/public_boundary.json) 定義 `forbidden_path_globs`、`abs_path_patterns`、`secret_patterns` 與 `jev_ai_allowed_globs`；任何追蹤檔案與未忽略工作樹檔案均不得包含本機使用者絕對路徑（改用 repo 相對路徑或 `@kev-harness/...` 別名）或明文憑證，且不對任何已追蹤檔案提供整檔掃描豁免。
   - `Jev AI` 抽象詞僅限出現於 `README.md`、`docs/**` 與 `config/terms.json`。

## 後果
- 任何環境皆可在不建立虛擬環境或安裝套件的情況下，透過單一標準 Python 指令在數秒內完成全套架構與邊界檢核。
- 實作內建極簡 Draft 2020-12 驗證器（`jsonschema_lite.py`）須隨 Schema 關鍵字需求同步維護，換取絕對零依賴的可攜性。

## 替代方案
- **引入外部 `jsonschema` 與 `behave`／`mermaid-cli` 等套件**：雖可減少自研驗證程式碼，但會導入 Node.js／pip 相依與環境差異問題，不利於離線輕量 CI 與快速開箱驗證，故未採用。
