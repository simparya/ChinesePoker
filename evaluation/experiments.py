"""Experiments B (optimisation quality), C (robustness), D (opponent adaptation)
plus the Agent-2 pruning-regret benchmark. Every function writes CSVs to
outputs/results/ and returns DataFrames; numbers come only from actual runs."""
from __future__ import annotations

import json
import time
from multiprocessing import get_context
from pathlib import Path

import numpy as np
import pandas as pd

from agents.monte_carlo_optimizer import MonteCarloOptimizer, homogeneous_model, uniform_model
from agents.opponent_profiler import OpponentProfiler
from agents.opponent_simulator import TRAIN_POLICIES, PolicyFactory
from agents.tradeoff_evaluator import TradeoffEvaluator
from game.deck import deal
from game.rules_config import RulesConfig
from .metrics import mean_ci, paired_diff_ci
from .tournament import OPPONENT_CONFIGS, run_tournament

RESULTS = Path(__file__).resolve().parent.parent / "outputs" / "results"


def _save(df: pd.DataFrame, name: str, cfg: RulesConfig, meta: dict | None = None) -> Path:
    RESULTS.mkdir(parents=True, exist_ok=True)
    p = RESULTS / f"{name}.csv"
    df.to_csv(p, index=False)
    (RESULTS / f"{name}.meta.json").write_text(json.dumps(
        {"rules": cfg.to_dict(), "rules_hash": cfg.short_hash(), **(meta or {})}, indent=2))
    return p


def warm(opt: MonteCarloOptimizer) -> MonteCarloOptimizer:
    """Load pools before forking workers."""
    from agents.monte_carlo_optimizer import policy_totals
    for p in policy_totals(opt.model):
        opt._pool(p)
    return opt


# ------------------------------------------------------------------ Experiment B
def experiment_b(cfg, factory, n_tables=3000, seed=2001, budgets=(500, 2000, 8000, 20000)):
    dealers = {n: factory.policy(n) for n in ("random", "greedy", "balanced")}
    for b in budgets:
        dealers[f"mc_{b}"] = warm(MonteCarloOptimizer(cfg, factory, budget=b, adaptive=False, name=f"mc_{b}"))
    dealers["mc_adaptive_20000"] = warm(MonteCarloOptimizer(cfg, factory, budget=20000, adaptive=True))
    opps = {k: OPPONENT_CONFIGS[k] for k in ("mixed_strong", "mixed_weak", "mc_opp", "heldout_mix")}
    res = run_tournament(cfg, dealers, opps, factory, n_tables, seed)
    df = res.summary(reference=f"mc_{budgets[-1]}")
    _save(df, "experiment_b_budget", cfg, {"n_tables": n_tables, "seed": seed})
    return df, res


def pruning_regret(cfg, factory, n_hands=400, seed=2002, per_profile=6):
    """Agent 2: Q* over all legal layouts vs best Q inside the shortlist (same scenarios)."""
    opt = warm(MonteCarloOptimizer(cfg, factory, budget=20000))
    te = TradeoffEvaluator(factory.reference(TRAIN_POLICIES), per_profile=per_profile)
    rng = np.random.default_rng(seed)
    recs = []
    for i in range(n_hands):
        hand = deal(rng, num_players=1)[0]
        ls, q, _ = opt.evaluate(hand, offset=i * 7919)
        sl = te.shortlist(ls)
        recs.append({"q_best": np.nanmax(q), "q_short": np.nanmax(q[sl]), "shortlist_size": len(sl),
                     "n_unique_legal": len(ls.unique_idx)})
    df = pd.DataFrame(recs)
    df["regret"] = df.q_best - df.q_short
    _save(df, "pruning_regret", cfg, {"n_hands": n_hands, "seed": seed, "per_profile": per_profile})
    return df


# ------------------------------------------------------------------ Experiment C
def experiment_c(cfg, factory, n_tables=3000, seed=3001):
    """Robustness: MC dealers built on different opponent assumptions vs every opponent config."""
    dealers = {"greedy": factory.policy("greedy"), "balanced": factory.policy("balanced")}
    dealers["mc_uniform_mix"] = warm(MonteCarloOptimizer(cfg, factory, budget=10000, name="mc_uniform_mix"))
    for p in ("random", "greedy", "front", "mc_opp"):
        dealers[f"mc_assume_{p}"] = warm(MonteCarloOptimizer(cfg, factory, model=homogeneous_model(p),
                                                             budget=10000, name=f"mc_assume_{p}"))
    res = run_tournament(cfg, dealers, OPPONENT_CONFIGS, factory, n_tables, seed)
    df = res.summary(reference="mc_uniform_mix")
    _save(df, "experiment_c_robustness", cfg, {"n_tables": n_tables, "seed": seed})
    return df, res


# ------------------------------------------------------------------ Experiment D
D_SCENARIOS = {
    "stationary_front": [("front",) * 3],
    "stationary_random": [("random",) * 3],
    "switch_greedy_to_front": [("greedy",) * 3, ("front",) * 3],
    "heldout_pairfront": [("pair_front",) * 3],
}


def _match(args):
    cfg, pool_size, scenario, rounds, seed, budget = args
    factory = PolicyFactory(cfg, pool_size=pool_size, verbose=False)
    phases = D_SCENARIOS[scenario]
    rng = np.random.default_rng(seed)
    fixed = MonteCarloOptimizer(cfg, factory, budget=budget, adaptive=False)
    prof_full = [OpponentProfiler(factory) for _ in range(3)]
    prof_feat = [OpponentProfiler(factory, mode="features") for _ in range(3)]
    searcher = fixed.searcher
    out = []
    for r in range(rounds):
        pols = phases[min(len(phases) - 1, r * len(phases) // rounds)]
        hands = deal(rng)
        opp = []
        for seat, (name, h) in enumerate(zip(pols, hands[1:])):
            ls = searcher.search(h)
            idx = factory.policy(name).choose(ls, np.random.default_rng([seed, r, seat]))
            opp.append((ls.strengths(idx), ls.layout(idx).cards()))
        o = np.array([s for s, _ in opp])
        oracle_model = [{p: 1.0} if p in TRAIN_POLICIES else {"balanced": 1.0} for p in pols]
        dealers = {
            "fixed_uniform": fixed,
            "adaptive_full_hand": MonteCarloOptimizer(cfg, factory, model=[p.posterior() for p in prof_full],
                                                      budget=budget, adaptive=False),
            "adaptive_features": MonteCarloOptimizer(cfg, factory, model=[p.posterior() for p in prof_feat],
                                                     budget=budget, adaptive=False),
        }
        if all(p in TRAIN_POLICIES for p in pols):
            dealers["oracle"] = MonteCarloOptimizer(cfg, factory, model=oracle_model, budget=budget, adaptive=False)
        rec = {"round": r, "scenario": scenario, "seed": seed}
        for name, d in dealers.items():
            d._pools = fixed._pools  # share loaded pools
            res = d.decide(hands[0], np.random.default_rng([seed, r, 99]))
            rec[name] = int((res.layout.strengths(searcher.ev) >= o).sum())
        for seat in range(3):
            prof_full[seat].observe(opp[seat][0], opp[seat][1])
            prof_feat[seat].observe(opp[seat][0])
        rec["posterior_seat1"] = json.dumps({k: round(v, 3) for k, v in prof_full[0].posterior().items()})
        out.append(rec)
    return out


def experiment_d(cfg, factory, rounds=150, matches=8, seed=4001, budget=6000, workers=None):
    jobs = [(cfg, factory.pool_size, sc, rounds, seed + 100 * i + j, budget)
            for j, sc in enumerate(D_SCENARIOS) for i in range(matches)]
    t0 = time.time()
    with get_context("fork").Pool(workers or min(len(jobs), 9)) as mp:
        recs = [r for rr in mp.map(_match, jobs) for r in rr]
    df = pd.DataFrame(recs)
    rows = []
    for sc, g in df.groupby("scenario"):
        for d in ("fixed_uniform", "adaptive_full_hand", "adaptive_features", "oracle"):
            if d not in g or g[d].isna().all():
                continue
            m, lo, hi = mean_ci(g[d].values)
            dm, dlo, dhi = paired_diff_ci(g[d].values, g["fixed_uniform"].values)
            late = g[g["round"] >= rounds // 2]
            rows.append({"scenario": sc, "dealer": d, "mean_rows": m, "ci_lo": lo, "ci_hi": hi,
                         "diff_vs_fixed": dm, "diff_lo": dlo, "diff_hi": dhi,
                         "mean_rows_second_half": late[d].mean(), "n_rounds": len(g)})
    summ = pd.DataFrame(rows)
    _save(df, "experiment_d_rounds", cfg, {"rounds": rounds, "matches": matches, "seed": seed})
    _save(summ, "experiment_d_adaptation", cfg, {"rounds": rounds, "matches": matches, "seed": seed,
                                                 "budget": budget, "seconds": time.time() - t0})
    return summ, df
