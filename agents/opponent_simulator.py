"""Policies receive only their own cards, rules and private RNG."""
import numpy as np
from game.deck import deal
from game.layout import enumerate_layouts
from game.hand_ranking import rank
from .tradeoff_evaluator import recipe_index

POLICIES = ('random', 'greedy', 'balanced', 'front', 'middle', 'mc')
DEFAULT_MIXTURE = {'random': .2, 'greedy': .2, 'balanced': .2, 'front': .2, 'middle': .2}


def validate_mixture(mixture):
    if not mixture or any(k not in POLICIES or not np.isfinite(v) or v < 0 for k, v in mixture.items()) or sum(mixture.values()) <= 0:
        raise ValueError('Invalid opponent mixture')
    names = list(mixture)
    weights = np.array(list(mixture.values()), dtype=float)
    return names, weights / weights.sum()


def arrange(hand, policy, rules, rng, mc_budget=4):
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


def scenarios(dealer_hand, rules, mixture, rng, budget, mc_budget=4):
    if budget < 1:
        raise ValueError('Positive scenario budget required')
    names, probs = validate_mixture(mixture)
    strengths = []
    for _ in range(budget):
        hands = deal(rng, dealer_hand)
        table = []
        for hand in hands[1:]:
            policy = str(rng.choice(names, p=probs))
            rows = arrange(hand, policy, rules, rng, mc_budget)
            table.append([rank(row, rules) for row in rows])
        strengths.append(table)
    return np.array(strengths, dtype=np.int64)
