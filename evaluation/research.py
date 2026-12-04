"""Bounded champion/challenger trials on paired four-player competition tables."""
import argparse
import hashlib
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
              challenger_method='full', max_seconds=180, root=ROOT):
    validate_experiment(deals, budget, seed, purpose, challenger_method, max_seconds)

    started = time.monotonic()

    def remaining():
        seconds = max_seconds - (time.monotonic() - started)
        if seconds <= 0:
            raise TimeoutError('Research runtime budget exhausted')
        return seconds

    identities = pinned_revisions(root, champion, challenger)
    with tempfile.TemporaryDirectory(prefix='dealer-benchmark-') as temporary:
        snapshots = {name: Path(temporary) / name for name in ('champion', 'challenger')}
        for name, commit in (('champion', champion), ('challenger', challenger)):
            export_revision(root, commit, snapshots[name])
        rules = load_rules(snapshots['champion'] / 'config/rules.yaml')
        observations, tables = cases(rules, deals, budget, seed, remaining)
        design = experiment_design(rules, deals, budget, seed)
        encoded = json.dumps([design, observations, tables], sort_keys=True, separators=(',', ':'))
        manifest = hashlib.sha256(encoded.encode()).hexdigest()
        shared = {'rules': rules.metadata(), 'mixture': DEFAULT_MIXTURE, 'observations': observations}
        runs = {name: _evaluate(snapshot, dict(shared, method='full' if name == 'champion' else challenger_method), remaining)
                for name, snapshot in snapshots.items()}
        metrics, paired, by_population = summarize(tables, runs, rules)
    remaining()
    return {
        'version': 1, 'purpose': purpose, **identities, **design, 'manifest_sha256': manifest,
        'methods': {'champion': 'full', 'challenger': challenger_method},
        'environment': experiment_environment(),
        'policies': metrics, 'paired': paired, 'by_population': by_population,
        'elapsed_seconds': time.monotonic() - started,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--champion', required=True)
    parser.add_argument('--challenger', required=True)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--deals', type=int, default=3)
    parser.add_argument('--budget', type=int, default=4)
    parser.add_argument('--seed', type=int, default=82001)
    parser.add_argument('--max-seconds', type=int, default=180)
    parser.add_argument('--purpose', choices=('smoke', 'heldout'), default='smoke')
    parser.add_argument('--challenger-method', choices=('full', 'pruned', 'experimental'), default='full')
    options = vars(parser.parse_args())
    path = options.pop('output')
    if path.exists():
        parser.error('Choose a new report path')
    try:
        report = benchmark(**options)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
        parser.exit(1, 'Research benchmark blocked. Check Git revisions, legal layouts, and execution budgets.\n')
    with path.open('x', encoding='utf-8') as stream:
        json.dump(report, stream, indent=2, allow_nan=False)
        stream.write('\n')


if __name__ == '__main__':
    main()
