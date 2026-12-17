"""Central coordinator for six local numerical agents, not LLM processes."""
import numpy as np
from game.cards import validate_cards
from game.hand_ranking import Rules, load_rules
from .reward import verify_estimate
from .decision_guard import verified_decision
from .exhaustive_searcher import ExhaustiveSearcher
from .monte_carlo_optimizer import DEFAULT_BUDGET, optimize, validate_search
from .opponent_simulator import DEFAULT_MIXTURE, bounded_count
from .opponent_profiler import OpponentProfiler
from .tradeoff_evaluator import RECIPES, shortlist


class Orchestrator:
    def __init__(self, rules=None, mixture=None):
        self.rules = load_rules() if rules is None else rules
        if not isinstance(self.rules, Rules):
            raise ValueError('Expected game rules')
        self.searcher = ExhaustiveSearcher(self.rules)
        self.prior = DEFAULT_MIXTURE if mixture is None else mixture
        self.profiler = OpponentProfiler(self.prior)

    def decide(self, hand, seed=0, budget=DEFAULT_BUDGET, mixture=None, rng=None, adaptive=False, **options):
        if type(adaptive) is not bool:
            raise ValueError('Expected a boolean adaptive flag')
        assumed = (self.profiler.mixture() if adaptive else self.prior) if mixture is None else mixture
        budget, sample = validate_search(self.rules, assumed, budget, **options)
        if rng is None:
            bounded_count(seed, 'Decision seed', 0, 2**128 - 1)
            rng = np.random.default_rng(seed)
        original = validate_cards(hand, 13)
        layouts = self.searcher.search(original)
        count = len(layouts.ids)
        generated = []
        if sample is not None:
            options['sampled'] = sample.copy()
        else:
            # Adaptive searches may stop early. Retain only the actual final batch.
            options['_record_sample'] = generated.append
        decision = optimize(layouts, assumed, rng, budget, **options)
        checked = verified_decision(
            original, self.rules, decision, budget, legal_count=count,
            max_budget=options.get('max_budget') if sample is None else None,
            shortlist_size=options.get('shortlist_size', 96) if options.get('prune') else None)

        if sample is None:
            if len(generated) != 1:
                raise ValueError('Missing final scenario sample')
            sample = generated[0]
        return verify_estimate(original, self.rules, checked, sample)

    def shortlist(self, hand, limit=96):
        limit = bounded_count(limit, 'Shortlist size', len(RECIPES))
        layouts = self.searcher.search(hand)
        return layouts.take(shortlist(layouts, limit))

    def calibrate_profiler(self, seed=701, hands=12):
        self.profiler.calibrate(self.rules, seed, hands)

    def observe(self, permitted_strengths, full_hand=None):
        return self.profiler.observe(permitted_strengths, self.rules, full_hand=full_hand)

    def distill(self, frame, metadata, output='outputs'):
        from training.train_rules import train
        return train(frame, metadata, output)
