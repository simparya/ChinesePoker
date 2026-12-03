"""Experimental shortlist with a bounded fallback on close sampled scores."""

from time import perf_counter

from .monte_carlo_optimizer import optimize
from .tradeoff_evaluator import shortlist


DEFAULT_SHORTLIST_SIZE = 96


def decide(layouts, mixture, rng, sampled, *, shortlist_size=DEFAULT_SHORTLIST_SIZE, fallback=True):
    """Score the shortlist and review close decisions on the same scenarios."""
    started = perf_counter()
    indices = shortlist(layouts, shortlist_size, columnwise_distances=True)
    decision = optimize(layouts.take(indices), mixture, rng, sampled=sampled)
    if (fallback and sampled is not None and len(indices) < len(layouts.ids)
            and decision.expected_wins < 9):
        # One scored comparison changes the sample mean by 1 / number of tables.
        # Allow rounding in the empirical CDF scores used by the optimizer.
        if (not decision.runners
                or decision.expected_wins - decision.runners[0]['expected_wins'] <= 1 / decision.scenarios + 1e-12):
            decision = optimize(layouts, mixture, rng, sampled=sampled)
    decision.seconds = perf_counter() - started
    return decision
