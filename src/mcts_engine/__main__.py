from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import stat
import sys
import urllib.parse
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Set, TextIO, Tuple

from mcts_engine import calibration, distill, overlay, shadow_store
from mcts_engine.active_gate import RuntimeVersionTuple, compute_config_fingerprint
from mcts_engine.config import (
    CalibrationGateConfig,
    EarlyStoppingConfig,
    EngineConfig,
    FallbackConfig,
    LatencyBudgetConfig,
    OverlayConfig,
    RollbackConfig,
    SearchConfig,
    ShadowModeConfig,
    System1Config,
    load_config,
)
from mcts_engine.engine import DecisionEngine
from mcts_engine.errors import ConfigError, ContractViolation, EngineError, UnsafePrivatePath
from mcts_engine.fake_evaluator import FakeFastEvaluator
from mcts_engine.kevh_bridge import KevhRedlineGuard, run_with_redline_guard
from mcts_engine.memory_bridge import MemoryConfig, MemoryLoadResult, load_dual_memory
from mcts_engine.rollback import ROLLBACK_ENV_VAR
from mcts_engine.system2_gateway import (
    HttpChatGateway,
    HttpFinalExecutor,
    HttpPolicyGenerator,
)
from mcts_engine.trajectory import TrajectoryStore
from mcts_engine.transport import HttpSystemOneTransport

_DEFAULT_API_KEY_ENV = "MCTS_SYSTEM2_API_KEY"
_DEFAULT_SYSTEM1_MODEL = "kev-4b"
_DEFAULT_SYSTEM2_MODEL = "gpt-4o-mini"


def _default_shadow_config() -> EngineConfig:
    return EngineConfig(
        schema_version=1,
        search=SearchConfig(max_iterations=4, ucb1_c=1.414, top_k=2),
        early_stopping=EarlyStoppingConfig(
            viability_fail_threshold=0.1,
            goal_reached_threshold=0.95,
        ),
        system1=System1Config(model_id=_DEFAULT_SYSTEM1_MODEL),
        latency_budget=LatencyBudgetConfig(
            per_round_ms=2000,
            full_run_max_seconds=30.0,
        ),
        fallback=FallbackConfig(strategy="heuristic_rules"),
        rollback=RollbackConfig(
            env_var=ROLLBACK_ENV_VAR,
            check_before_each_iteration=True,
            max_effect_seconds=5.0,
        ),
        shadow_mode=ShadowModeConfig(
            mode="shadow",
            shadow_only=True,
            enables_l1_traffic=False,
            decision_applied=False,
            finding_c_permitted=False,
            calibration_gate=CalibrationGateConfig(ece_max=0.05),
        ),
        overlay=OverlayConfig(
            private_dir_env=overlay.PRIVATE_DIR_ENV,
            on_unavailable="fail_closed",
        ),
    )


def build_parser() -> argparse.ArgumentParser:
    """Build the unified CLI argument parser for python -m mcts_engine."""
    parser = argparse.ArgumentParser(
        prog="mcts_engine",
        description="Dual-System MCTS Decision Engine CLI",
        allow_abbrev=False,
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    run_parser = subparsers.add_parser(
        "run",
        help="Run a bounded Dual-System MCTS decision session.",
        allow_abbrev=False,
    )
    run_parser.add_argument("--goal", required=True, help="Decision goal text.")
    run_parser.add_argument(
        "--config",
        default=None,
        help="Optional path to engine-config JSON file.",
    )
    run_parser.add_argument(
        "--promotion-report",
        default=None,
        help="Optional path to verified calibration promotion report JSON (required in active mode).",
    )
    run_parser.add_argument(
        "--approval-record",
        default=None,
        help="Optional path to explicit human approval record JSON (required in active mode).",
    )
    run_parser.add_argument(
        "--dataset-fingerprint",
        default=None,
        help="Optional dataset/calibration baseline fingerprint for active-mode version tuple check.",
    )
    run_parser.add_argument(
        "--system1",
        choices=("fake", "http"),
        default="fake",
        help="System 1 Fast Evaluator backend (default: fake).",
    )
    run_parser.add_argument(
        "--system1-url",
        default=None,
        help="Loopback base URL for System 1 HTTP transport (required with --system1 http).",
    )
    run_parser.add_argument(
        "--system2-url",
        required=True,
        help="Base URL for System 2 OpenAI-compatible /v1/chat/completions endpoint.",
    )
    run_parser.add_argument(
        "--system2-model",
        default=_DEFAULT_SYSTEM2_MODEL,
        help="System 2 model identifier.",
    )
    run_parser.add_argument(
        "--api-key-env",
        default=_DEFAULT_API_KEY_ENV,
        help="Environment variable holding the System 2 credential.",
    )
    run_parser.add_argument(
        "--system2-timeout",
        type=float,
        default=None,
        help="Optional System 2 HTTP request timeout in seconds.",
    )
    run_parser.add_argument(
        "--system2-max-retries",
        type=int,
        default=1,
        help="Maximum bounded retries for malformed System 2 responses (default: 1).",
    )
    run_parser.add_argument(
        "--allow-remote-system2",
        action="store_true",
        default=False,
        help="Allow non-loopback HTTPS System 2 endpoints when explicitly enabled.",
    )
    run_parser.add_argument(
        "--node-id",
        default=None,
        help="Optional kevh node identifier to enforce L1 redline guard before execution.",
    )
    run_parser.add_argument(
        "--kevh-root",
        default=None,
        help="Explicit kevh repository root passed to kevh.redline.assert_l1.",
    )
    run_parser.add_argument(
        "--kevh-registry",
        default=None,
        help="Optional explicit node registry path passed to kevh.redline.assert_l1.",
    )
    run_parser.add_argument(
        "--require-kevh",
        action="store_true",
        default=False,
        help="Fail closed when the optional kevh package is not installed.",
    )
    run_parser.add_argument(
        "--tree-id",
        default="tree-main",
        help="Search tree identifier (default: tree-main).",
    )
    run_parser.add_argument(
        "--domain-rule",
        action="append",
        default=None,
        help="Optional domain rule injected into the root snapshot (repeatable).",
    )
    run_parser.add_argument(
        "--constraint",
        action="append",
        default=None,
        help="Optional constraint injected into the root snapshot (repeatable).",
    )
    run_parser.add_argument(
        "--retrieved-data",
        action="append",
        default=None,
        help="Optional retrieved data item injected into the root snapshot (repeatable).",
    )
    run_parser.add_argument(
        "--repo-root",
        default=".",
        help="Repository root used to resolve the private overlay directory.",
    )
    run_parser.add_argument(
        "--no-save-trajectory",
        action="store_true",
        default=False,
        help="Disable saving private trajectory JSON after decision completion.",
    )
    run_parser.add_argument(
        "--trajectory-rel-path",
        default=None,
        help="Optional relative path inside private dir for trajectory output.",
    )
    run_parser.add_argument(
        "--save-search-tree",
        action="store_true",
        default=False,
        help="Persist search_tree_snapshot into the private overlay directory.",
    )
    run_parser.add_argument(
        "--search-tree-rel-path",
        default=None,
        help="Optional relative path inside private dir for search tree snapshot output.",
    )
    run_parser.add_argument(
        "--save-shadow-observations",
        action="store_true",
        default=False,
        help="Persist shadow observations JSONL into the private overlay directory.",
    )
    run_parser.add_argument(
        "--shadow-observations-rel-path",
        default=None,
        help="Optional relative path inside private dir for shadow observations JSONL output.",
    )
    run_parser.add_argument(
        "--memory-rag",
        action="store_true",
        default=False,
        help="Enable read-only RAG memory retrieval before System 1/2 execution.",
    )
    run_parser.add_argument(
        "--memory-ac",
        action="store_true",
        default=False,
        help="Enable read-only Agent Context memory retrieval after RAG.",
    )
    run_parser.add_argument(
        "--rag-root",
        default=None,
        help="Optional RAG harness root directory (overrides WORKFLOW_RAG_HARNESS_ROOT).",
    )
    run_parser.add_argument(
        "--rag-db",
        default=None,
        help="Optional RAG database path (overrides WORKFLOW_RAG_DB).",
    )
    run_parser.add_argument(
        "--rag-project",
        default=None,
        help="Optional RAG project identifier.",
    )
    run_parser.add_argument(
        "--ac-root",
        default=None,
        help="Optional Agent Context root directory (overrides WORKFLOW_AC_ROOT).",
    )
    run_parser.add_argument(
        "--ac-python",
        default=None,
        help="Optional Python executable for Agent Context CLI (overrides WORKFLOW_AC_PYTHON).",
    )
    run_parser.add_argument(
        "--ac-config-dir",
        default=None,
        help="Optional Agent Context config directory (overrides WORKFLOW_AC_CONFIG_DIR).",
    )
    run_parser.add_argument(
        "--ac-local-config",
        default=None,
        help="Optional Agent Context local config path (overrides WORKFLOW_AC_LOCAL_CONFIG).",
    )
    run_parser.add_argument(
        "--ac-cwd",
        default=None,
        help="Optional working directory for Agent Context CLI.",
    )
    run_parser.add_argument(
        "--memory-query",
        default=None,
        help="Optional query text for dual-memory retrieval (defaults to --goal).",
    )
    run_parser.add_argument(
        "--memory-timeout",
        type=float,
        default=None,
        help="Per-layer dual-memory subprocess timeout in seconds (default: 10.0).",
    )
    run_parser.add_argument(
        "--require-memory",
        action="store_true",
        default=False,
        help="Fail closed if any enabled dual-memory layer fails or times out.",
    )

    export_parser = subparsers.add_parser(
        "export",
        help="Export private Expert Iteration and DPO JSONL datasets.",
        allow_abbrev=False,
    )
    export_parser.add_argument(
        "--trajectories",
        nargs="+",
        required=True,
        help="One or more trajectory JSON files or directories containing *.json files.",
    )
    export_parser.add_argument(
        "--task-map",
        required=True,
        help="Path to explicit tree_id -> task_id JSON mapping file.",
    )
    export_parser.add_argument(
        "--kind",
        choices=("expert", "dpo", "both"),
        default="both",
        help="Dataset format(s) to export (default: both).",
    )
    export_parser.add_argument(
        "--min-margin",
        type=float,
        default=0.0,
        help="Minimum strict value margin for DPO pairs (default: 0.0).",
    )
    export_parser.add_argument(
        "--val-ratio",
        type=float,
        default=distill.DEFAULT_VAL_RATIO,
        help="Deterministic hash split validation ratio in [0.0, 1.0).",
    )
    export_parser.add_argument(
        "--search-trees",
        nargs="*",
        default=None,
        help="Optional search-tree JSON files or directory to attach state context.",
    )
    export_parser.add_argument(
        "--output-dir",
        default="distill",
        help="Relative output directory inside the private overlay (default: distill).",
    )
    export_parser.add_argument(
        "--repo-root",
        default=".",
        help="Repository root used to resolve the private overlay directory.",
    )

    cal_parser = subparsers.add_parser(
        "calibrate",
        help="Run offline Shadow Mode ECE calibration and write a private report.",
        allow_abbrev=False,
    )
    cal_parser.add_argument(
        "--observations",
        required=True,
        help="Path to calibration observations JSON or JSONL file.",
    )
    cal_parser.add_argument(
        "--labels",
        default=None,
        help="Optional path to external independent binary ground-truth labels.",
    )
    cal_parser.add_argument(
        "--human-approved",
        action="store_true",
        default=False,
        help="Record explicit human approval for promotion gate evaluation.",
    )
    cal_parser.add_argument(
        "--config",
        default=None,
        help="Optional engine-config path supplying shadow_mode.calibration_gate.ece_max.",
    )
    cal_parser.add_argument(
        "--ece-max",
        type=float,
        default=None,
        help="Optional explicit ECE threshold in [0.0, 0.05].",
    )
    cal_parser.add_argument(
        "--num-bins",
        type=int,
        default=calibration.DEFAULT_NUM_BINS,
        help="Number of ECE probability bins (default: 10).",
    )
    cal_parser.add_argument(
        "--output",
        default=calibration.DEFAULT_REPORT_REL_PATH,
        help="Relative output path inside the private overlay.",
    )
    cal_parser.add_argument(
        "--repo-root",
        default=".",
        help="Repository root used to resolve the private overlay directory.",
    )

    return parser


def _extract_api_key_env_names(
    arg_list: Sequence[str],
    parsed_env_name: Optional[str] = None,
) -> Set[str]:
    names: Set[str] = {_DEFAULT_API_KEY_ENV}
    if isinstance(parsed_env_name, str) and parsed_env_name.strip():
        names.add(parsed_env_name.strip())
    idx = 0
    while idx < len(arg_list):
        item = arg_list[idx]
        if item == "--api-key-env" and idx + 1 < len(arg_list):
            candidate = arg_list[idx + 1].strip()
            if candidate:
                names.add(candidate)
            idx += 2
            continue
        if item.startswith("--api-key-env="):
            candidate = item.split("=", 1)[1].strip()
            if candidate:
                names.add(candidate)
        idx += 1
    return names


def _expand_secret_variants(raw_secrets: Sequence[str]) -> List[str]:
    """Expand credentials into raw and escaped forms sorted longest-first."""
    variants: Set[str] = set()
    for raw in raw_secrets:
        if not isinstance(raw, str) or not raw.strip():
            continue
        base_forms = [raw]
        stripped = raw.strip()
        if stripped and stripped != raw:
            base_forms.append(stripped)
        for s in base_forms:
            candidates = (
                s,
                repr(s)[1:-1],
                s.replace("\\", "\\\\").replace("'", "\\'"),
                s.replace("\\", "\\\\").replace('"', '\\"'),
                s.replace("\\", "\\\\").replace("'", "\\'").replace('"', '\\"'),
                ascii(s)[1:-1],
                json.dumps(s, ensure_ascii=False)[1:-1],
                json.dumps(s, ensure_ascii=True)[1:-1],
                s.encode("unicode_escape").decode("ascii"),
                urllib.parse.quote(s, safe=""),
                urllib.parse.quote(s),
                urllib.parse.quote_plus(s),
            )
            for item in candidates:
                if item:
                    variants.add(item)
    return sorted(variants, key=lambda item: (-len(item), item))


def _collect_secret_values(
    env_names: Set[str],
    custom_env: Optional[Mapping[str, str]],
) -> List[str]:
    raw_values: List[str] = []
    sources: List[Mapping[str, str]] = [os.environ]
    if custom_env is not None:
        sources.append(custom_env)
    for src in sources:
        for name in env_names:
            raw = src.get(name)
            if isinstance(raw, str) and raw.strip():
                raw_values.append(raw)
    return _expand_secret_variants(raw_values)


def _redact_text(text: str, secrets: Sequence[str]) -> str:
    redacted = text
    for secret in secrets:
        if secret:
            redacted = redacted.replace(secret, "[REDACTED]")
    return redacted


def _redact_payload(obj: Any, secrets: Sequence[str]) -> Any:
    """Recursively redact secrets across dict keys/values, lists, and tuples."""
    if isinstance(obj, str):
        return _redact_text(obj, secrets)
    if isinstance(obj, dict):
        return {
            (_redact_text(k, secrets) if isinstance(k, str) else k): _redact_payload(
                v, secrets
            )
            for k, v in obj.items()
        }
    if isinstance(obj, list):
        return [_redact_payload(item, secrets) for item in obj]
    if isinstance(obj, tuple):
        return tuple(_redact_payload(item, secrets) for item in obj)
    return obj


def _validate_private_target_boundary(
    repo_root: Path,
    private_root: Path,
    rel_path: Path,
) -> Path:
    resolved_target = overlay.resolve_private_file_path(private_root, rel_path)
    repo_resolved = repo_root.expanduser().resolve(strict=True)
    canonical_in_repo = repo_resolved / overlay.DEFAULT_PRIVATE_DIR_NAME
    if resolved_target == repo_resolved or (
        repo_resolved in resolved_target.parents
        and canonical_in_repo not in resolved_target.parents
    ):
        raise UnsafePrivatePath(
            "target private file resolves inside public repository tree"
        )
    if os.path.lexists(str(resolved_target)):
        raise UnsafePrivatePath(
            f"target private file {rel_path.as_posix()!r} already exists; refusing to overwrite existing data"
        )
    return resolved_target


def _collect_trajectory_paths(raw_inputs: Sequence[str]) -> List[Path]:
    if not raw_inputs:
        raise ContractViolation("at least one trajectory path is required")
    collected: List[Path] = []
    for raw in raw_inputs:
        if not isinstance(raw, str) or not raw.strip():
            raise ContractViolation("trajectory path must be a non-empty string")
        candidate = Path(raw)
        try:
            st = os.lstat(str(candidate))
        except OSError as exc:
            raise ContractViolation(f"unable to access trajectory path: {exc}") from exc
        if stat.S_ISLNK(st.st_mode):
            raise ContractViolation("symlink is forbidden for trajectory path")
        if stat.S_ISDIR(st.st_mode):
            try:
                entries = sorted(candidate.iterdir(), key=lambda p: p.name)
            except OSError as exc:
                raise ContractViolation(f"unable to list trajectory dir: {exc}") from exc
            dir_hits: List[Path] = []
            for entry in entries:
                if entry.suffix != ".json":
                    continue
                try:
                    entry_st = os.lstat(str(entry))
                except OSError as exc:
                    raise ContractViolation(
                        f"unable to access trajectory file {entry.name!r}: {exc}"
                    ) from exc
                if stat.S_ISLNK(entry_st.st_mode):
                    raise ContractViolation(
                        f"symlink is forbidden for trajectory file {entry.name!r}"
                    )
                if not stat.S_ISREG(entry_st.st_mode):
                    raise ContractViolation(
                        f"trajectory entry {entry.name!r} must be a regular file"
                    )
                dir_hits.append(entry)
            if not dir_hits:
                raise ContractViolation(
                    f"no trajectory JSON files found in directory: {candidate}"
                )
            collected.extend(dir_hits)
        elif stat.S_ISREG(st.st_mode):
            collected.append(candidate)
        else:
            raise ContractViolation("trajectory path must be a regular file or directory")
    return collected


def _load_json_object_file(path_value: str, *, label: str) -> Dict[str, Any]:
    """Safely read a regular non-symlink UTF-8 JSON object without leaking local paths."""
    if not isinstance(path_value, str) or not path_value.strip():
        raise ContractViolation(f"{label} path must not be empty")
    try:
        raw_text = calibration._read_regular_non_symlink_text(
            path_value,
            label=label,
        )
    except ContractViolation as exc:
        detail = str(exc)
        for safe_prefix in (
            "symlink is forbidden",
            f"{label} must be a regular file",
            f"{label} changed to non-regular file",
            f"{label} must not be empty",
        ):
            if detail.startswith(safe_prefix):
                raise ContractViolation(detail) from None
        if detail.startswith(f"{label} must be valid UTF-8"):
            raise ContractViolation(f"{label} must be valid UTF-8") from None
        raise ContractViolation(f"unable to read {label} safely") from None

    try:
        parsed = calibration._parse_strict_json(
            raw_text,
            source_label=label,
        )
    except ContractViolation as exc:
        detail = str(exc)
        if detail.startswith(f"duplicate JSON object key(s) in {label}"):
            raise ContractViolation(f"duplicate JSON object key(s) in {label}") from None
        raise ContractViolation(f"invalid JSON in {label}") from None

    if not isinstance(parsed, dict):
        raise ContractViolation(f"{label} must be a JSON object")
    return parsed


def _load_promotion_report(path_value: str) -> Dict[str, Any]:
    """Read and validate a calibration promotion report JSON object from disk."""
    parsed = _load_json_object_file(path_value, label="promotion_report")
    if "report" in parsed and not any(
        key in parsed for key in ("ece", "human_approved", "sample_count")
    ):
        inner = parsed["report"]
        if not isinstance(inner, dict):
            raise ContractViolation("promotion_report.report must be a JSON object")
        return inner
    return parsed


def _load_approval_record(path_value: str) -> Dict[str, Any]:
    """Read and validate an explicit human approval record JSON object from disk."""
    return _load_json_object_file(path_value, label="approval_record")


def _handle_run(
    args: argparse.Namespace,
    effective_env: Mapping[str, str],
    *,
    stderr: Optional[TextIO] = None,
) -> Dict[str, Any]:
    guard: Optional[KevhRedlineGuard] = None
    if args.node_id is not None:
        guard = KevhRedlineGuard(
            repo_root=args.kevh_root,
            allow_unavailable=not bool(args.require_kevh),
            registry_path=args.kevh_registry,
        )
        guard.check_node(args.node_id)

    if args.config is not None:
        if not isinstance(args.config, str) or not args.config.strip():
            raise ConfigError("config path must not be empty")
        cfg = load_config(Path(args.config))
    else:
        cfg = _default_shadow_config()

    loaded_report: Optional[Dict[str, Any]] = None
    if args.promotion_report is not None:
        loaded_report = _load_promotion_report(args.promotion_report)

    loaded_approval: Optional[Dict[str, Any]] = None
    if args.approval_record is not None:
        loaded_approval = _load_approval_record(args.approval_record)

    runtime_version_tuple: Optional[RuntimeVersionTuple] = None
    if args.dataset_fingerprint is not None:
        if (
            not isinstance(args.dataset_fingerprint, str)
            or not args.dataset_fingerprint.strip()
            or args.dataset_fingerprint != args.dataset_fingerprint.strip()
            or any(ord(ch) < 32 or ord(ch) == 127 for ch in args.dataset_fingerprint)
        ):
            raise ContractViolation(
                "dataset_fingerprint must be a non-empty string without surrounding whitespace or control characters"
            )
        runtime_version_tuple = RuntimeVersionTuple(
            model_version=cfg.system1.model_id,
            config_fingerprint=compute_config_fingerprint(cfg),
            dataset_fingerprint=args.dataset_fingerprint,
        )

    memory_cfg = MemoryConfig.from_args_env(args, effective_env)
    if args.memory_query is not None and (
        not isinstance(args.memory_query, str) or not args.memory_query.strip()
    ):
        raise ConfigError("memory_query must not be empty")

    save_trajectory = not bool(args.no_save_trajectory)
    save_search_tree = bool(
        args.save_search_tree or args.search_tree_rel_path is not None
    )
    save_shadow_observations = bool(
        args.save_shadow_observations or args.shadow_observations_rel_path is not None
    )

    private_root: Optional[Path] = None
    search_tree_rel: Optional[Path] = None
    shadow_obs_rel: Optional[Path] = None
    repo_root_path = Path(args.repo_root)

    if save_trajectory or save_search_tree or save_shadow_observations:
        private_root = overlay.require_private_dir(
            repo_root_path,
            env=effective_env,
            env_var=cfg.overlay.private_dir_env,
        )
        safe_tree_id = overlay.validate_tree_id(args.tree_id)
        if save_trajectory:
            traj_rel = overlay.validate_relative_private_path(
                f"trajectory-{safe_tree_id}.json"
                if args.trajectory_rel_path is None
                else args.trajectory_rel_path
            )
            _validate_private_target_boundary(repo_root_path, private_root, traj_rel)
        if save_search_tree:
            search_tree_rel = overlay.validate_relative_private_path(
                f"search-tree-{safe_tree_id}.json"
                if args.search_tree_rel_path is None
                else args.search_tree_rel_path
            )
            _validate_private_target_boundary(
                repo_root_path, private_root, search_tree_rel
            )
        if save_shadow_observations:
            if cfg.shadow_mode.mode != "shadow":
                raise ContractViolation(
                    "saving shadow observations requires shadow_mode.mode == 'shadow'"
                )
            shadow_obs_rel = shadow_store.validate_shadow_obs_rel_path(
                f"shadow/shadow-observations-{safe_tree_id}.jsonl"
                if args.shadow_observations_rel_path is None
                else args.shadow_observations_rel_path
            )
            _validate_private_target_boundary(
                repo_root_path, private_root, shadow_obs_rel
            )

    if args.system1 == "fake":
        system1_client: Any = FakeFastEvaluator(model=cfg.system1.model_id)
    else:
        s1_timeout = max(0.05, cfg.latency_budget.per_round_ms / 1000.0)
        system1_client = HttpSystemOneTransport(
            args.system1_url,
            model=cfg.system1.model_id,
            timeout=s1_timeout,
        )

    sys2_timeout = (
        float(cfg.latency_budget.full_run_max_seconds)
        if args.system2_timeout is None
        else float(args.system2_timeout)
    )
    gateway = HttpChatGateway(
        args.system2_url,
        model=args.system2_model,
        api_key_env=args.api_key_env,
        timeout=sys2_timeout,
        max_retries=args.system2_max_retries,
        allow_remote=bool(args.allow_remote_system2),
    )
    policy_generator = HttpPolicyGenerator(gateway)
    final_executor = HttpFinalExecutor(gateway)
    trajectory_store = (
        TrajectoryStore.from_config(cfg, repo_root_path, env=effective_env)
        if save_trajectory
        else None
    )
    engine = DecisionEngine(
        cfg,
        policy_generator,
        final_executor,
        system1_client=system1_client,
        trajectory_store=trajectory_store,
        env=effective_env,
        promotion_report=loaded_report,
        approval_record=loaded_approval,
        runtime_version_tuple=runtime_version_tuple,
        require_promotion_gate=(cfg.shadow_mode.mode == "active"),
    )

    manual_domain_rules = tuple(args.domain_rule) if args.domain_rule else ()
    manual_constraints = tuple(args.constraint) if args.constraint else ()
    manual_retrieved_data = tuple(args.retrieved_data) if args.retrieved_data else ()

    memory_result: Optional[MemoryLoadResult] = None
    if memory_cfg.any_enabled:
        memory_query = (
            args.memory_query.strip()
            if args.memory_query is not None
            else args.goal
        )
        memory_result = load_dual_memory(
            memory_cfg,
            memory_query,
            environ=effective_env,
        )
        domain_rules = manual_domain_rules + memory_result.domain_rules
        constraints = manual_constraints + memory_result.constraints
        retrieved_data = manual_retrieved_data + memory_result.retrieved_data
    else:
        domain_rules = manual_domain_rules
        constraints = manual_constraints
        retrieved_data = manual_retrieved_data

    try:
        if guard is not None:
            result = run_with_redline_guard(
                guard,
                args.node_id,
                engine,
                args.goal,
                tree_id=args.tree_id,
                domain_rules=domain_rules,
                constraints=constraints,
                retrieved_data=retrieved_data,
                rel_trajectory_path=args.trajectory_rel_path,
            )
        else:
            result = engine.run(
                args.goal,
                tree_id=args.tree_id,
                domain_rules=domain_rules,
                constraints=constraints,
                retrieved_data=retrieved_data,
                rel_trajectory_path=args.trajectory_rel_path,
            )
    except Exception:
        if save_search_tree:
            partial_snapshot = engine.last_partial_search_tree_snapshot
            if partial_snapshot is not None:
                assert private_root is not None and search_tree_rel is not None
                try:
                    overlay.atomic_write_private_json(
                        private_root,
                        search_tree_rel,
                        partial_snapshot,
                    )
                except Exception as write_exc:
                    diag_stream = sys.stderr if stderr is None else stderr
                    try:
                        diag_stream.write(
                            f"partial_search_tree_snapshot_write_failed: {type(write_exc).__name__}\n"
                        )
                    except Exception:
                        pass
        raise

    written_tree_path: Optional[Path] = None
    if save_search_tree:
        assert private_root is not None and search_tree_rel is not None
        if result.search_tree_snapshot is None:
            raise ContractViolation("search_tree_snapshot is unavailable")
        written_tree_path = overlay.atomic_write_private_json(
            private_root,
            search_tree_rel,
            result.search_tree_snapshot,
        )

    shadow_outcome: Optional[shadow_store.ShadowObservationPersistenceOutcome] = None
    if save_shadow_observations:
        assert private_root is not None and shadow_obs_rel is not None
        shadow_observations = shadow_store.extract_shadow_observations(
            engine.shadow_observations,
            tree_id=args.tree_id,
            effective_mode=result.effective_mode,
            stop_reason=result.stop_reason,
            viable=result.viable,
        )
        shadow_outcome = shadow_store.persist_shadow_observations(
            repo_root_path,
            shadow_observations,
            output_rel_path=shadow_obs_rel,
            env=effective_env,
            private_dir_env=cfg.overlay.private_dir_env,
        )

    traj_outcome = result.trajectory_outcome
    payload: Dict[str, Any] = {
        "command": "run",
        "tree_id": args.tree_id,
        "stop_reason": result.stop_reason,
        "viable": result.viable,
        "final_output": result.final_output,
        "golden_trajectory": list(result.golden_trajectory),
        "iterations": result.iterations,
        "effective_mode": result.effective_mode,
        "rollback_triggered": result.rollback_triggered,
        "rollback_reason": result.rollback_reason,
        "system1_calls_after_rollback": result.system1_calls_after_rollback,
        "trajectory_saved": traj_outcome.saved if traj_outcome is not None else False,
        "trajectory_reason": (
            traj_outcome.reason if traj_outcome is not None else "disabled"
        ),
        "trajectory_path": traj_outcome.path if traj_outcome is not None else None,
        "search_tree_path": (
            str(written_tree_path) if written_tree_path is not None else None
        ),
    }
    if memory_result is not None:
        payload["memory_context"] = memory_result.to_summary()
    if shadow_outcome is not None:
        payload["shadow_observations"] = shadow_outcome.to_dict()
    return payload


def _handle_export(
    args: argparse.Namespace,
    effective_env: Mapping[str, str],
) -> Dict[str, Any]:
    trajectory_paths = _collect_trajectory_paths(args.trajectories)
    resolved_search_trees: Any = None
    if args.search_trees is not None and len(args.search_trees) > 0:
        if len(args.search_trees) == 1:
            resolved_search_trees = args.search_trees[0]
        else:
            resolved_search_trees = list(args.search_trees)

    outcome = distill.export_distill_datasets(
        args.repo_root,
        trajectory_paths,
        args.task_map,
        kind=args.kind,
        min_margin=args.min_margin,
        val_ratio=args.val_ratio,
        output_dir_rel=args.output_dir,
        search_trees=resolved_search_trees,
        env=effective_env,
    )
    return {
        "command": "export",
        "kind": outcome.kind,
        "output_dir": outcome.output_dir,
        "counts": dict(outcome.counts),
        "written_files": dict(outcome.written_files),
        "train_task_ids": list(outcome.train_task_ids),
        "val_task_ids": list(outcome.val_task_ids),
        "train_tree_ids": list(outcome.train_tree_ids),
        "val_tree_ids": list(outcome.val_tree_ids),
    }


def _handle_calibrate(
    args: argparse.Namespace,
    effective_env: Mapping[str, str],
) -> Dict[str, Any]:
    outcome = calibration.run_batch_calibration(
        args.repo_root,
        args.observations,
        labels=args.labels,
        output_rel_path=args.output,
        config=args.config,
        ece_max=args.ece_max,
        human_approved=bool(args.human_approved),
        num_bins=args.num_bins,
        env=effective_env,
    )
    return {
        "command": "calibrate",
        "output_path": str(outcome.output_path),
        "report": outcome.report.to_dict(),
    }


def main(
    argv: Optional[Sequence[str]] = None,
    *,
    stdout: Optional[TextIO] = None,
    stderr: Optional[TextIO] = None,
    env: Optional[Mapping[str, str]] = None,
) -> int:
    """Unified CLI entry point returning deterministic exit codes with secret redaction."""
    out_stream = sys.stdout if stdout is None else stdout
    err_stream = sys.stderr if stderr is None else stderr
    if env is not None and not isinstance(env, Mapping):
        err_stream.write("Error (ContractViolation): env must be a mapping or None\n")
        return 1

    arg_list = list(sys.argv[1:] if argv is None else argv)
    effective_env: Mapping[str, str] = os.environ if env is None else env
    env_names = _extract_api_key_env_names(arg_list)
    secrets = _collect_secret_values(env_names, env)

    parser = build_parser()
    buf_out = io.StringIO()
    buf_err = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf_out):
            with contextlib.redirect_stderr(buf_err):
                args = parser.parse_args(arg_list)
                if args.command == "run" and args.system1 == "http":
                    if not isinstance(args.system1_url, str) or not args.system1_url.strip():
                        parser.error("--system1 http requires --system1-url")
    except SystemExit as exc:
        raw_out = buf_out.getvalue()
        raw_err = buf_err.getvalue()
        if raw_out:
            out_stream.write(_redact_text(raw_out, secrets))
        if raw_err:
            err_stream.write(_redact_text(raw_err, secrets))
        code = exc.code if isinstance(exc.code, int) else 2
        return code

    if getattr(args, "command", None) == "run":
        env_names = _extract_api_key_env_names(
            arg_list, getattr(args, "api_key_env", None)
        )
        secrets = _collect_secret_values(env_names, env)

    try:
        if args.command == "run":
            payload = _handle_run(args, effective_env, stderr=err_stream)
        elif args.command == "export":
            payload = _handle_export(args, effective_env)
        elif args.command == "calibrate":
            payload = _handle_calibrate(args, effective_env)
        else:
            raise ContractViolation(f"unsupported CLI command: {args.command!r}")

        safe_payload = _redact_payload(payload, secrets)
        rendered = (
            json.dumps(
                safe_payload,
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
                allow_nan=False,
            )
            + "\n"
        )
        out_stream.write(_redact_text(rendered, secrets))
        return 0
    except (EngineError, OSError, ValueError, RuntimeError) as exc:
        msg = _redact_text(f"Error ({type(exc).__name__}): {exc}\n", secrets)
        err_stream.write(msg)
        return 1
    except Exception as exc:
        msg = _redact_text(f"Error ({type(exc).__name__}): {exc}\n", secrets)
        err_stream.write(msg)
        return 1


if __name__ == "__main__":
    sys.exit(main())
