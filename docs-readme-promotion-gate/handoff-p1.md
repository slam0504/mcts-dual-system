# Handoff: docs-readme-promotion-gate-p1

## 基本狀態
- **階段分支**：`feat/docs-readme-promotion-gate-p1`（已推送至 `origin`）
- **Worktree 路徑**：`/Users/eason/playground/mcts-dual-system-readme-p1`
- **基準 SHA（`docs-readme-promotion-gate-base-v1`）**：`610cdb9b37db5bb4a1acf21d1e909ef096f8dfd6`
- **受審 SHA（HEAD）**：`0858c4dd72883c959780d95559029db375b0791a`
- **狀態**：已完成 `README.md` 增補、指定驗收、commit 與遠端推送，工作樹乾淨，待整合者處理。

## 規劃書依據
- **規劃書**：`/Users/eason/playground/mcts-dual-system-records/docs-readme-promotion-gate/plan.md`（`docs-readme-promotion-gate-plan-v1`）

## 變更檔案（僅限允許清單 1 檔）
- `README.md`（第 92 行）：於 `run` 子命令說明補上選填 `--promotion-report <path>` 旗標說明，涵蓋 `calibrate` 產出格式（頂層欄位或 `report` 巢狀格式）、`shadow_mode.mode == "active"` 時強制必填（fail-closed）之 `ShadowGate.assert_active_promotion()` 驗證項目（`sample_count >= 1`、`human_approved == true`、`ece <= ece_max`、`can_promote`／`recommendation` 一致性），以及缺漏、格式錯誤或未達門檻時拋出 `ContractViolation` 並以 exit `1` 中止（`shadow` 與 `l2_only` 模式不受影響）。

## 實測驗證結果（at `0858c4dd72883c959780d95559029db375b0791a`）
- 架構與邊界驗證：`PYTHONDONTWRITEBYTECODE=1 /opt/homebrew/bin/python3 -B scripts/verify_arch.py --all` → exit `0`（`PASS`）
- 路徑規範檢查：`! grep -n '/Users/' README.md` → exit `0`
- 格式與 Trailer 檢查：`git diff --check HEAD~1..HEAD` → exit `0`；`git interpret-trailers --parse` 確認含 `Refs: docs-readme-promotion-gate-plan-v1` 與 `Phase: docs-readme-promotion-gate-p1`
- 遠端與工作樹狀態：`git rev-parse origin/feat/docs-readme-promotion-gate-p1` 為 `0858c4dd72883c959780d95559029db375b0791a`；`git status --porcelain --untracked-files=all` 無輸出
