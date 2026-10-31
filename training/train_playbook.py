"""Learn the combination playbook from optimizer-solved hands.

Pass 1 (training hands): for every hand, score every combination pattern
(kind of hand per leg + which groups go where, with the fixed kicker rule) with
the Monte Carlo optimizer and keep the top patterns. The most frequent winners per
hand shape become the candidate patterns.
Pass 2 (training + validation hands): score every candidate pattern of the hand's
shape (NaN if it cannot be made legally), plus the optimizer's best layout and
the fallback recipe.
Learning: per situation, greedily pick up to 4 patterns (main line + backups)
that maximise average expected legs won; rare situations are merged into coarser
ones (ignore straight, then flush), the rest use the fallback recipe.
"""
from __future__ import annotations

import json
import os
import pickle
import time
from collections import Counter, defaultdict
from multiprocessing import get_context

import numpy as np
import pandas as pd

from agents.monte_carlo_optimizer import MonteCarloOptimizer, uniform_model
from agents.opponent_simulator import TRAIN_POLICIES
from agents.playbook import FALLBACK, PlaybookRuleSet, best_layout_per_pattern, coarser_keys, situation_key
from agents.rule_distiller import template_layout
from evaluation.experiments import RESULTS
from game.deck import deal
from training.dataset_generator import DATA_DIR

SEEDS = {"train": 5101, "val": 5102}
BUDGET = 8000          # Experiment B: results are flat beyond ~2,000 scenarios
TOP_PER_HAND = 5


def _hands(split, n):
    rng = np.random.default_rng(SEEDS[split])
    return np.stack([deal(rng, num_players=1)[0] for _ in range(n)]), rng.integers(0, 1 << 30, n)


def _pass1(args):
    cfg, factory, hands, offs = args
    opt = MonteCarloOptimizer(cfg, factory, model=uniform_model(TRAIN_POLICIES), budget=BUDGET)
    out = []
    for h, o in zip(hands, offs):
        ls, q, _ = opt.evaluate(h, offset=int(o))
        uniq, lay = best_layout_per_pattern(ls)
        top = np.argsort(-q[lay])[:TOP_PER_HAND]
        out.append((situation_key(ls.hand), [tuple(uniq[j].tolist()) for j in top]))
    return out


def _pass2(args):
    cfg, factory, hands, offs, cands = args
    opt = MonteCarloOptimizer(cfg, factory, model=uniform_model(TRAIN_POLICIES), budget=BUDGET)
    out = []
    for h, o in zip(hands, offs):
        ls, q, _ = opt.evaluate(h, offset=int(o))
        key = situation_key(ls.hand)
        shape = key.split("|")[0]
        uniq, lay = best_layout_per_pattern(ls)
        lookup = {tuple(u.tolist()): i for i, u in enumerate(uniq)}
        cq = np.array([q[lay[lookup[c]]] if c in lookup else np.nan for c in cands.get(shape, [])])
        out.append((key, float(np.nanmax(q)), float(q[template_layout(ls, FALLBACK)]), cq))
    return out


def _run(fn, jobs, workers):
    with get_context("fork").Pool(workers) as mp:
        return [r for rr in mp.map(fn, jobs) for r in rr]


def _greedy_list(Q: np.ndarray, fb: np.ndarray, max_patterns: int = 4) -> tuple[list[int], float]:
    """Q: (n, C) candidate values (NaN = cannot be made). Returns pattern order and mean value."""
    chosen: list[int] = []
    cur = fb.copy()
    free = np.ones(len(fb), bool)        # hands not yet handled by an earlier pattern
    while len(chosen) < max_patterns:
        best_j, best_gain = None, 1e-4 * len(fb)
        for j in range(Q.shape[1]):
            if j in chosen:
                continue
            ok = free & ~np.isnan(Q[:, j])
            gain = np.nansum(Q[ok, j] - cur[ok])
            if gain > best_gain:
                best_j, best_gain = j, gain
        if best_j is None:
            break
        ok = free & ~np.isnan(Q[:, best_j])
        cur[ok] = Q[ok, best_j]
        free &= ~ok
        chosen.append(best_j)
    return chosen, float(cur.mean())


def train_playbook(cfg, factory, n_train=40_000, n_val=10_000, min_hands=60, cands_per_shape=60, workers=None):
    workers = workers or max(1, (os.cpu_count() or 2) - 1)
    for p in TRAIN_POLICIES:
        factory.pool(p)
    t0 = time.time()
    Htr, Otr = _hands("train", n_train)
    Hva, Ova = _hands("val", n_val)
    split = lambda H, O: [(cfg, factory, H[c], O[c]) for c in np.array_split(np.arange(len(H)), workers * 4)]
    p1 = _run(_pass1, split(Htr, Otr), workers)
    freq: dict[str, Counter] = defaultdict(Counter)
    for key, tops in p1:
        for rank, pat in enumerate(tops):
            freq[key.split("|")[0]][pat] += TOP_PER_HAND - rank
    cands = {s: [p for p, _ in c.most_common(cands_per_shape)] for s, c in freq.items()}
    print(f"  pass 1: {len(p1)} hands, {len(cands)} shapes, {time.time() - t0:.0f}s")
    add = lambda H, O: [(cfg, factory, H[c], O[c], cands) for c in np.array_split(np.arange(len(H)), workers * 4)]
    tr = _run(_pass2, add(Htr, Otr), workers)
    va = _run(_pass2, add(Hva, Ova), workers)
    print(f"  pass 2 done, {time.time() - t0:.0f}s")
    with open(DATA_DIR / f"playbook_cache_{cfg.short_hash()}.pkl", "wb") as fh:
        pickle.dump({"cands": cands, "train": tr, "val": va, "train_hands": Htr, "val_hands": Hva}, fh)

    entries: dict[str, list[list[int]]] = {}
    stats = []
    remaining = list(range(len(tr)))
    for level in range(3):
        groups = defaultdict(list)
        for i in remaining:
            groups[coarser_keys(tr[i][0])[level]].append(i)
        nxt = []
        for k, idx in groups.items():
            if len(idx) < min_hands or "|f*|" in k and level < 2:
                nxt += idx
                continue
            shape = k.split("|")[0]
            Q = np.stack([tr[i][3] for i in idx]) if cands.get(shape) else np.zeros((len(idx), 0))
            fb = np.array([tr[i][2] for i in idx])
            order, value = _greedy_list(Q, fb)
            if not order:
                nxt += idx
                continue
            entries[k] = [list(cands[shape][j]) for j in order]
            best = np.array([tr[i][1] for i in idx])
            stats.append({"situation": k, "train_hands": len(idx), "share": len(idx) / len(tr),
                          "train_regret": float(best.mean() - value), "patterns": len(order)})
        remaining = nxt
    print(f"  {len(entries)} situation lines; {len(remaining) / len(tr):.1%} of training hands use the fallback")

    rs = PlaybookRuleSet("playbook", entries, cfg)

    def regret(rows):
        out = []
        for key, best, fbq, cq in rows:
            k, pats = rs.lookup(key)
            v = fbq
            if pats:
                shape = key.split("|")[0]
                cl = [tuple(c) for c in cands.get(shape, [])]
                for p in pats:
                    j = cl.index(tuple(p)) if tuple(p) in cl else None
                    if j is not None and not np.isnan(cq[j]):
                        v = cq[j]
                        break
            out.append(best - v)
        return float(np.mean(out))

    meta = {"train_hands": n_train, "val_hands": n_val, "budget": BUDGET, "min_hands": min_hands,
            "situations": len(entries), "train_regret": regret(tr), "val_regret": regret(va),
            "fallback_regret_val": float(np.mean([b - f for _, b, f, _ in va])), "seconds": round(time.time() - t0)}
    rs.meta = meta
    rs.save()
    pd.DataFrame(stats).sort_values("share", ascending=False).to_csv(RESULTS / "playbook_lines.csv", index=False)
    (RESULTS / "playbook_selection.json").write_text(json.dumps(meta, indent=2))
    print(json.dumps(meta, indent=2))
    return rs


# ----------------------------------------------------------------------------- build-order (recipe) values
def _pass3(args):
    """Expected legs of every recipe (build order) for each hand, same scenarios as pass 2."""
    from agents.rule_distiller import TEMPLATES
    cfg, factory, hands, offs = args
    opt = MonteCarloOptimizer(cfg, factory, model=uniform_model(TRAIN_POLICIES), budget=BUDGET)
    out = []
    for h, o in zip(hands, offs):
        ls, q, _ = opt.evaluate(h, offset=int(o))
        out.append(np.array([q[template_layout(ls, t)] for t in TEMPLATES]))
    return out


def add_recipe_values(cfg, factory, workers=None):
    """Extend the cached playbook data with every recipe's value per hand (regenerates the same
    hands and scenario offsets from the split seeds)."""
    workers = workers or max(1, (os.cpu_count() or 2) - 1)
    path = DATA_DIR / f"playbook_cache_{cfg.short_hash()}.pkl"
    with open(path, "rb") as fh:
        cache = pickle.load(fh)
    for split, key in (("train", "train_hands"), ("val", "val_hands")):
        H, O = _hands(split, len(cache[key]))
        assert (H == cache[key]).all()
        jobs = [(cfg, factory, H[c], O[c]) for c in np.array_split(np.arange(len(H)), workers * 4)]
        cache[f"{split}_recipes"] = np.stack(_run(_pass3, jobs, workers))
    with open(path, "wb") as fh:
        pickle.dump(cache, fh)
    return path


def learn_handbook(cfg, n_recipes: int = 4, max_plans: int = 2, min_hands: int = 60, save: bool = True):
    """Per situation: up to `max_plans` named combinations (tried in order, each only if it can be made),
    then an 'otherwise' build order chosen from `n_recipes` shared recipes. Learned on the training
    hands of the cache, scored on its validation hands."""
    from agents.rule_distiller import TEMPLATES
    names = list(TEMPLATES)
    with open(DATA_DIR / f"playbook_cache_{cfg.short_hash()}.pkl", "rb") as fh:
        C = pickle.load(fh)
    cands, tr, va = C["cands"], C["train"], C["val"]
    Rt, Rv = C["train_recipes"], C["val_recipes"]
    best_t = np.array([r[1] for r in tr])
    regret_t = best_t[:, None] - Rt
    recipes: list[int] = []
    for _ in range(n_recipes):
        recipes.append(min((j for j in range(len(names)) if j not in recipes),
                           key=lambda j: regret_t[:, recipes + [j]].min(1).mean()))
    default = recipes[int(np.argmin(regret_t[:, recipes].sum(0)))]

    entries: dict[str, dict] = {}
    remaining = list(range(len(tr)))
    for level in range(3):
        groups = defaultdict(list)
        for i in remaining:
            groups[coarser_keys(tr[i][0])[level]].append(i)
        nxt = []
        for k, idx in groups.items():
            if len(idx) < min_hands:
                nxt += idx
                continue
            idx = np.array(idx)
            rec = recipes[int(np.argmax(Rt[idx][:, recipes].sum(0)))]
            shape = k.split("|")[0]
            Q = np.stack([tr[i][3] for i in idx]) if cands.get(shape) else np.zeros((len(idx), 0))
            order, _ = _greedy_list(Q, Rt[idx, rec].copy(), max_plans)
            entries[k] = {"plans": [list(cands[shape][j]) for j in order], "otherwise": names[rec],
                          "train_hands": int(len(idx))}
        remaining = nxt

    def value(rows, R, i):
        key = rows[i][0]
        for kk in coarser_keys(key):
            if kk in entries:
                e = entries[kk]
                cl = [tuple(c) for c in cands.get(key.split("|")[0], [])]
                for p in e["plans"]:
                    j = cl.index(tuple(p))
                    if not np.isnan(rows[i][3][j]):
                        return rows[i][3][j]
                return R[i, names.index(e["otherwise"])]
        return R[i, default]

    reg_t = float(np.mean([tr[i][1] - value(tr, Rt, i) for i in range(len(tr))]))
    reg_v = float(np.mean([va[i][1] - value(va, Rv, i) for i in range(len(va))]))
    meta = {"n_recipes": n_recipes, "max_plans": max_plans, "min_hands": min_hands, "situations": len(entries),
            "recipes": [names[r] for r in recipes], "default": names[default],
            "train_regret": reg_t, "val_regret": reg_v, "train_hands": len(tr), "val_hands": len(va)}
    if save:
        rs = PlaybookRuleSet("playbook", {**entries, "*": {"plans": [], "otherwise": names[default]}}, cfg, meta)
        rs.save()
        (RESULTS / "playbook_selection.json").write_text(json.dumps(meta, indent=2))
    return entries, meta
