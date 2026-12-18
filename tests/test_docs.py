from __future__ import annotations

# Mutation and regression tests for scripts/archcheck/docs.py and config/terms.json.

import json
import re
import shutil
import unittest
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import helpers  # noqa: F401
from archcheck import docs
from archcheck.common import Finding, iter_worktree_unignored_files

ADR_SLUGS: Tuple[Tuple[int, str], ...] = (
    (1, "layered-architecture"),
    (2, "dual-system-naming"),
    (3, "pure-search-control"),
    (4, "parallel-evaluation-order"),
    (5, "latency-budget"),
    (6, "degradation-fallback"),
    (7, "shadow-mode-rollback"),
    (8, "trajectory-local-overlay"),
    (9, "system1-gateway-adapter"),
    (10, "public-boundary-verification"),
)

VALID_FLOWCHART = """```mermaid
flowchart TD
    L1["L1: Context Assembler (Stateless)"] --> L2["L2: Decision Engine / Tree Manager"]
    subgraph SG1["L3: Dual-System Inference"]
        S2["Policy Generator (System 2)"] --> S1["Fast Evaluator (System 1)"]
        S1 -->|"Choice / Top-K"| Noul["Early Stopping (Noul)"]
        Noul --> Score["Value Scoring (Score)"]
    end
    Score --> L4["L4: Trajectory Store (Chosen / Rejected)"]
```"""

VALID_SEQUENCE = """```mermaid
sequenceDiagram
    participant Engine as Decision Engine
    participant Sys1 as Fast Evaluator
    Engine->>Sys1: Choice(Top-K)
    alt Top-K candidates remain
        par Parallel Noul Check
            Sys1-->>Engine: viability & goal_completion
        end
        opt Survived nodes
            par Parallel Score Evaluation
                Engine->>Sys1: Score(1..10)
            end
        end
    end
```"""

VALID_STATE = """```mermaid
stateDiagram-v2
    [*] --> NodeSelection
    NodeSelection --> ActionExpansion : expand
    ActionExpansion --> DynamicPruning : Choice
    DynamicPruning --> EarlyStopping : Noul
    state "Early Stopping Gate" as gate {
        [*] --> ViabilityCheck
        ViabilityCheck --> GoalCheck
    }
    EarlyStopping --> ValueScoring : continue
    EarlyStopping --> Backpropagation : early_stop
    ValueScoring --> Backpropagation : score
    Backpropagation --> [*]
```"""

VALID_ER = """```mermaid
erDiagram
    SEARCH_TREE ||--o{ STATE_NODE : contains
    STATE_NODE {
        string node_id
        string status
    }
```"""


class DocsCheckerTests(unittest.TestCase):
    """Verify docs.check(root) zero-false-positive baseline and single-point mutations."""

    def setUp(self) -> None:
        self.scratch_dirs: List[Path] = []
        self.terms_src = helpers.REPO_ROOT / "config" / "terms.json"
        self.terms_data = json.loads(self.terms_src.read_text(encoding="utf-8"))

    def tearDown(self) -> None:
        for directory in reversed(self.scratch_dirs):
            helpers.cleanup_scratch_dir(directory)

    def _new_dir(self) -> Path:
        path = helpers.make_scratch_dir(prefix="docs-")
        self.scratch_dirs.append(path)
        return path

    def _abstract_term(self) -> str:
        return "".join(("Jev", " AI"))

    def _write_text(self, root: Path, rel_path: str, content: str) -> Path:
        target = root / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        return target

    def _build_valid_repo(self, init_git: bool = False) -> Path:
        repo = self._new_dir()
        (repo / "config").mkdir(parents=True, exist_ok=True)
        shutil.copy2(self.terms_src, repo / "config" / "terms.json")

        self._write_text(repo, "schemas/dummy.json", '{"schema_version": 1}\n')
        self._write_text(
            repo,
            "README.md",
            "\n".join(
                [
                    "# Dual-System MCTS Decision Engine",
                    "",
                    f"抽象模型概念名稱為 {self._abstract_term()}，落地僅使用實際模型。",
                    "- [術語表](docs/glossary.md)",
                    "- [系統架構](docs/architecture.md)",
                    "- [Overlay 與回滾](docs/overlay-and-rollback.md)",
                    "- [ADR-001](docs/adr/ADR-001-layered-architecture.md)",
                    "- [詞庫](config/terms.json)",
                    "- [Schema](schemas/dummy.json)",
                    "- [Feature](features/dynamic-pruning.feature)",
                    "- [Fixtures](fixtures/manifest.json)",
                    "",
                ]
            ),
        )

        glossary_lines = [
            "# BDD 共同語言詞彙表",
            "",
            "| EN | ZH | Category |",
            "|---|---|---|",
        ]
        for item in self.terms_data["canonical_terms"]:
            glossary_lines.append(
                f"| {item['en']} | {item['zh']} | {item['category']} |"
            )
        glossary_lines.extend(
            [
                "",
                "## 模型映射",
                f"- 抽象概念：{self._abstract_term()}",
                f"- 實體模型：{', '.join(self.terms_data['model_mapping']['concrete'])}",
                "",
            ]
        )
        self._write_text(repo, "docs/glossary.md", "\n".join(glossary_lines))

        self._write_text(
            repo,
            "docs/overlay-and-rollback.md",
            "# Local Overlay 與秒級回滾\n\n使用 `.private/`、`KEV_HARNESS_PRIVATE_DIR` 與 `KEVH_L1_ENABLED=0`。\n",
        )

        arch_content = "\n".join(
            [
                "# 系統架構",
                "",
                "## 四層分層（L1–L4）",
                "- L1 Context Assembler：State Builder 產生無狀態文字快照，每次呼叫前將領域規則完整注入快照。",
                "- L2 Decision Engine：純演算法控制搜尋樹。",
                "- L3 雙系統推論層：System 2 與 System 1 非同步平行評估。",
                "- L4 Trajectory Logger：紀錄 Chosen 與 Rejected 分支，供 Expert Iteration 與 DPO 使用。",
                "",
                "## 延遲預算與安全閘門",
                "- 單輪延遲預算 <= 2 秒（2000 ms），30 輪總預算 45–60 秒。",
                "- Shadow Mode 校準閘門要求 ECE <= 0.05。",
                "- 秒級回滾：設定 `KEVH_L1_ENABLED=0` 於 5 秒內生效。",
                "- Local Overlay 私密隔離：`.private/` 目錄由 `KEV_HARNESS_PRIVATE_DIR` 指定。",
                "- 降級策略：支援 `Heuristic Rules` 與本地端輕量模型。",
                "- System 1 Adapter 雙向映射：透過 `KevClient` 與 `answers[qid]` 轉換。",
                "- 參考 [詞庫](../config/terms.json) 與 [Schema](../schemas/dummy.json)。",
                "",
                VALID_FLOWCHART,
                "",
                VALID_SEQUENCE,
                "",
                VALID_STATE,
                "",
            ]
        )
        self._write_text(repo, "docs/architecture.md", arch_content)

        for num, slug in ADR_SLUGS:
            extra_decision = "依據共同語言決策。"
            if num == 2:
                extra_decision = (
                    f"使用 {self._abstract_term()} 作為抽象概念。"
                    "L1 採用無狀態文字快照，並在每次推論前將領域規則完整注入。"
                )
            elif num == 8:
                extra_decision = (
                    "L4 Trajectory Store（由 Trajectory Logger 寫入）紀錄 Chosen 與 Rejected 分支，"
                    "同時供 Expert Iteration 與 DPO 雙用途；私密目錄 `.private/`（`KEV_HARNESS_PRIVATE_DIR`）"
                    "不可用時採 fail-closed，禁止降級寫入 `public_sample`。"
                )
            adr_body = "\n".join(
                [
                    f"# ADR-{num:03d}: {slug}",
                    "",
                    "## 狀態",
                    "已核准",
                    "",
                    "## 背景",
                    "建立雙系統決策引擎架構邊界。",
                    "",
                    "## 決策",
                    extra_decision,
                    "",
                    "## 後果",
                    "確保規格與驗證一致。",
                    "",
                    "## 替代方案",
                    "人工檢查（已否決）。",
                    "",
                ]
            )
            self._write_text(repo, f"docs/adr/ADR-{num:03d}-{slug}.md", adr_body)

        if init_git:
            helpers.init_temp_git_repo(repo, initial_commit=True)
        return repo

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

    def test_valid_baseline_has_zero_findings(self) -> None:
        repo = self._build_valid_repo(init_git=False)
        self.assertEqual(docs.check(repo), [])

        git_repo = self._build_valid_repo(init_git=True)
        self.assertEqual(docs.check(git_repo), [])

    def test_terms_json_mutations_emit_doc_terms(self) -> None:
        cases = (
            "missing",
            "invalid_json",
            "missing_concrete",
            "missing_primitive",
            "empty_synonyms",
            "synonym_unknown_target",
            "tamper_actor_name",
            "tamper_abstract_name",
        )
        for case in cases:
            with self.subTest(case=case):
                repo = self._build_valid_repo()
                terms_path = repo / "config" / "terms.json"
                if case == "missing":
                    terms_path.unlink()
                elif case == "invalid_json":
                    terms_path.write_text("{bad json", encoding="utf-8")
                elif case == "missing_concrete":
                    mutated = json.loads(terms_path.read_text(encoding="utf-8"))
                    mutated["model_mapping"]["concrete"] = ["kev-0.8b", "kev-4b"]
                    terms_path.write_text(json.dumps(mutated, ensure_ascii=False), encoding="utf-8")
                elif case == "missing_primitive":
                    mutated = json.loads(terms_path.read_text(encoding="utf-8"))
                    mutated["canonical_terms"] = [
                        t for t in mutated["canonical_terms"] if t["en"] != "Early Stopping"
                    ]
                    terms_path.write_text(json.dumps(mutated, ensure_ascii=False), encoding="utf-8")
                elif case == "empty_synonyms":
                    mutated = json.loads(terms_path.read_text(encoding="utf-8"))
                    mutated["forbidden_synonyms"] = {}
                    terms_path.write_text(json.dumps(mutated, ensure_ascii=False), encoding="utf-8")
                elif case == "synonym_unknown_target":
                    mutated = json.loads(terms_path.read_text(encoding="utf-8"))
                    mutated["forbidden_synonyms"]["策略產生器"] = "不存在的標準詞"
                    terms_path.write_text(json.dumps(mutated, ensure_ascii=False), encoding="utf-8")
                elif case == "tamper_actor_name":
                    mutated = json.loads(terms_path.read_text(encoding="utf-8"))
                    mutated["canonical_terms"][0]["en"] = "Planner Engine"
                    terms_path.write_text(json.dumps(mutated, ensure_ascii=False), encoding="utf-8")
                elif case == "tamper_abstract_name":
                    mutated = json.loads(terms_path.read_text(encoding="utf-8"))
                    mutated["model_mapping"]["abstract"] = "Other AI"
                    terms_path.write_text(json.dumps(mutated, ensure_ascii=False), encoding="utf-8")
                findings = docs.check(repo)
                self._assert_has_finding(findings, "DOC-TERMS", "config/terms.json")

        # Tampering terms.json abstract name must not bypass default abstract term scope scan.
        repo_tamper_scope = self._build_valid_repo(init_git=True)
        terms_path = repo_tamper_scope / "config" / "terms.json"
        mutated = json.loads(terms_path.read_text(encoding="utf-8"))
        mutated["model_mapping"]["abstract"] = "Other AI"
        terms_path.write_text(json.dumps(mutated, ensure_ascii=False), encoding="utf-8")
        self._write_text(
            repo_tamper_scope,
            "scripts/leak.py",
            f'name = "{self._abstract_term()}"\n',
        )
        findings_tamper = docs.check(repo_tamper_scope)
        self._assert_has_finding(findings_tamper, "DOC-TERMS", "config/terms.json")
        self._assert_has_finding(findings_tamper, "DOC-JEVAI-SCOPE", "scripts/leak.py")

    def test_missing_required_docs_emit_doc_missing(self) -> None:
        for rel in ("README.md", "docs/glossary.md", "docs/architecture.md", "docs/overlay-and-rollback.md"):
            with self.subTest(missing=rel):
                repo = self._build_valid_repo()
                (repo / rel).unlink()
                self._assert_has_finding(docs.check(repo), "DOC-MISSING", rel)

        repo_empty = self._build_valid_repo()
        (repo_empty / "docs" / "overlay-and-rollback.md").write_text("   \n", encoding="utf-8")
        self._assert_has_finding(
            docs.check(repo_empty), "DOC-MISSING", "docs/overlay-and-rollback.md"
        )

    def test_adr_count_and_section_mutations(self) -> None:
        repo_missing_adr = self._build_valid_repo()
        (repo_missing_adr / "docs" / "adr" / "ADR-007-shadow-mode-rollback.md").unlink()
        self._assert_has_finding(docs.check(repo_missing_adr), "DOC-ADR-COUNT", "docs/adr")

        repo_dup_adr = self._build_valid_repo()
        dup_path = "docs/adr/ADR-007-extra-copy.md"
        shutil.copy2(
            repo_dup_adr / "docs" / "adr" / "ADR-007-shadow-mode-rollback.md",
            repo_dup_adr / dup_path,
        )
        self._assert_has_finding(docs.check(repo_dup_adr), "DOC-ADR-COUNT", dup_path)

        repo_bad_name = self._build_valid_repo()
        bad_adr = "docs/adr/ADR-011-out-of-range.md"
        shutil.copy2(
            repo_bad_name / "docs" / "adr" / "ADR-001-layered-architecture.md",
            repo_bad_name / bad_adr,
        )
        self._assert_has_finding(docs.check(repo_bad_name), "DOC-ADR-COUNT", bad_adr)

        adr1_rel = "docs/adr/ADR-001-layered-architecture.md"
        for section in ("狀態", "背景", "決策", "後果", "替代方案"):
            with self.subTest(missing_section=section):
                repo_sec = self._build_valid_repo()
                adr1 = repo_sec / adr1_rel
                original = adr1.read_text(encoding="utf-8")
                adr1.write_text(original.replace(f"## {section}", "## 移除章節"), encoding="utf-8")
                self._assert_has_finding(docs.check(repo_sec), "DOC-ADR-SECTION", adr1_rel)

        repo_empty_sec = self._build_valid_repo()
        adr3_rel = "docs/adr/ADR-003-pure-search-control.md"
        (repo_empty_sec / adr3_rel).write_text(
            "# ADR-003\n\n## 狀態\n已核准\n\n## 背景\n背景內容\n\n## 決策\n\n## 後果\n後果內容\n\n## 替代方案\n替代內容\n",
            encoding="utf-8",
        )
        self._assert_has_finding(docs.check(repo_empty_sec), "DOC-ADR-SECTION", adr3_rel)

    def test_glossary_mutations_emit_doc_glossary(self) -> None:
        mutations = (
            ("remove_en", "Backpropagation"),
            ("remove_zh", "動態剪枝"),
            ("remove_concrete", "laya-multilingual"),
            ("invalid_concrete_suffix", "kev-4b"),
            ("remove_abstract", self._abstract_term()),
        )
        for label, needle in mutations:
            with self.subTest(mutation=label):
                repo = self._build_valid_repo()
                glossary = repo / "docs" / "glossary.md"
                text = glossary.read_text(encoding="utf-8")
                replacement = "kev-4b-invalid" if label == "invalid_concrete_suffix" else "REMOVED_ITEM"
                glossary.write_text(text.replace(needle, replacement), encoding="utf-8")
                self._assert_has_finding(docs.check(repo), "DOC-GLOSSARY", "docs/glossary.md")

        # Swapping Chinese labels between two canonical rows must fail row-pairing check.
        repo_swap = self._build_valid_repo()
        glossary_swap = repo_swap / "docs" / "glossary.md"
        swap_text = glossary_swap.read_text(encoding="utf-8")
        swap_text = (
            swap_text.replace("決策引擎", "__TMP_ZH__")
            .replace("搜尋樹", "決策引擎")
            .replace("__TMP_ZH__", "搜尋樹")
        )
        glossary_swap.write_text(swap_text, encoding="utf-8")
        self._assert_has_finding(docs.check(repo_swap), "DOC-GLOSSARY", "docs/glossary.md")

        # Valid model mapping formats (1-row table, 3-row abstract table, dedicated concrete table under intro) must all pass.
        for valid_map_case, valid_map_sec in (
            (
                "single_row_table",
                f"## 模型映射\n| 抽象概念 | 實體模型 |\n|---|---|\n| {self._abstract_term()} | kev-0.8b, kev-4b, laya-multilingual |\n",
            ),
            (
                "three_row_jev_table",
                f"## 模型映射\n| 抽象概念 | 實體模型 |\n|---|---|\n| {self._abstract_term()} | kev-0.8b |\n| {self._abstract_term()} | kev-4b |\n| {self._abstract_term()} | laya-multilingual |\n",
            ),
            (
                "dedicated_concrete_table_under_jev_intro",
                f"## 模型映射\n{self._abstract_term()} 作為 System 1 抽象概念，對應以下實體模型：\n| 實體模型 | 說明 |\n|---|---|\n| kev-0.8b | 輕量 |\n| kev-4b | 標準 |\n| laya-multilingual | 多語 |\n",
            ),
        ):
            with self.subTest(valid_glossary_mapping=valid_map_case):
                repo_gm_ok = self._build_valid_repo()
                g_ok = repo_gm_ok / "docs" / "glossary.md"
                orig_g_ok = g_ok.read_text(encoding="utf-8")
                old_sec = (
                    "## 模型映射\n"
                    f"- 抽象概念：{self._abstract_term()}\n"
                    f"- 實體模型：{', '.join(self.terms_data['model_mapping']['concrete'])}\n"
                )
                self.assertIn(old_sec, orig_g_ok)
                mut_g_ok = orig_g_ok.replace(old_sec, valid_map_sec)
                self.assertNotEqual(mut_g_ok, orig_g_ok)
                g_ok.write_text(mut_g_ok, encoding="utf-8")
                self.assertEqual(docs.check(repo_gm_ok), [])

        # Exclusively mapping only one concrete model, excluding, separating, or assigning models to another concept must fail.
        for bad_mapping_case, bad_mapping_section in (
            (
                "exclude_two_models",
                f"## 模型映射\n{self._abstract_term()} 僅對應 kev-0.8b。kev-4b、laya-multilingual 不屬於此映射。\n",
            ),
            (
                "only_one_model_others_in_unrelated_section",
                f"## 模型映射\n- 抽象概念：{self._abstract_term()}\n- 實體模型：kev-0.8b\n\n## 其他附註\n提及 kev-4b 與 laya-multilingual。\n",
            ),
            (
                "table_assigning_two_models_to_other_ai",
                f"## 模型映射\n| 抽象模型 | 實體模型 |\n|---|---|\n| {self._abstract_term()} | kev-0.8b |\n| Other AI | kev-4b, laya-multilingual |\n",
            ),
            (
                "table_assigning_two_models_to_foosystem",
                f"## 模型映射\n| 抽象模型 | 實體模型 |\n|---|---|\n| {self._abstract_term()} | kev-0.8b |\n| FooSystem | kev-4b, laya-multilingual |\n",
            ),
            (
                "two_sentences_in_same_section_other_ai",
                f"## 模型映射\n{self._abstract_term()} 對應 kev-0.8b。Other AI 對應 kev-4b、laya-multilingual。\n",
            ),
            (
                "single_sentence_competing_subject_foosystem",
                f"## 模型映射\n{self._abstract_term()} 對應 kev-0.8b，而 FooSystem 對應 kev-4b、laya-multilingual。\n",
            ),
        ):
            with self.subTest(glossary_mapping=bad_mapping_case):
                repo_excl = self._build_valid_repo()
                g_excl = repo_excl / "docs" / "glossary.md"
                orig_g = g_excl.read_text(encoding="utf-8")
                old_sec = (
                    "## 模型映射\n"
                    f"- 抽象概念：{self._abstract_term()}\n"
                    f"- 實體模型：{', '.join(self.terms_data['model_mapping']['concrete'])}\n"
                )
                self.assertIn(old_sec, orig_g)
                mut_g = orig_g.replace(old_sec, bad_mapping_section)
                self.assertNotEqual(mut_g, orig_g)
                g_excl.write_text(mut_g, encoding="utf-8")
                self._assert_has_finding(docs.check(repo_excl), "DOC-GLOSSARY", "docs/glossary.md")

    def test_l1_and_l4_and_arch_content_mutations(self) -> None:
        arch_replacements: Tuple[Tuple[str, str, str], ...] = (
            ("無狀態文字快照", "OMITTED", "remove_stateless_snapshot"),
            ("無狀態文字快照", "無狀態二進位快照", "binary_stateless_snapshot"),
            ("無狀態文字快照", "不採用無狀態文字快照", "negate_stateless_snapshot"),
            ("無狀態文字快照", "無狀態文字快照，但依賴模型跨請求隱式狀態", "contradict_stateless_implicit_state"),
            ("規則完整注入", "OMITTED", "remove_full_rules"),
            ("領域規則", "排版規則", "unrelated_formatting_rules_instead_of_domain_rules"),
            (
                "每次呼叫前將領域規則完整注入快照。",
                "每次呼叫前將排版規則完整注入快照，並參考領域規則。",
                "formatting_rules_injected_with_separate_domain_rules_mention",
            ),
            ("每次呼叫前將領域規則完整注入快照", "僅首次呼叫前將領域規則完整注入快照", "first_call_only_rules_injection"),
            ("每次呼叫前將領域規則完整注入快照", "每次呼叫後將領域規則完整注入快照", "post_call_rules_injection"),
            ("每次呼叫前將領域規則完整注入快照", "每輪僅在第一個請求前將領域規則完整注入快照", "per_round_first_request_only_injection"),
            ("每次呼叫前將領域規則完整注入快照", "每次呼叫前將領域規則完整注入快照，不含約束條件與檢索資料", "exclude_constraints_and_retrieval"),
            ("每次呼叫前將領域規則完整注入快照。", "每次呼叫前將領域規則完整注入快照，但約束條件與檢索資料一律忽略。", "ignore_constraints_and_retrieval"),
            ("將領域規則完整注入", "不將領域規則完整注入", "negate_full_rules"),
            ("每次呼叫前將領域規則完整注入快照", "領域規則不得完整注入快照", "mid_negate_full_rules"),
            ("- L1 Context Assembler：State Builder 產生無狀態文字快照，每次呼叫前將領域規則完整注入快照。", "<!--\n- L1 Context Assembler：State Builder 產生無狀態文字快照，每次呼叫前將領域規則完整注入快照。\n-->", "html_comment_hide_l1"),
            ("- L2 Decision Engine：純演算法控制搜尋樹。", "<!--\n- L2 Decision Engine：純演算法控制搜尋樹。\n-->", "html_comment_hide_l2"),
            ("- L4 Trajectory Logger：紀錄 Chosen 與 Rejected 分支，供 Expert Iteration 與 DPO 使用。", "<!--\n- L4 Trajectory Logger：紀錄 Chosen 與 Rejected 分支，供 Expert Iteration 與 DPO 使用。\n-->", "html_comment_hide_l4"),
            ("- L2 Decision Engine：純演算法控制搜尋樹。\n", "", "delete_l2_prose_with_diagram_present"),
            ("- L3 雙系統推論層：System 2 與 System 1 非同步平行評估。\n", "", "delete_l3_prose_with_diagram_present"),
            ("Trajectory Logger", "OMITTED", "remove_trajectory_logger"),
            ("Expert Iteration", "OMITTED", "remove_expert_iteration"),
            ("DPO", "OMITTED", "remove_dpo"),
            ("紀錄 Chosen 與 Rejected 分支", "只紀錄 Chosen，不紀錄 Rejected", "negate_rejected_with_diagram_present"),
            ("紀錄 Chosen 與 Rejected 分支", "只紀錄 Chosen 或 Rejected 其中一個分支", "disjunctive_single_branch_record"),
            ("供 Expert Iteration 與 DPO 使用", "僅供 Expert Iteration 使用。DPO 使用其他資料進行訓練", "split_dual_use_other_data"),
            ("供 Expert Iteration 與 DPO 使用", "供 Expert Iteration 或 DPO 擇一使用", "disjunctive_either_or_dual_use"),
            ("供 Expert Iteration 與 DPO 使用。", "供 Expert Iteration 與 DPO 使用。DPO 將不同父節點的 Chosen 與 Rejected 配對。", "wrong_dpo_different_parent_pairing"),
            ("供 Expert Iteration 與 DPO 使用", "禁止用於 Expert Iteration 與 DPO", "negate_dual_use"),
            ("供 Expert Iteration 與 DPO 使用", "Expert Iteration 與 DPO 均不得使用這些分支", "post_negate_dual_use"),
            ("供 Expert Iteration 與 DPO 使用", "供 Expert Iteration，不得用於 DPO", "negate_dpo_only"),
            ("單輪延遲預算 <= 2 秒（2000 ms）", "單輪上限 12 秒，另列連線逾時上限 2 秒", "decoy_2s_conn_timeout"),
            ("<= 2 秒（2000 ms）", "<= 12 秒", "bad_single_round_12s"),
            ("<= 2 秒（2000 ms）", "> 2 秒", "bad_single_round_gt_2s"),
            ("45–60 秒", "160 秒", "bad_30round_160s"),
            ("45–60 秒", "> 60 秒", "bad_30round_gt_60s"),
            ("ECE", "OMITTED", "remove_ece"),
            ("ECE <= 0.05", "ECE > 0.05", "bad_ece_gt_005"),
            ("要求 ECE <= 0.05", "ECE <= 0.05 禁止放行，ECE > 0.05 放行", "inverted_ece_gate_clauses"),
            ("要求 ECE <= 0.05", "要求 ECE <= 0.05 即自動放行流量", "shadow_auto_release_traffic_violation"),
            ("要求 ECE <= 0.05。", "要求 ECE <= 0.05。達標後自動放行流量。", "shadow_auto_release_next_sentence"),
            (
                "要求 ECE <= 0.05。",
                "要求 ECE <= 0.05。達標後自動放行流量並停用降級策略。",
                "shadow_auto_release_masked_by_degradation_keyword",
            ),
            (
                "要求 ECE <= 0.05。",
                "要求 ECE <= 0.05。通過校準後停用降級策略，並自動切換。",
                "shadow_auto_switch_after_degradation_clause",
            ),
            (
                "Shadow Mode 校準閘門要求 ECE <= 0.05。",
                "Shadow Mode 不設放行閘門。",
                "shadow_cancel_release_gate",
            ),
            (
                "Shadow Mode 校準閘門要求 ECE <= 0.05。",
                "Shadow Mode 不設放行閘門。離線報表統計 ECE <= 0.05。",
                "shadow_cancel_gate_decoy_offline_ece",
            ),
            (
                "Shadow Mode 校準閘門要求 ECE <= 0.05。",
                "離線報表統計 ECE <= 0.05。",
                "unrelated_offline_ece_without_shadow_gate",
            ),
            (
                "Shadow Mode 校準閘門要求 ECE <= 0.05。",
                "Shadow Mode 校準閘門要求 ECE <= 0.05。Shadow Mode 下 `enables_l1_traffic=true`。",
                "shadow_mode_enables_l1_traffic_true",
            ),
            (
                "Shadow Mode 校準閘門要求 ECE <= 0.05。",
                "Shadow Mode 校準閘門要求 ECE <= 0.05。Shadow Mode 下 `decision_applied=true`。",
                "shadow_mode_decision_applied_true",
            ),
            (
                "Shadow Mode 校準閘門要求 ECE <= 0.05。",
                "Shadow Mode 校準閘門要求 ECE <= 0.05。Shadow Mode 下 `finding_c_permitted=true`。",
                "shadow_mode_finding_c_permitted_true",
            ),
            (
                "Shadow Mode 校準閘門要求 ECE <= 0.05。",
                "Shadow Mode 校準閘門要求 ECE <= 0.05。Shadow Mode 下 `shadow_only=false`。",
                "shadow_mode_shadow_only_false",
            ),
            (
                "Shadow Mode 校準閘門要求 ECE <= 0.05。",
                "Shadow Mode 校準閘門要求 ECE <= 0.05。達標後在 Shadow Mode 下立即放行全部正式流量。",
                "shadow_mode_immediate_traffic_release_in_shadow",
            ),
            (
                "Shadow Mode 校準閘門要求 ECE <= 0.05。",
                "Shadow Mode 校準閘門要求 ECE <= 0.05。Shadow Mode 下，放行全部正式流量。",
                "shadow_mode_comma_separated_traffic_release",
            ),
            (
                "Shadow Mode 校準閘門要求 ECE <= 0.05。",
                "Shadow Mode 校準閘門要求 ECE <= 0.05。Shadow Mode：`enables_l1_traffic=true`。",
                "shadow_mode_colon_enables_l1_traffic_true",
            ),
            (
                "Shadow Mode 校準閘門要求 ECE <= 0.05。",
                'Shadow Mode 校準閘門要求 ECE <= 0.05。Shadow Mode 下 `"enables_l1_traffic": true`。',
                "shadow_mode_json_quoted_enables_l1_traffic_true",
            ),
            ("KEVH_L1_ENABLED=0", "OMITTED", "remove_rollback_env"),
            ("KEVH_L1_ENABLED=0", "KEVH_L1_ENABLED=01", "bad_rollback_env_01"),
            ("設定 `KEVH_L1_ENABLED=0` 於 5 秒內生效", "設定 `KEVH_L1_ENABLED=0` 回滾 15 秒生效，另列健康檢查於 5 秒內完成", "decoy_5s_healthcheck"),
            ("5 秒內", "15 秒內", "bad_rollback_15s"),
            ("5 秒內", "> 5 秒", "bad_rollback_gt_5s"),
            (".private/", "OMITTED", "remove_private_dir"),
            (
                "`.private/` 目錄由 `KEV_HARNESS_PRIVATE_DIR` 指定",
                "禁止使用 `.private/` 與 `KEV_HARNESS_PRIVATE_DIR`",
                "negate_private_dir_and_env",
            ),
            ("Heuristic Rules", "OMITTED", "remove_heuristic"),
            (
                "支援 `Heuristic Rules` 與本地端輕量模型",
                "不支援 `Heuristic Rules` 與本地端輕量模型",
                "not_support_fallback_strategies",
            ),
            (
                "支援 `Heuristic Rules` 與本地端輕量模型",
                "禁止使用 `Heuristic Rules` 與本地端輕量模型",
                "forbid_fallback_strategies",
            ),
            (
                "支援 `Heuristic Rules` 與本地端輕量模型",
                "已移除 `Heuristic Rules` 與本地端輕量模型",
                "removed_fallback_strategies",
            ),
            (
                "支援 `Heuristic Rules` 與本地端輕量模型",
                "不提供 `Heuristic Rules` 與本地端輕量模型",
                "not_provide_fallback_strategies",
            ),
            (
                "支援 `Heuristic Rules` 與本地端輕量模型",
                "尚未支援 `Heuristic Rules` 與本地端輕量模型",
                "not_yet_supported_fallback_strategies",
            ),
            (
                "支援 `Heuristic Rules` 與本地端輕量模型",
                "未支援 `Heuristic Rules` 與本地端輕量模型",
                "unsupported_wei_fallback_strategies",
            ),
            (
                "支援 `Heuristic Rules` 與本地端輕量模型",
                "`Heuristic Rules` 與本地端輕量模型",
                "bare_noun_heading_without_adoption_verb",
            ),
            ("KevClient", "OMITTED", "remove_kevclient"),
            (
                "透過 `KevClient` 與 `answers[qid]` 轉換",
                "禁止使用 `KevClient` 與 `answers[qid]` 轉換",
                "forbid_kevclient",
            ),
        )
        for old, new, label in arch_replacements:
            with self.subTest(file="docs/architecture.md", case=label):
                repo = self._build_valid_repo()
                target = repo / "docs/architecture.md"
                text = target.read_text(encoding="utf-8")
                self.assertIn(old, text)
                target.write_text(text.replace(old, new, 1), encoding="utf-8")
                self._assert_has_finding(
                    docs.check(repo), "DOC-ARCH-CONTENT", "docs/architecture.md"
                )

        # Valid Chinese upper-bound phrasings ("不超過") must pass without false positive.
        repo_zh_upper = self._build_valid_repo()
        arch_upper = repo_zh_upper / "docs/architecture.md"
        arch_upper.write_text(
            arch_upper.read_text(encoding="utf-8")
            .replace("<= 2 秒（2000 ms）", "不超過 2 秒")
            .replace("45–60 秒", "不超過 60 秒")
            .replace("ECE <= 0.05", "ECE 不超過 0.05")
            .replace("於 5 秒內生效", "不超過 5 秒生效"),
            encoding="utf-8",
        )
        self.assertEqual(docs.check(repo_zh_upper), [])

        # Appending valid private-isolation public-write prohibition on Chosen/Rejected must pass.
        repo_pub_ban_ok = self._build_valid_repo()
        arch_pub_ban = repo_pub_ban_ok / "docs/architecture.md"
        arch_pub_ban.write_text(
            arch_pub_ban.read_text(encoding="utf-8").replace(
                "供 Expert Iteration 與 DPO 使用。",
                "供 Expert Iteration 與 DPO 使用。禁止將 Chosen 與 Rejected 寫入公開目錄。",
            ),
            encoding="utf-8",
        )
        self.assertEqual(docs.check(repo_pub_ban_ok), [])

        # Valid Shadow Mode phrasings (including comma-separated prohibition, JSON false flags, and manual promotion to active) must pass.
        for valid_ece_phrase in (
            "要求 ECE <= 0.05 且不得自動放行流量",
            "要求 ECE <= 0.05，否則禁止放行",
            "要求 ECE <= 0.05。Shadow Mode 下，禁止放行全部正式流量",
            '要求 ECE <= 0.05。Shadow Mode 下 `"enables_l1_traffic": false`',
            "要求 ECE <= 0.05；Shadow Mode 下固定 `shadow_only=true`、`enables_l1_traffic=false`、`decision_applied=false`、`finding_c_permitted=false`，經人工確認切換至 `active` 模式後方可放行正式流量",
        ):
            with self.subTest(valid_ece=valid_ece_phrase):
                repo_ece_ok = self._build_valid_repo()
                arch_ece = repo_ece_ok / "docs/architecture.md"
                arch_ece.write_text(
                    arch_ece.read_text(encoding="utf-8").replace(
                        "要求 ECE <= 0.05", valid_ece_phrase
                    ),
                    encoding="utf-8",
                )
                self.assertEqual(docs.check(repo_ece_ok), [])

        # Paired Shadow JSON fenced-block key-order invariance tests:
        # 1) Valid Shadow JSON config block must PASS.
        repo_shadow_json_ok = self._build_valid_repo()
        arch_sj_ok = repo_shadow_json_ok / "docs/architecture.md"
        arch_sj_ok.write_text(
            arch_sj_ok.read_text(encoding="utf-8")
            + '\n```json\n{"mode":"shadow","shadow_only":true,"decision_applied":false,"finding_c_permitted":false,"calibration_gate":{"ece_max":0.05},"enables_l1_traffic":false}\n```\n',
            encoding="utf-8",
        )
        self.assertEqual(docs.check(repo_shadow_json_ok), [])

        # 2) Invalid enables_l1_traffic=true both BEFORE and AFTER nested calibration_gate must FAIL.
        for order_case, bad_shadow_json in (
            (
                "flag_before_nested_calibration_gate",
                '{"mode":"shadow","shadow_only":true,"decision_applied":false,"finding_c_permitted":false,"enables_l1_traffic":true,"calibration_gate":{"ece_max":0.05}}',
            ),
            (
                "flag_after_nested_calibration_gate",
                '{"mode":"shadow","shadow_only":true,"decision_applied":false,"finding_c_permitted":false,"calibration_gate":{"ece_max":0.05},"enables_l1_traffic":true}',
            ),
        ):
            with self.subTest(shadow_json_order=order_case):
                repo_sj_bad = self._build_valid_repo()
                arch_sj_bad = repo_sj_bad / "docs/architecture.md"
                arch_sj_bad.write_text(
                    arch_sj_bad.read_text(encoding="utf-8")
                    + f"\n```json\n{bad_shadow_json}\n```\n",
                    encoding="utf-8",
                )
                self._assert_has_finding(
                    docs.check(repo_sj_bad), "DOC-ARCH-CONTENT", "docs/architecture.md"
                )

        # Valid L1 full-context phrasings (including "不得忽略..."), automatic fallback phrasings, and DPO cross-parent ban must all pass.
        for valid_l1_inject_phrase, valid_fallback_phrase in (
            (
                "每次呼叫前完整注入領域規則、約束條件與檢索資料。",
                "降級策略：System 1 逾時時自動切換至 `Heuristic Rules` 或本地端輕量模型。",
            ),
            (
                "每次呼叫前完整注入領域規則，且不得忽略約束條件與檢索資料。",
                "降級策略：System 1 故障時自動降級為 Heuristic Rules 或本地端輕量模型。",
            ),
        ):
            with self.subTest(valid_l1=valid_l1_inject_phrase):
                repo_pos_extras = self._build_valid_repo()
                arch_pos_extras = repo_pos_extras / "docs/architecture.md"
                orig_arch_pos = arch_pos_extras.read_text(encoding="utf-8")
                mut_arch_pos = (
                    orig_arch_pos.replace(
                        "每次呼叫前將領域規則完整注入快照。",
                        valid_l1_inject_phrase,
                    )
                    .replace(
                        "降級策略：支援 `Heuristic Rules` 與本地端輕量模型。",
                        valid_fallback_phrase,
                    )
                    .replace(
                        "供 Expert Iteration 與 DPO 使用。",
                        "供 Expert Iteration 與 DPO 使用。DPO 禁止跨父節點配對。",
                    )
                    .replace(
                        "紀錄 Chosen 與 Rejected 分支",
                        "結構化紀錄 `Chosen`／`Rejected` 分支",
                    )
                    .replace(
                        "無狀態文字快照，",
                        "無狀態文字快照，不依賴模型跨請求隱式狀態，",
                    )
                )
                self.assertNotEqual(mut_arch_pos, orig_arch_pos)
                arch_pos_extras.write_text(mut_arch_pos, encoding="utf-8")
                self.assertEqual(docs.check(repo_pos_extras), [])

        # ADR-008 valid synthetic-only public_sample phrasings must pass.
        for valid_synth_sentence in (
            "僅人工去識別化的合成範例可以寫入 `public_sample`。",
            "`public_sample` 僅供人工去識別化的合成範例。",
            "當 `.private/` 不可用時採 fail-closed 並拒絕寫入 `public_sample`；僅限人工去識別化的合成範例可寫入 `public_sample`。",
        ):
            with self.subTest(valid_adr8_synthetic=valid_synth_sentence):
                repo_adr8_synth_ok = self._build_valid_repo()
                t_adr8_ok = repo_adr8_synth_ok / "docs/adr/ADR-008-trajectory-local-overlay.md"
                orig_adr8_ok = t_adr8_ok.read_text(encoding="utf-8")
                mut_adr8_ok = orig_adr8_ok.replace(
                    "禁止降級寫入 `public_sample`。",
                    f"禁止降級寫入 `public_sample`。{valid_synth_sentence}",
                )
                self.assertNotEqual(mut_adr8_ok, orig_adr8_ok)
                t_adr8_ok.write_text(mut_adr8_ok, encoding="utf-8")
                self.assertEqual(docs.check(repo_adr8_synth_ok), [])

        # ADR-008 negating fail-closed, using fail-open on private unavailable, binding fail-closed only when available,
        # writing real trajectories to public directory when unavailable, double-negating public_sample ban,
        # non-exclusive "不僅...合成範例可以寫入 public_sample", disjunctive single-branch recording, or disjunctive purpose must fail.
        for old_adr8, new_adr8, adr8_case in (
            ("不可用時採 fail-closed", "不可用時不採 fail-closed", "negated_fail_closed"),
            ("不可用時採 fail-closed", "可用時採 fail-closed", "fail_closed_only_when_available"),
            ("不可用時採 fail-closed", "不可用時將真實軌跡寫入公開目錄，僅在可用時採 fail-closed", "public_write_when_unavail_and_avail_fail_closed"),
            ("不可用時採 fail-closed", "不可用時採 fail-open，其他錯誤採 fail-closed", "fail_open_on_private_unavail"),
            ("紀錄 Chosen 與 Rejected 分支", "只紀錄 Chosen 或 Rejected 其中一個分支", "adr8_disjunctive_branch_record"),
            ("禁止降級寫入 `public_sample`", "禁止拒絕寫入 `public_sample`", "double_negation_public_sample"),
            (
                "禁止降級寫入 `public_sample`。",
                "禁止降級寫入 `public_sample`。不僅人工去識別化的合成範例可以寫入 `public_sample`。",
                "non_exclusive_not_only_synthetic_public_sample",
            ),
            (
                "禁止降級寫入 `public_sample`。",
                "禁止降級寫入 `public_sample`。真實軌跡與合成範例可以寫入 `public_sample`。",
                "real_and_synthetic_public_sample_write",
            ),
            (
                "禁止降級寫入 `public_sample`。",
                "禁止降級寫入 `public_sample`。僅未經人工去識別化的合成範例可以寫入 `public_sample`。",
                "undeidentified_not_manually_synthetic_public_sample_write",
            ),
            (
                "禁止降級寫入 `public_sample`。",
                "禁止降級寫入 `public_sample`。僅未去識別化的合成範例可以寫入 `public_sample`。",
                "undeidentified_synthetic_public_sample_write",
            ),
            (
                "禁止降級寫入 `public_sample`。",
                "禁止降級寫入 `public_sample`。`public_sample` 僅供真實軌跡。",
                "public_sample_purpose_real_trajectories",
            ),
            (
                "禁止降級寫入 `public_sample`。",
                "禁止降級寫入 `public_sample`。`public_sample` 僅供未經人工去識別化的合成範例。",
                "public_sample_purpose_undeidentified_synthetic",
            ),
            ("同時供 Expert Iteration 與 DPO 雙用途", "供 Expert Iteration 或 DPO 擇一使用", "adr8_disjunctive_purpose"),
        ):
            with self.subTest(adr8_mutation=adr8_case):
                repo_adr8_bad = self._build_valid_repo()
                t_adr8 = repo_adr8_bad / "docs/adr/ADR-008-trajectory-local-overlay.md"
                orig_adr8 = t_adr8.read_text(encoding="utf-8")
                self.assertIn(old_adr8, orig_adr8)
                mut_adr8 = orig_adr8.replace(old_adr8, new_adr8)
                self.assertNotEqual(mut_adr8, orig_adr8)
                t_adr8.write_text(mut_adr8, encoding="utf-8")
                self._assert_has_finding(
                    docs.check(repo_adr8_bad),
                    "DOC-ARCH-CONTENT",
                    "docs/adr/ADR-008-trajectory-local-overlay.md",
                )

        # ADR-008 permitting fallback write to public_sample must fail.
        repo_adr8_allow = self._build_valid_repo()
        adr8_allow_target = repo_adr8_allow / "docs/adr/ADR-008-trajectory-local-overlay.md"
        adr8_allow_target.write_text(
            adr8_allow_target.read_text(encoding="utf-8").replace(
                "禁止降級寫入 `public_sample`",
                "允許降級寫入 `public_sample`",
            ),
            encoding="utf-8",
        )
        self._assert_has_finding(
            docs.check(repo_adr8_allow),
            "DOC-ARCH-CONTENT",
            "docs/adr/ADR-008-trajectory-local-overlay.md",
        )

        adr2_rel = "docs/adr/ADR-002-dual-system-naming.md"
        adr2_replacements = (
            ("無狀態文字快照", "OMITTED"),
            ("無狀態文字快照", "不採用無狀態文字快照"),
            ("規則完整注入", "OMITTED"),
            ("將領域規則完整注入", "不將領域規則完整注入"),
        )
        for old, new in adr2_replacements:
            with self.subTest(file=adr2_rel, old=old, new=new):
                repo = self._build_valid_repo()
                target = repo / adr2_rel
                orig_t = target.read_text(encoding="utf-8")
                self.assertIn(old, orig_t)
                mut_t = orig_t.replace(old, new)
                self.assertNotEqual(mut_t, orig_t)
                target.write_text(mut_t, encoding="utf-8")
                self._assert_has_finding(docs.check(repo), "DOC-ARCH-CONTENT", adr2_rel)

        adr8_rel = "docs/adr/ADR-008-trajectory-local-overlay.md"
        # Paired ADR Decision vs Rejected-Alternatives equivalence test:
        # 1) Keeping valid Decision and mentioning rejected fail-open/public_sample in Alternatives must PASS.
        repo_adr_alt_ok = self._build_valid_repo()
        adr8_alt_ok = repo_adr_alt_ok / adr8_rel
        orig_adr8_alt = adr8_alt_ok.read_text(encoding="utf-8")
        mut_adr8_alt = orig_adr8_alt.replace(
            "## 替代方案\n人工檢查（已否決）。",
            "## 替代方案\n私密目錄不可用時採 fail-open 並將真實軌跡降級寫入 `public_sample`（已否決）。",
        )
        self.assertNotEqual(mut_adr8_alt, orig_adr8_alt)
        adr8_alt_ok.write_text(mut_adr8_alt, encoding="utf-8")
        self.assertEqual(docs.check(repo_adr_alt_ok), [])

        # 2) Moving required clauses out of Decision into Rejected Alternatives in ADR-002 or ADR-008 must FAIL.
        for adr_rel_move in (adr2_rel, adr8_rel):
            with self.subTest(rejected_alt_masquerading_as_decision=adr_rel_move):
                repo_move = self._build_valid_repo()
                t_move = repo_move / adr_rel_move
                raw_move = t_move.read_text(encoding="utf-8")
                dec_marker = "## 決策\n"
                cons_marker = "\n\n## 後果\n"
                alt_marker = "## 替代方案\n人工檢查（已否決）。"
                self.assertIn(dec_marker, raw_move)
                self.assertIn(cons_marker, raw_move)
                self.assertIn(alt_marker, raw_move)
                dec_start = raw_move.index(dec_marker) + len(dec_marker)
                dec_end = raw_move.index(cons_marker)
                dec_body = raw_move[dec_start:dec_end]
                moved_text = (
                    raw_move[:dec_start]
                    + "本案不採用下列替代方案。"
                    + raw_move[dec_end:].replace(
                        alt_marker,
                        f"## 替代方案\n{dec_body}（已否決）。",
                    )
                )
                self.assertNotEqual(moved_text, raw_move)
                t_move.write_text(moved_text, encoding="utf-8")
                self._assert_has_finding(docs.check(repo_move), "DOC-ARCH-CONTENT", adr_rel_move)

        # 3) Paired Decision subheading tests:
        #    - Placing required clauses ONLY inside `### 已否決方案` under `## 決策` must FAIL.
        #    - Placing rejected option under `### 已否決方案` AND adopted clauses under `### 正式採用方案` must PASS.
        for adr_rel_sub in (adr2_rel, adr8_rel):
            with self.subTest(rejected_subheading_inside_decision_fails=adr_rel_sub):
                repo_sub_bad = self._build_valid_repo()
                t_sub_bad = repo_sub_bad / adr_rel_sub
                raw_sub = t_sub_bad.read_text(encoding="utf-8")
                dec_marker = "## 決策\n"
                cons_marker = "\n\n## 後果\n"
                dec_start = raw_sub.index(dec_marker) + len(dec_marker)
                dec_end = raw_sub.index(cons_marker)
                dec_body = raw_sub[dec_start:dec_end]
                sub_bad_text = (
                    raw_sub[:dec_start]
                    + "採用人工檢查。\n\n### 已否決方案\n"
                    + dec_body
                    + raw_sub[dec_end:]
                )
                self.assertNotEqual(sub_bad_text, raw_sub)
                t_sub_bad.write_text(sub_bad_text, encoding="utf-8")
                self._assert_has_finding(
                    docs.check(repo_sub_bad), "DOC-ARCH-CONTENT", adr_rel_sub
                )

            with self.subTest(adopted_subheading_after_rejected_subheading_passes=adr_rel_sub):
                repo_sub_ok = self._build_valid_repo()
                t_sub_ok = repo_sub_ok / adr_rel_sub
                raw_sub = t_sub_ok.read_text(encoding="utf-8")
                dec_marker = "## 決策\n"
                cons_marker = "\n\n## 後果\n"
                dec_start = raw_sub.index(dec_marker) + len(dec_marker)
                dec_end = raw_sub.index(cons_marker)
                dec_body = raw_sub[dec_start:dec_end]
                sub_ok_text = (
                    raw_sub[:dec_start]
                    + "### 已否決方案\n採 fail-open 與跨請求隱式狀態。\n\n### 正式採用方案\n"
                    + dec_body
                    + raw_sub[dec_end:]
                )
                self.assertNotEqual(sub_ok_text, raw_sub)
                t_sub_ok.write_text(sub_ok_text, encoding="utf-8")
                self.assertEqual(docs.check(repo_sub_ok), [])

        for needle in ("Expert Iteration", "DPO", "fail-closed", "Chosen", "Rejected"):
            with self.subTest(file=adr8_rel, remove=needle):
                repo = self._build_valid_repo()
                target = repo / adr8_rel
                orig_t = target.read_text(encoding="utf-8")
                self.assertIn(needle, orig_t)
                mut_t = orig_t.replace(needle, "OMITTED")
                self.assertNotEqual(mut_t, orig_t)
                target.write_text(mut_t, encoding="utf-8")
                self._assert_has_finding(docs.check(repo), "DOC-ARCH-CONTENT", adr8_rel)

        with self.subTest(file=adr8_rel, remove="Trajectory Store/Logger"):
            repo = self._build_valid_repo()
            target = repo / adr8_rel
            target.write_text(
                target.read_text(encoding="utf-8")
                .replace("Trajectory Store", "OMITTED")
                .replace("Trajectory Logger", "OMITTED"),
                encoding="utf-8",
            )
            self._assert_has_finding(docs.check(repo), "DOC-ARCH-CONTENT", adr8_rel)

        with self.subTest(file=adr8_rel, remove="private_overlay_policy"):
            repo = self._build_valid_repo()
            target = repo / adr8_rel
            target.write_text(
                target.read_text(encoding="utf-8")
                .replace(".private/", "OMITTED")
                .replace("KEV_HARNESS_PRIVATE_DIR", "OMITTED")
                .replace("public_sample", "OMITTED"),
                encoding="utf-8",
            )
            self._assert_has_finding(docs.check(repo), "DOC-ARCH-CONTENT", adr8_rel)

        # ADR-008 stub lacking Trajectory Store/Logger, Chosen/Rejected, and private/public_sample policy must fail.
        repo_adr8_stub = self._build_valid_repo()
        adr8_target = repo_adr8_stub / adr8_rel
        adr8_target.write_text(
            "# ADR-008: trajectory-local-overlay\n\n"
            "## 狀態\n已核准\n\n"
            "## 背景\n建立軌跡策略。\n\n"
            "## 決策\nExpert Iteration 與 DPO，fail-closed。\n\n"
            "## 後果\n保留一致。\n\n"
            "## 替代方案\n無。\n",
            encoding="utf-8",
        )
        self._assert_has_finding(docs.check(repo_adr8_stub), "DOC-ARCH-CONTENT", adr8_rel)

        # ADR-008 negating Expert Iteration & DPO must fail.
        repo_adr8_neg = self._build_valid_repo()
        adr8_neg_target = repo_adr8_neg / adr8_rel
        adr8_neg_target.write_text(
            adr8_neg_target.read_text(encoding="utf-8").replace(
                "同時供 Expert Iteration 與 DPO 雙用途",
                "禁止用於 Expert Iteration 與 DPO",
            ),
            encoding="utf-8",
        )
        self._assert_has_finding(docs.check(repo_adr8_neg), "DOC-ARCH-CONTENT", adr8_rel)

    def test_forbidden_synonyms_and_abstract_term_scope(self) -> None:
        repo_zh = self._build_valid_repo()
        arch_path = repo_zh / "docs" / "architecture.md"
        arch_path.write_text(
            arch_path.read_text(encoding="utf-8") + "\n使用策略產生器產出候選。\n",
            encoding="utf-8",
        )
        findings_zh = docs.check(repo_zh)
        self._assert_has_finding(findings_zh, "DOC-SYNONYM", "docs/architecture.md")
        self.assertTrue(any(f.code == "DOC-SYNONYM" and f.line is not None for f in findings_zh))

        repo_en = self._build_valid_repo()
        readme = repo_en / "README.md"
        readme.write_text(
            readme.read_text(encoding="utf-8") + "\nCall quick evaluator for pruning.\n",
            encoding="utf-8",
        )
        findings_en = docs.check(repo_en)
        self._assert_has_finding(findings_en, "DOC-SYNONYM", "README.md")

        for rel in ("features/demo.feature", "schemas/demo.json", "scripts/demo.py"):
            with self.subTest(out_of_scope=rel):
                repo_scope = self._build_valid_repo(init_git=True)
                self._write_text(repo_scope, rel, f"sample {self._abstract_term()} leak\n")
                self._assert_has_finding(docs.check(repo_scope), "DOC-JEVAI-SCOPE", rel)

    def test_markdown_link_checks_and_feature_fixture_exemptions(self) -> None:
        repo = self._build_valid_repo()
        readme = repo / "README.md"
        # Adding fenced code block with broken link must not trigger DOC-LINK.
        readme.write_text(
            readme.read_text(encoding="utf-8")
            + "\n```markdown\n[example](docs/not-real-example.md)\n```\n",
            encoding="utf-8",
        )
        self.assertEqual(docs.check(repo), [])

        bad_targets = (
            "docs/missing.md",
            "schemas/missing.schema.json",
            "file://relative/path.md",
            "/etc/passwd",
            "../../outside.md",
        )
        for target in bad_targets:
            with self.subTest(bad_link=target):
                repo_bad = self._build_valid_repo()
                r = repo_bad / "README.md"
                r.write_text(
                    r.read_text(encoding="utf-8") + f"\n- [Broken]({target})\n",
                    encoding="utf-8",
                )
                self._assert_has_finding(docs.check(repo_bad), "DOC-LINK", "README.md")

        # Reference-style markdown links: valid passes, broken fails, fenced ignored.
        repo_ref_ok = self._build_valid_repo()
        (repo_ref_ok / "README.md").write_text(
            (repo_ref_ok / "README.md").read_text(encoding="utf-8")
            + "\n- [詞彙表][gl]\n\n[gl]: docs/glossary.md\n",
            encoding="utf-8",
        )
        self.assertEqual(docs.check(repo_ref_ok), [])

        repo_ref_bad = self._build_valid_repo()
        (repo_ref_bad / "README.md").write_text(
            (repo_ref_bad / "README.md").read_text(encoding="utf-8")
            + "\n- [x][doc]\n\n[doc]: docs/missing.md\n",
            encoding="utf-8",
        )
        self._assert_has_finding(docs.check(repo_ref_bad), "DOC-LINK", "README.md")

        repo_ref_fenced = self._build_valid_repo()
        (repo_ref_fenced / "README.md").write_text(
            (repo_ref_fenced / "README.md").read_text(encoding="utf-8")
            + "\n```markdown\n[x][doc]\n\n[doc]: docs/missing.md\n```\n",
            encoding="utf-8",
        )
        self.assertEqual(docs.check(repo_ref_fenced), [])

    def test_mermaid_mutations_all_fail_with_doc_mermaid(self) -> None:
        # 1. Valid erDiagram with cardinality braces must not false-positive.
        repo_er = self._build_valid_repo()
        arch_er = repo_er / "docs" / "architecture.md"
        arch_er.write_text(arch_er.read_text(encoding="utf-8") + "\n" + VALID_ER + "\n", encoding="utf-8")
        self.assertEqual(docs.check(repo_er), [])

        # 2. Fewer than 3 diagrams or removing each required kind.
        for kind_block in (VALID_FLOWCHART, VALID_SEQUENCE, VALID_STATE):
            with self.subTest(removed_block=kind_block.splitlines()[1]):
                repo_miss = self._build_valid_repo()
                arch = repo_miss / "docs" / "architecture.md"
                arch.write_text(
                    arch.read_text(encoding="utf-8").replace(kind_block, ""),
                    encoding="utf-8",
                )
                self._assert_has_finding(docs.check(repo_miss), "DOC-MERMAID", "docs/architecture.md")

        # 2b. Replace each required kind with VALID_ER (keeping total count == 3) must still fail.
        for kind_block in (VALID_FLOWCHART, VALID_SEQUENCE, VALID_STATE):
            with self.subTest(replaced_with_er=kind_block.splitlines()[1]):
                repo_sub = self._build_valid_repo()
                arch = repo_sub / "docs" / "architecture.md"
                arch.write_text(
                    arch.read_text(encoding="utf-8").replace(kind_block, VALID_ER),
                    encoding="utf-8",
                )
                self._assert_has_finding(docs.check(repo_sub), "DOC-MERMAID", "docs/architecture.md")

        # Valid survival phrasings (including dual-proposition conjunction and official fields) must pass.
        for valid_surv_hdr in (
            "opt 未觸發終止的存活子節點",
            "opt 未終止",
            "opt 合規且未達標",
            "opt (存活或合規) 且未達標",
            "opt 未觸發早停的存活節點（outcome = continue, early_stop = false）",
            "opt not terminated",
            "opt outcome = continue",
            "opt outcome = continue and early_stop = false",
            "opt early_stop == false",
            "opt viability_probability > viability_fail_threshold and goal_probability < goal_reached_threshold",
        ):
            with self.subTest(valid_survival_header=valid_surv_hdr):
                repo_surv_ok = self._build_valid_repo()
                arch_surv = repo_surv_ok / "docs" / "architecture.md"
                orig_surv = arch_surv.read_text(encoding="utf-8")
                mut_surv = orig_surv.replace("opt Survived nodes", valid_surv_hdr)
                self.assertNotEqual(mut_surv, orig_surv)
                arch_surv.write_text(mut_surv, encoding="utf-8")
                self.assertEqual(docs.check(repo_surv_ok), [])

        # Valid two-stage nested survival blocks (viability outer + goal inner) and alt early_stop / else continue must pass.
        valid_nested_survival_variants: List[Tuple[str, str]] = [
            (
                "nested_symbolic_viability_then_goal_thresholds",
                VALID_SEQUENCE.replace(
                    "        opt Survived nodes\n"
                    "            par Parallel Score Evaluation\n"
                    "                Engine->>Sys1: Score(1..10)\n"
                    "            end\n"
                    "        end",
                    "        opt viability_probability > viability_fail_threshold\n"
                    "            opt goal_probability < goal_reached_threshold\n"
                    "                par Parallel Score Evaluation\n"
                    "                    Engine->>Sys1: Score(1..10)\n"
                    "                end\n"
                    "            end\n"
                    "        end",
                ),
            ),
            (
                "alt_early_stop_else_continue_survival_branch",
                VALID_SEQUENCE.replace(
                    "        opt Survived nodes\n"
                    "            par Parallel Score Evaluation\n"
                    "                Engine->>Sys1: Score(1..10)\n"
                    "            end\n"
                    "        end",
                    "        alt early_stop == true\n"
                    "            Engine->>Engine: Backpropagation(0 or 1)\n"
                    "        else outcome == continue\n"
                    "            par Parallel Score Evaluation\n"
                    "                Engine->>Sys1: Score(1..10)\n"
                    "            end\n"
                    "        end",
                ),
            ),
            (
                "cjk_adjacent_score_and_canonical_zh_inside_valid_par",
                VALID_SEQUENCE.replace(
                    "Engine->>Sys1: Score(1..10)",
                    "Engine->>Sys1: 對存活節點執行Score(1..10)與價值打分",
                ),
            ),
            (
                "noul_loop_1_times_inside_par_is_executable",
                VALID_SEQUENCE.replace(
                    "            Sys1-->>Engine: viability & goal_completion",
                    "            loop 1 times\n                Sys1-->>Engine: viability & goal_completion\n            end",
                ),
            ),
            (
                "noul_par_all_nodes_and_score_all_survived_nodes",
                VALID_SEQUENCE.replace(
                    "par Parallel Noul Check",
                    "par Parallel Noul Check for all nodes",
                ).replace(
                    "Engine->>Sys1: Score(1..10)",
                    "Engine->>Sys1: Score(1..10) for all survived nodes",
                ),
            ),
            (
                "preceding_nested_break_only_on_terminated_early_stop_nodes",
                VALID_SEQUENCE.replace(
                    "        opt Survived nodes\n",
                    "        opt early_stop == true\n"
                    "            break early_stop == true\n"
                    "                Engine->>Engine: terminate early-stopped branch\n"
                    "            end\n"
                    "        end\n"
                    "        opt Survived nodes\n",
                ),
            ),
            (
                "post_choice_separate_retain_topk_message_is_consistent",
                VALID_SEQUENCE.replace(
                    "    Engine->>Sys1: Choice(Top-K)\n"
                    "    alt Top-K candidates remain\n",
                    "    Engine->>Sys1: Choice(Top-K)\n"
                    "    Engine->>Engine: retain Top-K\n"
                    "    alt candidates remain\n",
                ),
            ),
            (
                "noul_call_inside_loop_1_times_with_current_propositions",
                VALID_SEQUENCE.replace(
                    "        par Parallel Noul Check\n"
                    "            Sys1-->>Engine: viability & goal_completion\n"
                    "        end",
                    "        par Parallel Check\n"
                    "            loop 1 times\n"
                    "                Engine->>Sys1: Noul\n"
                    "            end\n"
                    "            Sys1-->>Engine: viability & goal_completion\n"
                    "        end",
                ),
            ),
            (
                "break_inside_noul_par_after_propositions_only_on_goal_reached",
                VALID_SEQUENCE.replace(
                    "        par Parallel Noul Check\n"
                    "            Sys1-->>Engine: viability & goal_completion\n"
                    "        end",
                    "        par Parallel Noul Check\n"
                    "            Sys1-->>Engine: viability & goal_completion\n"
                    "            break outcome = goal_reached\n"
                    "                Engine->>Engine: terminate\n"
                    "            end\n"
                    "        end",
                ),
            ),
            (
                "retain_topk_with_explicit_k3_m5_and_selected_choice_top1_diag",
                VALID_SEQUENCE.replace(
                    "    Engine->>Sys1: Choice(Top-K)\n",
                    "    Engine->>Sys1: Choice(Top-K)\n"
                    "    Engine->>Engine: retain Top-K (K=3, M=5) and record selected_choice (Top-1)\n",
                ),
            ),
            (
                "retain_exact_min_m_k_3_when_k3_m5_and_2_when_k3_m2",
                VALID_SEQUENCE.replace(
                    "    Engine->>Sys1: Choice(Top-K)\n",
                    "    Engine->>Sys1: Choice(Top-K)\n"
                    "    Engine->>Engine: retain Top-3 (K=3, M=5)\n",
                ),
            ),
            (
                "retain_exact_min_m_k_2_when_m2_is_less_than_k3",
                VALID_SEQUENCE.replace(
                    "    Engine->>Sys1: Choice(Top-K)\n",
                    "    Engine->>Sys1: Choice(Top-K)\n"
                    "    Engine->>Engine: retain 2 candidates (K=3, M=2)\n",
                ),
            ),
            (
                "logger_participant_declared_alongside_real_fast_evaluator",
                VALID_SEQUENCE.replace(
                    "    participant Sys1 as Fast Evaluator\n",
                    "    participant Sys1 as Fast Evaluator\n"
                    "    participant Log as Trajectory Logger\n",
                ),
            ),
            (
                "retain_topk_when_k1_m5_is_valid_boundary",
                VALID_SEQUENCE.replace(
                    "    Engine->>Sys1: Choice(Top-K)\n",
                    "    Engine->>Sys1: Choice(Top-K)\n"
                    "    Engine->>Engine: retain Top-K (K=1, M=5)\n",
                ),
            ),
            (
                "retain_1_candidate_when_k3_m1_equals_min_m_k",
                VALID_SEQUENCE.replace(
                    "    Engine->>Sys1: Choice(Top-K)\n",
                    "    Engine->>Sys1: Choice(Top-K)\n"
                    "    Engine->>Engine: retain 1 candidate (K=3, M=1)\n",
                ),
            ),
            (
                "retain_top1_when_k3_m1_equals_min_m_k",
                VALID_SEQUENCE.replace(
                    "    Engine->>Sys1: Choice(Top-K)\n",
                    "    Engine->>Sys1: Choice(Top-K)\n"
                    "    Engine->>Engine: retain Top-1 (K=3, M=1)\n",
                ),
            ),
            (
                "custom_participant_id_ev_with_fast_evaluator_role_passes",
                VALID_SEQUENCE.replace("Sys1", "EV"),
            ),
            (
                "retain_2_candidates_with_m_lt_k_inequality_passes",
                VALID_SEQUENCE.replace(
                    "    Engine->>Sys1: Choice(Top-K)\n",
                    "    Engine->>Sys1: Choice(Top-K)\n"
                    "    Engine->>Engine: retain 2 candidates (K=3, M=2, M < K)\n",
                ),
            ),
            (
                "retain_top2_with_compact_m_lt_k_inequality_passes",
                VALID_SEQUENCE.replace(
                    "    Engine->>Sys1: Choice(Top-K)\n",
                    "    Engine->>Sys1: Choice(Top-K)\n"
                    "    Engine->>Engine: retain Top-2 (M=2, K=3, M<K)\n",
                ),
            ),
            (
                "retain_single_digit_3_with_trailing_period_passes",
                VALID_SEQUENCE.replace(
                    "    Engine->>Sys1: Choice(Top-K)\n",
                    "    Engine->>Sys1: Choice(Top-K)\n"
                    "    Engine->>Engine: (K=3, M=5) retain 3.\n",
                ),
            ),
            (
                "retain_multi_digit_12_with_trailing_period_passes",
                VALID_SEQUENCE.replace(
                    "    Engine->>Sys1: Choice(Top-K)\n",
                    "    Engine->>Sys1: Choice(Top-K)\n"
                    "    Engine->>Engine: (K=12, M=15) retain 12.\n",
                ),
            ),
            (
                "create_participant_with_quoted_slash_label_passes",
                VALID_SEQUENCE.replace(
                    "participant Sys1 as Fast Evaluator",
                    'create participant Sys1 as "Fast/Evaluator"',
                ),
            ),
            (
                "choice_with_inline_log_selected_choice_diag_passes",
                VALID_SEQUENCE.replace(
                    "Choice(Top-K)",
                    "Choice(Top-K), log selected_choice (Top-1)",
                ),
            ),
            (
                "choice_with_retain_min_mk_and_inline_log_selected_choice_passes",
                VALID_SEQUENCE.replace(
                    "Choice(Top-K)",
                    "Choice(Top-K), retain 3 (M=5, K=3) and log selected_choice (Top-1)",
                ),
            ),
        ]
        for v_label, v_seq in valid_nested_survival_variants:
            with self.subTest(valid_nested_seq=v_label):
                self.assertNotEqual(v_seq, VALID_SEQUENCE)
                repo_v_seq = self._build_valid_repo()
                arch_v_seq = repo_v_seq / "docs" / "architecture.md"
                arch_v_seq.write_text(
                    arch_v_seq.read_text(encoding="utf-8").replace(VALID_SEQUENCE, v_seq),
                    encoding="utf-8",
                )
                self.assertEqual(docs.check(repo_v_seq), [])

        # Valid semicolon-separated complete flowchart arrows, bidirectional <--> arrow, standalone nodes, and inline-text arrows must pass.
        repo_semi_ok = self._build_valid_repo()
        arch_semi_ok = repo_semi_ok / "docs" / "architecture.md"
        arch_semi_ok.write_text(
            arch_semi_ok.read_text(encoding="utf-8")
            + "\n```mermaid\nflowchart TD\n    Tree[(\"Search Tree\")]\n    A --> B; C ==> D\n    Adapter <--> KevClient\n    Choice -- 保留 Top-K 子節點 --> Noul\n    Tree -. 非同步寫入搜尋軌跡 .-> Log\n```\n",
            encoding="utf-8",
        )
        self.assertEqual(docs.check(repo_semi_ok), [])

        # Valid sequenceDiagram using official schema fields ("Noul: viability_probability & goal_probability") must pass.
        for valid_noul_payload in (
            "Noul: viability_probability & goal_probability",
            "q_viability & q_goal",
        ):
            with self.subTest(valid_noul_schema_fields=valid_noul_payload):
                repo_schema_fields_ok = self._build_valid_repo()
                arch_sf = repo_schema_fields_ok / "docs" / "architecture.md"
                orig_sf = arch_sf.read_text(encoding="utf-8")
                seq_sf = VALID_SEQUENCE.replace(
                    "viability & goal_completion", valid_noul_payload
                )
                self.assertNotEqual(seq_sf, VALID_SEQUENCE)
                arch_sf.write_text(
                    orig_sf.replace(VALID_SEQUENCE, seq_sf), encoding="utf-8"
                )
                self.assertEqual(docs.check(repo_schema_fields_ok), [])

        # Valid sequenceDiagram where two separate messages inside par Noul return viability and goal_completion must pass.
        repo_noul_two_msgs_ok = self._build_valid_repo()
        arch_two_msgs = repo_noul_two_msgs_ok / "docs" / "architecture.md"
        orig_two_msgs = arch_two_msgs.read_text(encoding="utf-8")
        seq_two_msgs = VALID_SEQUENCE.replace(
            "            Sys1-->>Engine: viability & goal_completion",
            "            Sys1-->>Engine: viability\n            Sys1-->>Engine: goal_completion",
        )
        self.assertNotEqual(seq_two_msgs, VALID_SEQUENCE)
        arch_two_msgs.write_text(
            orig_two_msgs.replace(VALID_SEQUENCE, seq_two_msgs),
            encoding="utf-8",
        )
        self.assertEqual(docs.check(repo_noul_two_msgs_ok), [])

        # Valid sequenceDiagram where mutually exclusive alt/else branches EACH check both Noul propositions must pass.
        repo_noul_both_branches_ok = self._build_valid_repo()
        arch_noul_ok = repo_noul_both_branches_ok / "docs" / "architecture.md"
        seq_both_branches = VALID_SEQUENCE.replace(
            "            Sys1-->>Engine: viability & goal_completion",
            "            alt Fast path\n                Sys1-->>Engine: viability & goal_completion\n            else Cached path\n                Sys1-->>Engine: viability & goal_completion\n            end",
        )
        arch_noul_ok.write_text(
            arch_noul_ok.read_text(encoding="utf-8").replace(
                VALID_SEQUENCE, seq_both_branches
            ),
            encoding="utf-8",
        )
        self.assertEqual(docs.check(repo_noul_both_branches_ok), [])

        # Wrapping the only flowchart inside an HTML comment must fail with DOC-MERMAID.
        repo_html_flow = self._build_valid_repo()
        arch_html_flow = repo_html_flow / "docs" / "architecture.md"
        arch_html_flow.write_text(
            arch_html_flow.read_text(encoding="utf-8").replace(
                VALID_FLOWCHART, f"<!--\n{VALID_FLOWCHART}\n-->"
            ),
            encoding="utf-8",
        )
        self._assert_has_finding(
            docs.check(repo_html_flow), "DOC-MERMAID", "docs/architecture.md"
        )

        # 2c. Single-round sequence diagram semantic flow mutations must fail.
        sequence_mutations: List[Tuple[str, str]] = [
            ("missing_choice", VALID_SEQUENCE.replace("Choice", "Select")),
            (
                "choice_faked_by_participant_recipient",
                VALID_SEQUENCE.replace(
                    "    Engine->>Sys1: Choice(Top-K)",
                    "    participant Choice\n    Engine->>Choice: Ping(Top-K)",
                ),
            ),
            ("skip_choice", VALID_SEQUENCE.replace("Choice(Top-K)", "Skip Choice(Top-K)")),
            ("missing_topk", VALID_SEQUENCE.replace("Top-K", "All")),
            ("missing_noul", VALID_SEQUENCE.replace("Noul", "Check")),
            (
                "noul_faked_by_participant_decl",
                VALID_SEQUENCE.replace(
                    "        par Parallel Noul Check",
                    "        participant Noul\n        par Parallel Check",
                ),
            ),
            (
                "score_faked_by_participant_recipient",
                VALID_SEQUENCE.replace(
                    "            par Parallel Score Evaluation\n                Engine->>Sys1: Score(1..10)",
                    "            participant Score\n            par Parallel Evaluation\n                Engine->>Score: Ping",
                ),
            ),
            ("skip_noul", VALID_SEQUENCE.replace("par Parallel Noul Check", "par Skip Noul Check")),
            (
                "contradictory_continue_and_early_stop_true",
                VALID_SEQUENCE.replace(
                    "opt Survived nodes",
                    "opt outcome = continue and early_stop = true",
                ),
            ),
            (
                "disjunctive_continue_or_goal_reached",
                VALID_SEQUENCE.replace(
                    "opt Survived nodes",
                    "opt outcome = continue or outcome = goal_reached",
                ),
            ),
            (
                "single_half_prop_viable_only_allows_goal_reached_nodes",
                VALID_SEQUENCE.replace("opt Survived nodes", "opt 合規"),
            ),
            (
                "single_half_prop_not_goal_only_allows_violated_nodes",
                VALID_SEQUENCE.replace("opt Survived nodes", "opt 未達標"),
            ),
            (
                "disjunctive_survived_or_viable_widens_to_terminated",
                VALID_SEQUENCE.replace("opt Survived nodes", "opt 存活或合規"),
            ),
            (
                "disjunctive_survived_or_not_goal_widens_to_terminated",
                VALID_SEQUENCE.replace("opt Survived nodes", "opt 存活或未達標"),
            ),
            (
                "disjunctive_continue_or_not_goal_widens_to_terminated",
                VALID_SEQUENCE.replace(
                    "opt Survived nodes",
                    "opt outcome = continue or 未達標",
                ),
            ),
            (
                "numeric_thresholds_0_and_1_widen_to_terminated_nodes",
                VALID_SEQUENCE.replace(
                    "opt Survived nodes",
                    "opt viability_probability > 0 and goal_probability < 1",
                ),
            ),
            (
                "numeric_thresholds_001_and_0999_widen_to_terminated_nodes",
                VALID_SEQUENCE.replace(
                    "opt Survived nodes",
                    "opt viability_probability > 0.01 and goal_probability < 0.999",
                ),
            ),
            (
                "numeric_thresholds_099_and_001_narrow_valid_surviving_nodes",
                VALID_SEQUENCE.replace(
                    "opt Survived nodes",
                    "opt viability_probability > 0.99 and goal_probability < 0.01",
                ),
            ),
            (
                "non_strict_ge_viability_threshold_includes_violated_boundary",
                VALID_SEQUENCE.replace(
                    "opt Survived nodes",
                    "opt viability_probability >= viability_fail_threshold and goal_probability < goal_reached_threshold",
                ),
            ),
            (
                "non_strict_le_goal_threshold_includes_goal_reached_boundary",
                VALID_SEQUENCE.replace(
                    "opt Survived nodes",
                    "opt viability_probability > viability_fail_threshold and goal_probability <= goal_reached_threshold",
                ),
            ),
            (
                "merged_survival_condition_with_debug_mode",
                VALID_SEQUENCE.replace(
                    "opt Survived nodes",
                    "opt outcome = continue and Debug mode",
                ),
            ),
            (
                "merged_survival_condition_with_cache_miss",
                VALID_SEQUENCE.replace(
                    "opt Survived nodes",
                    "opt outcome = continue and cache miss",
                ),
            ),
            (
                "merged_early_stop_false_with_debug_mode",
                VALID_SEQUENCE.replace(
                    "opt Survived nodes",
                    "opt early_stop = false and Debug mode",
                ),
            ),
            (
                "optional_debug_mode_wrapping_only_score_inside_par",
                VALID_SEQUENCE.replace(
                    "                Engine->>Sys1: Score(1..10)",
                    "                opt Debug mode\n                    Engine->>Sys1: Score(1..10)\n                end",
                ),
            ),
            (
                "optional_cache_miss_wrapping_only_score_inside_par",
                VALID_SEQUENCE.replace(
                    "                Engine->>Sys1: Score(1..10)",
                    "                opt cache miss\n                    Engine->>Sys1: Score(1..10)\n                end",
                ),
            ),
            (
                "partial_alt_only_one_branch_scores_survived_nodes",
                VALID_SEQUENCE.replace(
                    "            par Parallel Score Evaluation\n                Engine->>Sys1: Score(1..10)\n            end",
                    "            alt Cache hit\n                Note over Engine: skip scoring\n            else Cache miss\n                par Parallel Score Evaluation\n                    Engine->>Sys1: Score(1..10)\n                end\n            end",
                ),
            ),
            (
                "noul_only_viability",
                VALID_SEQUENCE.replace(
                    "viability & goal_completion",
                    "viability",
                ),
            ),
            (
                "noul_missing_goal_faked_by_participant_decl",
                VALID_SEQUENCE.replace(
                    "            Sys1-->>Engine: viability & goal_completion",
                    "            participant goal_completion\n            Sys1-->>Engine: viability",
                ),
            ),
            (
                "noul_missing_goal_faked_by_participant_recipient",
                VALID_SEQUENCE.replace(
                    "            Sys1-->>Engine: viability & goal_completion",
                    "            participant goal_completion\n            Sys1-->>goal_completion: viability",
                ),
            ),
            (
                "noul_missing_goal_faked_by_note_not_evaluated",
                VALID_SEQUENCE.replace(
                    "            Sys1-->>Engine: viability & goal_completion",
                    "            Sys1-->>Engine: viability\n            Note over Engine: goal_completion is not evaluated",
                ),
            ),
            (
                "noul_missing_goal_faked_by_positive_note",
                VALID_SEQUENCE.replace(
                    "            Sys1-->>Engine: viability & goal_completion",
                    "            Sys1-->>Engine: viability\n            Note over Engine: goal_completion checked",
                ),
            ),
            (
                "same_line_semicolon_extra_score_outside_survived_opt",
                VALID_SEQUENCE.replace(
                    "                Engine->>Sys1: Score(1..10)\n            end\n        end",
                    "                Engine->>Sys1: Score(1..10); end; end; Engine->>Sys1: Score(1..10)",
                ),
            ),
            (
                "newline_extra_score_outside_survived_opt",
                VALID_SEQUENCE.replace(
                    "                Engine->>Sys1: Score(1..10)\n            end\n        end",
                    "                Engine->>Sys1: Score(1..10)\n            end\n        end\n        Engine->>Sys1: Score(1..10)",
                ),
            ),
            (
                "noul_negated_goal_completion",
                VALID_SEQUENCE.replace(
                    "viability & goal_completion",
                    "viability only, no goal_completion",
                ),
            ),
            (
                "nested_terminated_opt_inside_survived_opt",
                VALID_SEQUENCE.replace(
                    "            par Parallel Score Evaluation\n                Engine->>Sys1: Score(1..10)\n            end",
                    "            opt 已終止\n                par Parallel Score Evaluation\n                    Engine->>Sys1: Score(1..10)\n                end\n            end",
                ),
            ),
            (
                "noul_split_propositions_across_mutually_exclusive_alt_else",
                VALID_SEQUENCE.replace(
                    "            Sys1-->>Engine: viability & goal_completion",
                    "            alt Only viability\n                Sys1-->>Engine: viability\n            else Only goal\n                Sys1-->>Engine: goal_completion\n            end",
                ),
            ),
            (
                "outer_par_sibling_branches_noul_and_score",
                VALID_SEQUENCE.replace("    alt Top-K candidates remain\n", "    par Evaluate\n").replace(
                    "        opt Survived nodes\n",
                    "    and Evaluate\n        opt Survived nodes\n",
                ),
            ),
            (
                "mutually_exclusive_alt_else_noul_and_score",
                VALID_SEQUENCE.replace("    alt Top-K candidates remain\n", "    alt Branch A\n").replace(
                    "        opt Survived nodes\n",
                    "    else Branch B\n        opt Survived nodes\n",
                ),
            ),
            (
                "noul_and_score_same_par_branches",
                """```mermaid
sequenceDiagram
    participant Engine as Decision Engine
    participant Sys1 as Fast Evaluator
    Engine->>Sys1: Choice(Top-K)
    opt Survived nodes
        par Noul and Score Simultaneously
            Sys1-->>Engine: Noul viability & goal_completion
        and Parallel Score Branch
            Engine->>Sys1: Score(1..10)
        end
    end
```""",
            ),
            ("missing_score", VALID_SEQUENCE.replace("Score", "Rank")),
            ("missing_dual_prop", VALID_SEQUENCE.replace("viability & goal_completion", "status")),
            (
                "missing_par_block",
                VALID_SEQUENCE.replace("        par Parallel Noul Check\n", "").replace("        end\n        opt", "        opt"),
            ),
            (
                "missing_opt_survival",
                VALID_SEQUENCE.replace("opt Survived nodes", "opt All nodes"),
            ),
            (
                "unwrap_opt_block",
                VALID_SEQUENCE.replace("        opt Survived nodes\n", "").replace("            end\n        end\n    end", "            end\n    end"),
            ),
            (
                "skip_score_in_survival",
                VALID_SEQUENCE.replace("Score(1..10)", "Skip Score(1..10)"),
            ),
            (
                "negated_no_surviving_nodes",
                VALID_SEQUENCE.replace("opt Survived nodes", "opt No surviving nodes"),
            ),
            (
                "sequential_score",
                VALID_SEQUENCE.replace("            par Parallel Score Evaluation\n", "").replace("            end\n        end", "        end").replace("Score(1..10)", "Sequential Score(1..10)"),
            ),
            (
                "non_parallel_score_without_par",
                VALID_SEQUENCE.replace("            par Parallel Score Evaluation\n", "").replace("            end\n        end", "        end"),
            ),
            (
                "premature_score_before_noul",
                VALID_SEQUENCE.replace(
                    "    Engine->>Sys1: Choice(Top-K)\n",
                    "    Engine->>Sys1: Choice(Top-K)\n    Engine->>Sys1: Score all nodes\n",
                ),
            ),
            (
                "premature_cjk_adjacent_score_before_noul",
                VALID_SEQUENCE.replace(
                    "    Engine->>Sys1: Choice(Top-K)\n",
                    "    Engine->>Sys1: Choice(Top-K)\n    Engine->>Sys1: 對所有節點執行Score(1..10)\n",
                ),
            ),
            (
                "premature_canonical_zh_value_scoring_before_noul",
                VALID_SEQUENCE.replace(
                    "    Engine->>Sys1: Choice(Top-K)\n",
                    "    Engine->>Sys1: Choice(Top-K)\n    Engine->>Sys1: 對所有節點執行價值打分\n",
                ),
            ),
            (
                "premature_cjk_adjacent_noul_before_choice",
                VALID_SEQUENCE.replace(
                    "    Engine->>Sys1: Choice(Top-K)\n",
                    "    Engine->>Sys1: 對所有候選執行Noul\n    Engine->>Sys1: Choice(Top-K)\n",
                ),
            ),
            (
                "premature_canonical_zh_early_stopping_before_choice",
                VALID_SEQUENCE.replace(
                    "    Engine->>Sys1: Choice(Top-K)\n",
                    "    Engine->>Sys1: 對所有候選執行早停檢查\n    Engine->>Sys1: Choice(Top-K)\n",
                ),
            ),
            (
                "outer_opt_debug_mode_wrapping_valid_survived_opt",
                VALID_SEQUENCE.replace(
                    "        opt Survived nodes\n"
                    "            par Parallel Score Evaluation\n"
                    "                Engine->>Sys1: Score(1..10)\n"
                    "            end\n"
                    "        end",
                    "        opt Debug mode\n"
                    "            opt Survived nodes\n"
                    "                par Parallel Score Evaluation\n"
                    "                    Engine->>Sys1: Score(1..10)\n"
                    "                end\n"
                    "            end\n"
                    "        end",
                ),
            ),
            (
                "outer_opt_numeric_goal_lt_001_wrapping_valid_survived_opt",
                VALID_SEQUENCE.replace(
                    "        opt Survived nodes\n"
                    "            par Parallel Score Evaluation\n"
                    "                Engine->>Sys1: Score(1..10)\n"
                    "            end\n"
                    "        end",
                    "        opt goal_probability < 0.01\n"
                    "            opt Survived nodes\n"
                    "                par Parallel Score Evaluation\n"
                    "                    Engine->>Sys1: Score(1..10)\n"
                    "                end\n"
                    "            end\n"
                    "        end",
                ),
            ),
            (
                "outer_opt_numeric_both_thresholds_wrapping_valid_survived_opt",
                VALID_SEQUENCE.replace(
                    "        opt Survived nodes\n"
                    "            par Parallel Score Evaluation\n"
                    "                Engine->>Sys1: Score(1..10)\n"
                    "            end\n"
                    "        end",
                    "        opt viability_probability > 0.99 and goal_probability < 0.01\n"
                    "            opt Survived nodes\n"
                    "                par Parallel Score Evaluation\n"
                    "                    Engine->>Sys1: Score(1..10)\n"
                    "                end\n"
                    "            end\n"
                    "        end",
                ),
            ),
            (
                "outer_opt_debug_mode_wrapping_noul_and_score",
                VALID_SEQUENCE.replace(
                    "    alt Top-K candidates remain\n",
                    "    opt Debug mode\n",
                ),
            ),
            (
                "outer_opt_debug_mode_wrapping_choice",
                VALID_SEQUENCE.replace(
                    "    Engine->>Sys1: Choice(Top-K)\n",
                    "    opt Debug mode\n        Engine->>Sys1: Choice(Top-K)\n    end\n",
                ),
            ),
            (
                "alt_stealing_survived_nodes_before_else_survived",
                VALID_SEQUENCE.replace(
                    "        opt Survived nodes\n"
                    "            par Parallel Score Evaluation\n"
                    "                Engine->>Sys1: Score(1..10)\n"
                    "            end\n"
                    "        end",
                    "        alt goal_probability < 0.01\n"
                    "            Note over Engine: skipped\n"
                    "        else Survived nodes\n"
                    "            par Parallel Score Evaluation\n"
                    "                Engine->>Sys1: Score(1..10)\n"
                    "            end\n"
                    "        end",
                ),
            ),
            (
                "noul_viability_and_goal_reached_threshold_config_name",
                VALID_SEQUENCE.replace(
                    "viability & goal_completion",
                    "viability & goal_reached_threshold",
                ),
            ),
            (
                "noul_both_threshold_config_names_instead_of_propositions",
                VALID_SEQUENCE.replace(
                    "viability & goal_completion",
                    "viability_fail_threshold & goal_reached_threshold",
                ),
            ),
            (
                "noul_zh_threshold_config_names_instead_of_propositions",
                VALID_SEQUENCE.replace(
                    "viability & goal_completion",
                    "合規可行性門檻 & 目標達成機率門檻",
                ),
            ),
            (
                "choice_top1_only_contradicted_by_alt_topk_header",
                VALID_SEQUENCE.replace(
                    "Choice(Top-K)",
                    "Choice(Top-1 only)",
                ),
            ),
            (
                "choice_top1_without_only_contradicted_by_alt_topk_header",
                VALID_SEQUENCE.replace(
                    "Choice(Top-K)",
                    "Choice(Top-1)",
                ),
            ),
            (
                "choice_top1_only_with_note_topk_disabled",
                VALID_SEQUENCE.replace(
                    "    Engine->>Sys1: Choice(Top-K)\n"
                    "    alt Top-K candidates remain\n",
                    "    Engine->>Sys1: Choice(Top-1 only)\n"
                    "    Note over Engine: Top-K disabled\n"
                    "    alt candidates remain\n",
                ),
            ),
            (
                "topk_only_present_in_note_not_in_choice_or_guard",
                VALID_SEQUENCE.replace(
                    "    Engine->>Sys1: Choice(Top-K)\n"
                    "    alt Top-K candidates remain\n",
                    "    Engine->>Sys1: Choice(candidates)\n"
                    "    Note over Engine: Top-K reference\n"
                    "    alt candidates remain\n",
                ),
            ),
            (
                "noul_dual_propositions_inside_loop_0_times",
                VALID_SEQUENCE.replace(
                    "            Sys1-->>Engine: viability & goal_completion",
                    "            loop 0 times\n"
                    "                Sys1-->>Engine: viability & goal_completion\n"
                    "            end",
                ),
            ),
            (
                "noul_par_header_restricted_to_first_node_only",
                VALID_SEQUENCE.replace(
                    "par Parallel Noul Check",
                    "par Parallel Noul Check for first node only",
                ),
            ),
            (
                "noul_message_restricted_to_first_node_only",
                VALID_SEQUENCE.replace(
                    "Sys1-->>Engine: viability & goal_completion",
                    "Sys1-->>Engine: viability & goal_completion for first node only",
                ),
            ),
            (
                "score_par_header_restricted_to_first_node_only",
                VALID_SEQUENCE.replace(
                    "par Parallel Score Evaluation",
                    "par Parallel Score Evaluation for first node only",
                ),
            ),
            (
                "score_message_restricted_to_first_node_only",
                VALID_SEQUENCE.replace(
                    "Engine->>Sys1: Score(1..10)",
                    "Engine->>Sys1: Score(1..10) for first node only",
                ),
            ),
            (
                "direct_break_outcome_continue_before_survived_opt",
                VALID_SEQUENCE.replace(
                    "        opt Survived nodes\n",
                    "        break outcome = continue\n"
                    "            Engine->>Engine: terminate\n"
                    "        end\n"
                    "        opt Survived nodes\n",
                ),
            ),
            (
                "nested_break_inside_opt_outcome_continue_before_survived_opt",
                VALID_SEQUENCE.replace(
                    "        opt Survived nodes\n",
                    "        opt outcome = continue\n"
                    "            break outcome = continue\n"
                    "                Engine->>Engine: terminate\n"
                    "            end\n"
                    "        end\n"
                    "        opt Survived nodes\n",
                ),
            ),
            (
                "nested_break_inside_opt_debug_mode_before_survived_opt",
                VALID_SEQUENCE.replace(
                    "        opt Survived nodes\n",
                    "        opt Debug mode\n"
                    "            break abort\n"
                    "                Engine->>Engine: terminate\n"
                    "            end\n"
                    "        end\n"
                    "        opt Survived nodes\n",
                ),
            ),
            (
                "nested_break_inside_survived_opt_before_par_score",
                VALID_SEQUENCE.replace(
                    "            par Parallel Score Evaluation\n",
                    "            loop 1 times\n"
                    "                break abort\n"
                    "                    Engine->>Engine: terminate\n"
                    "                end\n"
                    "            end\n"
                    "            par Parallel Score Evaluation\n",
                ),
            ),
            (
                "post_choice_separate_retain_top1_only_contradicts_topk",
                VALID_SEQUENCE.replace(
                    "    Engine->>Sys1: Choice(Top-K)\n"
                    "    alt Top-K candidates remain\n",
                    "    Engine->>Sys1: Choice(Top-K)\n"
                    "    Engine->>Engine: retain Top-1 only\n"
                    "    alt candidates remain\n",
                ),
            ),
            (
                "post_choice_discard_topk_candidates_before_noul",
                VALID_SEQUENCE.replace(
                    "    Engine->>Sys1: Choice(Top-K)\n"
                    "    alt Top-K candidates remain\n",
                    "    Engine->>Sys1: Choice(Top-K)\n"
                    "    Engine->>Engine: discard Top-K candidates\n"
                    "    alt candidates remain\n",
                ),
            ),
            (
                "only_noul_call_in_loop_0_times_borrowing_previous_propositions",
                VALID_SEQUENCE.replace(
                    "        par Parallel Noul Check\n"
                    "            Sys1-->>Engine: viability & goal_completion\n"
                    "        end",
                    "        par Parallel Check\n"
                    "            loop 0 times\n"
                    "                Engine->>Sys1: Noul\n"
                    "            end\n"
                    "            Engine->>Engine: read previous viability & goal_completion\n"
                    "        end",
                ),
            ),
            (
                "only_noul_call_in_loop_0_times_borrowing_current_sys1_propositions",
                VALID_SEQUENCE.replace(
                    "        par Parallel Noul Check\n"
                    "            Sys1-->>Engine: viability & goal_completion\n"
                    "        end",
                    "        par Parallel Check\n"
                    "            loop 0 times\n"
                    "                Engine->>Sys1: Noul\n"
                    "            end\n"
                    "            Sys1-->>Engine: viability & goal_completion\n"
                    "        end",
                ),
            ),
            (
                "noul_faked_by_self_message_without_external_evaluator_call",
                VALID_SEQUENCE.replace(
                    "            Sys1-->>Engine: viability & goal_completion",
                    "            Engine->>Engine: viability & goal_completion",
                ),
            ),
            (
                "score_faked_by_self_message_without_external_evaluator_call",
                VALID_SEQUENCE.replace(
                    "                Engine->>Sys1: Score(1..10)",
                    "                Engine->>Engine: Score(1..10)",
                ),
            ),
            (
                "break_outcome_continue_inside_noul_par_after_propositions",
                VALID_SEQUENCE.replace(
                    "        par Parallel Noul Check\n"
                    "            Sys1-->>Engine: viability & goal_completion\n"
                    "        end",
                    "        par Parallel Noul Check\n"
                    "            Sys1-->>Engine: viability & goal_completion\n"
                    "            break outcome = continue\n"
                    "                Engine->>Engine: terminate\n"
                    "            end\n"
                    "        end",
                ),
            ),
            (
                "break_outcome_continue_in_concurrent_par_score_branch",
                VALID_SEQUENCE.replace(
                    "            par Parallel Score Evaluation\n"
                    "                Engine->>Sys1: Score(1..10)\n"
                    "            end",
                    "            par Parallel Score Evaluation\n"
                    "                break outcome = continue\n"
                    "                    Engine->>Engine: terminate\n"
                    "                end\n"
                    "            and Score branch\n"
                    "                Engine->>Sys1: Score(1..10)\n"
                    "            end",
                ),
            ),
            (
                "retain_top2_only_when_k3_m5_violates_min_m_k",
                VALID_SEQUENCE.replace(
                    "    Engine->>Sys1: Choice(Top-K)\n",
                    "    Engine->>Sys1: Choice(Top-K)\n"
                    "    Engine->>Engine: retain Top-2 only (K=3, M=5)\n",
                ),
            ),
            (
                "retain_fixed_1_candidate_without_m1",
                VALID_SEQUENCE.replace(
                    "    Engine->>Sys1: Choice(Top-K)\n",
                    "    Engine->>Sys1: Choice(Top-K)\n"
                    "    Engine->>Engine: retain 1 candidate\n",
                ),
            ),
            (
                "retain_fixed_2_candidates_without_k_or_m_binding",
                VALID_SEQUENCE.replace(
                    "    Engine->>Sys1: Choice(Top-K)\n",
                    "    Engine->>Sys1: Choice(Top-K)\n"
                    "    Engine->>Engine: retain 2 candidates\n",
                ),
            ),
            (
                "retain_only_selected_choice_top1_without_topk_retention",
                VALID_SEQUENCE.replace(
                    "    Engine->>Sys1: Choice(Top-K)\n",
                    "    Engine->>Sys1: Choice(Top-K)\n"
                    "    Engine->>Engine: retain only selected_choice (Top-1)\n",
                ),
            ),
            (
                "choice_replaced_by_logger_log_request_only",
                VALID_SEQUENCE.replace(
                    "    participant Sys1 as Fast Evaluator\n"
                    "    Engine->>Sys1: Choice(Top-K)\n",
                    "    participant Sys1 as Fast Evaluator\n"
                    "    participant Log as Trajectory Logger\n"
                    "    Engine->>Log: log Choice(Top-K) request only\n",
                ),
            ),
            (
                "noul_replaced_by_logger_log_field_names_only",
                VALID_SEQUENCE.replace(
                    "    participant Sys1 as Fast Evaluator\n",
                    "    participant Sys1 as Fast Evaluator\n"
                    "    participant Log as Trajectory Logger\n",
                ).replace(
                    "            Sys1-->>Engine: viability & goal_completion",
                    "            Engine->>Log: log Noul field names viability & goal_completion",
                ),
            ),
            (
                "score_replaced_by_logger_log_request_only",
                VALID_SEQUENCE.replace(
                    "    participant Sys1 as Fast Evaluator\n",
                    "    participant Sys1 as Fast Evaluator\n"
                    "    participant Log as Trajectory Logger\n",
                ).replace(
                    "            par Parallel Score Evaluation\n"
                    "                Engine->>Sys1: Score(1..10)\n"
                    "            end",
                    "            par Parallel Logging\n"
                    "                Engine->>Log: log Score request only\n"
                    "            end",
                ),
            ),
            (
                "all_three_primitives_faked_by_trajectory_logger_without_fast_evaluator",
                """```mermaid
sequenceDiagram
    participant Engine as Decision Engine
    participant Log as Trajectory Logger
    Engine->>Log: log Choice(Top-K) request only
    alt Top-K candidates remain
        par Parallel Noul Check
            Engine->>Log: log Noul field names viability & goal_completion
        end
        opt Survived nodes
            par Parallel Score Evaluation
                Engine->>Log: log Score request only
            end
        end
    end
```""",
            ),
            (
                "score_log_request_only_even_when_sent_to_sys1",
                VALID_SEQUENCE.replace(
                    "Engine->>Sys1: Score(1..10)",
                    "Engine->>Sys1: log Score request only",
                ),
            ),
            (
                "retain_3_candidates_when_k3_m2_exceeds_min_m_k",
                VALID_SEQUENCE.replace(
                    "    Engine->>Sys1: Choice(Top-K)\n",
                    "    Engine->>Sys1: Choice(Top-K)\n"
                    "    Engine->>Engine: retain 3 candidates (K=3, M=2)\n",
                ),
            ),
            (
                "participant_sys1_id_aliased_as_trajectory_logger_rejected",
                VALID_SEQUENCE.replace(
                    "participant Sys1 as Fast Evaluator",
                    "participant Sys1 as Trajectory Logger",
                ),
            ),
            (
                "participant_sys1_id_aliased_as_short_log_rejected",
                VALID_SEQUENCE.replace(
                    "participant Sys1 as Fast Evaluator",
                    "participant Sys1 as Log",
                ),
            ),
            (
                "participant_ev_id_aliased_as_short_log_rejected",
                VALID_SEQUENCE.replace(
                    "participant Sys1 as Fast Evaluator",
                    "participant EV as Log",
                ).replace("Sys1", "EV"),
            ),
            (
                "participant_sys1_id_aliased_as_tree_manager_rejected",
                VALID_SEQUENCE.replace(
                    "participant Sys1 as Fast Evaluator",
                    "participant Sys1 as Tree Manager",
                ),
            ),
            (
                "participant_ev_id_aliased_as_tree_manager_rejected",
                VALID_SEQUENCE.replace(
                    "participant Sys1 as Fast Evaluator",
                    "participant EV as Tree Manager",
                ).replace("Sys1", "EV"),
            ),
            (
                "participant_sys1_id_aliased_as_policy_generator_rejected",
                VALID_SEQUENCE.replace(
                    "participant Sys1 as Fast Evaluator",
                    "participant Sys1 as Policy Generator",
                ),
            ),
            (
                "participant_sys1_id_aliased_as_unknown_non_evaluator_rejected",
                VALID_SEQUENCE.replace(
                    "participant Sys1 as Fast Evaluator",
                    "participant Sys1 as Storage Sink",
                ),
            ),
            (
                "retain_3_candidates_with_m_lt_k_when_m2_k3_rejected",
                VALID_SEQUENCE.replace(
                    "    Engine->>Sys1: Choice(Top-K)\n",
                    "    Engine->>Sys1: Choice(Top-K)\n"
                    "    Engine->>Engine: retain 3 candidates (K=3, M=2, M < K)\n",
                ),
            ),
            (
                "retain_less_than_topk_explicitly_rejected",
                VALID_SEQUENCE.replace(
                    "    Engine->>Sys1: Choice(Top-K)\n",
                    "    Engine->>Sys1: Choice(Top-K)\n"
                    "    Engine->>Engine: retain < K candidates\n",
                ),
            ),
            (
                "retain_wrong_single_digit_2_with_trailing_period_rejected",
                VALID_SEQUENCE.replace(
                    "    Engine->>Sys1: Choice(Top-K)\n",
                    "    Engine->>Sys1: Choice(Top-K)\n"
                    "    Engine->>Engine: (K=3, M=5) retain 2.\n",
                ),
            ),
            (
                "retain_wrong_multi_digit_11_with_trailing_period_rejected",
                VALID_SEQUENCE.replace(
                    "    Engine->>Sys1: Choice(Top-K)\n",
                    "    Engine->>Sys1: Choice(Top-K)\n"
                    "    Engine->>Engine: (K=12, M=15) retain 11.\n",
                ),
            ),
            (
                "choice_pure_log_without_real_evaluation_rejected",
                VALID_SEQUENCE.replace(
                    "Choice(Top-K)",
                    "log Choice(Top-K)",
                ),
            ),
            (
                "retain_negative_candidate_count_rejected",
                VALID_SEQUENCE.replace(
                    "    Engine->>Sys1: Choice(Top-K)\n",
                    "    Engine->>Sys1: Choice(Top-K)\n"
                    "    Engine->>Engine: (K=3, M=5) retain -2 candidates\n",
                ),
            ),
            (
                "retain_fractional_2_point_5_candidates_rejected",
                VALID_SEQUENCE.replace(
                    "    Engine->>Sys1: Choice(Top-K)\n",
                    "    Engine->>Sys1: Choice(Top-K)\n"
                    "    Engine->>Engine: (K=3, M=5) retain 2.5 candidates\n",
                ),
            ),
            (
                "retain_fractional_3_point_5_candidates_rejected",
                VALID_SEQUENCE.replace(
                    "    Engine->>Sys1: Choice(Top-K)\n",
                    "    Engine->>Sys1: Choice(Top-K)\n"
                    "    Engine->>Engine: (K=3, M=5) retain 3.5 candidates\n",
                ),
            ),
            (
                "score_before_noul",
                """```mermaid
sequenceDiagram
    participant Engine as Decision Engine
    participant Sys1 as Fast Evaluator
    Engine->>Sys1: Choice(Top-K)
    opt Survived nodes
        par Parallel Score
            Engine->>Sys1: Score(1..10)
        end
    end
    par Parallel Noul Check
        Sys1-->>Engine: viability & goal_completion
    end
```""",
            ),
            (
                "noul_before_choice",
                """```mermaid
sequenceDiagram
    participant Engine as Decision Engine
    participant Sys1 as Fast Evaluator
    par Parallel Noul Check
        Sys1-->>Engine: viability & goal_completion
    end
    Engine->>Sys1: Choice(Top-K)
    opt Survived nodes
        Engine->>Sys1: Score(1..10)
    end
```""",
            ),
        ]
        for label, bad_seq in sequence_mutations:
            with self.subTest(seq_semantic=label):
                self.assertNotEqual(bad_seq, VALID_SEQUENCE, msg=f"no-op mutation: {label}")
                repo_seq = self._build_valid_repo()
                arch = repo_seq / "docs" / "architecture.md"
                orig_arch = arch.read_text(encoding="utf-8")
                self.assertIn(VALID_SEQUENCE, orig_arch)
                mut_arch = orig_arch.replace(VALID_SEQUENCE, bad_seq)
                self.assertNotEqual(mut_arch, orig_arch)
                arch.write_text(mut_arch, encoding="utf-8")
                self._assert_has_finding(docs.check(repo_seq), "DOC-MERMAID", "docs/architecture.md")

        invalid_blocks: List[Tuple[str, str]] = [
            ("disallowed_graph", "```mermaid\ngraph TD\n    A --> B\n```"),
            ("tilde_fence_disallowed_graph", "~~~mermaid\ngraph TD\n    A --> B\n~~~"),
            ("disallowed_pie", '```mermaid\npie\n    "A" : 10\n```'),
            ("disallowed_legacy_state", "```mermaid\nstateDiagram\n    [*] --> Idle\n```"),
            ("empty_body", "```mermaid\nflowchart TD\n    %% comment only\n```"),
            ("unclosed_fence", "```mermaid\nflowchart TD\n    A --> B\n"),
            ("flowchart_single_arrow", "```mermaid\nflowchart TD\n    A -> B\n```"),
            ("flowchart_single_equals_arrow", "```mermaid\nflowchart TD\n    A => B\n```"),
            ("flowchart_lt_eq_arrow", "```mermaid\nflowchart TD\n    A <== B\n```"),
            ("flowchart_tilde_arrow", "```mermaid\nflowchart TD\n    A ~> B\n```"),
            ("flowchart_bi_single_arrow", "```mermaid\nflowchart TD\n    A <-> B\n```"),
            ("flowchart_seq_arrow", "```mermaid\nflowchart TD\n    A -->> B\n```"),
            ("flowchart_unclosed_pipe", "```mermaid\nflowchart TD\n    A -->|bad B\n```"),
            ("flowchart_unclosed_subgraph", "```mermaid\nflowchart TD\n    subgraph SG1\n        A --> B\n```"),
            ("flowchart_end_before_subgraph", "```mermaid\nflowchart TD\n    end\n    subgraph SG1\n        A --> B\n    end\n```"),
            ("sequence_unclosed_alt", "```mermaid\nsequenceDiagram\n    alt ok\n        A->>B: hi\n```"),
            ("sequence_bad_arrow", "```mermaid\nsequenceDiagram\n    A<-->B: bad\n```"),
            ("sequence_equals_arrow", "```mermaid\nsequenceDiagram\n    Engine=>Sys1: Choice(Top-K)\n```"),
            ("sequence_thick_arrow", "```mermaid\nsequenceDiagram\n    Engine==>Sys1: Choice(Top-K)\n```"),
            ("sequence_reverse_arrow", "```mermaid\nsequenceDiagram\n    Engine<--Sys1: Choice(Top-K)\n```"),
            ("sequence_tilde_arrow", "```mermaid\nsequenceDiagram\n    Engine~~>Sys1: Choice(Top-K)\n```"),
            ("sequence_garbage_stmt", "```mermaid\nsequenceDiagram\n    not a valid statement\n```"),
            ("state_single_arrow", "```mermaid\nstateDiagram-v2\n    [*] -> Idle\n```"),
            ("state_equals_arrow", "```mermaid\nstateDiagram-v2\n    [*] => NodeSelection\n```"),
            ("state_reverse_arrow", "```mermaid\nstateDiagram-v2\n    A <-- B\n```"),
            ("state_bi_arrow", "```mermaid\nstateDiagram-v2\n    A <-> B\n```"),
            ("state_unclosed_brace", "```mermaid\nstateDiagram-v2\n    state Gate {\n        [*] --> Open\n```"),
            ("state_unclosed_note", "```mermaid\nstateDiagram-v2\n    [*] --> Backpropagation\n    note right of Backpropagation\n        missing end note\n```"),
            ("sequence_unquoted_slash_participant", "```mermaid\nsequenceDiagram\n    participant Sys1 as Fast/Evaluator\n    Sys1->>Sys1: ok\n```"),
            ("sequence_create_unquoted_slash_participant", "```mermaid\nsequenceDiagram\n    create participant EV as Fast/Evaluator\n    EV->>EV: ok\n```"),
            ("sequence_create_unquoted_paren_actor", "```mermaid\nsequenceDiagram\n    create actor EV as Fast (Evaluator)\n    EV->>EV: ok\n```"),
            ("flowchart_missing_target", "```mermaid\nflowchart TD\n    A -->\n```"),
            ("flowchart_double_thick_gt_arrow", "```mermaid\nflowchart TD\n    A ==>> B\n```"),
            ("flowchart_plus_arrow", "```mermaid\nflowchart TD\n    A --+> B\n```"),
            ("flowchart_bang_arrow", "```mermaid\nflowchart TD\n    A --!> B\n```"),
            ("flowchart_spaced_dash_gt_arrow", "```mermaid\nflowchart TD\n    A -- > B\n```"),
            ("flowchart_spaced_dash_gt_chained_arrow", "```mermaid\nflowchart TD\n    A -- > B --> C\n```"),
            ("sequence_bad_arrow_after_semicolon", "```mermaid\nsequenceDiagram\n    Engine->>Sys1: Score(1..10); A=>B: invalid\n```"),
            ("sequence_unclosed_opt_after_semicolon", "```mermaid\nsequenceDiagram\n    Engine->>Sys1: Score(1..10); opt never closed\n```"),
            ("flowchart_missing_target_semicolon", "```mermaid\nflowchart TD\n    A -->;\n```"),
            ("flowchart_missing_source_after_semicolon", "```mermaid\nflowchart TD\n    A --> B; --> D\n```"),
            ("flowchart_unclosed_subgraph_after_semicolon", "```mermaid\nflowchart TD\n    A --> B; subgraph SG; C --> D\n```"),
            ("flowchart_missing_source", "```mermaid\nflowchart TD\n    --> B\n```"),
            ("state_missing_target", "```mermaid\nstateDiagram-v2\n    A -->\n```"),
            ("state_missing_source", "```mermaid\nstateDiagram-v2\n    --> B\n```"),
            ("er_bad_arrow_single", "```mermaid\nerDiagram\n    A -> B\n```"),
            ("er_bad_arrow_flow", "```mermaid\nerDiagram\n    A --> B\n```"),
            ("er_unclosed_brace", "```mermaid\nerDiagram\n    NODE {\n        string id\n```"),
            ("unbalanced_quotes", '```mermaid\nflowchart TD\n    A["unclosed] --> B\n```'),
            ("unquoted_parens_label", "```mermaid\nflowchart TD\n    A[Node (Bad)] --> B\n```"),
            ("unquoted_slash_label", "```mermaid\nflowchart TD\n    B[Choice / Top-K] --> C\n```"),
            ("unquoted_colon_stadium", "```mermaid\nflowchart TD\n    C([Step: 1]) --> D\n```"),
            ("unquoted_subgraph_label", "```mermaid\nflowchart TD\n    subgraph SG1 [Group (Bad)]\n        A --> B\n    end\n```"),
            ("unquoted_state_as_label", "```mermaid\nstateDiagram-v2\n    state Early (Gate) as gate\n```"),
        ]

        for label, bad_block in invalid_blocks:
            with self.subTest(mermaid_mutation=label):
                repo_bad = self._build_valid_repo()
                arch = repo_bad / "docs" / "architecture.md"
                arch.write_text(
                    arch.read_text(encoding="utf-8") + "\n" + bad_block + "\n",
                    encoding="utf-8",
                )
                self._assert_has_finding(docs.check(repo_bad), "DOC-MERMAID", "docs/architecture.md")

    def test_m4_files_comply_with_future_annotations_and_boundary_patterns(self) -> None:
        cfg = json.loads(
            (helpers.REPO_ROOT / "config" / "public_boundary.json").read_text(encoding="utf-8")
        )
        abs_regexes = [re.compile(pat) for pat in cfg["abs_path_patterns"]]
        secret_regexes = [re.compile(pat) for pat in cfg["secret_patterns"]]
        abstract_term = self._abstract_term()

        for rel in ("scripts/archcheck/docs.py", "tests/test_docs.py"):
            content = (helpers.REPO_ROOT / rel).read_text(encoding="utf-8")
            first_line = content.splitlines()[0]
            self.assertEqual(first_line, "from __future__ import annotations")
            self.assertNotIn(abstract_term, content)
            for rx in abs_regexes:
                self.assertIsNone(rx.search(content), msg=f"abs path hit in {rel}")
            for rx in secret_regexes:
                self.assertIsNone(rx.search(content), msg=f"secret hit in {rel}")

        terms_text = (helpers.REPO_ROOT / "config" / "terms.json").read_text(encoding="utf-8")
        for rx in abs_regexes:
            self.assertIsNone(rx.search(terms_text))
        for rx in secret_regexes:
            self.assertIsNone(rx.search(terms_text))

        py_files = [
            p for p in iter_worktree_unignored_files(helpers.REPO_ROOT) if p.endswith(".py")
        ]
        self.assertIn("scripts/archcheck/docs.py", py_files)
        self.assertIn("tests/test_docs.py", py_files)


if __name__ == "__main__":
    unittest.main()
