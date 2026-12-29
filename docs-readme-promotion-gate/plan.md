# Plan: docs-readme-promotion-gate

- **Topic**: `docs-readme-promotion-gate`
- **Base**: `origin/main` (`610cdb9`)
- **目標**：同步 `mcts-dual-system/README.md`，於 `python -m mcts_engine run` 子命令說明補上 `--promotion-report <path>` 旗標與 `active` 模式 fail-closed 強制晉升閘門契約（`ShadowGate.assert_active_promotion()`）。
- **範圍（單一階段 `p1`）**：
  - 允許修改檔案：`README.md`
  - 禁止修改檔案：`src/**`、`tests/**`、`schemas/**`、`docs/**` 及其他檔案。
- **自動化驗收指令**：
  - `PYTHONDONTWRITEBYTECODE=1 /opt/homebrew/bin/python3 -B scripts/verify_arch.py --all`
  - `! grep -n '/Users/' README.md`
