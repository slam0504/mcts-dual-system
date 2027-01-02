from __future__ import annotations

import contextlib
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any, Dict, Iterator

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
SCRATCH_LOOP_HARDENING_ROOT = REPO_ROOT / ".scratch" / "loop-hardening"

if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from mcts_engine.memory_bridge import MemoryConfig, load_dual_memory

def _build_shared_token() -> str:
    return "_".join(("lh", "m2", "integration", "token"))


SHARED_TOKEN = _build_shared_token()


def _resolve_rag_harness_root() -> Path:
    env_root = os.environ.get("RAG_HARNESS_ROOT", "").strip()
    if env_root:
        return Path(env_root)
    return Path(__file__).resolve().parents[2] / "rag-harness"


@contextlib.contextmanager
def _workspace_temp_dir() -> Iterator[Path]:
    SCRATCH_LOOP_HARDENING_ROOT.mkdir(parents=True, exist_ok=True)
    try:
        with tempfile.TemporaryDirectory(dir=str(SCRATCH_LOOP_HARDENING_ROOT)) as tmp_dir:
            yield Path(tmp_dir)
    finally:
        for candidate in (SCRATCH_LOOP_HARDENING_ROOT, REPO_ROOT / ".scratch"):
            try:
                candidate.rmdir()
            except OSError:
                break


def _write_text(path: Path, content: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(content)
    return path


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _extract_meta(entry: str) -> Dict[str, Any]:
    marker = " | meta="
    if marker not in entry:
        raise AssertionError(f"missing structured meta suffix in: {entry!r}")
    _, raw_json = entry.rsplit(marker, 1)
    data = json.loads(raw_json)
    if not isinstance(data, dict):
        raise AssertionError(f"meta payload must be an object: {data!r}")
    return data


def _build_profile(
    *,
    project_id: str,
    doc_id_pattern: str,
    binding_file: Path,
) -> Dict[str, Any]:
    return {
        "profile_version": 1,
        "project_id": project_id,
        "display_name": f"Integration Profile {project_id}",
        "knowledge_roots": ["docs"],
        "doc_globs": ["*.md", "**/*.md"],
        "exclude_globs": ["_*.md", "**/_*.md"],
        "owners": [f"{project_id}-team"],
        "doc_id_pattern": doc_id_pattern,
        "document_types": ["adr", "note"],
        "statuses": ["draft", "approved", "superseded", "deprecated"],
        "inactive_statuses": ["superseded", "deprecated"],
        "approved_status": "approved",
        "draft_status": "draft",
        "required_frontmatter": [
            "title",
            "doc_id",
            "document_type",
            "status",
            "owner",
        ],
        "hashable_source_kinds": ["local_owner_doc"],
        "config_binding": {
            "file": str(binding_file),
            "docs_path_key": "docs_path",
            "repo_path_key": None,
        },
        "chunking": {"max_chars": 1500},
    }


class MemoryBridgeTwAdapterIntegrationTests(unittest.TestCase):
    """Real tw_adapter.py integration tests against an isolated multi-corpus SQLite index."""

    def setUp(self) -> None:
        self.rag_harness_root = _resolve_rag_harness_root()
        self.rag_cli = self.rag_harness_root / "setup" / "rag-lib" / "rag.py"
        self.tw_adapter = (
            self.rag_harness_root / "setup" / "rag-lib" / "teamwork" / "tw_adapter.py"
        )
        if not self.rag_cli.is_file():
            raise AssertionError(
                "rag-harness rag.py not found (set RAG_HARNESS_ROOT if located elsewhere)"
            )
        if not self.tw_adapter.is_file():
            raise AssertionError(
                "rag-harness tw_adapter.py not found (set RAG_HARNESS_ROOT if located elsewhere)"
            )

    def _build_isolated_index(self, root: Path) -> Path:
        local_docs = root / "local_docs"
        owner_spec = _write_text(
            local_docs / "owner-spec.md",
            "Line 1 owner specification\nLine 2 immutable constraint\n",
        )
        valid_sha = _sha256_file(owner_spec)
        bad_sha = "0" * 64

        binding_file = _write_text(
            root / "binding.json",
            json.dumps({"docs_path": str(local_docs)}, ensure_ascii=False),
        )
        prof_a_path = _write_text(
            root / "proj-a.profile.json",
            json.dumps(
                _build_profile(
                    project_id="proj-a",
                    doc_id_pattern=r"^(SHARED|PA)-[0-9]{3}$",
                    binding_file=binding_file,
                ),
                ensure_ascii=False,
            ),
        )
        prof_b_path = _write_text(
            root / "proj-b.profile.json",
            json.dumps(
                _build_profile(
                    project_id="proj-b",
                    doc_id_pattern=r"^(SHARED|PB)-[0-9]{3}$",
                    binding_file=binding_file,
                ),
                ensure_ascii=False,
            ),
        )

        proj_a = root / "proj_a"
        _write_text(
            proj_a / "docs" / "SHARED-001.md",
            (
                "---\n"
                'title: "Project A approved verified shared doc"\n'
                'doc_id: "SHARED-001"\n'
                'document_type: "adr"\n'
                'status: "approved"\n'
                'owner: "proj-a-team"\n'
                "supersedes: []\n"
                "sources:\n"
                '  - id: "S01"\n'
                '    kind: "local_owner_doc"\n'
                '    ref: "owner-spec.md"\n'
                '    lines: "L1-L2"\n'
                f'    sha256: "{valid_sha}"\n'
                '    role: "spec"\n'
                "---\n\n"
                f"# SHARED-001 (proj-a)\n\n{SHARED_TOKEN} approved verified rule.\n"
            ),
        )
        _write_text(
            proj_a / "docs" / "PA-002.md",
            (
                "---\n"
                'title: "Project A approved not-applicable doc"\n'
                'doc_id: "PA-002"\n'
                'document_type: "note"\n'
                'status: "approved"\n'
                'owner: "proj-a-team"\n'
                "supersedes: []\n"
                "sources:\n"
                '  - id: "S01"\n'
                '    kind: "owner_statement"\n'
                '    date: "2026-10-01"\n'
                '    channel: "review"\n'
                '    role: "owner"\n'
                '    summary: "Approved rule"\n'
                "---\n\n"
                f"# PA-002\n\n{SHARED_TOKEN} approved na rule.\n"
            ),
        )
        _write_text(
            proj_a / "docs" / "PA-003.md",
            (
                "---\n"
                'title: "Project A draft doc"\n'
                'doc_id: "PA-003"\n'
                'document_type: "note"\n'
                'status: "draft"\n'
                'owner: "proj-a-team"\n'
                "supersedes: []\n"
                "---\n\n"
                f"# PA-003\n\n{SHARED_TOKEN} draft note.\n"
            ),
        )
        _write_text(
            proj_a / "docs" / "PA-004.md",
            (
                "---\n"
                'title: "Project A superseded doc"\n'
                'doc_id: "PA-004"\n'
                'document_type: "adr"\n'
                'status: "approved"\n'
                'owner: "proj-a-team"\n'
                "supersedes: []\n"
                "sources:\n"
                '  - id: "S01"\n'
                '    kind: "owner_statement"\n'
                '    date: "2026-10-02"\n'
                '    channel: "review"\n'
                '    role: "legacy"\n'
                '    summary: "Superseded by PA-005"\n'
                "---\n\n"
                f"# PA-004\n\n{SHARED_TOKEN} superseded rule.\n"
            ),
        )
        _write_text(
            proj_a / "docs" / "PA-005.md",
            (
                "---\n"
                'title: "Project A superseder doc"\n'
                'doc_id: "PA-005"\n'
                'document_type: "adr"\n'
                'status: "approved"\n'
                'owner: "proj-a-team"\n'
                'supersedes: ["PA-004"]\n'
                "sources:\n"
                '  - id: "S01"\n'
                '    kind: "owner_statement"\n'
                '    date: "2026-10-03"\n'
                '    channel: "review"\n'
                '    role: "replacement"\n'
                '    summary: "Replaces PA-004"\n'
                "---\n\n"
                f"# PA-005\n\n{SHARED_TOKEN} active replacement rule.\n"
            ),
        )
        _write_text(
            proj_a / "docs" / "PA-006.md",
            (
                "---\n"
                'title: "Project A hash mismatch doc"\n'
                'doc_id: "PA-006"\n'
                'document_type: "adr"\n'
                'status: "approved"\n'
                'owner: "proj-a-team"\n'
                "supersedes: []\n"
                "sources:\n"
                '  - id: "S01"\n'
                '    kind: "local_owner_doc"\n'
                '    ref: "owner-spec.md"\n'
                '    lines: "L1-L2"\n'
                f'    sha256: "{bad_sha}"\n'
                '    role: "tampered"\n'
                "---\n\n"
                f"# PA-006\n\n{SHARED_TOKEN} tampered rule.\n"
            ),
        )

        proj_b = root / "proj_b"
        _write_text(
            proj_b / "docs" / "SHARED-001.md",
            (
                "---\n"
                'title: "Project B draft doc with same doc_id"\n'
                'doc_id: "SHARED-001"\n'
                'document_type: "note"\n'
                'status: "draft"\n'
                'owner: "proj-b-team"\n'
                "supersedes: []\n"
                "---\n\n"
                f"# SHARED-001 (proj-b)\n\n{SHARED_TOKEN} draft cross-project note.\n"
            ),
        )

        db_path = root / "rag.sqlite"
        shared_db = Path.home() / ".local" / "share" / "rag-harness" / "rag.sqlite"
        self.assertNotEqual(db_path.resolve(), shared_db.resolve())

        env = dict(os.environ)
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        proc = subprocess.run(
            [
                sys.executable,
                "-B",
                str(self.rag_cli),
                "index",
                "--db",
                str(db_path),
                "--corpus",
                f"{prof_a_path}:{proj_a}",
                "--corpus",
                f"{prof_b_path}:{proj_b}",
            ],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(
            proc.returncode,
            0,
            msg=f"rag.py index failed:\nstdout={proc.stdout}\nstderr={proc.stderr}",
        )
        return db_path

    def test_planner_splits_real_tw_adapter_constraints_and_excluded_items(self) -> None:
        with _workspace_temp_dir() as root:
            db_path = self._build_isolated_index(root)

            cfg = MemoryConfig(
                rag_enabled=True,
                rag_root=str(self.rag_harness_root),
                rag_db=str(db_path),
                timeout=10.0,
            )
            self.assertEqual(cfg.rag_subcommand, "planner")
            res = load_dual_memory(cfg, SHARED_TOKEN, environ={"PYTHONDONTWRITEBYTECODE": "1"})

            self.assertEqual(res.rag_status, "ok")
            self.assertEqual(res.ac_status, "disabled")
            self.assertEqual(res.warnings, ())

            constraint_prefixes = {item.split("]", 1)[0] + "]" for item in res.constraints}
            self.assertEqual(
                constraint_prefixes,
                {"[proj-a:SHARED-001]", "[proj-a:PA-002]", "[proj-a:PA-005]"},
            )

            excluded_by_key = {
                (meta["project"], meta["doc_id"]): meta
                for meta in (_extract_meta(item) for item in res.retrieved_data)
            }
            self.assertEqual(
                set(excluded_by_key.keys()),
                {
                    ("proj-a", "PA-003"),
                    ("proj-a", "PA-004"),
                    ("proj-a", "PA-006"),
                    ("proj-b", "SHARED-001"),
                },
            )

            draft_a = excluded_by_key[("proj-a", "PA-003")]
            self.assertEqual(draft_a["status"], "draft")
            self.assertEqual(draft_a["presentation"], "draft")
            self.assertEqual(draft_a["reason"], "not_approved")

            sup_a = excluded_by_key[("proj-a", "PA-004")]
            self.assertEqual(sup_a["status"], "approved")
            self.assertEqual(sup_a["presentation"], "superseded")
            self.assertEqual(sup_a["superseded_by"], ["PA-005"])
            self.assertEqual(sup_a["reason"], "superseded")

            mismatch_a = excluded_by_key[("proj-a", "PA-006")]
            self.assertEqual(mismatch_a["status"], "approved")
            self.assertEqual(mismatch_a["presentation"], "active")
            self.assertEqual(mismatch_a["verification_state"], "SOURCE_HASH_MISMATCH")
            self.assertEqual(mismatch_a["reason"], "verification_failed")

            draft_b = excluded_by_key[("proj-b", "SHARED-001")]
            self.assertEqual(draft_b["status"], "draft")
            self.assertEqual(draft_b["presentation"], "draft")
            self.assertEqual(draft_b["reason"], "not_approved")

    def test_explorer_routes_all_real_tw_adapter_hits_to_retrieved_data(self) -> None:
        with _workspace_temp_dir() as root:
            db_path = self._build_isolated_index(root)

            cfg = MemoryConfig(
                rag_enabled=True,
                rag_root=str(self.rag_harness_root),
                rag_db=str(db_path),
                rag_subcommand="explorer",
                timeout=10.0,
            )
            res = load_dual_memory(cfg, SHARED_TOKEN, environ={"PYTHONDONTWRITEBYTECODE": "1"})

            self.assertEqual(res.rag_status, "ok")
            self.assertEqual(res.constraints, ())
            self.assertGreaterEqual(len(res.retrieved_data), 1)
            metas = [_extract_meta(item) for item in res.retrieved_data]
            keys = {(m["project"], m["doc_id"]) for m in metas}
            self.assertIn(("proj-a", "SHARED-001"), keys)
            for meta in metas:
                self.assertEqual(meta["source"], "explorer.hits")
                self.assertEqual(meta["reason"], "explorer_mode")
                self.assertIn("status", meta)
                self.assertIn("presentation", meta)
                self.assertIn("verification_state", meta)
                self.assertIn("superseded_by", meta)


if __name__ == "__main__":
    unittest.main()
