"""Recount sampled wins from cards, without optimizer ranks or utility functions."""
from math import isclose

import numpy as np

from game.hand_ranking import rank
from game.layout import valid


class FouledProposal(ValueError):
    """An illegal layout has no estimate and may be replaced before play."""


class RewardMismatch(ValueError):
    """A scoring contradiction must stop play, even if recovery time remains."""


def sampled_wins(hand, rules, rows, sample):
    if not valid(hand, rows, rules):
        raise FouledProposal('Cannot estimate a fouled layout')
    strengths = [rank(row, rules) for row in rows]
    # Each table contains three opponents. Equality is a dealer win.
    return np.less_equal(sample, strengths)


def verify_estimate(hand, rules, decision, sample):
    try:
        return _verify_estimate(hand, rules, decision, sample)
    except (FouledProposal, RewardMismatch):
        raise
    except (TypeError, ValueError, ArithmeticError, AttributeError, LookupError):
        raise RewardMismatch('Malformed sampled reward') from None


def _verify_estimate(hand, rules, decision, sample):
    wins = sampled_wins(hand, rules, decision.layout, sample)
    rates = wins.mean(axis=(0, 1))
    if (decision.scenarios != len(sample)
            or tuple(wins.sum(axis=(1, 2))) != decision.table_wins
            or not isclose(decision.expected_wins, wins.sum() / len(sample), rel_tol=0, abs_tol=1e-12)
            or len(decision.per_row) != 3
            or any(not isclose(a, b, rel_tol=0, abs_tol=1e-12)
                   for a, b in zip(decision.per_row, rates))):
        raise RewardMismatch('Inconsistent sampled reward')
    for alternative in decision.runners:
        other = sampled_wins(hand, rules, alternative['layout'], sample)
        if not isclose(alternative['expected_wins'], other.sum() / len(sample),
                       rel_tol=0, abs_tol=1e-12):
            raise RewardMismatch('Inconsistent alternative reward')
    return decision
