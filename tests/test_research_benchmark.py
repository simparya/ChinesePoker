from pathlib import Path

import numpy as np
import pytest

from rank_samples import weak_sample

from agents.opponent_simulator import arrange
from evaluation import research, research_registration
from game.deck import deal
from game.hand_ranking import Rules


@pytest.fixture(autouse=True)
def private_evaluator_home(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, 'home', classmethod(lambda cls: tmp_path))


def fixture():
    rng = np.random.default_rng(135)
    tables, decisions = [], []
    for _ in range(2):
        hands = deal(rng)
        rows = [arrange(hand, 'balanced', Rules(), rng) for hand in hands]
        tables.append((hands, {name: rows[1:] for name in research.POPULATIONS}))
        decisions.append({'layout': rows[0], 'seconds': .003, 'candidates': 2500})
    return tables, {'decisions': decisions, 'peak_rss_bytes': 100}


def test_equal_policies_use_deal_clusters_and_score_nine_comparisons():
    tables, run = fixture()
    metrics, paired, populations = research.summarize(tables, {'champion': run, 'challenger': run}, Rules())
    assert paired == {'mean': 0.0, 'low': 0.0, 'high': 0.0, 'n': 2, 'confidence': .95}
    assert set(populations) == set(research.POPULATIONS)
    assert all(value == paired for value in populations.values())
    assert metrics['champion'] == metrics['challenger']
    dealer = metrics['champion']
    assert 0 <= dealer['mean_rows_won'] <= 9
    assert sum(dealer['per_row_mean_wins']) == pytest.approx(dealer['mean_rows_won'])
    assert dealer['overall_tie_probability'] == 0
    assert dealer['peak_rss_bytes'] == 100


def test_a_fouled_challenger_blocks_inference():
    tables, run = fixture()
    bad = dict(run, decisions=[dict(item, layout=[[], [], []]) for item in run['decisions']])
    with pytest.raises(ValueError, match='Fouled'):
        research.summarize(tables, {'champion': run, 'challenger': bad}, Rules())


def test_peek_is_structurally_absent_from_repeatable_policy_observations(monkeypatch):
    def make_sample(dealer, rules, mixture, rng, budget):
        assert len(set(dealer)) == 13
        return weak_sample(budget)

    monkeypatch.setattr(research, 'scenarios', make_sample)
    options = (Rules(), 2, 2, 1337, lambda: 10)
    observations, tables = research.cases(*options)
    assert (observations, tables) == research.cases(*options)
    for (dealer, ranks, seed), (hands, opponents) in zip(observations, tables):
        assert dealer == hands[0] and type(seed) is int
        assert np.asarray(ranks).shape == (2, 3, 3)
        assert len(set(card for hand in hands for card in hand)) == 52
        assert not set(dealer).intersection(card for group in opponents.values()
                                            for layout in group for row in layout for card in row)


def test_unsupported_experiment_and_short_revision_stop_without_git():
    with pytest.raises(ValueError, match='bounds'):
        research.benchmark('a'*40, 'b'*40, deals=1000)
    with pytest.raises(ValueError, match='Held-out'):
        research.benchmark('a'*40, 'b'*40, purpose='heldout')
    with pytest.raises(ValueError, match='exact 40-character'):
        research.resolve(Path('.'), 'main')


@pytest.fixture
def frozen_trial(monkeypatch):
    identities = {'champion_sha': 'a' * 40, 'challenger_sha': 'b' * 40, 'referee_sha': 'c' * 40}
    rules = Rules(five_of_a_kind='highest')
    environment = {'python': 'test', 'platform': 'test', 'dependencies': {}}
    def pins(root, champion, challenger, *, extra_referee_files):
        assert 'evaluation/research_registration.py' in extra_referee_files
        assert 'automation/research_promotion.py' in extra_referee_files
        return identities

    monkeypatch.setattr(research, 'pinned_revisions', pins)
    monkeypatch.setattr(research, 'export_revision', lambda *args: None)
    monkeypatch.setattr(research, 'load_rules', lambda path: rules)
    monkeypatch.setattr(research, 'experiment_environment', lambda: environment)
    return {
        'version': 1, 'research_week': '2026-49', **identities,
        **research.experiment_design(rules, 40, 16, 280491),
        'methods': {'champion': 'full', 'challenger': 'experimental'}, 'environment': environment,
        'promotion': {'min_deals': 40, 'min_effect': .1, 'max_population_loss': .25, 'max_tail_loss': 0,
                      'max_latency_ratio': 1.25, 'max_p95_latency_seconds': 2},
    }


def test_registered_benchmark_uses_frozen_settings(frozen_trial, monkeypatch):
    methods = []
    events = []

    def cases(rules, deals, budget, seed, remaining):
        events.append('cases')
        assert rules.five_of_a_kind == 'highest'
        assert (deals, budget, seed) == (40, 16, frozen_trial['seed'])
        return [], []

    def evaluate(snapshot, payload, remaining):
        methods.append(payload['method'])
        return {}

    monkeypatch.setattr(research, 'cases', cases)
    monkeypatch.setattr(research, '_evaluate', evaluate)
    monkeypatch.setattr(research, 'summarize', lambda *args: ({}, {}, {}))
    report = research.benchmark_registered(frozen_trial, before_cases=lambda: events.append('reserved'))

    assert events == ['reserved', 'cases']
    assert report['purpose'] == 'heldout'
    assert methods == ['full', 'experimental']
    assert all(report[field] == frozen_trial[field] for field in research.REGISTRATION_FIELDS)


@pytest.mark.parametrize('field,change', [
    ('referee_sha', 'f' * 40),
    ('rules', {'five_of_a_kind': 'forbidden'}),
    ('environment', {}),
    ('opponent_mc_budget', 8),
], ids=['referee', 'rules', 'environment', 'opponent-budget'])
def test_registered_mismatch_stops_before_generating_cases(frozen_trial, field, change, monkeypatch):
    def unexpected(*args):
        pytest.fail('A mismatched registration must not generate any cases')

    monkeypatch.setattr(research, 'cases', unexpected)
    with pytest.raises(ValueError, match='registered design does not match'):
        research.benchmark_registered({**frozen_trial, field: change}, before_cases=unexpected)


def test_registered_manifest_mismatch_stops_before_policy_execution(frozen_trial, monkeypatch):
    def unexpected(*args):
        pytest.fail('A mismatched manifest must not execute the policies')

    monkeypatch.setattr(research, 'cases', lambda *args: ([], []))
    monkeypatch.setattr(research, '_evaluate', unexpected)
    with pytest.raises(ValueError, match='do not match the registered manifest'):
        research.benchmark_registered({**frozen_trial, 'manifest_sha256': '0' * 64})


def test_registration_cli_disallows_overrides_and_writes_a_private_report(tmp_path, monkeypatch):
    import json
    import sys

    registration = tmp_path / 'registration.json'
    registration.write_text('{"seed": 280491, "research_week": "2026-49"}', encoding='utf-8')
    output = tmp_path / 'report.json'
    argv = ['research', '--registration', str(registration), '--output', str(output)]

    def run(frozen, *, max_seconds, before_cases):
        assert frozen == {'seed': 280491, 'research_week': '2026-49'} and max_seconds == 95
        before_cases()
        return {'purpose': 'heldout'}

    monkeypatch.setattr(research, 'benchmark_registered', run)
    monkeypatch.setattr(sys, 'argv', [*argv, '--seed', '22'])
    with pytest.raises(SystemExit, match='2'):
        research.main()
    assert not output.exists()
    monkeypatch.setattr(sys, 'argv', [*argv, '--max-seconds', '95'])
    research.main()
    assert json.loads(output.read_text()) == {'purpose': 'heldout'}
    assert output.stat().st_mode & 0o077 == 0



def test_registration_cli_requires_an_existing_output_directory(tmp_path, monkeypatch):
    import sys

    def unexpected(*args, **kwargs):
        pytest.fail('An unavailable output directory must fail before scoring')

    registration = tmp_path / 'registration.json'
    registration.write_text('{}', encoding='utf-8')
    output = tmp_path / 'absent' / 'report.json'
    monkeypatch.setattr(research, 'benchmark_registered', unexpected)
    monkeypatch.setattr(sys, 'argv', ['research', '--registration', str(registration), '--output', str(output)])
    with pytest.raises(SystemExit, match='2'):
        research.main()


@pytest.fixture
def synthetic_heldout_report(frozen_trial):
    paired = {'mean': 0.0, 'low': -.1, 'high': .1, 'n': frozen_trial['deals'], 'confidence': .95}
    policy = {
        'mean_rows_won': 5.0, 'probability_at_least_five': .6, 'overall_tie_probability': 0.0,
        'per_row_mean_wins': [2.0, 1.5, 1.5], 'minimum_rows_won': 2,
        'lower_tail_rows_won': 3.0, 'duplicate_heavy_deals': 0, 'duplicate_heavy_mean_rows_won': None,
        'p95_latency_seconds': .1, 'peak_rss_bytes': 65536, 'mean_candidates': 96.0, 'illegal_arrangements': 0,
    }
    return {**frozen_trial, 'purpose': 'heldout', 'manifest_sha256': 'd' * 64, 'elapsed_seconds': 1.0,
            'paired': paired, 'by_population': {name: paired for name in frozen_trial['populations']},
            'policies': {'champion': policy, 'challenger': policy}}


@pytest.mark.parametrize('after_link', [False, True], ids=['file-sync', 'directory-sync'])
def test_registered_report_sync_failure_is_distinguished_and_recoverable(
        frozen_trial, synthetic_heldout_report, tmp_path, monkeypatch, capsys, after_link):
    import json
    import os
    import stat
    import sys

    registration = tmp_path / 'registration.json'
    registration.write_text(json.dumps(frozen_trial), encoding='utf-8')
    output = tmp_path / 'report.json'
    argv = ['research', '--registration', str(registration), '--output', str(output)]
    monkeypatch.setattr(sys, 'argv', argv)
    started = False
    real_sync = research_registration.sync_storage

    def benchmark(frozen, *, before_cases):
        nonlocal started
        before_cases()
        started = True
        return synthetic_heldout_report

    monkeypatch.setattr(research, 'benchmark_registered', benchmark)

    def sync(descriptor):
        if started and stat.S_ISDIR(os.fstat(descriptor).st_mode) == after_link:
            raise OSError('Synthetic sync failure')
        real_sync(descriptor)

    with monkeypatch.context() as context:
        context.setattr(research_registration, 'sync_storage', sync)
        with pytest.raises(SystemExit, match='1'):
            research.main()

    error = capsys.readouterr().err
    assert ('durability was not confirmed' in error) == after_link
    assert output.exists() == after_link
    marker = research_registration.run_marker(frozen_trial['seed'])
    assert json.loads(marker.read_text()) == {
        'version': 1, 'state': 'started', 'report': str(output), 'research_week': frozen_trial['research_week'],
    }
    assert marker.stat().st_mode & 0o077 == 0

    def unexpected(*args, **kwargs):
        pytest.fail('A reserved registration must not score again')

    monkeypatch.setattr(research, 'benchmark_registered', unexpected)
    if not after_link:
        copied = tmp_path / 'restored' / 'backup.json'
        copied.parent.mkdir()
        copied.write_bytes(registration.read_bytes())
        relabeled = copied.with_name('relabeled.json')
        relabeled.write_text(json.dumps({**frozen_trial, 'research_week': '2026-50'}), encoding='utf-8')
        for source, name in ((registration, 'report.json'), (copied, 'alternate.json'), (relabeled, 'new-week.json')):
            retry = tmp_path / name
            monkeypatch.setattr(sys, 'argv', ['research', '--registration', str(source), '--output', str(retry)])
            with pytest.raises(SystemExit, match='1'):
                research.main()
            assert 'run marker' in capsys.readouterr().err
            assert not retry.exists()
    else:
        original = output.read_bytes()
        inode = output.stat().st_ino

        with pytest.raises(SystemExit, match='2'):
            research.main()
        assert 'already exists' in capsys.readouterr().err
        monkeypatch.setattr(sys, 'argv', [*argv, '--recover-report'])
        research.main()

        assert 'Verified and synced the existing report' in capsys.readouterr().out
        assert json.loads(original) == synthetic_heldout_report
        assert output.read_bytes() == original
        assert output.stat().st_ino == inode


def test_report_recovery_rejects_nonmatching_or_missing_evidence(frozen_trial, synthetic_heldout_report, tmp_path):
    import json

    output = tmp_path / 'report.json'
    with pytest.raises(FileNotFoundError):
        research.recover_registered_report(output, frozen_trial)
    assert not output.exists()

    original = json.dumps({**synthetic_heldout_report, 'seed': frozen_trial['seed'] + 1})
    output.write_text(original, encoding='utf-8')
    output.chmod(0o600)
    with pytest.raises(ValueError, match='does not match registered'):
        research.recover_registered_report(output, frozen_trial)
    assert output.read_text(encoding='utf-8') == original



@pytest.mark.parametrize('field,value', [
    ('elapsed_seconds', None),
    ('elapsed_seconds', 10**400),
    ('policies', {'champion': None, 'challenger': {}}),
    ('policies', {name: {'mean_rows_won': 'missing', 'lower_tail_rows_won': None,
                        'p95_latency_seconds': None, 'illegal_arrangements': None}
                  for name in ('champion', 'challenger')}),
], ids=['missing-elapsed', 'overflowing-elapsed', 'null-policy', 'invalid-metrics'])
def test_report_recovery_rejects_incomplete_metrics(frozen_trial, synthetic_heldout_report, tmp_path, field, value):
    import json

    output = tmp_path / 'report.json'
    original = json.dumps({**synthetic_heldout_report, field: value})
    output.write_text(original, encoding='utf-8')
    output.chmod(0o600)
    with pytest.raises(ValueError, match='Incomplete registered report|Invalid policy metrics'):
        research.recover_registered_report(output, frozen_trial)
    assert output.read_text(encoding='utf-8') == original



def test_registered_cli_checks_hardlinks_before_scoring(tmp_path, monkeypatch, capsys):
    import errno
    import os
    import sys

    registration = tmp_path / 'registration.json'
    registration.write_text('{"seed": 280491, "research_week": "2026-49"}', encoding='utf-8')
    output = tmp_path / 'report.json'

    def unsupported(*args, **kwargs):
        raise OSError(errno.EOPNOTSUPP, 'Test destination rejects hard links')

    def unexpected(*args, **kwargs):
        pytest.fail('Scoring must not start with an unsupported report destination')

    monkeypatch.setattr(os, 'link', unsupported)
    monkeypatch.setattr(research, 'benchmark_registered', unexpected)
    monkeypatch.setattr(sys, 'argv', ['research', '--registration', str(registration), '--output', str(output)])
    with pytest.raises(SystemExit, match='1'):
        research.main()
    assert 'Evaluation did not start' in capsys.readouterr().err
    assert list(tmp_path.iterdir()) == [registration]


@pytest.mark.parametrize('missing', [
    'per_row_mean_wins', 'peak_rss_bytes', 'probability_at_least_five', 'overall_tie_probability',
    'minimum_rows_won', 'duplicate_heavy_deals', 'duplicate_heavy_mean_rows_won', 'mean_candidates',
])
def test_report_recovery_requires_version_one_metrics(frozen_trial, synthetic_heldout_report, tmp_path, missing):
    import json

    report = synthetic_heldout_report
    report['policies']['challenger'] = {key: value for key, value in report['policies']['champion'].items()
                                         if key != missing}
    output = tmp_path / 'report.json'
    original = json.dumps(report)
    output.write_text(original, encoding='utf-8')
    output.chmod(0o600)
    with pytest.raises(ValueError, match='Invalid policy metrics'):
        research.recover_registered_report(output, frozen_trial)
    assert output.read_text(encoding='utf-8') == original



def test_run_marker_sync_failure_stops_before_case_generation(tmp_path, monkeypatch, capsys):
    import json
    import os
    import stat
    import sys

    registration = tmp_path / 'registration.json'
    registration.write_text('{"seed": 280491, "research_week": "2026-49"}', encoding='utf-8')
    output = tmp_path / 'report.json'
    marker = research_registration.run_marker(280491)
    original_sync = research_registration.sync_storage

    def sync(descriptor):
        if stat.S_ISDIR(os.fstat(descriptor).st_mode) and marker.exists():
            raise OSError('Synthetic run marker sync failure')
        original_sync(descriptor)

    def benchmark(frozen, *, before_cases):
        before_cases()
        pytest.fail('Cases cannot start before the marker is synced')

    monkeypatch.setattr(research_registration, 'sync_storage', sync)
    monkeypatch.setattr(research, 'benchmark_registered', benchmark)
    monkeypatch.setattr(sys, 'argv', ['research', '--registration', str(registration), '--output', str(output)])
    with pytest.raises(SystemExit, match='1'):
        research.main()
    assert 'Evaluation did not start' in capsys.readouterr().err
    assert json.loads(marker.read_text())['state'] == 'started'
    assert not output.exists()


def test_two_registrations_cannot_score_for_the_same_output(tmp_path, monkeypatch, capsys):
    import json
    import sys

    first, second = (tmp_path / name for name in ('first.json', 'second.json'))
    first.write_text('{"seed": 280491, "research_week": "2026-49"}', encoding='utf-8')
    second.write_text('{"seed": 280492, "research_week": "2026-50"}', encoding='utf-8')
    output = tmp_path / 'report.json'
    alias = tmp_path / 'alias'
    alias.symlink_to(tmp_path, target_is_directory=True)
    scored = []

    def invoke(source, destination):
        with monkeypatch.context() as context:
            context.setattr(sys, 'argv', ['research', '--registration', str(source), '--output', str(destination)])
            research.main()

    def benchmark(frozen, *, before_cases):
        before_cases()
        week = frozen['research_week']
        scored.append(week)
        if week == '2026-49':
            with pytest.raises(SystemExit, match='1'):
                invoke(second, alias / output.name)
            assert 'claimed or published' in capsys.readouterr().err
            assert not research_registration.run_marker(280492).exists()
        return frozen

    monkeypatch.setattr(research, 'benchmark_registered', benchmark)
    invoke(first, output)
    assert json.loads(output.read_text())['research_week'] == '2026-49'
    assert scored == ['2026-49']
    invoke(second, tmp_path / 'another-report.json')
    assert scored == ['2026-49', '2026-50']


def test_registered_cli_refuses_a_report_symlink_created_during_setup(tmp_path, monkeypatch, capsys):
    import sys

    registration = tmp_path / 'registration.json'
    registration.write_text('{"seed": 280491, "research_week": "2026-49"}', encoding='utf-8')
    output = tmp_path / 'report.json'
    target = tmp_path / 'missing.json'
    read_text = Path.read_text

    def read(path, **options):
        if path == registration:
            output.symlink_to(target)
        return read_text(path, **options)

    def unexpected(*args, **kwargs):
        pytest.fail('An occupied report name must stop before scoring')

    monkeypatch.setattr(Path, 'read_text', read)
    monkeypatch.setattr(research, 'benchmark_registered', unexpected)
    monkeypatch.setattr(sys, 'argv', ['research', '--registration', str(registration), '--output', str(output)])
    with pytest.raises(SystemExit, match='1'):
        research.main()
    assert 'claimed or published' in capsys.readouterr().err
    assert output.is_symlink() and not target.exists()
    assert not research_registration.run_marker(280491).exists()


@pytest.mark.parametrize('source', ['population', 'policy'])
def test_recovery_rejects_conflicting_mean(frozen_trial, synthetic_heldout_report, tmp_path, monkeypatch, source):
    import json

    report = synthetic_heldout_report
    name = frozen_trial['populations'][-1]
    if source == 'population':
        report['by_population'][name] = dict(report['paired'], mean=.05)
    else:
        report['policies']['challenger'] = dict(report['policies']['champion'], mean_rows_won=4.5)
    output = tmp_path / 'report.json'
    original = json.dumps(report)
    output.write_text(original, encoding='utf-8')
    output.chmod(0o600)
    monkeypatch.setattr(research_registration, 'sync_storage', lambda fd: pytest.fail('Conflicting report synced'))
    with pytest.raises(ValueError, match=f'{source} means'):
        research.recover_registered_report(output, frozen_trial)
    assert output.read_text(encoding='utf-8') == original


def test_recovery_accepts_consistent_loss_with_rounding(frozen_trial, synthetic_heldout_report, tmp_path):
    import json
    from unittest.mock import patch

    report = synthetic_heldout_report
    report['paired'] = dict(report['paired'], mean=-.3, low=-.4, high=-.2)
    report['by_population'] = {
        name: dict(report['paired'], mean=mean, low=-.6, high=0)
        for name, mean in zip(frozen_trial['populations'], (-.45, -.3, -.15), strict=True)
    }
    report['policies']['challenger'] = dict(
        report['policies']['champion'], mean_rows_won=4.7, per_row_mean_wins=[1.7, 1.5, 1.5],
    )
    output = tmp_path / 'report.json'
    original = json.dumps(report)
    output.write_text(original, encoding='utf-8')
    output.chmod(0o600)

    with patch.object(research_registration, 'sync_storage', wraps=research_registration.sync_storage) as sync:
        research.recover_registered_report(output, frozen_trial)

    assert sync.call_count == 2  # The report and its parent directory.
    assert output.read_text(encoding='utf-8') == original


@pytest.mark.parametrize('section', ['paired', 'by_population'])
@pytest.mark.parametrize('defect', ['missing_section', 'null_interval', 'n', 'mean', 'low', 'high', 'confidence'])
def test_recovery_rejects_malformed_intervals_before_sync(
        frozen_trial, synthetic_heldout_report, tmp_path, monkeypatch, section, defect):
    import json

    report = synthetic_heldout_report
    if defect == 'missing_section':
        del report[section]
    else:
        container, key = (report, 'paired') if section == 'paired' else (
            report['by_population'], frozen_trial['populations'][-1])
        # The fixture shares one interval across sections. Corrupt only the selected entry.
        container[key] = None if defect == 'null_interval' else {
            field: value for field, value in container[key].items() if field != defect}

    output = tmp_path / 'report.json'
    original = json.dumps(report)
    output.write_text(original, encoding='utf-8')
    output.chmod(0o600)
    monkeypatch.setattr(research_registration, 'sync_storage', lambda fd: pytest.fail('Invalid report synced'))
    with pytest.raises(ValueError, match='Paired interval|population evidence'):
        research.recover_registered_report(output, frozen_trial)
    assert output.read_text(encoding='utf-8') == original


def test_unregistered_heldout_stops_before_git(monkeypatch):
    monkeypatch.setattr(research, 'pinned_revisions', lambda *a, **kw: pytest.fail('opened revisions'))
    with pytest.raises(ValueError, match='registration'):
        research.benchmark('a' * 40, 'b' * 40, purpose='heldout', seed=280491, deals=40)


def test_version_two_round_trip_binds_results_and_rejects_drift(
        frozen_trial, synthetic_heldout_report, tmp_path, monkeypatch):
    import json
    from automation.research_identity import experiment_identity, digest_json
    from automation.research_promotion import assess

    frozen = dict(frozen_trial, version=2, purpose='heldout', max_seconds=120)
    frozen.update(experiment_identity(frozen))
    calls = []
    monkeypatch.setattr(research, 'cases', lambda *args: ([], []))
    monkeypatch.setattr(research, '_evaluate', lambda *args: {})
    metrics = synthetic_heldout_report
    monkeypatch.setattr(research, 'summarize', lambda *args: (
        metrics['policies'], metrics['paired'], metrics['by_population']))
    for key, value in [('promotion', dict(frozen['promotion'], min_effect=.2)),
                       ('experiment_id', 'f' * 64), ('rules_sha256', 'a' * 64)]:
        with pytest.raises(ValueError, match='identity'):
            research.benchmark_registered(dict(frozen, **{key: value}), before_cases=lambda: calls.append(1))
    with pytest.raises(ValueError, match='time budget'):
        research.benchmark_registered(frozen, max_seconds=121, before_cases=lambda: calls.append(1))
    assert not calls
    report = research.benchmark_registered(frozen, before_cases=lambda: calls.append(1))
    assert calls == [1]
    assert report['experiment_id'] == frozen['experiment_id']
    assert str(frozen['seed']) not in ' '.join(report['command_template'])
    path = tmp_path / 'trial.json'
    path.write_text(json.dumps(report, sort_keys=True))
    path.chmod(0o600)
    research.recover_registered_report(path, frozen)
    decision = assess(report, frozen, {})
    assert decision['status'] == 'retain_champion'
    assert decision['evaluation']['report_sha256'] == report['report_sha256']
    for key, value in [('manifest_sha256', 'a' * 64), ('elapsed_seconds', 99),
                       ('paired', dict(report['paired'], mean=.01))]:
        altered = dict(report, **{key: value})
        path.write_text(json.dumps(altered))
        with pytest.raises(ValueError, match='checksum'):
            research.recover_registered_report(path, frozen)
        assert assess(altered, frozen, {})['reasons'] == ['Research report checksum mismatch']
    # A valid checksum cannot substitute for the independently frozen design.
    altered = dict(report, max_seconds=60)
    altered.update(experiment_identity(altered))
    del altered['report_sha256']
    altered['report_sha256'] = digest_json(altered)
    with pytest.raises(ValueError, match='identity mismatch'):
        research.check_registration(altered, frozen)


def test_smoke_identity_stable_across_runtime_variation(frozen_trial, monkeypatch):
    from automation.research_identity import verify_artifact

    monkeypatch.setattr(research, 'cases', lambda *args: ([], []))
    monkeypatch.setattr(research, '_evaluate', lambda *args: {})
    monkeypatch.setattr(research, 'summarize', lambda *args: ({}, {}, {}))
    def run(method):
        return research.benchmark('a' * 40, 'b' * 40, challenger_method=method)
    first, second, other = run('full'), run('full'), run('pruned')
    for report in (first, second, other):
        verify_artifact(report)
        assert report['purpose'] == 'smoke'
    assert first['experiment_id'] == second['experiment_id'] != other['experiment_id']
    assert first['manifest_sha256'] == other['manifest_sha256']
