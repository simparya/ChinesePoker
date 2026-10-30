"""Hand ranking for 3-card (front) and 5-card (middle/back) rows.

Every row is mapped to one integer *strength*; larger is better and strengths of
3-card and 5-card rows live on the same scale so that fouling checks are plain
integer comparisons:

    strength = category_value << 20 | r1 << 16 | r2 << 12 | r3 << 8 | r4 << 4 | r5

r1..r5 are (rank + 1) ordered by (multiplicity desc, rank desc); missing kickers of
a 3-card row are 0, so e.g. a front K-K-A is weaker than a middle K-K-A-Q-J.
Straights carry only their top card (wheel = 5-high).

`reference_strength` is a slow, readable evaluator; `Evaluator` builds lookup
tables from it once per rule configuration and evaluates batches with NumPy.
"""
from __future__ import annotations

from collections import Counter
from functools import lru_cache
from itertools import combinations_with_replacement
from typing import Sequence

import numpy as np

from .cards import RANK_NAMES, NUM_RANKS
from .rules_config import RulesConfig

HIGH_CARD, PAIR, TWO_PAIR, TRIPS, STRAIGHT, FLUSH, FULL_HOUSE, QUADS, STRAIGHT_FLUSH, FIVE_KIND = range(10)
CATEGORY_NAMES = ["High card", "Pair", "Two pair", "Three of a kind", "Straight", "Flush",
                  "Full house", "Four of a kind", "Straight flush", "Five of a kind"]
CAT_SHIFT = 20


def category_values(cfg: RulesConfig) -> list[int]:
    """Internal category id -> comparable value under the configured ranking."""
    vals = list(range(10))
    if cfg.five_of_a_kind == "below_straight_flush":
        vals[FIVE_KIND], vals[STRAIGHT_FLUSH] = 8, 9
    return vals


def classify(ranks: Sequence[int], suits: Sequence[int], cfg: RulesConfig) -> tuple[int, list[int]]:
    """Return (internal category, tiebreak ranks 0..12 ordered for comparison)."""
    n = len(ranks)
    counts = Counter(ranks)
    ordered = sorted(ranks, key=lambda r: (counts[r], r), reverse=True)
    groups = sorted(counts.values(), reverse=True)
    if n == 3:
        cat = TRIPS if groups[0] == 3 else PAIR if groups[0] == 2 else HIGH_CARD
        return cat, ordered
    if n != 5:
        raise ValueError("rows have 3 or 5 cards")
    is_flush = len(set(suits)) == 1 and (cfg.duplicate_suit_flush or len(counts) == 5)
    distinct = sorted(counts)
    straight_top = None
    if len(distinct) == 5:
        if distinct[4] - distinct[0] == 4:
            straight_top = distinct[4]
        elif cfg.wheel_straight and distinct == [0, 1, 2, 3, 12]:
            straight_top = 3
    if groups[0] == 5:
        cat = QUADS if cfg.five_of_a_kind == "as_quads" else FIVE_KIND
        return cat, ordered
    if straight_top is not None and is_flush:
        return STRAIGHT_FLUSH, [straight_top]
    if groups[0] == 4:
        return QUADS, ordered
    if groups[:2] == [3, 2]:
        return FULL_HOUSE, ordered
    if is_flush:
        return FLUSH, sorted(ranks, reverse=True)
    if straight_top is not None:
        return STRAIGHT, [straight_top]
    if groups[0] == 3:
        return TRIPS, ordered
    if groups[:2] == [2, 2]:
        return TWO_PAIR, ordered
    if groups[0] == 2:
        return PAIR, ordered
    return HIGH_CARD, ordered


def encode(cat: int, tiebreak: Sequence[int], cfg: RulesConfig) -> int:
    v = category_values(cfg)[cat] << CAT_SHIFT
    for i, r in enumerate(tiebreak):
        v |= (r + 1) << (16 - 4 * i)
    return v


def reference_strength(cards: Sequence[int], cfg: RulesConfig) -> int:
    """Slow, readable evaluator used to build tables and as a test oracle."""
    ranks = [(int(c) % 52) // 4 for c in cards]
    suits = [int(c) % 4 for c in cards]
    cat, tb = classify(ranks, suits, cfg)
    return encode(cat, tb, cfg)


def strength_category(strength, cfg: RulesConfig):
    """Comparable strength -> internal category id (works on ints and arrays)."""
    inv = np.argsort(category_values(cfg))
    return inv[np.asarray(strength) >> CAT_SHIFT]


def describe(strength: int, cfg: RulesConfig) -> str:
    cat = int(strength_category(strength, cfg))
    r1 = ((strength >> 16) & 15) - 1
    name = CATEGORY_NAMES[cat]
    if cat in (PAIR, TRIPS, QUADS, FIVE_KIND, FULL_HOUSE, TWO_PAIR):
        plural = RANK_NAMES[r1] + ("es" if RANK_NAMES[r1] == "Six" else "s")
        return f"{name} ({plural})"
    if cat in (STRAIGHT, STRAIGHT_FLUSH, FLUSH, HIGH_CARD):
        return f"{name}, {RANK_NAMES[r1]} high"
    return name


class Evaluator:
    """Table-driven vectorized evaluator for one rule configuration."""

    def __init__(self, cfg: RulesConfig):
        self.cfg = cfg
        self.cat_values = np.array(category_values(cfg))
        size5 = NUM_RANKS ** 5
        self.table5 = np.zeros(size5, dtype=np.int32)
        self.table5_flush = np.zeros(size5, dtype=np.int32)
        for combo in combinations_with_replacement(range(NUM_RANKS), 5):
            idx = self._index(combo)
            self.table5[idx] = encode(*classify(combo, [0, 1, 2, 3, 0], cfg), cfg)
            self.table5_flush[idx] = encode(*classify(combo, [0] * 5, cfg), cfg)
        self.table3 = np.zeros(NUM_RANKS ** 3, dtype=np.int32)
        for combo in combinations_with_replacement(range(NUM_RANKS), 3):
            self.table3[self._index(combo)] = encode(*classify(combo, [0, 1, 2], cfg), cfg)
        self._pow5 = NUM_RANKS ** np.arange(5)
        self._pow3 = NUM_RANKS ** np.arange(3)

    @staticmethod
    def _index(sorted_ranks: Sequence[int]) -> int:
        return sum(r * NUM_RANKS ** i for i, r in enumerate(sorted_ranks))

    def eval5(self, cards: np.ndarray) -> np.ndarray:
        """(..., 5) card ids -> (...,) int32 strengths."""
        c = np.asarray(cards)
        ranks = np.sort((c % 52) // 4, axis=-1)
        idx = ranks @ self._pow5
        suits = c % 4
        flush = (suits == suits[..., :1]).all(axis=-1)
        return np.where(flush, self.table5_flush[idx], self.table5[idx])

    def eval3(self, cards: np.ndarray) -> np.ndarray:
        c = np.asarray(cards)
        ranks = np.sort((c % 52) // 4, axis=-1)
        return self.table3[ranks @ self._pow3]

    def eval_row(self, cards: Sequence[int]) -> int:
        arr = np.asarray(cards)
        return int(self.eval3(arr) if len(arr) == 3 else self.eval5(arr))


@lru_cache(maxsize=8)
def get_evaluator(cfg: RulesConfig) -> Evaluator:
    return Evaluator(cfg)
