from __future__ import annotations

import importlib
import json
import os
import sys
import threading
import types
import unittest
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
SCHEMAS_DIR = REPO_ROOT / "schemas"

if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from mcts_engine.active_gate import RuntimeVersionTuple, compute_config_fingerprint
from mcts_engine.config import EngineConfig, load_config
from mcts_engine.engine import ActionRoutedFastEvaluator, DecisionEngine
from mcts_engine.errors import ContractViolation
from mcts_engine.generators import (
    DeadlineRecordingFinalExecutor,
    DeadlineScriptedPolicyGenerator,
)
from mcts_engine.kevh_bridge import KevhRedlineGuard, run_with_redline_guard
from mcts_engine.local_llm_server import LocalChatServer
from mcts_engine.models import Candidate, EngineResult, StateSnapshot
from mcts_engine.overlay import PRIVATE_DIR_ENV
from mcts_engine.rollback import MODE_ACTIVE, MODE_SHADOW, ROLLBACK_ENV_VAR
from mcts_engine.system2_gateway import (
    HttpChatGateway,
    HttpFinalExecutor,
    HttpPolicyGenerator,
)
from tests import helpers


def _record_source(test_case: unittest.TestCase, case_id: str, detail: str) -> None:
    run_dir = os.environ.get("AC_RUN_DIR")
    if not run_dir:
        return
    tid = "::".join(test_case.id().rsplit(".", 1))
    row = {"case": case_id, "test": tid, "mode": "fake", "detail": detail}
    with (Path(run_dir) / "data-sources.jsonl").open(
        "a", encoding="utf-8", newline="\n"
    ) as fh:
        fh.write(json.dumps(row, ensure_ascii=False) + "\n")


class _KevhModuleScope:
    """Restore sys.path and sys.modules['kevh*'] cleanly after each test."""

    def __init__(
        self,
        *,
        prepend_sys_path: Optional[Path] = None,
        inject_modules: Optional[Dict[str, types.ModuleType]] = None,
    ) -> None:
        self._prepend_sys_path = prepend_sys_path
        self._inject_modules = inject_modules
        self._orig_sys_path: List[str] = []
        self._saved_kevh_modules: Dict[str, Any] = {}

    def __enter__(self) -> _KevhModuleScope:
        self._orig_sys_path = list(sys.path)
        self._saved_kevh_modules = {
            name: mod
            for name, mod in sys.modules.items()
            if name == "kevh" or name.startswith("kevh.")
        }
        for name in list(self._saved_kevh_modules.keys()):
            del sys.modules[name]
        if self._prepend_sys_path is not None:
            sys.path.insert(0, str(self._prepend_sys_path))
        if self._inject_modules is not None:
            for name, mod in self._inject_modules.items():
                sys.modules[name] = mod
        importlib.invalidate_caches()
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        for name in list(sys.modules.keys()):
            if name == "kevh" or name.startswith("kevh."):
                del sys.modules[name]
        for name, mod in self._saved_kevh_modules.items():
            sys.modules[name] = mod
        sys.path[:] = self._orig_sys_path
        importlib.invalidate_caches()


def _make_engine_config(mode: str, *, max_iterations: int = 1) -> EngineConfig:
    if mode == MODE_SHADOW:
        shadow_block: Dict[str, Any] = {
            "mode": MODE_SHADOW,
            "shadow_only": True,
            "enables_l1_traffic": False,
            "decision_applied": False,
            "finding_c_permitted": False,
            "calibration_gate": {"ece_max": 0.04},
        }
    else:
        shadow_block = {
            "mode": MODE_ACTIVE,
            "shadow_only": False,
            "enables_l1_traffic": True,
            "decision_applied": True,
            "finding_c_permitted": False,
            "calibration_gate": {"ece_max": 0.04},
        }

    raw: Dict[str, Any] = {
        "schema_version": 1,
        "search": {
            "max_iterations": max_iterations,
            "ucb1_c": 1.414,
            "top_k": 2,
        },
        "early_stopping": {
            "viability_fail_threshold": 0.10,
            "goal_reached_threshold": 0.95,
        },
        "system1": {"model_id": "kev-4b"},
        "latency_budget": {
            "per_round_ms": 1500,
            "full_run_max_seconds": 5.0,
        },
        "fallback": {"strategy": "heuristic_rules"},
        "rollback": {
            "env_var": ROLLBACK_ENV_VAR,
            "check_before_each_iteration": True,
            "max_effect_seconds": 5.0,
        },
        "shadow_mode": shadow_block,
        "overlay": {
            "private_dir_env": PRIVATE_DIR_ENV,
            "on_unavailable": "fail_closed",
        },
    }
    return load_config(raw, schema_dir=SCHEMAS_DIR)


def _active_gate_kwargs(
    cfg: EngineConfig,
    *,
    dataset_fingerprint: str = "ds-kevh-int-v1",
) -> Dict[str, Any]:
    vt = RuntimeVersionTuple(
        model_version=cfg.system1.model_id,
        config_fingerprint=compute_config_fingerprint(cfg),
        dataset_fingerprint=dataset_fingerprint,
    )
    return {
        "promotion_report": {
            "schema_version": 1,
            "model_version": vt.model_version,
            "config_fingerprint": vt.config_fingerprint,
            "dataset_fingerprint": vt.dataset_fingerprint,
            "sample_count": 20,
            "ece": 0.02,
            "abstain_rate": 0.10,
            "abstain_count": 2,
            "abstain_denominator": 20,
            "post_fallback_calls": 0,
            "human_approved": True,
            "can_promote": True,
            "recommendation": "promote",
        },
        "approval_record": {
            "model_version": vt.model_version,
            "config_fingerprint": vt.config_fingerprint,
            "dataset_fingerprint": vt.dataset_fingerprint,
            "approved": True,
            "approved_by": "test-reviewer",
            "approval_ref": "APR-TEST-KEVH-001",
        },
        "runtime_version_tuple": vt,
    }


class _CountingSystem1Client:
    """Thread-safe counting KevClientProtocol test double."""

    def __init__(self, *, model: str = "kev-4b") -> None:
        self.model = model
        self._lock = threading.Lock()
        self.total_calls = 0

    def system_one(
        self,
        state: Any,
        questions: Mapping[str, Mapping[str, Any]],
        *,
        model: Optional[str] = None,
        one_question_per_request: Optional[bool] = None,
        timeout: Optional[float] = None,
    ) -> Dict[str, Any]:
        del state, one_question_per_request, timeout
        used_model = self.model if model is None else model
        answers: Dict[str, Dict[str, Any]] = {}
        for qid, qspec in questions.items():
            qtype = str(qspec.get("type", ""))
            if qtype == "choice":
                criteria = qspec.get("criteria")
                cids = list(criteria.keys()) if isinstance(criteria, Mapping) else []
                probs = (
                    {cid: round(1.0 / len(cids), 6) for cid in cids} if cids else {}
                )
                answers[qid] = {
                    "question_id": qid,
                    "type": "choice",
                    "choice": cids[0] if cids else "",
                    "probabilities": probs,
                }
            elif qtype == "noul":
                answers[qid] = {
                    "question_id": qid,
                    "type": "noul",
                    "noul": 0.98 if qid == "goal_completion" else 0.95,
                }
            elif qtype == "score":
                answers[qid] = {
                    "question_id": qid,
                    "type": "score",
                    "score": 8.5,
                }
            else:
                raise ContractViolation(f"Unsupported question type: {qtype!r}")

        with self._lock:
            self.total_calls += 1

        return {
            "model": used_model,
            "backend": "counting-fake-system1",
            "isolation_mode": "one_question_per_request",
            "request_count": len(questions),
            "answers": answers,
            "latency_ms": 1.0,
        }


def _create_fake_kevh_on_scratch(scratch: Path) -> Tuple[Path, Path]:
    site_dir = scratch / "site"
    pkg_dir = site_dir / "kevh"
    pkg_dir.mkdir(parents=True, exist_ok=True)
    (pkg_dir / "__init__.py").write_text(
        "from __future__ import annotations\n",
        encoding="utf-8",
    )
    redline_src = "\n".join(
        [
            "from __future__ import annotations",
            "",
            "import json",
            "from pathlib import Path",
            "from typing import Any, Dict, Optional, Union",
            "",
            "",
            "class RedlineViolation(ValueError):",
            '    """Fake redline violation."""',
            "",
            "",
            "def assert_l1(",
            "    node_id: str,",
            "    path: Optional[Union[Path, str]] = None,",
            "    *,",
            "    repo_root: Optional[Union[Path, str]] = None,",
            ") -> Dict[str, Any]:",
            "    if repo_root is None:",
            '        raise RedlineViolation("explicit repo_root is required")',
            "    root = Path(repo_root).resolve()",
            '    if (root / "pyproject.toml").exists():',
            '        raise RedlineViolation("misidentified host repository")',
            '    reg_file = Path(path).resolve() if path is not None else (root / "nodes.json")',
            '    registry = json.loads(reg_file.read_text(encoding="utf-8"))',
            "    if node_id not in registry:",
            '        raise RedlineViolation(f"unknown node: {node_id}")',
            "    entry = dict(registry[node_id])",
            '    if entry.get("tier") != "L1":',
            '        raise RedlineViolation(f"non-L1 node rejected: {node_id}")',
            "    return entry",
            "",
        ]
    )
    (pkg_dir / "redline.py").write_text(redline_src, encoding="utf-8")

    kevh_root = scratch / "kevh_repo"
    kevh_root.mkdir(parents=True, exist_ok=True)
    (kevh_root / "nodes.json").write_text(
        json.dumps(
            {
                "L1-MCTS-01": {"node_id": "L1-MCTS-01", "tier": "L1"},
                "L0-AUTH-01": {"node_id": "L0-AUTH-01", "tier": "L0"},
                "WF-09": {"node_id": "WF-09", "tier": "L2"},
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    return site_dir, kevh_root


class KevhIntegrationTests(unittest.TestCase):
    """Acceptance and sandbox tests for MCTSP3_S15_1."""

    def test_MCTSP3_S15_1_redline_guard_blocks_non_l1_with_zero_downstream_calls(
        self,
    ) -> None:
        _record_source(
            self,
            "MCTSP3_S15_1",
            "fake kevh in .scratch/ with counting System 1, counting Shadow, and LocalChatServer + HttpChatGateway",
        )
        scratch = helpers.make_scratch_dir(prefix="kevh-s15-1-")
        self.addCleanup(helpers.cleanup_scratch_dir, scratch)
        site_dir, kevh_root = _create_fake_kevh_on_scratch(scratch)

        server = LocalChatServer()
        server.start()
        self.addCleanup(server.stop)

        gateway = HttpChatGateway(
            server.base_url,
            model="sys2-kevh-integration",
            timeout=5.0,
            max_retries=0,
        )
        policy_gen = HttpPolicyGenerator(gateway)
        final_exec = HttpFinalExecutor(gateway)

        active_s1 = ActionRoutedFastEvaluator(
            model="kev-4b",
            default_noul=(0.95, 0.98),
            default_score=7.5,
        )
        shadow_s1 = _CountingSystem1Client()

        active_cfg = _make_engine_config(MODE_ACTIVE, max_iterations=1)
        active_engine = DecisionEngine(
            active_cfg,
            policy_gen,
            final_exec,
            system1_client=active_s1,
            schema_dir=SCHEMAS_DIR,
            **_active_gate_kwargs(active_cfg),
        )
        shadow_engine = DecisionEngine(
            _make_engine_config(MODE_SHADOW, max_iterations=1),
            policy_gen,
            final_exec,
            system1_client=shadow_s1,
            schema_dir=SCHEMAS_DIR,
        )

        # Queue valid L1 responses upfront so any unguarded dispatch does not fail with malformed JSON.
        server.queue_candidates(
            [
                {
                    "action_id": "act_l1_ok",
                    "description": "Execute compliant L1 action [goal_reached]",
                    "probability": 0.9,
                }
            ]
        )
        server.queue_chat_content("Active L1 final decision")

        with _KevhModuleScope(prepend_sys_path=site_dir):
            guard = KevhRedlineGuard(repo_root=kevh_root)

            # AC-ASSERT: MCTSP3_S15_1 non-L1 nodes raise ContractViolation before DecisionEngine.run with 0 System 1, Shadow, and LocalChatServer calls while L1 runs normally
            for idx, blocked_node in enumerate(("L0-AUTH-01", "WF-09", "UNKNOWN-NODE")):
                with self.assertRaises(ContractViolation):
                    run_with_redline_guard(
                        guard,
                        blocked_node,
                        active_engine,
                        f"Blocked active node {blocked_node}",
                        tree_id=f"tree-s15-active-blocked-{idx}",
                    )
                with self.assertRaises(ContractViolation):
                    guard.run_guarded(
                        blocked_node,
                        shadow_engine,
                        f"Blocked shadow node {blocked_node}",
                        tree_id=f"tree-s15-shadow-blocked-{idx}",
                    )

            self.assertEqual(active_s1.total_calls, 0)
            self.assertEqual(shadow_s1.total_calls, 0)
            self.assertEqual(server.request_count, 0)

            active_res = run_with_redline_guard(
                guard,
                "L1-MCTS-01",
                active_engine,
                "Compliant L1 active run",
                tree_id="tree-s15-active-l1",
            )
            self.assertIsInstance(active_res, EngineResult)
            self.assertTrue(active_res.viable)
            self.assertIsNotNone(active_res.final_output)
            self.assertTrue(bool(str(active_res.final_output).strip()))
            self.assertGreater(active_s1.total_calls, 0)
            self.assertGreater(server.request_count, 0)

            server.queue_candidates(
                [
                    {
                        "action_id": "act_l1_shadow",
                        "description": "Execute compliant L1 shadow action [goal_reached]",
                        "probability": 0.9,
                    }
                ]
            )
            server.queue_chat_content("Shadow L1 final decision")
            requests_before_shadow = server.request_count

            shadow_res = guard.run_guarded(
                "L1-MCTS-01",
                shadow_engine,
                "Compliant L1 shadow run",
                tree_id="tree-s15-shadow-l1",
            )
            self.assertIsInstance(shadow_res, EngineResult)
            self.assertTrue(shadow_res.viable)
            self.assertIsNotNone(shadow_res.final_output)
            self.assertTrue(bool(str(shadow_res.final_output).strip()))
            self.assertGreater(shadow_s1.total_calls, 0)
            self.assertGreater(len(shadow_engine.shadow_observations), 0)
            self.assertGreater(server.request_count, requests_before_shadow)

    def test_in_memory_zero_downstream_calls_without_bind_or_disk(self) -> None:
        """Pure in-memory sandbox check without TCP bind() or disk writes."""

        class _MemRedlineViolation(ValueError):
            pass

        def _mem_assert_l1(
            node_id: str,
            path: Any = None,
            *,
            repo_root: Any = None,
        ) -> Dict[str, Any]:
            del path
            if repo_root is None:
                raise _MemRedlineViolation("missing repo_root")
            if node_id == "L1-MCTS-01":
                return {"node_id": node_id, "tier": "L1"}
            raise _MemRedlineViolation(f"rejected {node_id}")

        kevh_mod = types.ModuleType("kevh")
        kevh_mod.__path__ = []  # type: ignore[attr-defined]
        redline_mod = types.ModuleType("kevh.redline")
        redline_mod.RedlineViolation = _MemRedlineViolation  # type: ignore[attr-defined]
        redline_mod.assert_l1 = _mem_assert_l1  # type: ignore[attr-defined]
        kevh_mod.redline = redline_mod  # type: ignore[attr-defined]

        policy_gen = DeadlineScriptedPolicyGenerator(
            default_candidates=(
                Candidate("act_mem_l1", "Compliant action [goal_reached]", 0.9),
            )
        )
        final_exec = DeadlineRecordingFinalExecutor()
        active_s1 = ActionRoutedFastEvaluator(
            model="kev-4b",
            default_noul=(0.95, 0.98),
            default_score=7.5,
        )
        shadow_s1 = _CountingSystem1Client()

        active_cfg = _make_engine_config(MODE_ACTIVE, max_iterations=1)
        active_engine = DecisionEngine(
            active_cfg,
            policy_gen,
            final_exec,
            system1_client=active_s1,
            schema_dir=SCHEMAS_DIR,
            **_active_gate_kwargs(active_cfg),
        )
        shadow_engine = DecisionEngine(
            _make_engine_config(MODE_SHADOW, max_iterations=1),
            policy_gen,
            final_exec,
            system1_client=shadow_s1,
            schema_dir=SCHEMAS_DIR,
        )

        with _KevhModuleScope(
            inject_modules={"kevh": kevh_mod, "kevh.redline": redline_mod}
        ):
            guard = KevhRedlineGuard(repo_root=Path("."))
            for bad_id in ("L0-AUTH-01", "WF-09", "UNKNOWN-MEM"):
                with self.assertRaises(ContractViolation):
                    run_with_redline_guard(
                        guard, bad_id, active_engine, "Blocked", tree_id="mem-blk-a"
                    )
                with self.assertRaises(ContractViolation):
                    guard.run_guarded(
                        bad_id, shadow_engine, "Blocked", tree_id="mem-blk-s"
                    )

            self.assertEqual(active_s1.total_calls, 0)
            self.assertEqual(shadow_s1.total_calls, 0)
            self.assertEqual(policy_gen.call_count, 0)
            self.assertEqual(final_exec.call_count, 0)

            res_a = run_with_redline_guard(
                guard, "L1-MCTS-01", active_engine, "Allowed active", tree_id="mem-ok-a"
            )
            self.assertTrue(res_a.viable)
            self.assertTrue(bool(str(res_a.final_output).strip()))
            self.assertGreater(active_s1.total_calls, 0)
            self.assertGreater(policy_gen.call_count, 0)
            self.assertGreater(final_exec.call_count, 0)

            res_s = guard.run_guarded(
                "L1-MCTS-01", shadow_engine, "Allowed shadow", tree_id="mem-ok-s"
            )
            self.assertTrue(res_s.viable)
            self.assertTrue(bool(str(res_s.final_output).strip()))
            self.assertGreater(shadow_s1.total_calls, 0)
            self.assertGreater(len(shadow_engine.shadow_observations), 0)


if __name__ == "__main__":
    unittest.main()
