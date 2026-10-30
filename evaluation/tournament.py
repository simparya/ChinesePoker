"""Paired, reproducible tournaments.

For a tournament seed we deal N tables once. Opponent layouts depend only on
(table, opponent configuration), dealer layouts only on (table, dealer policy),
so every dealer policy is scored against exactly the same opponent arrangements.
"""
from __future__ import annotations

import os
import time
from dataclasses import dataclass, field
from multiprocessing import get_context

import numpy as np
import pandas as pd

from agents.exhaustive_searcher import ExhaustiveSearcher
from game.deck import deal, validate_physical
from game.rules_config import RulesConfig
from .metrics import paired_diff_ci, summarize

OPPONENT_CONFIGS: dict[str, tuple[str, str, str]] = {
    # training-population configurations
    "random": ("random",) * 3,
    "greedy": ("greedy",) * 3,
    "balanced": ("balanced",) * 3,
    "front": ("front",) * 3,
    "middle": ("middle",) * 3,
    "mc_opp": ("mc_opp",) * 3,
    "mixed_strong": ("greedy", "balanced", "mc_opp"),
    "mixed_weak": ("random", "front", "middle"),
    # held-out configurations (policies never used when building rules)
    "heldout_noisy": ("noisy_balanced",) * 3,
    "heldout_pairfront": ("pair_front",) * 3,
    "heldout_mcshift": ("mc_shifted",) * 3,
    "heldout_mix": ("noisy_balanced", "pair_front", "mc_shifted"),
}
HELDOUT_CONFIGS = tuple(k for k in OPPONENT_CONFIGS if k.startswith("heldout"))


def deal_tables(n: int, seed: int, cfg: RulesConfig) -> np.ndarray:
    rng = np.random.default_rng(seed)
    tables = np.stack([deal(rng, num_decks=cfg.num_decks) for _ in range(n)])
    for t in tables[:: max(1, n // 50)]:
        validate_physical(t)
    return tables


def _arrange_worker(args):
    cfg, policy, hands, table_ids, seat, seed = args
    searcher = ExhaustiveSearcher(cfg)
    out = np.empty((len(hands), 3), dtype=np.int32)
    times = np.empty(len(hands))
    illegal = 0
    for i, (h, tid) in enumerate(zip(hands, table_ids)):
        rng = np.random.default_rng([seed, int(tid), seat])
        t0 = time.perf_counter()
        ls = searcher.search(h)
        idx = policy.choose(ls, rng)
        times[i] = time.perf_counter() - t0
        if not ls.legal[idx]:
            illegal += 1
        out[i] = ls.strengths(idx)
    return out, times, illegal


def arrange_many(cfg: RulesConfig, policy, hands: np.ndarray, seed: int, seat: int,
                 workers: int | None = None):
    """Arrange each hand with `policy`. Returns strengths (n,3), decision times (n,), #illegal."""
    workers = workers or max(1, (os.cpu_count() or 2) - 1)
    ids = np.arange(len(hands))
    n_chunks = min(len(hands), workers * 4)
    jobs = [(cfg, policy, hands[c], c, seat, seed) for c in np.array_split(ids, n_chunks)]
    if workers > 1 and len(hands) >= 64:
        with get_context("fork").Pool(workers) as mp:
            res = mp.map(_arrange_worker, jobs)
    else:
        res = [_arrange_worker(j) for j in jobs]
    return (np.concatenate([r[0] for r in res]), np.concatenate([r[1] for r in res]),
            sum(r[2] for r in res))


@dataclass
class TournamentResult:
    cfg: RulesConfig
    seed: int
    n_tables: int
    rows_won: dict = field(default_factory=dict)     # (dealer, oppcfg) -> (n,) rows won
    per_row: dict = field(default_factory=dict)      # (dealer, oppcfg) -> (n, 3)
    dealer_times: dict = field(default_factory=dict)  # dealer -> (n,) seconds
    illegal: dict = field(default_factory=dict)       # dealer -> count
    dup_heavy: np.ndarray | None = None               # (n,) bool: dealer hand has >= 2 identical pairs

    def summary(self, reference: str | None = None) -> pd.DataFrame:
        recs = []
        for (d, o), rw in self.rows_won.items():
            s = summarize(rw, self.per_row[(d, o)])
            s.update(dealer=d, opponents=o, illegal=self.illegal.get(d, 0),
                     ms_per_decision=1000 * float(np.mean(self.dealer_times[d])))
            if reference and (reference, o) in self.rows_won and d != reference:
                m, lo, hi = paired_diff_ci(rw, self.rows_won[(reference, o)])
                s.update(diff_vs_ref=m, diff_lo=lo, diff_hi=hi)
            if self.dup_heavy is not None and self.dup_heavy.any():
                s["mean_rows_dup_heavy"] = float(rw[self.dup_heavy].mean())
            recs.append(s)
        cols = ["dealer", "opponents"]
        df = pd.DataFrame(recs)
        return df[cols + [c for c in df.columns if c not in cols]]


def run_tournament(cfg: RulesConfig, dealers: dict, opponent_configs: dict, factory, n_tables: int,
                   seed: int, workers: int | None = None, verbose: bool = True,
                   tables: np.ndarray | None = None) -> TournamentResult:
    """dealers: name -> policy object; opponent_configs: name -> 3 policy names."""
    tables = deal_tables(n_tables, seed, cfg) if tables is None else tables
    res = TournamentResult(cfg, seed, len(tables))
    ident = tables[:, 0] % 52
    res.dup_heavy = np.array([(np.bincount(h, minlength=52) == 2).sum() >= 2 for h in ident])

    dealer_strengths = {}
    for name, pol in dealers.items():
        t0 = time.time()
        s, times, illegal = arrange_many(cfg, pol, tables[:, 0], seed, 0, workers)
        dealer_strengths[name], res.dealer_times[name], res.illegal[name] = s, times, illegal
        if verbose:
            print(f"  dealer {name:<22} {time.time() - t0:7.1f}s  illegal={illegal}")

    opp_cache = {}
    for oc, pols in opponent_configs.items():
        opp = np.empty((len(tables), 3, 3), dtype=np.int32)
        for seat, pname in enumerate(pols, start=1):
            key = (pname, seat)
            if key not in opp_cache:
                opp_cache[key] = arrange_many(cfg, factory.policy(pname), tables[:, seat], seed, seat, workers)[0]
            opp[:, seat - 1] = opp_cache[key]
        for d, ds in dealer_strengths.items():
            wins = ds[:, None, :] >= opp            # (n, opp, row) dealer won-or-tied
            res.rows_won[(d, oc)] = wins.sum(axis=(1, 2))
            res.per_row[(d, oc)] = wins.sum(axis=1)
        if verbose:
            print(f"  opponents {oc} done")
    return res
