"""Distinct bounded Codex CLI tasks; Actions uses the official secure-proxy action."""
import json
import os
from pathlib import Path
import signal
# Reviewed controller-owned argv execution; no shell or publisher credentials.
import subprocess  # nosec B404


def isolated_environment(source=None):
    source = os.environ if source is None else source
    allowed = {'PATH', 'HOME', 'TMPDIR', 'LANG', 'LC_ALL', 'SYSTEMROOT', 'OPENAI_API_KEY',
               'HTTP_PROXY', 'HTTPS_PROXY', 'NO_PROXY', 'http_proxy', 'https_proxy', 'no_proxy',
               'SSL_CERT_FILE', 'SSL_CERT_DIR', 'REQUESTS_CA_BUNDLE', 'CURL_CA_BUNDLE'}
    return {key: value for key, value in source.items() if key in allowed}


class CodexRunner:
    def __init__(self, executable='codex', model=None, timeout=300, max_calls=10, max_tokens=12000):
        self.executable, self.model, self.timeout = str(executable), model, timeout
        self.max_calls, self.max_tokens = max_calls, max_tokens
        self.calls = self.tokens = 0

    def run(self, role, prompt, workspace, output, schema):
        if self.calls >= self.max_calls or self.tokens >= self.max_tokens:
            raise RuntimeError('Codex execution budget exhausted')
        output, schema = Path(output).resolve(), Path(schema).resolve()
        output.parent.mkdir(parents=True, exist_ok=True)
        output.unlink(missing_ok=True)  # Never reuse a stale successful response.
        sandbox = 'workspace-write' if role in ('debugging-agent', 'feature-developer') else 'read-only'
        command = [self.executable, 'exec', '--sandbox', sandbox, '--ephemeral', '--json',
                   '--output-schema', str(schema), '--output-last-message', str(output),
                   '-c', 'shell_environment_policy.exclude=["OPENAI_API_KEY","GH_TOKEN","GITHUB_TOKEN"]']
        if self.model:
            command += ['--model', self.model]
        command += ['-']
        self.calls += 1
        # Trusted CLI executable and argument vector; isolated credentials, sandbox and timeout.
        process = subprocess.Popen(command, cwd=workspace, env=isolated_environment(),  # nosec B603
                                   stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   text=True, start_new_session=True)
        try:
            stdout, stderr = process.communicate(prompt, timeout=self.timeout)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.communicate()
            raise TimeoutError(f'Codex task {role} exceeded {self.timeout}s')
        for line in stdout.splitlines():
            try:
                event = json.loads(line)
                usage = event.get('usage') or {}
                self.tokens += int(usage.get('input_tokens', 0)) + int(usage.get('output_tokens', 0))
            except (ValueError, TypeError):
                continue
        if process.returncode:
            raise RuntimeError(f'Codex task {role} failed (exit {process.returncode}); raw logs withheld')
        if self.tokens > self.max_tokens:
            raise RuntimeError('Observed token budget exceeded; further tasks blocked')
        from .validation import validate_agent_output
        result = json.loads(output.read_text())
        validate_agent_output(result)
        if result['agent'] != role:
            raise ValueError('Agent role mismatch')
        return result
