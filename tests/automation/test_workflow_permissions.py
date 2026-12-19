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
