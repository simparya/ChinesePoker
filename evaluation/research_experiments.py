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
from evaluation.metrics import interval
from evaluation.research import MAX_BUDGET, MAX_DEALS, MAX_SECONDS, cases
from game.hand_ranking import load_rules
from game.layout import enumerate_layouts
from game.scoring import score_table


MAX_SWEEP_SIZES = 8
MAX_SHORTLIST_SIZE = 512
ROW_NAMES = ('front', 'middle', 'back')
DUPLICATE_HEAVY_MIN = 2


def measure(decision, hands, populations, rules, *, include_rows=False):
    scores = {population: score_table(hands, [decision.layout, *opponents], rules)
              for population, opponents in populations.items()}
    report = {
        'partition_id': decision.partition_id,
        'sampled_expected_rows_won': decision.expected_wins,
        'candidates': decision.candidate_count,
        'optimizer_seconds': decision.seconds,
        'realized_rows_won': {population: score['dealer_wins'] for population, score in scores.items()},
    }
    if include_rows:
        report['realized_wins_by_row'] = {population: score['per_row_wins'] for population, score in scores.items()}
    return report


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


def paired_outcome(deal, duplicate_copies, unguarded, guarded):
    deltas = {}
    for population, wins in unguarded['realized_rows_won'].items():
        before = unguarded['realized_wins_by_row'][population]
        after = guarded['realized_wins_by_row'][population]
        differences = [candidate - reference for reference, candidate in zip(before, after, strict=True)]
        deltas[population] = {
            'total': guarded['realized_rows_won'][population] - wins,
            **dict(zip(ROW_NAMES, differences, strict=True)),
        }
    return {'deal': deal, 'duplicate_face_copies': duplicate_copies, 'by_population': deltas}


def summarize_paired(values):
    return {
        **interval(values),
        'deals_lost_rows': sum(value < 0 for value in values),
        'deals_gained_rows': sum(value > 0 for value in values),
        'worst_delta': min(values, default=None),
    }


def summarize_downside(comparisons):
    totals = [mean(values['total'] for values in row['by_population'].values()) for row in comparisons]
    groups = {'duplicate_heavy': [], 'other': []}
    for row, total in zip(comparisons, totals, strict=True):
        group = 'duplicate_heavy' if row['duplicate_face_copies'] >= DUPLICATE_HEAVY_MIN else 'other'
        groups[group].append(total)
    examples = [
        {'deal': row['deal'], 'duplicate_face_copies': row['duplicate_face_copies'], 'population': population,
         'delta': delta}
        for row in comparisons for population, delta in row['by_population'].items()
    ]
    return {
        'overall': summarize_paired(totals),
        'by_population': {
            population: summarize_paired([row['by_population'][population]['total'] for row in comparisons])
            for population in comparisons[0]['by_population']
        },
        'by_duplicate_group': {group: summarize_paired(values) for group, values in groups.items()},
        'by_row': {
            name: summarize_paired([mean(values[name] for values in row['by_population'].values())
                                    for row in comparisons])
            for name in ROW_NAMES
        },
        'worst_example': min(examples, key=lambda example: example['delta']['total']),
        'best_example': max(examples, key=lambda example: example['delta']['total']),
        'comparisons': comparisons,
    }


def compare_shortlist(*, deals=8, budget=8, seed=9182, max_seconds=180, rules=None,
                      shortlist_sizes=None, fallback=False, downside=False):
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
    paired = {str(size): [] for size in sizes} if downside else {}
    for deal, ((hand, ranks, policy_seed), (hands, populations)) in enumerate(
            zip(observations, tables, strict=True), 1):
        check_time()
        layouts = enumerate_layouts(hand, rules)
        sampled = np.array(ranks, dtype=np.int64)
        sampled.setflags(write=False)
        full = optimize(layouts, DEFAULT_MIXTURE, np.random.default_rng(policy_seed), sampled=sampled)
        decisions = {}
        for size in sizes:
            decisions[size] = {}
            for guarded in (False, True) if downside else (fallback,):
                check_time()
                decisions[size][guarded] = decide(
                    layouts, DEFAULT_MIXTURE, np.random.default_rng(policy_seed), sampled,
                    shortlist_size=size, fallback=guarded,
                )

        duplicate_copies = len(hand) - len({card % 52 for card in hand}) if downside else 0
        row = {'full': measure(full, hands, populations, rules), 'shortlists': {}}
        for size, policies in decisions.items():
            check_time()
            measured = {guarded: measure(choice, hands, populations, rules, include_rows=downside)
                        for guarded, choice in policies.items()}
            candidate = policies[fallback]
            row['shortlists'][str(size)] = {
                'same_partition': full.partition_id == candidate.partition_id,
                'sampled_regret': full.expected_wins - candidate.expected_wins,
                'shortlist': measured[fallback],
            }
            if downside:
                paired[str(size)].append(paired_outcome(deal, duplicate_copies, measured[False], measured[True]))
        records.append(row)
    check_time()

    report = {
        'purpose': 'development', 'rules': rules.metadata(), 'seed': seed, 'deals': deals, 'budget': budget,
        'comparisons': records,
    }
    if downside:
        report['downside'] = {
            'candidate': 'shortlist_with_fallback',
            'reference': 'shortlist_without_fallback',
            'duplicate_heavy_min_extra_copies': DUPLICATE_HEAVY_MIN,
            'by_shortlist_size': {size: summarize_downside(values) for size, values in paired.items()},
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
    parser.add_argument('--downside', action='store_true', help='compare both shortlist policies on realized outcomes')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error('Choose a new report path')
    try:
        report = compare_shortlist(deals=args.deals, budget=args.budget, seed=args.seed,
                                   max_seconds=args.max_seconds, shortlist_sizes=args.shortlist_sizes,
                                   fallback=args.fallback, downside=args.downside)
        with args.output.open('x', encoding='utf-8') as stream:
            json.dump(report, stream, indent=2, allow_nan=False)
            stream.write('\n')
    except (OSError, ValueError) as error:
        parser.exit(1, f'{error}\n')


if __name__ == '__main__':
    main()
