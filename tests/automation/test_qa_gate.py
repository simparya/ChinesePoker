"""Independent regression checks for the deterministic QA gate."""
from pathlib import Path
import sys

import pytest

from automation import orchestrator, qa_gate, security_scan


def test_compilation_checks_syntax_without_importing_candidate(tmp_path):
    source = tmp_path / 'candidate.py'
    source.write_text("raise RuntimeError('do not import this module')\n")
    assert qa_gate.run_gate(tmp_path)['passed']
    source.write_text('def invalid(:\n')
    assert not qa_gate.run_gate(tmp_path)['passed']


def test_browser_tests_are_mandatory_when_present(tmp_path, monkeypatch):
    suite = tmp_path / 'tests/web/ui.test.cjs'
    suite.parent.mkdir(parents=True)
    suite.write_text('')
    monkeypatch.setattr(qa_gate.shutil, 'which', lambda tool: None)
    result = qa_gate.run_gate(tmp_path)
    assert not result['passed']
    assert any(check['status'] == 'unavailable' for check in result['checks'])


def test_missing_browser_suite_does_not_pass_a_public_app(tmp_path):
    page = tmp_path / 'public_web/index.html'
    page.parent.mkdir()
    page.touch()
    assert not qa_gate.run_gate(tmp_path)['passed']


def test_weekly_domain_suite_is_required_for_game_repository(tmp_path):
    (tmp_path / 'game').mkdir()
    assert qa_gate.run_gate(tmp_path, 'daily')['passed']
    weekly = qa_gate.run_gate(tmp_path, 'weekly')
    assert not weekly['passed']
    assert any(check['name'] == 'poker domain verification' and check['status'] == 'unavailable'
               for check in weekly['checks'])


@pytest.mark.parametrize('tap,report', [
    (True, '# pass 0\n# fail 0\n# cancelled 0\n# skipped 1\n# todo 0\n'),
    (False, '1 passed, 1 skipped in 0.01s\n'),
    (False, '1 skipped in 0.01s\n'),
])
def test_runner_rejects_skipped_tests_despite_zero_process_status(tmp_path, tap, report):
    command = [sys.executable, '-c', f'print({report!r})']
    if tap:
        command.append('--test-reporter=tap')
    result = qa_gate._run('fixture', command, tmp_path)
    assert result['status'] == 'failed'
    assert result['returncode'] != 0


def test_runner_removes_credentials_from_fixed_test_process(tmp_path, monkeypatch):
    for key in ('OPENAI_API_KEY', 'GITHUB_TOKEN', 'GH_TOKEN_WRITE'):
        monkeypatch.setenv(key, 'synthetic')
    script = (
        'import os; '
        'assert not {"OPENAI_API_KEY", "GITHUB_TOKEN", "GH_TOKEN_WRITE"} & os.environ.keys(); '
        'print("1 passed in 0.02s")'
    )
    assert qa_gate._run('fixture', [sys.executable, '-c', script], tmp_path)['status'] == 'passed'


def test_runner_reports_unavailable_and_timeout(tmp_path):
    unavailable = qa_gate._run('missing', [str(tmp_path / 'missing-binary')], tmp_path)
    assert unavailable['status'] == 'unavailable'
    timed_out = qa_gate._run('timeout', [sys.executable, '-c', 'import time; time.sleep(5)'],
                             tmp_path, timeout=0.05)
    assert timed_out['status'] == 'failed'
    assert timed_out['returncode'] == 124


@pytest.mark.parametrize('code, status', [(0, 'passed'), (2, 'failed')])
def test_non_test_runner_uses_process_status_without_pytest_summary(tmp_path, code, status):
    command = [sys.executable, '-c', f'print("Type check complete"); raise SystemExit({code})']
    result = qa_gate._run('type check', command, tmp_path, require_test_summary=False)
    assert (result['status'], result['returncode']) == (status, code)


@pytest.mark.parametrize('scanner,code', [('unavailable', 0), ('completed', 1), ('completed', 0)])
def test_qa_requires_mypy_and_scanners_and_removes_stale_manifest(tmp_path, monkeypatch, scanner, code):
    run = tmp_path / 'run'
    run.mkdir()
    tests = tmp_path / 'tests'
    tests.mkdir()
    (tests / 'test_candidate.py').touch()
    orchestrator.dump(run / 'changes.json', [])
    orchestrator.dump(run / 'pr-manifest.json', {'stale': True})
    monkeypatch.setattr(orchestrator, 'ROOT', tmp_path)
    monkeypatch.setattr(orchestrator, 'execute_test',
                        lambda command, root, timeout: {'command': command, 'returncode': 0,
                                                        'output': '1 passed in 0.01s'})

    def fake_runner(name, command, root, *, require_test_summary):
        assert name == 'mypy' and root == tmp_path and not require_test_summary
        assert command == [sys.executable, '-I', '-m', 'mypy', '--config-file',
                           str(Path(qa_gate.__file__).resolve().parents[1] / 'pyproject.toml')]
        return {'status': 'passed' if code == 0 else 'failed', 'returncode': code}

    monkeypatch.setattr(qa_gate, '_run', fake_runner)
    monkeypatch.setattr(security_scan, 'scan',
                        lambda root: {'static': {'status': scanner, 'findings': 0},
                                      'dependencies': {'status': 'completed', 'findings': 0}})
    result = orchestrator.qa_check(run)
    assert result['passed'] == (scanner == 'completed' and code == 0)
    assert not (run / 'pr-manifest.json').exists()
    recorded = orchestrator.read(run / 'qa-tests.json')
    assert recorded['scanners']['static']['status'] == scanner
    assert recorded['mypy']['returncode'] == code


def test_pytest_summary_requires_positive_passing_count_and_no_deselections():
    assert qa_gate.completed_tests('2 passed in 0.10s')
    assert not qa_gate.completed_tests('0 passed in 0.10s')
    assert not qa_gate.completed_tests('1 passed, 1 deselected in 0.10s')
