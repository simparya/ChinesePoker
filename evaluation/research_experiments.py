"""Development diagnostics for full search, Monte Carlo stability and the shortlist."""

import argparse
import json
from pathlib import Path
from statistics import mean
from time import monotonic

import numpy as np

from agents.monte_carlo_optimizer import optimize
from agents.opponent_simulator import DEFAULT_MIXTURE, scenarios
from agents.research_candidate import DEFAULT_SHORTLIST_SIZE, decide
from agents.tradeoff_evaluator import RECIPES
from evaluation.metrics import interval
from evaluation.research import MAX_BUDGET, MAX_DEALS, MAX_SECONDS, cases, experiment_design, validate_experiment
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


def paired_outcome(deal, duplicate_copies, reference, candidate):
    deltas = {}
    for population, wins in reference['realized_rows_won'].items():
        before = reference['realized_wins_by_row'][population]
        after = candidate['realized_wins_by_row'][population]
        differences = [new - old for old, new in zip(before, after, strict=True)]
        deltas[population] = {
            'total': candidate['realized_rows_won'][population] - wins,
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


def probe_tradeoff(before, after, sample):
    """Score two fixed layouts on shared probe tables, in B-minus-A row wins."""
    table_deltas = (after >= sample).sum(axis=1) - (before >= sample).sum(axis=1)
    counts = table_deltas.sum(axis=0)
    front_middle, back = counts[:2].sum(), counts[2]
    tradeoff = None
    if front_middle * back < 0:
        net = abs(front_middle) - abs(back)
        tradeoff = {
            'stronger_front_middle': 'sample_b' if front_middle > 0 else 'sample_a',
            'net': 'gain' if net > 0 else 'loss' if net < 0 else 'tie',
        }
    return {
        'delta_by_row': dict(zip(ROW_NAMES, (counts / len(sample)).tolist(), strict=True)),
        'paired': interval(table_deltas.sum(axis=1)),
        'front_middle_tradeoff': tradeoff,
    }


def summarize_probes(probes):
    tradeoffs = [probe['front_middle_tradeoff'] for probe in probes if probe['front_middle_tradeoff'] is not None]
    return {
        'overall': summarize_paired([probe['paired']['mean'] for probe in probes]),
        'by_row': {name: summarize_paired([probe['delta_by_row'][name] for probe in probes]) for name in ROW_NAMES},
        'front_middle_tradeoffs': {
            outcome: sum(tradeoff['net'] == outcome for tradeoff in tradeoffs) for outcome in ('gain', 'tie', 'loss')
        },
    }


def compare_sample_stability(*, deals=8, budget=8, seed=9182, max_seconds=180, rules=None, probe_budget=None):
    """Compare two full-search decisions made from independent, equal-budget samples."""
    validate_experiment(deals, budget, seed, 'smoke', 'full', max_seconds)
    if probe_budget is not None and (type(probe_budget) is not int or not 2 <= probe_budget <= MAX_BUDGET):
        raise ValueError(f'Probe budget must be an integer from 2 to {MAX_BUDGET}')
    started = monotonic()

    def check_time():
        if monotonic() - started >= max_seconds:
            raise TimeoutError('Sample stability diagnostic exceeded the runtime budget')

    rules = rules or load_rules()
    observations, tables = cases(rules, deals, budget, seed, check_time)
    records, outcomes = [], []
    for index, ((hand, ranks, policy_seed), (hands, populations)) in enumerate(
            zip(observations, tables, strict=True)):
        check_time()
        layouts = enumerate_layouts(hand, rules)
        # cases() uses child streams 0 through 2 of each deal.
        resample_seed = np.random.SeedSequence(seed, spawn_key=(index, 3))
        samples = (
            np.asarray(ranks, dtype=np.int64),
            scenarios(hand, rules, DEFAULT_MIXTURE, np.random.default_rng(resample_seed), budget),
        )
        decisions = []
        for sample in samples:
            check_time()
            decisions.append(optimize(layouts, DEFAULT_MIXTURE, np.random.default_rng(policy_seed), sampled=sample))
        first, second = decisions
        before, after = layouts.strengths[np.searchsorted(layouts.ids, [first.partition_id, second.partition_id])]
        deltas = [
            (np.count_nonzero(after >= sample, axis=(0, 1)) -
             np.count_nonzero(before >= sample, axis=(0, 1)))
            for sample in samples
        ]
        record = {
            'deal': index + 1,
            'same_partition': first.partition_id == second.partition_id,
            'same_row_strengths': bool(np.array_equal(before, after)),
            'strict_reversal': bool(deltas[0].sum() < 0 < deltas[1].sum()),
            'sample_a_delta_by_row': dict(zip(ROW_NAMES, (deltas[0] / budget).tolist(), strict=True)),
            'sample_b_delta_by_row': dict(zip(ROW_NAMES, (deltas[1] / budget).tolist(), strict=True)),
        }
        if probe_budget is not None:
            check_time()
            probe_seed = np.random.SeedSequence(seed, spawn_key=(index, 4))
            probe = scenarios(hand, rules, DEFAULT_MIXTURE, np.random.default_rng(probe_seed), probe_budget)
            record['probe'] = probe_tradeoff(before, after, probe)
        a, b = [measure(choice, hands, populations, rules, include_rows=True) for choice in decisions]
        outcomes.append(paired_outcome(index + 1, len(hand) - len({card % 52 for card in hand}), a, b))
        record.update(sample_a=a, sample_b=b)
        records.append(record)
    check_time()
    report = {
        'purpose': 'development',
        'diagnostic': 'full_search_sample_stability',
        **experiment_design(rules, deals, budget, seed),
        'comparisons': records,
        'summary': {
            'different_partitions': sum(not record['same_partition'] for record in records),
            'different_row_strengths': sum(not record['same_row_strengths'] for record in records),
            'strict_reversals': sum(record['strict_reversal'] for record in records),
            'realized_b_minus_a': summarize_downside(outcomes),
        },
        'elapsed_seconds': monotonic() - started,
    }
    if probe_budget is not None:
        report['probe_budget'] = probe_budget
        report['summary']['probe'] = summarize_probes([record['probe'] for record in records])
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
    parser.add_argument('--resampling', action='store_true',
                        help='compare full search across independent equal-budget Monte Carlo samples')
    parser.add_argument('--probe-budget', type=int, metavar='TABLES',
                        help='score the fixed resampling choices on this many independent tables per deal')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error('Choose a new report path')
    if args.resampling and (args.shortlist_sizes is not None or args.fallback or args.downside):
        parser.error('--resampling cannot be combined with shortlist options')
    if args.probe_budget is not None and not args.resampling:
        parser.error('--probe-budget requires --resampling')
    try:
        settings = dict(deals=args.deals, budget=args.budget, seed=args.seed, max_seconds=args.max_seconds)
        if args.resampling:
            report = compare_sample_stability(**settings, probe_budget=args.probe_budget)
        else:
            report = compare_shortlist(**settings, shortlist_sizes=args.shortlist_sizes,
                                       fallback=args.fallback, downside=args.downside)
        with args.output.open('x', encoding='utf-8') as stream:
            json.dump(report, stream, indent=2, allow_nan=False)
            stream.write('\n')
    except (OSError, ValueError) as error:
        parser.exit(1, f'{error}\n')


if __name__ == '__main__':
    main()
