"""Development diagnostics for full search and the experimental shortlist."""

import argparse
import json
from pathlib import Path
from statistics import mean
from time import monotonic

import numpy as np

from agents.monte_carlo_optimizer import optimize
from agents.opponent_simulator import DEFAULT_MIXTURE
from agents.research_candidate import DEFAULT_SHORTLIST_SIZE, decide
from agents.tradeoff_evaluator import RECIPES
from evaluation.research import MAX_BUDGET, MAX_DEALS, MAX_SECONDS, cases
from game.hand_ranking import load_rules
from game.layout import enumerate_layouts
from game.scoring import score_table


MAX_SWEEP_SIZES = 8
MAX_SHORTLIST_SIZE = 512


def measure(decision, hands, populations, rules):
    return {
        'partition_id': decision.partition_id,
        'sampled_expected_rows_won': decision.expected_wins,
        'candidates': decision.candidate_count,
        'optimizer_seconds': decision.seconds,
        'realized_rows_won': {
            population: score_table(hands, [decision.layout, *opponents], rules)['dealer_wins']
            for population, opponents in populations.items()
        },
    }


def summarize_size(records, size):
    pairs = [(row['full']['realized_rows_won'], row['shortlists'][size]) for row in records]
    return {
        'different_partitions': sum(not comparison['same_partition'] for _, comparison in pairs),
        'mean_sampled_regret': sum(comparison['sampled_regret'] for _, comparison in pairs) / len(pairs),
        'max_sampled_regret': max(comparison['sampled_regret'] for _, comparison in pairs),
        'mean_realized_delta_by_population': {
            population: sum(comparison['shortlist']['realized_rows_won'][population] - full[population]
                            for full, comparison in pairs) / len(pairs)
            for population in pairs[0][0]
        },
    }


def summarize_cost(measurements):
    return {
        'mean_candidates': mean(row['candidates'] for row in measurements),
        'mean_optimizer_seconds': mean(row['optimizer_seconds'] for row in measurements),
    }


def compare_shortlist(*, deals=8, budget=8, seed=9182, max_seconds=180, rules=None,
                      shortlist_sizes=None, fallback=False):
    """Compare policies on one shared legal layout set and one sample per deal."""
    if not (1 <= deals <= MAX_DEALS and 2 <= budget <= MAX_BUDGET and 0 <= seed < 2**32
            and 1 <= max_seconds <= MAX_SECONDS):
        raise ValueError('Experiment outside supported bounds')
    sizes = (DEFAULT_SHORTLIST_SIZE,) if shortlist_sizes is None else tuple(shortlist_sizes)
    if (not 1 <= len(sizes) <= MAX_SWEEP_SIZES
            or any(type(size) is not int or not len(RECIPES) <= size <= MAX_SHORTLIST_SIZE for size in sizes)
            or len(set(sizes)) != len(sizes)):
        raise ValueError(f'Choose 1–{MAX_SWEEP_SIZES} distinct shortlist sizes from '
                         f'{len(RECIPES)} to {MAX_SHORTLIST_SIZE}')

    def check_time():
        if monotonic() >= deadline:
            raise TimeoutError('Shortlist diagnostic exceeded the runtime budget')

    deadline = monotonic() + max_seconds
    rules = rules or load_rules()
    observations, tables = cases(rules, deals, budget, seed, check_time)
    records = []
    for (hand, ranks, policy_seed), (hands, populations) in zip(observations, tables, strict=True):
        check_time()
        layouts = enumerate_layouts(hand, rules)
        sampled = np.array(ranks, dtype=np.int64)
        sampled.setflags(write=False)
        full = optimize(layouts, DEFAULT_MIXTURE, np.random.default_rng(policy_seed), sampled=sampled)
        row = {'full': measure(full, hands, populations, rules), 'shortlists': {}}
        for size in sizes:
            check_time()
            candidate = decide(layouts, DEFAULT_MIXTURE, np.random.default_rng(policy_seed), sampled,
                               shortlist_size=size, fallback=fallback)
            row['shortlists'][str(size)] = {
                'same_partition': full.partition_id == candidate.partition_id,
                'sampled_regret': full.expected_wins - candidate.expected_wins,
                'shortlist': measure(candidate, hands, populations, rules),
            }
        records.append(row)
    check_time()

    report = {
        'purpose': 'development', 'rules': rules.metadata(), 'seed': seed, 'deals': deals, 'budget': budget,
        'comparisons': records,
    }
    if fallback:
        report['fallback_enabled'] = True
    if shortlist_sizes is None:
        size = str(DEFAULT_SHORTLIST_SIZE)
        report['summary'] = summarize_size(records, size)
        for row in records:
            row.update(row.pop('shortlists')[size])
        return report

    report['shortlist_sizes'] = list(sizes)
    report['summary'] = {
        'full': summarize_cost([row['full'] for row in records]),
        'by_shortlist_size': {
            str(size): {
                **summarize_size(records, str(size)),
                **summarize_cost([row['shortlists'][str(size)]['shortlist'] for row in records]),
            }
            for size in sizes
        },
    }
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--deals', type=int, default=8)
    parser.add_argument('--budget', type=int, default=8)
    parser.add_argument('--seed', type=int, default=9182)
    parser.add_argument('--max-seconds', type=int, default=180)
    parser.add_argument('--shortlist-sizes', type=int, nargs='+', metavar='SIZE',
                        help='compare several shortlist limits against the same full-search baseline')
    parser.add_argument('--fallback', action='store_true', help='recheck close shortlist scores with full search')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error('Choose a new report path')
    try:
        report = compare_shortlist(deals=args.deals, budget=args.budget, seed=args.seed,
                                   max_seconds=args.max_seconds, shortlist_sizes=args.shortlist_sizes,
                                   fallback=args.fallback)
        with args.output.open('x', encoding='utf-8') as stream:
            json.dump(report, stream, indent=2, allow_nan=False)
            stream.write('\n')
    except (OSError, ValueError) as error:
        parser.exit(1, f'{error}\n')


if __name__ == '__main__':
    main()
