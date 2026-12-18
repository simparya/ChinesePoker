"""Dealer inputs fail before enumeration, allocation or simulated draws."""
import numpy as np
import pytest

from rank_samples import WEAK, weak_sample

from agents.monte_carlo_optimizer import optimize, validate_sample
from agents.opponent_simulator import scenarios, validate_mixture, validate_workload
from agents.orchestrator import Orchestrator
from game.hand_ranking import BASE, Rules, rank
from game.layout import enumerate_layouts

HAND = (0, 52, 3, 8, 14, 22, 25, 32, 38, 44, 46, 49, 51)


@pytest.mark.parametrize('mixture', [
    {}, ['random'], {'unknown': 1}, {'random': '1'}, {'random': True}, {'random': -1},
    {'random': 0}, {'random': np.nan}, {'random': np.inf}, {'random': 10**400},
    {'random': 1e308, 'balanced': 1e308},
], ids=['empty', 'sequence', 'unknown', 'text', 'bool', 'negative', 'zero', 'nan', 'inf',
        'conversion-overflow', 'sum-overflow'])
def test_invalid_prior_cannot_fall_back_to_default(mixture):
    with pytest.raises(ValueError, match='mixture'):
        Orchestrator(Rules(), mixture)


@pytest.mark.parametrize('options', [
    {'mixture': {}}, {'budget': 0}, {'budget': True}, {'budget': 2.0}, {'budget': 513},
    {'budget': 4, 'max_budget': 3}, {'max_budget': 513}, {'opponent_mc_budget': 0},
    {'mixture': {'mc': 1}, 'max_budget': 512, 'opponent_mc_budget': 5},
    {'prune': 1}, {'adaptive': 1}, {'shortlist_size': 7}, {'shortlist_size': 513},
    {'seed': -1}, {'seed': True}, {'budget': 2, 'sampled': weak_sample(3)},
    {'sampled': np.zeros((2, 3))}, {'sampled': np.zeros((513, 3, 3), dtype=int)},
    {'sampled': np.full((2, 3, 3), np.nan)}, {'sampled': np.zeros((2, 3, 3), dtype=bool)},
    {'sampled': [[[0, 1, True]] * 3]}, {'sampled': np.full((2, 3, 3), -1)},
    {'sampled': [[[2 * BASE, 3 * BASE, 4 * BASE]] * 3]},
    {'sampled': [[[0, 2, 1]] * 3]}, {'sampled': [[[0, 1, 9 * BASE]] * 3]},
], ids=['empty-mixture', 'zero', 'bool', 'float', 'oversize', 'adaptive-smaller', 'adaptive-larger',
        'opponent-budget', 'nested-cost', 'prune-flag', 'adaptive-flag', 'shortlist-min', 'shortlist-max',
        'negative-seed', 'bool-seed', 'count-mismatch', 'shape', 'too-many-tables', 'nan', 'boolean-array',
        'mixed-boolean', 'negative-rank', 'front-two-pair', 'row-order', 'forbidden-five'])
def test_invalid_decision_settings_stop_before_search(options, monkeypatch):
    dealer = Orchestrator(Rules())
    monkeypatch.setattr(dealer.searcher, 'search', lambda hand: pytest.fail('unexpected enumeration'))
    with pytest.raises(ValueError):
        dealer.decide(HAND, **options)


def test_direct_calls_enforce_workload_bounds_and_preserve_normalization():
    names, probs = validate_mixture({'random': 0, 'balanced': 2})
    assert names == ['random', 'balanced'] and probs.tolist() == [0, 1]
    validate_workload({'mc': 1}, 512, 4)
    with pytest.raises(ValueError, match='Nested'):
        scenarios(HAND, Rules(), {'mc': 1}, np.random.default_rng(0), 512, mc_budget=5)
    with pytest.raises(ValueError, match='budget'):
        optimize(enumerate_layouts(HAND), {'random': 1}, np.random.default_rng(0), budget=513)


def test_configured_rank_bounds_and_frozen_samples():
    rules = Rules(five_of_a_kind='highest', equal_rows_legal=False)
    high = 9 * BASE + 14 * 15**4
    sample = np.tile([rank([0, 1, 2]), rank([4, 9, 14, 19, 20]), high], (2, 3, 1))
    sample.setflags(write=False)
    assert validate_sample(sample, rules) is sample
    with pytest.raises(ValueError, match='order'):
        validate_sample([[[1, 1, 2]] * 3], rules)
    with pytest.raises(ValueError, match='range'):
        validate_sample([[[1, 2, 10 * BASE]] * 3], rules)


def test_small_integer_samples_are_widened_and_missing_ranks_rejected():
    sample = weak_sample().astype(np.int32)
    widened = validate_sample(sample, Rules())
    assert widened.dtype == np.int64 and np.array_equal(widened, sample)
    with pytest.raises(ValueError):
        validate_sample(np.ma.masked_array(sample, mask=True), Rules())


@pytest.mark.parametrize('ranks', [[0, *WEAK[1:]], [1.2, 2, 3], [False, 1, 2], [1, 2, 10 * BASE], [1, 3, 2]])
def test_bad_observation_cannot_update_profile(ranks):
    dealer = Orchestrator(Rules())
    dealer.calibrate_profiler(hands=0)
    before = dealer.profiler.mixture()
    with pytest.raises(ValueError):
        dealer.observe(ranks)
    assert dealer.profiler.observations == 0
    assert dealer.profiler.mixture() == before


def test_profiler_rejects_an_unrepresentable_prior():
    from agents.opponent_profiler import OpponentProfiler
    from agents.opponent_simulator import DEFAULT_MIXTURE
    with pytest.raises(ValueError):
        OpponentProfiler(DEFAULT_MIXTURE, smoothing=5e-324)


def test_five_of_a_kind_needs_a_repeated_face():
    rules = Rules(five_of_a_kind='highest', duplicate_faces='forbid_within_row')
    with pytest.raises(ValueError):
        validate_sample([[[*WEAK[:2], 9 * BASE + 14 * 15**4]] * 3], rules)


@pytest.mark.parametrize('bad', [0, 1, 3 * BASE, 4 * BASE + 4 * 15**4, 8 * BASE + 14 * 15**4 + 1])
def test_impossible_packed_ranks_rejected_before_optimization(bad, monkeypatch):
    from agents import monte_carlo_optimizer as optimizer

    sample = np.full((2, 3, 3), bad, dtype=np.int64)
    if bad >= 4 * BASE:
        sample[:, :, 0] = rank((0, 5, 10))
    with pytest.raises(ValueError):
        validate_sample(sample, Rules())
    monkeypatch.setattr(optimizer, 'utilities', lambda *_: pytest.fail('unexpected arithmetic'))
    with pytest.raises(ValueError):
        optimize(enumerate_layouts(HAND), {'random': 1}, np.random.default_rng(8), sampled=sample)


def test_flush_with_two_physical_copies_obeys_duplicate_rule():
    flush = rank([0, 52, 4, 8, 12])
    sample = [[[WEAK[0], WEAK[1], flush]] * 3]
    assert validate_sample(sample, Rules()).tolist() == sample
    with pytest.raises(ValueError, match='Unattainable'):
        validate_sample(sample, Rules(duplicate_faces='forbid_within_row'))


def test_three_card_pair_cannot_be_reused_as_five_card_rank():
    pair = rank([0, 1, 4])
    with pytest.raises(ValueError, match='Unattainable'):
        validate_sample([[[pair, pair, pair]] * 3], Rules())
