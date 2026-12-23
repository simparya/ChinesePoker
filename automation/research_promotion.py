"""Advisory gate for a preregistered paired evaluation. This module changes no policy."""

import argparse
from datetime import date
import json
from math import fsum, isclose, isfinite
from pathlib import Path
import re

from game.hand_ranking import Rules
from .state_manager import StateManager
from .research_identity import REGISTRATION_FIELDS, verify_artifact, verify_design

REVIEW_FIELDS = ('independent_review', 'checks_passed', 'no_hidden_information')


def number(value, low, high):
    return type(value) in (float, int) and low <= value <= high and isfinite(value)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def paired_interval(summary, deals):
    require(isinstance(summary, dict) and {'n', 'mean', 'low', 'high', 'confidence'} <= summary.keys(),
            'Paired interval is missing required fields')
    require(type(summary['n']) is int and summary['n'] == deals and summary['confidence'] == 0.95,
            'Paired interval must use 95% confidence and one observation per deal')
    mean, low, high = (summary[key] for key in ('mean', 'low', 'high'))
    require(number(mean, -9, 9) and number(low, -100, 100) and number(high, -100, 100)
            and low <= mean <= high, 'Paired interval or mean is invalid')
    return mean, low


def validate_paired_evidence(report):
    """Reconcile the paired mean without averaging confidence bounds."""
    deals = report['deals']
    mean, low = paired_interval(report.get('paired'), deals)
    populations = report.get('by_population')
    require(isinstance(populations, dict) and populations and set(populations) == set(report['populations']),
            'Missing or unexpected frozen population evidence')
    intervals = {name: paired_interval(populations[name], deals) for name in report['populations']}
    # The referee scores every population on every deal. Only summation order differs.
    expected = fsum(value for value, _ in intervals.values()) / len(intervals)
    require(isclose(mean, expected, rel_tol=0, abs_tol=1e-12),
            'Paired mean disagrees with the average of the registered population means')
    scores = report.get('policies')
    require(isinstance(scores, dict) and isinstance(scores.get('champion'), dict)
            and isinstance(scores.get('challenger'), dict), 'Expected champion and challenger policy records')
    champion = scores['champion'].get('mean_rows_won')
    challenger = scores['challenger'].get('mean_rows_won')
    require(number(champion, 0, 9) and number(challenger, 0, 9),
            'Both policies must report valid mean rows won')
    require(isclose(mean, challenger - champion, rel_tol=0, abs_tol=1e-12),
            'Paired mean disagrees with the difference between policy means')
    return mean, low, intervals


def validate_research_week(week):
    match = re.fullmatch(r'([0-9]{4})-([0-9]{2})', week)
    require(match, 'Research week must use YYYY-WW')
    date.fromisocalendar(int(match[1]), int(match[2]), 1)


def check_registration(report, registration):
    require(type(report['version']) is int and type(registration['version']) is int
            and report['version'] == registration['version'] in (1, 2) and report['purpose'] == 'heldout',
            'Only a registered held-out evaluation can qualify')
    require(all(report[key] == registration[key] for key in REGISTRATION_FIELDS),
            'Report does not match registered revisions or experiment design')
    if report['version'] == 2:
        require(registration['purpose'] == 'heldout', 'Expected a held-out registration')
        verify_design(registration)
        verify_artifact(report)
        require(report['experiment_id'] == registration['experiment_id'], 'Experiment identity mismatch')
    rules = report['rules']
    require(isinstance(rules, dict) and Rules(**rules).metadata() == rules,
            'Record all rule settings explicitly')
    week = registration['research_week']
    validate_research_week(week)
    for key in ('champion_sha', 'challenger_sha', 'referee_sha'):
        require(re.fullmatch(r'[0-9a-f]{40}', report[key]), 'Use full immutable revision SHAs')
    require(report['challenger_sha'] != report['champion_sha'],
            'Champion and challenger must be different revisions')
    digest = report['manifest_sha256']
    require(re.fullmatch(r'[0-9a-f]{64}', digest), 'Evaluation manifest digest is missing')
    require(registration.get('manifest_sha256', digest) == digest,
            'Evaluation manifest does not match the registered digest')
    require(type(report['seed']) is int and 0 <= report['seed'] < 2**32, 'Invalid evaluation seed')
    require(type(report['budget']) is int and report['budget'] >= 2, 'Invalid simulation budget')
    methods = report['methods']
    require(methods['champion'] == 'full' and methods['challenger'] in ('full', 'pruned', 'experimental'),
            'Unknown evaluation policy method')
    populations = report['populations']
    require(isinstance(populations, list) and populations
            and all(isinstance(item, str) and item for item in populations)
            and len(populations) == len(set(populations)), 'Freeze a nonempty, unique population list')
    require(set(report['opponent_policies']) == set(populations)
            and isinstance(report['hypothetical_mixture'], dict) and bool(report['hypothetical_mixture'])
            and type(report['opponent_mc_budget']) is int and report['opponent_mc_budget'] >= 2,
            'Opponent design is incomplete')
    require(isinstance(report['environment'], dict) and
            {'python', 'platform', 'dependencies'} <= set(report['environment']), 'Environment is incomplete')
    fields = ('seed', 'manifest_sha256', 'champion_sha', 'challenger_sha')
    if report['version'] == 2:
        fields += ('experiment_id', 'report_sha256', 'referee_sha')
    return {**{key: report[key] for key in fields}, 'research_week': week}


def validate_promotion_limits(deals, limits):
    min_deals = limits['min_deals']
    require(type(deals) is int and type(min_deals) is int and deals >= min_deals >= 30,
            'Promotion requires at least 30 independent held-out deals and the registered sample minimum')
    for key, bounds in {'min_effect': (0, 9), 'max_population_loss': (0, 9), 'max_tail_loss': (0, 9),
                        'max_latency_ratio': (1, 100), 'max_p95_latency_seconds': (0, 3600)}.items():
        require(number(limits[key], *bounds), f'Invalid preregistered {key}')


def check_promotion(report, registration, qa):
    require(qa['challenger_sha'] == report['challenger_sha'] and
            all(qa.get(key) is True for key in REVIEW_FIELDS),
            'Independent QA and hidden-information review must cover the candidate revision')
    limits = registration['promotion']
    deals = report['deals']
    validate_promotion_limits(deals, limits)
    mean, low, intervals = validate_paired_evidence(report)
    require(low > 0 and mean >= limits['min_effect'], 'Primary paired improvement is inconclusive or too small')
    for name, (_, population_low) in intervals.items():
        require(population_low >= -limits['max_population_loss'], f'Loss guardrail not met for {name}')
    policies = report['policies']
    for policy in ('champion', 'challenger'):
        values = policies[policy]
        require(type(values['illegal_arrangements']) is int and values['illegal_arrangements'] == 0,
                f'Expected zero illegal arrangements for {policy}')
        require(number(values['lower_tail_rows_won'], 0, 9)
                and number(values['p95_latency_seconds'], 0, 3600)
                and values['p95_latency_seconds'] > 0, f'Missing tail or latency evidence for {policy}')
    champion, challenger = policies['champion'], policies['challenger']
    require(challenger['lower_tail_rows_won'] >= champion['lower_tail_rows_won'] - limits['max_tail_loss'],
            'Challenger lower-tail score regressed beyond the allowed loss')
    latency = challenger['p95_latency_seconds']
    require(latency <= limits['max_p95_latency_seconds']
            and latency <= champion['p95_latency_seconds'] * limits['max_latency_ratio'],
            'Challenger p95 reporting latency exceeds the registered limit')


def assess(report, registration, qa, consumed=()):
    """Return an advisory decision. Persist `evaluation` for both outcomes before another test."""
    evaluation = None
    try:
        identity = check_registration(report, registration)
        for prior in consumed:
            require(all(prior[key] != identity[key] for key in ('research_week', 'seed', 'manifest_sha256')),
                    'Held-out week, seed or manifest has already been consumed')
        evaluation = identity
        check_promotion(report, registration, qa)
    except (KeyError, TypeError, ValueError) as error:
        reason = str(error) if isinstance(error, ValueError) else 'Required promotion evidence is missing or malformed'
        return {'status': 'retain_champion', 'reasons': [reason], 'evaluation': evaluation}
    return {'status': 'eligible_for_human_review', 'reasons': [], 'evaluation': evaluation}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ('report', 'registration', 'qa', 'state'):
        parser.add_argument('--' + option, type=Path, required=True)
    parser.add_argument('--new-state', action='store_true', help='Explicitly initialize a new durable ledger')
    args = parser.parse_args()
    path = args.state.resolve()
    lock = path.with_name(path.name + '.lock')
    try:
        if args.new_state:
            lock.parent.mkdir(parents=True, exist_ok=True)
        try:
            lock.touch(exist_ok=False)
        except FileExistsError:
            parser.exit(1, f'Ledger lock already exists at {lock}. '
                        'Remove it only after confirming no other run is active.\n')
        try:
            require(path.exists() != args.new_state, 'Use the existing ledger or explicitly initialize a new one')
            state = StateManager(path)
            previous = state.state.setdefault('heldout_evaluations', [])
            require(isinstance(previous, list), 'Invalid held-out evaluation ledger')
            inputs = [json.loads(p.read_text(encoding='utf-8')) for p in (args.report, args.registration, args.qa)]
            decision = assess(*inputs, consumed=previous)
            if decision['evaluation'] is not None:
                previous.append(decision['evaluation'])
                state.save()
        finally:
            lock.unlink()
    except (OSError, KeyError, TypeError, ValueError) as error:
        parser.exit(1, f'Could not assess using the durable ledger: {type(error).__name__}\n')
    print(json.dumps(decision, indent=2))
    raise SystemExit(0 if decision['status'] == 'eligible_for_human_review' else 1)


if __name__ == '__main__':
    main()
