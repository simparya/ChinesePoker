"""Trusted orchestration integration, with explicit simulated network responses."""
import io
import json
import zipfile
from pathlib import Path
import pytest
from automation import orchestrator
from automation.state_manager import StateManager


def test_workflow_read_and_write_credentials_are_separate(monkeypatch):
    for key in ('GH_TOKEN', 'GITHUB_TOKEN'):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv('GH_TOKEN_READ', 'synthetic-read-credential')
    monkeypatch.setenv('GH_TOKEN_WRITE', 'synthetic-write-credential')
    monkeypatch.setenv('AI_AUTOMATION_ENABLED', 'true')
    monkeypatch.setenv('AI_AUTOMATION_DRY_RUN', 'false')
    assert orchestrator.client().token == 'synthetic-read-credential'
    assert orchestrator.client().dry_run is True
    assert orchestrator.client(write=True).token == 'synthetic-write-credential'
    assert orchestrator.client(write=True).dry_run is False


def test_prepare_uses_repository_scoped_api_paths(tmp_path, monkeypatch):
    class API:
        def list_issues(self, state):
            assert state == 'all'; return []
        def list_pulls(self, state):
            assert state == 'all'; return []
        def request(self, method, path):
            assert path.startswith('/repos/simparya/ChinesePoker/actions/runs')
            return {'workflow_runs': []}
    monkeypatch.setattr(orchestrator, 'client', lambda **kwargs: API())
    monkeypatch.setattr(orchestrator, 'git', lambda *args: 'a' * 40 if args[:1] == ('rev-parse',) else '')
    monkeypatch.setattr(orchestrator, 'agent_prompt', lambda *args: None)
    context = orchestrator.prepare(tmp_path / 'run', 'daily')
    assert context['github_observed'] is True
    assert context['errors'] == []


@pytest.mark.parametrize('conclusion,problem', [
    ('success', None), ('failure', None), ('cancelled', None),
    ('cancelled', 'original'), ('cancelled', 'replacement'), ('failure', 'unreconciled'), ('success', 'unverified'), ('success', 'mismatch'), ('success', 'adopted'),
    ('success', 'missing'), ('success', 'ambiguous'), ('success', 'oversized'),
])
def test_restore_loads_persisted_task_history_from_github_artifact(tmp_path, monkeypatch, conclusion, problem):
    import urllib.request
    ledger = {'version': 1, 'tasks': {'done': {'status': 'completed', 'attempts': 1},
                                   'pending': {'status': 'running', 'attempts': 1}},
              'findings': {}, 'publications': {}, 'history': []}
    if problem in ('original', 'replacement', 'unreconciled', 'unverified', 'mismatch', 'adopted'):
        from automation.research_identity import digest_json
        ledger['research_attempt'] = 'done'
        digest = digest_json(ledger)
        expected = 43 if problem == 'unverified' else 42
        if problem == 'mismatch':
            ledger['tasks']['done']['status'] = 'running'
        if problem in ('original', 'replacement'):
            monkeypatch.delenv('AI_RESEARCH_RECOVERY', raising=False)
        else:
            monkeypatch.setenv('AI_RESEARCH_RECOVERY', f'{expected}:{digest}')
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
        if problem != 'missing':
            padding = ' ' * 2_000_001 if problem == 'oversized' else ''
            archive.writestr('state.json', json.dumps(ledger) + padding)
        if problem in ('original', 'replacement', 'adopted'):
            archive.writestr('report-attempt', '42:1' if problem == 'original' else '42:2')
        if problem == 'ambiguous':
            archive.writestr('.ai-run/state.json', json.dumps(ledger))
    older = io.BytesIO()
    with zipfile.ZipFile(older, 'w') as archive:
        archive.writestr('state.json', json.dumps(ledger))
    class API:
        def request(self, method, path):
            if path.startswith('/repos/simparya/ChinesePoker/actions/artifacts?'):
                name = 'ai-budget-reservation' if problem == 'unreconciled' else 'ai-state'
                return {'artifacts': [{'id': i, 'name': name, 'expired': False, 'workflow_run': {'id': 42}}
                                      for i in (14, 15)]}
            assert path == '/repos/simparya/ChinesePoker/actions/runs/42'
            return {'conclusion': conclusion, 'run_attempt': 2, 'head_branch': 'main', 'event': 'schedule',
                    'path': '.github/workflows/ai-daily-maintenance.yml',
                    'head_repository': {'full_name': 'simparya/ChinesePoker'}}
    class Response(io.BytesIO):
        def __enter__(self): return self
        def __exit__(self, *args): self.close()
    downloads = []
    def download(request, timeout):
        downloads.append(request.full_url)
        if request.full_url.endswith('/14/zip'):
            return Response(older.getvalue())
        assert request.full_url == 'https://api.github.com/repos/simparya/ChinesePoker/actions/artifacts/15/zip'
        assert request.get_header('Authorization') == 'Bearer synthetic-read-credential'
        return Response(buffer.getvalue())
    monkeypatch.setattr(orchestrator, 'client', lambda **kwargs: API())
    monkeypatch.setattr('automation.safe_http.open_artifact', download)
    monkeypatch.setenv('GH_TOKEN_READ', 'synthetic-read-credential')
    for key in ('GH_TOKEN', 'GITHUB_TOKEN'):
        monkeypatch.delenv(key, raising=False)
    folder = tmp_path / 'run'
    summary = tmp_path / 'summary'
    monkeypatch.setenv('GITHUB_STEP_SUMMARY', str(summary))
    orchestrator.restore(folder)
    if problem and problem not in ('original', 'adopted'):
        assert len(downloads) == 1
        warning = orchestrator.read(folder / 'restore-warning.json')
        assert warning['state_restored'] is False
        assert (warning['run_id'], warning['artifact_id']) == (42, 15)
        assert warning['reason'] == ('unverified' if problem in ('mismatch', 'replacement') else problem)
        assert 'artifact 15' in summary.read_text() and 'run 42' in summary.read_text()
        assert 'synthetic-read-credential' not in summary.read_text()
        assert not StateManager(folder / 'state.json').state['tasks']
        return
    assert not (folder / 'restore-warning.json').exists()
    recovered = StateManager(folder / 'state.json')
    assert recovered.state['tasks']['done']['status'] == 'completed'
    assert not recovered.begin('done')
    assert recovered.begin('pending')
    assert recovered.state['tasks']['pending']['attempts'] == 2


@pytest.mark.parametrize('case', [
    'missing', 'failed', 'failed-with-zero', 'passed-with-nonzero',
    'bool', 'float', 'changed', 'approved',
])
def test_finalize_requires_mypy_and_exact_reviewed_patch(tmp_path, monkeypatch, valid_manifest, case):
    monkeypatch.setattr(orchestrator, 'ROOT', tmp_path)
    run = tmp_path / 'run'; run.mkdir()
    task = {'task_id': 'fix-17', 'branch': valid_manifest['branch'], 'title': valid_manifest['title'],
            'description': valid_manifest['body'], 'acceptance_criteria': ['Addition passes.']}
    orchestrator.dump(run / 'task.json', task)
    orchestrator.dump(run / 'context.json', {'base': 'main', 'base_sha': 'a' * 40})
    orchestrator.dump(run / 'changes.json', valid_manifest['changes'])
    orchestrator.dump(run / 'outputs/qa-reviewer.json', {'agent': 'qa-reviewer', 'status': 'ok',
        'summary': 'Controlled separate review fixture approved.', 'findings': [], 'features': [], 'task': None})
    evidence = {'passed': True, 'quality_gate': {'passed': True},
                'scanners': {name: {'status': 'completed', 'findings': 0} for name in ('dependencies', 'static')},
                'patch_sha256': valid_manifest['patch_sha256'], 'tests': valid_manifest['qa']['tests']}
    if case != 'missing':
        evidence['mypy'] = {
            'status': 'failed' if case in ('failed', 'failed-with-zero') else 'passed',
            'returncode': {'failed': 1, 'passed-with-nonzero': 1, 'bool': False, 'float': 0.0}.get(case, 0),
        }
    orchestrator.dump(run / 'qa-tests.json', evidence)
    content = valid_manifest['changes'][0]['content']
    (tmp_path / 'calculator.py').write_text('unreviewed' if case == 'changed' else content)
    if case == 'changed':
        with pytest.raises(ValueError, match='differs'):
            orchestrator.finalize(run)
    else:
        orchestrator.finalize(run)
    assert (run / 'pr-manifest.json').exists() == (case == 'approved')


def test_restore_ignores_state_artifacts_from_untrusted_branch(tmp_path, monkeypatch):
    import urllib.request
    class API:
        def request(self, method, path):
            if '/artifacts?' in path:
                return {'artifacts': [{'id': 15, 'expired': False, 'workflow_run': {'id': 42}}]}
            return {'conclusion': 'success', 'head_branch': 'untrusted-feature', 'event': 'pull_request',
                    'path': '.github/workflows/ai-daily-maintenance.yml',
                    'head_repository': {'full_name': 'simparya/ChinesePoker'}}
    monkeypatch.setattr(orchestrator, 'client', lambda **kwargs: API())
    monkeypatch.setattr('automation.safe_http.open_artifact', lambda *args, **kwargs: pytest.fail('Untrusted artifact downloaded'))
    run = tmp_path / 'run'
    orchestrator.restore(run)
    assert StateManager(run / 'state.json').state['tasks'] == {}


def test_exhausted_run_budget_preserves_usage_and_never_starts_codex(tmp_path, monkeypatch):
    from automation import codex_runner
    run = tmp_path / 'run'; run.mkdir()
    usage = {'calls': 2, 'tokens': 11, 'seconds': 1.25}
    orchestrator.dump(run / 'usage.json', usage)
    before = (run / 'usage.json').read_bytes()
    monkeypatch.setenv('AI_MAX_AGENT_CALLS', '2')
    monkeypatch.setattr(codex_runner, 'CodexRunner',
                        lambda *args, **kwargs: pytest.fail('Exhausted budget started Codex'))
    with pytest.raises(RuntimeError, match='budget exhausted'):
        orchestrator.run_agent(run, 'bug-hunter')
    assert (run / 'usage.json').read_bytes() == before
    assert not (run / 'outputs').exists()


def test_resumed_feature_publishes_original_proposal_not_new_ranking(tmp_path, monkeypatch):
    import hashlib
    from automation.github_client import GitHubClient
    feature = {'name': 'Original feature', 'problem': 'Original problem', 'approach': 'Original approach',
               'acceptance_criteria': ['Original criterion'], 'scores': {'user_value': 4, 'feasibility': 4,
               'reliability': 4, 'maintenance': 4, 'risk': 4}}
    newer = dict(feature, name='New top ranked feature')
    folder = tmp_path / 'run'
    task_id = 'feature-' + hashlib.sha256(feature['name'].encode()).hexdigest()
    orchestrator.dump(folder / 'task.json', {'role': 'feature-developer', 'task_id': task_id, 'feature_proposal': feature})
    orchestrator.dump(folder / 'analysis.json', {'complete': True, 'findings': [], 'features': [newer]})
    client = GitHubClient('simparya/ChinesePoker', dry_run=True,
                          transport=lambda *args: (200, {}, b'[]'))
    monkeypatch.setattr(orchestrator, 'client', lambda **kwargs: client)
    monkeypatch.setenv('AI_AUTOMATION_STAGE', 'features')
    orchestrator.publish_issues(folder)
    result = orchestrator.read(folder / 'issue-results.json')
    assert result[0]['payload']['title'] == '[Feature] Original feature'
    ledger = StateManager(folder / 'state.json')
    assert task_id in ledger.state['findings']
    assert all('New top ranked' not in str(write) for write in client.write_log)


@pytest.mark.parametrize('case', ['rejected', 'other-task', 'older-attempt', 'other-start', 'published'])
def test_research_report_restores_only_matching_qa_rejection(tmp_path, monkeypatch, case):
    monkeypatch.delenv('GITHUB_STEP_SUMMARY', raising=False)
    monkeypatch.delenv('GITHUB_OUTPUT', raising=False)
    task = {'task_id': 'experiment', 'research': {'week': '2026-W50'}}
    ledger = StateManager(tmp_path / 'state.json')
    ledger.begin('experiment')
    ledger.state['tasks']['experiment']['specification'] = task
    ledger.state['research_reservations'] = {'2026-12-07': {'calls': 2, 'cents': 100}}
    ledger.save()
    orchestrator.dump(tmp_path / 'task.json', task)
    orchestrator.dump(tmp_path / 'outputs/qa-reviewer.json', {'agent': 'qa-reviewer', 'status': 'ok',
        'summary': 'Reviewed.', 'findings': [], 'features': [], 'task': None})
    orchestrator.dump(tmp_path / 'analysis.json', {'complete': True})
    orchestrator.dump(tmp_path / 'qa-tests.json', {'passed': True})  # Missing required review evidence.
    qa = StateManager(ledger.path)
    qa.state['research_reservations'].clear()
    qa.save()
    assert orchestrator.finalize(tmp_path) is None
    failed = StateManager(ledger.path).state['tasks']['experiment']
    assert failed['status'] == 'failed'

    # Restore the controller reservation and replay the earlier issue snapshot.
    orchestrator.dump(tmp_path / 'issue-state.json', ledger.state)
    current = ledger.state['tasks']['experiment']
    if case in ('older-attempt', 'other-task'):
        current['attempts'] += 1
    if case == 'other-start':
        current['started_at'] += 'Z'
    if case == 'other-task':
        orchestrator.dump(tmp_path / 'task.json', dict(task, task_id='another'))
    ledger.save()
    if case == 'published':
        orchestrator.dump(tmp_path / 'pr-state.json', {'tasks': {'experiment': {'status': 'completed'}}})
    report = orchestrator.report(tmp_path, 'daily')
    restored = StateManager(ledger.path).state
    if case == 'rejected':
        assert not report['completed'] and 'last_success_sha' not in restored
    assert restored['research_reservations'] == ledger.state['research_reservations']
    expected = {'rejected': failed, 'published': {'status': 'completed'}}.get(case, current)
    assert restored['tasks'] == {'experiment': expected}
    assert report['unfinished_tasks'] == ({} if case == 'published' else restored['tasks'])
