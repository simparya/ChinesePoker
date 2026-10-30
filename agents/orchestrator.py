"""Central coordinator for six local numerical agents, not LLM processes."""
import numpy as np
from game.hand_ranking import load_rules
from .exhaustive_searcher import ExhaustiveSearcher
from .monte_carlo_optimizer import optimize
from .opponent_simulator import DEFAULT_MIXTURE
from .opponent_profiler import OpponentProfiler
from .tradeoff_evaluator import shortlist


class Orchestrator:
    def __init__(self, rules=None, mixture=None):
        self.rules = rules or load_rules()
        self.searcher = ExhaustiveSearcher(self.rules)
        self.prior = mixture or DEFAULT_MIXTURE
        self.profiler = OpponentProfiler(self.prior)

    def decide(self, hand, seed=0, budget=16, mixture=None, rng=None, adaptive=False, **options):
        assumed = mixture or (self.profiler.mixture() if adaptive else self.prior)
        return optimize(self.searcher.search(hand), assumed,
                        rng if rng is not None else np.random.default_rng(seed), budget, **options)

    def shortlist(self, hand, limit=96):
        layouts = self.searcher.search(hand)
        return layouts.take(shortlist(layouts, limit))

    def calibrate_profiler(self, seed=701, hands=12):
        self.profiler.calibrate(self.rules, seed, hands)

    def observe(self, permitted_strengths, full_hand=None):
        return self.profiler.observe(permitted_strengths, self.rules, full_hand=full_hand)

    def distill(self, frame, metadata, output='outputs'):
        from training.train_rules import train
        return train(frame, metadata, output)
