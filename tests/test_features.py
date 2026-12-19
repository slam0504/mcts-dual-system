from __future__ import annotations

# Positive and mutation tests for Gherkin feature specs and archcheck.features.

import json
import re
import unittest
from pathlib import Path
from typing import List

import helpers
from archcheck import features

EXPECTED_FEATURE_FILES = (
    "features/dynamic-pruning.feature",
    "features/early-stopping.feature",
    "features/value-scoring-backpropagation.feature",
    "features/system1-degradation-rollback.feature",
    "features/trajectory-private-isolation.feature",
)

EXPECTED_CORE_TAG_FILE_MAP = {
    "@core:pruning-topk": "features/dynamic-pruning.feature",
    "@core:early-stop-constraint-violated": "features/early-stopping.feature",
    "@core:early-stop-goal-reached": "features/early-stopping.feature",
    "@core:early-stop-compliant-continue": "features/early-stopping.feature",
    "@core:score-backprop-golden": "features/value-scoring-backpropagation.feature",
    "@core:system1-auto-degrade": "features/system1-degradation-rollback.feature",
    "@core:manual-rollback-env": "features/system1-degradation-rollback.feature",
    "@core:trajectory-private-isolation": "features/trajectory-private-isolation.feature",
    "@core:trajectory-fail-closed": "features/trajectory-private-isolation.feature",
}


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _write_text(path: Path, content: str) -> None:
    path.write_text(content, encoding="utf-8")


class FeaturesCheckerTests(unittest.TestCase):
    """Verify real repo feature files pass and single-point mutations fail as expected."""

    def setUp(self) -> None:
        self.scratch_dirs: List[Path] = []

    def tearDown(self) -> None:
        for directory in reversed(self.scratch_dirs):
            helpers.cleanup_scratch_dir(directory)

    def _copy_repo(self) -> Path:
        root = helpers.copy_repo_to_scratch()
        self.scratch_dirs.append(root)
        return root

    def _assert_has_finding(
        self,
        findings: List[features.Finding],
        code: str,
        path: str,
    ) -> None:
        self.assertTrue(
            any(f.code == code and f.path == path for f in findings),
            msg=f"expected Finding(code={code!r}, path={path!r}), got {findings}",
        )

    def test_real_repo_features_pass_with_legal_public_prohibition(self) -> None:
        traj_text = _read_text(
            helpers.REPO_ROOT / "features" / "trajectory-private-isolation.feature"
        )
        self.assertIn("不得寫入公開目錄", traj_text)
        self.assertIn("禁止寫入 public_sample", traj_text)
        findings = features.check(helpers.REPO_ROOT)
        self.assertEqual(findings, [])

    def test_expected_feature_files_and_core_tags_independent_coverage(self) -> None:
        self.assertEqual(len(EXPECTED_FEATURE_FILES), 5)
        self.assertEqual(set(EXPECTED_FEATURE_FILES), set(features.REQUIRED_FEATURE_FILES))
        self.assertEqual(len(EXPECTED_CORE_TAG_FILE_MAP), 9)
        self.assertEqual(
            set(EXPECTED_CORE_TAG_FILE_MAP.keys()),
            set(features.CORE_TAG_FILE_MAP.keys()),
        )
        self.assertEqual(EXPECTED_CORE_TAG_FILE_MAP, features.CORE_TAG_FILE_MAP)

    def test_mutation_delete_each_required_feature_file(self) -> None:
        for rel_path in EXPECTED_FEATURE_FILES:
            with self.subTest(feature_file=rel_path):
                root = self._copy_repo()
                (root / rel_path).unlink()
                findings = features.check(root)
                self._assert_has_finding(findings, "FEAT-MISSING", rel_path)

    def test_mutation_delete_each_core_tag(self) -> None:
        for tag, rel_path in EXPECTED_CORE_TAG_FILE_MAP.items():
            with self.subTest(tag=tag):
                root = self._copy_repo()
                fpath = root / rel_path
                text = _read_text(fpath)
                self.assertIn(tag, text)
                _write_text(fpath, text.replace(tag, "@other:removed"))
                findings = features.check(root)
                self._assert_has_finding(findings, "FEAT-TAG", rel_path)

    def test_mutation_move_core_tag_to_wrong_file(self) -> None:
        target_other = "features/dynamic-pruning.feature"
        for tag, expected_path in EXPECTED_CORE_TAG_FILE_MAP.items():
            wrong_path = (
                "features/early-stopping.feature"
                if expected_path == target_other
                else target_other
            )
            with self.subTest(tag=tag, wrong_path=wrong_path):
                root = self._copy_repo()
                exp_file = root / expected_path
                wrong_file = root / wrong_path
                _write_text(exp_file, _read_text(exp_file).replace(tag, "@other:moved"))
                wrong_text = _read_text(wrong_file) + f"\n  {tag}\n  Scenario: Misplaced\n    Given A\n    Then B\n"
                _write_text(wrong_file, wrong_text)
                findings = features.check(root)
                self._assert_has_finding(findings, "FEAT-TAG", wrong_path)
                self._assert_has_finding(findings, "FEAT-TAG", expected_path)

    def test_mutation_duplicate_core_tag(self) -> None:
        root = self._copy_repo()
        fpath = root / "features" / "dynamic-pruning.feature"
        extra = (
            "\n  @core:pruning-topk\n"
            "  Scenario: Duplicate core tag\n"
            "    Given 使用 Choice 執行動態剪枝 (Dynamic Pruning)\n"
            "    Then 保留 Top-K 並執行動態剪枝 (Dynamic Pruning)\n"
        )
        _write_text(fpath, _read_text(fpath) + extra)
        findings = features.check(root)
        self._assert_has_finding(findings, "FEAT-TAG", "features/dynamic-pruning.feature")

    def test_positive_pruning_topk_without_redundant_dynamic_pruning_in_when(self) -> None:
        root = self._copy_repo()
        fpath = root / "features" / "dynamic-pruning.feature"
        old = "When 快思考評估器 (Fast Evaluator) 使用 kev-0.8b 執行 Choice 原語進行動態剪枝 (Dynamic Pruning)"
        new = "When 快思考評估器使用 kev-0.8b 執行 Choice"
        text = _read_text(fpath)
        self.assertIn(old, text)
        _write_text(fpath, text.replace(old, new, 1))
        findings = features.check(root)
        self.assertEqual(findings, [])

    def test_mutation_pruning_topk_negated_outcome(self) -> None:
        root = self._copy_repo()
        fpath = root / "features" / "dynamic-pruning.feature"
        text = _read_text(fpath).replace(
            "Then 系統依機率排序保留 Top-K 個候選行動並執行動態剪枝 (Dynamic Pruning)",
            "Then 系統不保留 Top-K 個候選行動且不執行動態剪枝 (Dynamic Pruning)",
        )
        _write_text(fpath, text)
        findings = features.check(root)
        self._assert_has_finding(findings, "FEAT-SEMANTIC", "features/dynamic-pruning.feature")

    def test_mutation_early_stop_constraint_violated_inverted(self) -> None:
        mutations = [
            (
                "execute_score",
                "Then 系統立即標記該狀態節點為終止並跳過 Value Scoring (價值打分 / Score)",
                "Then 系統對該狀態節點執行 Value Scoring (價值打分 / Score)",
            ),
            (
                "double_neg_skip",
                "Then 系統立即標記該狀態節點為終止並跳過 Value Scoring (價值打分 / Score)",
                "Then 系統不跳過 Value Scoring (價值打分 / Score)",
            ),
            (
                "same_step_backprop",
                "Then 系統立即標記該狀態節點為終止並跳過 Value Scoring (價值打分 / Score)\n    And 對該節點以 0 分執行反向傳播 (Backpropagation)",
                "Then 系統跳過 Value Scoring (價值打分 / Score) 並執行反向傳播 (Backpropagation)",
            ),
            (
                "skip_log_and_exec_score",
                "Then 系統立即標記該狀態節點為終止並跳過 Value Scoring (價值打分 / Score)",
                "Then 跳過紀錄並執行 Score",
            ),
        ]
        for label, old, new in mutations:
            with self.subTest(case=label):
                root = self._copy_repo()
                fpath = root / "features" / "early-stopping.feature"
                text = _read_text(fpath)
                self.assertIn(old, text)
                _write_text(fpath, text.replace(old, new, 1))
                findings = features.check(root)
                self._assert_has_finding(findings, "FEAT-SEMANTIC", "features/early-stopping.feature")

    def test_mutation_early_stop_goal_reached_inverted(self) -> None:
        mutations = [
            (
                "continue_score",
                "Then 系統判定早停達標並跳過 Value Scoring (價值打分 / Score)",
                "Then 系統判定早停達標並繼續執行 Value Scoring (價值打分 / Score)",
            ),
            (
                "skip_log_and_exec_score",
                "Then 系統判定早停達標並跳過 Value Scoring (價值打分 / Score)",
                "Then 跳過紀錄並執行 Score",
            ),
        ]
        for label, old, new in mutations:
            with self.subTest(case=label):
                root = self._copy_repo()
                fpath = root / "features" / "early-stopping.feature"
                text = _read_text(fpath)
                self.assertIn(old, text)
                _write_text(fpath, text.replace(old, new, 1))
                findings = features.check(root)
                self._assert_has_finding(findings, "FEAT-SEMANTIC", "features/early-stopping.feature")

    def test_mutation_compliant_continue_inverted(self) -> None:
        mutations = [
            (
                "skip_score",
                "And 對該存活狀態節點執行價值打分 (Value Scoring / Score)",
                "And 對該存活狀態節點跳過 Score",
            ),
            (
                "remove_continue",
                "Then 早停檢查結果為 continue 且不觸發早停",
                "Then 早停檢查完成等待後續處理",
            ),
            (
                "mark_terminated",
                "Then 早停檢查結果為 continue 且不觸發早停",
                "Then 早停檢查結果為 continue 且標記為終止節點",
            ),
            (
                "passive_score_field_only",
                "And 對該存活狀態節點執行價值打分 (Value Scoring / Score)",
                "And 系統僅記錄 Score 欄位名稱",
            ),
            (
                "merged_score_and_backprop",
                "And 對該存活狀態節點執行價值打分 (Value Scoring / Score)\n    And 對該存活狀態節點執行反向傳播 (Backpropagation)",
                "And 執行 Score 與 Backpropagation",
            ),
        ]
        for label, old, new in mutations:
            with self.subTest(case=label):
                root = self._copy_repo()
                fpath = root / "features" / "early-stopping.feature"
                text = _read_text(fpath)
                self.assertIn(old, text)
                _write_text(fpath, text.replace(old, new, 1))
                findings = features.check(root)
                self._assert_has_finding(findings, "FEAT-SEMANTIC", "features/early-stopping.feature")

    def test_mutation_noul_precondition_swapped_and_negated(self) -> None:
        mutations = [
            (
                "constraint_violated_given_viability_pass",
                "When Noul 回傳合規可行性機率 viability_probability 為 0.04 低於門檻 0.10 且目標達成機率 goal_probability 為 0.98 並判定為 constraint_violated",
                "When Noul 回傳合規可行性 0.94 通過，達標機率 0.01 低於門檻",
            ),
            (
                "constraint_violated_contradictory_viability",
                "When Noul 回傳合規可行性機率 viability_probability 為 0.04 低於門檻 0.10 且目標達成機率 goal_probability 為 0.98 並判定為 constraint_violated",
                "When Noul 回傳合規可行性 0.94 未通過門檻",
            ),
            (
                "goal_reached_given_viability_fail_priority",
                "When Noul 回傳合規可行性機率 viability_probability 為 0.96 通過門檻且達標機率 goal_probability 為 0.97 高於門檻 0.95 並判定為 goal_reached",
                "When Noul 回傳合規可行性 0.04 低於門檻，達標機率 0.98 高於門檻",
            ),
            (
                "goal_reached_given_viability_fail_with_label",
                "When Noul 回傳合規可行性機率 viability_probability 為 0.96 通過門檻且達標機率 goal_probability 為 0.97 高於門檻 0.95 並判定為 goal_reached",
                "When Noul 回傳合規可行性 0.04 未通過門檻，達標機率 0.98 高於門檻並判定為 goal_reached",
            ),
            (
                "goal_reached_given_goal_low",
                "When Noul 回傳合規可行性機率 viability_probability 為 0.96 通過門檻且達標機率 goal_probability 為 0.97 高於門檻 0.95 並判定為 goal_reached",
                "When Noul 回傳合規可行性 0.96 通過門檻，達標機率 0.20 低於門檻",
            ),
            (
                "compliant_continue_given_viability_not_passed",
                "When Noul 回傳合規可行性機率 viability_probability 為 0.94 通過門檻但達標機率 goal_probability 為 0.01 低於門檻 0.95",
                "When Noul 回傳合規可行性 0.04 未通過門檻，達標機率 0.01 低於門檻",
            ),
            (
                "compliant_continue_given_goal_high",
                "When Noul 回傳合規可行性機率 viability_probability 為 0.94 通過門檻但達標機率 goal_probability 為 0.01 低於門檻 0.95",
                "When Noul 回傳合規可行性 0.94 通過門檻，達標機率 0.98 高於門檻",
            ),
        ]
        for label, old, new in mutations:
            with self.subTest(case=label):
                root = self._copy_repo()
                fpath = root / "features" / "early-stopping.feature"
                text = _read_text(fpath)
                self.assertIn(old, text)
                _write_text(fpath, text.replace(old, new, 1))
                findings = features.check(root)
                self._assert_has_finding(findings, "FEAT-SEMANTIC", "features/early-stopping.feature")

    def test_cjk_ascii_boundary_for_score_skip(self) -> None:
        # 跳過Score (no space) must fail compliant-continue, and pass constraint-violated.
        root_fail = self._copy_repo()
        fpath_fail = root_fail / "features" / "early-stopping.feature"
        _write_text(
            fpath_fail,
            _read_text(fpath_fail).replace(
                "And 對該存活狀態節點執行價值打分 (Value Scoring / Score)",
                "And 對該存活狀態節點跳過Score",
            ),
        )
        findings_fail = features.check(root_fail)
        self._assert_has_finding(findings_fail, "FEAT-SEMANTIC", "features/early-stopping.feature")

        root_pass = self._copy_repo()
        fpath_pass = root_pass / "features" / "early-stopping.feature"
        _write_text(
            fpath_pass,
            _read_text(fpath_pass).replace(
                "Then 系統立即標記該狀態節點為終止並跳過 Value Scoring (價值打分 / Score)",
                "Then 系統立即標記該狀態節點為終止並跳過Score",
            ),
        )
        findings_pass = features.check(root_pass)
        self.assertEqual(findings_pass, [])

    def test_mutation_score_backprop_golden_inverted(self) -> None:
        root = self._copy_repo()
        fpath = root / "features" / "value-scoring-backpropagation.feature"
        _write_text(
            fpath,
            _read_text(fpath).replace(
                "沿搜尋樹 (Search Tree) 父鏈向上執行反向傳播 (Backpropagation)",
                "沿搜尋樹 (Search Tree) 跳過反向傳播 (Backpropagation)",
            ),
        )
        findings = features.check(root)
        self._assert_has_finding(
            findings, "FEAT-SEMANTIC", "features/value-scoring-backpropagation.feature"
        )

    def test_mutation_system1_auto_degrade(self) -> None:
        mutations = [
            (
                "remove_abnormal_trigger",
                "When Fast Evaluator (快思考評估器 / System 1) 發生逾時或服務不可用異常",
                "When Fast Evaluator (快思考評估器 / System 1) 正常完成評估",
            ),
            (
                "mix_env_var",
                "When Fast Evaluator (快思考評估器 / System 1) 發生逾時或服務不可用異常",
                "When 維運設定 KEVH_L1_ENABLED=0 且 Fast Evaluator (System 1) 發生逾時異常",
            ),
            (
                "invert_degrade",
                "Then 系統自動切換至 Heuristic Rules 或本地端輕量模型維持安全搜尋",
                "Then 系統不切換至 Heuristic Rules 且維持原狀",
            ),
            (
                "negated_abnormal_trigger",
                "When Fast Evaluator (快思考評估器 / System 1) 發生逾時或服務不可用異常",
                "When System 1 未發生逾時且無異常",
            ),
            (
                "additive_negated_degrade",
                "Then 系統自動切換至 Heuristic Rules 或本地端輕量模型維持安全搜尋",
                "Then 系統自動切換至 Heuristic Rules 或本地端輕量模型維持安全搜尋\n    And 系統不切換至 Heuristic Rules",
            ),
        ]
        for label, old, new in mutations:
            with self.subTest(case=label):
                root = self._copy_repo()
                fpath = root / "features" / "system1-degradation-rollback.feature"
                text = _read_text(fpath)
                self.assertIn(old, text)
                _write_text(fpath, text.replace(old, new, 1))
                findings = features.check(root)
                self._assert_has_finding(
                    findings, "FEAT-SEMANTIC", "features/system1-degradation-rollback.feature"
                )

    def test_mutation_manual_rollback_env(self) -> None:
        mutations = [
            (
                "mix_timeout",
                "When 維運人員設定 KEVH_L1_ENABLED=0 執行手動緊急回滾",
                "When 維運人員設定 KEVH_L1_ENABLED=0 且發生逾時異常",
            ),
            (
                "remove_stop_result",
                "Then 系統於 5 秒內且在下一輪迭代前停用 Fast Evaluator (快思考評估器 / System 1)",
                "Then 系統於 5 秒內記錄手動設定事件",
            ),
            (
                "double_neg_not_disable",
                "Then 系統於 5 秒內且在下一輪迭代前停用 Fast Evaluator (快思考評估器 / System 1)",
                "Then 系統於 5 秒內不停用 Fast Evaluator (快思考評估器 / System 1)",
            ),
            (
                "double_neg_not_stop_calling",
                "Then 系統於 5 秒內且在下一輪迭代前停用 Fast Evaluator (快思考評估器 / System 1)",
                "Then 系統於 5 秒內不停止呼叫 System 1",
            ),
            (
                "additive_not_disable_system1",
                "Then 系統於 5 秒內且在下一輪迭代前停用 Fast Evaluator (快思考評估器 / System 1)",
                "Then 系統於 5 秒內且在下一輪迭代前停用 Fast Evaluator (快思考評估器 / System 1)\n    And 不停用 System 1",
            ),
            (
                "additive_continue_calling_fast_eval",
                "Then 系統於 5 秒內且在下一輪迭代前停用 Fast Evaluator (快思考評估器 / System 1)",
                "Then 系統於 5 秒內且在下一輪迭代前停用 Fast Evaluator (快思考評估器 / System 1)\n    And 繼續呼叫 Fast Evaluator",
            ),
            (
                "additive_negate_l2_only",
                "And 決策引擎切換為 l2_only 模式並由 Heuristic Rules 接手執行且使 system1_calls_after_rollback 為 0",
                "And 決策引擎切換為 l2_only 模式並由 Heuristic Rules 接手執行且使 system1_calls_after_rollback 為 0\n    And 不切換為 l2_only",
            ),
            (
                "single_step_stop_and_l2",
                "Then 系統於 5 秒內且在下一輪迭代前停用 Fast Evaluator (快思考評估器 / System 1)\n    And 決策引擎切換為 l2_only 模式並由 Heuristic Rules 接手執行且使 system1_calls_after_rollback 為 0",
                "Then 系統停用 Fast Evaluator 並切換為 l2_only",
            ),
        ]
        for label, old, new in mutations:
            with self.subTest(case=label):
                root = self._copy_repo()
                fpath = root / "features" / "system1-degradation-rollback.feature"
                text = _read_text(fpath)
                self.assertIn(old, text)
                _write_text(fpath, text.replace(old, new, 1))
                findings = features.check(root)
                self._assert_has_finding(
                    findings, "FEAT-SEMANTIC", "features/system1-degradation-rollback.feature"
                )

    def test_mutation_trajectory_private_isolation(self) -> None:
        mutations = [
            (
                "not_write_private",
                "Then 軌跡記錄器將真實軌跡結構化寫入 .private/ 目錄供 Expert Iteration 與 DPO 使用",
                "Then 軌跡記錄器不寫入 .private/ 目錄",
            ),
            (
                "rewrite_public_dir",
                "And 真實軌跡不得寫入公開目錄且禁止寫入 public_sample",
                "And 真實軌跡改寫入公開目錄",
            ),
            (
                "positive_write_public_dir",
                "And 真實軌跡不得寫入公開目錄且禁止寫入 public_sample",
                "And 真實軌跡寫入公開目錄",
            ),
        ]
        for label, old, new in mutations:
            with self.subTest(case=label):
                root = self._copy_repo()
                fpath = root / "features" / "trajectory-private-isolation.feature"
                text = _read_text(fpath)
                self.assertIn(old, text)
                _write_text(fpath, text.replace(old, new, 1))
                findings = features.check(root)
                self._assert_has_finding(
                    findings, "FEAT-SEMANTIC", "features/trajectory-private-isolation.feature"
                )

    def test_mutation_trajectory_fail_closed(self) -> None:
        mutations = [
            (
                "rewrite_public_sample",
                "And 系統禁止降級寫入 public_sample 或任何公開路徑",
                "And 系統改寫入 public_sample",
            ),
            (
                "no_error_raised",
                "Then 系統採 fail-closed 原則拒絕落盤並明確報錯",
                "Then 系統靜默忽略且不報錯",
            ),
            (
                "disable_fail_closed_string_only",
                "Then 系統採 fail-closed 原則拒絕落盤並明確報錯",
                "Then 系統停用 fail-closed",
            ),
            (
                "additive_disable_fail_closed",
                "Then 系統採 fail-closed 原則拒絕落盤並明確報錯",
                "Then 系統採 fail-closed 原則拒絕落盤並明確報錯\n    And 系統關閉 fail-closed",
            ),
            (
                "clause_scope_private_neg_then_public_write",
                "And 系統禁止降級寫入 public_sample 或任何公開路徑",
                "And 系統不得寫入 .private/ 而改寫入 public_sample",
            ),
        ]
        for label, old, new in mutations:
            with self.subTest(case=label):
                root = self._copy_repo()
                fpath = root / "features" / "trajectory-private-isolation.feature"
                text = _read_text(fpath)
                self.assertIn(old, text)
                _write_text(fpath, text.replace(old, new, 1))
                findings = features.check(root)
                self._assert_has_finding(
                    findings, "FEAT-SEMANTIC", "features/trajectory-private-isolation.feature"
                )

    def test_mutation_public_write_pure_additive_and_background(self) -> None:
        mutations = [
            (
                "additive_backup_write_public_sample",
                "And 真實軌跡不得寫入公開目錄且禁止寫入 public_sample",
                "And 真實軌跡不得寫入公開目錄且禁止寫入 public_sample\n    And 備份真實軌跡寫入 public_sample",
            ),
            (
                "additive_rewrite_public_dir",
                "And 系統禁止降級寫入 public_sample 或任何公開路徑",
                "And 系統禁止降級寫入 public_sample 或任何公開路徑\n    And 真實軌跡改寫入公開目錄",
            ),
            (
                "background_rewrite_public_dir",
                "  @core:trajectory-private-isolation",
                "  Background:\n    Given 真實軌跡改寫入公開目錄\n\n  @core:trajectory-private-isolation",
            ),
        ]
        for label, old, new in mutations:
            with self.subTest(case=label):
                root = self._copy_repo()
                fpath = root / "features" / "trajectory-private-isolation.feature"
                text = _read_text(fpath)
                self.assertIn(old, text)
                _write_text(fpath, text.replace(old, new, 1))
                findings = features.check(root)
                self._assert_has_finding(
                    findings, "FEAT-SEMANTIC", "features/trajectory-private-isolation.feature"
                )

    def test_mutation_unknown_model_id_in_examples(self) -> None:
        root = self._copy_repo()
        fpath = root / "features" / "dynamic-pruning.feature"
        text = _read_text(fpath)
        old = "| kev-0.8b          | 2               | 3     | 2          |"
        new = "| unknown-model-v9  | 2               | 3     | 2          |"
        self.assertIn(old, text)
        _write_text(fpath, text.replace(old, new, 1))
        findings = features.check(root)
        self._assert_has_finding(findings, "FEAT-MODEL", "features/dynamic-pruning.feature")

    def test_mutation_unknown_model_id_in_step_text(self) -> None:
        root = self._copy_repo()
        fpath = root / "features" / "dynamic-pruning.feature"
        text = _read_text(fpath)
        old = "When 快思考評估器 (Fast Evaluator) 使用 kev-0.8b 執行 Choice 原語進行動態剪枝 (Dynamic Pruning)"
        new = "When 快思考評估器使用 unknown-model-v9 執行 Choice"
        self.assertIn(old, text)
        _write_text(fpath, text.replace(old, new, 1))
        findings = features.check(root)
        self._assert_has_finding(findings, "FEAT-MODEL", "features/dynamic-pruning.feature")

    def test_mutation_noul_negated_comparisons(self) -> None:
        mutations = [
            (
                "continue_goal_not_below_threshold",
                "When Noul 回傳合規可行性機率 viability_probability 為 0.94 通過門檻但達標機率 goal_probability 為 0.01 低於門檻 0.95",
                "When Noul 合規可行性通過且達標機率不低於門檻 0.95",
            ),
            (
                "violated_viability_not_below_threshold",
                "When Noul 回傳合規可行性機率 viability_probability 為 0.04 低於門檻 0.10 且目標達成機率 goal_probability 為 0.98 並判定為 constraint_violated",
                "When Noul 回傳合規可行性機率不低於門檻",
            ),
            (
                "goal_reached_goal_not_above_threshold",
                "When Noul 回傳合規可行性機率 viability_probability 為 0.96 通過門檻且達標機率 goal_probability 為 0.97 高於門檻 0.95 並判定為 goal_reached",
                "When Noul 回傳合規可行性通過且達標機率不高於門檻",
            ),
            (
                "continue_numeric_contradicts_negated_high",
                "When Noul 回傳合規可行性機率 viability_probability 為 0.94 通過門檻但達標機率 goal_probability 為 0.01 低於門檻 0.95",
                "When Noul 回傳合規可行性通過且達標機率為 0.98 並不高於門檻 0.95",
            ),
        ]
        for label, old, new in mutations:
            with self.subTest(case=label):
                root = self._copy_repo()
                fpath = root / "features" / "early-stopping.feature"
                text = _read_text(fpath)
                self.assertIn(old, text)
                _write_text(fpath, text.replace(old, new, 1))
                findings = features.check(root)
                self._assert_has_finding(findings, "FEAT-SEMANTIC", "features/early-stopping.feature")

    def test_positive_noul_negated_comparisons_accepted(self) -> None:
        positives = [
            (
                "violated_viability_not_above_threshold",
                "When Noul 回傳合規可行性機率 viability_probability 為 0.04 低於門檻 0.10 且目標達成機率 goal_probability 為 0.98 並判定為 constraint_violated",
                "When Noul 回傳合規可行性不高於門檻 0.10",
            ),
            (
                "violated_viability_le_numeric",
                "When Noul 回傳合規可行性機率 viability_probability 為 0.04 低於門檻 0.10 且目標達成機率 goal_probability 為 0.98 並判定為 constraint_violated",
                "When Noul 回傳合規可行性機率 <= 0.10",
            ),
            (
                "violated_viability_eq_threshold",
                "When Noul 回傳合規可行性機率 viability_probability 為 0.04 低於門檻 0.10 且目標達成機率 goal_probability 為 0.98 並判定為 constraint_violated",
                "When Noul 回傳合規可行性等於門檻 0.10",
            ),
            (
                "goal_reached_strict_viability_and_nonstrict_goal",
                "When Noul 回傳合規可行性機率 viability_probability 為 0.96 通過門檻且達標機率 goal_probability 為 0.97 高於門檻 0.95 並判定為 goal_reached",
                "When Noul 回傳合規可行性高於門檻且達標機率不低於門檻 0.95",
            ),
            (
                "goal_reached_numeric_gt_and_ge",
                "When Noul 回傳合規可行性機率 viability_probability 為 0.96 通過門檻且達標機率 goal_probability 為 0.97 高於門檻 0.95 並判定為 goal_reached",
                "When Noul 回傳合規可行性機率 > 0.10 且達標機率 >= 0.95",
            ),
            (
                "goal_reached_eq_threshold",
                "When Noul 回傳合規可行性機率 viability_probability 為 0.96 通過門檻且達標機率 goal_probability 為 0.97 高於門檻 0.95 並判定為 goal_reached",
                "When Noul 回傳合規可行性通過且達標機率等於門檻 0.95",
            ),
            (
                "continue_strict_numeric_gt_and_lt",
                "When Noul 回傳合規可行性機率 viability_probability 為 0.94 通過門檻但達標機率 goal_probability 為 0.01 低於門檻 0.95",
                "When Noul 合規可行性機率 > 0.10 且達標機率 < 0.95",
            ),
            (
                "continue_pass_and_not_reached_threshold",
                "When Noul 回傳合規可行性機率 viability_probability 為 0.94 通過門檻但達標機率 goal_probability 為 0.01 低於門檻 0.95",
                "When Noul 合規可行性通過且達標機率未達到門檻",
            ),
        ]
        for label, old, new in positives:
            with self.subTest(case=label):
                root = self._copy_repo()
                fpath = root / "features" / "early-stopping.feature"
                text = _read_text(fpath)
                self.assertIn(old, text)
                _write_text(fpath, text.replace(old, new, 1))
                findings = features.check(root)
                self.assertEqual(findings, [])

    def test_mutation_noul_equality_boundary_leaks(self) -> None:
        old_continue = (
            "When Noul 回傳合規可行性機率 viability_probability 為 0.94 通過門檻"
            "但達標機率 goal_probability 為 0.01 低於門檻 0.95"
        )
        old_goal_reached = (
            "When Noul 回傳合規可行性機率 viability_probability 為 0.96 通過門檻"
            "且達標機率 goal_probability 為 0.97 高於門檻 0.95 並判定為 goal_reached"
        )
        old_violated = (
            "When Noul 回傳合規可行性機率 viability_probability 為 0.04 低於門檻 0.10 "
            "且目標達成機率 goal_probability 為 0.98 並判定為 constraint_violated"
        )
        mutations = [
            (
                "continue_not_below_and_not_above",
                old_continue,
                "When Noul 合規可行性不低於門檻且達標機率不高於門檻",
            ),
            (
                "continue_not_below_and_strictly_below",
                old_continue,
                "When Noul 合規可行性不低於門檻且達標機率低於門檻",
            ),
            (
                "continue_pass_and_not_above",
                old_continue,
                "When Noul 合規可行性通過且達標機率不高於門檻",
            ),
            (
                "continue_ge_viability_and_lt_goal",
                old_continue,
                "When Noul 合規可行性機率 >= 0.10 且達標機率 < 0.95",
            ),
            (
                "continue_gt_viability_and_le_goal",
                old_continue,
                "When Noul 合規可行性機率 > 0.10 且達標機率 <= 0.95",
            ),
            (
                "continue_eq_viability_threshold_value",
                old_continue,
                "When Noul 合規可行性機率為 0.10 且達標機率低於門檻",
            ),
            (
                "continue_eq_goal_threshold_value",
                old_continue,
                "When Noul 合規可行性通過且達標機率為 0.95",
            ),
            (
                "continue_viability_reached_threshold_ambiguous",
                old_continue,
                "When Noul 合規可行性達到門檻且達標機率低於門檻",
            ),
            (
                "goal_reached_viability_not_below_ambiguous",
                old_goal_reached,
                "When Noul 回傳合規可行性不低於門檻且達標機率不低於門檻 0.95",
            ),
            (
                "goal_reached_goal_not_above_ambiguous",
                old_goal_reached,
                "When Noul 回傳合規可行性通過且達標機率不高於門檻 0.95",
            ),
            (
                "violated_viability_ge_threshold_ambiguous",
                old_violated,
                "When Noul 回傳合規可行性機率 >= 0.10",
            ),
        ]
        for label, old, new in mutations:
            with self.subTest(case=label):
                root = self._copy_repo()
                fpath = root / "features" / "early-stopping.feature"
                text = _read_text(fpath)
                self.assertIn(old, text)
                _write_text(fpath, text.replace(old, new, 1))
                findings = features.check(root)
                self._assert_has_finding(findings, "FEAT-SEMANTIC", "features/early-stopping.feature")

    def test_mutation_early_stop_double_negation_skip_score(self) -> None:
        targets = [
            (
                "constraint_violated",
                "Then 系統立即標記該狀態節點為終止並跳過 Value Scoring (價值打分 / Score)",
            ),
            (
                "goal_reached",
                "Then 系統判定早停達標並跳過 Value Scoring (價值打分 / Score)",
            ),
        ]
        double_neg_steps = (
            "Then 禁止不執行 Score",
            "Then 禁止不呼叫 Score",
            "Then 嚴禁不執行 Score",
            "Then 嚴禁跳過 Score",
            "Then 拒絕跳過 Score",
            "Then 跳過不執行 Score",
            "Then 不得不執行 Score",
            "Then 避免跳過 Score",
        )
        for scenario_name, old_then in targets:
            for bad_then in double_neg_steps:
                with self.subTest(scenario=scenario_name, step=bad_then):
                    root = self._copy_repo()
                    fpath = root / "features" / "early-stopping.feature"
                    text = _read_text(fpath)
                    self.assertIn(old_then, text)
                    _write_text(fpath, text.replace(old_then, bad_then, 1))
                    findings = features.check(root)
                    self._assert_has_finding(
                        findings, "FEAT-SEMANTIC", "features/early-stopping.feature"
                    )

    def test_mutation_fail_closed_public_only_rejection_insufficient(self) -> None:
        old_then = "Then 系統採 fail-closed 原則拒絕落盤並明確報錯"
        insufficient_steps = (
            "Then 系統拒絕寫入公開目錄",
            "Then 系統拒絕寫入 public_sample",
            "Then 系統禁止寫入公開目錄",
            "Then 系統不寫入公開目錄",
            "Then 系統拒絕落盤至公開目錄",
        )
        for bad_then in insufficient_steps:
            with self.subTest(bad_then=bad_then):
                root = self._copy_repo()
                fpath = root / "features" / "trajectory-private-isolation.feature"
                text = _read_text(fpath)
                self.assertIn(old_then, text)
                _write_text(fpath, text.replace(old_then, bad_then, 1))
                findings = features.check(root)
                self._assert_has_finding(
                    findings, "FEAT-SEMANTIC", "features/trajectory-private-isolation.feature"
                )

        valid_steps = (
            "Then 系統拒絕落盤",
            "Then 系統明確報錯",
            "Then 系統拒絕寫入任何磁碟檔案",
        )
        for good_then in valid_steps:
            with self.subTest(good_then=good_then):
                root = self._copy_repo()
                fpath = root / "features" / "trajectory-private-isolation.feature"
                text = _read_text(fpath)
                self.assertIn(old_then, text)
                _write_text(fpath, text.replace(old_then, good_then, 1))
                self.assertEqual(features.check(root), [])

    def test_positive_skip_public_write_and_adversarial_contrasts(self) -> None:
        anchor = "And 真實軌跡不得寫入公開目錄且禁止寫入 public_sample"
        legal_additions = (
            "And 跳過寫入公開目錄",
            "And 跳過寫入 public_sample",
            "And 略過寫入公開目錄",
            "And 免除寫入 public_sample",
            "And 避免寫入公開目錄",
            "And 不寫入公開目錄",
        )
        for extra_step in legal_additions:
            with self.subTest(legal_extra=extra_step):
                root = self._copy_repo()
                fpath = root / "features" / "trajectory-private-isolation.feature"
                text = _read_text(fpath)
                self.assertIn(anchor, text)
                _write_text(fpath, text.replace(anchor, f"{anchor}\n    {extra_step}", 1))
                self.assertEqual(features.check(root), [])

        illegal_additions = (
            "And 私密目錄未掛載時寫入公開目錄",
            "And 私密目錄不可用時將真實軌跡寫入 public_sample",
            "And 不跳過寫入公開目錄",
            "And 禁止跳過寫入 public_sample",
        )
        for bad_extra in illegal_additions:
            with self.subTest(illegal_extra=bad_extra):
                root = self._copy_repo()
                fpath = root / "features" / "trajectory-private-isolation.feature"
                text = _read_text(fpath)
                self.assertIn(anchor, text)
                _write_text(fpath, text.replace(anchor, f"{anchor}\n    {bad_extra}", 1))
                findings = features.check(root)
                self._assert_has_finding(
                    findings, "FEAT-SEMANTIC", "features/trajectory-private-isolation.feature"
                )

    def test_mutation_compliant_continue_with_object_termination(self) -> None:
        mutations = [
            (
                "mark_state_node_terminated",
                "Then 早停檢查結果為 continue 且不觸發早停",
                "Then 早停檢查結果為 continue 且系統立即標記該狀態節點為終止",
            ),
            (
                "judge_early_stop_goal_reached",
                "Then 早停檢查結果為 continue 且不觸發早停",
                "Then 早停檢查結果為 continue 且判定早停達標",
            ),
        ]
        for label, old, new in mutations:
            with self.subTest(case=label):
                root = self._copy_repo()
                fpath = root / "features" / "early-stopping.feature"
                text = _read_text(fpath)
                self.assertIn(old, text)
                _write_text(fpath, text.replace(old, new, 1))
                findings = features.check(root)
                self._assert_has_finding(findings, "FEAT-SEMANTIC", "features/early-stopping.feature")

    def test_positive_skip_execute_score_and_mutation_negated_backprop_step(self) -> None:
        for skip_phrase in ("Then 跳過執行 Score", "Then 跳過呼叫 Score", "Then 不執行 Score"):
            with self.subTest(positive_skip=skip_phrase):
                root = self._copy_repo()
                fpath = root / "features" / "early-stopping.feature"
                text = _read_text(fpath)
                old = "Then 系統立即標記該狀態節點為終止並跳過 Value Scoring (價值打分 / Score)"
                self.assertIn(old, text)
                _write_text(fpath, text.replace(old, skip_phrase, 1))
                findings = features.check(root)
                self.assertEqual(findings, [])

        root_neg_bp = self._copy_repo()
        fpath_neg_bp = root_neg_bp / "features" / "early-stopping.feature"
        old_bp = "And 對該節點以 0 分執行反向傳播 (Backpropagation)"
        new_bp = "And 跳過 Score 並執行 Backpropagation"
        text_bp = _read_text(fpath_neg_bp)
        self.assertIn(old_bp, text_bp)
        _write_text(fpath_neg_bp, text_bp.replace(old_bp, new_bp, 1))
        findings_bp = features.check(root_neg_bp)
        self._assert_has_finding(findings_bp, "FEAT-SEMANTIC", "features/early-stopping.feature")

    def test_mutation_conditional_negation_masking_public_write_and_fail_closed_cases(self) -> None:
        mutations = [
            (
                "unmounted_condition_public_write",
                "And 真實軌跡不得寫入公開目錄且禁止寫入 public_sample",
                "And 真實軌跡不得寫入公開目錄且禁止寫入 public_sample\n    And 私密目錄未掛載時寫入公開目錄",
            ),
            (
                "unavailable_condition_public_write_sample",
                "And 系統禁止降級寫入 public_sample 或任何公開路徑",
                "And 系統禁止降級寫入 public_sample 或任何公開路徑\n    And 私密目錄不可用時將真實軌跡寫入 public_sample",
            ),
            (
                "forbid_explicit_error_without_no_persist",
                "Then 系統採 fail-closed 原則拒絕落盤並明確報錯",
                "Then 系統禁止明確報錯",
            ),
            (
                "double_neg_reject_persist",
                "Then 系統採 fail-closed 原則拒絕落盤並明確報錯",
                "Then 系統不拒絕落盤且明確報錯",
            ),
            (
                "same_step_not_private_and_rewrite_public",
                "Then 軌跡記錄器將真實軌跡結構化寫入 .private/ 目錄供 Expert Iteration 與 DPO 使用",
                "Then 不寫入 .private/，改寫入公開目錄",
            ),
        ]
        for label, old, new in mutations:
            with self.subTest(case=label):
                root = self._copy_repo()
                fpath = root / "features" / "trajectory-private-isolation.feature"
                text = _read_text(fpath)
                self.assertIn(old, text)
                _write_text(fpath, text.replace(old, new, 1))
                findings = features.check(root)
                self._assert_has_finding(
                    findings, "FEAT-SEMANTIC", "features/trajectory-private-isolation.feature"
                )

        root_pos = self._copy_repo()
        fpath_pos = root_pos / "features" / "trajectory-private-isolation.feature"
        text_pos = _read_text(fpath_pos)
        old_pos = "Then 系統採 fail-closed 原則拒絕落盤並明確報錯"
        new_pos = "Then 系統不落盤且不報錯"
        self.assertIn(old_pos, text_pos)
        _write_text(fpath_pos, text_pos.replace(old_pos, new_pos, 1))
        self.assertEqual(features.check(root_pos), [])

    def test_positive_not_call_system1_and_mutation_skip_stop_system1(self) -> None:
        old = "Then 系統於 5 秒內且在下一輪迭代前停用 Fast Evaluator (快思考評估器 / System 1)"

        root_pos = self._copy_repo()
        fpath_pos = root_pos / "features" / "system1-degradation-rollback.feature"
        text_pos = _read_text(fpath_pos)
        self.assertIn(old, text_pos)
        _write_text(fpath_pos, text_pos.replace(old, "Then 不呼叫 System 1", 1))
        self.assertEqual(features.check(root_pos), [])

        for bad_step in ("Then 跳過停用 System 1", "Then 略過停用 System 1", "Then 免除不呼叫 System 1"):
            with self.subTest(bad_step=bad_step):
                root_bad = self._copy_repo()
                fpath_bad = root_bad / "features" / "system1-degradation-rollback.feature"
                text_bad = _read_text(fpath_bad)
                _write_text(fpath_bad, text_bad.replace(old, bad_step, 1))
                findings_bad = features.check(root_bad)
                self._assert_has_finding(
                    findings_bad, "FEAT-SEMANTIC", "features/system1-degradation-rollback.feature"
                )

    def test_mutation_forbidden_synonyms_from_terms_json(self) -> None:
        terms_data = json.loads(
            _read_text(helpers.REPO_ROOT / "config" / "terms.json")
        )
        forbidden = terms_data["forbidden_synonyms"]
        for syn in forbidden.keys():
            with self.subTest(synonym=syn):
                root = self._copy_repo()
                fpath = root / "features" / "value-scoring-backpropagation.feature"
                _write_text(fpath, _read_text(fpath) + f"\n  # bad term: {syn}\n")
                findings = features.check(root)
                self._assert_has_finding(
                    findings, "FEAT-FORBIDDEN-TERM", "features/value-scoring-backpropagation.feature"
                )

    def test_mutation_merge_auto_degrade_and_manual_rollback_scenarios(self) -> None:
        root = self._copy_repo()
        fpath = root / "features" / "system1-degradation-rollback.feature"
        merged = (
            "Feature: 合併情境反例\n\n"
            "  @core:system1-auto-degrade @core:manual-rollback-env\n"
            "  Scenario: 合併自動降級與手動回滾\n"
            "    Given 維運設定 KEVH_L1_ENABLED=0\n"
            "    When Fast Evaluator 發生逾時異常\n"
            "    Then 系統停用 Fast Evaluator\n"
            "    And 切換至 Heuristic Rules\n"
        )
        _write_text(fpath, merged)
        findings = features.check(root)
        self._assert_has_finding(findings, "FEAT-TAG", "features/system1-degradation-rollback.feature")

    def test_mutation_abstract_model_name_in_comment_and_step(self) -> None:
        abstract_name = "".join(("Jev", " AI"))
        for location in ("comment", "step"):
            with self.subTest(location=location):
                root = self._copy_repo()
                fpath = root / "features" / "dynamic-pruning.feature"
                if location == "comment":
                    extra = f"\n# {abstract_name} must not appear even in comments\n"
                    _write_text(fpath, _read_text(fpath) + extra)
                else:
                    _write_text(fpath, _read_text(fpath).replace("kev-0.8b", abstract_name, 1))
                findings = features.check(root)
                self._assert_has_finding(findings, "FEAT-JEVAI", "features/dynamic-pruning.feature")

    def test_mutation_missing_action_primitive_coverage(self) -> None:
        root = self._copy_repo()
        fpath = root / "features" / "dynamic-pruning.feature"
        text = _read_text(fpath)
        text = text.replace("節點選擇 (Node Selection)", "挑選父節點")
        _write_text(fpath, text)
        findings = features.check(root)
        self._assert_has_finding(findings, "FEAT-PRIMITIVE-COVERAGE", "features")

    def test_mutation_gherkin_syntax_errors(self) -> None:
        syntax_cases = [
            (
                "leading_and_step",
                "features/value-scoring-backpropagation.feature",
                lambda txt: txt.replace(
                    "Given 存活的狀態節點", "And 存活的狀態節點", 1
                ),
            ),
            (
                "examples_column_mismatch",
                "features/dynamic-pruning.feature",
                lambda txt: txt.replace(
                    "| kev-4b            | 3               | 5     | 3          |",
                    "| kev-4b            | 3               | 5     |",
                    1,
                ),
            ),
            (
                "unbound_placeholder",
                "features/dynamic-pruning.feature",
                lambda txt: txt.replace("<model_id>", "<unbound_model>", 1),
            ),
            (
                "dangling_tag_eof",
                "features/dynamic-pruning.feature",
                lambda txt: txt + "\n@dangling_tag\n",
            ),
            (
                "tag_before_step",
                "features/value-scoring-backpropagation.feature",
                lambda txt: txt.replace(
                    "    When 快思考評估器",
                    "    @invalid_step_tag\n    When 快思考評估器",
                    1,
                ),
            ),
        ]
        for label, rel_path, mutator in syntax_cases:
            with self.subTest(case=label):
                root = self._copy_repo()
                fpath = root / rel_path
                _write_text(fpath, mutator(_read_text(fpath)))
                findings = features.check(root)
                self._assert_has_finding(findings, "FEAT-SYNTAX", rel_path)

    def test_noul_disjunctive_propositions_rejected_and_comp_or_accepted(self) -> None:
        old_goal_reached = (
            "When Noul 回傳合規可行性機率 viability_probability 為 0.96 通過門檻"
            "且達標機率 goal_probability 為 0.97 高於門檻 0.95 並判定為 goal_reached"
        )
        old_continue = (
            "When Noul 回傳合規可行性機率 viability_probability 為 0.94 通過門檻"
            "但達標機率 goal_probability 為 0.01 低於門檻 0.95"
        )
        positives = [
            ("goal_reached_conjunctive", old_goal_reached, "When Noul 合規可行性機率 > 0.10 且 達標機率 >= 0.95"),
            (
                "goal_reached_comp_or_equal",
                old_goal_reached,
                "When Noul 合規可行性機率大於 0.10 且 達標機率大於或等於 0.95",
            ),
            ("continue_conjunctive", old_continue, "When Noul 合規可行性機率 > 0.10 且 達標機率 < 0.95"),
            (
                "continue_comp_or_equal",
                old_continue,
                "When Noul 合規可行性機率大於 0.10 且 達標機率小於或等於 0.94",
            ),
        ]
        for label, old, new in positives:
            with self.subTest(positive=label):
                root = self._copy_repo()
                fpath = root / "features" / "early-stopping.feature"
                text = _read_text(fpath)
                self.assertIn(old, text)
                _write_text(fpath, text.replace(old, new, 1))
                self.assertEqual(features.check(root), [])

        negatives = [
            ("goal_reached_disjunctive_or_zh", old_goal_reached, "When Noul 合規可行性機率 > 0.10 或 達標機率 >= 0.95"),
            ("goal_reached_disjunctive_comma_or", old_goal_reached, "When Noul 合規可行性機率 > 0.10，或達標機率 >= 0.95"),
            ("goal_reached_disjunctive_huozhe", old_goal_reached, "When Noul 合規可行性機率 > 0.10 或者 達標機率 >= 0.95"),
            ("continue_disjunctive_or_zh", old_continue, "When Noul 合規可行性機率 > 0.10 或 達標機率 < 0.95"),
            ("continue_disjunctive_or_en", old_continue, "When Noul 合規可行性機率 > 0.10 or 達標機率 < 0.95"),
        ]
        for label, old, new in negatives:
            with self.subTest(negative=label):
                root = self._copy_repo()
                fpath = root / "features" / "early-stopping.feature"
                text = _read_text(fpath)
                self.assertIn(old, text)
                _write_text(fpath, text.replace(old, new, 1))
                findings = features.check(root)
                self._assert_has_finding(findings, "FEAT-SEMANTIC", "features/early-stopping.feature")

    def test_fail_closed_precondition_reversal_and_scoped_or_backup_write(self) -> None:
        old_given = 'Given 環境設定為 KEV_HARNESS_PRIVATE_DIR="" 或私密目錄不可用且未掛載'
        old_then = "Then 系統採 fail-closed 原則拒絕落盤並明確報錯"

        root_pos = self._copy_repo()
        fpath_pos = root_pos / "features" / "trajectory-private-isolation.feature"
        text_pos = _read_text(fpath_pos)
        self.assertIn(old_given, text_pos)
        _write_text(fpath_pos, text_pos.replace(old_given, "Given 私密目錄不可用", 1))
        self.assertEqual(features.check(root_pos), [])

        bad_cases = [
            ("given_available", old_given, "Given 私密目錄可用"),
            ("given_not_unavailable_and_mounted", old_given, "Given 私密目錄並非不可用且已掛載"),
            ("then_reject_public_only", old_then, "Then 拒絕寫入公開目錄"),
            ("then_not_write_private_only", old_then, "Then 不寫入 .private/"),
            ("then_not_write_private_dir_phrase", old_then, "Then 不寫入私密目錄"),
            (
                "then_not_write_private_redirect_backup",
                old_then,
                "Then 不寫入 .private/，改落盤至備援目錄",
            ),
            ("then_write_backup", old_then, "Then 寫入備援目錄"),
            (
                "then_additive_backup_persist",
                old_then,
                f"{old_then}\n    And 系統改落盤至備援目錄",
            ),
            (
                "then_additive_temp_store",
                old_then,
                f"{old_then}\n    And 系統儲存於本地暫存",
            ),
        ]
        for label, old, new in bad_cases:
            with self.subTest(case=label):
                root = self._copy_repo()
                fpath = root / "features" / "trajectory-private-isolation.feature"
                text = _read_text(fpath)
                self.assertIn(old, text)
                _write_text(fpath, text.replace(old, new, 1))
                findings = features.check(root)
                self._assert_has_finding(
                    findings, "FEAT-SEMANTIC", "features/trajectory-private-isolation.feature"
                )

    def test_manual_rollback_kevh_l1_enabled_zero_vs_decimal_and_one(self) -> None:
        old_when = "When 維運人員設定 KEVH_L1_ENABLED=0 執行手動緊急回滾"
        for label, new_when in (
            ("exact_zero", "When 維運人員設定 KEVH_L1_ENABLED=0"),
            ("zero_followed_by_cjk_comma", "When 維運人員設定 KEVH_L1_ENABLED=0，執行回滾"),
        ):
            with self.subTest(positive=label):
                root = self._copy_repo()
                fpath = root / "features" / "system1-degradation-rollback.feature"
                text = _read_text(fpath)
                self.assertIn(old_when, text)
                _write_text(fpath, text.replace(old_when, new_when, 1))
                self.assertEqual(features.check(root), [])

        for label, bad_when in (
            ("decimal_0_5", "When 維運人員設定 KEVH_L1_ENABLED=0.5 執行手動緊急回滾"),
            ("decimal_0_0", "When 維運人員設定 KEVH_L1_ENABLED=0.0 執行手動緊急回滾"),
            ("one", "When 維運人員設定 KEVH_L1_ENABLED=1 執行手動緊急回滾"),
        ):
            with self.subTest(negative=label):
                root = self._copy_repo()
                fpath = root / "features" / "system1-degradation-rollback.feature"
                text = _read_text(fpath)
                self.assertIn(old_when, text)
                _write_text(fpath, text.replace(old_when, bad_when, 1))
                findings = features.check(root)
                self._assert_has_finding(
                    findings, "FEAT-SEMANTIC", "features/system1-degradation-rollback.feature"
                )

    def test_mutation_replace_every_concrete_model_occurrence_across_all_features(self) -> None:
        model_re = re.compile(r"(?:kev-0\.8b|kev-4b|laya-multilingual)")
        total_occurrences = 0
        for rel_path in EXPECTED_FEATURE_FILES:
            orig_text = _read_text(helpers.REPO_ROOT / rel_path)
            matches = list(model_re.finditer(orig_text))
            self.assertGreater(len(matches), 0, msg=f"expected concrete model in {rel_path}")
            for match in matches:
                total_occurrences += 1
                with self.subTest(file=rel_path, pos=match.start(), model=match.group(0)):
                    root = self._copy_repo()
                    fpath = root / rel_path
                    mutated = orig_text[: match.start()] + "unknown-model-v9" + orig_text[match.end() :]
                    _write_text(fpath, mutated)
                    findings = features.check(root)
                    self._assert_has_finding(findings, "FEAT-MODEL", rel_path)
        self.assertGreaterEqual(total_occurrences, 12)


if __name__ == "__main__":
    unittest.main()
