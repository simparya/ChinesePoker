"""Experimental research entry point backed by the current shortlist policy."""

from .monte_carlo_optimizer import optimize


DEFAULT_SHORTLIST_SIZE = 96


def decide(layouts, mixture, rng, sampled, *, shortlist_size=DEFAULT_SHORTLIST_SIZE):
    """Evaluate the baseline shortlist on the referee's shared scenarios."""
    return optimize(layouts, mixture, rng, sampled=sampled, prune=True, shortlist_size=shortlist_size)
