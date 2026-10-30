"""Agent 2 - Strategic trade-off evaluator.

Scores legal layouts with cheap proxies (per-row win probability against a generic
reference population, no card-removal conditioning) under several allocation
profiles and returns a diversity-aware shortlist: within each profile, layouts
whose (front, middle, back) category signature was already taken are skipped,
so the shortlist spans meaningfully different row-strength distributions.
"""
from __future__ import annotations

import numpy as np

from game.hand_ranking import strength_category
from .exhaustive_searcher import LayoutSet
from .opponent_simulator import RowReference

PROFILES = ("balanced", "concentrated", "front", "middle", "back")


class TradeoffEvaluator:
    def __init__(self, ref: RowReference, per_profile: int = 6):
        self.ref, self.per_profile = ref, per_profile

    def profile_scores(self, ls: LayoutSet) -> dict[str, np.ndarray]:
        pf, pm, pb = self.ref.layout_probs(ls)
        tot = pf + pm + pb
        return {
            "balanced": tot,
            "concentrated": np.maximum(np.maximum(pf, pm), pb) + 0.2 * tot,
            "front": 3 * pf + pm + pb,
            "middle": pf + 3 * pm + pb,
            "back": pf + pm + 3 * pb,
        }

    def shortlist(self, ls: LayoutSet) -> np.ndarray:
        ui = ls.unique_idx
        cats = np.stack([strength_category(ls.front[ui], ls.cfg), strength_category(ls.middle[ui], ls.cfg),
                         strength_category(ls.back[ui], ls.cfg)], axis=1)
        sig = cats[:, 0] * 100 + cats[:, 1] * 10 + cats[:, 2]
        chosen: list[int] = []
        for name, sc in self.profile_scores(ls).items():
            order = np.argsort(-sc[ui], kind="stable")
            seen, taken = set(), 0
            for j in order:
                if taken >= self.per_profile:
                    break
                # first pick per signature, plus the profile's top-2 regardless of signature
                if sig[j] in seen and taken >= 2:
                    continue
                seen.add(sig[j])
                chosen.append(int(ui[j]))
                taken += 1
        return np.unique(np.array(chosen))
