from __future__ import annotations

"""Offline deterministic same-budget 4-baseline benchmark under strict l2_only isolation."""

import argparse
import hashlib
import json
import random
import statistics
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
SCHEMAS_DIR = REPO_ROOT / "schemas"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from mcts_engine.config import EngineConfig, SearchConfig, load_config  # noqa: E402
from mcts_engine.context import StateBuilder  # noqa: E402
from mcts_engine.models import Candidate, StateSnapshot  # noqa: E402
from mcts_engine.overlay import PRIVATE_DIR_ENV  # noqa: E402
from mcts_engine.rollback import ROLLBACK_ENV_VAR  # noqa: E402
from mcts_engine.tree import TreeManager  # noqa: E402

SCHEMA_VERSION = "mcts-baseline-bench/1"
DEFAULT_SEED = 42
DEFAULT_BUDGETS_STR = "8,16,32"
DEFAULT_TRIALS = 15
LANDSCAPES: Tuple[str, ...] = ("unimodal", "shallow_trap", "deep_multistep")
BASELINES: Tuple[str, ...] = ("Single", "Best-of-N", "Sequential", "MCTS")
BRANCHING_FACTOR = 3
MAX_DEPTH = 4
ACTION_TOKENS: Tuple[str, ...] = ("a0", "a1", "a2")


@dataclass(frozen=True)
class TrialSpec:
    """Deterministic trial specification mapping canonical actions to permuted IDs."""

    landscape: str
    trial_index: int
    trial_seed: int
    action_perm: Tuple[Tuple[str, ...], ...]
    prior_noise: Tuple[Tuple[float, ...], ...]


@dataclass(frozen=True)
class SearchRunOutcome:
    """Result of one baseline running on one (landscape, trial, budget)."""

    baseline: str
    best_score: float
    convergence_step: int
    budget_used: int
    best_path: Tuple[str, ...]
    l1_calls: int = 0


def build_l2_only_config(*, max_iterations: int = 8, top_k: int = 2) -> EngineConfig:
    """Build a schema-validated EngineConfig in strict l2_only mode."""
    return load_config(
        {
            "schema_version": 1,
            "search": {
                "max_iterations": max_iterations,
                "ucb1_c": 1.2,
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
                "full_run_max_seconds": 30,
            },
            "fallback": {
                "strategy": "local_lightweight_model",
            },
            "rollback": {
                "env_var": ROLLBACK_ENV_VAR,
                "check_before_each_iteration": True,
                "max_effect_seconds": 3,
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
        },
        schema_dir=SCHEMAS_DIR,
    )


def build_trial_spec(landscape: str, trial_index: int, base_seed: int) -> TrialSpec:
    """Deterministically generate a trial action permutation and mild prior noise."""
    seed_material = f"{base_seed}:{landscape}:{trial_index}".encode("utf-8")
    trial_seed = int(hashlib.sha256(seed_material).hexdigest()[:8], 16)
    rng = random.Random(trial_seed)
    perms: List[Tuple[str, ...]] = []
    noises: List[Tuple[float, ...]] = []
    for _depth in range(MAX_DEPTH):
        ids = list(ACTION_TOKENS)
        rng.shuffle(ids)
        perms.append(tuple(ids))
        noises.append(
            tuple(round(rng.uniform(-0.04, 0.04), 6) for _ in range(BRANCHING_FACTOR))
        )
    return TrialSpec(
        landscape=landscape,
        trial_index=trial_index,
        trial_seed=trial_seed,
        action_perm=tuple(perms),
        prior_noise=tuple(noises),
    )


def _canonical_path(spec: TrialSpec, action_path: Tuple[str, ...]) -> Tuple[int, ...]:
    canonical: List[int] = []
    for depth_idx, aid in enumerate(action_path):
        perm = spec.action_perm[depth_idx]
        canonical.append(perm.index(aid))
    return tuple(canonical)


def evaluate_landscape_score(spec: TrialSpec, action_path: Tuple[str, ...]) -> float:
    """Pure deterministic score in [1.0, 10.0] for three synthetic decision terrains."""
    if not action_path:
        return 3.0
    cpath = _canonical_path(spec, action_path)
    depth = len(cpath)

    if spec.landscape == "unimodal":
        step_rewards = {0: 1.6, 1: 0.75, 2: 0.15}
        raw = 3.0 + sum(step_rewards[c] for c in cpath)
        return round(min(10.0, max(1.0, raw)), 4)

    if spec.landscape == "shallow_trap":
        first = cpath[0]
        if first == 0:
            trap_curve = [7.4, 7.55, 7.5, 7.45]
            penalty = sum(0.25 for c in cpath[1:] if c != 0)
            return round(max(1.0, trap_curve[depth - 1] - penalty), 4)
        if first == 1:
            mid_curve = [5.4, 5.8, 6.0, 6.1]
            return round(mid_curve[depth - 1], 4)
        target = (2, 1, 2, 0)
        matched = 0
        for idx, c in enumerate(cpath):
            if c == target[idx]:
                matched += 1
            else:
                break
        if matched == depth:
            climb = [4.6, 6.8, 8.5, 9.6]
            return round(climb[depth - 1], 4)
        base = 4.6 + 0.9 * matched - 0.35 * (depth - matched)
        return round(min(10.0, max(1.0, base)), 4)

    if spec.landscape == "deep_multistep":
        target = (1, 2, 0, 1)
        matched = 0
        for idx, c in enumerate(cpath):
            if c == target[idx]:
                matched += 1
            else:
                break
        if matched == 4:
            return 9.8
        if matched == 3 and depth == 3:
            return 7.6
        if matched == 2 and depth == 2:
            return 5.4
        if matched == 1 and depth == 1:
            return 4.8
        if cpath[0] == 0:
            distractor = [5.8, 6.3, 6.5, 6.4]
            return round(
                distractor[depth - 1] - 0.2 * sum(1 for c in cpath if c != 0),
                4,
            )
        return round(max(1.5, 4.3 + 0.3 * matched - 0.25 * (depth - matched)), 4)

    raise ValueError(f"Unknown landscape: {spec.landscape!r}")


def candidate_priors_for_node(
    spec: TrialSpec,
    action_path: Tuple[str, ...],
) -> Tuple[Candidate, ...]:
    """Return ordered Candidate actions with realistic imperfect prior probabilities."""
    depth = len(action_path)
    if depth >= MAX_DEPTH:
        return ()
    perm = spec.action_perm[depth]
    noises = spec.prior_noise[depth]

    if spec.landscape == "unimodal":
        base_weights = (0.60, 0.25, 0.15)
    elif spec.landscape == "shallow_trap":
        base_weights = (0.52, 0.20, 0.28) if depth == 0 else (0.36, 0.34, 0.30)
    else:
        base_weights = (0.42, 0.32, 0.26) if depth == 0 else (0.35, 0.33, 0.32)

    raw_by_id: Dict[str, float] = {}
    for canonical_idx, aid in enumerate(perm):
        w = max(0.05, base_weights[canonical_idx] + noises[canonical_idx])
        raw_by_id[aid] = w

    total = sum(raw_by_id.values())
    return tuple(
        Candidate(
            action_id=aid,
            description=f"step-d{depth + 1}-{aid}",
            probability=round(raw_by_id[aid] / total, 6),
        )
        for aid in ACTION_TOKENS
    )


class BudgetedScorer:
    """Shared deterministic scorer strictly enforcing evaluation budget B."""

    def __init__(self, spec: TrialSpec, budget: int) -> None:
        self._spec = spec
        self._budget = budget
        self._used = 0
        self._best_score = 0.0
        self._best_step = 0
        self._best_path: Tuple[str, ...] = ()

    @property
    def remaining(self) -> int:
        return self._budget - self._used

    @property
    def used(self) -> int:
        return self._used

    @property
    def best_score(self) -> float:
        return self._best_score

    @property
    def convergence_step(self) -> int:
        return self._best_step

    @property
    def best_path(self) -> Tuple[str, ...]:
        return self._best_path

    def evaluate(self, action_path: Tuple[str, ...]) -> Optional[float]:
        """Consume 1 unit of budget and return deterministic score, or None if exhausted."""
        if self._used >= self._budget:
            return None
        self._used += 1
        score = evaluate_landscape_score(self._spec, action_path)
        if score > self._best_score:
            self._best_score = score
            self._best_step = self._used
            self._best_path = action_path
        return score


def run_single_baseline(spec: TrialSpec, budget: int) -> SearchRunOutcome:
    """Single-path greedy rollout guided only by prior probability."""
    scorer = BudgetedScorer(spec, budget)
    path: List[str] = []
    for _depth in range(MAX_DEPTH):
        if scorer.remaining <= 0:
            break
        cands = candidate_priors_for_node(spec, tuple(path))
        best_cand = max(cands, key=lambda c: (c.probability or 0.0, c.action_id))
        path.append(best_cand.action_id)
        scorer.evaluate(tuple(path))
    return SearchRunOutcome(
        baseline="Single",
        best_score=scorer.best_score,
        convergence_step=scorer.convergence_step,
        budget_used=scorer.used,
        best_path=scorer.best_path,
        l1_calls=0,
    )


def run_best_of_n_baseline(spec: TrialSpec, budget: int) -> SearchRunOutcome:
    """Best-of-N independent sampled trajectories spending up to budget B evaluations."""
    scorer = BudgetedScorer(spec, budget)
    rng = random.Random(spec.trial_seed + 101)
    while scorer.remaining > 0:
        path: List[str] = []
        for _depth in range(MAX_DEPTH):
            cands = candidate_priors_for_node(spec, tuple(path))
            weights = [c.probability or 0.33 for c in cands]
            chosen = rng.choices(cands, weights=weights, k=1)[0]
            path.append(chosen.action_id)
        scorer.evaluate(tuple(path))
    return SearchRunOutcome(
        baseline="Best-of-N",
        best_score=scorer.best_score,
        convergence_step=scorer.convergence_step,
        budget_used=scorer.used,
        best_path=scorer.best_path,
        l1_calls=0,
    )


def run_sequential_baseline(spec: TrialSpec, budget: int) -> SearchRunOutcome:
    """Sequential greedy beam-1 plus local refinement until budget B is exhausted."""
    scorer = BudgetedScorer(spec, budget)
    rng = random.Random(spec.trial_seed + 202)
    current_path: Tuple[str, ...] = ()
    current_score: float = -1.0
    for _depth in range(MAX_DEPTH):
        if scorer.remaining <= 0:
            break
        cands = candidate_priors_for_node(spec, current_path)
        best_child_path: Optional[Tuple[str, ...]] = None
        best_child_score = -1.0
        for cand in cands:
            if scorer.remaining <= 0:
                break
            child_path = current_path + (cand.action_id,)
            sc = scorer.evaluate(child_path)
            if sc is not None and sc > best_child_score:
                best_child_score = sc
                best_child_path = child_path
        if best_child_path is None:
            break
        current_path = best_child_path
        current_score = best_child_score

    while scorer.remaining > 0 and len(current_path) > 0:
        pos = rng.randrange(len(current_path))
        alt_choices = [tok for tok in ACTION_TOKENS if tok != current_path[pos]]
        new_tok = rng.choice(alt_choices)
        mutated = current_path[:pos] + (new_tok,) + current_path[pos + 1 :]
        sc = scorer.evaluate(mutated)
        if sc is not None and sc >= current_score:
            current_path = mutated
            current_score = sc

    return SearchRunOutcome(
        baseline="Sequential",
        best_score=scorer.best_score,
        convergence_step=scorer.convergence_step,
        budget_used=scorer.used,
        best_path=scorer.best_path,
        l1_calls=0,
    )


def run_mcts_baseline(spec: TrialSpec, budget: int) -> SearchRunOutcome:
    """Real TreeManager UCB1 search under exact evaluation budget B."""
    scorer = BudgetedScorer(spec, budget)
    search_cfg = SearchConfig(max_iterations=budget, ucb1_c=1.2, top_k=2)
    builder = StateBuilder()
    root_snap = builder.build_root(
        goal=f"optimize-{spec.landscape}-t{spec.trial_index}",
        root_id="root",
    )
    tree = TreeManager(
        tree_id=f"bench-{spec.landscape}-b{budget}-t{spec.trial_index}",
        root_snapshot=root_snap,
        max_iterations=search_cfg.max_iterations,
        ucb1_c=search_cfg.ucb1_c,
    )
    node_paths: Dict[str, Tuple[str, ...]] = {"root": ()}

    while scorer.remaining > 0:
        if tree.check_convergence() is not None:
            break
        selected = tree.select_node()
        if selected is None:
            break
        parent_path = node_paths[selected.node_id]
        if len(parent_path) >= MAX_DEPTH:
            sc = scorer.evaluate(parent_path)
            if sc is not None:
                tree.backpropagate_score(selected.node_id, sc)
            tree.increment_iteration()
            continue

        cands = candidate_priors_for_node(spec, parent_path)
        k_eval = min(search_cfg.top_k, scorer.remaining, len(cands))
        ranked = tuple(
            c.action_id
            for c in sorted(
                cands,
                key=lambda c: (c.probability or 0.0, c.action_id),
                reverse=True,
            )[:k_eval]
        )
        probs = {c.action_id: float(c.probability or 0.33) for c in cands}
        child_snaps: Dict[str, StateSnapshot] = {}
        for cand in cands:
            cid = f"{selected.node_id}:{cand.action_id}"
            child_snaps[cand.action_id] = builder.build_child(
                selected.snapshot,
                f"{cand.action_id}: {cand.description}",
                child_node_id=cid,
            )

        open_children = tree.expand_node(
            parent_id=selected.node_id,
            candidates=cands,
            retained_action_ids=ranked,
            child_snapshots=child_snaps,
            probabilities=probs,
        )
        for child in open_children:
            assert child.action_id is not None
            cpath = parent_path + (child.action_id,)
            node_paths[child.node_id] = cpath
            sc = scorer.evaluate(cpath)
            if sc is None:
                break
            tree.backpropagate_score(child.node_id, sc)
        tree.increment_iteration()

    return SearchRunOutcome(
        baseline="MCTS",
        best_score=scorer.best_score,
        convergence_step=scorer.convergence_step,
        budget_used=scorer.used,
        best_path=scorer.best_path,
        l1_calls=0,
    )


def run_benchmark(
    *,
    seed: int,
    budgets: Sequence[int],
    trials: int,
) -> Dict[str, Any]:
    """Execute deterministic same-budget 4-baseline benchmark under l2_only isolation."""
    if isinstance(trials, bool) or not isinstance(trials, int) or trials <= 0:
        raise ValueError("--trials must be a positive integer")
    if not budgets:
        raise ValueError("--budgets must contain at least one positive integer")
    for b in budgets:
        if isinstance(b, bool) or not isinstance(b, int) or b <= 0:
            raise ValueError(f"--budgets values must be positive integers, got {b!r}")

    l2_cfg = build_l2_only_config(max_iterations=max(budgets), top_k=2)
    l2_only_isolated = (
        l2_cfg.shadow_mode.mode == "l2_only"
        and l2_cfg.shadow_mode.enables_l1_traffic is False
        and l2_cfg.shadow_mode.decision_applied is False
    )

    runners: Dict[str, Callable[[TrialSpec, int], SearchRunOutcome]] = {
        "Single": run_single_baseline,
        "Best-of-N": run_best_of_n_baseline,
        "Sequential": run_sequential_baseline,
        "MCTS": run_mcts_baseline,
    }

    by_landscape_budget: Dict[str, Dict[str, Dict[str, Any]]] = {}
    landscape_summary: Dict[str, Dict[str, Any]] = {}
    total_l1_calls = 0

    for landscape in LANDSCAPES:
        by_landscape_budget[landscape] = {}
        landscape_scores_by_baseline: Dict[str, List[float]] = {b: [] for b in BASELINES}
        landscape_wins_by_baseline: Dict[str, int] = {b: 0 for b in BASELINES}
        landscape_trials_total = 0

        for budget in budgets:
            per_baseline_outcomes: Dict[str, List[SearchRunOutcome]] = {
                b: [] for b in BASELINES
            }
            win_counts: Dict[str, int] = {b: 0 for b in BASELINES}

            for t_idx in range(trials):
                spec = build_trial_spec(landscape, t_idx, base_seed=seed)
                trial_results: Dict[str, SearchRunOutcome] = {}
                for b_name in BASELINES:
                    out = runners[b_name](spec, budget)
                    trial_results[b_name] = out
                    per_baseline_outcomes[b_name].append(out)
                    total_l1_calls += out.l1_calls

                best_trial_score = max(r.best_score for r in trial_results.values())
                for b_name, out in trial_results.items():
                    if abs(out.best_score - best_trial_score) <= 1e-9:
                        win_counts[b_name] += 1
                        landscape_wins_by_baseline[b_name] += 1
                    landscape_scores_by_baseline[b_name].append(out.best_score)
                landscape_trials_total += 1

            cell_metrics: Dict[str, Any] = {}
            for b_name in BASELINES:
                outs = per_baseline_outcomes[b_name]
                cell_metrics[b_name] = {
                    "mean_best_score": round(
                        statistics.mean(o.best_score for o in outs), 4
                    ),
                    "max_best_score": round(max(o.best_score for o in outs), 4),
                    "mean_convergence_step": round(
                        statistics.mean(o.convergence_step for o in outs), 2
                    ),
                    "mean_budget_used": round(
                        statistics.mean(o.budget_used for o in outs), 2
                    ),
                    "win_rate": round(win_counts[b_name] / trials, 4),
                }
            by_landscape_budget[landscape][f"budget_{budget}"] = cell_metrics

        winner = max(
            BASELINES,
            key=lambda b: (
                statistics.mean(landscape_scores_by_baseline[b]),
                landscape_wins_by_baseline[b],
            ),
        )
        landscape_summary[landscape] = {
            "overall_winner": winner,
            "mean_best_score_by_baseline": {
                b: round(statistics.mean(landscape_scores_by_baseline[b]), 4)
                for b in BASELINES
            },
            "win_rate_by_baseline": {
                b: round(landscape_wins_by_baseline[b] / landscape_trials_total, 4)
                for b in BASELINES
            },
        }

    return {
        "schema_version": SCHEMA_VERSION,
        "seed": seed,
        "budgets": list(budgets),
        "trials_per_cell": trials,
        "landscapes": list(LANDSCAPES),
        "baselines": list(BASELINES),
        "isolation_mode": "l2_only",
        "l2_only_isolation": l2_only_isolated,
        "zero_l1_calls": total_l1_calls == 0,
        "total_l1_calls": total_l1_calls,
        "by_landscape_budget": by_landscape_budget,
        "landscape_summary": landscape_summary,
    }


def _parse_budgets(raw: str) -> List[int]:
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("--budgets must be a non-empty comma-separated list of positive integers")
    parts = [p.strip() for p in raw.split(",")]
    if any(not p for p in parts):
        raise ValueError(f"invalid --budgets specification: {raw!r}")
    budgets: List[int] = []
    seen = set()
    for part in parts:
        val = int(part)
        if val <= 0:
            raise ValueError(f"--budgets values must be > 0, got {val}")
        if val in seen:
            raise ValueError(f"duplicate budget value in --budgets: {val}")
        seen.add(val)
        budgets.append(val)
    return budgets


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="benchmark_baselines.py",
        description="Deterministic offline 4-baseline same-budget benchmark under l2_only isolation.",
        allow_abbrev=False,
    )
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED, help="Deterministic seed.")
    parser.add_argument(
        "--budgets",
        type=str,
        default=DEFAULT_BUDGETS_STR,
        help="Comma-separated positive integer budgets (e.g. 8,16,32).",
    )
    parser.add_argument(
        "--trials",
        type=int,
        default=DEFAULT_TRIALS,
        help="Positive integer number of trials per (landscape, budget) cell.",
    )
    parser.add_argument(
        "--out",
        type=str,
        default=None,
        help="Optional output JSON file path.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        default=False,
        help="Print deterministic JSON output to stdout.",
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    try:
        budgets = _parse_budgets(args.budgets)
        payload = run_benchmark(seed=args.seed, budgets=budgets, trials=args.trials)
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    rendered = (
        json.dumps(payload, indent=2, ensure_ascii=False, sort_keys=True, allow_nan=False)
        + "\n"
    )
    if args.out is not None:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        with out_path.open("w", encoding="utf-8", newline="\n") as fh:
            fh.write(rendered)

    if args.json:
        sys.stdout.write(rendered)
    elif args.out is None:
        sys.stdout.write(rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
