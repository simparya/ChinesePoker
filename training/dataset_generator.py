"""Optimizer-labelled dataset for rule distillation.

For every dealer hand: hand features, the MC Q-value and row strengths of every
template's layout,
the optimizer's best Q, and best layout strengths. Q-values use the training
opponent model (uniform mixture of TRAIN_POLICIES; held-out policies are never
used). Splits use disjoint hand seeds and disjoint scenario offsets.
"""
from __future__ import annotations

import json
import os
import time
from multiprocessing import get_context
from pathlib import Path

import numpy as np

from agents.monte_carlo_optimizer import MonteCarloOptimizer, uniform_model
from agents.opponent_simulator import TRAIN_POLICIES
from agents.rule_distiller import FEATURES, TEMPLATES, hand_features, template_layout
from game.deck import deal

DATA_DIR = Path(__file__).resolve().parent.parent / "outputs" / "datasets"
SPLIT_SEEDS = {"train": 5001, "val": 5002, "test": 5003}
BUDGET = 20_000


def _worker(args):
    cfg, factory, hands, offsets = args
    opt = MonteCarloOptimizer(cfg, factory, model=uniform_model(TRAIN_POLICIES), budget=BUDGET)
    names = list(TEMPLATES)
    X, Q, S, best, best_str = [], [], [], [], []
    for h, off in zip(hands, offsets):
        ls, q, _ = opt.evaluate(h, offset=int(off))
        f = hand_features(ls)
        X.append([f[k] for k in FEATURES])
        tl = [template_layout(ls, t) for t in names]
        Q.append(q[tl])
        S.append(ls.strengths(np.array(tl)))
        b = int(np.nanargmax(q))
        best.append(q[b])
        best_str.append(ls.strengths(b))
    return np.array(X), np.array(Q), np.array(S), np.array(best), np.array(best_str)


def generate(cfg, factory, split: str = "train", n_hands: int = 6000, workers: int | None = None) -> Path:
    workers = workers or max(1, (os.cpu_count() or 2) - 1)
    for p in TRAIN_POLICIES:
        factory.pool(p)
    rng = np.random.default_rng(SPLIT_SEEDS[split])
    hands = np.stack([deal(rng, num_players=1)[0] for _ in range(n_hands)])
    offsets = rng.integers(0, 1 << 30, n_hands)
    t0 = time.time()
    chunks = np.array_split(np.arange(n_hands), workers * 4)
    jobs = [(cfg, factory, hands[c], offsets[c]) for c in chunks]
    with get_context("fork").Pool(workers) as mp:
        res = mp.map(_worker, jobs)
    X, Q, S, best, best_str = (np.concatenate([r[i] for r in res]) for i in range(5))
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    path = DATA_DIR / f"{split}_{cfg.short_hash()}.npz"
    np.savez_compressed(path, hands=hands, X=X, Q=Q, S=S, best=best, best_strengths=best_str,
                        feature_names=np.array(list(FEATURES)), templates=np.array(list(TEMPLATES)))
    (DATA_DIR / f"{split}_{cfg.short_hash()}.meta.json").write_text(json.dumps({
        "split": split, "n_hands": n_hands, "seed": SPLIT_SEEDS[split], "budget": BUDGET,
        "opponent_model": "uniform over " + ",".join(TRAIN_POLICIES), "rules": cfg.to_dict(),
        "seconds": round(time.time() - t0, 1)}, indent=2))
    print(f"{split}: {n_hands} hands in {time.time() - t0:.1f}s -> {path}")
    return path


def load(cfg, split: str) -> dict:
    d = np.load(DATA_DIR / f"{split}_{cfg.short_hash()}.npz")
    return {k: d[k] for k in d.files}
