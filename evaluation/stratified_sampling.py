"""Development comparison of independent and stratified opponent policy draws."""

import argparse
from fractions import Fraction
from itertools import accumulate
import json
from math import ceil
from pathlib import Path
from statistics import mean, median
from time import monotonic

import numpy as np

from agents.monte_carlo_optimizer import optimize
from agents.opponent_simulator import DEFAULT_MIXTURE, arrange, validate_mixture
from evaluation.research import OPPONENT_MC_BUDGET, POPULATIONS, experiment_design, validate_experiment
from evaluation.research_experiments import DUPLICATE_HEAVY_MIN, measure, paired_outcome, summarize_downside
from game.deck import deal
from game.hand_ranking import load_rules, rank
from game.layout import enumerate_layouts


ARMS = ('iid', 'stratified')
SHIFTED_POPULATIONS = {'all_front': ('front',) * 3, 'all_middle': ('middle',) * 3}


def stratified_assignments(probabilities, slots, rng):
    """Round policy counts with a random offset, then shuffle the seat assignments."""
    # Exact quota boundaries retain integral quotas even at valid RNG endpoints.
    weights = [Fraction(str(probability)) for probability in probabilities]
    scale = slots / sum(weights)
    offset = Fraction(float(rng.random()))
    cumulative = [ceil(weight * scale - offset) for weight in accumulate(weights)]
    counts = np.diff(cumulative, prepend=0)
    return rng.permutation(np.repeat(np.arange(len(weights)), counts))


def paired_opponent_samples(dealer, rules, mixture, seed, budget, check_time):
    """Use the same hypothetical cards and per-seat policy RNG seeds in both arms."""
    names, probabilities = validate_mixture(mixture)
    cards_rng, iid_rng, stratified_rng, seat_rng = map(np.random.default_rng, seed.spawn(4))
    slots = 3 * budget
    assignments = (
        iid_rng.choice(len(names), size=slots, p=probabilities),
        stratified_assignments(probabilities, slots, stratified_rng),
    )
    samples = np.empty((2, budget, 3, 3), dtype=np.int64)
    for table in range(budget):
        check_time()
        for seat, hand in enumerate(deal(cards_rng, dealer)[1:]):
            offset = 3 * table + seat
            seat_seed = seat_rng.integers(0, 2**32)
            for arm, indices in enumerate(assignments):
                index = indices[offset]
                if arm == 1 and index == assignments[0][offset]:
                    samples[1, table, seat] = samples[0, table, seat]
                else:
                    rows = arrange(hand, names[index], rules, np.random.default_rng(seat_seed), OPPONENT_MC_BUDGET)
                    samples[arm, table, seat] = [rank(row, rules) for row in rows]
    counts = {
        arm: dict(zip(names, np.bincount(indices, minlength=len(names)).tolist(), strict=True))
        for arm, indices in zip(ARMS, assignments, strict=True)
    }
    return samples, counts


def compare_stratified_sampling(*, deals=12, budget=8, seed=9182, max_seconds=180, rules=None,
                                stress=False, duplicate_heavy=False):
    """Evaluate a research-only sampler with matched dealer hands and scenario budgets."""
    validate_experiment(deals, budget, seed, 'smoke', 'full', max_seconds)
    rules = rules or load_rules()
    started = monotonic()

    def check_time():
        if monotonic() - started >= max_seconds:
            raise TimeoutError('Stratified sampling experiment exceeded the runtime budget')

    population_policies = POPULATIONS | SHIFTED_POPULATIONS if stress else POPULATIONS
    minimum_copies = DUPLICATE_HEAVY_MIN if duplicate_heavy else 0
    records, outcomes = [], []
    deal_draws = 0
    for number, sequence in enumerate(np.random.SeedSequence(seed).spawn(deals), 1):
        actual_seed, hypothetical_seed, policy_seed = sequence.spawn(3)
        actual_rng = np.random.default_rng(actual_seed)
        while True:
            check_time()
            hands = deal(actual_rng)
            deal_draws += 1
            hand = hands[0]
            duplicate_copies = len(hand) - len({card % 52 for card in hand})
            if duplicate_copies >= minimum_copies:
                break
        layouts = enumerate_layouts(hand, rules)
        samples, counts = paired_opponent_samples(hand, rules, DEFAULT_MIXTURE, hypothetical_seed, budget, check_time)
        decisions = [optimize(layouts, DEFAULT_MIXTURE, np.random.default_rng(policy_seed), sampled=sample)
                     for sample in samples]
        check_time()
        populations = {
            name: [arrange(cards, policy, rules, actual_rng, OPPONENT_MC_BUDGET)
                   for cards, policy in zip(hands[1:], policies, strict=True)]
            for name, policies in population_policies.items()
        }
        iid, stratified = [measure(choice, hands, populations, rules, include_rows=True) for choice in decisions]
        outcomes.append(paired_outcome(number, duplicate_copies, iid, stratified))
        records.append({'deal': number, 'policy_counts': counts, 'iid': iid, 'stratified': stratified})
    check_time()

    expected_counts = {policy: 3 * budget * probability for policy, probability in DEFAULT_MIXTURE.items()}
    design = experiment_design(rules, deals, budget, seed)
    if stress:
        design.update(populations=list(population_policies),
                      opponent_policies={name: list(policies) for name, policies in population_policies.items()})
    report = {
        'purpose': 'development',
        'diagnostic': 'stratified_opponent_sampling',
        **design,
        'comparisons': records,
        'summary': {
            'different_partitions': sum(row['iid']['partition_id'] != row['stratified']['partition_id'] for row in records),
            'mean_absolute_policy_count_error': {
                arm: mean(abs(row['policy_counts'][arm][policy] - expected) for row in records
                          for policy, expected in expected_counts.items())
                for arm in ARMS
            },
            'realized_mean_rows_won': {
                arm: mean(wins for row in records for wins in row[arm]['realized_rows_won'].values()) for arm in ARMS
            },
            'realized_stratified_minus_iid': summarize_downside(outcomes),
        },
        'elapsed_seconds': monotonic() - started,
    }
    if stress or duplicate_heavy:
        latency = {}
        for arm in ARMS:
            seconds = [row[arm]['optimizer_seconds'] for row in records]
            latency[arm] = {'median': median(seconds), 'p95': float(np.quantile(seconds, .95))}
        report['stress'] = {
            'minimum_extra_face_copies': minimum_copies,
            'deal_draws': deal_draws,
            'optimizer_latency_seconds': latency,
        }
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--deals', type=int, default=12)
    parser.add_argument('--budget', type=int, default=8)
    parser.add_argument('--seed', type=int, default=9182)
    parser.add_argument('--max-seconds', type=int, default=180)
    parser.add_argument('--stress', action='store_true', help='also score all-front and all-middle opponents')
    parser.add_argument('--duplicate-heavy', action='store_true',
                        help='sample only dealer hands with at least two extra copies of identical faces')
    parser.add_argument('--output', type=Path, required=True)
    settings = vars(parser.parse_args())
    output = settings.pop('output')
    if output.exists() or output.is_symlink():
        parser.error('Choose a new report path')
    try:
        report = compare_stratified_sampling(**settings)
        with output.open('x', encoding='utf-8') as stream:
            json.dump(report, stream, indent=2, allow_nan=False)
            stream.write('\n')
    except (OSError, ValueError) as error:
        parser.exit(1, f'{error}\n')


if __name__ == '__main__':
    main()
