"""Executable Codex protocol fixtures; these do not claim a real model was invoked."""
import json
from pathlib import Path
import sys
import pytest
from automation.codex_runner import CodexRunner, isolated_environment
from automation.daily_pipeline import reproduce_findings, execute_test, safe_pytest
from automation.weekly_pipeline import rank_features
from automation.validation import validate_manifest, patch_digest
from automation.pr_manager import PRManager
from automation.github_client import GitHubClient


@pytest.fixture
def fixture_codex(tmp_path):
    program = tmp_path / 'fixture-codex'
    program.write_text('#!' + sys.executable + '\n' + '''
import json, os, pathlib, sys, time
request = json.loads(sys.stdin.read())
if request.get('timeout'):
    time.sleep(2)
output = pathlib.Path(sys.argv[sys.argv.index('--output-last-message') + 1])
pathlib.Path('observed-env.json').write_text(json.dumps(sorted(os.environ)))
if request.get('repair'):
    pathlib.Path('calculator.py').write_text('def add(a, b):\\n    return a + b  # repaired in the controlled fixture\\n')
if request.get('feature'):
    with pathlib.Path('calculator.py').open('a') as f:
        f.write('\\ndef increment(value):\\n    return add(value, 1)\\n')
value = {'agent': request['role'], 'status': 'ok', 'summary': 'Controlled executable fixture only.',
         'findings': [], 'features': [], 'task': None}
output.write_text(json.dumps(value))
print(json.dumps({'type':'turn.completed','usage':{'input_tokens':3,'output_tokens':4}}))
''')
    program.chmod(0o755)
    return program


def run_fixture(runner, root, role, **action):
    schema = root / 'schema.json'; schema.write_text('{}')
    return runner.run(role, json.dumps({'role': role, **action}), root,
                      root / ('output-' + role + '.json'), schema)


def test_replay_confirms_real_fixture_bug_and_rejects_fabricated_claim(broken_project, reproduced_bug):
    checked = reproduce_findings([reproduced_bug], broken_project)[0]
    assert checked['classification'] == 'CONFIRMED'
    assert checked['verification']['reproduced'] is True
    fabricated = dict(reproduced_bug, evidence=[{'command': ['sh', '-c', 'exit 1'],
                                               'returncode': 1, 'output': 'fabricated'}],
                      verification={'reproduced': True})
    rejected = reproduce_findings([fabricated], broken_project)[0]
    assert rejected['classification'] == 'SUSPECTED' and 'verification' not in rejected


def test_reproduction_does_not_accept_passing_or_collection_failure(broken_project, reproduced_bug):
    (broken_project / 'calculator.py').write_text('def add(a, b):\n    return a + b  # repaired before independent replay\n')
    assert reproduce_findings([reproduced_bug], broken_project)[0]['classification'] == 'SUSPECTED'
    (broken_project / 'tests/test_calculator.py').write_text('import nonexistent_fixture_package\n')
    assert reproduce_findings([reproduced_bug], broken_project)[0]['classification'] == 'SUSPECTED'


def test_reproduction_allowlist_blocks_traversal_shell_flags_and_missing_targets(broken_project):
    for command in (['sh', '-c', 'echo bad'], ['python', '-m', 'pytest', '../outside.py'],
                    ['python', '-m', 'pytest', 'tests/missing.py'],
                    ['python', '-m', 'pytest', 'tests/test_calculator.py', '--override-ini=bad']):
        assert safe_pytest(command, broken_project) is None


def test_distinct_coding_and_qa_runs_fix_controlled_defect_without_github_credentials(
        broken_project, fixture_codex, monkeypatch, valid_manifest):
    monkeypatch.setenv('GH_TOKEN', 'synthetic-write-token')
    monkeypatch.setenv('GITHUB_TOKEN', 'synthetic-second-token')
    monkeypatch.setenv('CUSTOM_SECRET', 'synthetic-other-secret')
    command = [sys.executable, '-m', 'pytest', 'tests/test_calculator.py', '-q']
    assert execute_test(command, broken_project)['returncode'] == 1
    runner = CodexRunner(fixture_codex)
    run_fixture(runner, broken_project, 'debugging-agent', repair=True)
    qa_result = execute_test(command, broken_project)
    assert qa_result['returncode'] == 0
    run_fixture(runner, broken_project, 'qa-reviewer')
    assert runner.calls == 2 and runner.tokens == 14
    seen = json.loads((broken_project / 'observed-env.json').read_text())
    assert not {'GH_TOKEN', 'GITHUB_TOKEN', 'CUSTOM_SECRET'} & set(seen)
    valid_manifest['qa']['tests'] = [qa_result]
    assert validate_manifest(valid_manifest)
    client = GitHubClient('owner/project', transport=lambda *args: (200, {}, []))
    plan = PRManager(client).publish(valid_manifest)
    assert plan['status'] == 'planned' and plan['draft'] is True
    assert client.write_log == []


def test_weekly_selection_and_controlled_feature_implementation(broken_project, fixture_codex):
    proposals = [
        {'name': 'Add increment helper', 'scores': {'user_value': 5, 'feasibility': 5,
         'reliability': 4, 'maintenance': 5, 'risk': 5}, 'acceptance_criteria': ['increment(2) returns 3']},
        {'name': 'Rewrite everything', 'scores': {'user_value': 2, 'feasibility': 1,
         'reliability': 1, 'maintenance': 1, 'risk': 1}, 'acceptance_criteria': ['No regression']},
        {'name': 'Improve examples', 'scores': {'user_value': 3, 'feasibility': 5,
         'reliability': 2, 'maintenance': 4, 'risk': 5}, 'acceptance_criteria': ['Runnable examples']},
    ]
    ranked = rank_features(proposals)
    assert ranked[0]['name'] == 'Add increment helper'
    assert ranked[0]['weighted_score'] == pytest.approx(4.8)
    runner = CodexRunner(fixture_codex)
    run_fixture(runner, broken_project, 'feature-developer', repair=True, feature=True)
    (broken_project / 'tests/test_feature.py').write_text(
        'from calculator import increment\ndef test_increment():\n    assert increment(2) == 3\n')
    result = execute_test([sys.executable, '-m', 'pytest', 'tests/test_feature.py'], broken_project)
    assert result['returncode'] == 0
    with pytest.raises(ValueError):
        rank_features(proposals[:2])


def test_codex_timeout_removes_stale_success_and_honors_call_budget(tmp_path, fixture_codex):
    runner = CodexRunner(fixture_codex, timeout=.05, max_calls=1)
    output = tmp_path / 'output-bug-hunter.json'; output.write_text('stale-success')
    with pytest.raises(TimeoutError):
        run_fixture(runner, tmp_path, 'bug-hunter', timeout=True)
    assert not output.exists()
    with pytest.raises(RuntimeError, match='budget'):
        run_fixture(runner, tmp_path, 'bug-hunter')
    assert runner.calls == 1


def test_observed_token_budget_stops_additional_codex_tasks(tmp_path, fixture_codex):
    runner = CodexRunner(fixture_codex, max_tokens=6)
    with pytest.raises(RuntimeError, match='token budget'):
        run_fixture(runner, tmp_path, 'bug-hunter')
    assert runner.tokens == 7
    with pytest.raises(RuntimeError, match='budget'):
        run_fixture(runner, tmp_path, 'bug-hunter')
