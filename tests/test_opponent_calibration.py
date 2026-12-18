from itertools import cycle

import numpy as np
import pytest

from agents import opponent_profiler
from agents.opponent_simulator import DEFAULT_MIXTURE
from evaluation import opponent_calibration
from game.hand_ranking import BASE, Rules, rank


def test_joint_likelihood_distinguishes_identical_marginals_and_backs_off_for_unseen_triples(monkeypatch):
    rules = Rules()
    by_policy = {
        'front': [(1, 2, 4), (0, 1, 5)],
        'middle': [(1, 2, 5), (0, 1, 4)],
    }
    hands = cycle((0, 1))
    monkeypatch.setattr(opponent_profiler, 'deal', lambda rng: (next(hands),))
    monkeypatch.setattr(opponent_profiler, 'arrange', lambda hand, policy, rules, rng: by_policy[policy][hand])
    monkeypatch.setattr(opponent_profiler, 'rank', lambda row, rules: row * BASE)
    profiler = opponent_profiler.OpponentProfiler({'front': .5, 'middle': .5})
    profiler.calibrate(rules, hands=2, joint_prior_strength=2)

    seen = (1, 2, 4)
    baseline = profiler.category_likelihood(seen, use_joint=False)
    assert baseline[0] == baseline[1]
    assert profiler.category_likelihood(seen) == pytest.approx(baseline / 2 + [1 / 4, 0])
    unseen = (0, 2, 3)
    assert profiler.category_likelihood(unseen) == pytest.approx(profiler.category_likelihood(unseen, use_joint=False) / 2)
    assert profiler.joint_histograms.sum(axis=(1, 2, 3)) == pytest.approx([1, 1])
    assert profiler.observations == 0
    observed = [rank([0, 1, 4]), rank([8, 9, 12, 13, 16]), rank([20, 25, 30, 35, 36])]
    assert tuple(value // BASE for value in observed) == seen
    assert profiler.observe(observed, rules)['front'] > .5

    profiler.calibrate(rules, hands=2)
    assert profiler.joint_histograms is None
    assert profiler.category_likelihood(seen) == pytest.approx(baseline)


def test_joint_likelihood_with_no_samples_reproduces_the_prior():
    profiler = opponent_profiler.OpponentProfiler({'random': 1})
    profiler.calibrate(Rules(), hands=0, joint_prior_strength=20)
    assert profiler.category_likelihood((1, 2, 3)) == pytest.approx([.001])
    with pytest.raises(ValueError, match='three valid row categories'):
        profiler.category_likelihood((0, 1, 10))


def test_joint_observation_normalizes_subnormal_likelihoods():
    profiler = opponent_profiler.OpponentProfiler(DEFAULT_MIXTURE)
    rules = Rules()
    profiler.calibrate(rules, hands=2, joint_prior_strength=1e-320)
    assert np.all(profiler.category_likelihood((3, 8, 8)) < np.finfo(float).tiny)
    observed = [rank([0, 1, 2]), rank([4, 8, 12, 16, 20]), rank([24, 28, 32, 36, 40])]
    mixture = profiler.observe(observed, rules)
    assert all(np.isfinite(value) for value in mixture.values())
    assert sum(mixture.values()) == pytest.approx(1)


@pytest.mark.parametrize('strength', [0, float('nan'), float('inf')], ids=['zero', 'nan', 'infinite'])
def test_joint_calibration_requires_a_positive_finite_prior_strength(strength):
    profiler = opponent_profiler.OpponentProfiler({'random': 1})
    with pytest.raises(ValueError, match='finite and positive'):
        profiler.calibrate(Rules(), joint_prior_strength=strength)


def test_calibration_scores_multiclass_probabilities():
    likelihood = np.array([2., 1., 1.])
    log_loss, brier = opponent_calibration.classification_scores(likelihood, 0)
    assert log_loss == pytest.approx(np.log(2))
    assert brier == pytest.approx(.375)
    assert likelihood.tolist() == [2, 1, 1]


def test_log_loss_remains_finite_when_true_class_probability_underflows():
    likelihood = np.array([np.nextafter(0, 1), .9, .9, .9, .9])
    log_loss, brier = opponent_calibration.classification_scores(likelihood, 0)
    assert log_loss == pytest.approx(np.log(3.6) - np.log(likelihood[0]))
    assert brier == pytest.approx(1.25)


def test_calibration_repeats_independent_seeded_streams_and_pairs_by_hand(monkeypatch):
    seed = 82001
    expected = [np.random.default_rng(child).bit_generator.state for child in np.random.SeedSequence(seed).spawn(2)]
    draws = [[], []]

    def trace(draw, stage):
        def deal(rng):
            if len(draws[stage]) % 2 == 0:
                assert rng.bit_generator.state == expected[stage]
            hands = draw(rng)
            draws[stage].append(hands[0])
            return hands

        return deal

    monkeypatch.setattr(opponent_profiler, 'deal', trace(opponent_profiler.deal, 0))
    monkeypatch.setattr(opponent_calibration, 'deal', trace(opponent_calibration.deal, 1))
    reports = []
    for _ in range(2):
        report = opponent_calibration.compare_opponent_calibration(calibration_hands=2, validation_hands=2, seed=seed)
        for metric, result in report['joint_minus_marginal'].items():
            assert result['n'] == 2
            assert result['mean'] == pytest.approx(report['means']['joint'][metric] - report['means']['marginal'][metric])
        del report['fit_seconds'], report['elapsed_seconds']
        reports.append(report)

    assert set(draws[0]).isdisjoint(draws[1])
    assert reports[0] == reports[1]
