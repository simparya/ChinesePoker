from collections import defaultdict

import numpy as np
import pytest

from evaluation import stratified_sampling
from game.deck import deal
from game.hand_ranking import Rules


class Offset:
    def __init__(self, value):
        self.value = value

    def random(self):
        return self.value

    def permutation(self, assignments):
        return assignments[::-1]


@pytest.mark.parametrize('offset', [0, np.nextafter(1., 0.)], ids=['zero-offset', 'largest-offset'])
def test_stratified_assignments_keep_exact_integer_quotas_at_rng_boundaries(offset):
    indices = stratified_sampling.stratified_assignments(np.full(5, .2), 15, Offset(offset))
    assert np.bincount(indices).tolist() == [3, 3, 3, 3, 3]


def test_integral_quota_survives_uneven_neighboring_weights():
    probabilities = np.array([.11, .2, .09, .6])
    for offset in (np.nextafter(.65, 0), .65, np.nextafter(.65, 1)):
        indices = stratified_sampling.stratified_assignments(probabilities, 15, Offset(offset))
        assert np.bincount(indices)[1] == 3


def test_stratified_assignments_round_each_count_and_preserve_marginal_expectations():
    probabilities = np.array([.3, 0, .2, .5, 0])
    expected = 9 * probabilities
    counts = []
    for offset in (np.arange(100) + .5) / 100:
        indices = stratified_sampling.stratified_assignments(probabilities, 9, Offset(offset))
        draw = np.bincount(indices, minlength=len(probabilities))
        assert np.all(np.floor(expected) <= draw)
        assert np.all(draw <= np.ceil(expected))
        assert draw.sum() == 9
        counts.append(draw)
    assert np.mean(counts, axis=0) == pytest.approx(expected)


def test_paired_sampler_shares_physical_cards_and_policy_rng_by_seat(monkeypatch):
    dealer = deal(np.random.default_rng(37))[0]
    rules = Rules(five_of_a_kind='highest', duplicate_faces='forbid_within_row', equal_rows_legal=False)
    actual_arrange = stratified_sampling.arrange
    simulation_calls = defaultdict(list)

    def record(hand, policy, rules, rng, budget):
        simulation_calls[hand].append(rng.bit_generator.state)
        return actual_arrange(hand, policy, rules, rng, budget)

    monkeypatch.setattr(stratified_sampling, 'arrange', record)
    seed = 9182
    mixture = {'random': .3, 'front': .4, 'middle': .3}
    samples, counts = stratified_sampling.paired_opponent_samples(
        dealer, rules, mixture, np.random.SeedSequence(seed), 3, lambda: None,
    )

    card_seed = np.random.SeedSequence(seed).spawn(4)[0]
    card_rng = np.random.default_rng(card_seed)
    simulated = [deal(card_rng, dealer) for _ in range(3)]
    assert set(simulation_calls) == {hand for table in simulated for hand in table[1:]}
    assert all(len({card for hand in table for card in hand}) == 52 for table in simulated)
    assert all(calls.count(calls[0]) == len(calls) for calls in simulation_calls.values())
    assert any(len(calls) == 2 for calls in simulation_calls.values())
    assert samples.shape == (2, 3, 3, 3)
    assert all(sum(arm.values()) == 9 for arm in counts.values())


def test_single_policy_yields_identical_paired_strengths():
    dealer = deal(np.random.default_rng(37))[0]
    samples, counts = stratified_sampling.paired_opponent_samples(
        dealer, Rules(), {'random': 1, 'balanced': 0}, np.random.SeedSequence(1), 2, lambda: None,
    )
    assert np.array_equal(samples[0], samples[1])
    assert counts['iid'] == counts['stratified'] == {'random': 6, 'balanced': 0}


def test_development_comparison_repeats_and_pairs_realized_scores_by_deal():
    options = dict(deals=2, budget=2, seed=82001)
    reports = [stratified_sampling.compare_stratified_sampling(**options) for _ in range(2)]
    for report in reports:
        assert report['purpose'] == 'development'
        assert report['summary']['realized_stratified_minus_iid']['overall']['n'] == 2
        del report['elapsed_seconds']
        for row in report['comparisons']:
            for arm in stratified_sampling.ARMS:
                assert set(row[arm]['realized_rows_won']) == set(report['populations'])
                for population, rows in row[arm]['realized_wins_by_row'].items():
                    assert sum(rows) == row[arm]['realized_rows_won'][population]
                del row[arm]['optimizer_seconds']
    assert reports[0] == reports[1]


def test_shifted_populations_preserve_layout_choices_and_original_realized_scores():
    options = dict(deals=2, budget=2, seed=82001)
    baseline = stratified_sampling.compare_stratified_sampling(**options)
    stress = stratified_sampling.compare_stratified_sampling(**options, stress=True)

    assert stress['populations'] == baseline['populations'] + ['all_front', 'all_middle']
    assert stress['opponent_policies']['all_front'] == ['front'] * 3
    assert stress['opponent_policies']['all_middle'] == ['middle'] * 3
    assert stress['stress']['deal_draws'] == 2
    for arm in stratified_sampling.ARMS:
        latency = stress['stress']['optimizer_latency_seconds'][arm]
        assert 0 <= latency['median'] <= latency['p95']
    for original, extended in zip(baseline['comparisons'], stress['comparisons'], strict=True):
        assert original['policy_counts'] == extended['policy_counts']
        for arm in stratified_sampling.ARMS:
            assert original[arm]['partition_id'] == extended[arm]['partition_id']
            assert original[arm]['realized_rows_won'].items() <= extended[arm]['realized_rows_won'].items()
    paired = stress['summary']['realized_stratified_minus_iid']
    assert paired['overall']['n'] == 2
    assert paired['by_population']['all_middle']['n'] == 2


def test_duplicate_heavy_filter_keeps_legal_deals_and_counts_rejections(monkeypatch):
    dealt = []
    sampled = []
    real_samples = stratified_sampling.paired_opponent_samples

    def record_table(rng, dealer=None):
        table = deal(rng, dealer)
        if dealer is None:
            assert len({card for hand in table for card in hand}) == 52
            dealt.append(table[0])
        return table

    def record_samples(dealer, *args):
        sampled.append(dealer)
        return real_samples(dealer, *args)

    monkeypatch.setattr(stratified_sampling, 'deal', record_table)
    monkeypatch.setattr(stratified_sampling, 'paired_opponent_samples', record_samples)
    report = stratified_sampling.compare_stratified_sampling(deals=2, budget=2, seed=9182, duplicate_heavy=True)

    accepted = [hand for hand in dealt if len(hand) - len({card % 52 for card in hand}) >= 2]
    assert sampled == accepted
    assert len(sampled) == report['deals'] == 2
    assert report['stress']['deal_draws'] == len(dealt) > 2
    assert report['stress']['minimum_extra_face_copies'] == 2
    groups = report['summary']['realized_stratified_minus_iid']['by_duplicate_group']
    assert groups['duplicate_heavy']['n'] == 2
    assert groups['other']['n'] == 0


def test_duplicate_heavy_rejection_checks_the_deadline(monkeypatch):
    clocks = iter([0, 0, 1])
    monkeypatch.setattr(stratified_sampling, 'monotonic', lambda: next(clocks))
    monkeypatch.setattr(stratified_sampling, 'deal', lambda rng: [tuple(range(13))])
    with pytest.raises(TimeoutError, match='runtime budget'):
        stratified_sampling.compare_stratified_sampling(deals=2, budget=2, max_seconds=1, duplicate_heavy=True)
