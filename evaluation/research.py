"""Bounded champion/challenger trials on paired four-player competition tables."""
import argparse
import io
import json
import platform
import re
from importlib.metadata import version
from pathlib import Path
# Fixed argv for read-only Git inspection and isolated local policy subprocesses.
import subprocess  # nosec B404
import sys
import tarfile
import tempfile
import time

import numpy as np

from agents.opponent_simulator import DEFAULT_MIXTURE, arrange, scenarios
from automation.process_paths import git_executable
from automation.research_identity import digest_json, experiment_identity, verify_design
from automation.research_promotion import (
    REGISTRATION_FIELDS, check_registration, number, validate_paired_evidence, validate_promotion_limits,
    validate_research_week,
)
from evaluation.metrics import interval
from game.deck import deal
from game.hand_ranking import load_rules
from game.scoring import score_table

POPULATIONS = {
    'reference': ('random', 'greedy', 'balanced'),
    'row_focused': ('front', 'middle', 'balanced'),
    'monte_carlo': ('mc', 'mc', 'mc'),
}
ROOT = Path(__file__).resolve().parents[1]
MAX_DEALS, MAX_BUDGET, MAX_SECONDS = 64, 24, 900
DEVELOPMENT_SEEDS = frozenset({9182, 82001})
OPPONENT_MC_BUDGET = 4
REGISTERED_REFEREE_FILES = (
    'evaluation/research_registration.py',
    'automation/research_promotion.py',
    'automation/research_identity.py',
    'automation/process_paths.py',
)

# Only dealer hands and hypothetical ranks are supplied to a policy subprocess.
# The realized table stays in the referee. Fresh interpreters prevent import and
# cache contamination across revisions.
WORKER = """
import json
import resource
import sys
import time
from pathlib import Path
sys.path.insert(0, str(Path.cwd()))
import numpy as np
from agents.orchestrator import Orchestrator
from game.hand_ranking import Rules
p = json.load(sys.stdin)
agent = Orchestrator(Rules(**p['rules']), mixture=p['mixture'])
if p['method'] == 'experimental':
    from agents.research_candidate import decide as experimental_decide
out = []
for hand, ranks, seed in p['observations']:
    numbers = np.asarray(ranks, dtype=np.int64)
    sample = np.frombuffer(numbers.tobytes(), dtype=np.int64).reshape(numbers.shape)
    started = time.perf_counter()
    if p['method'] == 'experimental':
        decision = experimental_decide(agent.searcher.search(tuple(hand)), p['mixture'],
                                       np.random.default_rng(seed), sample)
    else:
        decision = agent.decide(tuple(hand), seed=seed, budget=len(sample), sampled=sample,
                                prune=p['method'] == 'pruned')
    out.append({'layout': decision.layout, 'seconds': time.perf_counter() - started,
                'candidates': decision.candidate_count})
rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
print(json.dumps({'decisions': out, 'peak_rss_bytes': rss if sys.platform == 'darwin' else rss*1024}))
"""


def _git(root, *args):
    return subprocess.check_output(  # nosec B603
        [git_executable(), *args], cwd=root, timeout=30, stderr=subprocess.PIPE,
    )


def resolve(root, sha):
    if not isinstance(sha, str) or not re.fullmatch('[a-f0-9]{40}', sha):
        raise ValueError('Use an exact 40-character commit SHA')
    resolved = _git(root, 'rev-parse', '--verify', sha + '^{commit}').decode().strip()
    if resolved != sha:
        raise ValueError('Input is not a commit SHA')
    return resolved


def export_revision(root, sha, target):
    raw = _git(root, 'archive', sha, 'agents', 'game', 'config/rules.yaml')
    if len(raw) > 8_000_000:
        raise ValueError('Policy snapshot exceeds archive budget')
    with tarfile.open(fileobj=io.BytesIO(raw)) as archive:
        for member in archive:
            destination = (target / member.name).resolve()
            if not destination.is_relative_to(target) or not (member.isdir() or member.isfile()):
                raise ValueError('Unsafe policy archive path or entry')
            if member.isdir():
                destination.mkdir(parents=True, exist_ok=True)
            else:
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_bytes(archive.extractfile(member).read())


def cases(rules, deals, budget, seed, remaining):
    observations, tables = [], []
    for sequence in np.random.SeedSequence(seed).spawn(deals):
        remaining()
        actual_seed, hypothetical_seed, policy_seed = sequence.spawn(3)
        actual_rng = np.random.default_rng(actual_seed)
        hands = deal(actual_rng)
        ranks = scenarios(hands[0], rules, DEFAULT_MIXTURE, np.random.default_rng(hypothetical_seed), budget)
        observations.append((hands[0], ranks.tolist(), int(policy_seed.generate_state(1)[0])))
        tables.append((hands, {
            key: [arrange(hand, name, rules, actual_rng, OPPONENT_MC_BUDGET) for hand, name in zip(hands[1:], population)]
            for key, population in POPULATIONS.items()
        }))
    return observations, tables


def _evaluate(snapshot, payload, remaining):
    output = subprocess.run(  # nosec B603
        [sys.executable, '-I', '-c', WORKER], cwd=snapshot, input=json.dumps(payload),
        text=True, capture_output=True, check=True, timeout=remaining(),
        env={'OPENBLAS_NUM_THREADS': '1', 'OMP_NUM_THREADS': '1'},
    )
    return json.loads(output.stdout)


def summarize(tables, runs, rules):
    scores, metrics = {}, {}
    for policy, output in runs.items():
        decisions = output['decisions']
        if len(decisions) != len(tables):
            raise ValueError('Policy did not return one decision per dealer hand')
        all_rows, outcomes, duplicates = [], [], []
        for (hands, populations), decision in zip(tables, decisions):
            table_scores = [score_table(hands, [decision['layout'], *arrangements], rules)
                            for arrangements in populations.values()]
            all_rows.extend(score['per_row_wins'] for score in table_scores)
            outcomes.append([score['dealer_wins'] for score in table_scores])
            duplicates.append(len(set(card % 52 for card in hands[0])) <= 11)
        values = scores[policy] = np.asarray(outcomes)
        seconds = np.asarray([entry['seconds'] for entry in decisions])
        if not np.isfinite(seconds).all() or (seconds < 0).any():
            raise ValueError('Invalid decision timing')
        metrics[policy] = {
            'mean_rows_won': float(values.mean()),
            'probability_at_least_five': float((values >= 5).mean()),
            'overall_tie_probability': 0.0,  # An odd number of comparisons decides every legal table.
            'per_row_mean_wins': np.asarray(all_rows).mean(axis=0).tolist(),
            'minimum_rows_won': int(values.min()),
            'lower_tail_rows_won': float(np.quantile(values, .1)),
            'duplicate_heavy_deals': int(sum(duplicates)),
            'duplicate_heavy_mean_rows_won': float(values[duplicates].mean()) if any(duplicates) else None,
            'p95_latency_seconds': float(np.quantile(seconds, .95)),
            'peak_rss_bytes': output['peak_rss_bytes'],
            'mean_candidates': float(np.mean([entry['candidates'] for entry in decisions])),
            'illegal_arrangements': 0,  # score_table aborts on a foul. No score imputation.
        }
    differences = scores['challenger'] - scores['champion']
    paired = dict(interval(differences.mean(axis=1)), confidence=.95)
    by_population = {name: dict(interval(differences[:, i]), confidence=.95)
                     for i, name in enumerate(POPULATIONS)}
    return metrics, paired, by_population


def validate_experiment(deals, budget, seed, purpose, challenger_method, max_seconds):
    if not all(type(value) is int for value in (deals, budget, seed, max_seconds)):
        raise ValueError('Experiment counts, seed and deadline must be integers')
    if not (2 <= deals <= MAX_DEALS and 2 <= budget <= MAX_BUDGET and 0 <= seed < 2**32
            and 1 <= max_seconds <= MAX_SECONDS):
        raise ValueError('Experiment outside supported bounds')
    if purpose not in ('smoke', 'heldout') or challenger_method not in ('full', 'pruned', 'experimental'):
        raise ValueError('Unknown experiment purpose or method')
    if purpose == 'heldout' and (seed in DEVELOPMENT_SEEDS or deals < 30):
        raise ValueError('Held-out trials require an independently registered seed and at least 30 deals')


def pinned_revisions(root, champion, challenger, *, extra_referee_files=()):
    champion, challenger = resolve(root, champion), resolve(root, challenger)
    referee = _git(root, 'rev-parse', 'HEAD').decode().strip()
    referee_files = ('evaluation/research.py', *extra_referee_files)
    tracked = _git(root, 'ls-files', '--error-unmatch', *referee_files)
    if not tracked or _git(root, 'status', '--porcelain', '--untracked-files=all',
                           '--', 'agents', 'game', 'evaluation/metrics.py', *referee_files):
        raise ValueError('Use a committed, clean referee checkout')
    return {'champion_sha': champion, 'challenger_sha': challenger, 'referee_sha': referee}


def experiment_design(rules, deals, budget, seed):
    return {'rules': rules.metadata(), 'seed': seed, 'deals': deals, 'budget': budget,
            'opponent_mc_budget': OPPONENT_MC_BUDGET, 'populations': list(POPULATIONS),
            'opponent_policies': {name: list(policies) for name, policies in POPULATIONS.items()},
            'hypothetical_mixture': dict(DEFAULT_MIXTURE)}


def experiment_environment():
    return {'python': platform.python_version(), 'platform': platform.platform(),
            'dependencies': {name: version(name) for name in ('numpy', 'scipy', 'PyYAML')}}


def benchmark(champion, challenger, *, deals=3, budget=4, seed=82001, purpose='smoke',
              challenger_method='full', max_seconds=180, root=ROOT, registration=None, before_cases=None):
    validate_experiment(deals, budget, seed, purpose, challenger_method, max_seconds)
    if purpose == 'heldout' and registration is None:
        raise ValueError('Held-out evaluation requires a registration')
    if registration is not None and purpose != 'heldout':
        raise ValueError('A registration requires a held-out evaluation')
    if registration is not None and registration.get('version') not in (1, 2):
        raise ValueError('Unsupported registration version')

    started = time.monotonic()

    def remaining():
        seconds = max_seconds - (time.monotonic() - started)
        if seconds <= 0:
            raise TimeoutError('Research runtime budget exhausted')
        return seconds

    identities = pinned_revisions(root, champion, challenger, extra_referee_files=REGISTERED_REFEREE_FILES)
    with tempfile.TemporaryDirectory(prefix='dealer-benchmark-') as temporary:
        snapshot_root = Path(temporary).resolve()
        snapshots = {name: snapshot_root / name for name in ('champion', 'challenger')}
        for name, commit in (('champion', champion), ('challenger', challenger)):
            export_revision(root, commit, snapshots[name])
        rules = load_rules(snapshots['champion'] / 'config/rules.yaml')
        design = experiment_design(rules, deals, budget, seed)
        report = {
            'version': registration['version'] if registration is not None else 2,
            'purpose': purpose, **identities, **design,
            'methods': {'champion': 'full', 'challenger': challenger_method},
            'environment': experiment_environment(),
        }
        if registration is not None and any(report[field] != registration[field] for field in REGISTRATION_FIELDS):
            raise ValueError('The registered design does not match this referee, policy pair, or environment')
        if report['version'] == 2:
            report['max_seconds'] = max_seconds
            if registration is not None:
                verify_design(registration)
                report.update(research_week=registration['research_week'], promotion=registration['promotion'])
            report.update(experiment_identity(report))
            if registration is not None and report['experiment_id'] != registration['experiment_id']:
                raise ValueError('Experiment identity differs from registration')
        if before_cases is not None:
            remaining()
            before_cases()
        observations, tables = cases(rules, deals, budget, seed, remaining)
        manifest = digest_json([design, observations, tables])
        if registration is not None and registration.get('manifest_sha256', manifest) != manifest:
            raise ValueError('Generated tables do not match the registered manifest')
        shared = {'rules': rules.metadata(), 'mixture': DEFAULT_MIXTURE, 'observations': observations}
        runs = {name: _evaluate(snapshot, dict(shared, method='full' if name == 'champion' else challenger_method), remaining)
                for name, snapshot in snapshots.items()}
        metrics, paired, by_population = summarize(tables, runs, rules)
    remaining()
    report.update(manifest_sha256=manifest, policies=metrics, paired=paired,
                  by_population=by_population, elapsed_seconds=time.monotonic() - started)
    if report['version'] == 2:
        if purpose == 'smoke':
            command = ['python', '-m', 'evaluation.research', '--purpose', 'smoke',
                       '--champion', champion, '--challenger', challenger, '--challenger-method', challenger_method,
                       '--deals', str(deals), '--budget', str(budget), '--seed', str(seed),
                       '--max-seconds', str(max_seconds)]
        else:
            command = ['python', '-m', 'evaluation.research', '--registration', '<private-registration>']
        report['command_template'] = [*command, '--output', '<fresh-output>']
        report['limitations'] = ['Static opponent populations', 'Timing and peak memory depend on the runner']
        if purpose == 'smoke':
            report['limitations'].append('Development only. Ineligible for promotion.')
        report['report_sha256'] = digest_json(report)
    return report


def benchmark_registered(registration, *, max_seconds=None, root=ROOT, before_cases=None):
    """Check a frozen design and score its exact held-out settings."""
    if (not isinstance(registration, dict) or type(registration.get('version')) is not int
            or registration['version'] not in (1, 2)):
        raise ValueError('A supported registration is required')
    if registration['version'] == 2:
        verify_design(registration)
        if max_seconds is not None and max_seconds != registration['max_seconds']:
            raise ValueError('The time budget must match the registration')
        max_seconds = registration['max_seconds']
    elif max_seconds is None:
        max_seconds = 180
    validate_research_week(registration['research_week'])
    validate_promotion_limits(registration['deals'], registration['promotion'])
    if any(type(registration[field]) is not int for field in ('seed', 'budget')):
        raise ValueError('The registered seed and budget must be integers')
    if registration['champion_sha'] == registration['challenger_sha']:
        raise ValueError('Champion and challenger must be different revisions')
    if 'manifest_sha256' in registration and not re.fullmatch('[a-f0-9]{64}', registration['manifest_sha256']):
        raise ValueError('Invalid registered manifest')
    return benchmark(
        registration['champion_sha'], registration['challenger_sha'],
        deals=registration['deals'], budget=registration['budget'], seed=registration['seed'],
        purpose='heldout', challenger_method=registration['methods']['challenger'],
        max_seconds=max_seconds, root=root, registration=registration, before_cases=before_cases,
    )


def validate_report_policy(policy, deals):
    """Check the policy metrics produced by version 1 without applying promotion thresholds."""
    ranges = {
        'mean_rows_won': (0, 9),
        'lower_tail_rows_won': (0, 9),
        'probability_at_least_five': (0, 1),
        'overall_tie_probability': (0, 1),
        'p95_latency_seconds': (0, sys.float_info.max),
        'mean_candidates': (0, sys.float_info.max),
    }
    if not isinstance(policy, dict) or any(not number(policy.get(key), *bounds) for key, bounds in ranges.items()):
        raise ValueError('Invalid policy metrics')
    counts = {'minimum_rows_won': 9, 'duplicate_heavy_deals': deals,
              'peak_rss_bytes': sys.maxsize, 'illegal_arrangements': 0}
    if any(type(policy.get(key)) is not int or not 0 <= policy[key] <= limit for key, limit in counts.items()):
        raise ValueError('Invalid policy metrics')
    rows = policy.get('per_row_mean_wins')
    if not isinstance(rows, list) or len(rows) != 3 or any(not number(value, 0, 3) for value in rows):
        raise ValueError('Invalid policy metrics')
    if 'duplicate_heavy_mean_rows_won' not in policy:
        raise ValueError('Invalid policy metrics')
    duplicate_mean = policy['duplicate_heavy_mean_rows_won']
    if policy['duplicate_heavy_deals'] == 0:
        if duplicate_mean is not None:
            raise ValueError('Invalid policy metrics')
    elif not number(duplicate_mean, 0, 9):
        raise ValueError('Invalid policy metrics')


def recover_registered_report(path, registration):
    from evaluation.research_registration import recover_record

    def validate(report):
        check_registration(report, registration)
        policies = report['policies']
        if (not isinstance(policies, dict) or set(policies) != {'champion', 'challenger'}
                or not number(report.get('elapsed_seconds'), 0, sys.float_info.max)):
            raise ValueError('Incomplete registered report')
        for policy in policies.values():
            validate_report_policy(policy, report['deals'])
        validate_paired_evidence(report)

    recover_record(path, validate)


def main():
    parser = argparse.ArgumentParser(description=__doc__, argument_default=argparse.SUPPRESS, allow_abbrev=False)
    parser.add_argument('--registration', type=Path, help='read all held-out settings from a private registration')
    parser.add_argument('--recover-report', action='store_true', help='verify and sync an existing registered report')
    parser.add_argument('--champion')
    parser.add_argument('--challenger')
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--deals', type=int)
    parser.add_argument('--budget', type=int)
    parser.add_argument('--seed', type=int)
    parser.add_argument('--max-seconds', type=int)
    parser.add_argument('--purpose', choices=('smoke', 'heldout'))
    parser.add_argument('--challenger-method', choices=('full', 'pruned', 'experimental'))
    options = vars(parser.parse_args())
    path = options.pop('output')
    registration_path = options.pop('registration', None)
    recover = options.pop('recover_report', False)
    if recover and (registration_path is None or options):
        parser.error('--recover-report requires --registration and --output only')
    if not recover and (path.exists() or path.is_symlink()):
        if registration_path is not None:
            parser.error('The report path already exists. Use --recover-report to verify and sync it.')
        parser.error('Choose a new report path')
    if not path.parent.is_dir():
        parser.error('The report directory must exist before evaluation')
    if registration_path is not None and options.keys() - {'max_seconds'}:
        parser.error('--registration supplies the revisions, seed, purpose, method, deals, and budget')
    if registration_path is None and options.get('purpose') == 'heldout':
        parser.error('Held-out evaluation requires --registration')
    if registration_path is None and not {'champion', 'challenger'} <= options.keys():
        parser.error('Supply --registration or both --champion and --challenger')
    reserved = False
    try:
        if registration_path is not None:
            from evaluation.research_registration import (
                REPORT_LOCK_DIRECTORY, RecordDurabilityError, ReportDestinationBusy,
                check_report_destination, claim_report_destination, reserve_run, run_marker, write_record,
            )

            registration = json.loads(registration_path.read_text(encoding='utf-8'))
            if recover:
                recover_registered_report(path, registration)
                print('Verified and synced the existing report against the registration.')
                return
            path = path.parent.resolve() / path.name
            marker = run_marker(registration['seed'])
            already_reserved = 'This held-out sample has a run marker. Keep it and reconcile the prior run before retrying.\n'
            if path.is_relative_to(marker.parent) or REPORT_LOCK_DIRECTORY in (part.casefold() for part in path.parts):
                parser.error('Choose a report path outside the run state and report lock paths')
            if marker.exists() or marker.is_symlink():
                parser.exit(1, already_reserved)

            def reserve():
                nonlocal reserved
                try:
                    reserve_run(marker, path, registration['research_week'])
                except FileExistsError:
                    parser.exit(1, already_reserved)
                except RecordDurabilityError:
                    parser.exit(1, 'Run marker was linked but durability was not confirmed. '
                                'Evaluation did not start. Keep the marker for review.\n')
                reserved = True

            try:
                check_report_destination(path)
            except OSError:
                parser.exit(1, 'Report destination failed the hard-link or sync check. Evaluation did not start.\n')
            try:
                with claim_report_destination(path):
                    report = benchmark_registered(registration, before_cases=reserve, **options)
                    write_record(path, report)
            except ReportDestinationBusy:
                parser.exit(1, 'Another run has claimed or published this report path. Evaluation did not start.\n')
            except RecordDurabilityError:
                parser.exit(1, 'A complete report was linked, but durability was not confirmed. '
                            'Keep the file and use --recover-report with the same paths.\n')
        else:
            report = benchmark(**options)
            with path.open('x', encoding='utf-8') as stream:
                json.dump(report, stream, indent=2, allow_nan=False)
                stream.write('\n')
    except (OSError, ValueError, TypeError, KeyError, RuntimeError, subprocess.SubprocessError):
        if recover:
            parser.exit(1, 'Report recovery blocked. Keep the original evidence and check the report and registration.\n')
        if reserved:
            parser.exit(1, 'Registered run did not finish publishing. Keep its run marker and reconcile before retrying.\n')
        parser.exit(1, 'Research benchmark blocked. Check the registration, environment, revisions, and execution budget.\n')


if __name__ == '__main__':
    main()
