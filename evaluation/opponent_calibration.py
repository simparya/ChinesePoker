"""Compare profiler likelihoods on independent simulated, policy-labeled hands."""

import argparse
import json
from pathlib import Path
from time import monotonic

import numpy as np

from agents.opponent_profiler import OpponentProfiler
from agents.opponent_simulator import DEFAULT_MIXTURE, arrange
from evaluation.metrics import interval
from evaluation.research import MAX_DEALS, MAX_SECONDS
from game.deck import deal
from game.hand_ranking import BASE, load_rules, rank


MODELS = ('marginal', 'joint')
METRICS = ('log_loss', 'brier')


def classification_scores(likelihood, label):
    # Validation draws one observation per label and uses uniform label priors.
    total = likelihood.sum()
    probabilities = likelihood / total
    log_loss = np.log(total) - np.log(likelihood[label])
    probabilities[label] -= 1
    return log_loss, probabilities @ probabilities


def compare_opponent_calibration(*, calibration_hands=48, validation_hands=48, seed=9182,
                                 joint_prior_strength=20.0, max_seconds=180, rules=None):
    if (any(type(n) is not int or not 2 <= n <= MAX_DEALS for n in (calibration_hands, validation_hands))
            or type(seed) is not int or not 0 <= seed < 2**32 or not 1 <= max_seconds <= MAX_SECONDS):
        raise ValueError('Calibration experiment outside supported bounds')
    if not np.isfinite(joint_prior_strength) or joint_prior_strength <= 0:
        raise ValueError('Joint prior strength must be finite and positive')
    rules = rules or load_rules()
    started = monotonic()

    def check_time():
        if monotonic() - started >= max_seconds:
            raise TimeoutError('Opponent calibration experiment exceeded the runtime budget')

    calibration_seed, validation_seed = np.random.SeedSequence(seed).spawn(2)
    profiler = OpponentProfiler(dict.fromkeys(DEFAULT_MIXTURE, 1))
    profiler.calibrate(rules, seed=calibration_seed, hands=calibration_hands,
                       joint_prior_strength=joint_prior_strength, check_time=check_time)
    check_time()
    fit_seconds = monotonic() - started
    validation_rng = np.random.default_rng(validation_seed)
    scores = np.empty((validation_hands, 2, len(profiler.names), 2))
    for index in range(validation_hands):
        check_time()
        hand = deal(validation_rng)[0]
        for label, policy in enumerate(profiler.names):
            categories = [rank(row, rules) // BASE for row in arrange(hand, policy, rules, validation_rng)]
            for model, use_joint in enumerate((False, True)):
                likelihood = profiler.category_likelihood(categories, use_joint=use_joint)
                scores[index, model, label] = classification_scores(likelihood, label)
    check_time()

    means = scores.mean(axis=0)
    # The different policy labels on a shared validation hand are correlated.
    differences = (scores[:, 1] - scores[:, 0]).mean(axis=1)
    return {
        'purpose': 'development',
        'seed': seed,
        'rules': rules.metadata(),
        'policies': profiler.names,
        'calibration_hands': calibration_hands,
        'validation_hands': validation_hands,
        'joint_prior_strength': joint_prior_strength,
        'means': {name: dict(zip(METRICS, means[model].mean(axis=0).tolist(), strict=True))
                  for model, name in enumerate(MODELS)},
        'by_policy': {
            policy: {name: dict(zip(METRICS, means[model, label].tolist(), strict=True))
                     for model, name in enumerate(MODELS)}
            for label, policy in enumerate(profiler.names)
        },
        'joint_minus_marginal': {metric: interval(differences[:, column]) for column, metric in enumerate(METRICS)},
        'fit_seconds': fit_seconds,
        'elapsed_seconds': monotonic() - started,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--calibration-hands', type=int, default=48)
    parser.add_argument('--validation-hands', type=int, default=48)
    parser.add_argument('--seed', type=int, default=9182)
    parser.add_argument('--joint-prior-strength', type=float, default=20.0)
    parser.add_argument('--max-seconds', type=int, default=180)
    parser.add_argument('--output', type=Path, required=True)
    settings = vars(parser.parse_args())
    output = settings.pop('output')
    if output.exists() or output.is_symlink():
        parser.error('Choose a new report path')
    try:
        report = compare_opponent_calibration(**settings)
        with output.open('x', encoding='utf-8') as stream:
            json.dump(report, stream, indent=2, allow_nan=False)
            stream.write('\n')
    except (OSError, ValueError) as error:
        parser.exit(1, f'{error}\n')


if __name__ == '__main__':
    main()
