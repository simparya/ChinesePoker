"""Trusted preflight scanners; emit counts only, never vulnerability/secret details."""
import argparse
import json
from pathlib import Path
# Reviewed controller-owned argv execution; no shell or publisher credentials.
import subprocess  # nosec B404
import os
import signal
import sys
from .codex_runner import isolated_environment


def summarize(name, returncode, output):
    try:
        data = json.loads(output)
        if name == 'dependencies':
            entries = data['dependencies'] if isinstance(data, dict) else data
            count = sum(len(item['vulns']) for item in entries)
        else:
            count = len(data['results'])
        if returncode not in (0, 1) or (returncode == 1 and count == 0):
            raise ValueError('Scanner failed without findings')
        return {'status': 'completed', 'findings': count, 'returncode': returncode}
    except (ValueError, KeyError, TypeError):
        return {'status': 'blocked', 'findings': None, 'returncode': returncode}


def scan(root, *, dependency_report=None):
    commands = {'dependencies': [sys.executable, '-m', 'pip_audit', '--format', 'json'],
                'static': [sys.executable, '-m', 'bandit', '-r', 'game', 'agents', 'public_web',
                           'chinese_poker', 'automation', 'evaluation', '-f', 'json', '-q']}
    env = isolated_environment(); env.pop('OPENAI_API_KEY', None)
    results = {}
    if dependency_report is not None:
        # The preflight mount is produced by the trusted install and is read-only.
        commands.pop('dependencies')
        try:
            payload = dependency_report.read_text()
            entries = json.loads(payload)['dependencies']
            if not isinstance(entries, list) or not entries or any(
                    not isinstance(item['vulns'], list) for item in entries):
                raise ValueError('Incomplete dependency audit')
            results['dependencies'] = summarize('dependencies', 0, payload)
        except (OSError, KeyError, TypeError, ValueError):
            results['dependencies'] = {'status': 'blocked', 'findings': None, 'returncode': None}
    for name, command in commands.items():
        try:
            # Fixed scanner module argv using sys.executable; isolated env and bounded process group.
            process = subprocess.Popen(command, cwd=root, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True)  # nosec B603
            try:
                stdout, _ = process.communicate(timeout=120)
                results[name] = summarize(name, process.returncode, stdout)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)
                process.communicate()
                results[name] = {'status': 'blocked', 'findings': None, 'returncode': None}
        except OSError:
            results[name] = {'status': 'blocked', 'findings': None, 'returncode': None}
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    results = scan(Path.cwd())
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(results, indent=2) + '\n')
    # Detailed scanner responses exist only in process memory and are not uploaded.


if __name__ == '__main__':
    main()
