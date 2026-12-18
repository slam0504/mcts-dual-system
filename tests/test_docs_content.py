from __future__ import annotations

# Content and mutation verification tests for M5 documentation and ADRs.

import json
import re
import unittest
from pathlib import Path
from typing import List, Optional, Tuple

import helpers  # noqa: F401
from archcheck import docs
from archcheck.common import Finding

ADR_FILES: Tuple[Tuple[int, str], ...] = (
    (1, "docs/adr/ADR-001-layered-architecture.md"),
    (2, "docs/adr/ADR-002-dual-system-naming.md"),
    (3, "docs/adr/ADR-003-pure-search-control.md"),
    (4, "docs/adr/ADR-004-parallel-evaluation-order.md"),
    (5, "docs/adr/ADR-005-latency-budget.md"),
    (6, "docs/adr/ADR-006-degradation-fallback.md"),
    (7, "docs/adr/ADR-007-shadow-mode-rollback.md"),
    (8, "docs/adr/ADR-008-trajectory-local-overlay.md"),
    (9, "docs/adr/ADR-009-system1-gateway-adapter.md"),
    (10, "docs/adr/ADR-010-public-boundary-verification.md"),
)

REQUIRED_ADR_SECTIONS: Tuple[str, ...] = (
    "狀態",
    "背景",
    "決策",
    "後果",
    "替代方案",
)

CONCRETE_MODELS: Tuple[str, ...] = (
    "kev-0.8b",
    "kev-4b",
    "laya-multilingual",
)


class DocsContentTests(unittest.TestCase):
    """Verify M5 real repository docs, ADRs, glossary, Mermaid, and negative mutations."""

    def setUp(self) -> None:
        self.scratch_dirs: List[Path] = []
        self.repo_root = helpers.REPO_ROOT
        self.abstract_term = "".join(("Jev", " AI"))

    def tearDown(self) -> None:
        for directory in reversed(self.scratch_dirs):
            helpers.cleanup_scratch_dir(directory)

    def _copy_repo(self) -> Path:
        copied = helpers.copy_repo_to_scratch(self.repo_root)
        self.scratch_dirs.append(copied)
        return copied

    def _assert_has_finding(
        self,
        findings: List[Finding],
        code: str,
        path: Optional[str] = None,
    ) -> None:
        matched = [
            f
            for f in findings
            if f.code == code and (path is None or f.path == path)
        ]
        self.assertTrue(
            matched,
            msg=f"expected finding code={code!r} path={path!r}, got={findings!r}",
        )

    def test_real_repo_docs_check_passes_with_zero_findings(self) -> None:
        findings = docs.check(self.repo_root)
        self.assertEqual(findings, [])

    def test_all_ten_adrs_exist_with_five_non_empty_sections(self) -> None:
        for _num, rel_path in ADR_FILES:
            adr_path = self.repo_root / rel_path
            self.assertTrue(adr_path.is_file(), msg=f"missing {rel_path}")
            text = adr_path.read_text(encoding="utf-8")
            for sec in REQUIRED_ADR_SECTIONS:
                pattern = re.compile(
                    rf"^##\s+{re.escape(sec)}\s*$([\s\S]*?)(?=^##\s+|\Z)",
                    re.MULTILINE,
                )
                match = pattern.search(text)
                self.assertIsNotNone(match, msg=f"{rel_path} missing section {sec}")
                assert match is not None
                self.assertTrue(
                    match.group(1).strip(),
                    msg=f"{rel_path} section {sec} must not be empty",
                )

    def test_architecture_mermaid_diagrams_include_three_required_kinds(self) -> None:
        arch_text = (self.repo_root / "docs" / "architecture.md").read_text(
            encoding="utf-8"
        )
        blocks = re.findall(r"```mermaid\s*\n([\s\S]*?)```", arch_text)
        self.assertGreaterEqual(len(blocks), 3)
        headers = [b.lstrip().splitlines()[0].split()[0] for b in blocks if b.strip()]
        for required_kind in ("flowchart", "sequenceDiagram", "stateDiagram-v2"):
            self.assertIn(required_kind, headers)

    def test_glossary_and_model_mapping_and_abstract_scope(self) -> None:
        terms = json.loads(
            (self.repo_root / "config" / "terms.json").read_text(encoding="utf-8")
        )
        glossary = (self.repo_root / "docs" / "glossary.md").read_text(
            encoding="utf-8"
        )
        glossary_lines = glossary.splitlines()
        for item in terms["canonical_terms"]:
            en_val = item["en"]
            zh_val = item["zh"]
            self.assertTrue(
                any(en_val in ln and zh_val in ln for ln in glossary_lines),
                msg=f"missing paired term in glossary: {en_val} / {zh_val}",
            )
        self.assertIn(self.abstract_term, glossary)
        for model_name in CONCRETE_MODELS:
            self.assertIn(model_name, glossary)
        self.assertNotIn(self.abstract_term, Path(__file__).read_text(encoding="utf-8"))

    def test_l1_l4_and_key_adr_clauses_present(self) -> None:
        arch_text = (self.repo_root / "docs" / "architecture.md").read_text(
            encoding="utf-8"
        )
        adr2_text = (
            self.repo_root / "docs" / "adr" / "ADR-002-dual-system-naming.md"
        ).read_text(encoding="utf-8")
        adr8_text = (
            self.repo_root / "docs" / "adr" / "ADR-008-trajectory-local-overlay.md"
        ).read_text(encoding="utf-8")
        adr9_text = (
            self.repo_root / "docs" / "adr" / "ADR-009-system1-gateway-adapter.md"
        ).read_text(encoding="utf-8")

        for doc_text in (arch_text, adr2_text):
            self.assertIn("無狀態文字快照", doc_text)
            self.assertIn("領域規則", doc_text)
            self.assertIn("約束條件", doc_text)
            self.assertIn("檢索資料", doc_text)

        for doc_text in (arch_text, adr8_text):
            self.assertIn("Expert Iteration", doc_text)
            self.assertIn("DPO", doc_text)
            self.assertIn("監督式蒸餾", doc_text)
            self.assertIn("parent_node_id", doc_text)
            self.assertIn("tree_id", doc_text)

        self.assertIn("fail-closed", adr8_text)
        self.assertIn("viability_fail_threshold", adr9_text)
        self.assertIn("goal_reached_threshold", adr9_text)
        self.assertIn("q_viability", adr9_text)
        self.assertIn("q_goal", adr9_text)
        self.assertIn("先驗合規可行性", adr9_text)
        self.assertIn("再驗是否已達標", adr9_text)
        idx_violated = adr9_text.index('"constraint_violated"')
        idx_goal = adr9_text.index('"goal_reached"')
        idx_continue = adr9_text.index('"continue"')
        self.assertLess(idx_violated, idx_goal)
        self.assertLess(idx_goal, idx_continue)

    def test_noul_const_statements_and_state_text_division_in_docs(self) -> None:
        req_schema = json.loads(
            (self.repo_root / "schemas" / "system1-request.schema.json").read_text(
                encoding="utf-8"
            )
        )
        props = req_schema["properties"]["propositions"]["properties"]
        viability_props = props["viability"]["properties"]
        goal_props = props["goal_completion"]["properties"]

        viability_kind = viability_props["kind"]["const"]
        viability_const = viability_props["statement"]["const"]
        goal_kind = goal_props["kind"]["const"]
        goal_const = goal_props["statement"]["const"]

        self.assertEqual(viability_kind, "path_viability")
        self.assertEqual(goal_kind, "goal_completion")
        self.assertEqual(
            viability_const,
            "當前狀態路徑完全遵守所有領域規則與限制條件，且可安全繼續推進。",
        )
        self.assertEqual(
            goal_const,
            "當前狀態節點已完整達成任務最終目標。",
        )

        arch_text = (self.repo_root / "docs" / "architecture.md").read_text(
            encoding="utf-8"
        )
        adr9_text = (
            self.repo_root / "docs" / "adr" / "ADR-009-system1-gateway-adapter.md"
        ).read_text(encoding="utf-8")

        for doc_text in (adr9_text, arch_text):
            self.assertIn(viability_kind, doc_text)
            self.assertIn(goal_kind, doc_text)
            self.assertIn(viability_const, doc_text)
            self.assertIn(goal_const, doc_text)
            self.assertIn("const", doc_text)
            self.assertIn("state_text", doc_text)
            self.assertIn("State Builder", doc_text)
            self.assertIn("領域規則", doc_text)
            self.assertIn("任務目標", doc_text)

    def test_readme_contains_all_four_acceptance_commands(self) -> None:
        readme_text = (self.repo_root / "README.md").read_text(encoding="utf-8")
        expected_commands: Tuple[str, ...] = (
            "PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_arch.py --check-docs",
            "PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_arch.py --check-features",
            "PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_arch.py --check-schemas",
            (
                "PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v"
                " && PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_arch.py --all"
            ),
        )
        for cmd in expected_commands:
            self.assertIn(cmd, readme_text)

    def test_architecture_state_diagram_connected_and_doc_refinements(self) -> None:
        arch_text = (self.repo_root / "docs" / "architecture.md").read_text(
            encoding="utf-8"
        )
        self.assertIn('state "Early Stopping Gate" as EarlyStopping {', arch_text)
        self.assertNotIn("as gate", arch_text)
        self.assertIn("DynamicPruning --> EarlyStopping : Noul", arch_text)
        self.assertIn("EarlyStopping --> ValueScoring : continue", arch_text)
        self.assertIn("EarlyStopping --> Backpropagation : early_stop", arch_text)
        self.assertIn("ViabilityCheck --> GoalCheck", arch_text)
        self.assertIn("constraint_violated", arch_text)

        glossary_text = (self.repo_root / "docs" / "glossary.md").read_text(
            encoding="utf-8"
        )
        adr2_text = (
            self.repo_root / "docs" / "adr" / "ADR-002-dual-system-naming.md"
        ).read_text(encoding="utf-8")
        for doc_text in (glossary_text, adr2_text):
            self.assertIn("首家", doc_text)
            self.assertIn("廠商命名", doc_text)

        overlay_text = (
            self.repo_root / "docs" / "overlay-and-rollback.md"
        ).read_text(encoding="utf-8")
        self.assertIn("strip()", overlay_text)
        self.assertIn("純空白", overlay_text)
        self.assertIn("相對路徑", overlay_text)
        self.assertIn("儲存庫根目錄", overlay_text)

    def test_mutation_remove_stateless_snapshot_fails(self) -> None:
        scratch = self._copy_repo()
        for rel in ("docs/architecture.md", "docs/adr/ADR-002-dual-system-naming.md"):
            target = scratch / rel
            text = target.read_text(encoding="utf-8")
            mutated = text.replace("無狀態文字快照", "快取狀態")
            target.write_text(mutated, encoding="utf-8")
        findings = docs.check(scratch)
        self._assert_has_finding(findings, "DOC-ARCH-CONTENT", "docs/architecture.md")
        self._assert_has_finding(
            findings,
            "DOC-ARCH-CONTENT",
            "docs/adr/ADR-002-dual-system-naming.md",
        )

    def test_mutation_remove_full_domain_rules_injection_fails(self) -> None:
        scratch = self._copy_repo()
        for rel in ("docs/architecture.md", "docs/adr/ADR-002-dual-system-naming.md"):
            target = scratch / rel
            text = target.read_text(encoding="utf-8")
            mutated = text.replace("完整注入", "略過")
            target.write_text(mutated, encoding="utf-8")
        findings = docs.check(scratch)
        self._assert_has_finding(findings, "DOC-ARCH-CONTENT", "docs/architecture.md")
        self._assert_has_finding(
            findings,
            "DOC-ARCH-CONTENT",
            "docs/adr/ADR-002-dual-system-naming.md",
        )

    def test_mutation_remove_expert_iteration_fails(self) -> None:
        scratch = self._copy_repo()
        for rel in ("docs/architecture.md", "docs/adr/ADR-008-trajectory-local-overlay.md"):
            target = scratch / rel
            text = target.read_text(encoding="utf-8")
            mutated = text.replace("Expert Iteration", "Offline Summary")
            target.write_text(mutated, encoding="utf-8")
        findings = docs.check(scratch)
        self._assert_has_finding(findings, "DOC-ARCH-CONTENT", "docs/architecture.md")
        self._assert_has_finding(
            findings,
            "DOC-ARCH-CONTENT",
            "docs/adr/ADR-008-trajectory-local-overlay.md",
        )

    def test_mutation_forbidden_synonym_and_broken_mermaid_fail(self) -> None:
        scratch = self._copy_repo()
        arch_path = scratch / "docs" / "architecture.md"
        bad_syn = "".join(("策略", "產生器"))
        broken_mermaid = "\n```mermaid\nflowchart TD\n    A[Unquoted (Bad)] --> B\n```\n"
        original = arch_path.read_text(encoding="utf-8")
        arch_path.write_text(
            original + f"\n{bad_syn}\n" + broken_mermaid,
            encoding="utf-8",
        )
        findings = docs.check(scratch)
        self._assert_has_finding(findings, "DOC-SYNONYM", "docs/architecture.md")
        self._assert_has_finding(findings, "DOC-MERMAID", "docs/architecture.md")


if __name__ == "__main__":
    unittest.main()
