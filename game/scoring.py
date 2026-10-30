"""Row-comparison scoring. Dealer wins ties; objective = dealer rows won (max 9)."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .rules_config import RulesConfig

ROW_NAMES = ("front", "middle", "back")


def dealer_row_wins(dealer: np.ndarray, opp: np.ndarray, dealer_fouled: bool = False,
                    opp_fouled: bool = False) -> np.ndarray:
    """(3,) dealer strengths vs (3,) opponent strengths -> (3,) bool dealer won-or-tied.

    Fouled hands lose every row to a legal hand; two fouled hands tie (dealer takes ties).
    """
    if dealer_fouled and opp_fouled:
        return np.ones(3, dtype=bool)
    if dealer_fouled:
        return np.zeros(3, dtype=bool)
    if opp_fouled:
        return np.ones(3, dtype=bool)
    return np.asarray(dealer) >= np.asarray(opp)


def row_outcome(d: int, o: int) -> str:
    return "tie (dealer)" if d == o else ("dealer" if d > o else "opponent")


@dataclass
class TableResult:
    wins: np.ndarray          # (n_opps, 3) bool, dealer won-or-tied
    dealer_strengths: np.ndarray
    opp_strengths: np.ndarray  # (n_opps, 3)

    @property
    def rows_won(self) -> int:
        return int(self.wins.sum())

    @property
    def per_row(self) -> np.ndarray:
        return self.wins.sum(axis=0)


def score_table(dealer_strengths, opp_strengths, cfg: RulesConfig, dealer_fouled: bool = False,
                opp_fouled=None) -> TableResult:
    d = np.asarray(dealer_strengths)
    o = np.atleast_2d(np.asarray(opp_strengths))
    of = opp_fouled if opp_fouled is not None else [False] * len(o)
    wins = np.array([dealer_row_wins(d, o[i], dealer_fouled, of[i]) for i in range(len(o))])
    return TableResult(wins, d, o)
