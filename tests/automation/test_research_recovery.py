"""Run controller recovery locally, without publisher credentials or agent calls."""
import os
from pathlib import Path
import subprocess
import sys

import pytest
import yaml

from automation import orchestrator as core, qa_gate
from automation.research_recovery import reconcile
from automation.state_manager import StateManager, now

ROOT = Path(__file__).resolve().parents[2]
TASK = {'task_id': 'one', 'research': {'week': '2026-W50'}, 'branch': 'research/2026-50/day-1'}


@pytest.fixture
def reservation(tmp_path):
    source = tmp_path / '.controller/state.json'
    ledger = StateManager(source)
    ledger.begin('one')
    ledger.state['tasks']['one']['specification'] = TASK
    ledger.state.update(research_attempt='one', research_reservations={'day': {'calls': 2, 'cents': 20}})
    ledger.state['publications']['old'] = {'status': 'published'}
    ledger.save()
    folder = tmp_path / '.ai-run'
    core.dump(folder / 'state.json', ledger.state)
    core.dump(folder / 'task.json', TASK)
    return source, folder, tmp_path / '.publications'


@pytest.mark.parametrize('status,code,reason', [('failed', 1, 'type-error'), ('unavailable', None, 'unavailable'),
                                                ('interrupted', 124, None)])
def test_qa_check_exits_without_finalize(reservation, monkeypatch, status, code, reason):
    source, folder, results = reservation
    monkeypatch.setattr(qa_gate, 'run_mypy', lambda root: {'status': status, 'returncode': code})
    monkeypatch.setattr(sys, 'argv', ['controller', 'qa-check', '--run-dir', str(folder)])
    core.dump(folder / 'pr-manifest.json', {'stale': True})
    core.dump(folder / 'qa-rejection.json', {'stale': True})
    with pytest.raises(SystemExit) as refusal:
        core.main()
    assert refusal.value.code == 1
    assert not (folder / 'pr-manifest.json').exists()
    assert core.read(folder / 'qa-tests.json')['passed'] is False
    core.dump(folder / 'state.json', {'untrusted': True})
    reconcile(source, folder, results)
    first = (folder / 'state.json').read_bytes()
    reconcile(source, folder, results)
    assert first == (folder / 'state.json').read_bytes()
    record = core.read(folder / 'state.json')['tasks']['one']
    assert record['attempts'] == 1
    if reason:
        assert record['status'] == 'failed' and record['error'] == core.REFUSALS[reason]
    else:
        assert record['status'] == 'running' and not (folder / 'qa-rejection.json').exists()


@pytest.mark.parametrize('field,value', [('task_id', 'other'), ('attempts', 2), ('started_at', 'stale'),
                                         ('finished_at', '2020-01-01T00:00:00+00:00')])
def test_stale_qa_rejected(reservation, field, value):
    source, folder, results = reservation
    record = core.read(source)['tasks']['one']
    evidence = dict(record, task_id='one', finished_at=now())
    evidence[field] = value
    core.dump(folder / 'qa-rejection.json', evidence)
    with pytest.raises(ValueError):
        reconcile(source, folder, results)
    assert core.read(source) == core.read(folder / 'state.json')


def test_report_workflow_recovery_and_replay(tmp_path, reservation, monkeypatch):
    source, folder, results = reservation
    jobs = yaml.safe_load((ROOT / '.github/workflows/ai-budget.yml').read_text())['jobs']
    steps = jobs['report']['steps']
    recovery = next(step for step in steps if step.get('id') == 'reconcile')
    assert 'steps.reservation.outcome' in recovery['env']['RESTORED']
    assert "steps.reconcile.outcome == 'success'" in steps[-1]['if']
    assert not any('codex-action' in str(step) for step in steps)
    assert any(step.get('if', '').startswith('always()') and step.get('with', {}).get('name') == 'ai-approved'
               for step in jobs['qa']['steps'])
    ledger = core.read(source)
    snapshot = core.read(source)
    result = {'status': 'published', 'number': 35, 'commit': 'a' * 40}
    snapshot['tasks']['one'].update(status='completed', result=result, completed_at=now())
    key = TASK['branch'] + ':' + 'b' * 64
    snapshot['publications'] = {key: result, 'old': {'status': 'branch-created'}}
    snapshot['research_reservations'].clear()
    core.dump(results / 'pr-state.json', snapshot)
    core.dump(results / 'pr-results.json', result)
    core.dump(folder / 'pr-manifest.json', {'branch': TASK['branch'], 'patch_sha256': 'b' * 64})
    core.dump(folder / 'state.json', snapshot)
    summary = tmp_path / 'summary'
    assert '.ai-run/report-attempt' in steps[-1]['with']['path'].splitlines()
    def run(outcome, qa="success", attempt=1):
        env = dict(os.environ, GITHUB_RUN_ID="42", GITHUB_RUN_ATTEMPT=str(attempt), RESTORED=outcome, QA_JOB="success", QA_DOWNLOAD=qa, PR_JOB="success", GITHUB_STEP_SUMMARY=str(summary), PYTHONPATH=str(ROOT))
        return subprocess.run(['bash', '-ec', recovery['run']], cwd=tmp_path, env=env, timeout=10).returncode
    assert run('failure') != 0
    assert 'Ledger recovery required' in summary.read_text()
    assert run('success', 'failure') != 0
    assert run('success') != 0
    core.dump(folder / 'qa-tests.json', {'passed': True, 'patch_sha256': 'b' * 64})
    (results / 'pr-results.json').unlink()
    assert run('success') != 0
    core.dump(results / 'pr-results.json', result)
    for attempt in (1, 2):
        assert run('success', attempt=attempt) == 0
        assert (folder / 'report-attempt').read_text() == f'42:{attempt}'
        recovered = core.read(folder / 'state.json')
        assert recovered['research_reservations'] == ledger['research_reservations']
        assert recovered['publications'] == {**ledger['publications'], key: result}
        assert recovered['tasks']['one'] == snapshot['tasks']['one']
    monkeypatch.setenv('RESEARCH_RECONCILED', 'true')
    monkeypatch.setenv('GITHUB_RUN_ATTEMPT', '2')
    core.report(folder, 'daily')
    assert core.read(folder / 'state.json') == recovered
    core.dump(folder / 'qa-rejection.json', {'task_id': 'one'})
    assert run('success') != 0
    (folder / 'qa-rejection.json').unlink()
    core.dump(folder / 'qa-tests.json', {'passed': True, 'patch_sha256': 'c' * 64})
    assert run('success') != 0
    core.dump(folder / 'qa-tests.json', {'passed': True, 'patch_sha256': 'b' * 64})
    snapshot['tasks']['one']['attempts'] += 1
    core.dump(results / 'pr-state.json', snapshot)
    assert run('success') != 0
    assert core.read(source) == ledger


@pytest.mark.parametrize('message,expected', [('No module named mypy', 'unavailable'), ('type error', 'failed')])
def test_missing_module_is_not_a_type_error(tmp_path, message, expected):
    result = qa_gate._run('mypy', [sys.executable, '-c', f'print({message!r}); raise SystemExit(1)'],
                          tmp_path, require_test_summary=False)
    assert result['status'] == expected


@pytest.mark.parametrize('stage', ['commit-created', 'branch-created', 'published'])
def test_partial_publisher_state_cannot_replace_reservation(reservation, stage):
    source, folder, results = reservation
    original = source.read_bytes()
    snapshot = core.read(source)
    key = TASK['branch'] + ':' + 'b' * 64
    checkpoint = {'status': stage, 'commit': 'a' * 40}
    if stage == 'published':
        checkpoint['number'] = 35
    # PRManager saves the checkpoint before publish_prs records the terminal task.
    snapshot['publications'][key] = checkpoint
    core.dump(results / 'pr-state.json', snapshot)
    with pytest.raises(ValueError, match='Incomplete publication'):
        reconcile(source, folder, results)
    assert source.read_bytes() == original
    assert core.read(results / 'pr-state.json')['publications'][key] == checkpoint


@pytest.mark.parametrize('code,output', [(1, '1 failed in 0.01s'), (1, 'No module named pytest'),
                                         (2, '1 failed'), (124, 'timeout'), (-9, '')])
def test_pytest_failure_requires_same_attempt_refusal(reservation, monkeypatch, code, output):
    source, folder, results = reservation
    monkeypatch.setattr(qa_gate, 'run_mypy', lambda root: {'status': 'passed', 'returncode': 0})
    monkeypatch.setattr(core, 'execute_test', lambda command, *a, **kw: {
        'command': command, 'returncode': code, 'output': output})
    monkeypatch.setattr(qa_gate, 'run_gate', lambda *a: {'passed': False})
    monkeypatch.setattr('automation.security_scan.scan', lambda root: {})
    core.dump(folder / 'changes.json', [])
    monkeypatch.setattr(sys, 'argv', ['controller', 'qa-check', '--run-dir', str(folder)])
    with pytest.raises(SystemExit) as refusal:
        core.main()
    assert refusal.value.code == 1
    reconcile(source, folder, results)
    record = core.read(folder / 'state.json')['tasks']['one']
    path = folder / 'qa-rejection.json'
    if code != 1 or 'failed' not in output:
        assert record['status'] == 'running' and not path.exists()
        return
    assert record['status'] == 'failed' and record['error'] == core.QA_REJECTION
    evidence = core.read(path)
    assert evidence['reason'] == 'review'
    core.dump(path, dict(evidence, attempts=2))
    with pytest.raises(ValueError):
        reconcile(source, folder, results)
    path.unlink()
    with pytest.raises(ValueError, match='terminal QA'):
        reconcile(source, folder, results)


def test_zero_pr_budget_preserves_approved_attempt(reservation, valid_manifest, monkeypatch):
    from types import SimpleNamespace
    from automation import research
    from automation.validation import patch_digest

    source, folder, results = reservation
    changes = [{'path': 'agents/research_candidate.py', 'content': 'EXPERIMENTAL = True\n'}]
    digest = patch_digest(changes)
    manifest = dict(valid_manifest, branch=TASK['branch'], base='research/2026-50-pruning',
                    changes=changes, patch_sha256=digest, qa=dict(valid_manifest['qa'], patch_sha256=digest))
    core.dump(folder / 'context.json', {'base': manifest['base'], 'base_sha': manifest['base_sha']})
    core.dump(folder / 'pr-manifest.json', manifest)
    core.dump(folder / 'qa-tests.json', {'passed': True, 'patch_sha256': digest})
    api = SimpleNamespace(repository='owner/project', list_pulls=lambda state: [])
    monkeypatch.setattr(core, 'client', lambda write: api)
    monkeypatch.setattr(research, 'bind_remote_target', lambda *args: None)
    monkeypatch.setenv('AI_AUTOMATION_DRY_RUN', 'false')
    monkeypatch.setenv('AI_AUTOMATION_STAGE', 'features')
    monkeypatch.setenv('AI_MAX_PRS', '0')
    core.publish_prs(folder)
    receipt = core.read(folder / 'pr-results.json')
    assert receipt == {'status': 'deferred-budget', 'branch': TASK['branch']}
    snapshot = core.read(folder / 'state.json')
    core.dump(results / 'pr-results.json', receipt)
    core.dump(results / 'pr-state.json', snapshot)
    for _ in range(2):
        reconcile(source, folder, results)
        assert core.read(folder / 'state.json') == core.read(source)
        assert core.read(folder / 'pr-results.json') == receipt

    core.dump(results / 'pr-results.json', dict(receipt, branch='other'))
    with pytest.raises(ValueError):
        reconcile(source, folder, results)
    core.dump(results / 'pr-results.json', receipt)
    snapshot['publications'][TASK['branch'] + ':' + digest] = {'status': 'branch-created'}
    core.dump(results / 'pr-state.json', snapshot)
    with pytest.raises(ValueError):
        reconcile(source, folder, results)
