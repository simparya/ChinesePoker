"""Command-line entry point (central orchestrator).

    python main.py benchmark                      # engine + optimizer timing
    python main.py pools                          # build/cache opponent pools
    python main.py tournament --tables 2000 --seed 1
    python main.py exp-b | exp-c | exp-d | pruning
    python main.py gen-data --split train --hands 6000
    python main.py train-rules
    python main.py evaluate --tables 4000         # held-out validation of the rulesets
    python main.py report
    python main.py dealer-rules --tables 4000     # learn + test the no-numbers dealer flowchart, write DEALER_RULES.md
    python main.py rulebook                       # rewrite DEALER_RULES.md only
    python main.py build-handbook --tables 4000   # combination handbook: simulate, learn, test, write DEALER_HANDBOOK.md
    python main.py handbook                       # rewrite DEALER_HANDBOOK.md only
"""
from __future__ import annotations

import argparse
import time

import numpy as np
import pandas as pd

from game.rules_config import load_rules

pd.set_option("display.width", 220)
pd.set_option("display.max_columns", 30)
pd.set_option("display.max_rows", 300)


def _factory(cfg, args):
    from agents.opponent_simulator import PolicyFactory
    return PolicyFactory(cfg, pool_size=args.pool_size)


def cmd_benchmark(cfg, args):
    from agents.exhaustive_searcher import ExhaustiveSearcher
    from agents.monte_carlo_optimizer import MonteCarloOptimizer
    from game.deck import deal
    rng = np.random.default_rng(0)
    hands = [deal(rng)[0] for _ in range(300)]
    s = ExhaustiveSearcher(cfg)
    t = time.perf_counter()
    for h in hands:
        s.search(h).legal_idx
    print(f"exhaustive search + foul filter: {1000 * (time.perf_counter() - t) / len(hands):.2f} ms/hand")
    f = _factory(cfg, args)
    for b in (2000, 8000, 20000):
        opt = MonteCarloOptimizer(cfg, f, budget=b, adaptive=False)
        opt.decide(hands[0])
        t = time.perf_counter()
        for h in hands[:100]:
            opt.decide(h)
        print(f"MC optimizer budget {b:>6}: {1000 * (time.perf_counter() - t) / 100:.1f} ms/decision")


def cmd_pools(cfg, args):
    from agents.opponent_simulator import HELDOUT_POLICIES, TRAIN_POLICIES
    f = _factory(cfg, args)
    for p in TRAIN_POLICIES + HELDOUT_POLICIES:
        f.pool(p)
    print("pools ready:", f.pool_dir)


def cmd_tournament(cfg, args):
    from agents.monte_carlo_optimizer import MonteCarloOptimizer
    from evaluation.tournament import OPPONENT_CONFIGS, run_tournament
    f = _factory(cfg, args)
    dealers = {n: f.policy(n) for n in ("random", "greedy", "balanced")}
    dealers["mc_optimizer"] = MonteCarloOptimizer(cfg, f, budget=args.budget)
    for name in args.rules or []:
        from agents.rule_distiller import load_ruleset
        dealers[f"rules_{name}"] = load_ruleset(cfg, name)
    res = run_tournament(cfg, dealers, OPPONENT_CONFIGS, f, args.tables, args.seed)
    df = res.summary(reference="mc_optimizer")
    print(df[["dealer", "opponents", "mean_rows", "ci_lo", "ci_hi", "p_ge5", "illegal",
              "ms_per_decision"]].to_string(index=False))
    df.to_csv(f"outputs/results/tournament_seed{args.seed}.csv", index=False)


def cmd_exp(cfg, args):
    from evaluation import experiments as ex
    f = _factory(cfg, args)
    if args.cmd == "exp-b":
        df, _ = ex.experiment_b(cfg, f, n_tables=args.tables)
        print(df[["dealer", "opponents", "mean_rows", "ci_lo", "ci_hi", "diff_vs_ref", "diff_lo", "diff_hi",
                  "ms_per_decision"]].to_string(index=False))
    elif args.cmd == "pruning":
        df = ex.pruning_regret(cfg, f, n_hands=args.hands)
        print(df.describe().to_string())
    elif args.cmd == "exp-c":
        df, _ = ex.experiment_c(cfg, f, n_tables=args.tables)
        print(df.pivot(index="dealer", columns="opponents", values="mean_rows").round(3).to_string())
    elif args.cmd == "exp-d":
        summ, _ = ex.experiment_d(cfg, f, rounds=args.rounds, matches=args.matches)
        print(summ.to_string(index=False))


def cmd_gen_data(cfg, args):
    from training.dataset_generator import generate
    generate(cfg, _factory(cfg, args), split=args.split, n_hands=args.hands)


def cmd_train_rules(cfg, args):
    from training.train_rules import train_all
    train_all(cfg, _factory(cfg, args))


def cmd_evaluate(cfg, args):
    from evaluation.reports import final_validation
    final_validation(cfg, _factory(cfg, args), n_tables=args.tables, seed=args.seed)


def cmd_dealer_rules(cfg, args):
    from evaluation.reports import dealer_validation
    from evaluation.rulebook import write_rulebook
    from training.train_flowchart import train_flowchart
    train_flowchart(cfg)
    dealer_validation(cfg, _factory(cfg, args), n_tables=args.tables)
    print("wrote", write_rulebook(cfg))


def cmd_handbook(cfg, args):
    from evaluation.handbook import write_handbook
    print("wrote", write_handbook(cfg))


def cmd_build_handbook(cfg, args):
    """Simulate (about 25 min on 10 cores), learn, test on fresh deals, and write DEALER_HANDBOOK.md."""
    from evaluation.handbook import write_handbook
    from evaluation.reports import handbook_validation
    from training.train_playbook import add_recipe_values, learn_handbook, train_playbook
    f = _factory(cfg, args)
    train_playbook(cfg, f)
    add_recipe_values(cfg, f)
    learn_handbook(cfg, n_recipes=4, max_plans=2, min_hands=60)
    handbook_validation(cfg, f, n_tables=args.tables)
    print("wrote", write_handbook(cfg))


def cmd_rulebook(cfg, args):
    from evaluation.rulebook import write_rulebook
    print("wrote", write_rulebook(cfg))


def cmd_report(cfg, args):
    from evaluation.reports import write_report
    print("wrote", write_report(cfg))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["benchmark", "pools", "tournament", "exp-b", "exp-c", "exp-d", "pruning",
                                    "gen-data", "train-rules", "evaluate", "report", "rulebook", "dealer-rules", "handbook", "build-handbook"])
    ap.add_argument("--rules-config", default=None, help="path to rules.yaml")
    ap.add_argument("--pool-size", type=int, default=60_000)
    ap.add_argument("--tables", type=int, default=2000)
    ap.add_argument("--hands", type=int, default=400)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--budget", type=int, default=20000)
    ap.add_argument("--rounds", type=int, default=150)
    ap.add_argument("--matches", type=int, default=8)
    ap.add_argument("--split", default="train", choices=["train", "val", "test"])
    ap.add_argument("--rules", nargs="*", help="ruleset names to include in a tournament")
    args = ap.parse_args()
    cfg = load_rules(args.rules_config)
    print(f"rules hash {cfg.short_hash()}: {cfg.to_dict()}")
    {"benchmark": cmd_benchmark, "pools": cmd_pools, "tournament": cmd_tournament, "gen-data": cmd_gen_data,
     "train-rules": cmd_train_rules, "evaluate": cmd_evaluate, "report": cmd_report,
     "rulebook": cmd_rulebook, "dealer-rules": cmd_dealer_rules, "handbook": cmd_handbook,
     "build-handbook": cmd_build_handbook}.get(args.cmd, cmd_exp)(cfg, args)


if __name__ == "__main__":
    main()
