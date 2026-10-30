"""Smoothed mixture inference from permitted coarse row observations."""
import numpy as np
from game.hand_ranking import BASE, rank
from game.layout import enumerate_layouts
from game.deck import deal
from .opponent_simulator import POLICIES, arrange, validate_mixture
from .tradeoff_evaluator import recipe_index


class OpponentProfiler:
    def __init__(self, prior, smoothing=20., forgetting=1.):
        names, weights = validate_mixture(prior)
        if smoothing <= 0 or not 0 < forgetting <= 1:
            raise ValueError('Invalid smoothing or forgetting')
        self.names = names
        self.prior = weights * smoothing
        self.counts = self.prior.copy()
        self.forgetting = forgetting
        self.histograms = None
        self.observations = 0
        self.front_counts = np.ones(4)
        self.middle_counts = np.ones(10)
        self.back_counts = np.ones(10)
        self.concentration = []

    def calibrate(self, rules, seed=701, hands=12):
        rng = np.random.default_rng(seed)
        hist = np.ones((len(self.names),3,10))
        for _ in range(hands):
            hand = deal(rng)[0]
            for k, policy in enumerate(self.names):
                rows = arrange(hand, policy, rules, rng)
                for j, row in enumerate(rows):
                    hist[k,j,rank(row,rules)//BASE] += 1
        self.histograms = hist / hist.sum(axis=2,keepdims=True)

    def mixture(self):
        return dict(zip(self.names, (self.counts/self.counts.sum()).tolist()))

    def observe(self, strengths, rules, *, full_hand=None):
        strengths = np.asarray(strengths, dtype=np.int64)
        if strengths.shape != (3,) or np.any(strengths < 0):
            raise ValueError('Only permitted front/middle/back strength observations accepted')
        cats = strengths//BASE
        if full_hand is not None:
            layouts = enumerate_layouts(full_hand, rules)
            likelihood = []
            for name in self.names:
                if name in ('random','mc'):
                    likelihood.append(.1)
                else:
                    predicted = layouts.strengths[recipe_index(layouts,name)]
                    likelihood.append(float(np.exp(-np.abs(predicted-strengths).sum()/BASE)))
            likelihood = np.array(likelihood)
        else:
            if self.histograms is None:
                raise ValueError('Calibrate on independent hands before observing summaries')
            likelihood = np.prod(self.histograms[:,np.arange(3),cats],axis=1)
        posterior = (self.counts/self.counts.sum())*likelihood
        posterior /= posterior.sum()
        self.counts = self.prior + (self.counts-self.prior)*self.forgetting + posterior
        self.observations += 1
        self.front_counts[cats[0]] += 1
        self.middle_counts[cats[1]] += 1
        self.back_counts[cats[2]] += 1
        self.concentration.append(float(np.std(strengths/BASE/np.array([4,9,9]))))
        return self.mixture()
