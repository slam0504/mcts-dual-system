from __future__ import annotations

import io
import json
import math
import os
import sys
import unittest
from pathlib import Path
from typing import Any, Dict, List

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
TESTS_DIR = Path(__file__).resolve().parent

if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

import helpers
from mcts_engine import __main__ as cli_main
from mcts_engine import calibration, shadow_store
from mcts_engine.errors import (
    ContractViolation,
    ForcedPublicMode,
    PrivateDirUnavailable,
    UnsafePrivatePath,
)
from mcts_engine.local_llm_server import LocalChatServer
from mcts_engine.models import EngineResult
from mcts_engine.overlay import PRIVATE_DIR_ENV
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

    def test_extract_shadow_observations_from_engine_result_fallback(self) -> None:
        result = EngineResult(
            stop_reason="max_iterations",
            viable=False,
            final_output=None,
            golden_trajectory=(),
            iterations=1,
            system1_calls_after_rollback=0,
            effective_mode="shadow",
            search_tree_snapshot=None,
        )
        extracted = shadow_store.extract_shadow_observations_from_result(
            result,
            tree_id="tree-fallback",
            recorded_at="2026-12-28T00:00:00Z",
        )
        self.assertEqual(len(extracted), 1)
        self.assertEqual(extracted[0].sample_id, "tree-fallback:root")
        self.assertEqual(extracted[0].predicted_probability, 0.0)
        self.assertTrue(extracted[0].shadow_only)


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
        self.assertGreaterEqual(summary["attempted"], 1)
        self.assertEqual(summary["attempted"], summary["persisted"])
        self.assertEqual(summary["shadow_obs_persistence_rate"], 1.0)
        self.assertIs(summary["shadow_only"], True)

        obs_path = Path(summary["output_path"])
        self.assertTrue(obs_path.is_file())
        self.assertIn(private_dir.resolve(), obs_path.resolve().parents)
        self.assertEqual(list(private_dir.rglob("*.tmp")), [])

        rows = calibration.load_observations_file(obs_path)
        self.assertEqual(len(rows), summary["persisted"])
        for row in rows:
            self.assertIs(row["shadow_only"], True)
            self.assertEqual(row["safety_flags"], dict(FIXED_SHADOW_FLAGS))

        labels = {row["sample_id"]: 1 for row in rows}
        report = calibration.evaluate_calibration(obs_path, labels=labels)
        self.assertEqual(report.sample_count, len(rows))
        self.assertIs(report.safety_flags["shadow_only"], True)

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
