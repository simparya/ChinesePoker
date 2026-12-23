"""Deterministic QA checks shared by PR, maintenance and feature workflows."""

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import signal
# Fixed commands, bounded execution and no shell.
import subprocess  # nosec B404
import sys
from tempfile import TemporaryFile
from time import monotonic

from .codex_runner import isolated_environment

PYTHON_DIRS = ('agents', 'automation', 'chinese_poker', 'evaluation', 'game',
               'public_web', 'tests', 'training')
DOMAIN_TEST = 'tests/test_qa_poker_invariants.py'


def _result(name, status, returncode, command=None, seconds=0):
    return {'name': name, 'status': status, 'returncode': returncode,
            'command': command or [], 'seconds': seconds}


def completed_tests(output, *, tap=False):
    if tap:
        counts = dict(re.findall(r'^# (pass|fail|cancelled|skipped|todo) (\d+)$', output, re.MULTILINE))
        return set(counts) == {'pass', 'fail', 'cancelled', 'skipped', 'todo'} and (
            int(counts['pass']) > 0 and all(counts[key] == '0' for key in counts if key != 'pass')
        )
    summaries = re.findall(r'^.*\b[1-9]\d* passed\b.* in \d+(?:\.\d+)?s.*$', output, re.MULTILINE)
    return bool(summaries) and not re.search(r'\b\d+ (?:deselected|skipped|failed|errors?|xfailed|xpassed)\b', summaries[-1])


def _run(name, command, root, timeout=180, *, verbose=False, require_test_summary=True):
    started = monotonic()
    environment = isolated_environment()
    environment.pop('OPENAI_API_KEY', None)
    try:
        with TemporaryFile() as output:
            # Controller-owned argv and bounded timeout. Keep raw output out of artifacts.
            with subprocess.Popen(command, cwd=root, env=environment, stdout=output,  # nosec B603
                                  stderr=subprocess.STDOUT, start_new_session=True) as process:
                try:
                    code = process.wait(timeout=timeout)
                except subprocess.TimeoutExpired:
                    try:
                        os.killpg(process.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    process.wait()
                    code = 124
            output.seek(max(0, output.tell() - 32000))
            tail = output.read().decode(errors='replace')
            if verbose:
                print(tail, end='', flush=True)
        if require_test_summary and code == 0 and not completed_tests(tail, tap='--test-reporter=tap' in command):
            code = 1
        status = 'passed' if code == 0 else 'failed'
        if name == 'mypy' and code:
            if code == 124 or code < 0:
                status = 'interrupted'
            elif code != 1 or 'No module named mypy' in tail:
                status = 'unavailable'
    except OSError:
        code, status = None, 'unavailable'
    return _result(name, status, code, command, round(monotonic() - started, 3))


def run_mypy(root):
    policy = Path(__file__).resolve().parents[1] / 'pyproject.toml'
    command = [sys.executable, '-I', '-m', 'mypy', '--config-file', str(policy)]
    return _run('mypy', command, root, require_test_summary=False)


def run_gate(root, mode='daily', *, verbose=False):
    if mode not in ('daily', 'weekly'):
        raise ValueError('QA mode must be daily or weekly')
    root = Path(root).resolve()
    paths = sorted(set(root.glob('*.py')).union(
        path for folder in PYTHON_DIRS for path in (root / folder).rglob('*.py')
    ))
    compile_check = _result('python compilation', 'passed', 0)
    for path in paths:
        try:
            if not path.resolve().is_relative_to(root):
                raise ValueError('Python file outside checkout')
            compile(path.read_bytes(), path.relative_to(root).as_posix(), 'exec')
        except (OSError, ValueError, SyntaxError):
            compile_check.update(status='failed', returncode=1, file=path.relative_to(root).as_posix())
            break
    if not paths:
        compile_check.update(status='not_applicable', returncode=None)
    checks = [compile_check]
    runner_options = {'verbose': True} if verbose else {}
    browser = sorted((root / 'tests/web').glob('*.test.cjs'))
    node = shutil.which('node') if browser else None
    if not browser and (root / 'public_web/index.html').is_file():
        checks.append(_result('browser interactions', 'unavailable', None))
    for test in browser:
        relative = test.relative_to(root).as_posix()
        if not node or not test.resolve().is_relative_to(root):
            checks.append(_result(relative, 'unavailable', None))
            continue
        checks.append(_run(relative, [str(Path(node).resolve()), '--test-reporter=tap', relative], root, **runner_options))
    if mode == 'weekly' and (root / 'game').is_dir():
        target = root / DOMAIN_TEST
        if target.is_file() and target.resolve().is_relative_to(root):
            checks.append(_run('poker domain verification', [sys.executable, '-m', 'pytest', DOMAIN_TEST, '-q'], root, **runner_options))
        else:
            checks.append(_result('poker domain verification', 'unavailable', None))
    return {'passed': all(c['status'] in ('passed', 'not_applicable') for c in checks), 'checks': checks}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mode', choices=('daily', 'weekly'), default='daily')
    parser.add_argument('--verbose', action='store_true', help='Stream test names and failures to the console')
    args = parser.parse_args()
    result = run_gate(Path.cwd(), args.mode, verbose=args.verbose)
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if result['passed'] else 1)


if __name__ == '__main__':
    main()
