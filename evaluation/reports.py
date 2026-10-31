"""Milestone 6 - held-out validation of the distilled rulesets and the final report.

final_validation() runs
  1. a legality sweep of every ruleset over random and duplicate-heavy hands,
  2. a paired tournament on fresh test tables (seed disjoint from training/validation)
     against every opponent configuration, including held-out policies never used
     for rule learning,
  3. an optimizer-uncertainty sample,
and stores CSVs. write_report() turns all stored CSVs into outputs/results/REPORT.md.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import numpy as np
import pandas as pd

from agents.exhaustive_searcher import ExhaustiveSearcher
from agents.monte_carlo_optimizer import MonteCarloOptimizer
from agents.rule_distiller import CATEGORY_NAMES, load_ruleset
from game.deck import deal
from game.rules_config import RulesConfig
from .experiments import RESULTS, _save, warm
from .metrics import paired_diff_ci
from .tournament import HELDOUT_CONFIGS, OPPONENT_CONFIGS, arrange_many, run_tournament

RULESETS = ("simple", "balanced", "advanced", "ifthen", "hand_engineered")
TEST_SEED = 7001
LEGALITY_SEED = 6001


def _dup_heavy(n, seed):
    rng = np.random.default_rng(seed)
    out = []
    for _ in range(n):
        idents = rng.choice(52, 7, replace=False)
        cards = np.concatenate([idents, idents + 52])
        out.append(np.sort(rng.choice(cards, 13, replace=False)))
    return np.array(out)


def legality_sweep(cfg, n_random=100_000, n_dup=20_000):
    rng = np.random.default_rng(LEGALITY_SEED)
    hands = np.concatenate([np.stack([deal(rng, num_players=1)[0] for _ in range(n_random)]),
                            _dup_heavy(n_dup, LEGALITY_SEED + 1)])
    recs = []
    for name in RULESETS:
        rs = load_ruleset(cfg, name)
        t0 = time.time()
        _, times, illegal = arrange_many(cfg, rs, hands, LEGALITY_SEED, 0)
        recs.append({"ruleset": name, "n_rules": rs.n_rules, "hands": len(hands), "illegal": int(illegal),
                     "ms_per_decision": 1000 * float(np.mean(times)), "seconds": time.time() - t0})
        print(f"  legality {name}: {illegal} illegal / {len(hands)}")
        if illegal:
            raise RuntimeError(f"ruleset {name} produced illegal layouts - fix before claiming completion")
    df = pd.DataFrame(recs)
    _save(df, "legality_sweep", cfg, {"n_random": n_random, "n_dup_heavy": n_dup, "seed": LEGALITY_SEED})
    return df


def optimizer_uncertainty(cfg, factory, n=500, budget=8000):
    opt = warm(MonteCarloOptimizer(cfg, factory, budget=budget))
    rng = np.random.default_rng(TEST_SEED + 5)
    recs = []
    for i in range(n):
        r = opt.decide(deal(rng, num_players=1)[0], np.random.default_rng(i))
        gap = r.expected_rows - r.runner_ups[0][1] if r.runner_ups else np.nan
        recs.append({"expected_rows": r.expected_rows, "se": r.std_error, "gap_to_runner_up": gap,
                     "se_gap": r.runner_ups[0][2] if r.runner_ups else np.nan, "n_scenarios": r.n_scenarios,
                     "ess": r.ess, "ms": 1000 * r.seconds})
    df = pd.DataFrame(recs)
    _save(df, "optimizer_uncertainty", cfg, {"n": n, "budget": budget})
    return df


def final_validation(cfg, factory, n_tables=4000, seed=TEST_SEED, budget=8000):
    print("legality sweep ...")
    legality_sweep(cfg)
    print("optimizer uncertainty sample ...")
    optimizer_uncertainty(cfg, factory)
    dealers = {n: factory.policy(n) for n in ("random", "greedy", "balanced")}
    dealers["mc_optimizer"] = warm(MonteCarloOptimizer(cfg, factory, budget=budget))
    for name in RULESETS:
        dealers[f"rules_{name}"] = load_ruleset(cfg, name)
    print(f"held-out tournament: {n_tables} tables, seed {seed}")
    from .tournament import deal_tables
    tables = deal_tables(n_tables, seed, cfg)
    res = run_tournament(cfg, dealers, OPPONENT_CONFIGS, factory, n_tables, seed, tables=tables)
    df = res.summary(reference="mc_optimizer")
    _save(df, "final_tournament", cfg, {"n_tables": n_tables, "seed": seed, "mc_budget": budget,
                                        "heldout_configs": list(HELDOUT_CONFIGS)})
    # per-table data for category breakdowns
    s = ExhaustiveSearcher(cfg)
    from game.hand_ranking import strength_category
    best5 = np.array([int(strength_category(s.search(h).s5.max(), cfg)) for h in tables[:, 0]])
    rows = []
    for d in dealers:
        for o in OPPONENT_CONFIGS:
            rows.append(pd.DataFrame({"dealer": d, "opponents": o, "table": np.arange(n_tables),
                                      "rows_won": res.rows_won[(d, o)], "best5": best5,
                                      "dup_heavy": res.dup_heavy}))
    per_table = pd.concat(rows)
    per_table.to_csv(RESULTS / "final_tournament_tables.csv.gz", index=False)
    print(df[["dealer", "opponents", "mean_rows", "ci_lo", "ci_hi", "diff_vs_ref", "diff_lo", "diff_hi"]]
          .to_string(index=False))
    write_report(cfg)


# ----------------------------------------------------------------------------- report
def _md_table(df: pd.DataFrame, floatfmt=3) -> str:
    cols = list(df.columns)
    out = ["| " + " | ".join(map(str, cols)) + " |", "|" + "---|" * len(cols)]
    for _, r in df.iterrows():
        cells = []
        for c in cols:
            v = r[c]
            cells.append(f"{v:.{floatfmt}f}" if isinstance(v, (float, np.floating)) else str(v))
        out.append("| " + " | ".join(cells) + " |")
    return "\n".join(out)


def _plots(ft: pd.DataFrame, sweep: pd.DataFrame | None) -> list[str]:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    paths = []
    order = ["random", "greedy", "balanced", "rules_hand_engineered", "rules_ifthen", "rules_simple",
             "rules_balanced", "rules_advanced", "mc_optimizer"]
    configs = ["mixed_strong", "mc_opp", "heldout_mix", "mixed_weak"]
    fig, ax = plt.subplots(figsize=(11, 4.5))
    w = 0.8 / len(configs)
    for i, oc in enumerate(configs):
        sub = ft[ft.opponents == oc].set_index("dealer").reindex(order)
        x = np.arange(len(order)) + i * w
        ax.bar(x, sub.mean_rows, w, label=oc, yerr=[sub.mean_rows - sub.ci_lo, sub.ci_hi - sub.mean_rows],
               capsize=2)
    ax.set_xticks(np.arange(len(order)) + 0.4 - w / 2, [o.replace("rules_", "R:") for o in order], rotation=20)
    ax.set_ylabel("dealer rows won / 9 (95% CI)")
    ax.legend(fontsize=8)
    ax.set_title("Held-out tournament")
    fig.tight_layout()
    p = RESULTS / "fig_dealers.png"
    fig.savefig(p, dpi=120)
    plt.close(fig)
    paths.append(p.name)
    if sweep is not None:
        fig, ax = plt.subplots(figsize=(7, 4))
        for learner, g in sweep[sweep.learner.isin(["decision_list", "tree"]) |
                                sweep.learner.str.startswith("scored")].groupby("learner"):
            g = g.sort_values("n_rules")
            ax.plot(g.n_rules, g.val_regret, marker="o", label=learner)
        ax.set_xlabel("instruction lines (rules)")
        ax.set_ylabel("validation regret vs optimizer (rows)")
        ax.set_yscale("log")
        ax.legend(fontsize=8)
        ax.set_title("Complexity vs regret")
        fig.tight_layout()
        p = RESULTS / "fig_complexity.png"
        fig.savefig(p, dpi=120)
        plt.close(fig)
        paths.append(p.name)
    return paths


def _read(name):
    p = RESULTS / name
    return pd.read_csv(p) if p.exists() else None


def write_report(cfg: RulesConfig) -> Path:
    ft = _read("final_tournament.csv")
    sweep = _read("rule_complexity_sweep.csv")
    L = ["# Chinese Poker dealer rules - performance report", "",
         f"Rules configuration (hash `{cfg.short_hash()}`): `{json.dumps(cfg.to_dict())}`", "",
         "Every number below was produced by the scripts in this repository (`python main.py ...`) and is "
         "read from `outputs/results/*.csv`. 95% confidence intervals use the dealt **table** (9 row "
         "comparisons) as the sampling unit; differences between dealers are **paired** (same tables, same "
         "opponent arrangements).", "",
         "**Research question:** can a compact, human-readable ruleset get close to the exhaustive-search + Monte "
         "Carlo dealer across diverse opponent strategies?", ""]

    if ft is not None:
        main_cfgs = list(OPPONENT_CONFIGS)
        L += ["## 1. Held-out tournament (primary metric: mean dealer rows won out of 9)", "",
              f"Test tables use seed {TEST_SEED} (training/validation hands used seeds 5001/5002). Configurations "
              f"prefixed `heldout_` use opponent policies that were **never** used to build the optimizer's "
              f"training model or the rules.", ""]
        piv = ft.pivot(index="dealer", columns="opponents", values="mean_rows")[main_cfgs]
        piv["avg_all"] = piv.mean(axis=1)
        piv["avg_heldout"] = piv[list(HELDOUT_CONFIGS)].mean(axis=1)
        piv = piv.sort_values("avg_all")
        L += [_md_table(piv.reset_index().round(3)), ""]
        L += ["### Regret vs the Monte Carlo optimizer (paired, rows per table, 95% CI)", ""]
        reg = ft[ft.dealer.str.startswith("rules_")].copy()
        reg["regret"] = -reg.diff_vs_ref
        reg["ci"] = reg.apply(lambda r: f"[{-r.diff_hi:.3f}, {-r.diff_lo:.3f}]", axis=1)
        piv2 = reg.pivot(index="dealer", columns="opponents", values="regret")[main_cfgs]
        piv2["avg_all"] = piv2.mean(axis=1)
        L += [_md_table(piv2.reset_index().round(3)), ""]
        key = reg[reg.opponents.isin(["mixed_strong", "heldout_mix"])][["dealer", "opponents", "regret", "ci"]]
        L += ["Selected paired CIs:", "", _md_table(key.round(3)), ""]
        L += ["### Secondary diagnostics", ""]
        diag = ft[ft.opponents.isin(["mixed_strong", "heldout_mix"])][
            ["dealer", "opponents", "mean_rows", "ci_lo", "ci_hi", "p_ge5", "front_rate", "middle_rate",
             "back_rate", "mean_rows_dup_heavy", "illegal", "ms_per_decision"]]
        L += ["Per-row rates are the dealer's win-or-tie rate per row comparison; `p_ge5` = P(dealer wins >= 5 of 9) "
              "(secondary diagnostic only); `mean_rows_dup_heavy` = tables where the dealer holds >= 2 identical "
              "card pairs.", "", _md_table(diag.round(3)), ""]
        tab = RESULTS / "final_tournament_tables.csv.gz"
        if tab.exists():
            pt = pd.read_csv(tab)
            mc = pt[pt.dealer == "mc_optimizer"].set_index(["opponents", "table"]).rows_won
            rows = []
            for d in ("rules_simple", "rules_balanced", "rules_advanced"):
                sub = pt[pt.dealer == d].set_index(["opponents", "table"])
                sub = sub.assign(regret=mc.loc[sub.index] - sub.rows_won)
                g = sub.groupby("best5").regret.agg(["mean", "count"]).reset_index()
                g["hand"] = g.best5.map(lambda c: CATEGORY_NAMES[int(c)])
                g["dealer"] = d
                rows.append(g)
            g = pd.concat(rows)
            piv3 = g.pivot(index="hand", columns="dealer", values="mean")
            piv3["tables"] = g.groupby("hand")["count"].first() // pt.opponents.nunique()
            L += ["### Regret by dealer hand category (best 5-card hand), pooled over all opponent configs", "",
                  _md_table(piv3.sort_values("rules_simple", ascending=False).reset_index().round(3)), ""]
        figs = _plots(ft, sweep)
        L += [f"![dealers]({figs[0]})", ""]

    if sweep is not None:
        L += ["## 2. Rule distillation - complexity vs performance (Experiment E)", "",
              "Validation regret = optimizer Q minus Q of the ruleset's layout, averaged over 4,000 validation hands "
              "(in-sample Monte Carlo Q estimates under the training opponent mixture). `oracle_template_choice` "
              "is the best achievable regret if the best recipe were picked per hand.", ""]
        cols = ["learner", "n_rules", "train_regret", "val_regret", "n_recipes", "n_conditions"]
        L += [_md_table(sweep[cols].round(4)), ""]
        if (RESULTS / "fig_complexity.png").exists():
            L += ["![complexity](fig_complexity.png)", ""]
        sel = RESULTS / "rule_selection.json"
        if sel.exists():
            L += ["Selected rulesets (by validation regret within each complexity tier):", "", "```json",
                  sel.read_text(), "```", ""]

    leg = _read("legality_sweep.csv")
    if leg is not None:
        L += ["## 3. Legality sweep", "", "Each ruleset arranged 100,000 random hands plus 20,000 duplicate-heavy "
              "hands (seed 6001).", "", _md_table(leg.round(3)), ""]

    unc = _read("optimizer_uncertainty.csv")
    if unc is not None:
        L += ["## 4. Monte Carlo optimizer: runtime and estimation uncertainty", "",
              f"500 test hands, budget 8,000 pool scenarios per policy (adaptive start 2,000): mean decision time "
              f"{unc.ms.mean():.1f} ms; mean SE of the estimated expected rows {unc.se.mean():.4f}; median gap "
              f"between best and runner-up {unc.gap_to_runner_up.median():.4f} rows (mean paired SE of that gap "
              f"{unc.se_gap.mean():.4f}); mean effective sample size after card-removal weighting "
              f"{unc.ess.mean():.0f}.", ""]

    for title, name, note in [
        ("## 5. Experiment B - optimisation quality vs simulation budget", "experiment_b_budget.csv",
         "`diff_vs_ref` is relative to the 20,000-scenario optimizer (paired)."),
        ("## 6. Experiment C - robustness of opponent assumptions", "experiment_c_robustness.csv",
         "MC dealers that assume a single opponent type vs the uniform-mixture dealer."),
    ]:
        df = _read(name)
        if df is None:
            continue
        L += [title, "", note, ""]
        if name.startswith("experiment_c"):
            piv = df.pivot(index="dealer", columns="opponents", values="mean_rows")
            piv["avg"] = piv.mean(axis=1)
            L += [_md_table(piv.reset_index().round(3)), ""]
        else:
            L += [_md_table(df[["dealer", "opponents", "mean_rows", "ci_lo", "ci_hi", "diff_vs_ref", "diff_lo",
                                "diff_hi", "ms_per_decision"]].round(3)), ""]
    pr = _read("pruning_regret.csv")
    if pr is not None:
        L += ["### Agent 2 shortlist pruning regret", "",
              f"{len(pr)} hands: mean shortlist size {pr.shortlist_size.mean():.1f} of "
              f"{pr.n_unique_legal.mean():.0f} distinct legal layouts; mean regret {pr.regret.mean():.6f} rows, "
              f"max {pr.regret.max():.4f}; shortlist contained the optimum in {(pr.regret < 1e-12).mean():.1%} of "
              f"hands.", ""]
    d = _read("experiment_d_adaptation.csv")
    if d is not None:
        L += ["## 7. Experiment D - opponent adaptation", "",
              "8 matches x 150 rounds per scenario; the adaptive dealers update a per-seat policy mixture after "
              "each showdown; `oracle` knows the true policy.", "", _md_table(d.round(3)), ""]

    L += ["## 8. Assumptions and limitations", "",
          "- Unconfirmed conventions are configurable in `config/rules.yaml`; the results above use the values "
          "shown at the top (five-of-a-kind above straight flush, wheel straight allowed, a 5-card single-suit row "
          "containing two identical cards counts as a flush, equal-strength rows are legal, fouled hands lose all "
          "rows). Changing them changes the rules hash; datasets, pools and rulesets are keyed by it and must be "
          "regenerated (`python main.py pools gen-data train-rules evaluate`).",
          "- The optimizer is optimal only with respect to its opponent model (uniform mixture of the six "
          "training policies) and its Monte Carlo estimates; it is not a proof of optimality. The distilled "
          "rules are therefore measured against this optimizer, not against a true optimum.",
          "- Validation regret in Section 2 uses in-sample Q estimates (the optimizer's max over noisy estimates "
          "is biased upward slightly); the held-out tournament in Section 1 has no such bias.",
          "- The optimizer's scenarios come from cached pools of policy-arranged random hands, reweighted exactly "
          "for card removal; pool mode was checked against literal re-dealing (tests/test_agents.py).",
          "- Opponent policies are synthetic; real competitors may behave differently. Held-out configurations "
          "and Experiment D probe this but cannot cover every human style.",
          "- Human games played in the Streamlit app are logged to `outputs/results/human_games.jsonl` and are "
          "qualitative only; they are not included in any statistic above.", ""]
    path = RESULTS / "REPORT.md"
    path.write_text("\n".join(L))
    return path


# Fresh tables for the final check of the dealer flowchart. Seed 8001 was used once to compare an
# earlier 3-method draft; the final flowchart was then chosen on validation data and is reported on 8002.
DEALER_SEED = 8002


def dealer_validation(cfg, factory, n_tables=4000, seed=DEALER_SEED, budget=8000):
    """Held-out check of the no-numbers flowchart against the optimizer and the other rule styles."""
    from .tournament import deal_tables
    rs = load_ruleset(cfg, "dealer")
    rng = np.random.default_rng(LEGALITY_SEED)
    hands = np.concatenate([np.stack([deal(rng, num_players=1)[0] for _ in range(100_000)]),
                            _dup_heavy(20_000, LEGALITY_SEED + 1)])
    _, times, illegal = arrange_many(cfg, rs, hands, LEGALITY_SEED, 0)
    if illegal:
        raise RuntimeError(f"dealer flowchart produced {illegal} illegal layouts")
    leg = pd.DataFrame([{"ruleset": "dealer", "hands": len(hands), "illegal": illegal,
                         "ms_per_decision": 1000 * float(np.mean(times))}])
    _save(leg, "dealer_legality", cfg, {"seed": LEGALITY_SEED})
    print(f"  legality: {illegal} illegal / {len(hands)}")
    dealers = {n: factory.policy(n) for n in ("random", "greedy", "balanced")}
    dealers["mc_optimizer"] = warm(MonteCarloOptimizer(cfg, factory, budget=budget))
    for name in ("dealer", "ifthen", "simple", "advanced"):
        dealers[f"rules_{name}"] = load_ruleset(cfg, name)
    tables = deal_tables(n_tables, seed, cfg)
    res = run_tournament(cfg, dealers, OPPONENT_CONFIGS, factory, n_tables, seed, tables=tables)
    df = res.summary(reference="mc_optimizer")
    _save(df, "dealer_tournament", cfg, {"n_tables": n_tables, "seed": seed, "mc_budget": budget,
                                         "heldout_configs": list(HELDOUT_CONFIGS)})
    # how often each part of the flowchart is used, and how it does there
    s = ExhaustiveSearcher(cfg)
    leaves = []
    for h in tables[:, 0]:
        ls = s.search(h)
        from agents.rule_distiller import flow_features, hand_facts, template_layout
        idx = [template_layout(ls, t) for t in rs.methods]
        f = dict(zip(rs.feature_names, flow_features(ls.strengths(np.array(idx)), hand_facts(ls.hand))))
        leaves.append(rs.leaf_for(f))
    leaves = np.array(leaves)
    recs = []
    for leaf in np.unique(leaves):
        m = leaves == leaf
        dr = np.mean([res.rows_won[("rules_dealer", o)][m].mean() for o in OPPONENT_CONFIGS])
        mr = np.mean([res.rows_won[("mc_optimizer", o)][m].mean() for o in OPPONENT_CONFIGS])
        recs.append({"leaf": int(leaf), "share": float(m.mean()), "dealer_rows": dr, "optimizer_rows": mr,
                     "gap": mr - dr})
    _save(pd.DataFrame(recs), "dealer_leaf_breakdown", cfg, {"seed": seed})
    print(df[["dealer", "opponents", "mean_rows", "ci_lo", "ci_hi", "diff_vs_ref", "diff_lo", "diff_hi"]]
          .to_string(index=False))
    return df


HANDBOOK_SEED = 8003   # fresh tables for the combination handbook (never used before)


def handbook_validation(cfg, factory, n_tables=4000, seed=HANDBOOK_SEED, budget=8000):
    """Held-out check of the combination handbook (outputs/rules/playbook_rules.json)."""
    from agents.playbook import load_playbook
    from .tournament import deal_tables
    pb = load_playbook(cfg)
    rng = np.random.default_rng(LEGALITY_SEED)
    hands = np.concatenate([np.stack([deal(rng, num_players=1)[0] for _ in range(100_000)]),
                            _dup_heavy(20_000, LEGALITY_SEED + 1)])
    _, times, illegal = arrange_many(cfg, pb, hands, LEGALITY_SEED, 0)
    if illegal:
        raise RuntimeError(f"handbook produced {illegal} illegal layouts")
    _save(pd.DataFrame([{"ruleset": "handbook", "hands": len(hands), "illegal": illegal,
                         "ms_per_decision": 1000 * float(np.mean(times))}]), "handbook_legality", cfg,
          {"seed": LEGALITY_SEED})
    print(f"  legality: {illegal} illegal / {len(hands)}")
    dealers = {n: factory.policy(n) for n in ("random", "greedy", "balanced")}
    dealers["mc_optimizer"] = warm(MonteCarloOptimizer(cfg, factory, budget=budget))
    dealers["rules_handbook"] = pb
    for name in ("dealer", "simple"):
        dealers[f"rules_{name}"] = load_ruleset(cfg, name)
    tables = deal_tables(n_tables, seed, cfg)
    res = run_tournament(cfg, dealers, OPPONENT_CONFIGS, factory, n_tables, seed, tables=tables)
    df = res.summary(reference="mc_optimizer")
    _save(df, "handbook_tournament", cfg, {"n_tables": n_tables, "seed": seed, "mc_budget": budget,
                                           "heldout_configs": list(HELDOUT_CONFIGS)})
    lines, plans = [], []
    for h in tables[:, 0]:
        _, key, j = pb.choose_explained(pb.searcher.search(h))
        lines.append(key)
        plans.append(j)
    lines, plans = np.array(lines), np.array(plans)
    recs = []
    for k in np.unique(lines):
        m = lines == k
        hb = np.mean([res.rows_won[("rules_handbook", o)][m].mean() for o in OPPONENT_CONFIGS])
        mc = np.mean([res.rows_won[("mc_optimizer", o)][m].mean() for o in OPPONENT_CONFIGS])
        recs.append({"situation": k, "share": float(m.mean()), "handbook_rows": hb, "optimizer_rows": mc,
                     "gap": mc - hb, "plan_A": float((plans[m] == 0).mean()), "plan_B": float((plans[m] == 1).mean()),
                     "otherwise": float((plans[m] == -1).mean())})
    _save(pd.DataFrame(recs).sort_values("share", ascending=False), "handbook_lines_test", cfg, {"seed": seed})
    return df
