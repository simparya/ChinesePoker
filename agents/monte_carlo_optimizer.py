"""Agent 5 - Monte Carlo decision optimizer.

Objective:  Q(a) = E[# dealer row comparisons won-or-tied | dealer hand, layout a]

By linearity of expectation
    Q(a) = sum_seats sum_rows  P_seat( opp_row_strength <= dealer_row_strength(a) )
so only the *marginal* row-strength distribution of each opponent seat is needed,
and each seat's hand is marginally a uniform 13-card draw from the 91 physical cards
the dealer does not hold.

Scenario source (default, "pool" mode): pools of uniformly random hands that were
arranged by each opponent policy (agents/opponent_simulator.py). Conditioning on
the dealer's hand (card removal, including the two-copy structure) is exact via
importance weights:
    proposal  P(o) ∝ prod_rs C(2, o_rs)        (13 of 104 physical cards)
    target    P(o) ∝ prod_rs C(2 - d_rs, o_rs) (13 of the 91 remaining cards)
    weight    w = prod_rs C(2-d_rs, o_rs) / C(2, o_rs)  ∈ {0, 1/2^k}
Every legal dealer layout is scored against the *same* weighted scenarios
(common random numbers), which makes exhaustive scoring a handful of
searchsorted calls.

"exact" mode re-deals opponent hands from the remaining deck and arranges them
with the real policies; it is slower and is used to validate pool mode.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field

import numpy as np

from game.deck import deal_from_remaining, identity_counts
from game.layout import Layout, partition_tables
from game.rules_config import RulesConfig
from .exhaustive_searcher import ExhaustiveSearcher, LayoutSet
from .opponent_simulator import TRAIN_POLICIES

OpponentModel = list  # list of 3 dicts {policy_name: probability}, one per opponent seat


def uniform_model(policies=TRAIN_POLICIES) -> OpponentModel:
    return [{p: 1.0 / len(policies) for p in policies} for _ in range(3)]


def homogeneous_model(policy: str) -> OpponentModel:
    return [{policy: 1.0} for _ in range(3)]


def policy_totals(model: OpponentModel) -> dict[str, float]:
    tot: dict[str, float] = {}
    for seat in model:
        for p, w in seat.items():
            tot[p] = tot.get(p, 0.0) + w
    return {p: w for p, w in tot.items() if w > 0}


@dataclass
class OptimizerResult:
    best_idx: int
    layout: Layout
    expected_rows: float             # out of 9
    row_probs: np.ndarray            # (3,) mean win-or-tie probability per row
    std_error: float                 # SE of expected_rows
    runner_ups: list = field(default_factory=list)  # [(idx, Q, se_diff_vs_best)]
    n_scenarios: int = 0             # pool samples used per policy
    ess: float = 0.0                 # min effective sample size over policies
    seconds: float = 0.0
    q_all: np.ndarray | None = None  # Q of every layout (np.nan for illegal), if requested


class MonteCarloOptimizer:
    name = "mc_optimizer"

    def __init__(self, cfg: RulesConfig, factory, model: OpponentModel | None = None,
                 budget: int = 20_000, adaptive: bool = True, top_k: int = 5,
                 candidates_fn=None, name: str | None = None, seed: int = 0):
        self.cfg, self.factory = cfg, factory
        self.model = model or uniform_model()
        self.budget, self.adaptive, self.top_k = budget, adaptive, top_k
        self.candidates_fn = candidates_fn   # optional shortlist (Agent 2)
        self.searcher = ExhaustiveSearcher(cfg)
        self.seed = seed
        if name:
            self.name = name
        self._pools = {}

    # ---------------------------------------------------------------- pool scenarios
    def _pool(self, policy):
        if policy not in self._pools:
            pool = self.factory.pool(policy)
            self._pools[policy] = (pool.strengths, identity_counts(pool.hands))
        return self._pools[policy]

    @staticmethod
    def importance_weights(dealer_hand: np.ndarray, opp_counts: np.ndarray) -> np.ndarray:
        d = np.bincount(np.asarray(dealer_hand) % 52, minlength=52)
        w = np.ones(len(opp_counts))
        d2 = np.flatnonzero(d == 2)
        if len(d2):
            w[(opp_counts[:, d2] > 0).any(axis=1)] = 0.0
        d1 = np.flatnonzero(d == 1)
        if len(d1):
            sub = opp_counts[:, d1]
            w[(sub == 2).any(axis=1)] = 0.0
            w *= 0.5 ** (sub == 1).sum(axis=1)
        return w

    def _scenarios(self, hand, n: int, offset: int):
        """Per policy: (row strengths (n,3), weights (n,)) for the first n pool samples after offset."""
        out = {}
        for p in policy_totals(self.model):
            s, c = self._pool(p)
            idx = (offset + np.arange(n)) % len(s)
            out[p] = (s[idx], self.importance_weights(hand, c[idx]))
        return out

    # ---------------------------------------------------------------- core scoring
    @staticmethod
    def _weighted_cdf(vals: np.ndarray, w: np.ndarray, query: np.ndarray) -> np.ndarray:
        order = np.argsort(vals, kind="stable")
        sv, cw = vals[order], np.concatenate([[0.0], np.cumsum(w[order])])
        return cw[np.searchsorted(sv, query, side="right")] / cw[-1]

    def row_cdfs(self, ls: LayoutSet, scen) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Summed-over-seats win-or-tie probability for every 3-card / 5-card subset."""
        tot = policy_totals(self.model)
        gf = np.zeros(len(ls.s3)); gm = np.zeros(len(ls.s5)); gb = np.zeros(len(ls.s5))
        for p, (s, w) in scen.items():
            gf += tot[p] * self._weighted_cdf(s[:, 0], w, ls.s3)
            gm += tot[p] * self._weighted_cdf(s[:, 1], w, ls.s5)
            gb += tot[p] * self._weighted_cdf(s[:, 2], w, ls.s5)
        return gf, gm, gb

    def q_values(self, ls: LayoutSet, scen) -> tuple[np.ndarray, tuple]:
        t = partition_tables()
        gf, gm, gb = self.row_cdfs(ls, scen)
        q = gf[t.front] + gm[t.middle] + gb[t.back]
        return q, (gf, gm, gb)

    def _per_scenario_wins(self, ls, idx, scen):
        """For layouts idx: dict policy -> (len(idx), n) rows won vs one opponent of that policy."""
        d = ls.strengths(np.asarray(idx))       # (k, 3)
        return {p: (s[None, :, :] <= d[:, None, :]).sum(axis=2) for p, (s, w) in scen.items()}

    def _se(self, wins_a, wins_b, scen) -> float:
        tot = policy_totals(self.model)
        var = 0.0
        for p, (s, w) in scen.items():
            x = wins_a[p] - (wins_b[p] if wins_b is not None else 0)
            sw = w.sum()
            mu = (w * x).sum() / sw
            var += tot[p] ** 2 * (w ** 2 * (x - mu) ** 2).sum() / sw ** 2
        return float(np.sqrt(var))

    # ---------------------------------------------------------------- public API
    def evaluate(self, hand, rng: np.random.Generator | None = None, n: int | None = None,
                 offset: int | None = None):
        """Return (LayoutSet, q over all 72,072 layouts (nan if illegal), scenarios)."""
        ls = self.searcher.search(hand)
        scen = self._scenarios(ls.hand, n or self.budget,
                               offset if offset is not None else self._offset(rng))
        q, _ = self.q_values(ls, scen)
        q = np.where(ls.legal, q, np.nan)
        return ls, q, scen

    def _offset(self, rng):
        rng = rng or np.random.default_rng(self.seed)
        return int(rng.integers(0, 1 << 30))

    def decide(self, hand, rng: np.random.Generator | None = None, keep_q: bool = False) -> OptimizerResult:
        t0 = time.perf_counter()
        ls = self.searcher.search(hand)
        offset = self._offset(rng)
        n = max(1000, self.budget // 4) if self.adaptive else self.budget
        cand = self.candidates_fn(ls) if self.candidates_fn else ls.legal_idx
        while True:
            scen = self._scenarios(ls.hand, n, offset)
            q, (gf, gm, gb) = self.q_values(ls, scen)
            uq = np.intersect1d(cand, ls.unique_idx) if self.candidates_fn else ls.unique_idx
            order = uq[np.argsort(-q[uq], kind="stable")][: self.top_k]
            wins = self._per_scenario_wins(ls, order, scen)
            wa = {p: v[0] for p, v in wins.items()}
            ups = []
            for j in range(1, len(order)):
                wb = {p: v[j] for p, v in wins.items()}
                ups.append((int(order[j]), float(q[order[j]]), self._se(wa, wb, scen)))
            close = ups and (q[order[0]] - ups[0][1]) < 2 * ups[0][2]
            if not (self.adaptive and close and n < self.budget):
                break
            n = min(self.budget, n * 2)
        best = int(order[0])
        ess = min(w.sum() ** 2 / (w ** 2).sum() for _, w in scen.values())
        tot = sum(policy_totals(self.model).values())
        row_probs = np.array([gf[partition_tables().front[best]], gm[partition_tables().middle[best]],
                              gb[partition_tables().back[best]]]) / tot
        return OptimizerResult(best, ls.layout(best), float(q[best]), row_probs,
                               self._se(wa, None, scen), ups, n, float(ess),
                               time.perf_counter() - t0,
                               np.where(ls.legal, q, np.nan) if keep_q else None)

    def choose(self, ls: LayoutSet, rng) -> int:
        """Policy interface (used in tournaments)."""
        return self.decide(ls.hand, rng).best_idx

    # ---------------------------------------------------------------- exact (validation) mode
    def exact_q(self, hand, layout_idx: np.ndarray, n_tables: int, rng: np.random.Generator) -> np.ndarray:
        """Q of given layouts by literally dealing opponent hands from the remaining deck and
        arranging them with the modelled policies (sampled per seat). Slow; for validation."""
        ls = self.searcher.search(hand)
        d = ls.strengths(np.asarray(layout_idx))
        total = np.zeros(len(layout_idx))
        for _ in range(n_tables):
            opps = deal_from_remaining(rng, ls.hand, 3)
            for seat, oh in enumerate(opps):
                names, probs = zip(*self.model[seat].items())
                pol = self.factory.policy(rng.choice(names, p=np.array(probs) / sum(probs)))
                ols = self.searcher.search(oh)
                o = ols.strengths(pol.choose(ols, rng))
                total += (o[None, :] <= d).sum(axis=1)
        return total / n_tables
