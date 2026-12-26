from datetime import datetime, timezone
from pathlib import Path
import re
from zoneinfo import ZoneInfo
import yaml

ROOT = Path(__file__).resolve().parents[2]


def workflow(name):
    return yaml.safe_load((ROOT / '.github/workflows' / name).read_text())


def test_model_jobs_have_no_github_write_credentials_and_publishers_run_no_agents():
    pipeline = workflow('ai-engineering.yml')
    assert pipeline['permissions'] == {}
    for name, job in pipeline['jobs'].items():
        steps = job.get('steps', [])
        ai_steps = [step for step in steps if str(step.get('uses', '')).startswith('openai/codex-action@')]
        if ai_steps:
            assert all(value != 'write' for value in job.get('permissions', {}).values()), name
            for step in steps:
                assert 'GH_TOKEN_WRITE' not in step.get('env', {})
            for step in ai_steps:
                assert re.fullmatch(r'openai/codex-action@[0-9a-f]{40}', step['uses'])
                assert step['with']['safety-strategy'] == 'drop-sudo'
                assert step['with']['permission-profile'] in (':workspace', ':read-only')
                timeout = step.get('timeout-minutes', 0)
                assert ((type(timeout) in (int, float) and timeout > 0)
                        or timeout == '${{ fromJSON(needs.gate.outputs.agent_timeout_minutes) }}')
        if name in ('publish-issues', 'publish-prs'):
            assert not ai_steps
            assert 'dry_run' in job['if'] and "'false'" in job['if']
            assert all('OPENAI_API_KEY' not in str(step) for step in steps)
        for step in steps:
            if str(step.get('uses', '')).startswith('actions/checkout@'):
                assert step.get('with', {}).get('persist-credentials') is False
    assert pipeline['jobs']['publish-issues']['permissions'] == {'contents': 'read', 'issues': 'write'}
    assert pipeline['jobs']['publish-prs']['permissions'] == {'contents': 'write', 'pull-requests': 'write'}


def test_schedules_cover_indianapolis_dst_without_concurrent_daily_weekly_writers():
    zone = ZoneInfo('America/Indiana/Indianapolis')
    for name, local_hour in (('ai-daily-maintenance.yml', 8), ('ai-weekly-development.yml', 10)):
        value = workflow(name)
        events = value.get('on', value.get(True))
        scheduled = set()
        for schedule in events['schedule']:
            scheduled.update(int(hour) for hour in schedule['cron'].split()[1].split(','))
        for month in (1, 7):
            required_hour = datetime(2026, month, 4, local_hour, tzinfo=zone).astimezone(timezone.utc).hour
            assert required_hour in scheduled
        assert value['concurrency']['group'] == 'ai-engineering-${{ github.repository }}'
        assert value['concurrency']['cancel-in-progress'] is False
        assert 'workflow_dispatch' in events
    gate = workflow('ai-engineering.yml')['jobs']['gate']
    script = '\n'.join(str(step.get('run', '')) for step in gate['steps'])
    assert 'America/Indiana/Indianapolis' in script
    assert 'correct_time' in script and 'now.weekday() == 6' in script


def test_untrusted_pr_validation_never_gets_secrets_or_write_permissions():
    validation = workflow('ai-pr-validation.yml')
    events = validation.get('on', validation.get(True))
    assert 'pull_request_target' not in events
    assert 'pull_request' in events
    for job in validation['jobs'].values():
        assert all(value != 'write' for value in job.get('permissions', {}).values())
        assert all('secrets.' not in str(step) for step in job['steps'])


def test_dynamic_model_timeout_and_call_ceiling_are_validated_before_execution(tmp_path):
    import os
    import subprocess
    import sys
    pipeline = workflow('ai-engineering.yml')
    gate_step = next(step for step in pipeline['jobs']['gate']['steps'] if step.get('id') == 'gate')
    shell = gate_step['run']
    script = shell.split("python - <<'PY'\n", 1)[1].rsplit('\nPY', 1)[0]
    def execute(mode, calls, timeout):
        output = tmp_path / 'outputs'; output.write_text('')
        summary = tmp_path / 'summary'; summary.write_text('')
        env = {**os.environ, 'PIPELINE_MODE': mode, 'AI_AUTOMATION_STAGE': 'readonly',
               'AI_AUTOMATION_ENABLED': 'true', 'EVENT_NAME': 'workflow_dispatch',
               'AI_AUTOMATION_DRY_RUN': 'true', 'CODEX_KEY': 'synthetic-fixture-key',
               'AI_MAX_AGENT_CALLS': str(calls), 'AI_AGENT_TIMEOUT_MINUTES': str(timeout),
               'GITHUB_OUTPUT': str(output), 'GITHUB_STEP_SUMMARY': str(summary)}
        result = subprocess.run([sys.executable, '-c', script], env=env, capture_output=True, text=True)
        return result, output.read_text()
    for timeout in (0, 16, 'invalid'):
        result, _ = execute('daily', 12, timeout)
        assert result.returncode != 0
    for mode, minimum in (('daily', 8), ('weekly', 9)):
        result, output = execute(mode, minimum - 1, 10)
        assert result.returncode == 0 and 'ready=false' in output
        result, output = execute(mode, minimum, 10)
        assert result.returncode == 0 and 'ready=true' in output
        assert 'agent_timeout_minutes=10' in output


def test_static_checks_use_explicit_policy_before_tests_and_draft_approval():
    steps = workflow('ai-pr-validation.yml')['jobs']['validate']['steps']
    commands = [step.get('run', '') for step in steps]
    install = next(i for i, cmd in enumerate(commands) if '-r requirements-dev.txt' in cmd)
    pytest_index = next(i for i, cmd in enumerate(commands) if '-m pytest' in cmd)
    for cmd in ('python -I -m ruff check --config pyproject.toml .',
                'python -I -m mypy --config-file pyproject.toml'):
        index = commands.index(cmd)
        assert install < index < pytest_index and not steps[index].get('continue-on-error')
    for name in ('ai-budget.yml', 'ai-engineering.yml'):
        commands = [step.get('run', '') for step in workflow(name)['jobs']['qa']['steps']]
        install = next(i for i, cmd in enumerate(commands) if '-r requirements-dev.txt' in cmd)
        check = next(i for i, cmd in enumerate(commands) if 'orchestrator qa-check' in cmd)
        finalize = next(i for i, cmd in enumerate(commands) if 'orchestrator finalize' in cmd)
        assert install < check < finalize


def test_frozen_research_uses_pinned_controller_before_spending_and_in_qa(tmp_path):
    import os
    import subprocess
    import sys

    jobs = workflow('ai-budget.yml')['jobs']
    checks, qa = (jobs[job]['steps'] for job in ('research-preflight', 'qa'))
    assert checks[0]['with']['ref'] == '${{ needs.gate.outputs.main_sha }}'
    assert qa[0]['with']['ref'] == '${{ needs.gate.outputs.base_sha }}'
    setup = next(step for step in qa if 'git worktree add' in step.get('run', ''))
    assert setup['if'] == "needs.gate.outputs.research_base != ''"
    assert setup['env'] == {'MAIN_SHA': '${{ needs.gate.outputs.main_sha }}',
                            'HEAD_SHA': '${{ needs.gate.outputs.base_sha }}'}
    verify = next(step for step in checks if step.get('id') == 'verify')
    assert verify['env'] == {'MAIN_SHA': '${{ needs.gate.outputs.main_sha }}',
                             'HEAD_SHA': '${{ needs.gate.outputs.base_sha }}',
                             'EVALUATE': '${{ needs.gate.outputs.research_evaluate }}'}
    assert 'docker run --rm' in verify['run'] and verify['run'].count(',readonly') == 4
    assert 'cache: pip' not in (ROOT / '.github/workflows/ai-budget.yml').read_text()
    script = (ROOT / 'automation/research_preflight.sh').read_text()
    draft = script.split('if [[ "$1" == research && "$EVALUATE" != true ]]; then', 1)[1].split('  fi', 1)[0]
    assert 'requirements-dev.txt' in script.split('cd /tmp')[0] and 'mypy --config-file' in draft
    assert script.index('git checkout --detach') < script.index(draft) < script.index('budget research-checks')
    assert qa.index(setup) < next(i for i, step in enumerate(qa) if 'orchestrator apply-patch' in step.get('run', ''))

    # A frozen branch has its own controller and no development requirements.
    repo = tmp_path / 'research'
    repo.mkdir()

    def git(*args):
        return subprocess.check_output(['git', *args], cwd=repo, text=True).strip()

    git('init', '-q')
    git('config', 'user.name', 'Fixture')
    git('config', 'user.email', 'fixture@example.org')
    (repo / 'automation').mkdir()
    (repo / 'automation/__init__.py').write_text('raise RuntimeError("frozen controller imported")')
    (repo / 'requirements.txt').touch()
    git('add', '.')
    git('commit', '-qm', 'frozen')
    frozen = git('rev-parse', 'HEAD')
    (repo / 'automation/__init__.py').write_text('')
    (repo / 'requirements-dev.txt').touch()
    (repo / 'pyproject.toml').touch()
    git('add', '.')
    git('commit', '-qm', 'controller')
    main = git('rev-parse', 'HEAD')
    git('switch', '--detach', frozen)
    env_file = tmp_path / 'env'
    env = dict(os.environ, RUNNER_TEMP=str(tmp_path), GITHUB_WORKSPACE=str(repo),
               GITHUB_ENV=str(env_file), HEAD_SHA=frozen, MAIN_SHA=main)
    # Exercise the actual setup without installing dependencies or making network calls.
    script = 'python() { test -f requirements-dev.txt && test -f pyproject.toml; }\n' + setup['run']
    subprocess.run(['bash', '-ec', script], cwd=repo, env=env, check=True)
    env.update(line.split('=', 1) for line in env_file.read_text().splitlines())
    subprocess.run([sys.executable, '-c',
                    'import automation, os; from pathlib import Path; '
                    'assert Path(automation.__file__).parents[1] == Path(os.environ["RUNNER_TEMP"]) / "research-qa"; '
                    'assert Path(os.environ["AI_RESEARCH_WORKSPACE"]) == Path.cwd()'],
                   cwd=repo, env=env, check=True)
    assert git('rev-parse', 'HEAD') == frozen
    assert not (repo / 'requirements-dev.txt').exists()
    assert not git('status', '--porcelain')


def test_research_preflight_cannot_share_the_budget_ledger():
    jobs = workflow('ai-budget.yml')['jobs']
    worker, controller = jobs['research-preflight'], jobs['checks']
    assert worker['permissions'] == {'contents': 'read'}
    assert worker['outputs'] == {'summary': '${{ steps.verify.outputs.summary }}'}
    assert worker['needs'] == 'gate'
    for step in worker['steps']:
        assert 'artifact' not in step.get('uses', '')
        assert 'state.json' not in str(step) and 'orchestrator restore' not in str(step)
    assert 'research-preflight' in controller['needs']
    assert "needs.research-preflight.result == 'success'" in controller['if']
    assert "needs.research-preflight.result == 'skipped'" in controller['if']
    steps = controller['steps']
    assert 'needs.gate.outputs.main_sha' in steps[0]['with']['ref']
    for step in steps:
        cmd = step.get('run', '')
        if 'pip install' in cmd or 'budget checks ' in cmd:
            assert step['if'] == "needs.gate.outputs.research_base == ''"
    accept = next(s for s in steps if 'accept-research-checks' in s.get('run', ''))
    assert accept['env']['RESEARCH_SUMMARY'] == '${{ needs.research-preflight.outputs.summary }}'
    assert steps.index(accept) < next(i for i, s in enumerate(steps) if s.get('id') == 'decide')
    reserve = next(s for s in steps if s.get('id') == 'reserve')
    assert "hashFiles('.ai-run/restore-warning.json') == ''" in reserve['if']
    assert reserve['with']['if-no-files-found'] == 'error'
    for key in ('reservation_saved', 'run_ai'):
        assert "steps.reserve.outcome == 'success'" in controller['outputs'][key]
    report = jobs['report']['steps']
    downloads = [s for s in report if 'download-artifact' in s.get('uses', '')]
    assert downloads[-1]['with']['name'] == 'ai-budget-reservation'
    assert "needs.checks.outputs.reservation_saved == 'true'" in downloads[-1]['if']
    assert "needs.checks.outputs.reservation_saved == 'true'" in report[-1]['if']
    assert "steps.reservation.outcome == 'success'" in report[-1]['if']


def test_only_pinned_container_summary_reaches_runner(tmp_path):
    import os
    import subprocess

    steps = workflow('ai-budget.yml')['jobs']['research-preflight']['steps']
    verify = next(step for step in steps if step.get('id') == 'verify')
    head = 'a' * 40
    output = tmp_path / 'output'
    main = 'c' * 40
    report = tmp_path / 'report'
    env = dict(os.environ, MAIN_SHA=main, HEAD_SHA=head, EVALUATE='false',
               GITHUB_STEP_SUMMARY=str(report), GITHUB_WORKSPACE=str(tmp_path),
               RUNNER_TEMP=str(tmp_path), GITHUB_OUTPUT=str(output))
    script = """
    docker() {
        if [[ "${!#}" == baseline ]]; then
            printf '%b' "$RESULT"
            return "$EXIT"
        fi
        printf 'summary=%s:999\\n' "$HEAD_SHA"
        return "$TIP_EXIT"
    }
    """ + verify['run']
    expected = f'summary={main}:42'
    for result, status in [(expected, 1), ('', 0), (expected + '\nextra=value', 0),
                           ('summary=' + head + ':42', 0), (expected + '0' * 1000, 0),
                           (expected + '\n' * 100 + 'extra', 0), (expected + r'\0', 0), (expected, 0)]:
        output.write_text('')
        proc = subprocess.run(['bash', '-eo', 'pipefail', '-c', script],
                              env=dict(env, RESULT=result + '\n', EXIT=str(status), TIP_EXIT='0'))
        success = not status and result == expected
        assert (proc.returncode == 0) == success
        assert output.read_text() == (f'summary={head}:{main}:42\n' if success else '')
    for code, reason in [(125, 'container startup'), (21, 'dependency installation'), (22, 'type check'),
                         (23, 'tests'), (24, 'quality gate'), (25, 'security scan')]:
        output.write_text('')
        report.write_text('')
        proc = subprocess.run(['bash', '-eo', 'pipefail', '-c', script],
                              env=dict(env, RESULT=expected + '\n', EXIT='0', TIP_EXIT=str(code)))
        assert proc.returncode != 0 and not output.read_text()
        assert report.read_text() == f'Research preflight failed — research — {reason}\n'


def test_research_evaluation_checks_event_commit_before_install():
    import subprocess

    jobs = workflow('ai-budget.yml')['jobs']
    pin, checkout = jobs['gate']['steps'][:2]
    assert checkout['with']['ref'] == '${{ steps.pin.outputs.ref || github.event.repository.default_branch }}'
    assert pin['env']['DEFAULT_BRANCH'] == '${{ github.event.repository.default_branch }}'
    assert jobs['research-integration']['steps'][0]['with']['ref'] == '${{ needs.gate.outputs.main_sha }}'
    for branch, expected in [('main', 'a' * 40), ('Main', 'main'), ('topic', 'main')]:
        env = dict(DEFAULT_BRANCH='main', GITHUB_REF='refs/heads/' + branch, GITHUB_SHA='a' * 40,
                   GITHUB_OUTPUT='/dev/stdout')
        assert subprocess.check_output(['bash', '-ec', pin['run']], env=env, text=True).strip() == 'ref=' + expected
    steps = jobs['research-evaluation']['steps']
    assert steps[0]['with'] == {'ref': '${{ github.sha }}', 'fetch-depth': 0, 'persist-credentials': False}
    guard = steps[1]
    assert guard['env'] == {'MAIN_SHA': '${{ needs.gate.outputs.main_sha }}'}
    head = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
    for sha, allowed in [(head, True), ('0' * 40, False), ('', False)]:
        result = subprocess.run(['bash', '-ec', guard['run']], cwd=ROOT, env={'MAIN_SHA': sha})
        assert (result.returncode == 0) == allowed
