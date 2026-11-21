"""Replay only narrowly allowlisted reproduction commands outside the AI runtime."""
import hashlib
from pathlib import Path
# Reviewed controller-owned argv execution; no shell or publisher credentials.
import subprocess  # nosec B404
import os
import signal
import sys
from .codex_runner import isolated_environment


def safe_pytest(command, root):
    if not isinstance(command, list) or len(command) < 4:
        return None
    if command[0] not in ('python', 'python3', sys.executable) or command[1:3] != ['-m', 'pytest']:
        return None
    targets = []
    for arg in command[3:]:
        if arg in ('-q', '-x', '--disable-warnings', '--tb=short'):
            continue
        path = arg.split('::')[0]
        candidate = (Path(root) / path).resolve()
        if not path.startswith('tests/') or not candidate.is_relative_to(Path(root).resolve()) or not candidate.is_file():
            return None
        if candidate.suffix != '.py':
            return None
        targets.append(arg)
    return [sys.executable, '-m', 'pytest', *targets, '-q', '--tb=short'] if targets else None


def execute_test(command, root, timeout=180):
    safe = safe_pytest(command, root)
    if safe is None:
        raise ValueError('Only existing relative tests/*.py pytest targets are permitted')
    environment = isolated_environment()
    environment.pop('OPENAI_API_KEY', None)
    try:
        # safe_pytest validates existing relative test targets; no shell, API key or write token.
        process = subprocess.Popen(safe, cwd=root, env=environment, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True)  # nosec B603
        stdout, stderr = process.communicate(timeout=timeout)
        return {'command': command, 'returncode': process.returncode, 'output': (stdout + stderr)[-16000:]}
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGKILL)
        process.communicate()
        return {'command': command, 'returncode': 124, 'output': 'Test timeout; not reproduced'}


def reproduce_findings(findings, root):
    checked = []
    for original in findings:
        finding = dict(original)
        finding.pop('verification', None)
        if finding.get('sensitive') or finding.get('classification') != 'CONFIRMED':
            checked.append(finding)
            continue
        finding['classification'] = 'SUSPECTED'
        for evidence in original.get('evidence', []):
            command = evidence.get('command')
            if safe_pytest(command, root) is None:
                continue
            actual = execute_test(command, root)
            # Collection/import/environment failures do not establish an application bug.
            if actual['returncode'] == 1 and ('FAILED' in actual['output'] or ' failed' in actual['output']):
                finding['evidence'] = [actual]
                finding['classification'] = 'CONFIRMED'
                finding['verification'] = {'reproduced': True, 'command': actual['command'],
                                           'returncode': actual['returncode'],
                                           'evidence_sha256': hashlib.sha256(actual['output'].encode()).hexdigest()}
                break
        checked.append(finding)
    return checked
