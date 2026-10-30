"""Agent 3 - Opponent simulator: arrangement policies and pools of arranged hands.

Every policy implements ``choose(ls, rng) -> layout index`` and sees only the
LayoutSet of its own hand (no leakage of other players' cards).

Some policies score rows by their *win-or-tie probability against a reference
population* (``RowReference``): the empirical row-strength distribution of hands
arranged by other policies. Those references come from *pools*: large samples of
uniformly random 13-card hands, each arranged by one policy. Pools are cached
on disk, keyed by policy, rule hash, size and seed.

Training-set policies : random, greedy, balanced, front, middle, mc_opp
Held-out policies     : noisy_balanced, pair_front, mc_shifted   (never used to build rules)
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from multiprocessing import get_context
from pathlib import Path

import numpy as np

from game.deck import deal
from game.hand_ranking import PAIR, CAT_SHIFT, category_values
from game.rules_config import RulesConfig
from .exhaustive_searcher import ExhaustiveSearcher, LayoutSet

POOL_DIR = Path(__file__).resolve().parent.parent / "outputs" / "models" / "pools"
TRAIN_POLICIES = ("random", "greedy", "balanced", "front", "middle", "mc_opp")
HELDOUT_POLICIES = ("noisy_balanced", "pair_front", "mc_shifted")
ROWS = ("front", "middle", "back")


# ----------------------------------------------------------------------------- references
@dataclass
class RowReference:
    """Sorted row strengths of a reference population: (n,) per row."""
    sorted_rows: tuple[np.ndarray, np.ndarray, np.ndarray]

    @classmethod
    def from_strengths(cls, strengths: np.ndarray) -> "RowReference":
        return cls(tuple(np.sort(strengths[:, r]) for r in range(3)))

    def win_prob(self, row: int, values: np.ndarray) -> np.ndarray:
        """P(reference row <= value), i.e. win-or-tie probability under dealer-favoured ties."""
        s = self.sorted_rows[row]
        return np.searchsorted(s, values, side="right") / len(s)

    def layout_probs(self, ls: LayoutSet) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Per-layout win probabilities, computed on the 286/1287 subsets then gathered."""
        from game.layout import partition_tables
        t = partition_tables()
        pf = self.win_prob(0, ls.s3)[t.front]
        pm = self.win_prob(1, ls.s5)[t.middle]
        pb = self.win_prob(2, ls.s5)[t.back]
        return pf, pm, pb


def _argmax_legal(ls: LayoutSet, score: np.ndarray) -> int:
    li = ls.legal_idx
    return int(li[np.argmax(score[li])])  # argmax returns the first (lowest index) maximum


# ----------------------------------------------------------------------------- policies
class RandomLegal:
    name = "random"

    def choose(self, ls, rng):
        return int(rng.choice(ls.legal_idx))


class LexPolicy:
    """Lexicographic row priority, e.g. greedy back-first = (back, middle, front)."""

    def __init__(self, name: str, order: tuple[str, ...]):
        self.name, self.order = name, order

    def choose(self, ls, rng):
        return ls.lex_best(self.order)


class Balanced:
    """Maximin heuristic: maximise the weakest row's win probability vs the reference,
    then the sum. Produces 'evenly strong' layouts."""
    name = "balanced"

    def __init__(self, ref: RowReference):
        self.ref = ref

    def choose(self, ls, rng):
        pf, pm, pb = self.ref.layout_probs(ls)
        score = np.minimum(np.minimum(pf, pm), pb) * 10.0 + (pf + pm + pb) / 3.0
        return _argmax_legal(ls, score)


class ExpectedRows:
    """Monte Carlo optimiser opponent: maximise expected rows won against a sampled reference
    population (budget = reference sample size). It knows only its own hand."""

    def __init__(self, name: str, ref: RowReference):
        self.name, self.ref = name, ref

    def choose(self, ls, rng):
        pf, pm, pb = self.ref.layout_probs(ls)
        return _argmax_legal(ls, pf + pm + pb)


class NoisyBalanced:
    """Held-out: softmax over expected-row scores (a sloppy but sensible human)."""
    name = "noisy_balanced"

    def __init__(self, ref: RowReference, temperature: float = 0.08):
        self.ref, self.t = ref, temperature

    def choose(self, ls, rng):
        pf, pm, pb = self.ref.layout_probs(ls)
        ui = ls.unique_idx
        sc = (pf + pm + pb)[ui]
        p = np.exp((sc - sc.max()) / self.t)
        return int(ui[rng.choice(len(ui), p=p / p.sum())])


class PairFront:
    """Held-out: always put a pair (or better) in front if legal, then maximise back, middle."""
    name = "pair_front"

    def __init__(self, cfg: RulesConfig):
        self.min_front = category_values(cfg)[PAIR] << CAT_SHIFT

    def choose(self, ls, rng):
        li = ls.legal_idx
        cand = li[ls.front[li] >= self.min_front]
        if len(cand) == 0:
            return ls.lex_best(("back", "middle", "front"))
        return ls.lex_best(("back", "middle", "front"), candidates=cand)


# ----------------------------------------------------------------------------- pools
@dataclass
class Pool:
    policy: str
    hands: np.ndarray       # (P, 13) int16 card ids, uniformly random hands
    strengths: np.ndarray   # (P, 3) int32 row strengths of the policy's layout


def _pool_worker(args):
    cfg, policy, hands, seed = args
    searcher = ExhaustiveSearcher(cfg)
    rng = np.random.default_rng(seed)
    out = np.empty((len(hands), 3), dtype=np.int32)
    for i, h in enumerate(hands):
        ls = searcher.search(h)
        out[i] = ls.strengths(policy.choose(ls, rng))
    return out


class PolicyFactory:
    """Builds policies and the pools they depend on (cached to disk)."""

    def __init__(self, cfg: RulesConfig, pool_size: int = 60_000, seed: int = 12345,
                 workers: int | None = None, pool_dir: Path = POOL_DIR, verbose: bool = True):
        self.cfg, self.pool_size, self.seed = cfg, pool_size, seed
        self.workers = workers or max(1, (os.cpu_count() or 2) - 1)
        self.pool_dir = pool_dir
        self.verbose = verbose
        self._pools: dict[str, Pool] = {}
        self._policies: dict[str, object] = {}

    # reference populations ------------------------------------------------------------
    def reference(self, names: tuple[str, ...], budget: int | None = None) -> RowReference:
        per = (budget or self.pool_size) // len(names)
        parts = [self.pool(n).strengths[:per] for n in names]
        return RowReference.from_strengths(np.concatenate(parts))

    def policy(self, name: str):
        if name in self._policies:
            return self._policies[name]
        if name == "random":
            p = RandomLegal()
        elif name == "greedy":
            p = LexPolicy("greedy", ("back", "middle", "front"))
        elif name == "front":
            p = LexPolicy("front", ("front", "middle", "back"))
        elif name == "middle":
            p = LexPolicy("middle", ("middle", "front", "back"))
        elif name == "balanced":
            p = Balanced(self.reference(("greedy",)))
        elif name == "mc_opp":
            p = ExpectedRows("mc_opp", self.reference(("random", "greedy", "balanced", "front", "middle"),
                                                      budget=5_000))
        elif name == "noisy_balanced":
            p = NoisyBalanced(self.reference(("greedy", "balanced")))
        elif name == "pair_front":
            p = PairFront(self.cfg)
        elif name == "mc_shifted":
            # different belief about the field (mostly unskilled players) and a small budget
            p = ExpectedRows("mc_shifted", self.reference(("random", "front"), budget=1_000))
        else:
            raise KeyError(f"unknown policy {name!r}")
        self._policies[name] = p
        return p

    # pools ------------------------------------------------------------------------------
    def pool_path(self, name: str) -> Path:
        return self.pool_dir / f"{name}_{self.cfg.short_hash()}_{self.pool_size}_{self.seed}.npz"

    def pool(self, name: str) -> Pool:
        if name in self._pools:
            return self._pools[name]
        path = self.pool_path(name)
        if path.exists():
            d = np.load(path)
            pool = Pool(name, d["hands"], d["strengths"])
        else:
            pool = self._build_pool(name)
            path.parent.mkdir(parents=True, exist_ok=True)
            np.savez_compressed(path, hands=pool.hands, strengths=pool.strengths)
        self._pools[name] = pool
        return pool

    def _build_pool(self, name: str) -> Pool:
        import time
        policy = self.policy(name)
        # the same random hands for every policy's pool (seeded independently of the policy)
        rng = np.random.default_rng(self.seed)
        hands = np.stack([deal(rng, num_players=1)[0] for _ in range(self.pool_size)]).astype(np.int16)
        t0 = time.time()
        chunks = np.array_split(hands, self.workers * 4)
        jobs = [(self.cfg, policy, c, self.seed + 1000 + i) for i, c in enumerate(chunks)]
        if self.workers > 1:
            with get_context("fork").Pool(self.workers) as mp:
                res = mp.map(_pool_worker, jobs)
        else:
            res = [_pool_worker(j) for j in jobs]
        strengths = np.concatenate(res)
        if self.verbose:
            print(f"  built pool {name!r}: {len(hands)} hands in {time.time() - t0:.1f}s")
        return Pool(name, hands, strengths)
