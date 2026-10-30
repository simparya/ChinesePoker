"""Four-player table environment (dealer + 3 opponents).

Policies only ever receive the LayoutSet of their *own* hand (plus their own RNG),
so a policy cannot see the dealer's or another opponent's hidden cards.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, Sequence

import numpy as np

from agents.exhaustive_searcher import ExhaustiveSearcher, LayoutSet
from .deck import deal, validate_physical
from .layout import Layout
from .rules_config import RulesConfig
from .scoring import TableResult, score_table


class Policy(Protocol):
    name: str

    def choose(self, ls: LayoutSet, rng: np.random.Generator) -> int:
        """Return the index (0..72071) of a legal layout of the hand in `ls`."""


@dataclass
class RoundRecord:
    hands: np.ndarray               # (4, 13); row 0 = dealer
    layouts: list[Layout]
    strengths: np.ndarray           # (4, 3)
    result: TableResult


class ChinesePokerEnv:
    def __init__(self, cfg: RulesConfig, seed: int | None = None):
        self.cfg = cfg
        self.searcher = ExhaustiveSearcher(cfg)
        self.rng = np.random.default_rng(seed)

    def deal(self) -> np.ndarray:
        hands = deal(self.rng, num_decks=self.cfg.num_decks)
        validate_physical(hands, self.cfg.num_decks)
        return hands

    def arrange(self, policy: Policy, hand: np.ndarray, rng: np.random.Generator) -> tuple[int, LayoutSet]:
        ls = self.searcher.search(hand)
        idx = policy.choose(ls, rng)
        if not ls.legal[idx]:
            raise RuntimeError(f"policy {policy.name} returned an illegal layout")
        return idx, ls

    def play_round(self, dealer: Policy, opponents: Sequence[Policy],
                   hands: np.ndarray | None = None) -> RoundRecord:
        hands = self.deal() if hands is None else hands
        layouts, strengths = [], []
        for pol, hand in zip([dealer, *opponents], hands):
            idx, ls = self.arrange(pol, hand, self.rng)
            layouts.append(ls.layout(idx))
            strengths.append(ls.strengths(idx))
        strengths = np.array(strengths)
        res = score_table(strengths[0], strengths[1:], self.cfg)
        return RoundRecord(hands, layouts, strengths, res)
