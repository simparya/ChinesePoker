"""Experimental research entry point for the lower-overhead shortlist."""

from time import perf_counter

from .monte_carlo_optimizer import optimize
from .tradeoff_evaluator import shortlist


DEFAULT_SHORTLIST_SIZE = 96


def decide(layouts, mixture, rng, sampled, *, shortlist_size=DEFAULT_SHORTLIST_SIZE):
    """Select candidates and evaluate them on the referee's shared scenarios."""
    started = perf_counter()
    indices = shortlist(layouts, shortlist_size, columnwise_distances=True)
    decision = optimize(layouts.take(indices), mixture, rng, sampled=sampled)
    decision.seconds = perf_counter() - started
    return decision
