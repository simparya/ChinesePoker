"""Learn compact rulesets from optimizer-labelled data and pick Simple / Balanced / Advanced.

All learners minimise *mean regret* (optimizer Q minus Q of the chosen template's
layout), not label accuracy:

* greedy decision list: repeatedly add the (1-2 condition, template) rule with the
  largest regret reduction on the hands not yet covered;
* cost-sensitive shallow decision tree (sklearn) whose leaves are relabelled with
  the regret-minimising template;
* hand-engineered threshold rules (written by hand, evaluated identically);
* scored recipes: a forward-selected set of recipes whose candidates are compared
  with a point table fitted to the training opponents' row-strength distribution.

Complexity = number of instruction lines (IF-THEN rules incl. the default, or
recipes + point-table lines).

Selection uses the validation split; the reported performance comes from
held-out tournaments (evaluation/reports.py).
"""
from __future__ import annotations

import json
import time

import numpy as np
import pandas as pd
from sklearn.tree import DecisionTreeClassifier

from agents.opponent_simulator import TRAIN_POLICIES
from agents.rule_distiller import (FEATURES, TEMPLATES, Condition, PointLine, Rule, RuleSet, ScoredRuleSet,
                                   primary_rank, table_points, template_layout)
from game.hand_ranking import strength_category
from evaluation.experiments import RESULTS
from training.dataset_generator import load

COLS = list(FEATURES)
NAMES = list(TEMPLATES)
# Complexity targets from the brief are "roughly" 5-8 / 10-15 / 15-25; simple allows 9 lines.
TIERS = {"simple": (5, 9), "balanced": (10, 15), "advanced": (16, 25)}


# ----------------------------------------------------------------------------- helpers
def apply_rules(rs: RuleSet, X: np.ndarray) -> np.ndarray:
    """Template index chosen for every row of X (vectorised decision-list evaluation)."""
    out = np.full(len(X), NAMES.index(rs.default))
    free = np.ones(len(X), bool)
    for r in rs.rules:
        m = free.copy()
        for c in r.conditions:
            m &= c.mask(X, COLS)
        out[m] = NAMES.index(r.template)
        free &= ~m
    return out


def regret_of(rs: RuleSet, X, R) -> float:
    return float(R[np.arange(len(X)), apply_rules(rs, X)].mean())


def candidate_conditions(X: np.ndarray) -> list[tuple[Condition, np.ndarray]]:
    out, seen = [], set()
    for j, col in enumerate(COLS):
        vals = np.unique(X[:, j])
        for v in vals:
            for op in (">=", "<=") + (("==",) if len(vals) <= 6 else ()):
                c = Condition(col, op, int(v))
                m = c.mask(X, COLS)
                if m.all() or not m.any():
                    continue
                key = m.tobytes()
                if key not in seen:
                    seen.add(key)
                    out.append((c, m))
    return out


# ----------------------------------------------------------------------------- learners
def learn_decision_list(cfg, X, R, max_rules: int, min_support: float = 0.004, beam: int = 12) -> RuleSet:
    n, T = R.shape
    conds = candidate_conditions(X)
    M = np.stack([m for _, m in conds]).astype(np.float32)
    uncovered = np.ones(n, bool)
    rules: list[Rule] = []
    min_n = max(10, int(min_support * n))
    while len(rules) < max_rules - 1:
        default = int(np.argmin(R[uncovered].sum(0)))
        D = (R[:, [default]] - R).astype(np.float32)
        D[~uncovered] = 0
        Mu = M * uncovered
        support = Mu.sum(1)
        G = Mu @ D
        G[support < min_n] = -np.inf
        best_single = np.argsort(-G.max(1))[:beam]
        cand = [((ci,), G[ci].max(), int(G[ci].argmax())) for ci in best_single]
        for ci in best_single:      # extend the beam with one more condition
            sub = Mu * M[ci]
            Gs = sub @ D
            Gs[sub.sum(1) < min_n] = -np.inf
            cj = int(np.argmax(Gs.max(1)))
            cand.append(((ci, cj), Gs[cj].max(), int(Gs[cj].argmax())))
        # a 2-condition rule must beat the best 1-condition rule by a margin (simplicity)
        top = max(cand, key=lambda c: c[1] - (0.002 * n if len(c[0]) == 2 else 0))
        if top[1] <= 0.0005 * n:
            break
        idxs, _, t = top
        mask = np.logical_and.reduce([conds[i][1] for i in idxs]) & uncovered
        rules.append(Rule(tuple(conds[i][0] for i in dict.fromkeys(idxs)), NAMES[t]))
        uncovered &= ~mask
    default = NAMES[int(np.argmin(R[uncovered].sum(0)))] if uncovered.any() else NAMES[0]
    return RuleSet("decision_list", rules, default, cfg)


def learn_tree(cfg, X, R, leaves: int, min_support: float = 0.004) -> RuleSet:
    y = R.argmin(1)
    w = R.mean(1) - R.min(1) + 1e-4
    clf = DecisionTreeClassifier(max_leaf_nodes=leaves, min_samples_leaf=max(10, int(min_support * len(X))),
                                 random_state=0).fit(X, y, sample_weight=w)
    tr = clf.tree_
    paths = []

    def walk(node, conds):
        if tr.children_left[node] == -1:
            paths.append((node, conds))
            return
        f, thr = COLS[tr.feature[node]], tr.threshold[node]
        walk(tr.children_left[node], conds + [Condition(f, "<=", int(np.floor(thr)))])
        walk(tr.children_right[node], conds + [Condition(f, ">=", int(np.floor(thr)) + 1)])

    walk(0, [])
    leaf_of = clf.apply(X)
    rules = []
    for node, conds in paths:
        m = leaf_of == node
        t = NAMES[int(np.argmin(R[m].sum(0)))] if m.any() else NAMES[0]
        rules.append((m.sum(), _simplify(conds), t))
    rules.sort(key=lambda r: r[0])        # largest leaf becomes the default ("otherwise")
    *body, last = rules
    return RuleSet("tree", [Rule(c, t) for _, c, t in body], last[2], cfg)


def _simplify(conds: list[Condition]) -> tuple[Condition, ...]:
    lo, hi = {}, {}
    for c in conds:
        if c.op == ">=":
            lo[c.feature] = max(lo.get(c.feature, -99), c.value)
        else:
            hi[c.feature] = min(hi.get(c.feature, 99), c.value)
    out = []
    for f in COLS:
        if f in lo and f in hi and lo[f] == hi[f]:
            out.append(Condition(f, "==", lo[f]))
        else:
            if f in lo:
                out.append(Condition(f, ">=", lo[f]))
            if f in hi:
                out.append(Condition(f, "<=", hi[f]))
    return tuple(out)


# point-table groupings: per row, tuples of internal category ids sharing one line
GROUPINGS = {
    "mini": {0: [(0,), (1, 3)], 1: [(0, 1, 2), (3, 4, 5, 6, 7, 8, 9)], 2: [(0, 1, 2, 3, 4, 5), (6, 7, 8, 9)]},
    "compact": {0: [(0,), (1,), (3,)], 1: [(0, 1), (2,), (3, 4), (5, 6, 7, 8, 9)],
                2: [(0, 1, 2), (3, 4), (5,), (6,), (7, 8, 9)]},
    "full": {0: [(0,), (1,), (3,)], 1: [(0,), (1,), (2,), (3,), (4,), (5,), (6,), (7, 8, 9)],
             2: [(0, 1), (2,), (3,), (4,), (5,), (6,), (7,), (8, 9)]},
}


def fit_point_table(cfg, S: np.ndarray, ref, grouping: dict) -> list[PointLine]:
    """Least-squares fit of 100 x P(win-or-tie vs training opponents) = a + b*rank per group."""
    lines = []
    for r, groups in grouping.items():
        s = S[..., r].ravel()
        y = 100 * ref.win_prob(r, s)
        cat = strength_category(s, cfg)
        x = primary_rank(s)
        for g in groups:
            m = np.isin(cat, g)
            if m.sum() == 0:
                continue
            if np.unique(x[m]).size > 1:
                b, a = np.polyfit(x[m], y[m], 1)
            else:
                a, b = y[m].mean(), 0.0
            if abs(b) < 0.5:
                a, b = y[m].mean(), 0.0
            lines.append(PointLine(r, tuple(g), int(round(a)), int(round(b))))
    return lines


def learn_scored(cfg, S, R, lines, max_recipes: int) -> list[ScoredRuleSet]:
    """Forward selection of recipes on training regret; returns one ruleset per recipe count."""
    P = table_points(lines, S, cfg)                # (n, T)
    rows = np.arange(len(R))
    sel, out = [], []
    for _ in range(max_recipes):
        best_j, best_r = None, np.inf
        for j in range(len(NAMES)):
            if j in sel:
                continue
            cand = sel + [j]
            ch = np.array(cand)[np.argmax(P[:, cand], 1)]
            r = R[rows, ch].mean()
            if r < best_r - 1e-12:
                best_j, best_r = j, r
        sel.append(best_j)
        out.append(ScoredRuleSet("scored", [NAMES[j] for j in sel], lines, cfg))
    return out


def scored_regret(rs: ScoredRuleSet, S, R) -> float:
    idx = [NAMES.index(t) for t in rs.recipes]
    P = table_points(rs.lines, S[:, idx], rs.cfg)
    ch = np.array(idx)[np.argmax(P, 1)]
    return float(R[np.arange(len(R)), ch].mean())


def hand_engineered(cfg) -> RuleSet:
    """Written by hand from poker intuition (not fitted); thresholds are round numbers.

    Category ids: 0 high card, 1 pair, 2 two pair, 3 trips, 4 straight, 5 flush, 6 full house, ..."""
    C = Condition
    rules = [
        Rule((C("best5", ">=", 6),), "BcMcFc|FMB"),      # full house+: keep it in back, then build middle
        Rule((C("best5", ">=", 4),), "BcFcMc|FMB"),      # straight / flush back, then pair to front
        Rule((C("pairs", ">=", 3),), "BcFcMc|FMB"),      # three pairs: two pair back, pair front
        Rule((C("pairs", "<=", 1), C("trips", "==", 0)), "BcMcFc|FMB"),  # weak hands: save high cards for front
    ]
    return RuleSet("hand_engineered", rules, "BcFcMc|FMB", cfg)


# ----------------------------------------------------------------------------- orchestration
def _examples(rs: RuleSet, X, hands, k: int = 1) -> list:
    out = []
    for i in range(len(rs.rules) + 1):
        idx = np.flatnonzero(_rule_hit(rs, X) == i)[:k]
        out += [(i + 1, hands[j]) for j in idx]
    return out


def _scored_examples(rs: ScoredRuleSet, hands, k: int = 3) -> list:
    """First validation hands on which the recipes disagree (where the point table matters)."""
    out = []
    for h in hands:
        ls = rs.searcher.search(h)
        if len({tuple(ls.strengths(template_layout(ls, t))) for t in rs.recipes}) >= 2:
            out.append(h)
        if len(out) >= k:
            break
    return out


def _rule_hit(rs, X):
    out = np.full(len(X), len(rs.rules))
    free = np.ones(len(X), bool)
    for i, r in enumerate(rs.rules):
        m = free.copy()
        for c in r.conditions:
            m &= c.mask(X, COLS)
        out[m] = i
        free &= ~m
    return out


def train_all(cfg, factory=None, sizes=(1, 2, 3, 4, 5, 6, 7, 8, 10, 12, 15, 18, 20, 25)):
    tr, va = load(cfg, "train"), load(cfg, "val")
    Rtr = tr["best"][:, None] - tr["Q"]
    Rva = va["best"][:, None] - va["Q"]
    recs, models = [], {}
    single = NAMES[int(np.argmin(Rtr.mean(0)))]
    recs.append({"learner": "single_template", "n_rules": 1, "train_regret": Rtr[:, NAMES.index(single)].mean(),
                 "val_regret": Rva[:, NAMES.index(single)].mean(), "template": single})
    greedy_idx = NAMES.index("|BMF")
    recs.append({"learner": "greedy_back_first", "n_rules": 1, "train_regret": Rtr[:, greedy_idx].mean(),
                 "val_regret": Rva[:, greedy_idx].mean()})
    recs.append({"learner": "oracle_template_choice", "n_rules": np.nan, "train_regret": Rtr.min(1).mean(),
                 "val_regret": Rva.min(1).mean()})
    he = hand_engineered(cfg)
    models[("hand_engineered", he.n_rules)] = he
    recs.append({"learner": "hand_engineered", "n_rules": he.n_rules, "train_regret": regret_of(he, tr["X"], Rtr),
                 "val_regret": regret_of(he, va["X"], Rva)})
    for k in sizes:
        t0 = time.time()
        for learner, fn in (("decision_list", learn_decision_list), ("tree", learn_tree)):
            if learner == "tree" and k < 2:
                continue
            rs = fn(cfg, tr["X"], Rtr, k)
            models[(learner, rs.n_rules)] = rs
            recs.append({"learner": learner, "n_rules": rs.n_rules, "target": k,
                         "train_regret": regret_of(rs, tr["X"], Rtr), "val_regret": regret_of(rs, va["X"], Rva),
                         "n_conditions": sum(len(r.conditions) for r in rs.rules),
                         "n_recipes": len({r.template for r in rs.rules} | {rs.default}),
                         "seconds": time.time() - t0})
    ref = factory.reference(TRAIN_POLICIES)
    for gname, grouping in GROUPINGS.items():
        lines = fit_point_table(cfg, tr["S"], ref, grouping)
        for rs in learn_scored(cfg, tr["S"], Rtr, lines, max_recipes=6):
            if len(rs.recipes) < 2:
                continue
            models[(f"scored_{gname}", rs.n_rules)] = rs
            recs.append({"learner": f"scored_{gname}", "n_rules": rs.n_rules,
                         "train_regret": scored_regret(rs, tr["S"], Rtr), "val_regret": scored_regret(rs, va["S"], Rva),
                         "n_recipes": len(rs.recipes), "n_conditions": len(rs.lines)})
    df = pd.DataFrame(recs).drop_duplicates(subset=["learner", "n_rules"])
    df.to_csv(RESULTS / "rule_complexity_sweep.csv", index=False)
    print(df.to_string(index=False))

    chosen = {}
    for tier, (lo, hi) in TIERS.items():
        cands = df[(df.n_rules >= lo) & (df.n_rules <= hi) & (df.learner.isin(["decision_list", "tree"])
                                                              | df.learner.str.startswith("scored"))]
        if cands.empty:
            print(f"  no {tier} candidates in [{lo},{hi}] rules")
            continue
        row = cands.sort_values(["val_regret", "n_rules"]).iloc[0]
        base = models[(row.learner, int(row.n_rules))]
        meta = {"learner": row.learner, "train_regret": float(row.train_regret), "val_regret": float(row.val_regret),
                "summary": (f"Learned with the **{row.learner.replace('_', ' ')}** learner from {len(Rtr)} "
                            f"optimizer-labelled hands; validation regret {row.val_regret:.3f} rows/hand vs the "
                            f"Monte Carlo optimizer (in-sample Q estimates; held-out tournament results are "
                            f"in outputs/results/REPORT.md).")}
        if isinstance(base, ScoredRuleSet):
            rs = ScoredRuleSet(tier, base.recipes, base.lines, cfg, meta=meta)
            rs.save(examples=_scored_examples(rs, va["hands"]))
        else:
            rs = RuleSet(tier, base.rules, base.default, cfg, meta=meta)
            rs.save(examples=_examples(rs, va["X"], va["hands"]))
        chosen[tier] = rs
        print(f"  {tier}: {row.learner} with {rs.n_rules} rules, val regret {row.val_regret:.4f}")
    he.save(examples=_examples(he, va["X"], va["hands"]))
    # best pure IF-THEN decision list within the simple budget, kept for comparison
    dl = df[(df.learner == "decision_list") & (df.n_rules <= TIERS["simple"][1])].sort_values("val_regret").iloc[0]
    base = models[("decision_list", int(dl.n_rules))]
    RuleSet("ifthen", base.rules, base.default, cfg, meta={
        "learner": "decision_list", "train_regret": float(dl.train_regret), "val_regret": float(dl.val_regret),
        "summary": "Pure IF-THEN decision list (no point table), kept as a comparison point."}).save(
        examples=_examples(RuleSet("ifthen", base.rules, base.default, cfg), va["X"], va["hands"]))
    (RESULTS / "rule_selection.json").write_text(json.dumps(
        {k: v.meta for k, v in chosen.items()}, indent=2))
    return chosen, df
