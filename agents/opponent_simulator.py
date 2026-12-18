"""Policies receive only their own cards, rules and private RNG."""
from collections.abc import Mapping
from numbers import Integral, Real
import numpy as np
from game.deck import deal
from game.layout import enumerate_layouts
from game.hand_ranking import rank
from .tradeoff_evaluator import RECIPES, recipe_index

POLICIES = ('random', 'greedy', 'balanced', 'front', 'middle', 'mc')
DEFAULT_MIXTURE = {'random': .2, 'greedy': .2, 'balanced': .2, 'front': .2, 'middle': .2}


MAX_TABLES = 512  # Streamlit's largest expert workload.


def bounded_count(value, name, minimum=1, maximum=MAX_TABLES):
    if isinstance(value, bool) or not isinstance(value, Integral) or not minimum <= int(value) <= maximum:
        raise ValueError(f'{name} must be an integer from {minimum} to {maximum}')
    return int(value)


def validate_mixture(mixture):
    if (not isinstance(mixture, Mapping) or not mixture
            or any(k not in POLICIES or isinstance(v, bool) or not isinstance(v, Real) or v < 0
                   for k, v in mixture.items())):
        raise ValueError('Invalid opponent mixture')
    try:
        with np.errstate(over='ignore'):
            weights = np.array(list(mixture.values()), dtype=float)
            total = weights.sum()
    except OverflowError as error:
        raise ValueError('Invalid opponent mixture') from error
    if not np.isfinite(total) or total <= 0:
        raise ValueError('Invalid opponent mixture')
    return list(mixture), weights / total


def validate_workload(mixture, budget, mc_budget):
    budget = bounded_count(budget, 'Scenario budget')
    mc_budget = bounded_count(mc_budget, 'Opponent budget')
    names, weights = validate_mixture(mixture)
    # At most the maximum outer budget at the default four MC tables per seat.
    if mixture.get('mc', 0) > 0 and budget * mc_budget > MAX_TABLES * 4:
        raise ValueError('Nested opponent simulation exceeds budget')
    return names, weights


def arrange(hand, policy, rules, rng, mc_budget=4):
    bounded_count(mc_budget, 'Opponent budget')
    if not isinstance(policy, str) or policy not in POLICIES + RECIPES:
        raise ValueError('Unknown opponent policy')
    layouts = enumerate_layouts(hand, rules)
    if policy == 'random':
        index = int(rng.integers(len(layouts.ids)))
    elif policy == 'mc':
        from .monte_carlo_optimizer import optimize
        # No recursive MC opponents. Own-hand-only inference; no real dealer input.
        decision = optimize(layouts, {'random': .5, 'balanced': .5}, rng, mc_budget,
                            prune=True, shortlist_size=32)
        return decision.layout
    else:
        index = recipe_index(layouts, policy)
    return layouts.layout(index)


def scenarios(dealer_hand, rules, mixture, rng, budget, mc_budget=4, *, checkpoint=None):
    names, probs = validate_workload(mixture, budget, mc_budget)
    strengths = []
    for _ in range(budget):
        if checkpoint is not None:
            checkpoint()
        hands = deal(rng, dealer_hand)
        table = []
        for hand in hands[1:]:
            if checkpoint is not None:
                checkpoint()
            policy = str(rng.choice(names, p=probs))
            rows = arrange(hand, policy, rules, rng, mc_budget)
            table.append([rank(row, rules) for row in rows])
        strengths.append(table)
    return np.array(strengths, dtype=np.int64)
