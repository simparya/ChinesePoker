"""Development diagnostics for full search and the experimental shortlist."""

import argparse
import json
from pathlib import Path
from time import monotonic

import numpy as np

from agents.monte_carlo_optimizer import optimize
from agents.opponent_simulator import DEFAULT_MIXTURE
from agents.research_candidate import decide
from evaluation.research import MAX_BUDGET, MAX_DEALS, MAX_SECONDS, cases
from game.hand_ranking import load_rules
from game.layout import enumerate_layouts
from game.scoring import score_table


def compare_shortlist(*, deals=8, budget=8, seed=9182, max_seconds=180, rules=None):
    """Compare policies on one shared legal layout set and one sample per deal."""
    if not (1 <= deals <= MAX_DEALS and 2 <= budget <= MAX_BUDGET and 0 <= seed < 2**32
            and 1 <= max_seconds <= MAX_SECONDS):
        raise ValueError('Experiment outside supported bounds')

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
        decisions = {
            'full': optimize(layouts, DEFAULT_MIXTURE, np.random.default_rng(policy_seed), sampled=sampled),
            'shortlist': decide(layouts, DEFAULT_MIXTURE, np.random.default_rng(policy_seed), sampled),
        }
        record = {
            'same_partition': decisions['full'].partition_id == decisions['shortlist'].partition_id,
            'sampled_regret': decisions['full'].expected_wins - decisions['shortlist'].expected_wins,
        }
        for name, decision in decisions.items():
            record[name] = {
                'partition_id': decision.partition_id,
                'sampled_expected_rows_won': decision.expected_wins,
                'candidates': decision.candidate_count,
                'optimizer_seconds': decision.seconds,
                'realized_rows_won': {
                    population: score_table(hands, [decision.layout, *opponents], rules)['dealer_wins']
                    for population, opponents in populations.items()
                },
            }
        records.append(record)
    check_time()

    by_population = {
        population: sum(row['shortlist']['realized_rows_won'][population]
                        - row['full']['realized_rows_won'][population] for row in records) / deals
        for population in records[0]['full']['realized_rows_won']
    }
    return {
        'purpose': 'development', 'rules': rules.metadata(), 'seed': seed, 'deals': deals, 'budget': budget,
        'summary': {
            'different_partitions': sum(not row['same_partition'] for row in records),
            'mean_sampled_regret': sum(row['sampled_regret'] for row in records) / deals,
            'max_sampled_regret': max(row['sampled_regret'] for row in records),
            'mean_realized_delta_by_population': by_population,
        },
        'comparisons': records,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--deals', type=int, default=8)
    parser.add_argument('--budget', type=int, default=8)
    parser.add_argument('--seed', type=int, default=9182)
    parser.add_argument('--max-seconds', type=int, default=180)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error('Choose a new report path')
    try:
        report = compare_shortlist(deals=args.deals, budget=args.budget, seed=args.seed, max_seconds=args.max_seconds)
        with args.output.open('x', encoding='utf-8') as stream:
            json.dump(report, stream, indent=2, allow_nan=False)
            stream.write('\n')
    except (OSError, ValueError) as error:
        parser.exit(1, f'{error}\n')


if __name__ == '__main__':
    main()
