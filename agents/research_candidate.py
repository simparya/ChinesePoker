"""Experimental research entry point backed by the current shortlist policy."""

from .monte_carlo_optimizer import optimize


def decide(layouts, mixture, rng, sampled):
    """Evaluate the baseline shortlist on the referee's shared scenarios."""
    return optimize(layouts, mixture, rng, sampled=sampled, prune=True)
