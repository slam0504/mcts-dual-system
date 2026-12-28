from __future__ import annotations

import dataclasses
import importlib
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
TESTS_DIR = Path(__file__).resolve().parent
SCHEMAS_DIR = REPO_ROOT / "schemas"
BRIDGE_SCHEMA_PATH = SCHEMAS_DIR / "distill_bridge.schema.json"

if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

import helpers
from mcts_engine import export_kevh, schema_check
from mcts_engine.errors import ContractViolation
from mcts_engine.kevh_bridge import KevhRedlineGuard


def _discover_real_kev_harness() -> Optional[Path]:
    for parent in REPO_ROOT.parents:
        candidate = parent / "kev-harness"
        if (candidate / "src" / "kevh" / "redline.py").is_file() and (
            candidate / "config" / "nodes.json"
        ).is_file():
            return candidate
    return None


def _make_record(
    sample_id: str = "sample-001",
    *,
    group_id: str = "task-group-alpha",
    node_id: str = "WF-01",
    task_type: str = "choice",
    input_prompt: str = "Choose the best branch for L1 routing.",
    target_action: str = "act_route_alpha",
    target_probability: float = 0.875,
    shadow_only: bool = True,
    source_trajectory_id: str = "traj-001",
) -> Dict[str, Any]:
    return {
        "sample_id": sample_id,
        "group_id": group_id,
        "node_id": node_id,
        "task_type": task_type,
        "input_prompt": input_prompt,
        "target_action": target_action,
        "target_probability": target_probability,
        "shadow_only": shadow_only,
        "source_trajectory_id": source_trajectory_id,
    }


def _create_fake_kevh_in_scratch(scratch: Path) -> Tuple[Path, Path]:
    site_dir = scratch / "fake_site"
    pkg_dir = site_dir / "kevh"
    pkg_dir.mkdir(parents=True, exist_ok=True)
    (pkg_dir / "__init__.py").write_text(
        "from __future__ import annotations\n",
        encoding="utf-8",
    )
    redline_code = "\n".join(
        [
            "from __future__ import annotations",
            "",
            "import json",
            "from pathlib import Path",
            "from typing import Any, Dict, Optional, Union",
            "",
            "",
            "class RedlineViolation(ValueError):",
            '    """Fake kevh redline violation."""',
            "",
            "",
            "def assert_l1(",
            "    node_id: str,",
            "    path: Optional[Union[Path, str]] = None,",
            "    *,",
            "    repo_root: Optional[Union[Path, str]] = None,",
            ") -> Dict[str, Any]:",
            "    if repo_root is None:",
            '        raise RedlineViolation("repo_root is required")',
            "    root = Path(repo_root).resolve()",
            '    reg_path = Path(path).resolve() if path is not None else (root / "config" / "nodes.json")',
            '    payload = json.loads(reg_path.read_text(encoding="utf-8"))',
            '    by_id = {entry["id"]: entry for entry in payload["nodes"]}',
            "    if node_id not in by_id:",
            '        raise RedlineViolation(f"unknown node: {node_id}")',
            "    entry = dict(by_id[node_id])",
            '    if entry.get("tier") != "L1":',
            '        raise RedlineViolation(f"non-L1 node rejected: {node_id}")',
            "    return entry",
            "",
        ]
    )
    (pkg_dir / "redline.py").write_text(redline_code, encoding="utf-8")

    kevh_root = scratch / "fake_kevh_repo"
    (kevh_root / "config").mkdir(parents=True, exist_ok=True)
    (kevh_root / "config" / "nodes.json").write_text(
        json.dumps(
            {
                "nodes": [
                    {"id": "WF-01", "tier": "L1"},
                    {"id": "WF-02", "tier": "L0"},
                    {"id": "WF-03", "tier": "L1"},
                    {"id": "WF-08", "tier": "L1"},
                    {"id": "WF-12", "tier": "L1"},
                    {"id": "WF-15", "tier": "L1"},
                ]
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    return site_dir, kevh_root


class _KevhSysScope:
    """Temporarily isolate sys.path and sys.modules['kevh*'] for in-process tests."""

    def __init__(self, prepend_path: Optional[Path] = None) -> None:
        self._prepend_path = prepend_path
        self._orig_path: List[str] = []
        self._saved_modules: Dict[str, Any] = {}

    def __enter__(self) -> _KevhSysScope:
        self._orig_path = list(sys.path)
        self._saved_modules = {
            k: v for k, v in sys.modules.items() if k == "kevh" or k.startswith("kevh.")
        }
        for k in list(self._saved_modules.keys()):
            del sys.modules[k]
        if self._prepend_path is not None:
            sys.path.insert(0, str(self._prepend_path))
        importlib.invalidate_caches()
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        for k in [name for name in sys.modules if name == "kevh" or name.startswith("kevh.")]:
            del sys.modules[k]
        for k, v in self._saved_modules.items():
            sys.modules[k] = v
        sys.path[:] = self._orig_path
        importlib.invalidate_caches()


class DistillBridgeDomainTests(unittest.TestCase):
    """Domain-layer unit tests for DistillBridge contracts and pure validation."""

    def test_schema_file_loads_and_passes_definition_check(self) -> None:
        schema = export_kevh.load_distill_bridge_schema(BRIDGE_SCHEMA_PATH)
        self.assertEqual(schema_check.check_schema_definition(schema), [])
        self.assertEqual(
            schema["properties"]["schema_version"]["const"],
            "distill-bridge/1",
        )

    def test_compute_pass_rate_valid_and_fail_closed(self) -> None:
        self.assertEqual(export_kevh.compute_distill_bridge_schema_pass_rate(3, 3), 1.0)
        self.assertAlmostEqual(
            export_kevh.compute_distill_bridge_schema_pass_rate(4, 2),
            0.5,
        )
        for bad_args in (
            (0, 0),
            (-1, 0),
            (2, -1),
            (2, 3),
            (True, 1),
            (1, True),
        ):
            with self.subTest(bad_args=bad_args):
                with self.assertRaises(ContractViolation):
                    export_kevh.compute_distill_bridge_schema_pass_rate(
                        bad_args[0],
                        bad_args[1],
                    )

    def test_build_bundle_supports_all_l1_nodes_and_is_frozen(self) -> None:
        raw = [
            _make_record(
                f"s-{idx}",
                group_id=f"grp-{idx % 2}",
                node_id=node_id,
                target_probability=0.0 if idx == 0 else (1.0 if idx == 4 else 0.5),
            )
            for idx, node_id in enumerate(export_kevh.ORDERED_L1_NODE_IDS)
        ]
        bundle = export_kevh.build_distill_bridge_bundle(
            raw,
            exported_at="2026-12-28T03:30:00Z",
            source_repo="mcts-dual-system",
            kevh_guard_enforced=False,
        )
        self.assertEqual(bundle.schema_version, "distill-bridge/1")
        self.assertEqual(bundle.bridge_metadata.record_count, 5)
        self.assertTrue(bundle.bridge_metadata.shadow_only)
        self.assertEqual(len(bundle.records), 5)
        with self.assertRaises(dataclasses.FrozenInstanceError):
            bundle.schema_version = "other"  # type: ignore[misc]
        with self.assertRaises(dataclasses.FrozenInstanceError):
            bundle.records[0].node_id = "WF-02"  # type: ignore[misc]

        schema = export_kevh.load_distill_bridge_schema(BRIDGE_SCHEMA_PATH)
        result = export_kevh.validate_bridge_payload(bundle.to_dict(), schema)
        self.assertTrue(result.valid)
        self.assertEqual(result.record_count, 5)
        self.assertEqual(result.schema_passed_count, 5)
        self.assertEqual(result.distill_bridge_schema_pass_rate, 1.0)

    def test_build_bundle_rejects_invalid_records(self) -> None:
        with self.assertRaises(ContractViolation):
            export_kevh.build_distill_bridge_bundle([])

        # Non-L1 node IDs
        for bad_node in ("WF-02", "L0-GATE", "WF-09", "UNKNOWN", ""):
            with self.subTest(bad_node=bad_node):
                with self.assertRaises(ContractViolation):
                    export_kevh.build_distill_bridge_bundle([_make_record(node_id=bad_node)])

        # shadow_only=False
        with self.assertRaises(ContractViolation):
            export_kevh.build_distill_bridge_bundle([_make_record(shadow_only=False)])
        with self.assertRaises(ContractViolation):
            export_kevh.build_distill_bridge_bundle([_make_record()], shadow_only=False)

        # Missing required field
        for field in sorted(export_kevh.BRIDGE_RECORD_REQUIRED_FIELDS):
            rec = _make_record()
            del rec[field]
            with self.subTest(missing=field):
                with self.assertRaises(ContractViolation):
                    export_kevh.build_distill_bridge_bundle([rec])

        # Unknown extra field
        extra_rec = _make_record()
        extra_rec["unexpected_extra"] = "bad"
        with self.assertRaises(ContractViolation):
            export_kevh.build_distill_bridge_bundle([extra_rec])

        # Duplicate sample_id
        with self.assertRaises(ContractViolation):
            export_kevh.build_distill_bridge_bundle(
                [_make_record("dup-1"), _make_record("dup-1")]
            )

        # Out-of-range / NaN / Inf / bool target_probability
        for bad_prob in (-0.001, 1.001, float("nan"), float("inf"), float("-inf"), True):
            with self.subTest(bad_prob=bad_prob):
                with self.assertRaises(ContractViolation):
                    export_kevh.build_distill_bridge_bundle(
                        [_make_record(target_probability=bad_prob)]
                    )

        # Local path leak in fields
        leak_samples = (
            ("input_prompt", "Read /" + "Users/alice/secret.txt"),
            ("target_action", "Write /" + "tmp/out.json"),
            ("input_prompt", "Inspect /" + "home/bob/data"),
            ("target_action", "C:\\" + "Users\\alice\\file.txt"),
            ("input_prompt", "Read /" + "private/tmp/leak.json"),
        )
        for field_name, leak_val in leak_samples:
            rec = _make_record()
            rec[field_name] = leak_val
            with self.subTest(field_name=field_name, leak_val=leak_val):
                with self.assertRaises(ContractViolation):
                    export_kevh.build_distill_bridge_bundle([rec])

    def test_validate_bridge_payload_rejects_schema_and_semantic_violations(self) -> None:
        schema = export_kevh.load_distill_bridge_schema(BRIDGE_SCHEMA_PATH)
        valid_payload = export_kevh.build_distill_bridge_bundle(
            [_make_record("s-1"), _make_record("s-2", node_id="WF-03")],
            exported_at="2026-12-28T03:30:00Z",
        ).to_dict()

        # Top-level unknown extra property
        bad_top = json.loads(json.dumps(valid_payload))
        bad_top["extra_top"] = 123
        with self.assertRaises(ContractViolation):
            export_kevh.validate_bridge_payload(bad_top, schema)

        # Metadata unknown extra property & shadow_only=False & count mismatch
        bad_meta_extra = json.loads(json.dumps(valid_payload))
        bad_meta_extra["bridge_metadata"]["extra_meta"] = True
        with self.assertRaises(ContractViolation):
            export_kevh.validate_bridge_payload(bad_meta_extra, schema)

        bad_meta_shadow = json.loads(json.dumps(valid_payload))
        bad_meta_shadow["bridge_metadata"]["shadow_only"] = False
        with self.assertRaises(ContractViolation):
            export_kevh.validate_bridge_payload(bad_meta_shadow, schema)

        bad_meta_count = json.loads(json.dumps(valid_payload))
        bad_meta_count["bridge_metadata"]["record_count"] = 99
        with self.assertRaises(ContractViolation):
            export_kevh.validate_bridge_payload(bad_meta_count, schema)

        # Non-raising mode returns structured error result
        res = export_kevh.validate_bridge_payload(
            bad_meta_count,
            schema,
            raise_on_error=False,
        )
        self.assertFalse(res.valid)
        self.assertGreater(len(res.errors), 0)

        # Empty records array
        bad_empty = json.loads(json.dumps(valid_payload))
        bad_empty["records"] = []
        with self.assertRaises(ContractViolation):
            export_kevh.validate_bridge_payload(bad_empty, schema)

        # NaN probability
        bad_nan = json.loads(json.dumps(valid_payload))
        bad_nan["records"][0]["target_probability"] = float("nan")
        with self.assertRaises(ContractViolation):
            export_kevh.validate_bridge_payload(bad_nan, schema)


class DistillBridgeIntegrationAndCLITests(unittest.TestCase):
    """End-to-end I/O, CLI, atomic write, and KevhRedlineGuard integration tests."""

    def setUp(self) -> None:
        self.scratch_dirs: List[Path] = []

    def tearDown(self) -> None:
        for directory in reversed(self.scratch_dirs):
            helpers.cleanup_scratch_dir(directory)

    def _new_scratch(self) -> Path:
        path = helpers.make_scratch_dir(prefix="m12_test_")
        self.scratch_dirs.append(path)
        return path

    def _run_cli(self, args: Sequence[str], *, extra_pythonpath: Optional[Path] = None) -> subprocess.CompletedProcess:
        env = dict(os.environ)
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        py_entries = [str(SRC_DIR)]
        if extra_pythonpath is not None:
            py_entries.insert(0, str(extra_pythonpath))
        existing_pp = env.get("PYTHONPATH")
        if existing_pp:
            py_entries.append(existing_pp)
        env["PYTHONPATH"] = os.pathsep.join(py_entries)
        return subprocess.run(
            [sys.executable, "-m", "mcts_engine.export_kevh", *args],
            cwd=str(REPO_ROOT),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )

    def test_normal_export_json_and_jsonl_cli_zero_tmp_remnants(self) -> None:
        scratch = self._new_scratch()
        records = [
            _make_record("s-1", group_id="grp-a", node_id="WF-01", target_probability=0.91),
            _make_record("s-2", group_id="grp-a", node_id="WF-03", target_probability=0.84),
            _make_record("s-3", group_id="grp-b", node_id="WF-08", target_probability=0.77),
            _make_record("s-4", group_id="grp-b", node_id="WF-12", target_probability=0.65),
            _make_record("s-5", group_id="grp-c", node_id="WF-15", target_probability=0.95),
        ]

        json_input = scratch / "distill_input.json"
        json_input.write_text(json.dumps(records, indent=2), encoding="utf-8")
        json_output = scratch / "out" / "bridge_from_json.json"

        proc = self._run_cli(
            [
                "--input",
                str(json_input),
                "--output",
                str(json_output),
                "--exported-at",
                "2026-12-28T03:30:00Z",
            ]
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        summary = json.loads(proc.stdout)
        self.assertTrue(summary["ok"])
        self.assertEqual(summary["record_count"], 5)
        self.assertEqual(summary["schema_passed_count"], 5)
        self.assertEqual(summary["distill_bridge_schema_pass_rate"], 1.0)
        self.assertEqual(summary["schema_version"], "distill-bridge/1")
        self.assertFalse(summary["kevh_guard_enforced"])
        self.assertTrue(summary["shadow_only"])

        exported = json.loads(json_output.read_text(encoding="utf-8"))
        schema = export_kevh.load_distill_bridge_schema(BRIDGE_SCHEMA_PATH)
        self.assertEqual(
            schema_check.validate_against_schema(exported, schema, include_semantics=False),
            [],
        )
        self.assertEqual(exported["bridge_metadata"]["record_count"], 5)
        self.assertEqual(len(exported["records"]), 5)
        self.assertEqual(
            [r["group_id"] for r in exported["records"]],
            ["grp-a", "grp-a", "grp-b", "grp-b", "grp-c"],
        )
        self.assertEqual(list(json_output.parent.glob("*.tmp")), [])

        # JSONL input path
        jsonl_input = scratch / "distill_input.jsonl"
        jsonl_input.write_text(
            "\n".join(json.dumps(r) for r in records) + "\n",
            encoding="utf-8",
        )
        jsonl_output = scratch / "out" / "bridge_from_jsonl.json"
        proc_jsonl = self._run_cli(
            ["--input", str(jsonl_input), "--output", str(jsonl_output)]
        )
        self.assertEqual(proc_jsonl.returncode, 0, msg=proc_jsonl.stderr)
        summary_jsonl = json.loads(proc_jsonl.stdout)
        self.assertEqual(summary_jsonl["distill_bridge_schema_pass_rate"], 1.0)
        self.assertEqual(summary_jsonl["record_count"], 5)
        self.assertEqual(list(jsonl_output.parent.glob("*.tmp")), [])

    def test_fail_closed_zero_write_on_all_invalid_inputs_and_unsafe_paths(self) -> None:
        scratch = self._new_scratch()
        bad_cases: List[Tuple[str, Any]] = [
            ("non_l1_wf02", [_make_record(node_id="WF-02")]),
            ("non_l1_l0_gate", [_make_record(node_id="L0-GATE")]),
            ("shadow_false", [_make_record(shadow_only=False)]),
            (
                "missing_field",
                [{k: v for k, v in _make_record().items() if k != "group_id"}],
            ),
            (
                "extra_field",
                [dict(_make_record(), unexpected_field="boom")],
            ),
            (
                "dup_sample_id",
                [_make_record("dup-1"), _make_record("dup-1")],
            ),
            ("prob_gt_1", [_make_record(target_probability=1.2)]),
            ("prob_lt_0", [_make_record(target_probability=-0.1)]),
            ("empty_list", []),
            (
                "local_path_leak",
                [_make_record(input_prompt="Leak /" + "Users/alice/secret")],
            ),
        ]

        for idx, (label, payload) in enumerate(bad_cases):
            in_path = scratch / f"bad_{idx}_{label}.json"
            out_path = scratch / f"out_{idx}_{label}.json"
            in_path.write_text(json.dumps(payload), encoding="utf-8")
            proc = self._run_cli(["--input", str(in_path), "--output", str(out_path)])
            with self.subTest(case=label):
                self.assertEqual(proc.returncode, 1, msg=f"{label}: {proc.stdout}")
                self.assertFalse(out_path.exists())
                self.assertEqual(list(scratch.glob("*.tmp")), [])

        # Raw JSON with NaN literal
        nan_in = scratch / "bad_nan.json"
        nan_out = scratch / "out_nan.json"
        nan_in.write_text(
            '[{"sample_id":"s1","group_id":"g1","node_id":"WF-01",'
            '"task_type":"choice","input_prompt":"p","target_action":"a",'
            '"target_probability":NaN,"shadow_only":true,"source_trajectory_id":"t1"}]',
            encoding="utf-8",
        )
        proc_nan = self._run_cli(["--input", str(nan_in), "--output", str(nan_out)])
        self.assertEqual(proc_nan.returncode, 1)
        self.assertFalse(nan_out.exists())

        # Empty file
        empty_in = scratch / "empty.jsonl"
        empty_out = scratch / "out_empty_jsonl.json"
        empty_in.write_text("", encoding="utf-8")
        proc_empty = self._run_cli(["--input", str(empty_in), "--output", str(empty_out)])
        self.assertEqual(proc_empty.returncode, 1)
        self.assertFalse(empty_out.exists())

        # Forbidden output targets: /tmp, /private/tmp, .tmp suffix, symlink file, symlink parent
        valid_in = scratch / "valid.json"
        valid_in.write_text(json.dumps([_make_record()]), encoding="utf-8")

        tmp_target = "/" + "tmp" + "/m12_forbidden_bridge.json"
        priv_tmp_target = "/" + "private/" + "tmp/m12_forbidden_bridge.json"
        dot_tmp_target = scratch / "bridge.json.tmp"
        for bad_target in (tmp_target, priv_tmp_target, str(dot_tmp_target)):
            proc_bad_out = self._run_cli(["--input", str(valid_in), "--output", bad_target])
            with self.subTest(bad_target=bad_target):
                self.assertEqual(proc_bad_out.returncode, 1)
                self.assertFalse(Path(bad_target).exists())

        # Symlink target file
        real_target = scratch / "real_target.json"
        real_target.write_text('{"sentinel": true}\n', encoding="utf-8")
        symlink_target = scratch / "symlink_target.json"
        os.symlink(str(real_target), str(symlink_target))
        proc_sym = self._run_cli(
            ["--input", str(valid_in), "--output", str(symlink_target)]
        )
        self.assertEqual(proc_sym.returncode, 1)
        self.assertEqual(real_target.read_text(encoding="utf-8"), '{"sentinel": true}\n')

        # Symlink parent directory
        real_dir = scratch / "real_dir"
        real_dir.mkdir()
        link_dir = scratch / "link_dir"
        os.symlink(str(real_dir), str(link_dir))
        proc_sym_dir = self._run_cli(
            ["--input", str(valid_in), "--output", str(link_dir / "out.json")]
        )
        self.assertEqual(proc_sym_dir.returncode, 1)
        self.assertFalse((real_dir / "out.json").exists())

        # Simulated mid-write crash leaves zero target and zero .tmp remnants
        crash_out = scratch / "crash_out.json"

        def _crash_hook(_tmp_path: Path) -> None:
            raise RuntimeError("simulated crash before os.replace")

        with self.assertRaises(RuntimeError):
            export_kevh.export_kevh_bridge(
                valid_in,
                crash_out,
                before_replace_hook=_crash_hook,
            )
        self.assertFalse(crash_out.exists())
        self.assertEqual(list(scratch.glob("*.tmp")), [])

    def test_require_kevh_fail_closed_when_unavailable_and_fake_kevh_enforcement(self) -> None:
        scratch = self._new_scratch()
        in_wf01 = scratch / "wf01.json"
        in_wf01.write_text(json.dumps([_make_record(node_id="WF-01")]), encoding="utf-8")
        in_wf02 = scratch / "wf02.json"
        in_wf02.write_text(json.dumps([_make_record(node_id="WF-02")]), encoding="utf-8")

        # Missing kevh_root -> fail-closed
        out_missing = scratch / "out_missing_kevh.json"
        proc_missing = self._run_cli(
            [
                "--input",
                str(in_wf01),
                "--output",
                str(out_missing),
                "--require-kevh",
                "--kevh-root",
                str(scratch / "does_not_exist"),
            ]
        )
        self.assertEqual(proc_missing.returncode, 1)
        self.assertFalse(out_missing.exists())

        # Existing empty kevh_root without kevh package -> fail-closed
        empty_kevh_root = scratch / "empty_kevh_root"
        empty_kevh_root.mkdir()
        out_unavail = scratch / "out_unavail_kevh.json"
        with _KevhSysScope():
            with self.assertRaises(ContractViolation):
                export_kevh.export_kevh_bridge(
                    in_wf01,
                    out_unavail,
                    require_kevh=True,
                    kevh_root=empty_kevh_root,
                )
        self.assertFalse(out_unavail.exists())

        # Fake kevh package in scratch -> allows WF-01, rejects WF-02
        site_dir, fake_kevh_root = _create_fake_kevh_in_scratch(scratch)
        out_ok = scratch / "out_fake_kevh_ok.json"
        proc_ok = self._run_cli(
            [
                "--input",
                str(in_wf01),
                "--output",
                str(out_ok),
                "--require-kevh",
                "--kevh-root",
                str(fake_kevh_root),
            ],
            extra_pythonpath=site_dir,
        )
        self.assertEqual(proc_ok.returncode, 0, msg=proc_ok.stderr)
        summary = json.loads(proc_ok.stdout)
        self.assertTrue(summary["kevh_guard_enforced"])
        self.assertEqual(summary["distill_bridge_schema_pass_rate"], 1.0)
        exported = json.loads(out_ok.read_text(encoding="utf-8"))
        self.assertTrue(exported["bridge_metadata"]["kevh_guard_enforced"])

        out_blocked = scratch / "out_fake_kevh_blocked.json"
        proc_blocked = self._run_cli(
            [
                "--input",
                str(in_wf02),
                "--output",
                str(out_blocked),
                "--require-kevh",
                "--kevh-root",
                str(fake_kevh_root),
            ],
            extra_pythonpath=site_dir,
        )
        self.assertEqual(proc_blocked.returncode, 1)
        self.assertFalse(out_blocked.exists())

    def test_real_kev_harness_integration_allows_wf01_and_rejects_wf02(self) -> None:
        scratch = self._new_scratch()
        real_kevh = _discover_real_kev_harness()
        if real_kevh is None:
            # Isolated sandbox without sibling repo: verify identical guard path with local stub.
            site_dir, fake_kevh = _create_fake_kevh_in_scratch(scratch)
            with _KevhSysScope(prepend_path=site_dir):
                guard = KevhRedlineGuard(repo_root=fake_kevh, allow_unavailable=False)
                ok_res = guard.check_node("WF-01")
                self.assertTrue(ok_res.kevh_available)
                self.assertTrue(ok_res.enforced)
                with self.assertRaises(ContractViolation):
                    guard.check_node("WF-02")
            return
        # Direct KevhRedlineGuard verification against real kev-harness
        with _KevhSysScope(prepend_path=real_kevh / "src"):
            guard = KevhRedlineGuard(repo_root=real_kevh, allow_unavailable=False)
            ok_res = guard.check_node("WF-01")
            self.assertTrue(ok_res.kevh_available)
            self.assertTrue(ok_res.enforced)
            self.assertIsNotNone(ok_res.node_entry)
            self.assertEqual(ok_res.node_entry["tier"], "L1")  # type: ignore[index]
            with self.assertRaises(ContractViolation):
                guard.check_node("WF-02")

        # End-to-end CLI export against real kev-harness (auto-locating src/kevh via --kevh-root)
        in_wf01 = scratch / "real_wf01.json"
        in_wf01.write_text(json.dumps([_make_record(node_id="WF-01")]), encoding="utf-8")
        out_wf01 = scratch / "real_out_wf01.json"

        proc_ok = self._run_cli(
            [
                "--input",
                str(in_wf01),
                "--output",
                str(out_wf01),
                "--require-kevh",
                "--kevh-root",
                str(real_kevh),
            ]
        )
        self.assertEqual(proc_ok.returncode, 0, msg=proc_ok.stderr)
        summary = json.loads(proc_ok.stdout)
        self.assertTrue(summary["ok"])
        self.assertTrue(summary["kevh_guard_enforced"])
        self.assertEqual(summary["distill_bridge_schema_pass_rate"], 1.0)

        in_wf02 = scratch / "real_wf02.json"
        in_wf02.write_text(json.dumps([_make_record(node_id="WF-02")]), encoding="utf-8")
        out_wf02 = scratch / "real_out_wf02.json"
        proc_bad = self._run_cli(
            [
                "--input",
                str(in_wf02),
                "--output",
                str(out_wf02),
                "--require-kevh",
                "--kevh-root",
                str(real_kevh),
            ]
        )
        self.assertEqual(proc_bad.returncode, 1)
        self.assertFalse(out_wf02.exists())
