import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from automation import orchestrator as core, research
from automation.config import Config
from automation.research_ledger import BOT, PARENT_MARKER, select_plan
from automation.state_manager import StateManager
from automation.validation import validate_manifest, patch_digest

SUNDAY = datetime(2026, 11, 29, 15, tzinfo=timezone.utc)
SHA = 'a' * 40
CHECKS = {'tests': {'passed': True}, 'quality_gate': {'passed': True},
          'scanners': {name: {'status': 'completed', 'findings': 0} for name in ('dependencies', 'static')}}


def test_daily_spend_reservations_survive_restart_and_require_merged_predecessors(tmp_path, monkeypatch):
    for name, value in {'WEEKLY_CALLS': '4', 'MAX_DAILY_CENTS': '20',
                        'MAX_WEEKLY_CENTS': '20', 'CALL_CENTS': '5'}.items():
        monkeypatch.setenv('AI_RESEARCH_' + name, value)
    plan = select_plan(core.read(core.ROOT / 'config/dealer_research.json'), SHA, SUNDAY)
    issue = {'state': 'open', 'user': {'login': BOT}, 'body': PARENT_MARKER + json.dumps(plan) + ' -->'}
    repo = {'full_name': 'owner/project'}
    context = {'base': plan['challenger_branch'], 'repository': 'owner/project',
               'issues': [issue], 'pulls': [], 'github_observed': True}
    config = Config(enabled=True, stage='features', max_agent_calls=2)
    path = tmp_path / 'state.json'
    def decide(day, manual=False):
        return research.decision(context, CHECKS, StateManager(path), config, 'daily', key_available=True,
                                 manual=manual, allow_paid=False, now=SUNDAY + timedelta(days=day))
    assert not decide(0)['run_ai']
    assert not decide(1, manual=True)['run_ai']
    first = decide(1)
    assert first['run_ai'] and first['research_task']['research_task'] == 'day-1'
    assert not decide(1)['run_ai']
    context['research_publication_pending'] = True
    assert 'original approved artifact' in decide(2)['reason']
    context.pop('research_publication_pending')
    context['pulls'].append({'head': {'ref': first['research_task']['branch'], 'repo': repo},
                             'base': {'ref': plan['challenger_branch'], 'repo': repo},
                             'number': 1, 'state': 'open'})
    assert not decide(2)['run_ai']
    context['pulls'][-1].update(state='closed', merged_at='fixture', merge_commit_sha='b' * 40)
    assert decide(2)['research_task']['research_task'] == 'day-2'
    context['pulls'].append({'head': {'ref': f"research/{plan['research_week']}/day-2", 'repo': repo},
                             'base': {'ref': plan['challenger_branch'], 'repo': repo}, 'number': 2,
                             'state': 'closed', 'merged_at': 'fixture', 'merge_commit_sha': 'c' * 40})
    assert 'budget exhausted' in decide(3)['reason']
    assert not decide(6)['run_ai']


def test_research_manifests_never_target_main_or_edit_production(valid_manifest):
    branch = 'research/2026-49/day-1'
    target = 'research/2026-49-pruning'
    proposal = dict(valid_manifest, branch=branch, base=target,
                    changes=[{'path': 'agents/research_candidate.py', 'content': 'EXPERIMENTAL = True\n'}])
    proposal['patch_sha256'] = proposal['qa']['patch_sha256'] = patch_digest(proposal['changes'])
    validate_manifest(proposal, target)
    with pytest.raises(ValueError):
        validate_manifest(dict(proposal, base='main'))
    with pytest.raises(ValueError, match='experimental'):
        validate_manifest(dict(proposal, changes=[{'path': 'agents/orchestrator.py', 'content': 'pass'}]), target)


def test_rewound_integration_head_does_not_reuse_merged_task_evidence():
    plan = {'champion_commit': SHA, 'tasks': [{'id': 'day-1'}]}
    status = {'day-1': {'status': 'merged', 'merge_commit': 'b' * 40}}
    research.verify_integration_head(plan, status, 'b' * 40)
    with pytest.raises(ValueError, match='last authoritative merge'):
        research.verify_integration_head(plan, status, SHA)


def test_publisher_reconciles_the_exact_task_and_approved_scope(monkeypatch):
    from automation import research_ledger

    plan = select_plan(core.read(core.ROOT / 'config/dealer_research.json'), SHA, SUNDAY)
    context = {'base': plan['challenger_branch'], 'base_sha': SHA, 'repository': 'owner/project',
               'github_observed': True, 'pulls': []}
    monday = SUNDAY + timedelta(days=1)
    monkeypatch.setattr(research_ledger, 'local_date', lambda now=None: monday.date())
    task = research_ledger.next_task(plan, context, now=monday)
    monkeypatch.setattr(research, 'remote_plan', lambda api: plan)
    monkeypatch.setattr(research, 'ref_sha', lambda api, branch: SHA)
    monkeypatch.setattr(research, 'assert_experimental_diff', lambda api, base, head: None)
    api = SimpleNamespace(repository='owner/project', list_pulls=lambda state: [])
    assert research.bind_remote_target(api, task, context, [{'path': task['affected_files'][0]}]) == plan
    with pytest.raises(ValueError, match='no longer next'):
        research.bind_remote_target(api, dict(task, branch=task['branch'][:-1] + '2'), context)
    with pytest.raises(ValueError, match='active task scope'):
        research.bind_remote_target(api, task, context, [{'path': 'docs/research/another-task.md'}])


def test_saturday_uses_merged_heads_and_recovers_an_integration_draft(tmp_path, monkeypatch):
    plan = select_plan(core.read(core.ROOT / 'config/dealer_research.json'), SHA, SUNDAY)
    challenger = 'b' * 40
    args = SimpleNamespace(run_dir=tmp_path)
    statuses = {task['id']: {'status': 'merged', 'merge_commit': challenger, 'pr_number': i}
                for i, task in enumerate(plan['tasks'], 1)}
    repo = {'full_name': 'owner/project'}
    pulls = []

    def create(method, path, payload):
        assert method == 'POST' and path == '/repos/owner/project/pulls'
        assert payload['draft'] and payload['base'] == 'main'
        saved = json.loads(payload['body'].split('```json')[1].split('```')[0])
        assert saved == report
        verify_artifact(saved)
        pulls.append({'head': {'ref': plan['challenger_branch'], 'repo': repo},
                      'base': {'ref': 'main', 'repo': repo}})

    api = SimpleNamespace(repository=repo['full_name'], list_pulls=lambda state: pulls, request=create)
    monkeypatch.setattr(core, 'client', lambda write: api)
    monkeypatch.setattr(research, 'remote_plan', lambda api: plan)
    monkeypatch.setattr(research, 'snapshot', lambda api, plan: statuses)
    monkeypatch.setattr(research, 'ref_sha', lambda api, branch: challenger)
    monkeypatch.setattr(research, 'assert_experimental_diff', lambda api, base, head: None)
    report = dict(champion_sha=SHA, challenger_sha=challenger, referee_sha=SHA, purpose='smoke',
                  rules={}, seed=82001, deals=3, budget=4, manifest_sha256='f' * 64,
                  methods={'challenger': 'experimental'}, environment={}, opponent_policies={},
                  hypothetical_mixture={}, opponent_mc_budget=4, paired={}, by_population={},
                  elapsed_seconds=4, policies={name: {'illegal_arrangements': 0}
                                               for name in ('champion', 'challenger')})
    from automation.research_identity import digest_json, experiment_identity, verify_artifact
    monkeypatch.setattr(core, 'git', lambda *args: SHA)
    report.update(version=2, max_seconds=180, populations=['mixed'], limitations=['Smoke only'],
                  command_template=['python', '-m', 'evaluation.research', '--max-seconds', '180'])
    report.update(experiment_identity(report))
    report['report_sha256'] = digest_json(report)
    config = Config(enabled=True, dry_run=False, stage='features')
    core.dump(tmp_path / 'benchmark.json', dict(report, elapsed_seconds=5))
    with pytest.raises(ValueError, match='checksum'):
        research.integrate(core, args, config)
    assert pulls == []
    core.dump(tmp_path / 'benchmark.json', report)
    for _ in range(2):
        research.integrate(core, args, config)
    assert len(pulls) == 1
    core.dump(tmp_path / 'benchmark.json', dict(report, challenger_sha='c' * 40))
    with pytest.raises(ValueError, match='stale'):
        research.integrate(core, args, config)


def test_isolated_checks_transfer_only_pinned_success(tmp_path, monkeypatch):
    from automation import budget
    worker, ledger = tmp_path / 'worker', tmp_path / 'ledger'
    worker.mkdir()
    core.dump(ledger / 'context.json', {'base_sha': SHA})
    core.dump(ledger / 'state.json', {'research_reservations': {'day': {'calls': 2}}})
    original = (ledger / 'state.json').read_bytes()
    result = dict(CHECKS, tests={'passed': True, 'count': 42, 'failed_ids': ['discard']})
    output = {}
    monkeypatch.setattr(core, 'outputs', lambda **values: output.update(values))
    monkeypatch.setattr(core, 'git', lambda *args: SHA)

    def run_checks(folder, mode, *, research):
        assert research
        core.dump(folder / 'state.json', {'research_reservations': {}})
        return result

    monkeypatch.setattr(budget, 'run_checks', run_checks)
    budget.research_checks(worker)
    assert output == {'summary': SHA + ':42'}
    monkeypatch.setenv('RESEARCH_SUMMARY', SHA + ':' + output['summary'])
    budget.accept_research_checks(ledger)
    assert research.healthy(core.read(ledger / 'checks.json'))
    assert (ledger / 'state.json').read_bytes() == original
    output.clear()
    result['quality_gate'] = {'passed': False}
    with pytest.raises(SystemExit):
        budget.research_checks(worker)
    assert not output


@pytest.mark.parametrize('summary', ['', 'b' * 40 + ':10', SHA + ':0', SHA + ':1\nstate=bad',
                                     SHA + ':1000000000', SHA + ':-1', SHA + ':１'])
def test_research_controller_rejects_unbound_results(tmp_path, monkeypatch, summary):
    from automation import budget
    core.dump(tmp_path / 'context.json', {'base_sha': SHA})
    monkeypatch.setattr(core, 'git', lambda *args: SHA)
    monkeypatch.setenv('RESEARCH_SUMMARY', SHA + ':' + summary)
    with pytest.raises(ValueError, match='research preflight'):
        budget.accept_research_checks(tmp_path)
    assert not (tmp_path / 'checks.json').exists()


def test_research_context_reads_frozen_git_data_from_pinned_controller(tmp_path, monkeypatch):
    main = 'b' * 40
    for key, value in {'AI_RESEARCH_MODE': 'true', 'RESEARCH_BASE': 'research/2026-49-pruning',
                       'RESEARCH_MAIN_SHA': main, 'RESEARCH_HEAD_SHA': SHA}.items():
        monkeypatch.setenv(key, value)
    commands = {('rev-parse', 'HEAD'): main, ('rev-parse', SHA + '^{commit}'): SHA,
                ('ls-tree', '-r', '--name-only', SHA): 'tests/test_research_candidate.py',
                ('log', '-10', '--oneline', SHA): 'frozen history'}
    monkeypatch.setattr(core, 'git', lambda *args: commands[args])
    monkeypatch.setattr(core, 'client', lambda: SimpleNamespace(
        list_issues=lambda **kw: [], list_pulls=lambda **kw: [], request=lambda *args: {}))
    context = core.prepare(tmp_path, 'daily')
    assert context['base_sha'] == SHA and context['github_observed']
    assert context['tracked_files'] == ['tests/test_research_candidate.py']
    assert context['recent_commits'] == 'frozen history'
    monkeypatch.setenv('RESEARCH_MAIN_SHA', SHA)
    with pytest.raises(ValueError, match='Unpinned'):
        core.prepare(tmp_path, 'daily')


@pytest.mark.parametrize('failure,code', [('scanner', 25), ('quality', 24)])
def test_research_stops_before_experimental_tests_on_independent_failure(tmp_path, monkeypatch, failure, code):
    from automation import budget, qa_gate, security_scan
    monkeypatch.setattr(security_scan, 'scan', lambda root: {} if failure == 'scanner' else CHECKS['scanners'])
    monkeypatch.setattr(qa_gate, 'run_gate', lambda root, mode: {'passed': False})
    monkeypatch.setattr(budget.subprocess, 'Popen', lambda *a, **kw: pytest.fail('unexpected test execution'))
    with pytest.raises(SystemExit) as stopped:
        budget.run_checks(tmp_path, research=True)
    assert stopped.value.code == code


def test_research_rejects_failing_junit_even_when_process_exits_zero(tmp_path, monkeypatch):
    from automation import budget, qa_gate, security_scan
    monkeypatch.setattr(security_scan, 'scan', lambda root: CHECKS['scanners'])
    monkeypatch.setattr(qa_gate, 'run_gate', lambda root, mode: CHECKS['quality_gate'])
    monkeypatch.setattr(budget, 'source_digest', lambda root: SHA)

    def fake_pytest(*args, **kwargs):
        (tmp_path / 'preflight-tests.xml').write_text(
            '<testsuite><testcase name="failure"><failure/></testcase></testsuite>')
        return SimpleNamespace(returncode=0, communicate=lambda timeout: None)

    monkeypatch.setattr(budget.subprocess, 'Popen', fake_pytest)
    assert not research.healthy(budget.run_checks(tmp_path, research=True))
