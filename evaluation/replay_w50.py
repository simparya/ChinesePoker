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


def main():
    argparse.ArgumentParser(description=__doc__, allow_abbrev=False).parse_args()
    matched = True
    for name, seed, deals, targeted, expected in COHORTS:
        report = compare_stratified_sampling(seed=seed, deals=deals, budget=8, stress=True,
                                             duplicate_heavy=targeted)
        actual = fingerprint(report)
        print(json.dumps({
            'development_cohort': name, 'matches_reference': actual == expected,
            'sha256': actual, 'expected_sha256': expected,
            'paired_stratified_minus_iid': report['summary']['realized_stratified_minus_iid']['overall'],
        }, allow_nan=False), flush=True)
        matched &= actual == expected
    if not matched:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
