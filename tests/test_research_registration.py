import json
import os
import stat
import sys
from types import SimpleNamespace

import pytest

from automation.research_identity import digest_json
from automation.research_promotion import check_registration
from evaluation import research, research_registration as registration


CHAMPION = 'a' * 40
CHALLENGER = 'b' * 40
REFEREE = 'c' * 40
PINNED = {'champion_sha': CHAMPION, 'challenger_sha': CHALLENGER, 'referee_sha': REFEREE}
WEEK = '2026-49'
SEED = 280491


@pytest.fixture
def archives(monkeypatch):
    def pins(root, champion, challenger, *, extra_referee_files):
        assert (champion, challenger) == (CHAMPION, CHALLENGER)
        assert extra_referee_files == research.REGISTERED_REFEREE_FILES
        return PINNED

    def archive(root, sha, target):
        if sha == CHAMPION:
            path = target / 'config/rules.yaml'
            path.parent.mkdir(parents=True)
            path.write_text('five_of_a_kind: highest\nduplicate_faces: forbid_within_row\nequal_rows_legal: false\n')
        else:
            path = target / 'agents/research_candidate.py'
            path.parent.mkdir(parents=True)
            path.write_text('raise AssertionError("Registration must not execute the policy")\n')

    monkeypatch.setattr(registration, 'pinned_revisions', pins)
    monkeypatch.setattr(registration, 'export_revision', archive)
    return archive


def test_registration_freezes_applicable_design_without_sampling(archives, monkeypatch):
    def unexpected(*args):
        pytest.fail('Registration must not generate held-out cases')

    monkeypatch.setattr(research, 'cases', unexpected)
    result = registration.register(CHAMPION, CHALLENGER, research_week=WEEK, seed=SEED, budget=12)
    assert {name: result[name] for name in PINNED} == PINNED
    assert result['rules'] == {'five_of_a_kind': 'highest', 'duplicate_faces': 'forbid_within_row',
                               'equal_rows_legal': False}
    assert result['budget'] == 12
    assert result['promotion']['min_deals'] == result['deals'] == 40
    assert result['methods'] == {'champion': 'full', 'challenger': 'experimental'}
    assert 'manifest_sha256' not in result
    report = dict(result)
    report.update(purpose='heldout', manifest_sha256='d' * 64)
    report['report_sha256'] = digest_json(report)
    assert check_registration(report, result)['seed'] == SEED
    report['budget'] += 1
    with pytest.raises(ValueError, match='does not match registered'):
        check_registration(report, result)


@pytest.mark.parametrize('changes,detail', [
    ({'seed': 9182}, 'independently registered seed'),
    ({'seed': 82001}, 'independently registered seed'),
    ({'deals': 29}, 'at least 30'),
    ({'budget': 25}, 'outside supported bounds'),
    ({'research_week': '２０２６-49'}, 'YYYY-WW'),
    ({'promotion': {'max_latency_ratio': .9}}, 'Invalid preregistered max_latency_ratio'),
], ids=['development-seed', 'smoke-seed', 'too-few-deals', 'too-many-scenarios', 'week-alias', 'invalid-latency'])
def test_invalid_registration_is_rejected_before_export(changes, detail, monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail('Invalid settings must fail before opening any revision')

    monkeypatch.setattr(registration, 'pinned_revisions', unexpected)
    with pytest.raises(ValueError, match=detail):
        registration.register(CHAMPION, CHALLENGER, **({'research_week': WEEK, 'seed': SEED} | changes))


def test_registration_rejects_same_revision_or_missing_experimental_policy(archives, monkeypatch):
    with pytest.raises(ValueError, match='different revisions'):
        registration.register(CHAMPION, CHAMPION, research_week=WEEK, seed=SEED)
    monkeypatch.setattr(registration, 'export_revision',
                        lambda root, sha, target: archives(root, sha, target) if sha == CHAMPION else None)
    with pytest.raises(ValueError, match='no experimental entry point'):
        registration.register(CHAMPION, CHALLENGER, research_week=WEEK, seed=SEED)


def test_cli_verifies_a_matching_private_registration_on_retry(archives, tmp_path, monkeypatch, capsys):
    path = tmp_path / 'registration.json'
    seed_file = tmp_path / 'heldout-seed.txt'
    seed_file.write_text(f'{SEED}\n', encoding='ascii')
    monkeypatch.setattr(sys, 'argv', [
        'research_registration', '--champion', CHAMPION, '--challenger', CHALLENGER,
        '--research-week', WEEK, '--seed-file', str(seed_file), '--max-tail-loss', '.2', '--output', str(path),
    ])
    registration.main()
    assert capsys.readouterr().out == 'Registration saved.\n'
    if sys.platform != 'win32':
        assert stat.S_IMODE(path.stat().st_mode) & 0o077 == 0
    original = path.read_bytes()
    result = json.loads(original)
    assert result['seed'] == SEED
    assert result['promotion']['max_tail_loss'] == .2
    inode = path.stat().st_ino
    registration.main()
    assert 'Verified the existing registration' in capsys.readouterr().out
    assert path.read_bytes() == original
    assert path.stat().st_ino == inode


def test_registration_resolves_both_snapshot_paths_under_a_symlinked_temp_root(archives, tmp_path, monkeypatch):
    actual = tmp_path / 'actual'
    actual.mkdir()
    alias = tmp_path / 'alias'
    try:
        alias.symlink_to(actual, target_is_directory=True)
    except OSError as error:
        pytest.skip(f'Temporary directory symlinks unavailable: {error}')
    temporary_directory = registration.TemporaryDirectory
    monkeypatch.setattr(registration, 'TemporaryDirectory', lambda **kwargs: temporary_directory(dir=alias, **kwargs))
    snapshots = []

    def archive(root, sha, target):
        assert target.parent.parent == actual.resolve()
        assert target == target.resolve()
        snapshots.append(target.name)
        archives(root, sha, target)

    monkeypatch.setattr(registration, 'export_revision', archive)
    registration.register(CHAMPION, CHALLENGER, research_week=WEEK, seed=SEED)
    assert snapshots == ['champion', 'challenger']


def test_registration_write_failure_preserves_destination_for_retry(tmp_path, monkeypatch):
    output = tmp_path / 'registration.json'
    record = {'version': 1, 'seed': SEED}

    def interrupted(data, stream, **options):
        stream.write('{"version":')
        assert not output.exists()
        raise OSError('Synthetic interrupted write')

    with monkeypatch.context() as context:
        context.setattr(registration.json, 'dump', interrupted)
        with pytest.raises(OSError, match='Synthetic interrupted write'):
            registration.write_registration(output, record)

    assert list(tmp_path.iterdir()) == []
    registration.write_registration(output, record)
    assert json.loads(output.read_text()) == record


def test_cli_rejects_malformed_seed_without_printing_its_contents(tmp_path, monkeypatch, capsys):
    seed_file = tmp_path / 'heldout-seed.txt'
    private_content = f'{SEED} malformed'
    seed_file.write_text(private_content, encoding='ascii')
    output = tmp_path / 'registration.json'
    monkeypatch.setattr(sys, 'argv', [
        'research_registration', '--champion', CHAMPION, '--challenger', CHALLENGER,
        '--research-week', WEEK, '--seed-file', str(seed_file), '--output', str(output),
    ])
    with pytest.raises(SystemExit, match='1'):
        registration.main()
    assert str(SEED) not in capsys.readouterr().err
    assert not output.exists()



@pytest.mark.parametrize('platform', ['darwin', 'linux'])
def test_record_syncs_file_before_link_and_directory_after_link(tmp_path, monkeypatch, platform):
    output = tmp_path / 'registration.json'
    record = {'version': 1, 'seed': SEED}
    events = []
    command = 51

    def record_sync(descriptor):
        events.append((stat.S_ISDIR(os.fstat(descriptor).st_mode), output.exists()))

    def full_sync(descriptor, operation):
        assert platform == 'darwin' and operation == command
        record_sync(descriptor)

    def regular_sync(descriptor):
        assert platform == 'linux'
        record_sync(descriptor)

    monkeypatch.setattr(registration, 'sys', SimpleNamespace(platform=platform))
    monkeypatch.setattr(registration.fcntl, 'F_FULLFSYNC', command, raising=False)
    monkeypatch.setattr(registration.fcntl, 'fcntl', full_sync)
    monkeypatch.setattr(registration.os, 'fsync', regular_sync)
    registration.write_record(output, record)
    assert events == [(False, False), (True, True)]

    events.clear()

    def validate(value):
        assert value == record

    registration.recover_record(output, validate)
    assert events == [(False, True), (True, True)]


def test_report_claim_supports_the_filesystems_maximum_basename(tmp_path):
    name = 'r' * os.pathconf(tmp_path, 'PC_NAME_MAX')
    output = tmp_path / name
    record = {'version': 1}
    with registration.claim_report_destination(output):
        registration.write_record(output, record)
    assert json.loads(output.read_text()) == record


def test_failed_directory_sync_is_recovered_by_verifying_the_link(tmp_path, monkeypatch):
    output = tmp_path / 'registration.json'
    record = {'version': 1, 'seed': SEED}
    syncs = []
    real_sync = registration.sync_storage

    def fsync(descriptor):
        if stat.S_ISDIR(os.fstat(descriptor).st_mode):
            syncs.append('directory')
            assert json.loads(output.read_text()) == record
            if syncs.count('directory') == 1:
                raise OSError('Synthetic failure after linking')
        else:
            syncs.append('file')
        real_sync(descriptor)

    monkeypatch.setattr(registration, 'sync_storage', fsync)
    with pytest.raises(OSError, match='Synthetic failure after linking'):
        registration.write_registration(output, record)
    inode = output.stat().st_ino
    assert registration.write_registration(output, record) is False
    assert output.stat().st_ino == inode
    assert syncs == ['file', 'directory', 'file', 'file', 'directory']


@pytest.mark.parametrize('previous', ['{}', '{"version":'], ids=['different', 'incomplete'])
def test_existing_registration_must_match_before_retry_succeeds(tmp_path, previous):
    output = tmp_path / 'registration.json'
    output.write_text(previous)
    output.chmod(0o600)
    with pytest.raises(ValueError, match='Existing registration does not match'):
        registration.write_registration(output, {'version': 1, 'seed': SEED})
    assert output.read_text() == previous


def test_registration_binds_rules_thresholds_and_time_budget(archives):
    settings = dict(research_week=WEEK, seed=SEED)
    frozen = registration.register(CHAMPION, CHALLENGER, **settings)
    assert frozen['version'] == 2
    assert len(frozen['rules_sha256']) == len(frozen['experiment_id']) == 64
    assert frozen == registration.register(CHAMPION, CHALLENGER, **settings)
    for change in ({'max_seconds': 120}, {'promotion': {'min_effect': .2}}, {'budget': 15}):
        updated = registration.register(CHAMPION, CHALLENGER, **settings, **change)
        assert updated['experiment_id'] != frozen['experiment_id']
