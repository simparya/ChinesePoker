"""Local boundary tests. Neither Docker nor network requests are required."""
import json
import os
from pathlib import Path
import re
import subprocess

import pytest
import yaml

from automation import security_scan

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize('evaluate', ['true', 'false'])
def test_due_preflight_mounts_only_trusted_inputs_online(tmp_path, evaluate):
    job = yaml.safe_load((ROOT / '.github/workflows/ai-budget.yml').read_text())['jobs']['research-preflight']
    assert job['if'] == "needs.gate.outputs.due == 'true' && needs.gate.outputs.research_base != ''"
    main, prepare, tip, _, verify = job['steps']
    for step, ref in ((main, 'main_sha'), (tip, 'base_sha')):
        assert step['with']['ref'] == '${{ needs.gate.outputs.' + ref + ' }}'
        assert step['with']['fetch-depth'] == 1
        assert step['with']['persist-credentials'] is False
    assert prepare['env']['EVALUATE'] == verify['env']['EVALUATE']
    assert all('if' not in step for step in job['steps'])
    env = dict(os.environ, HEAD_SHA='a'*40, MAIN_SHA='b'*40, EVALUATE=evaluate,
               GITHUB_WORKSPACE=str(tmp_path), RUNNER_TEMP=str(tmp_path),
               GITHUB_OUTPUT=str(tmp_path/'output'), GITHUB_STEP_SUMMARY=str(tmp_path/'report'))
    mock = r"""
    docker() {
        echo "$*" >> "$RUNNER_TEMP/calls"
        if [[ "${!#}" == baseline ]]; then printf 'summary=%s:1\n' "$MAIN_SHA"; fi
    }
    """
    for step in (prepare, verify):
        subprocess.run(['bash', '-eo', 'pipefail', '-c', mock + step['run']], env=env, check=True)
    online, baseline, experiment = (tmp_path/'calls').read_text().splitlines()
    assert online.endswith(' prepare') and online.count('--mount ') == 2
    assert f"src={tmp_path}/{main['with']['path']},dst=/controller,readonly" in online
    assert 'experiment' not in online and env['HEAD_SHA'] not in online
    for call, source in ((baseline, main), (experiment, tip)):
        assert '--network=none' in call and '--pull=never' in call
        assert call.count('--mount ') == call.count(',readonly') == 4
        assert f"src={tmp_path}/{source['with']['path']},dst=/snapshot,readonly" in call
        assert f'src={tmp_path}/prepared,dst=/prepared,readonly' in call


@pytest.mark.parametrize('evaluate', ['true', 'false'])
def test_frozen_checkout_has_no_install_and_keeps_saturday_behavior(tmp_path, evaluate):
    # Exercise the shell with a real detached checkout and a recording Python stub.
    snapshot = tmp_path/'snapshot'
    snapshot.mkdir()
    for spec in ('requirements.txt', 'requirements-play.txt', 'public_web/requirements.txt',
                 'automation/requirements.txt'):
        (snapshot/spec).parent.mkdir(exist_ok=True)
        (snapshot/spec).write_bytes((ROOT/spec).read_bytes())

    def git(*args):
        return subprocess.check_output(['git', *args], cwd=snapshot, text=True).strip()

    git('init', '-q')
    git('add', '.')
    git('-c', 'user.name=Fixture', '-c', 'user.email=test@example.org', 'commit', '-qm', 'fixture')
    git('checkout', '--detach', '-q')
    script = (ROOT/'automation/research_preflight.sh').read_text()
    # Rebase absolute container paths onto the local fixture.
    script = re.sub(r'/(snapshot|prepared|tmp|controller)\b',
                    lambda m: str(ROOT if m[1] == 'controller' else tmp_path/m[1]), script)
    stub = tmp_path/'python'
    stub.write_text('#!/bin/bash\necho "$*" >> "$LOG"\n')
    stub.chmod(0o755)
    env = dict(os.environ, HEAD_SHA=git('rev-parse', 'HEAD'), EVALUATE=evaluate,
               LOG=str(tmp_path/'log'), PATH=f"{tmp_path}:{os.environ['PATH']}")
    (tmp_path/'prepared').mkdir()
    subprocess.run(['bash', '-c', script, 'script', 'prepare'], env=env, check=True)
    installed = (tmp_path/'log').read_text()
    assert 'pip install' in installed and 'pip_audit' in installed
    assert ('requirements-dev.txt' in installed) == (evaluate == 'false')
    (tmp_path/'log').write_text('')
    subprocess.run(['bash', '-c', script, 'script', 'research'], env=env, check=True)
    calls = (tmp_path/'log').read_text()
    assert 'pip' not in calls
    assert ('mypy --config-file' in calls) == (evaluate == 'false')
    assert 'automation.budget research-checks' in calls


@pytest.mark.parametrize('entries,accepted', [
    (None, False), ([], False), ([{}], False), ([{'vulns': ['finding']}], False),
    ([{'vulns': []}], True),
])
def test_readonly_audit_fails_closed_and_bandit_still_runs(tmp_path, monkeypatch, entries, accepted):
    from automation.orchestrator import clean_qa_scanners
    report = tmp_path/'audit.json'
    if entries is not None:
        report.write_text(json.dumps({'dependencies': entries}))
    calls = []

    class Scanner:
        returncode = 0

        def __init__(self, command, **kwargs):
            calls.append(command[2])

        def communicate(self, timeout):
            return '{"results": []}', ''

    monkeypatch.setattr(security_scan.subprocess, 'Popen', Scanner)
    result = security_scan.scan(tmp_path, dependency_report=report)
    assert clean_qa_scanners(result) is accepted
    assert calls == ['bandit']
