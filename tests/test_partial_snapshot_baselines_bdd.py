from __future__ import annotations

import concurrent.futures
import contextlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List, Mapping, Optional, Sequence, Set, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
SCRIPTS_DIR = REPO_ROOT / "scripts"
SCHEMAS_DIR = REPO_ROOT / "schemas"
TESTS_DIR = Path(__file__).resolve().parent
BENCHMARK_SCRIPT = SCRIPTS_DIR / "benchmark_baselines.py"
VERIFY_ARCH_SCRIPT = SCRIPTS_DIR / "verify_arch.py"

if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import benchmark_baselines as bench_mod

from mcts_engine import overlay, schema_check
from mcts_engine.adapter import KevClientProtocol
from mcts_engine.config import EngineConfig, load_config
from mcts_engine.engine import ActionRoutedFastEvaluator, DecisionEngine, StepClock
from mcts_engine.errors import ContractViolation, System1Unavailable, UnsafePrivatePath
from mcts_engine.generators import (
    DEFAULT_EXECUTOR_TEMPERATURE,
    DEFAULT_POLICY_TEMPERATURE,
    RecordingFinalExecutor,
    ScriptedPolicyGenerator,
)
from mcts_engine.local_llm_server import LocalChatServer
from mcts_engine.models import (
    Candidate,
    ChoiceResult,
    NoulResult,
    ScoreResult,
    StateSnapshot,
)
from mcts_engine.overlay import PRIVATE_DIR_ENV
from mcts_engine.rollback import ROLLBACK_ENV_VAR
from mcts_engine.tree import TreeManager, normalize_score


def record_data_source(
    test_case: unittest.TestCase,
    case_id: str,
    mode: str,
    detail: str,
) -> None:
    """Append a data-sources.jsonl record when running under ac_trace.py."""
    run_dir = os.environ.get("AC_RUN_DIR")
    if not run_dir:
        return
    tid = "::".join(test_case.id().rsplit(".", 1))
    row = {"case": case_id, "test": tid, "mode": mode, "detail": detail}
    with (Path(run_dir) / "data-sources.jsonl").open(
        "a", encoding="utf-8", newline="\n"
    ) as fh:
        fh.write(json.dumps(row, ensure_ascii=False) + "\n")


@contextlib.contextmanager
def _isolated_scratch_dir() -> Iterator[Path]:
    """Create and clean a temporary directory strictly inside <REPO_ROOT>/.scratch."""
    scratch_root = REPO_ROOT / ".scratch"
    created_root = not scratch_root.exists()
    scratch_root.mkdir(parents=True, exist_ok=True)
    try:
        with tempfile.TemporaryDirectory(prefix="mctssb_", dir=str(scratch_root)) as tmp_dir:
            yield Path(tmp_dir)
    finally:
        if created_root and scratch_root.exists():
            try:
                if not any(scratch_root.iterdir()):
                    scratch_root.rmdir()
            except OSError:
                pass


def _write_utf8(path: Path, content: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(content)
    return path


def _l2_only_config_dict(
    *,
    max_iterations: int = 6,
    top_k: int = 2,
    fallback_strategy: str = "local_lightweight_model",
) -> Dict[str, Any]:
    return {
        "schema_version": 1,
        "search": {
            "max_iterations": max_iterations,
            "ucb1_c": 1.414,
            "top_k": top_k,
        },
        "early_stopping": {
            "viability_fail_threshold": 0.15,
            "goal_reached_threshold": 0.95,
        },
        "system1": {
            "model_id": "kev-4b",
        },
        "latency_budget": {
            "per_round_ms": 1500,
            "full_run_max_seconds": 30.0,
        },
        "fallback": {
            "strategy": fallback_strategy,
        },
        "rollback": {
            "env_var": ROLLBACK_ENV_VAR,
            "check_before_each_iteration": True,
            "max_effect_seconds": 3.0,
        },
        "shadow_mode": {
            "mode": "l2_only",
            "shadow_only": False,
            "enables_l1_traffic": False,
            "decision_applied": False,
            "finding_c_permitted": False,
            "calibration_gate": {
                "ece_max": 0.05,
            },
        },
        "overlay": {
            "private_dir_env": PRIVATE_DIR_ENV,
            "on_unavailable": "fail_closed",
        },
    }


def _shadow_config_dict(*, max_iterations: int = 4, top_k: int = 2) -> Dict[str, Any]:
    return {
        "schema_version": 1,
        "search": {
            "max_iterations": max_iterations,
            "ucb1_c": 1.414,
            "top_k": top_k,
        },
        "early_stopping": {
            "viability_fail_threshold": 0.10,
            "goal_reached_threshold": 0.95,
        },
        "system1": {
            "model_id": "kev-0.8b",
        },
        "latency_budget": {
            "per_round_ms": 1500,
            "full_run_max_seconds": 30.0,
        },
        "fallback": {
            "strategy": "local_lightweight_model",
        },
        "rollback": {
            "env_var": ROLLBACK_ENV_VAR,
            "check_before_each_iteration": True,
            "max_effect_seconds": 5.0,
        },
        "shadow_mode": {
            "mode": "shadow",
            "shadow_only": True,
            "enables_l1_traffic": False,
            "decision_applied": False,
            "finding_c_permitted": False,
            "calibration_gate": {
                "ece_max": 0.04,
            },
        },
        "overlay": {
            "private_dir_env": PRIVATE_DIR_ENV,
            "on_unavailable": "fail_closed",
        },
    }


class _DeterministicLocalEvaluator:
    """Offline LocalEvaluatorProtocol stub for DecisionEngine fault tests."""

    def __init__(self, score_table: Optional[Mapping[str, float]] = None) -> None:
        self._score_table = dict(score_table or {"a0": 6.4, "a1": 7.8, "a2": 5.2})

    def choice(
        self,
        state: StateSnapshot,
        candidates: Sequence[Candidate],
        top_k: int,
    ) -> ChoiceResult:
        del state
        probs: Dict[str, float] = {}
        total = 0.0
        for idx, cand in enumerate(candidates):
            w = float(self._score_table.get(cand.action_id, 5.0 - 0.1 * idx))
            probs[cand.action_id] = w
            total += w
        norm_probs = {k: round(v / total, 6) for k, v in probs.items()}
        ranked = tuple(
            c.action_id
            for c in sorted(
                candidates,
                key=lambda c: (norm_probs[c.action_id], c.action_id),
                reverse=True,
            )[:top_k]
        )
        return ChoiceResult(
            probabilities=norm_probs,
            ranked_top_k=ranked,
            selected_choice=ranked[0],
            source="local_lightweight_model",
            latency_ms=1.0,
        )

    def noul(self, state: StateSnapshot) -> NoulResult:
        del state
        return NoulResult(
            viability_probability=0.92,
            goal_probability=0.25,
            outcome="continue",
            early_stop=False,
            applied_thresholds={"viability_fail": 0.15, "goal_reached": 0.95},
            source="local_lightweight_model",
            latency_ms=1.0,
        )

    def score(self, state: StateSnapshot) -> ScoreResult:
        leaf = "a0"
        if state.history:
            leaf = state.history[-1].split(":", 1)[0].strip()
        raw = float(self._score_table.get(leaf, 6.0))
        final_score = round(min(10.0, max(1.0, raw + min(1.5, 0.35 * state.depth))), 4)
        return ScoreResult(
            score=final_score,
            normalized_value=normalize_score(final_score),
            source="local_lightweight_model",
            latency_ms=1.0,
        )


class _FaultInjectingPolicyGenerator:
    """PolicyGeneratorProtocol stub raising a configured exception on call k."""

    def __init__(
        self,
        *,
        fail_on_call: Optional[int] = None,
        exc_factory: Optional[Callable[[int], Exception]] = None,
    ) -> None:
        self._fail_on_call = fail_on_call
        self._exc_factory = exc_factory
        self._call_count = 0

    def generate_candidates(
        self,
        snapshot: StateSnapshot,
        *,
        temperature: float = DEFAULT_POLICY_TEMPERATURE,
    ) -> Sequence[Candidate]:
        del snapshot, temperature
        self._call_count += 1
        if self._fail_on_call is not None and self._call_count == self._fail_on_call:
            if self._exc_factory is not None:
                raise self._exc_factory(self._call_count)
            raise TimeoutError(f"injected policy timeout at call {self._call_count}")
        return (
            Candidate(action_id="a0", description=f"round-{self._call_count}-a0"),
            Candidate(action_id="a1", description=f"round-{self._call_count}-a1"),
            Candidate(action_id="a2", description=f"round-{self._call_count}-a2"),
        )


class _FaultInjectingFinalExecutor:
    """FinalExecutorProtocol stub raising RuntimeError on execute()."""

    def __init__(self, exc_message: str = "injected executor runtime error") -> None:
        self._exc_message = exc_message

    def execute(
        self,
        golden_trajectory: Sequence[str],
        final_snapshot: StateSnapshot,
        *,
        temperature: float = DEFAULT_EXECUTOR_TEMPERATURE,
    ) -> str:
        del golden_trajectory, final_snapshot, temperature
        raise RuntimeError(self._exc_message)


class _FailingShadowClient:
    """KevClientProtocol stub raising System1Unavailable on every call."""

    def __init__(self) -> None:
        self.call_count = 0

    def system_one(
        self,
        state: Any,
        questions: Mapping[str, Mapping[str, Any]],
        *,
        model: Optional[str] = None,
        one_question_per_request: Optional[bool] = None,
        timeout: Optional[float] = None,
    ) -> Dict[str, Any]:
        del state, questions, model, one_question_per_request, timeout
        self.call_count += 1
        raise System1Unavailable("injected shadow side-channel failure")


def _run_cli_subprocess(
    args: Sequence[str],
    *,
    cwd: Path,
    private_dir_value: str,
    runtime_cred: str,
) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONPATH"] = str(SRC_DIR)
    env[PRIVATE_DIR_ENV] = private_dir_value
    env["MCTS_SYSTEM2_API_KEY"] = runtime_cred
    env[ROLLBACK_ENV_VAR] = "1"
    return subprocess.run(
        [sys.executable, "-m", "mcts_engine", *args],
        cwd=str(cwd),
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )


def _snapshot_public_files(repo_root: Path) -> Set[str]:
    if not repo_root.exists():
        return set()
    return {
        p.relative_to(repo_root).as_posix()
        for p in repo_root.rglob("*")
        if p.is_file() and ".private" not in p.parts
    }


class PartialSnapshotBaselinesBddTests(unittest.TestCase):
    """BDD acceptance tests for MCTSSB_S01_1 .. MCTSSB_S03_1."""

    def test_MCTSSB_S01_1_partial_snapshot_preserved_on_l2_faults_and_cli_save(
        self,
    ) -> None:
        record_data_source(
            self,
            "MCTSSB_S01_1",
            "fake",
            "Real DecisionEngine with fault-injected PolicyGenerator/FinalExecutor and LocalChatServer CLI --save-search-tree in .scratch/",
        )
        cfg = load_config(_l2_only_config_dict(max_iterations=6, top_k=2), schema_dir=SCHEMAS_DIR)

        # 1. PolicyGenerator TimeoutError at round 3 -> 2 rounds expanded (1 + 2*3 = 7 nodes)
        policy_timeout = _FaultInjectingPolicyGenerator(
            fail_on_call=3,
            exc_factory=lambda r: TimeoutError(f"policy timeout round {r}"),
        )
        eng_timeout = DecisionEngine(
            cfg,
            policy_timeout,
            RecordingFinalExecutor(),
            local_evaluator=_DeterministicLocalEvaluator(),
            clock=StepClock(initial=0.0, step_on_read=0.01),
            schema_dir=SCHEMAS_DIR,
        )
        self.assertIsNone(eng_timeout.last_partial_search_tree_snapshot)
        with self.assertRaises(TimeoutError) as ctx_timeout:
            eng_timeout.run("goal-policy-timeout", tree_id="tree-timeout-r3")

        # AC-ASSERT: MCTSSB_S01_1 DecisionEngine preserves schema-valid partial snapshot on PolicyGenerator TimeoutError/RuntimeError and FinalExecutor RuntimeError, resets on next run(), and CLI --save-search-tree writes .private/ snapshot on failure
        self.assertIn("policy timeout round 3", str(ctx_timeout.exception))
        snap_timeout = eng_timeout.last_partial_search_tree_snapshot
        self.assertIsNotNone(snap_timeout)
        assert snap_timeout is not None
        schema_check.assert_valid(snap_timeout, "search-tree.schema.json", schema_dir=SCHEMAS_DIR)
        self.assertEqual(snap_timeout["tree_id"], "tree-timeout-r3")
        self.assertEqual(snap_timeout["iteration"], 2)
        self.assertEqual(len(snap_timeout["nodes"]), 7)
        self.assertGreaterEqual(len(snap_timeout["golden_trajectory"]), 2)

        # Next run() resets last_partial_search_tree_snapshot at entry (even if pre-tree validation fails)
        with self.assertRaises(ContractViolation):
            eng_timeout.run("goal-reset-invalid", tree_id="")
        self.assertIsNone(eng_timeout.last_partial_search_tree_snapshot)

        # 2. PolicyGenerator RuntimeError at round 2 -> 1 round expanded (1 + 3 = 4 nodes)
        policy_rt = _FaultInjectingPolicyGenerator(
            fail_on_call=2,
            exc_factory=lambda r: RuntimeError(f"policy runtime error round {r}"),
        )
        eng_rt = DecisionEngine(
            cfg,
            policy_rt,
            RecordingFinalExecutor(),
            local_evaluator=_DeterministicLocalEvaluator(),
            clock=StepClock(initial=0.0, step_on_read=0.01),
            schema_dir=SCHEMAS_DIR,
        )
        with self.assertRaises(RuntimeError) as ctx_rt:
            eng_rt.run("goal-policy-runtime", tree_id="tree-runtime-r2")
        self.assertIn("policy runtime error round 2", str(ctx_rt.exception))
        snap_rt = eng_rt.last_partial_search_tree_snapshot
        self.assertIsNotNone(snap_rt)
        assert snap_rt is not None
        schema_check.assert_valid(snap_rt, "search-tree.schema.json", schema_dir=SCHEMAS_DIR)
        self.assertEqual(snap_rt["iteration"], 1)
        self.assertEqual(len(snap_rt["nodes"]), 4)

        # Successful subsequent run() also keeps last_partial_search_tree_snapshot as None
        cfg_ok = load_config(_l2_only_config_dict(max_iterations=1, top_k=2), schema_dir=SCHEMAS_DIR)
        eng_reset_ok = DecisionEngine(
            cfg_ok,
            _FaultInjectingPolicyGenerator(fail_on_call=1),
            RecordingFinalExecutor(),
            local_evaluator=_DeterministicLocalEvaluator(),
            clock=StepClock(initial=0.0, step_on_read=0.01),
            schema_dir=SCHEMAS_DIR,
        )
        with self.assertRaises(TimeoutError):
            eng_reset_ok.run("goal-fail-then-succeed", tree_id="tree-fail-first")
        self.assertIsNotNone(eng_reset_ok.last_partial_search_tree_snapshot)
        eng_reset_ok._policy_generator = ScriptedPolicyGenerator(
            default_candidates=(
                Candidate(action_id="a0", description="ok-a0"),
                Candidate(action_id="a1", description="ok-a1"),
            )
        )
        ok_res = eng_reset_ok.run("goal-fail-then-succeed", tree_id="tree-succeed-second")
        self.assertTrue(ok_res.viable)
        self.assertIsNone(eng_reset_ok.last_partial_search_tree_snapshot)

        # 3. FinalExecutor RuntimeError after 3 iterations -> all 10 nodes preserved
        cfg_exec = load_config(_l2_only_config_dict(max_iterations=3, top_k=2), schema_dir=SCHEMAS_DIR)
        eng_exec = DecisionEngine(
            cfg_exec,
            _FaultInjectingPolicyGenerator(fail_on_call=None),
            _FaultInjectingFinalExecutor("executor boom after convergence"),
            local_evaluator=_DeterministicLocalEvaluator(),
            clock=StepClock(initial=0.0, step_on_read=0.01),
            schema_dir=SCHEMAS_DIR,
        )
        with self.assertRaises(RuntimeError) as ctx_exec:
            eng_exec.run("goal-exec-fault", tree_id="tree-exec-fault")
        self.assertIn("executor boom", str(ctx_exec.exception))
        snap_exec = eng_exec.last_partial_search_tree_snapshot
        self.assertIsNotNone(snap_exec)
        assert snap_exec is not None
        schema_check.assert_valid(snap_exec, "search-tree.schema.json", schema_dir=SCHEMAS_DIR)
        self.assertEqual(snap_exec["iteration"], 3)
        self.assertEqual(len(snap_exec["nodes"]), 10)

        # 4. export_search_tree failure during exception handling must NOT mask original exception
        eng_export_fail = DecisionEngine(
            cfg_exec,
            _FaultInjectingPolicyGenerator(fail_on_call=None),
            _FaultInjectingFinalExecutor("primary executor failure"),
            local_evaluator=_DeterministicLocalEvaluator(),
            clock=StepClock(initial=0.0, step_on_read=0.01),
            schema_dir=SCHEMAS_DIR / "nonexistent-schema-dir",
        )
        with self.assertRaises(RuntimeError) as ctx_primary:
            eng_export_fail.run("goal-export-fail", tree_id="tree-export-fail")
        self.assertIn("primary executor failure", str(ctx_primary.exception))
        self.assertIsNone(eng_export_fail.last_partial_search_tree_snapshot)

        # 5. CLI run --save-search-tree writes partial snapshot to .private/ on round-2 failure
        with _isolated_scratch_dir() as scratch:
            repo_root = scratch / "repo"
            private_dir = repo_root / ".private"
            repo_root.mkdir(parents=True, exist_ok=True)
            private_dir.mkdir(parents=True, exist_ok=True)
            cfg_path = _write_utf8(
                scratch / "l2_cfg.json",
                json.dumps(
                    _l2_only_config_dict(
                        max_iterations=4,
                        top_k=2,
                        fallback_strategy="heuristic_rules",
                    ),
                    indent=2,
                ),
            )
            server = LocalChatServer()
            server.start()
            self.addCleanup(server.stop)
            server.queue_candidates(
                [
                    {"action_id": "a0", "description": "branch zero", "probability": 0.8},
                    {"action_id": "a1", "description": "branch one", "probability": 0.6},
                    {"action_id": "a2", "description": "branch two", "probability": 0.2},
                ]
            )
            server.queue_http_error(500, json.dumps({"error": "round2_failure"}))

            cred = "-".join(["mctssb", "cli", "cred", "01"])
            proc = _run_cli_subprocess(
                [
                    "run",
                    "--goal",
                    "Test partial snapshot CLI persistence",
                    "--config",
                    str(cfg_path),
                    "--system1",
                    "fake",
                    "--system2-url",
                    server.base_url,
                    "--system2-max-retries",
                    "0",
                    "--tree-id",
                    "tree-cli-partial",
                    "--repo-root",
                    str(repo_root),
                    "--no-save-trajectory",
                    "--save-search-tree",
                ],
                cwd=repo_root,
                private_dir_value=str(private_dir),
                runtime_cred=cred,
            )
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("ContractViolation", proc.stderr)
            self.assertNotIn(cred, proc.stdout + proc.stderr)
            partial_file = private_dir / "search-tree-tree-cli-partial.json"
            self.assertTrue(partial_file.is_file(), msg=proc.stderr)
            doc = json.loads(partial_file.read_text(encoding="utf-8"))
            schema_check.assert_valid(doc, "search-tree.schema.json", schema_dir=SCHEMAS_DIR)
            self.assertEqual(doc["tree_id"], "tree-cli-partial")
            self.assertEqual(doc["iteration"], 1)
            self.assertEqual(len(doc["nodes"]), 4)
            self.assertEqual(_snapshot_public_files(repo_root), set())

            # 6. Partial snapshot write failure emits sanitized diagnostic without masking original exception
            if hasattr(os, "geteuid") and os.geteuid() != 0:
                ro_sub = private_dir / "ro_sub"
                ro_sub.mkdir(parents=True, exist_ok=True)
                ro_sub.chmod(0o500)
                try:
                    server.queue_candidates(
                        [
                            {"action_id": "a0", "description": "branch zero", "probability": 0.8},
                            {"action_id": "a1", "description": "branch one", "probability": 0.6},
                            {"action_id": "a2", "description": "branch two", "probability": 0.2},
                        ]
                    )
                    server.queue_http_error(500, json.dumps({"error": "round2_write_fail"}))
                    wfail_proc = _run_cli_subprocess(
                        [
                            "run",
                            "--goal",
                            "Test partial snapshot write diagnostic",
                            "--config",
                            str(cfg_path),
                            "--system1",
                            "fake",
                            "--system2-url",
                            server.base_url,
                            "--system2-max-retries",
                            "0",
                            "--tree-id",
                            "tree-cli-write-fail",
                            "--repo-root",
                            str(repo_root),
                            "--no-save-trajectory",
                            "--save-search-tree",
                            "--search-tree-rel-path",
                            "ro_sub/tree-cli-write-fail.json",
                        ],
                        cwd=repo_root,
                        private_dir_value=str(private_dir),
                        runtime_cred=cred,
                    )
                    self.assertNotEqual(wfail_proc.returncode, 0)
                    self.assertIn("ContractViolation", wfail_proc.stderr)
                    self.assertIn(
                        "partial_search_tree_snapshot_write_failed: PermissionError",
                        wfail_proc.stderr,
                    )
                    self.assertNotIn(str(private_dir), wfail_proc.stdout + wfail_proc.stderr)
                    self.assertNotIn("ro_sub", wfail_proc.stdout + wfail_proc.stderr)
                    self.assertNotIn(cred, wfail_proc.stdout + wfail_proc.stderr)
                finally:
                    ro_sub.chmod(0o700)

    def test_MCTSSB_S01_2_private_fail_closed_o_excl_and_shadow_isolation(
        self,
    ) -> None:
        record_data_source(
            self,
            "MCTSSB_S01_2",
            "fake",
            "Forced public mode KEV_HARNESS_PRIVATE_DIR='', O_EXCL target pre-existence, and Shadow Mode System1Unavailable isolation in .scratch/",
        )
        with _isolated_scratch_dir() as scratch:
            repo_root = scratch / "repo"
            private_dir = repo_root / ".private"
            repo_root.mkdir(parents=True, exist_ok=True)
            private_dir.mkdir(parents=True, exist_ok=True)
            cfg_path = _write_utf8(
                scratch / "l2_cfg.json",
                json.dumps(
                    _l2_only_config_dict(
                        max_iterations=4,
                        top_k=2,
                        fallback_strategy="heuristic_rules",
                    ),
                    indent=2,
                ),
            )
            cred = "-".join(["mctssb", "redline", "cred", "02"])

            server = LocalChatServer()
            server.start()
            self.addCleanup(server.stop)

            # (1) Forced public mode KEV_HARNESS_PRIVATE_DIR="" -> fail-closed & zero public residuals
            req_before_pub = server.request_count
            pub_before = _snapshot_public_files(repo_root)
            pub_proc = _run_cli_subprocess(
                [
                    "run",
                    "--goal",
                    "Forced public mode check",
                    "--config",
                    str(cfg_path),
                    "--system1",
                    "fake",
                    "--system2-url",
                    server.base_url,
                    "--tree-id",
                    "tree-forced-pub",
                    "--repo-root",
                    str(repo_root),
                    "--no-save-trajectory",
                    "--save-search-tree",
                ],
                cwd=repo_root,
                private_dir_value="",
                runtime_cred=cred,
            )
            # AC-ASSERT: MCTSSB_S01_2 forced public mode fails closed with zero public files, O_EXCL refuses overwrite of existing partial snapshot, and Shadow failure zero-pollutes L2 search tree
            self.assertNotEqual(pub_proc.returncode, 0)
            self.assertIn("ForcedPublicMode", pub_proc.stderr)
            self.assertEqual(server.request_count, req_before_pub)
            self.assertEqual(_snapshot_public_files(repo_root), pub_before)

            # (2) Existing target file in .private/ -> O_EXCL rejects overwrite on failure & preserves original bytes and exception
            existing_rel = "search-tree-existing-partial.json"
            existing_path = private_dir / existing_rel
            sentinel_bytes = b'{"sentinel": "must-not-overwrite"}\n'
            existing_path.write_bytes(sentinel_bytes)

            with self.assertRaises(UnsafePrivatePath):
                overlay.atomic_write_private_json(
                    private_dir,
                    existing_rel,
                    {"schema_version": 1, "tampered": True},
                )
            self.assertEqual(existing_path.read_bytes(), sentinel_bytes)

            req_before_excl = server.request_count
            excl_proc = _run_cli_subprocess(
                [
                    "run",
                    "--goal",
                    "Existing snapshot O_EXCL check",
                    "--config",
                    str(cfg_path),
                    "--system1",
                    "fake",
                    "--system2-url",
                    server.base_url,
                    "--system2-max-retries",
                    "0",
                    "--tree-id",
                    "tree-excl",
                    "--repo-root",
                    str(repo_root),
                    "--no-save-trajectory",
                    "--save-search-tree",
                    "--search-tree-rel-path",
                    existing_rel,
                ],
                cwd=repo_root,
                private_dir_value=str(private_dir),
                runtime_cred=cred,
            )
            self.assertNotEqual(excl_proc.returncode, 0)
            self.assertIn("UnsafePrivatePath", excl_proc.stderr)
            self.assertEqual(server.request_count, req_before_excl)
            self.assertEqual(existing_path.read_bytes(), sentinel_bytes)

        # (3) Shadow Mode continuous failure & degradation zero-pollutes L2 tree & partial snapshot
        shadow_cfg = load_config(_shadow_config_dict(max_iterations=4, top_k=2), schema_dir=SCHEMAS_DIR)
        l2_baseline_cfg = load_config(_l2_only_config_dict(max_iterations=4, top_k=2), schema_dir=SCHEMAS_DIR)
        cands = (
            Candidate(action_id="a0", description="s-a0"),
            Candidate(action_id="a1", description="s-a1"),
            Candidate(action_id="a2", description="s-a2"),
        )
        healthy_shadow = DecisionEngine(
            shadow_cfg,
            ScriptedPolicyGenerator(default_candidates=cands),
            RecordingFinalExecutor(),
            system1_client=ActionRoutedFastEvaluator(model="kev-0.8b"),
            local_evaluator=_DeterministicLocalEvaluator(),
            clock=StepClock(initial=0.0, step_on_read=0.01),
            schema_dir=SCHEMAS_DIR,
        )
        healthy_res = healthy_shadow.run("shadow-iso-goal", tree_id="shadow-iso-tree")

        failing_client = _FailingShadowClient()
        failing_shadow = DecisionEngine(
            shadow_cfg,
            ScriptedPolicyGenerator(default_candidates=cands),
            RecordingFinalExecutor(),
            system1_client=failing_client,
            local_evaluator=_DeterministicLocalEvaluator(),
            clock=StepClock(initial=0.0, step_on_read=0.01),
            schema_dir=SCHEMAS_DIR,
        )
        failing_res = failing_shadow.run("shadow-iso-goal", tree_id="shadow-iso-tree")
        self.assertGreater(failing_client.call_count, 0)
        degraded_count = sum(1 for obs in failing_shadow.shadow_observations if obs.degraded)
        self.assertTrue(degraded_count > 0 or len(failing_shadow.shadow_errors) > 0)
        self.assertEqual(healthy_res.search_tree_snapshot, failing_res.search_tree_snapshot)
        self.assertEqual(healthy_res.golden_trajectory, failing_res.golden_trajectory)
        self.assertEqual(healthy_res.iterations, failing_res.iterations)

        # Partial snapshot under failing shadow side-channel matches pure L2 partial snapshot identically
        l2_fault_engine = DecisionEngine(
            l2_baseline_cfg,
            _FaultInjectingPolicyGenerator(fail_on_call=3),
            RecordingFinalExecutor(),
            local_evaluator=_DeterministicLocalEvaluator(),
            clock=StepClock(initial=0.0, step_on_read=0.01),
            schema_dir=SCHEMAS_DIR,
        )
        with self.assertRaises(TimeoutError):
            l2_fault_engine.run("shadow-partial-iso", tree_id="tree-partial-iso")

        shadow_fault_client = _FailingShadowClient()
        shadow_fault_engine = DecisionEngine(
            shadow_cfg,
            _FaultInjectingPolicyGenerator(fail_on_call=3),
            RecordingFinalExecutor(),
            system1_client=shadow_fault_client,
            local_evaluator=_DeterministicLocalEvaluator(),
            clock=StepClock(initial=0.0, step_on_read=0.01),
            schema_dir=SCHEMAS_DIR,
        )
        with self.assertRaises(TimeoutError):
            shadow_fault_engine.run("shadow-partial-iso", tree_id="tree-partial-iso")
        self.assertIsNotNone(l2_fault_engine.last_partial_search_tree_snapshot)
        self.assertEqual(
            shadow_fault_engine.last_partial_search_tree_snapshot,
            l2_fault_engine.last_partial_search_tree_snapshot,
        )

        # Combination test: Shadow actually runs and fails during deferred evaluation, then FinalExecutor fails
        l2_exec_fault_engine = DecisionEngine(
            l2_baseline_cfg,
            _FaultInjectingPolicyGenerator(fail_on_call=None),
            _FaultInjectingFinalExecutor("injected executor failure after shadow faults"),
            local_evaluator=_DeterministicLocalEvaluator(),
            clock=StepClock(initial=0.0, step_on_read=0.01),
            schema_dir=SCHEMAS_DIR,
        )
        with self.assertRaises(RuntimeError) as l2_exec_ctx:
            l2_exec_fault_engine.run("shadow-partial-exec-iso", tree_id="tree-partial-exec-iso")
        self.assertIn("injected executor failure", str(l2_exec_ctx.exception))

        shadow_exec_client = _FailingShadowClient()
        shadow_exec_engine = DecisionEngine(
            shadow_cfg,
            _FaultInjectingPolicyGenerator(fail_on_call=None),
            _FaultInjectingFinalExecutor("injected executor failure after shadow faults"),
            system1_client=shadow_exec_client,
            local_evaluator=_DeterministicLocalEvaluator(),
            clock=StepClock(initial=0.0, step_on_read=0.01),
            schema_dir=SCHEMAS_DIR,
        )
        with self.assertRaises(RuntimeError) as shadow_exec_ctx:
            shadow_exec_engine.run("shadow-partial-exec-iso", tree_id="tree-partial-exec-iso")
        self.assertIn("injected executor failure", str(shadow_exec_ctx.exception))
        self.assertGreater(shadow_exec_client.call_count, 0)
        self.assertGreater(len(shadow_exec_engine.shadow_observations), 0)
        self.assertGreater(
            sum(1 for obs in shadow_exec_engine.shadow_observations if obs.degraded),
            0,
        )
        self.assertIsNotNone(l2_exec_fault_engine.last_partial_search_tree_snapshot)
        self.assertIsNotNone(shadow_exec_engine.last_partial_search_tree_snapshot)
        assert shadow_exec_engine.last_partial_search_tree_snapshot is not None
        schema_check.assert_valid(
            shadow_exec_engine.last_partial_search_tree_snapshot,
            "search-tree.schema.json",
            schema_dir=SCHEMAS_DIR,
        )
        self.assertEqual(
            shadow_exec_engine.last_partial_search_tree_snapshot,
            l2_exec_fault_engine.last_partial_search_tree_snapshot,
        )

    def test_MCTSSB_S02_1_benchmark_baselines_deterministic_and_rejects_invalid_args(
        self,
    ) -> None:
        record_data_source(
            self,
            "MCTSSB_S02_1",
            "fake",
            "Subprocess execution of scripts/benchmark_baselines.py --seed 42 --budgets 8,16 --trials 5 --json twice plus invalid args and --out in .scratch/",
        )
        env = dict(os.environ)
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env["PYTHONPATH"] = str(SRC_DIR)

        cmd = [
            sys.executable,
            str(BENCHMARK_SCRIPT),
            "--seed",
            "42",
            "--budgets",
            "8,16",
            "--trials",
            "5",
            "--json",
        ]
        run1 = subprocess.run(
            cmd,
            cwd=str(REPO_ROOT),
            env=env,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        run2 = subprocess.run(
            cmd,
            cwd=str(REPO_ROOT),
            env=env,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )

        # AC-ASSERT: MCTSSB_S02_1 benchmark_baselines.py emits deterministic mcts-baseline-bench/1 JSON with l2_only_isolation=true, zero_l1_calls=true, 3x4 metrics, and rejects invalid --trials/--budgets with non-zero exit
        self.assertEqual(run1.returncode, 0, msg=run1.stderr or run1.stdout)
        self.assertEqual(run2.returncode, 0, msg=run2.stderr or run2.stdout)
        self.assertEqual(run1.stdout, run2.stdout)

        doc = json.loads(run1.stdout)
        self.assertEqual(doc["schema_version"], "mcts-baseline-bench/1")
        self.assertTrue(doc["l2_only_isolation"])
        self.assertTrue(doc["zero_l1_calls"])
        self.assertEqual(doc["total_l1_calls"], 0)
        self.assertEqual(doc["seed"], 42)
        self.assertEqual(doc["budgets"], [8, 16])
        self.assertEqual(doc["trials_per_cell"], 5)

        expected_landscapes = ("unimodal", "shallow_trap", "deep_multistep")
        expected_baselines = ("Single", "Best-of-N", "Sequential", "MCTS")
        expected_metrics = (
            "mean_best_score",
            "win_rate",
            "mean_convergence_step",
            "mean_budget_used",
        )
        for ls in expected_landscapes:
            self.assertIn(ls, doc["by_landscape_budget"])
            self.assertIn(ls, doc["landscape_summary"])
            for b in (8, 16):
                cell = doc["by_landscape_budget"][ls][f"budget_{b}"]
                for baseline in expected_baselines:
                    self.assertIn(baseline, cell)
                    for metric_key in expected_metrics:
                        self.assertIn(metric_key, cell[baseline])

        with _isolated_scratch_dir() as scratch:
            out_file = scratch / "bench_out.json"
            out_proc = subprocess.run(
                [
                    sys.executable,
                    str(BENCHMARK_SCRIPT),
                    "--seed",
                    "42",
                    "--budgets",
                    "8,16",
                    "--trials",
                    "5",
                    "--out",
                    str(out_file),
                ],
                cwd=str(REPO_ROOT),
                env=env,
                capture_output=True,
                text=True,
                timeout=60,
                check=False,
            )
            self.assertEqual(out_proc.returncode, 0, msg=out_proc.stderr)
            self.assertTrue(out_file.is_file())
            self.assertEqual(json.loads(out_file.read_text(encoding="utf-8")), doc)

        for bad_flags in (
            ["--trials", "0"],
            ["--trials", "-3"],
            ["--budgets", "0"],
            ["--budgets", "8,-1"],
            ["--budgets", ""],
            ["--budgets", "8,bad"],
        ):
            bad_proc = subprocess.run(
                [sys.executable, str(BENCHMARK_SCRIPT), *bad_flags],
                cwd=str(REPO_ROOT),
                env=env,
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )
            self.assertNotEqual(
                bad_proc.returncode,
                0,
                msg=f"expected non-zero exit for {bad_flags!r}, got 0",
            )

        # Independent profiling verification for exact budget accounting (R1-01) and zero L1/FastEvaluator calls (R1-04)
        eval_code = bench_mod.evaluate_landscape_score.__code__
        l1_filenames = {"adapter.py", "transport.py", "fake_evaluator.py", "engine.py"}
        l1_class_markers = ("FastEvaluator", "SystemOne", "KevAdapter", "ParallelEvaluator")
        src_dir_str = str(SRC_DIR.resolve())

        def _profile_run(fn: Callable[[], Any]) -> Tuple[Any, int, int]:
            eval_calls = 0
            l1_calls_observed = 0

            def _profiler(frame: Any, event: str, arg: Any) -> None:
                nonlocal eval_calls, l1_calls_observed
                del arg
                if event != "call":
                    return
                code = frame.f_code
                if code is eval_code:
                    eval_calls += 1
                fname = code.co_filename or ""
                if code.co_name == "system_one":
                    l1_calls_observed += 1
                    return
                if src_dir_str in fname and os.path.basename(fname) in l1_filenames:
                    l1_calls_observed += 1
                    return
                self_obj = frame.f_locals.get("self")
                if self_obj is not None:
                    cls_name = type(self_obj).__name__
                    if any(marker in cls_name for marker in l1_class_markers):
                        l1_calls_observed += 1

            prev_profiler = sys.getprofile()
            sys.setprofile(_profiler)
            try:
                res = fn()
            finally:
                sys.setprofile(prev_profiler)
            return res, eval_calls, l1_calls_observed

        runners = {
            "Single": bench_mod.run_single_baseline,
            "Best-of-N": bench_mod.run_best_of_n_baseline,
            "Sequential": bench_mod.run_sequential_baseline,
            "MCTS": bench_mod.run_mcts_baseline,
        }
        expected_total_evals = 0
        for ls in expected_landscapes:
            for b in (8, 16, 32):
                for t_idx in range(5):
                    trial_spec = bench_mod.build_trial_spec(ls, t_idx, base_seed=42)
                    for b_name in expected_baselines:
                        outcome, actual_evals, observed_l1 = _profile_run(
                            lambda r=runners[b_name], s=trial_spec, bg=b: r(s, bg)
                        )
                        self.assertEqual(
                            actual_evals,
                            outcome.budget_used,
                            msg=f"{ls} budget={b} trial={t_idx} {b_name}: actual_evals={actual_evals} != budget_used={outcome.budget_used}",
                        )
                        self.assertLessEqual(actual_evals, b)
                        self.assertEqual(outcome.l1_calls, 0)
                        self.assertEqual(observed_l1, 0)
                        if b in (8, 16):
                            expected_total_evals += actual_evals

        bench_payload, bench_eval_calls, bench_l1_calls = _profile_run(
            lambda: bench_mod.run_benchmark(seed=42, budgets=(8, 16), trials=5)
        )
        self.assertEqual(bench_payload["total_l1_calls"], 0)
        self.assertEqual(bench_l1_calls, 0)
        self.assertEqual(bench_eval_calls, expected_total_evals)

    def test_MCTSSB_S03_1_existing_suite_and_verify_arch_pass(self) -> None:
        record_data_source(
            self,
            "MCTSSB_S03_1",
            "fake",
            "Subprocess execution of all existing unittest modules (excluding self to avoid recursion) and scripts/verify_arch.py --all",
        )
        existing_modules = [
            f"tests.{p.stem}"
            for p in sorted((REPO_ROOT / "tests").glob("test_*.py"))
            if p.name != Path(__file__).name
        ]
        self.assertGreater(len(existing_modules), 0)

        test_env = dict(os.environ)
        test_env["PYTHONDONTWRITEBYTECODE"] = "1"
        test_env["PYTHONPATH"] = f"{SRC_DIR}{os.pathsep}{TESTS_DIR}"

        arch_env = dict(os.environ)
        arch_env["PYTHONDONTWRITEBYTECODE"] = "1"
        arch_env["PYTHONPATH"] = str(SRC_DIR)

        heavy_modules = (
            "tests.test_bdd_trace",
            "tests.test_boundary",
            "tests.test_docs",
            "tests.test_features",
            "tests.test_integration",
            "tests.test_schemas",
        )
        heavy_set = set(heavy_modules)
        batches: List[List[str]] = [[m] for m in heavy_modules if m in existing_modules]
        fast_batch = [m for m in existing_modules if m not in heavy_set]
        if fast_batch:
            batches.append(fast_batch)

        scratch_root = REPO_ROOT / ".scratch"
        created_scratch_root = not scratch_root.exists()
        scratch_root.mkdir(parents=True, exist_ok=True)

        def _run_batch(mods: List[str]) -> subprocess.CompletedProcess:
            return subprocess.run(
                [sys.executable, "-m", "unittest", *mods, "-v"],
                cwd=str(REPO_ROOT),
                env=test_env,
                capture_output=True,
                text=True,
                timeout=1200,
                check=False,
            )

        try:
            with concurrent.futures.ThreadPoolExecutor(
                max_workers=len(batches)
            ) as pool:
                batch_procs = list(pool.map(_run_batch, batches))
        finally:
            if created_scratch_root and scratch_root.exists():
                try:
                    if not any(scratch_root.iterdir()):
                        scratch_root.rmdir()
                except OSError:
                    pass

        arch_proc = subprocess.run(
            [sys.executable, str(VERIFY_ARCH_SCRIPT), "--all"],
            cwd=str(REPO_ROOT),
            env=arch_env,
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )

        # AC-ASSERT: MCTSSB_S03_1 existing unittest suite and scripts/verify_arch.py --all both exit 0 without regression
        for batch_mods, suite_proc in zip(batches, batch_procs):
            self.assertEqual(
                suite_proc.returncode,
                0,
                msg=(
                    f"existing suite batch {batch_mods!r} failed:\n"
                    f"{suite_proc.stdout[-1500:]}\n{suite_proc.stderr[-1500:]}"
                ),
            )
        self.assertEqual(
            arch_proc.returncode,
            0,
            msg=f"verify_arch --all failed:\n{arch_proc.stdout}\n{arch_proc.stderr}",
        )


if __name__ == "__main__":
    unittest.main()
