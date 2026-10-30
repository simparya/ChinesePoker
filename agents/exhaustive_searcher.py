"""Agent 1 - Exhaustive combinatorics searcher.

Enumerates all 72,072 front/middle/back partitions of a 13-card hand, evaluates
them through per-hand caches of the 286 three-card and 1287 five-card subset
strengths, and removes fouled layouts. Output is deterministic.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from functools import cached_property

import numpy as np

from game.hand_ranking import Evaluator, get_evaluator
from game.layout import Layout, partition_tables
from game.rules_config import RulesConfig


@dataclass
class LayoutSet:
    hand: np.ndarray          # (13,) sorted card ids
    s3: np.ndarray            # (286,) strengths of 3-card subsets
    s5: np.ndarray            # (1287,) strengths of 5-card subsets
    front: np.ndarray         # (72072,) strengths
    middle: np.ndarray
    back: np.ndarray
    legal: np.ndarray         # (72072,) bool
    cfg: RulesConfig = field(repr=False)

    @cached_property
    def legal_idx(self) -> np.ndarray:
        return np.flatnonzero(self.legal)

    @cached_property
    def unique_idx(self) -> np.ndarray:
        """One representative (lowest index) per distinct legal (front, middle, back) strength triple."""
        li = self.legal_idx
        u5 = np.unique(self.s5)
        u3 = np.unique(self.s3)
        rf = np.searchsorted(u3, self.front[li]).astype(np.int64)
        rm = np.searchsorted(u5, self.middle[li]).astype(np.int64)
        rb = np.searchsorted(u5, self.back[li]).astype(np.int64)
        key = (rf * len(u5) + rm) * len(u5) + rb
        _, first = np.unique(key, return_index=True)
        return li[np.sort(first)]

    def strengths(self, idx) -> np.ndarray:
        return np.stack([self.front[idx], self.middle[idx], self.back[idx]], axis=-1)

    def layout(self, idx: int) -> Layout:
        t = partition_tables()
        h = self.hand
        return Layout.from_rows(h[t.comb3[t.front[idx]]], h[t.comb5[t.middle[idx]]],
                                h[t.comb5[t.back[idx]]])

    def lex_best(self, order=("back", "middle", "front"), candidates=None) -> int:
        """Lexicographically strongest legal layout under a row priority order.

        Ties beyond the three strengths are broken by lowest layout index (deterministic)."""
        idx = self.legal_idx if candidates is None else np.asarray(candidates)
        for row in order:
            vals = getattr(self, row)[idx]
            idx = idx[vals == vals.max()]
        return int(idx[0])


class ExhaustiveSearcher:
    def __init__(self, cfg: RulesConfig):
        self.cfg = cfg
        self.ev: Evaluator = get_evaluator(cfg)
        self.tables = partition_tables()

    def subset_strengths(self, hand: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        h = np.asarray(hand)
        return self.ev.eval3(h[..., self.tables.comb3]), self.ev.eval5(h[..., self.tables.comb5])

    def search(self, hand) -> LayoutSet:
        h = np.sort(np.asarray(hand, dtype=np.int64))
        if h.shape != (13,):
            raise ValueError("hand must contain 13 cards")
        s3, s5 = self.subset_strengths(h)
        t = self.tables
        f, m, b = s3[t.front], s5[t.middle], s5[t.back]
        legal = (b > m) & (m > f) if self.cfg.foul_on_equal else (b >= m) & (m >= f)
        return LayoutSet(h, s3, s5, f, m, b, legal, self.cfg)
