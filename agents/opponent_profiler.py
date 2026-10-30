"""Agent 4 - Opponent profiler.

Represents one opponent seat as a probability mixture over the known policies and
updates it from what the dealer may legally observe:

* full-hand mode: after showdown all 13 cards of a layout are visible, so the hand
  is known and we can ask "which policies would have chosen this layout?"
  Deterministic policies get likelihood (1-eps) if they reproduce the observed
  strength triple else eps/n; random-legal gets 1/n (n = distinct legal layouts).
* feature mode (fallback when only row categories are observed): likelihood of
  the observed (front, middle, back) category triple under each policy's pooled
  category histogram, Laplace-smoothed.

Smoothing: eps-mixing in likelihoods, a Dirichlet prior (`prior_strength`
pseudo-observations), exponential forgetting (`decay`) so strategy shifts can be
tracked, and a probability floor so no policy is ever ruled out completely.
"""
from __future__ import annotations

import numpy as np

from game.hand_ranking import strength_category
from .exhaustive_searcher import ExhaustiveSearcher
from .opponent_simulator import TRAIN_POLICIES


class OpponentProfiler:
    def __init__(self, factory, policies=TRAIN_POLICIES, eps: float = 0.1, prior_strength: float = 2.0,
                 decay: float = 0.95, floor: float = 0.02, mode: str = "full_hand"):
        self.factory, self.policies = factory, tuple(policies)
        self.eps, self.prior_strength, self.decay, self.floor = eps, prior_strength, decay, floor
        self.mode = mode
        self.searcher = ExhaustiveSearcher(factory.cfg)
        self.loglik = np.zeros(len(self.policies))
        self.n_obs = 0.0
        self._hist = None
        self.history: list[dict] = []

    # ---------------------------------------------------------------- likelihoods
    def _full_hand_lik(self, layout_cards, strengths) -> np.ndarray:
        ls = self.searcher.search(np.array(sorted(layout_cards)))
        n = len(ls.unique_idx)
        rng = np.random.default_rng(0)
        lik = np.empty(len(self.policies))
        for k, name in enumerate(self.policies):
            if name == "random":
                lik[k] = 1.0 / n
                continue
            pred = ls.strengths(self.factory.policy(name).choose(ls, rng))
            match = np.array_equal(pred, strengths)
            lik[k] = (1 - self.eps) * match + self.eps / n
        return lik

    def _category_hist(self):
        if self._hist is None:
            cfg = self.factory.cfg
            self._hist = []
            for name in self.policies:
                s = self.factory.pool(name).strengths
                c = strength_category(s, cfg)
                key = c[:, 0] * 100 + c[:, 1] * 10 + c[:, 2]
                self._hist.append(np.bincount(key, minlength=1000) + 1.0)  # Laplace
            self._hist = [h / h.sum() for h in self._hist]
        return self._hist

    def _feature_lik(self, strengths) -> np.ndarray:
        c = strength_category(np.asarray(strengths), self.factory.cfg)
        key = int(c[0] * 100 + c[1] * 10 + c[2])
        return np.array([h[key] for h in self._category_hist()])

    # ---------------------------------------------------------------- update / output
    def observe(self, strengths, layout_cards=None) -> None:
        if self.mode == "full_hand" and layout_cards is not None:
            lik = self._full_hand_lik(layout_cards, np.asarray(strengths))
        else:
            lik = self._feature_lik(strengths)
        self.loglik = self.decay * self.loglik + np.log(lik)
        self.n_obs = self.decay * self.n_obs + 1

    def posterior(self) -> dict[str, float]:
        k = len(self.policies)
        # Dirichlet-style shrinkage: blend the likelihood posterior with the uniform prior
        lp = self.loglik - self.loglik.max()
        post = np.exp(lp) / np.exp(lp).sum()
        w = self.n_obs / (self.n_obs + self.prior_strength)
        p = w * post + (1 - w) / k
        p = np.maximum(p, self.floor)
        p /= p.sum()
        return dict(zip(self.policies, p.tolist()))
