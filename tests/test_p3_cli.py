from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import unittest
import urllib.parse
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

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
from mcts_engine.local_llm_server import LocalChatServer
from mcts_engine.overlay import PRIVATE_DIR_ENV
from mcts_engine.rollback import ROLLBACK_ENV_VAR
from mcts_engine.shadow import FIXED_SHADOW_FLAGS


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


def _build_runtime_cred() -> str:
    return "-".join(["cli", "runtime", "cred", "alpha99"])


def _build_escaped_runtime_cred() -> str:
    return "cli-esc-" + chr(92) + 'q"u\'ote-99'


def _build_unicode_escaped_runtime_cred() -> str:
    return "cli-uni-" + chr(92) + 'q"u\'ote-\u6191\u8b49-99'


def _assert_no_secret_variants(
    test_case: unittest.TestCase,
    text: str,
    cred_value: str,
) -> None:
    variants = {
        cred_value,
        repr(cred_value)[1:-1],
        cred_value.replace("\\", "\\\\").replace("'", "\\'"),
        cred_value.replace("\\", "\\\\").replace('"', '\\"'),
        ascii(cred_value)[1:-1],
        json.dumps(cred_value, ensure_ascii=False)[1:-1],
        json.dumps(cred_value, ensure_ascii=True)[1:-1],
        cred_value.encode("unicode_escape").decode("ascii"),
        urllib.parse.quote(cred_value, safe=""),
        urllib.parse.quote_plus(cred_value),
    }
    for variant in variants:
        if variant:
            test_case.assertNotIn(variant, text)


def _write_shadow_config(path: Path, *, full_run_max_seconds: float = 5.0) -> Path:
    cfg_payload: Dict[str, Any] = {
        "schema_version": 1,
        "search": {
            "max_iterations": 2,
            "ucb1_c": 1.414,
            "top_k": 2,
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
            "full_run_max_seconds": full_run_max_seconds,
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
    path.write_text(json.dumps(cfg_payload, indent=2), encoding="utf-8")
    return path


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


def _run_cli_subprocess(
    args: List[str],
    *,
    cwd: Path,
    private_dir_value: str,
    runtime_cred: str,
    extra_pythonpath: Optional[Path] = None,
) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    if extra_pythonpath is not None:
        env["PYTHONPATH"] = f"{extra_pythonpath}{os.pathsep}{SRC_DIR}"
    else:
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


class CliTests(unittest.TestCase):
    """Acceptance and in-memory tests for MCTSP3_S17_1 CLI entrypoint."""

    def test_MCTSP3_S17_1_cli_subcommands_exit_codes_and_credential_redaction(
        self,
    ) -> None:
        _record_source(
            self,
            "MCTSP3_S17_1",
            "subprocess CLI tests against 127.0.0.1 LocalChatServer, fake kevh in .scratch/, and private overlay dir",
        )
        scratch = helpers.make_scratch_dir(prefix="p3_s17_1_")
        self.addCleanup(helpers.cleanup_scratch_dir, scratch)

        repo_root = scratch / "repo"
        repo_root.mkdir(parents=True)
        private_dir = scratch / "private_store"
        private_dir.mkdir(parents=True)
        cfg_path = _write_shadow_config(scratch / "shadow_cfg.json", full_run_max_seconds=5.0)
        timeout_cfg_path = _write_shadow_config(
            scratch / "timeout_cfg.json", full_run_max_seconds=1.0
        )
        site_dir, kevh_root = _create_fake_kevh_on_scratch(scratch)
        runtime_cred = _build_runtime_cred()

        server = LocalChatServer()
        server.start()
        self.addCleanup(server.stop)

        # 1. Valid `run` subcommand -> exit 0, writes private trajectory & search tree
        server.queue_candidates(
            [
                {
                    "action_id": "act_goal",
                    "description": "Finish task [goal_reached]",
                    "probability": 0.9,
                },
                {
                    "action_id": "act_alt",
                    "description": "Branch beta option",
                    "probability": 0.6,
                },
                {
                    "action_id": "act_low",
                    "description": "Branch gamma option",
                    "probability": 0.1,
                },
            ]
        )
        server.queue_chat_content("CLI run completed")

        run_proc = _run_cli_subprocess(
            [
                "run",
                "--goal",
                "Finish task",
                "--config",
                str(cfg_path),
                "--system1",
                "fake",
                "--system2-url",
                server.base_url,
                "--system2-model",
                "sys2-cli-test",
                "--tree-id",
                "tree-cli-1",
                "--repo-root",
                str(repo_root),
                "--save-search-tree",
            ],
            cwd=repo_root,
            private_dir_value=str(private_dir),
            runtime_cred=runtime_cred,
        )
        # AC-ASSERT: MCTSP3_S17_1 run/export/calibrate exit 0, usage errors exit 2, public mode/L2 WF-09/System 2 timeout exit non-0 with zero credential leakage
        self.assertEqual(
            run_proc.returncode,
            0,
            f"run failed: stdout={run_proc.stdout!r}, stderr={run_proc.stderr!r}",
        )
        self.assertNotIn(runtime_cred, run_proc.stdout)
        self.assertNotIn(runtime_cred, run_proc.stderr)
        run_summary = json.loads(run_proc.stdout)
        self.assertEqual(run_summary["command"], "run")
        self.assertTrue(run_summary["viable"])
        self.assertTrue(run_summary["trajectory_saved"])
        traj_path = Path(run_summary["trajectory_path"])
        tree_path = Path(run_summary["search_tree_path"])
        self.assertTrue(traj_path.is_file())
        self.assertTrue(tree_path.is_file())
        self.assertIn(private_dir.resolve(), traj_path.resolve().parents)

        # 2. Valid `export` subcommand -> exit 0
        task_map_path = private_dir / "task_map.json"
        task_map_path.write_text(
            json.dumps({"tree-cli-1": "task-3"}, indent=2),
            encoding="utf-8",
        )
        export_proc = _run_cli_subprocess(
            [
                "export",
                "--trajectories",
                str(traj_path),
                "--task-map",
                str(task_map_path),
                "--kind",
                "both",
                "--min-margin",
                "0.0",
                "--repo-root",
                str(repo_root),
            ],
            cwd=repo_root,
            private_dir_value=str(private_dir),
            runtime_cred=runtime_cred,
        )
        self.assertEqual(
            export_proc.returncode,
            0,
            f"export failed: stdout={export_proc.stdout!r}, stderr={export_proc.stderr!r}",
        )
        self.assertNotIn(runtime_cred, export_proc.stdout)
        self.assertNotIn(runtime_cred, export_proc.stderr)
        export_summary = json.loads(export_proc.stdout)
        self.assertEqual(export_summary["command"], "export")
        self.assertGreaterEqual(export_summary["counts"]["expert_train"], 1)
        self.assertGreaterEqual(export_summary["counts"]["dpo_train"], 1)

        # 3. Valid `calibrate` subcommand -> exit 0
        obs_path = private_dir / "obs.json"
        obs_path.write_text(
            json.dumps(
                [
                    {"sample_id": "c-1", "predicted_probability": 0.95},
                    {"sample_id": "c-2", "predicted_probability": 0.05},
                ]
            ),
            encoding="utf-8",
        )
        labels_path = private_dir / "labels.json"
        labels_path.write_text(
            json.dumps({"c-1": 1, "c-2": 0}),
            encoding="utf-8",
        )
        cal_proc = _run_cli_subprocess(
            [
                "calibrate",
                "--observations",
                str(obs_path),
                "--labels",
                str(labels_path),
                "--human-approved",
                "--repo-root",
                str(repo_root),
            ],
            cwd=repo_root,
            private_dir_value=str(private_dir),
            runtime_cred=runtime_cred,
        )
        self.assertEqual(
            cal_proc.returncode,
            0,
            f"calibrate failed: stdout={cal_proc.stdout!r}, stderr={cal_proc.stderr!r}",
        )
        self.assertNotIn(runtime_cred, cal_proc.stdout)
        self.assertNotIn(runtime_cred, cal_proc.stderr)
        cal_summary = json.loads(cal_proc.stdout)
        self.assertEqual(cal_summary["command"], "calibrate")
        self.assertTrue(cal_summary["report"]["can_promote"])
        self.assertEqual(cal_summary["report"]["recommendation"], "promote")
        self.assertEqual(cal_summary["report"]["safety_flags"], dict(FIXED_SHADOW_FLAGS))
        self.assertTrue(Path(cal_summary["output_path"]).is_file())

        # 4. Usage errors -> exit 2 + zero credential leakage
        usage_cases: List[List[str]] = [
            [],
            ["run", "--unknown-flag-xyz"],
            ["run", "--system2-url", server.base_url],
            [
                "run",
                "--goal",
                "Finish task",
                "--system2-url",
                server.base_url,
                "--system1",
                "http",
            ],
        ]
        for bad_args in usage_cases:
            proc = _run_cli_subprocess(
                bad_args,
                cwd=repo_root,
                private_dir_value=str(private_dir),
                runtime_cred=runtime_cred,
            )
            self.assertEqual(
                proc.returncode,
                2,
                f"expected exit 2 for {bad_args!r}, got {proc.returncode}: stderr={proc.stderr!r}",
            )
            self.assertNotIn(runtime_cred, proc.stdout)
            self.assertNotIn(runtime_cred, proc.stderr)

        # 5. Forced public mode (KEV_HARNESS_PRIVATE_DIR="") -> non-zero + 0 requests + zero credential leakage
        req_before_pub = server.request_count
        pub_proc = _run_cli_subprocess(
            [
                "run",
                "--goal",
                "Finish task",
                "--config",
                str(cfg_path),
                "--system2-url",
                server.base_url,
                "--tree-id",
                "tree-cli-pub",
                "--repo-root",
                str(repo_root),
            ],
            cwd=repo_root,
            private_dir_value="",
            runtime_cred=runtime_cred,
        )
        self.assertNotEqual(pub_proc.returncode, 0)
        self.assertEqual(server.request_count, req_before_pub)
        self.assertNotIn(runtime_cred, pub_proc.stdout)
        self.assertNotIn(runtime_cred, pub_proc.stderr)

        # 6. L2 WF-09 redline block -> non-zero + 0 server calls + zero credential leakage
        req_before_wf09 = server.request_count
        wf09_proc = _run_cli_subprocess(
            [
                "run",
                "--goal",
                "Finish task",
                "--config",
                str(cfg_path),
                "--system2-url",
                server.base_url,
                "--node-id",
                "WF-09",
                "--kevh-root",
                str(kevh_root),
                "--require-kevh",
                "--tree-id",
                "tree-cli-wf09",
                "--repo-root",
                str(repo_root),
            ],
            cwd=repo_root,
            private_dir_value=str(private_dir),
            runtime_cred=runtime_cred,
            extra_pythonpath=site_dir,
        )
        self.assertNotEqual(wf09_proc.returncode, 0)
        self.assertEqual(server.request_count, req_before_wf09)
        self.assertNotIn(runtime_cred, wf09_proc.stdout)
        self.assertNotIn(runtime_cred, wf09_proc.stderr)

        # 7. System 2 timeout -> non-zero + zero credential leakage
        timeout_server = LocalChatServer()
        timeout_server.start()
        self.addCleanup(timeout_server.stop)
        timeout_server.queue_delay(1.8)
        timeout_server.queue_candidates(
            [
                {
                    "action_id": "act_late",
                    "description": "Late [goal_reached]",
                    "probability": 0.9,
                }
            ]
        )
        timeout_proc = _run_cli_subprocess(
            [
                "run",
                "--goal",
                "Finish task",
                "--config",
                str(timeout_cfg_path),
                "--system2-url",
                timeout_server.base_url,
                "--system2-timeout",
                "0.2",
                "--system2-max-retries",
                "0",
                "--tree-id",
                "tree-cli-timeout",
                "--repo-root",
                str(repo_root),
            ],
            cwd=repo_root,
            private_dir_value=str(private_dir),
            runtime_cred=runtime_cred,
        )
        self.assertNotEqual(timeout_proc.returncode, 0)
        self.assertIn("ContractViolation", timeout_proc.stderr)
        self.assertEqual(timeout_server.request_count, 1)
        self.assertNotIn(runtime_cred, timeout_proc.stdout)
        self.assertNotIn(runtime_cred, timeout_proc.stderr)

        # 8. System 2 error response -> ContractViolation + single attempt + zero leakage
        err_server = LocalChatServer()
        err_server.start()
        self.addCleanup(err_server.stop)
        err_server.queue_http_error(500, json.dumps({"error": "upstream " + runtime_cred}))
        err_proc = _run_cli_subprocess(
            [
                "run",
                "--goal",
                "Finish task",
                "--config",
                str(cfg_path),
                "--system2-url",
                err_server.base_url,
                "--system2-max-retries",
                "0",
                "--tree-id",
                "tree-cli-500",
                "--repo-root",
                str(repo_root),
            ],
            cwd=repo_root,
            private_dir_value=str(private_dir),
            runtime_cred=runtime_cred,
        )
        self.assertNotEqual(err_proc.returncode, 0)
        self.assertIn("ContractViolation", err_proc.stderr)
        self.assertIn("status 500", err_proc.stderr)
        self.assertEqual(err_server.request_count, 1)
        self.assertNotIn(runtime_cred, err_proc.stdout)
        self.assertNotIn(runtime_cred, err_proc.stderr)

        # 9. Escaped credential (backslash + quotes) across usage error (2), upstream echo error (1), and success JSON (0)
        escaped_cred = _build_escaped_runtime_cred()

        esc_usage_proc = _run_cli_subprocess(
            [
                "run",
                "--goal",
                "Finish task",
                "--system2-url",
                server.base_url,
                "--system2-timeout",
                escaped_cred,
            ],
            cwd=repo_root,
            private_dir_value=str(private_dir),
            runtime_cred=escaped_cred,
        )
        self.assertEqual(esc_usage_proc.returncode, 2)
        self.assertIn("[REDACTED]", esc_usage_proc.stderr)
        _assert_no_secret_variants(self, esc_usage_proc.stdout, escaped_cred)
        _assert_no_secret_variants(self, esc_usage_proc.stderr, escaped_cred)

        esc_echo_server = LocalChatServer()
        esc_echo_server.start()
        self.addCleanup(esc_echo_server.stop)
        esc_echo_server.queue_candidates(
            [
                {
                    "action_id": "act_bad",
                    escaped_cred: "upstream-echo",
                }
            ]
        )
        esc_echo_proc = _run_cli_subprocess(
            [
                "run",
                "--goal",
                "Finish task",
                "--config",
                str(cfg_path),
                "--system2-url",
                esc_echo_server.base_url,
                "--system2-max-retries",
                "0",
                "--tree-id",
                "tree-cli-esc-echo",
                "--repo-root",
                str(repo_root),
            ],
            cwd=repo_root,
            private_dir_value=str(private_dir),
            runtime_cred=escaped_cred,
        )
        self.assertEqual(esc_echo_proc.returncode, 1)
        self.assertIn("ContractViolation", esc_echo_proc.stderr)
        self.assertIn("[REDACTED]", esc_echo_proc.stderr)
        self.assertEqual(esc_echo_server.request_count, 1)
        _assert_no_secret_variants(self, esc_echo_proc.stdout, escaped_cred)
        _assert_no_secret_variants(self, esc_echo_proc.stderr, escaped_cred)

        esc_ok_server = LocalChatServer()
        esc_ok_server.start()
        self.addCleanup(esc_ok_server.stop)
        esc_ok_server.queue_candidates(
            [
                {
                    "action_id": "act_goal",
                    "description": "Finish task [goal_reached]",
                    "probability": 0.9,
                },
                {
                    "action_id": "act_alt",
                    "description": "Branch beta option",
                    "probability": 0.6,
                },
            ]
        )
        esc_ok_server.queue_chat_content("Result echoed " + escaped_cred + " end")
        esc_ok_proc = _run_cli_subprocess(
            [
                "run",
                "--goal",
                "Finish task",
                "--config",
                str(cfg_path),
                "--system1",
                "fake",
                "--system2-url",
                esc_ok_server.base_url,
                "--tree-id",
                "tree-cli-esc-ok",
                "--repo-root",
                str(repo_root),
            ],
            cwd=repo_root,
            private_dir_value=str(private_dir),
            runtime_cred=escaped_cred,
        )
        self.assertEqual(
            esc_ok_proc.returncode,
            0,
            f"escaped ok run failed: stdout={esc_ok_proc.stdout!r}, stderr={esc_ok_proc.stderr!r}",
        )
        _assert_no_secret_variants(self, esc_ok_proc.stdout, escaped_cred)
        _assert_no_secret_variants(self, esc_ok_proc.stderr, escaped_cred)
        esc_ok_summary = json.loads(esc_ok_proc.stdout)
        self.assertEqual(esc_ok_summary["final_output"], "Result echoed [REDACTED] end")
        self.assertFalse((repo_root / ".private").exists())

    def test_in_memory_cli_parser_and_error_redaction(self) -> None:
        """Pure in-memory CLI parser, usage exit 2, and credential redaction check."""
        parser = cli_main.build_parser()
        parsed_run = parser.parse_args(
            [
                "run",
                "--goal",
                "Solve task",
                "--system2-url",
                "http://127.0.0.1:8000",
            ]
        )
        self.assertEqual(parsed_run.command, "run")
        self.assertEqual(parsed_run.system1, "fake")

        parsed_export = parser.parse_args(
            [
                "export",
                "--trajectories",
                "t1.json",
                "--task-map",
                "map.json",
            ]
        )
        self.assertEqual(parsed_export.command, "export")
        self.assertEqual(parsed_export.kind, "both")

        parsed_cal = parser.parse_args(
            [
                "calibrate",
                "--observations",
                "obs.json",
                "--human-approved",
            ]
        )
        self.assertEqual(parsed_cal.command, "calibrate")
        self.assertTrue(parsed_cal.human_approved)

        runtime_cred = _build_runtime_cred()
        api_key_env = "MCTS_SYSTEM2_API_KEY"
        mem_env = {
            api_key_env: runtime_cred,
            PRIVATE_DIR_ENV: "",
        }

        out_usage = io.StringIO()
        err_usage = io.StringIO()
        rc_usage = cli_main.main(
            [
                "run",
                "--goal",
                "Solve task",
                "--system1",
                "http",
                "--system2-url",
                "http://127.0.0.1:8000",
            ],
            stdout=out_usage,
            stderr=err_usage,
            env=mem_env,
        )
        self.assertEqual(rc_usage, 2)
        self.assertNotIn(runtime_cred, out_usage.getvalue())
        self.assertNotIn(runtime_cred, err_usage.getvalue())

        out_err = io.StringIO()
        err_err = io.StringIO()
        rc_err = cli_main.main(
            [
                "run",
                "--goal",
                "Solve task",
                "--system2-url",
                "http://127.0.0.1:8000",
                "--repo-root",
                ".",
            ],
            stdout=out_err,
            stderr=err_err,
            env=mem_env,
        )
        self.assertEqual(rc_err, 1)
        self.assertNotIn(runtime_cred, out_err.getvalue())
        self.assertNotIn(runtime_cred, err_err.getvalue())

        out_remote = io.StringIO()
        err_remote = io.StringIO()
        rc_remote = cli_main.main(
            [
                "run",
                "--goal",
                "Solve task",
                "--system2-url",
                "http://example.com/v1/chat/completions",
                "--no-save-trajectory",
            ],
            stdout=out_remote,
            stderr=err_remote,
            env={api_key_env: runtime_cred},
        )
        self.assertEqual(rc_remote, 1)
        self.assertNotIn(runtime_cred, out_remote.getvalue())
        self.assertNotIn(runtime_cred, err_remote.getvalue())

        for esc_cred in (
            _build_escaped_runtime_cred(),
            _build_unicode_escaped_runtime_cred(),
        ):
            esc_env = {api_key_env: esc_cred, PRIVATE_DIR_ENV: ""}
            out_esc_usage = io.StringIO()
            err_esc_usage = io.StringIO()
            rc_esc_usage = cli_main.main(
                [
                    "run",
                    "--goal",
                    "Review task",
                    "--system2-url",
                    "http://127.0.0.1:1",
                    "--system2-timeout",
                    esc_cred,
                ],
                stdout=out_esc_usage,
                stderr=err_esc_usage,
                env=esc_env,
            )
            self.assertEqual(rc_esc_usage, 2)
            self.assertIn("[REDACTED]", err_esc_usage.getvalue())
            _assert_no_secret_variants(self, out_esc_usage.getvalue(), esc_cred)
            _assert_no_secret_variants(self, err_esc_usage.getvalue(), esc_cred)

            out_esc_err = io.StringIO()
            err_esc_err = io.StringIO()
            rc_esc_err = cli_main.main(
                [
                    "export",
                    "--trajectories",
                    "missing-" + esc_cred + ".json",
                    "--task-map",
                    "map.json",
                ],
                stdout=out_esc_err,
                stderr=err_esc_err,
                env=esc_env,
            )
            self.assertEqual(rc_esc_err, 1)
            self.assertIn("ContractViolation", err_esc_err.getvalue())
            self.assertIn("[REDACTED]", err_esc_err.getvalue())
            _assert_no_secret_variants(self, out_esc_err.getvalue(), esc_cred)
            _assert_no_secret_variants(self, err_esc_err.getvalue(), esc_cred)

            variants = cli_main._expand_secret_variants([esc_cred])
            safe_payload = cli_main._redact_payload(
                {
                    "command": "run",
                    "final_output": "Output " + esc_cred + " done",
                    "nested": (esc_cred, [repr(esc_cred)[1:-1]]),
                    esc_cred: "key-echo",
                },
                variants,
            )
            rendered = json.dumps(
                safe_payload,
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
                allow_nan=False,
            )
            _assert_no_secret_variants(self, rendered, esc_cred)
            parsed_safe = json.loads(rendered)
            self.assertEqual(parsed_safe["final_output"], "Output [REDACTED] done")
            self.assertEqual(parsed_safe["[REDACTED]"], "key-echo")
            self.assertEqual(parsed_safe["nested"], ["[REDACTED]", ["[REDACTED]"]])


if __name__ == "__main__":
    unittest.main()
