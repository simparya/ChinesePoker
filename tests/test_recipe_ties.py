"""Exact recipe ties use canonical partition order (outputs/rules/simple_rules.md)."""
from pathlib import Path

import numpy as np
import pytest

from agents.live_dealer import DealerObservation, play_dealer
from agents.tradeoff_evaluator import RECIPES, recipe_index
from game.hand_ranking import Rules
from game.layout import enumerate_layouts, valid


HAND = (46, 47, 12, 30, 34, 58, 66, 15, 48, 4, 85, 26, 98)


@pytest.fixture(scope='module')
def pool():
    return enumerate_layouts(HAND, Rules())


@pytest.mark.parametrize('difficulty', ['Medium', 'Hard'])
def test_dealer_resolves_exact_balanced_tie(pool, difficulty):
    # Both layouts have the same front and trade 23,625 rank units between
    # middle and back. Compare their exact totals in units of 1/(36 * BASE).
    front, middle, back = pool.strengths.T
    totals = 9 * front + 4 * (middle + back)
    assert pool.ids[totals == totals.max()].tolist() == [42603, 42726]

    observation = DealerObservation(HAND, Rules(), difficulty, 2)
    decision = play_dealer(observation, np.random.default_rng(1), Path.cwd())
    assert decision.fallback_reason is None
    assert valid(HAND, decision.layout, observation.rules)
    assert decision.layout == (
        (26, 30, 48), (4, 12, 15, 58, 66), (34, 46, 47, 85, 98)
    ), 'Exact balanced ties must select the lexicographically earliest physical partition'


@pytest.mark.parametrize('recipe', RECIPES)
def test_ties_use_partition_id_even_in_reordered_subset(pool, recipe):
    subset = pool.take(np.searchsorted(pool.ids, [20, 4, 9]))
    assert np.all(subset.strengths == subset.strengths[0])
    assert subset.ids[recipe_index(subset, recipe)] == 4, 'Input order must not break a recipe tie'


def test_nearby_balanced_scores_are_not_ties(pool):
    subset = pool.take(np.searchsorted(pool.ids, [5570, 7588]))
    # A tolerance-based tie check could discard the second layout's small lead.
    assert (subset.strengths @ (9, 4, 4)).tolist() == [14869605, 14869680]
    assert subset.ids[recipe_index(subset, 'balanced')] == 7588


def test_concentrated_breaks_equal_peaks_by_exact_sum_then_id(pool):
    subset = pool.take(np.searchsorted(pool.ids, [4, 212]))
    scaled = subset.strengths * (9, 4, 4)
    assert scaled.max(axis=1).tolist() == [9203625, 9203625]
    assert scaled.sum(axis=1).tolist() == [20313885, 20313885]
    assert subset.ids[recipe_index(subset, 'concentrated')] == 4
