"""Layouts (front 3 / middle 5 / back 5) and the static 72,072-partition table.

A 13-card hand is indexed by positions 0..12. All 3-card and 5-card position
subsets are enumerated once (286 and 1287 of them); every layout is a triple of
subset indices (front into COMB3, middle and back into COMB5). For any concrete
hand, row strengths of all layouts are three NumPy gathers from 286 + 1287
subset evaluations.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from itertools import combinations

import numpy as np

from .cards import cards_str
from .hand_ranking import Evaluator, describe
from .rules_config import RulesConfig

N_LAYOUTS = 72072  # C(13,3) * C(10,5)


@dataclass(frozen=True)
class PartitionTables:
    comb3: np.ndarray      # (286, 3) positions
    comb5: np.ndarray      # (1287, 5) positions
    front: np.ndarray      # (72072,) index into comb3
    middle: np.ndarray     # (72072,) index into comb5
    back: np.ndarray       # (72072,) index into comb5


@lru_cache(maxsize=1)
def partition_tables() -> PartitionTables:
    pos = range(13)
    comb3 = np.array(list(combinations(pos, 3)), dtype=np.int8)
    comb5 = np.array(list(combinations(pos, 5)), dtype=np.int8)
    mask5 = {sum(1 << int(p) for p in c): i for i, c in enumerate(comb5)}
    f_idx, m_idx, b_idx = [], [], []
    full = (1 << 13) - 1
    for fi, f in enumerate(comb3):
        fmask = sum(1 << int(p) for p in f)
        rest = [p for p in pos if not fmask >> p & 1]
        for m in combinations(rest, 5):
            mmask = sum(1 << p for p in m)
            f_idx.append(fi)
            m_idx.append(mask5[mmask])
            b_idx.append(mask5[full ^ fmask ^ mmask])
    return PartitionTables(comb3, comb5, np.array(f_idx, dtype=np.int32),
                           np.array(m_idx, dtype=np.int32), np.array(b_idx, dtype=np.int32))


def is_legal_strengths(front: int, middle: int, back: int, cfg: RulesConfig) -> bool:
    if cfg.foul_on_equal:
        return back > middle > front
    return back >= middle >= front


@dataclass(frozen=True)
class Layout:
    front: tuple[int, ...]
    middle: tuple[int, ...]
    back: tuple[int, ...]

    def __post_init__(self):
        if (len(self.front), len(self.middle), len(self.back)) != (3, 5, 5):
            raise ValueError("layout must be 3/5/5 cards")
        allc = self.front + self.middle + self.back
        if len(set(allc)) != 13:
            raise ValueError("a physical card appears twice in the layout")

    @classmethod
    def from_rows(cls, front, middle, back) -> "Layout":
        return cls(tuple(sorted(int(c) for c in front)), tuple(sorted(int(c) for c in middle)),
                   tuple(sorted(int(c) for c in back)))

    def cards(self) -> tuple[int, ...]:
        return self.front + self.middle + self.back

    def strengths(self, ev: Evaluator) -> tuple[int, int, int]:
        return (int(ev.eval3(np.array(self.front))), int(ev.eval5(np.array(self.middle))),
                int(ev.eval5(np.array(self.back))))

    def is_legal(self, ev: Evaluator) -> bool:
        return is_legal_strengths(*self.strengths(ev), ev.cfg)

    def pretty(self, ev: Evaluator | None = None) -> str:
        lines = []
        for name, row in (("Front ", self.front), ("Middle", self.middle), ("Back  ", self.back)):
            s = f"{name}: {cards_str(row)}"
            if ev is not None:
                s += f"   [{describe(ev.eval_row(row), ev.cfg)}]"
            lines.append(s)
        return "\n".join(lines)
