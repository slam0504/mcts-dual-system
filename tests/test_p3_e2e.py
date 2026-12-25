from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
SCHEMAS_DIR = REPO_ROOT / "schemas"
TESTS_DIR = Path(__file__).resolve().parent

if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

import helpers
from mcts_engine import __main__ as cli_main
from mcts_engine import schema_check
from mcts_engine.calibration import evaluate_calibration
from mcts_engine.config import EngineConfig, load_config
from mcts_engine.distill import ID_ONLY_USAGE_NOTICE, build_distill_datasets
from mcts_engine.engine import DecisionEngine
from mcts_engine.fake_evaluator import FakeFastEvaluator
from mcts_engine.generators import (
    DeadlineRecordingFinalExecutor,
    DeadlineScriptedPolicyGenerator,
)
from mcts_engine.local_llm_server import LocalChatServer
from mcts_engine.local_server import LocalSystemOneServer
from mcts_engine.models import Candidate, EngineResult
from mcts_engine.overlay import PRIVATE_DIR_ENV
from mcts_engine.rollback import ROLLBACK_ENV_VAR
from mcts_engine.shadow import FIXED_SHADOW_FLAGS
from mcts_engine.trajectory import TrajectoryLogger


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


def _snapshot_tree(root: Path) -> List[Tuple[str, Optional[bytes]]]:
    entries: List[Tuple[str, Optional[bytes]]] = []
    if not root.exists():
        return entries
    for item in sorted(root.rglob("*")):
        rel = item.relative_to(root).as_posix()
        if item.is_symlink() or not item.is_file():
            entries.append((rel, None))
        else:
            entries.append((rel, item.read_bytes()))
    return entries


def _make_shadow_config_dict(*, top_k: int = 2) -> Dict[str, Any]:
    return {
        "schema_version": 1,
        "search": {
            "max_iterations": 2,
            "ucb1_c": 1.414,
            "top_k": top_k,
        },
        "early_stopping": {
            "viability_fail_threshold": 0.1,
            "goal_reached_threshold": 0.95,
        },
        "system1": {
            "model_id": "kev-4b",
        },
        "latency_budget": {
            "per_round_ms": 2000,
            "full_run_max_seconds": 10.0,
        },
        "fallback": {
            "strategy": "heuristic_rules",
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
                "ece_max": 0.05,
            },
        },
        "overlay": {
            "private_dir_env": PRIVATE_DIR_ENV,
            "on_unavailable": "fail_closed",
        },
    }


def _run_cli(
    args: List[str],
    *,
    cwd: Path,
    private_dir: Path,
    runtime_cred: str,
) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONPATH"] = str(SRC_DIR)
    env[PRIVATE_DIR_ENV] = str(private_dir)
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


def _read_jsonl(path: Path) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


class EndToEndTests(unittest.TestCase):
    """Acceptance and in-memory tests for MCTSP3_S18_1 end-to-end pipeline."""

    def test_MCTSP3_S18_1_cli_pipeline_run_export_calibrate_zero_leakage(self) -> None:
        _record_source(
            self,
            "MCTSP3_S18_1",
            "end-to-end subprocess CLI pipeline (run -> export -> calibrate) with LocalChatServer, LocalSystemOneServer, and isolated .scratch repo/private dirs",
        )
        scratch = helpers.make_scratch_dir(prefix="p3_s18_1_")
        self.addCleanup(helpers.cleanup_scratch_dir, scratch)

        repo_root = scratch / "repo"
        src_pub = repo_root / "src"
        docs_pub = repo_root / "docs"
        sample_pub = repo_root / "public_sample"
        src_pub.mkdir(parents=True)
        docs_pub.mkdir(parents=True)
        sample_pub.mkdir(parents=True)
        (src_pub / "marker.py").write_text("# public marker\n", encoding="utf-8")
        (docs_pub / "overview.md").write_text("# public overview\n", encoding="utf-8")
        (sample_pub / "sample.json").write_text('{"sample": true}\n', encoding="utf-8")

        src_before = _snapshot_tree(src_pub)
        docs_before = _snapshot_tree(docs_pub)
        sample_before = _snapshot_tree(sample_pub)

        private_dir = scratch / "private_store"
        private_dir.mkdir(parents=True)
        cfg_path = scratch / "shadow_cfg.json"
        cfg_path.write_text(
            json.dumps(_make_shadow_config_dict(top_k=2), indent=2),
            encoding="utf-8",
        )
        runtime_cred = "-".join(["e2e", "runtime", "cred", "beta42"])

        chat_server = LocalChatServer()
        chat_server.start()
        self.addCleanup(chat_server.stop)

        http_sys1_eval = FakeFastEvaluator(model="kev-4b")
        sys1_server = LocalSystemOneServer(http_sys1_eval)
        sys1_server.start()
        self.addCleanup(sys1_server.stop)

        # Step 1: Run 3 trees across 2 tasks (task-3 -> train, task-1 -> val at val_ratio=0.2)
        run_specs = [
            ("tree-e2e-1", "Solve alpha task", "fake"),
            ("tree-e2e-2", "Solve beta task", "http"),
            ("tree-e2e-3", "Solve gamma task", "fake"),
        ]
        traj_paths: List[Path] = []
        tree_paths: List[Path] = []

        for tree_id, goal_text, s1_mode in run_specs:
            goal_prefix = goal_text
            chat_server.queue_candidates(
                [
                    {
                        "action_id": f"{tree_id}_win",
                        "description": f"{goal_prefix} [goal_reached]",
                        "probability": 0.9,
                    },
                    {
                        "action_id": f"{tree_id}_mid",
                        "description": "Intermediate exploration step",
                        "probability": 0.6,
                    },
                    {
                        "action_id": f"{tree_id}_low",
                        "description": "Pruned low priority step",
                        "probability": 0.1,
                    },
                ]
            )
            chat_server.queue_chat_content(f"Completed {tree_id}")

            cmd_args = [
                "run",
                "--goal",
                goal_text,
                "--config",
                str(cfg_path),
                "--system1",
                s1_mode,
                "--system2-url",
                chat_server.base_url,
                "--tree-id",
                tree_id,
                "--repo-root",
                str(repo_root),
                "--save-search-tree",
            ]
            if s1_mode == "http":
                cmd_args.extend(["--system1-url", sys1_server.base_url])

            proc = _run_cli(
                cmd_args,
                cwd=repo_root,
                private_dir=private_dir,
                runtime_cred=runtime_cred,
            )
            # AC-ASSERT: MCTSP3_S18_1 three-step CLI workflow (run -> export -> calibrate) exits 0, validates schemas and zero train/val leakage, and leaves public tree untouched
            self.assertEqual(
                proc.returncode,
                0,
                f"run {tree_id} failed: stdout={proc.stdout!r}, stderr={proc.stderr!r}",
            )
            summary = json.loads(proc.stdout)
            self.assertTrue(summary["viable"])
            self.assertTrue(summary["trajectory_saved"])
            t_path = Path(summary["trajectory_path"])
            st_path = Path(summary["search_tree_path"])
            self.assertTrue(t_path.is_file())
            self.assertTrue(st_path.is_file())
            schema_check.assert_valid(
                json.loads(t_path.read_text(encoding="utf-8")),
                "trajectory.schema.json",
                schema_dir=SCHEMAS_DIR,
            )
            schema_check.assert_valid(
                json.loads(st_path.read_text(encoding="utf-8")),
                "search-tree.schema.json",
                schema_dir=SCHEMAS_DIR,
            )
            traj_paths.append(t_path)
            tree_paths.append(st_path)

        self.assertGreater(len(http_sys1_eval.calls), 0)

        # Step 2: Export Expert Iteration + DPO train/val datasets (id_only & search_tree_linked)
        task_map_path = private_dir / "task_map.json"
        task_map_path.write_text(
            json.dumps(
                {
                    "tree-e2e-1": "task-3",
                    "tree-e2e-2": "task-3",
                    "tree-e2e-3": "task-1",
                },
                indent=2,
            ),
            encoding="utf-8",
        )

        export_id_proc = _run_cli(
            [
                "export",
                "--trajectories",
                *[str(p) for p in traj_paths],
                "--task-map",
                str(task_map_path),
                "--kind",
                "both",
                "--min-margin",
                "0.1",
                "--val-ratio",
                "0.2",
                "--output-dir",
                "distill",
                "--repo-root",
                str(repo_root),
            ],
            cwd=repo_root,
            private_dir=private_dir,
            runtime_cred=runtime_cred,
        )
        self.assertEqual(
            export_id_proc.returncode,
            0,
            f"export failed: stdout={export_id_proc.stdout!r}, stderr={export_id_proc.stderr!r}",
        )
        export_summary = json.loads(export_id_proc.stdout)
        self.assertEqual(export_summary["train_task_ids"], ["task-3"])
        self.assertEqual(export_summary["val_task_ids"], ["task-1"])
        self.assertEqual(export_summary["train_tree_ids"], ["tree-e2e-1", "tree-e2e-2"])
        self.assertEqual(export_summary["val_tree_ids"], ["tree-e2e-3"])

        written = export_summary["written_files"]
        for key in ("expert_train", "expert_val", "dpo_train", "dpo_val"):
            out_file = Path(written[key])
            self.assertTrue(out_file.is_file())
            self.assertIn(private_dir.resolve(), out_file.resolve().parents)

        exp_train_rows = _read_jsonl(Path(written["expert_train"]))
        exp_val_rows = _read_jsonl(Path(written["expert_val"]))
        dpo_train_rows = _read_jsonl(Path(written["dpo_train"]))
        dpo_val_rows = _read_jsonl(Path(written["dpo_val"]))

        self.assertEqual(len(exp_train_rows), 2)
        self.assertEqual(len(exp_val_rows), 1)
        self.assertGreaterEqual(len(dpo_train_rows), 2)
        self.assertGreaterEqual(len(dpo_val_rows), 1)

        train_tasks: Set[str] = set()
        val_tasks: Set[str] = set()
        train_trees: Set[str] = set()
        val_trees: Set[str] = set()

        for row in exp_train_rows + dpo_train_rows:
            self.assertEqual(row["record_level"], "id_only")
            self.assertFalse(row["has_state_context"])
            self.assertEqual(row["usage_notice"], ID_ONLY_USAGE_NOTICE)
            train_tasks.add(row["task_id"])
            train_trees.add(row["tree_id"])
        for row in exp_val_rows + dpo_val_rows:
            self.assertEqual(row["record_level"], "id_only")
            self.assertFalse(row["has_state_context"])
            val_tasks.add(row["task_id"])
            val_trees.add(row["tree_id"])

        self.assertEqual(train_tasks & val_tasks, set())
        self.assertEqual(train_trees & val_trees, set())
        for row in dpo_train_rows + dpo_val_rows:
            self.assertGreater(row["margin"], 0.1)
            self.assertEqual(row["chosen"]["parent_node_id"], row["parent_node_id"])
            self.assertEqual(row["rejected"]["parent_node_id"], row["parent_node_id"])

        # Verify search_tree_linked export using saved search-tree snapshots
        export_linked_proc = _run_cli(
            [
                "export",
                "--trajectories",
                *[str(p) for p in traj_paths],
                "--task-map",
                str(task_map_path),
                "--search-trees",
                *[str(p) for p in tree_paths],
                "--kind",
                "both",
                "--min-margin",
                "0.1",
                "--output-dir",
                "distill_linked",
                "--repo-root",
                str(repo_root),
            ],
            cwd=repo_root,
            private_dir=private_dir,
            runtime_cred=runtime_cred,
        )
        self.assertEqual(
            export_linked_proc.returncode,
            0,
            f"linked export failed: stdout={export_linked_proc.stdout!r}, stderr={export_linked_proc.stderr!r}",
        )
        linked_written = json.loads(export_linked_proc.stdout)["written_files"]
        linked_dpo_rows = _read_jsonl(Path(linked_written["dpo_train"]))
        self.assertTrue(all(r["has_state_context"] is True for r in linked_dpo_rows))
        self.assertTrue(all(r["record_level"] == "search_tree_linked" for r in linked_dpo_rows))

        # Step 3: Calibrate with independent ground truth labels
        obs_path = private_dir / "shadow_observations.jsonl"
        obs_path.write_text(
            "\n".join(
                [
                    json.dumps({"sample_id": "e2e-1", "predicted_probability": 0.96}),
                    json.dumps({"sample_id": "e2e-2", "predicted_probability": 0.04}),
                ]
            )
            + "\n",
            encoding="utf-8",
        )
        labels_path = private_dir / "shadow_labels.json"
        labels_path.write_text(
            json.dumps({"e2e-1": 1, "e2e-2": 0}),
            encoding="utf-8",
        )
        cal_proc = _run_cli(
            [
                "calibrate",
                "--observations",
                str(obs_path),
                "--labels",
                str(labels_path),
                "--human-approved",
                "--config",
                str(cfg_path),
                "--output",
                "calibration/e2e-report.json",
                "--repo-root",
                str(repo_root),
            ],
            cwd=repo_root,
            private_dir=private_dir,
            runtime_cred=runtime_cred,
        )
        self.assertEqual(
            cal_proc.returncode,
            0,
            f"calibrate failed: stdout={cal_proc.stdout!r}, stderr={cal_proc.stderr!r}",
        )
        cal_summary = json.loads(cal_proc.stdout)
        cal_report = cal_summary["report"]
        self.assertLessEqual(cal_report["ece"], 0.05)
        self.assertTrue(cal_report["human_approved"])
        self.assertTrue(cal_report["can_promote"])
        self.assertEqual(cal_report["recommendation"], "promote")
        self.assertEqual(cal_report["safety_flags"], dict(FIXED_SHADOW_FLAGS))
        cal_file = Path(cal_summary["output_path"])
        self.assertTrue(cal_file.is_file())
        self.assertIn(private_dir.resolve(), cal_file.resolve().parents)
        self.assertEqual(
            json.loads(cal_file.read_text(encoding="utf-8")),
            cal_report,
        )

        # Step 4: Verify public directories are completely untouched
        self.assertFalse((repo_root / ".private").exists())
        self.assertEqual(_snapshot_tree(src_pub), src_before)
        self.assertEqual(_snapshot_tree(docs_pub), docs_before)
        self.assertEqual(_snapshot_tree(sample_pub), sample_before)

    def test_in_memory_e2e_module_wiring_without_disk_or_network(self) -> None:
        """Pure in-memory L1-L4 component and CLI composition root wiring check."""
        parser = cli_main.build_parser()
        for subcmd in ("run", "export", "calibrate"):
            self.assertIn(subcmd, parser._subparsers._group_actions[0].choices)

        cfg: EngineConfig = load_config(
            _make_shadow_config_dict(top_k=2),
            schema_dir=SCHEMAS_DIR,
        )
        fake_s1 = FakeFastEvaluator(model=cfg.system1.model_id)
        policy_gen = DeadlineScriptedPolicyGenerator(
            default_candidates=(
                Candidate("act_win", "Solve goal [goal_reached]", 0.9),
                Candidate("act_mid", "Other step", 0.6),
                Candidate("act_low", "Pruned step", 0.1),
            )
        )
        final_exec = DeadlineRecordingFinalExecutor(prefix="MEM_FINAL")
        engine = DecisionEngine(
            cfg,
            policy_gen,
            final_exec,
            system1_client=fake_s1,
            env={ROLLBACK_ENV_VAR: "1"},
            schema_dir=SCHEMAS_DIR,
        )

        res_train = engine.run("Solve goal", tree_id="mem-tree-train")
        res_val = engine.run("Solve goal", tree_id="mem-tree-val")
        self.assertIsInstance(res_train, EngineResult)
        self.assertTrue(res_train.viable)
        self.assertIsNotNone(res_train.search_tree_snapshot)
        self.assertIsNotNone(res_val.search_tree_snapshot)

        logger = TrajectoryLogger(schema_dir=SCHEMAS_DIR)
        traj_train = logger.build_payload(
            "mem-tree-train",
            chosen=[
                {
                    "node_id": "root:act_win",
                    "parent_node_id": "root",
                    "action_id": "act_win",
                    "value": 0.9,
                }
            ],
            rejected=[
                {
                    "node_id": "root:act_low",
                    "parent_node_id": "root",
                    "action_id": "act_low",
                    "value": 0.0,
                }
            ],
            golden_trajectory=["root", "root:act_win"],
        )
        traj_val = logger.build_payload(
            "mem-tree-val",
            chosen=[
                {
                    "node_id": "root:act_win",
                    "parent_node_id": "root",
                    "action_id": "act_win",
                    "value": 0.9,
                }
            ],
            rejected=[
                {
                    "node_id": "root:act_low",
                    "parent_node_id": "root",
                    "action_id": "act_low",
                    "value": 0.0,
                }
            ],
            golden_trajectory=["root", "root:act_win"],
        )

        buffers = build_distill_datasets(
            [traj_train, traj_val],
            {"mem-tree-train": "task-3", "mem-tree-val": "task-1"},
            min_margin=0.1,
            val_ratio=0.2,
            search_trees=[res_train.search_tree_snapshot, res_val.search_tree_snapshot],
            schema_dir=SCHEMAS_DIR,
        )
        self.assertEqual(buffers.train_task_ids, frozenset({"task-3"}))
        self.assertEqual(buffers.val_task_ids, frozenset({"task-1"}))
        self.assertEqual(len(buffers.dpo_train_records), 1)
        self.assertEqual(len(buffers.dpo_val_records), 1)

        report = evaluate_calibration(
            [
                {"sample_id": "m1", "predicted_probability": 0.95},
                {"sample_id": "m2", "predicted_probability": 0.05},
            ],
            labels={"m1": 1, "m2": 0},
            config=cfg,
            human_approved=True,
        )
        self.assertTrue(report.can_promote)
        self.assertEqual(report.recommendation, "promote")
        self.assertEqual(dict(report.safety_flags), dict(FIXED_SHADOW_FLAGS))


if __name__ == "__main__":
    unittest.main()
