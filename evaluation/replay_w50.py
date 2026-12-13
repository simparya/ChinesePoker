"""Replay both public W50 stress cohorts and check their discrete outcomes."""

import argparse
from hashlib import sha256
import json

from evaluation.stratified_sampling import ARMS, compare_stratified_sampling


def fingerprint(report):
    """Pin design and raw observations independently of timings and float summaries."""
    design = {key: value for key, value in report.items()
              if key not in ('comparisons', 'summary', 'elapsed_seconds', 'stress')}
    stress = report['stress']
    design['stress'] = {key: stress[key] for key in ('minimum_extra_face_copies', 'deal_draws')}
    observations = []
    for row in report['comparisons']:
        choices = [{key: row[arm][key] for key in (
            'candidates', 'partition_id', 'realized_rows_won', 'realized_wins_by_row'
        )} for arm in ARMS]
        observations.append([row['deal'], row['policy_counts'], *choices])
    payload = json.dumps([design, observations], sort_keys=True, allow_nan=False, separators=(',', ':'))
    return sha256(payload.encode()).hexdigest()


# Public development reports produced at d8c375921e3be441ea6d9ba6367e33c6a7fd5d2a.
COHORTS = (
    ('natural', 82001, 12, False, 'b1cc510fa45cb00e2d82b65678a286f417e057d22b1f3fe7d5b2a60ac949b153'),
    ('duplicate-heavy', 9182, 24, True, '6223fb6fd85ca964d2dc897d3da67a67d867937d1f2871385d646d13c14c79b7'),
)


def breakdown(report):
    """Omit one entire deal at a time, keeping all opponent populations paired."""
    totals = []
    for row in report['comparisons']:
        totals.append(sum(row['stratified']['realized_rows_won'][population]
                          - row['iid']['realized_rows_won'][population]
                          for population in report['populations']))
    total = sum(totals)
    denominator = (len(totals) - 1) * len(report['populations'])
    paired = report['summary']['realized_stratified_minus_iid']
    return {
        'realized_mean_rows_won': report['summary']['realized_mean_rows_won'],
        'by_row': paired['by_row'],
        'by_population': paired['by_population'],
        'leave_one_deal_out': [
            {'omitted_deal': row['deal'], 'mean_stratified_minus_iid': (total - delta) / denominator}
            for row, delta in zip(report['comparisons'], totals, strict=True)
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--breakdown', action='store_true',
                        help='include arm means, row and population deltas and leave-one-deal-out means')
    args = parser.parse_args()
    matched = True
    for name, seed, deals, targeted, expected in COHORTS:
        report = compare_stratified_sampling(seed=seed, deals=deals, budget=8, stress=True,
                                             duplicate_heavy=targeted)
        actual = fingerprint(report)
        result = {
            'development_cohort': name, 'matches_reference': actual == expected,
            'sha256': actual, 'expected_sha256': expected,
            'paired_stratified_minus_iid': report['summary']['realized_stratified_minus_iid']['overall'],
        }
        if args.breakdown:
            result['breakdown'] = breakdown(report)
        print(json.dumps(result, allow_nan=False), flush=True)
        matched &= actual == expected
    if not matched:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
