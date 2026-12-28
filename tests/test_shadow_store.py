from __future__ import annotations

import io
import json
import math
import os
import sys
import unittest
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List, Sequence

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
TESTS_DIR = Path(__file__).resolve().parent
FIXTURES_DIR = REPO_ROOT / "fixtures"
SCHEMAS_DIR = REPO_ROOT / "schemas"

if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

import helpers
from mcts_engine import __main__ as cli_main
from mcts_engine import calibration, shadow_store
from mcts_engine.config import load_config
from mcts_engine.engine import DecisionEngine
from mcts_engine.errors import (
    ContractViolation,
    ForcedPublicMode,
    PrivateDirUnavailable,
    UnsafePrivatePath,
)
from mcts_engine.fake_evaluator import FakeFastEvaluator
from mcts_engine.local_llm_server import LocalChatServer
from mcts_engine.local_server import LocalSystemOneServer
from mcts_engine.models import (
    Candidate,
    ChoiceResult,
    NoulResult,
    ScoreResult,
    StateSnapshot,
)
from mcts_engine.overlay import PRIVATE_DIR_ENV
from mcts_engine.parallel import ChildNodeEvaluation, RoundEvaluation
from mcts_engine.rollback import ROLLBACK_ENV_VAR
from mcts_engine.shadow import FIXED_SHADOW_FLAGS


def _sample_observations(prefix: str = "tree-m11") -> List[shadow_store.ShadowObservation]:
    return [
        shadow_store.ShadowObservation(
            sample_id=f"{prefix}:root:act_a",
            predicted_probability=0.90,
            tree_id=prefix,
            node_id="root",
            action_id="act_a",
            recorded_at="2026-12-28T00:00:00Z",
            stop_reason="goal_reached",
            viable=True,
        ),
        shadow_store.ShadowObservation(
            sample_id=f"{prefix}:root:act_b",
            predicted_probability=0.10,
            tree_id=prefix,
            node_id="root",
            action_id="act_b",
            recorded_at="2026-12-28T00:00:00Z",
            stop_reason="goal_reached",
            viable=True,
        ),
    ]


class ShadowObservationDomainTests(unittest.TestCase):
    """Pure domain validation and metric tests for ShadowObservation."""

    def test_persistence_rate_normal_and_fail_closed_on_empty_or_inconsistent(self) -> None:
        self.assertEqual(shadow_store.compute_shadow_obs_persistence_rate(3, 3), 1.0)
        self.assertEqual(shadow_store.compute_shadow_obs_persistence_rate(4, 2), 0.5)
        self.assertEqual(shadow_store.compute_shadow_obs_persistence_rate(2, 0), 0.0)

        for bad_attempted, bad_persisted in (
            (0, 0),
            (-1, 0),
            (2, -1),
            (2, 3),
            (True, 1),
            (1, True),
        ):
            with self.assertRaises(ContractViolation):
                shadow_store.compute_shadow_obs_persistence_rate(
                    bad_attempted, bad_persisted
                )

    def test_observation_rejects_nonfinite_and_invalid_shadow_flags(self) -> None:
        for bad_prob in (math.nan, math.inf, -math.inf, -0.01, 1.01, True, "0.5"):
            with self.assertRaises(ContractViolation):
                shadow_store.ShadowObservation(
                    sample_id="s-1",
                    predicted_probability=bad_prob,  # type: ignore[arg-type]
                    tree_id="tree-1",
                    node_id="root",
                    recorded_at="2026-12-28T00:00:00Z",
                )

        with self.assertRaises(ContractViolation):
            shadow_store.ShadowObservation(
                sample_id="s-2",
                predicted_probability=0.5,
                tree_id="tree-1",
                node_id="root",
                recorded_at="2026-12-28T00:00:00Z",
                shadow_only=False,
            )

        tampered_flags = dict(FIXED_SHADOW_FLAGS)
        tampered_flags["enables_l1_traffic"] = True
        with self.assertRaises(ContractViolation):
            shadow_store.ShadowObservation(
                sample_id="s-3",
                predicted_probability=0.5,
                tree_id="tree-1",
                node_id="root",
                recorded_at="2026-12-28T00:00:00Z",
                safety_flags=tampered_flags,
            )

    def test_observation_rejects_sensitive_local_paths(self) -> None:
        sensitive_paths = (
            "/" + "Users" + "/alice/secret",
            "/" + "home" + "/bob/secret",
            "/" + "tmp" + "/leak.jsonl",
        )
        for bad_path in sensitive_paths:
            with self.assertRaises(ContractViolation):
                shadow_store.ShadowObservation(
                    sample_id=bad_path,
                    predicted_probability=0.5,
                    tree_id="tree-1",
                    node_id="root",
                    recorded_at="2026-12-28T00:00:00Z",
                )

    def test_validate_rel_path_rejects_traversal_absolute_control_and_tmp(self) -> None:
        tmp_target = "/" + "tmp" + "/shadow.jsonl"
        for bad_path in (
            "../escape.jsonl",
            "shadow/../../escape.jsonl",
            tmp_target,
            "/etc/passwd",
            "~/shadow.jsonl",
            "shadow/obs\x00.jsonl",
            "shadow/obs\n.jsonl",
            "shadow/obs\r.jsonl",
            "shadow/obs.jsonl.tmp",
            ".hidden/obs.jsonl",
        ):
            with self.assertRaises(UnsafePrivatePath):
                shadow_store.validate_shadow_obs_rel_path(bad_path)

    def test_serialize_rejects_empty_and_duplicate_sample_ids(self) -> None:
        with self.assertRaises(ContractViolation):
            shadow_store.serialize_shadow_observations([])

        obs = _sample_observations("tree-dup")[0]
        with self.assertRaises(ContractViolation):
            shadow_store.serialize_shadow_observations([obs, obs])

    def test_extract_shadow_observations_fails_closed_on_empty_or_fallback_only(
        self,
    ) -> None:
        self.assertFalse(
            hasattr(shadow_store, "extract_shadow_observations_from_result")
        )
        with self.assertRaises(ContractViolation):
            shadow_store.extract_shadow_observations(
                [],
                tree_id="tree-empty",
                recorded_at="2026-12-28T00:00:00Z",
            )

        fallback_round = RoundEvaluation(
            choice_result=ChoiceResult(
                probabilities={"a": 0.75, "b": 0.25},
                ranked_top_k=("a", "b"),
                selected_choice="a",
                source="fallback",
            ),
            retained_evaluations=(),
            pruned_action_ids=(),
            timed_out=False,
            degraded=True,
            dispatched_system1_calls=0,
            elapsed_ms=1.0,
            reserve_s=0.0,
            eval_deadline=1.0,
            round_deadline=1.0,
        )
        with self.assertRaises(ContractViolation):
            shadow_store.extract_shadow_observations(
                [fallback_round],
                tree_id="tree-fallback-only",
                recorded_at="2026-12-28T00:00:00Z",
            )

        zero_dispatch_round = replace(
            fallback_round,
            choice_result=ChoiceResult(
                probabilities={"a": 0.75, "b": 0.25},
                ranked_top_k=("a", "b"),
                selected_choice="a",
                source="system1",
            ),
            dispatched_system1_calls=0,
        )
        with self.assertRaises(ContractViolation):
            shadow_store.extract_shadow_observations(
                [zero_dispatch_round],
                tree_id="tree-nodispatch",
                recorded_at="2026-12-28T00:00:00Z",
            )

    def test_extract_shadow_observations_reads_real_system1_round_evaluations(
        self,
    ) -> None:
        child_snap = StateSnapshot(
            goal="Solve task",
            history=("a: alpha",),
            node_id="root:a:3",
            depth=1,
        )
        child_eval = ChildNodeEvaluation(
            action_id="a",
            snapshot=child_snap,
            noul_result=NoulResult(
                viability_probability=0.95,
                goal_probability=0.2,
                outcome="continue",
                early_stop=False,
                applied_thresholds={
                    "viability_fail_threshold": 0.1,
                    "goal_reached_threshold": 0.95,
                },
                source="system1",
            ),
            score_result=ScoreResult(
                score=7.0, normalized_value=6.0 / 9.0, source="system1"
            ),
            normalized_value=6.0 / 9.0,
            is_terminal=False,
            terminal_reason=None,
            degraded=False,
        )
        real_round = RoundEvaluation(
            choice_result=ChoiceResult(
                probabilities={"a": 0.1, "b": 0.9},
                ranked_top_k=("b", "a"),
                selected_choice="b",
                source="system1",
            ),
            retained_evaluations=(child_eval,),
            pruned_action_ids=("b",),
            timed_out=False,
            degraded=False,
            dispatched_system1_calls=3,
            elapsed_ms=10.0,
            reserve_s=0.1,
            eval_deadline=1.0,
            round_deadline=2.0,
        )
        extracted = shadow_store.extract_shadow_observations(
            (real_round,),
            tree_id="tree-real",
            effective_mode="shadow",
            stop_reason="goal_reached",
            viable=True,
            recorded_at="2026-12-28T00:00:00Z",
        )
        self.assertEqual(len(extracted), 2)
        self.assertEqual(
            [item.sample_id for item in extracted],
            ["tree-real:root:a", "tree-real:root:b"],
        )
        self.assertEqual(
            [item.predicted_probability for item in extracted],
            [0.1, 0.9],
        )
        for item in extracted:
            self.assertEqual(item.node_id, "root")
            self.assertIs(item.shadow_only, True)
            self.assertEqual(dict(item.safety_flags), dict(FIXED_SHADOW_FLAGS))


class ShadowObservationPersistenceTests(unittest.TestCase):
    """Filesystem persistence and fail-closed boundary tests in ./.scratch/m11_test_*."""

    def _make_repo(self, *, create_private: bool) -> tuple[Path, Path, Path]:
        scratch = helpers.make_scratch_dir(prefix="m11_test_")
        self.addCleanup(helpers.cleanup_scratch_dir, scratch)
        repo_root = scratch / "repo"
        repo_root.mkdir(parents=True)
        private_dir = repo_root / ".private"
        if create_private:
            private_dir.mkdir(parents=True)
        return scratch, repo_root, private_dir

    def test_persist_success_calibration_compatible_and_no_tmp_remnants(self) -> None:
        _, repo_root, private_dir = self._make_repo(create_private=True)
        observations = _sample_observations("tree-ok")

        outcome = shadow_store.persist_shadow_observations(
            repo_root,
            observations,
            output_rel_path="shadow/obs-tree-ok.jsonl",
            env={},
        )
        self.assertEqual(outcome.attempted, 2)
        self.assertEqual(outcome.persisted, 2)
        self.assertEqual(outcome.shadow_obs_persistence_rate, 1.0)
        self.assertTrue(outcome.shadow_only)
        self.assertTrue(outcome.output_path.is_file())
        self.assertIn(private_dir.resolve(), outcome.output_path.resolve().parents)

        # No .tmp remnants left anywhere in .private
        tmp_remnants = list(private_dir.rglob("*.tmp"))
        self.assertEqual(tmp_remnants, [])

        # Compatible with calibration.load_observations_file & evaluate_calibration
        loaded = calibration.load_observations_file(outcome.output_path)
        self.assertEqual(len(loaded), 2)
        for row in loaded:
            self.assertIs(row["shadow_only"], True)
            self.assertEqual(row["safety_flags"], dict(FIXED_SHADOW_FLAGS))

        report = calibration.evaluate_calibration(
            outcome.output_path,
            labels={
                "tree-ok:root:act_a": 1,
                "tree-ok:root:act_b": 0,
            },
        )
        self.assertEqual(report.sample_count, 2)
        self.assertTrue(report.safety_flags["shadow_only"])

    def test_persist_append_mode_and_refuse_overwrite_by_default(self) -> None:
        _, repo_root, _ = self._make_repo(create_private=True)
        batch1 = _sample_observations("tree-b1")
        batch2 = _sample_observations("tree-b2")

        first = shadow_store.persist_shadow_observations(
            repo_root,
            batch1,
            output_rel_path="shadow/combined.jsonl",
            env={},
        )
        self.assertEqual(first.shadow_obs_persistence_rate, 1.0)

        with self.assertRaises(UnsafePrivatePath):
            shadow_store.persist_shadow_observations(
                repo_root,
                batch2,
                output_rel_path="shadow/combined.jsonl",
                append=False,
                env={},
            )

        second = shadow_store.persist_shadow_observations(
            repo_root,
            batch2,
            output_rel_path="shadow/combined.jsonl",
            append=True,
            env={},
        )
        self.assertEqual(second.shadow_obs_persistence_rate, 1.0)
        loaded = calibration.load_observations_file(second.output_path)
        self.assertEqual(len(loaded), 4)

        with self.assertRaises(ContractViolation):
            shadow_store.persist_shadow_observations(
                repo_root,
                batch2,
                output_rel_path="shadow/combined.jsonl",
                append=True,
                env={},
            )

    def test_persist_fail_closed_when_private_dir_missing_or_forced_public(self) -> None:
        _, repo_root, private_dir = self._make_repo(create_private=False)
        observations = _sample_observations("tree-missing")

        with self.assertRaises(PrivateDirUnavailable):
            shadow_store.persist_shadow_observations(
                repo_root,
                observations,
                output_rel_path="shadow/obs.jsonl",
                env={},
            )
        self.assertFalse(private_dir.exists())

        with self.assertRaises(ForcedPublicMode):
            shadow_store.persist_shadow_observations(
                repo_root,
                observations,
                output_rel_path="shadow/obs.jsonl",
                env={PRIVATE_DIR_ENV: ""},
            )
        self.assertFalse(private_dir.exists())

    def test_persist_fail_closed_on_symlink_escape_and_traversal(self) -> None:
        scratch, repo_root, private_dir = self._make_repo(create_private=True)
        outside_dir = scratch / "outside"
        outside_dir.mkdir(parents=True)
        outside_file = outside_dir / "escaped.jsonl"
        observations = _sample_observations("tree-sym")

        # Symlinked subdirectory inside .private pointing outside
        link_sub = private_dir / "shadow"
        os.symlink(str(outside_dir), str(link_sub))
        with self.assertRaises(UnsafePrivatePath):
            shadow_store.persist_shadow_observations(
                repo_root,
                observations,
                output_rel_path="shadow/escaped.jsonl",
                env={},
            )
        self.assertFalse(outside_file.exists())

        # Symlinked target file inside .private pointing outside
        link_sub.unlink()
        (private_dir / "shadow").mkdir()
        link_file = private_dir / "shadow" / "target.jsonl"
        os.symlink(str(outside_file), str(link_file))
        with self.assertRaises(UnsafePrivatePath):
            shadow_store.persist_shadow_observations(
                repo_root,
                observations,
                output_rel_path="shadow/target.jsonl",
                env={},
            )
        self.assertFalse(outside_file.exists())

        # Path traversal and /tmp target
        for bad_target in ("../outside/escaped.jsonl", "/" + "tmp" + "/m11_escape.jsonl"):
            with self.assertRaises(UnsafePrivatePath):
                shadow_store.persist_shadow_observations(
                    repo_root,
                    observations,
                    output_rel_path=bad_target,
                    env={},
                )
        self.assertFalse(outside_file.exists())

    def test_persist_fail_closed_on_empty_observations(self) -> None:
        _, repo_root, private_dir = self._make_repo(create_private=True)
        with self.assertRaises(ContractViolation):
            shadow_store.persist_shadow_observations(
                repo_root,
                [],
                output_rel_path="shadow/empty.jsonl",
                env={},
            )
        self.assertEqual(list(private_dir.iterdir()), [])

    def test_source_separation_adversarial_engine_to_store(self) -> None:
        """System 1 shadow probabilities (0.1/0.9) must never be replaced by L2 tree values (0.75/0.25)."""
        _, repo_root, private_dir = self._make_repo(create_private=True)
        base_cfg = load_config(
            FIXTURES_DIR / "engine-config" / "valid-shadow.json",
            schema_dir=SCHEMAS_DIR,
        )
        cfg = replace(
            base_cfg,
            search=replace(base_cfg.search, max_iterations=1, top_k=2),
        )

        # System 1 shadow probabilities intentionally diverge from L2 candidate/heuristic probs.
        fake_sys1 = FakeFastEvaluator(model=cfg.system1.model_id)
        fake_sys1.queue_choice({"a": 0.1, "b": 0.9})

        class _FixedPolicy:
            def generate_candidates(
                self, state: StateSnapshot, *, temperature: float = 0.2
            ) -> Sequence[Candidate]:
                del state, temperature
                return (
                    Candidate(action_id="a", description="first option", probability=0.8),
                    Candidate(
                        action_id="b",
                        description="second option [goal_reached]",
                        probability=0.2,
                    ),
                )

        class _FixedExecutor:
            def execute(
                self,
                golden_trajectory: Sequence[str],
                final_state: StateSnapshot,
                *,
                temperature: float = 0.0,
            ) -> str:
                del golden_trajectory, final_state, temperature
                return "done"

        engine = DecisionEngine(
            cfg,
            _FixedPolicy(),
            _FixedExecutor(),
            system1_client=fake_sys1,
            env={cfg.rollback.env_var: "1"},
            schema_dir=SCHEMAS_DIR,
        )
        result = engine.run("solve task", tree_id="tree-adv")

        # Confirm L2 search tree actually holds ~0.75 / ~0.25 candidate probabilities (opposite of System 1).
        assert result.search_tree_snapshot is not None
        nodes_by_id = {
            node["node_id"]: node for node in result.search_tree_snapshot["nodes"]
        }
        l2_root_probs = {
            cand["action_id"]: cand["probability"]
            for cand in nodes_by_id["root"]["candidate_actions"]
        }
        self.assertAlmostEqual(l2_root_probs["a"], 0.75, places=6)
        self.assertAlmostEqual(l2_root_probs["b"], 0.25, places=6)

        extracted = shadow_store.extract_shadow_observations(
            engine.shadow_observations,
            tree_id="tree-adv",
            effective_mode=result.effective_mode,
            stop_reason=result.stop_reason,
            viable=result.viable,
        )
        outcome = shadow_store.persist_shadow_observations(
            repo_root,
            extracted,
            output_rel_path="shadow/adv-tree.jsonl",
            env={},
        )
        self.assertEqual(outcome.attempted, 2)
        self.assertEqual(outcome.persisted, 2)
        self.assertEqual(outcome.shadow_obs_persistence_rate, 1.0)
        self.assertTrue(outcome.output_path.is_file())
        self.assertIn(private_dir.resolve(), outcome.output_path.resolve().parents)

        rows = calibration.load_observations_file(outcome.output_path)
        self.assertEqual(len(rows), 2)
        by_sid = {row["sample_id"]: row for row in rows}
        self.assertEqual(
            sorted(by_sid.keys()),
            ["tree-adv:root:a", "tree-adv:root:b"],
        )
        self.assertEqual(
            by_sid["tree-adv:root:a"]["predicted_probability"], Decimal("0.1")
        )
        self.assertEqual(
            by_sid["tree-adv:root:b"]["predicted_probability"], Decimal("0.9")
        )
        self.assertNotAlmostEqual(
            float(by_sid["tree-adv:root:a"]["predicted_probability"]), 0.75, places=3
        )
        self.assertNotAlmostEqual(
            float(by_sid["tree-adv:root:b"]["predicted_probability"]), 0.25, places=3
        )
        for row in rows:
            self.assertIs(row["shadow_only"], True)
            self.assertEqual(row["safety_flags"], dict(FIXED_SHADOW_FLAGS))


class ShadowObservationCliTests(unittest.TestCase):
    """End-to-end CLI tests via mcts_engine.__main__.main."""

    def _start_server(self) -> LocalChatServer:
        server = LocalChatServer()
        server.start()
        self.addCleanup(server.stop)
        server.queue_candidates(
            [
                {
                    "action_id": "act_goal",
                    "description": "Finish task [goal_reached]",
                    "probability": 0.92,
                },
                {
                    "action_id": "act_alt",
                    "description": "Alternative branch",
                    "probability": 0.40,
                },
            ]
        )
        server.queue_chat_content("Shadow CLI run complete")
        return server

    def _base_env(self, extra: Dict[str, str] | None = None) -> Dict[str, str]:
        runtime_val = "-".join(["m11", "runtime", "val", "01"])
        env: Dict[str, str] = {
            ROLLBACK_ENV_VAR: "1",
        }
        env["MCTS_SYSTEM2_API_KEY"] = runtime_val
        if extra:
            env.update(extra)
        return env

    def test_cli_default_without_flag_zero_write_even_without_private_dir(self) -> None:
        scratch = helpers.make_scratch_dir(prefix="m11_test_")
        self.addCleanup(helpers.cleanup_scratch_dir, scratch)
        repo_root = scratch / "repo"
        repo_root.mkdir(parents=True)
        server = self._start_server()

        out_buf = io.StringIO()
        err_buf = io.StringIO()
        rc = cli_main.main(
            [
                "run",
                "--goal",
                "Finish task",
                "--system1",
                "fake",
                "--system2-url",
                server.base_url,
                "--tree-id",
                "tree-cli-default",
                "--repo-root",
                str(repo_root),
                "--no-save-trajectory",
            ],
            stdout=out_buf,
            stderr=err_buf,
            env=self._base_env(),
        )
        self.assertEqual(rc, 0, f"stderr={err_buf.getvalue()!r}")
        payload = json.loads(out_buf.getvalue())
        self.assertNotIn("shadow_observations", payload)
        self.assertFalse((repo_root / ".private").exists())

    def test_cli_save_shadow_observations_success_and_calibration_readable(self) -> None:
        scratch = helpers.make_scratch_dir(prefix="m11_test_")
        self.addCleanup(helpers.cleanup_scratch_dir, scratch)
        repo_root = scratch / "repo"
        repo_root.mkdir(parents=True)
        private_dir = repo_root / ".private"
        private_dir.mkdir(parents=True)
        server = self._start_server()

        out_buf = io.StringIO()
        err_buf = io.StringIO()
        rc = cli_main.main(
            [
                "run",
                "--goal",
                "Finish task",
                "--system1",
                "fake",
                "--system2-url",
                server.base_url,
                "--tree-id",
                "tree-cli-save",
                "--repo-root",
                str(repo_root),
                "--no-save-trajectory",
                "--save-shadow-observations",
            ],
            stdout=out_buf,
            stderr=err_buf,
            env=self._base_env(),
        )
        self.assertEqual(rc, 0, f"stderr={err_buf.getvalue()!r}")
        payload = json.loads(out_buf.getvalue())
        summary = payload["shadow_observations"]
        self.assertEqual(summary["attempted"], 2)
        self.assertEqual(summary["persisted"], 2)
        self.assertEqual(summary["shadow_obs_persistence_rate"], 1.0)
        self.assertIs(summary["shadow_only"], True)

        obs_path = Path(summary["output_path"])
        self.assertTrue(obs_path.is_file())
        self.assertIn(private_dir.resolve(), obs_path.resolve().parents)
        self.assertEqual(list(private_dir.rglob("*.tmp")), [])

        rows = calibration.load_observations_file(obs_path)
        self.assertEqual(len(rows), 2)
        by_sid = {row["sample_id"]: row for row in rows}
        self.assertEqual(
            sorted(by_sid.keys()),
            ["tree-cli-save:root:act_alt", "tree-cli-save:root:act_goal"],
        )
        self.assertAlmostEqual(
            float(by_sid["tree-cli-save:root:act_goal"]["predicted_probability"]),
            0.666667,
            places=6,
        )
        self.assertAlmostEqual(
            float(by_sid["tree-cli-save:root:act_alt"]["predicted_probability"]),
            0.333333,
            places=6,
        )
        for row in rows:
            self.assertIs(row["shadow_only"], True)
            self.assertEqual(row["safety_flags"], dict(FIXED_SHADOW_FLAGS))

        labels = {row["sample_id"]: 1 for row in rows}
        report = calibration.evaluate_calibration(obs_path, labels=labels)
        self.assertEqual(report.sample_count, 2)
        self.assertIs(report.safety_flags["shadow_only"], True)

    def test_cli_source_separation_adversarial_http_system1(self) -> None:
        """CLI --save-shadow-observations persists HTTP System 1 probs (0.1/0.9), not L2 (0.75/0.25)."""
        scratch = helpers.make_scratch_dir(prefix="m11_test_")
        self.addCleanup(helpers.cleanup_scratch_dir, scratch)
        repo_root = scratch / "repo"
        repo_root.mkdir(parents=True)
        private_dir = repo_root / ".private"
        private_dir.mkdir(parents=True)

        cfg_path = FIXTURES_DIR / "engine-config" / "valid-shadow.json"
        cfg = load_config(cfg_path, schema_dir=SCHEMAS_DIR)

        chat_server = LocalChatServer()
        chat_server.start()
        self.addCleanup(chat_server.stop)
        chat_server.queue_candidates(
            [
                {
                    "action_id": "a",
                    "description": "alpha path",
                    "probability": 0.8,
                },
                {
                    "action_id": "b",
                    "description": "beta path [goal_reached]",
                    "probability": 0.2,
                },
            ]
        )
        chat_server.queue_chat_content("CLI adversarial complete")

        fake_eval = FakeFastEvaluator(model=cfg.system1.model_id)
        fake_eval.queue_choice({"a": 0.1, "b": 0.9})
        sys1_server = LocalSystemOneServer(evaluator=fake_eval)
        sys1_server.start()
        self.addCleanup(sys1_server.stop)

        out_buf = io.StringIO()
        err_buf = io.StringIO()
        rc = cli_main.main(
            [
                "run",
                "--goal",
                "solve task",
                "--config",
                str(cfg_path),
                "--system1",
                "http",
                "--system1-url",
                sys1_server.base_url,
                "--system2-url",
                chat_server.base_url,
                "--tree-id",
                "tree-cli-adv",
                "--repo-root",
                str(repo_root),
                "--no-save-trajectory",
                "--save-search-tree",
                "--save-shadow-observations",
            ],
            stdout=out_buf,
            stderr=err_buf,
            env=self._base_env(),
        )
        self.assertEqual(rc, 0, f"stderr={err_buf.getvalue()!r}")
        payload = json.loads(out_buf.getvalue())
        summary = payload["shadow_observations"]
        self.assertEqual(summary["attempted"], 2)
        self.assertEqual(summary["persisted"], 2)
        self.assertEqual(summary["shadow_obs_persistence_rate"], 1.0)
        self.assertIs(summary["shadow_only"], True)

        tree_data = json.loads(
            Path(payload["search_tree_path"]).read_text(encoding="utf-8")
        )
        nodes_by_id = {node["node_id"]: node for node in tree_data["nodes"]}
        l2_root_probs = {
            cand["action_id"]: cand["probability"]
            for cand in nodes_by_id["root"]["candidate_actions"]
        }
        self.assertAlmostEqual(l2_root_probs["a"], 0.75, places=6)
        self.assertAlmostEqual(l2_root_probs["b"], 0.25, places=6)

        obs_path = Path(summary["output_path"])
        rows = calibration.load_observations_file(obs_path)
        self.assertEqual(len(rows), 2)
        by_sid = {row["sample_id"]: row for row in rows}
        self.assertEqual(
            sorted(by_sid.keys()),
            ["tree-cli-adv:root:a", "tree-cli-adv:root:b"],
        )
        self.assertEqual(float(by_sid["tree-cli-adv:root:a"]["predicted_probability"]), 0.1)
        self.assertEqual(float(by_sid["tree-cli-adv:root:b"]["predicted_probability"]), 0.9)
        self.assertNotAlmostEqual(
            float(by_sid["tree-cli-adv:root:a"]["predicted_probability"]), 0.75, places=3
        )
        self.assertNotAlmostEqual(
            float(by_sid["tree-cli-adv:root:b"]["predicted_probability"]), 0.25, places=3
        )
        for row in rows:
            self.assertIs(row["shadow_only"], True)
            self.assertEqual(row["safety_flags"], dict(FIXED_SHADOW_FLAGS))

    def test_cli_save_shadow_observations_fails_closed_when_zero_shadow_observations(
        self,
    ) -> None:
        scratch = helpers.make_scratch_dir(prefix="m11_test_")
        self.addCleanup(helpers.cleanup_scratch_dir, scratch)
        repo_root = scratch / "repo"
        repo_root.mkdir(parents=True)
        private_dir = repo_root / ".private"
        private_dir.mkdir(parents=True)

        # Case 1: Rollback active -> 0 System 1 shadow observations -> fail-closed exit 1, 0 writes.
        server1 = self._start_server()
        out_buf = io.StringIO()
        err_buf = io.StringIO()
        rc_rb = cli_main.main(
            [
                "run",
                "--goal",
                "Finish task",
                "--system1",
                "fake",
                "--system2-url",
                server1.base_url,
                "--tree-id",
                "tree-cli-rollback",
                "--repo-root",
                str(repo_root),
                "--no-save-trajectory",
                "--save-shadow-observations",
            ],
            stdout=out_buf,
            stderr=err_buf,
            env=self._base_env({ROLLBACK_ENV_VAR: "0"}),
        )
        self.assertEqual(rc_rb, 1)
        self.assertIn("ContractViolation", err_buf.getvalue())
        self.assertEqual(list(private_dir.iterdir()), [])

        # Case 2: Non-shadow config (l2_only) -> fail-closed exit 1, 0 writes.
        l2_cfg_path = FIXTURES_DIR / "engine-config" / "valid-l2-only.json"
        out_buf2 = io.StringIO()
        err_buf2 = io.StringIO()
        rc_l2 = cli_main.main(
            [
                "run",
                "--goal",
                "Finish task",
                "--config",
                str(l2_cfg_path),
                "--system1",
                "fake",
                "--system2-url",
                server1.base_url,
                "--tree-id",
                "tree-cli-l2only",
                "--repo-root",
                str(repo_root),
                "--no-save-trajectory",
                "--save-shadow-observations",
            ],
            stdout=out_buf2,
            stderr=err_buf2,
            env=self._base_env(),
        )
        self.assertEqual(rc_l2, 1)
        self.assertIn("ContractViolation", err_buf2.getvalue())
        self.assertEqual(list(private_dir.iterdir()), [])

        # Case 3: System 1 Choice fails with HTTP 500 -> only L2 fallback ran -> fail-closed exit 1, 0 writes.
        shadow_cfg_path = FIXTURES_DIR / "engine-config" / "valid-shadow.json"
        shadow_cfg = load_config(shadow_cfg_path, schema_dir=SCHEMAS_DIR)
        sys1_err_server = LocalSystemOneServer(
            evaluator=FakeFastEvaluator(model=shadow_cfg.system1.model_id)
        )
        sys1_err_server.start()
        self.addCleanup(sys1_err_server.stop)
        sys1_err_server.queue_http_error(500)

        chat_server3 = self._start_server()
        out_buf3 = io.StringIO()
        err_buf3 = io.StringIO()
        rc_s1_err = cli_main.main(
            [
                "run",
                "--goal",
                "Finish task",
                "--config",
                str(shadow_cfg_path),
                "--system1",
                "http",
                "--system1-url",
                sys1_err_server.base_url,
                "--system2-url",
                chat_server3.base_url,
                "--tree-id",
                "tree-cli-s1err",
                "--repo-root",
                str(repo_root),
                "--no-save-trajectory",
                "--save-shadow-observations",
            ],
            stdout=out_buf3,
            stderr=err_buf3,
            env=self._base_env(),
        )
        self.assertEqual(rc_s1_err, 1)
        self.assertIn("ContractViolation", err_buf3.getvalue())
        self.assertEqual(list(private_dir.iterdir()), [])

    def test_cli_save_shadow_observations_fails_closed_without_private_dir(self) -> None:
        scratch = helpers.make_scratch_dir(prefix="m11_test_")
        self.addCleanup(helpers.cleanup_scratch_dir, scratch)
        repo_root = scratch / "repo"
        repo_root.mkdir(parents=True)
        server = self._start_server()

        out_buf = io.StringIO()
        err_buf = io.StringIO()
        rc = cli_main.main(
            [
                "run",
                "--goal",
                "Finish task",
                "--system1",
                "fake",
                "--system2-url",
                server.base_url,
                "--tree-id",
                "tree-cli-noprivate",
                "--repo-root",
                str(repo_root),
                "--no-save-trajectory",
                "--save-shadow-observations",
            ],
            stdout=out_buf,
            stderr=err_buf,
            env=self._base_env(),
        )
        self.assertEqual(rc, 1)
        self.assertIn("PrivateDirUnavailable", err_buf.getvalue())
        self.assertFalse((repo_root / ".private").exists())

    def test_cli_save_shadow_observations_rejects_traversal_and_tmp_paths(self) -> None:
        scratch = helpers.make_scratch_dir(prefix="m11_test_")
        self.addCleanup(helpers.cleanup_scratch_dir, scratch)
        repo_root = scratch / "repo"
        repo_root.mkdir(parents=True)
        private_dir = repo_root / ".private"
        private_dir.mkdir(parents=True)
        server = self._start_server()

        for bad_rel in ("../escape.jsonl", "/" + "tmp" + "/escape.jsonl"):
            out_buf = io.StringIO()
            err_buf = io.StringIO()
            rc = cli_main.main(
                [
                    "run",
                    "--goal",
                    "Finish task",
                    "--system1",
                    "fake",
                    "--system2-url",
                    server.base_url,
                    "--tree-id",
                    "tree-cli-badpath",
                    "--repo-root",
                    str(repo_root),
                    "--no-save-trajectory",
                    "--save-shadow-observations",
                    "--shadow-observations-rel-path",
                    bad_rel,
                ],
                stdout=out_buf,
                stderr=err_buf,
                env=self._base_env(),
            )
            self.assertEqual(rc, 1)
            self.assertIn("UnsafePrivatePath", err_buf.getvalue())
        self.assertEqual(list(private_dir.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
