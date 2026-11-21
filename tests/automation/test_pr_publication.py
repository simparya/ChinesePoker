"""Privileged Git-data operations are simulated; no generated code executes here."""
import json
from urllib.parse import urlsplit
import pytest
from automation.github_client import GitHubClient, GitHubError
from automation.pr_manager import PRManager
from automation.state_manager import StateManager
from automation.validation import validate_manifest, patch_digest
from automation.daily_pipeline import execute_test
import sys


class GitDataFixture:
    def __init__(self):
        self.requests = []
        self.branch = None
        self.pulls = []
        self.fail_first_pr = True
        self.symlink = False

    def __call__(self, method, url, headers, body, timeout):
        path = urlsplit(url).path.removeprefix('/repos/owner/project')
        payload = json.loads(body) if body else None
        self.requests.append((method, path, payload))
        if method == 'GET' and path == '/pulls':
            return 200, {}, self.pulls
        if method == 'GET' and path == '/git/ref/heads/main':
            return 200, {}, {'object': {'sha': 'a' * 40}}
        if method == 'GET' and path == '/git/commits/' + 'a' * 40:
            return 200, {}, {'tree': {'sha': 'b' * 40}}
        if method == 'GET' and path == '/git/trees/' + 'b' * 40:
            return 200, {}, {'truncated': False,
                'tree': [{'path': 'calculator.py', 'mode': '120000'}] if self.symlink else []}
        if method == 'GET' and path.startswith('/git/ref/heads/ai/'):
            return (200, {}, {'object': {'sha': self.branch}}) if self.branch else (404, {}, {})
        if method == 'POST' and path == '/git/blobs':
            return 201, {}, {'sha': 'c' * 40}
        if method == 'POST' and path == '/git/trees':
            return 201, {}, {'sha': 'd' * 40}
        if method == 'POST' and path == '/git/commits':
            return 201, {}, {'sha': 'e' * 40}
        if method == 'POST' and path == '/git/refs':
            assert payload['ref'].startswith('refs/heads/ai/fix/')
            self.branch = payload['sha']
            return 201, {}, {'object': {'sha': self.branch}}
        if method == 'POST' and path == '/pulls':
            assert payload['draft'] is True
            if self.fail_first_pr:
                self.fail_first_pr = False
                return 503, {}, {}
            result = {'number': 24, 'html_url': 'https://example.invalid/fixture-pr/24',
                      'head': {'ref': payload['head']}}
            self.pulls.append(result)
            return 201, {}, result
        pytest.fail(f'Unexpected fixture API operation: {method} {path}')


def test_pr_publication_recovers_after_branch_creation_without_recommitting(tmp_path, valid_manifest):
    server = GitDataFixture()
    client = GitHubClient('owner/project', token='synthetic', dry_run=False, transport=server)
    path = tmp_path / 'state.json'
    manager = PRManager(client, StateManager(path))
    with pytest.raises(GitHubError):
        manager.publish(valid_manifest)
    recovered = PRManager(client, StateManager(path))
    result = recovered.publish(valid_manifest)
    assert result['status'] == 'published' and result['number'] == 24
    assert sum(method == 'POST' and path == '/git/commits' for method, path, _ in server.requests) == 1
    assert sum(method == 'POST' and path == '/git/refs' for method, path, _ in server.requests) == 1
    assert recovered.publish(valid_manifest)['status'] == 'duplicate'
    assert all(path != '/merges' for _, path, _ in server.requests)


def test_symlink_base_tree_cannot_be_used_to_escape_approved_patch(valid_manifest):
    server = GitDataFixture(); server.symlink = True
    client = GitHubClient('owner/project', token='synthetic', dry_run=False, transport=server)
    with pytest.raises(ValueError, match='Symlink'):
        PRManager(client).publish(valid_manifest)
    assert all(method == 'GET' for method, _, _ in server.requests)


def test_real_failing_regression_blocks_even_an_approved_agent_review(broken_project, valid_manifest):
    result = execute_test([sys.executable, '-m', 'pytest', 'tests/test_calculator.py'], broken_project)
    assert result['returncode'] == 1
    valid_manifest['changes'][0]['content'] = (broken_project / 'calculator.py').read_text()
    digest = patch_digest(valid_manifest['changes'])
    valid_manifest['patch_sha256'] = valid_manifest['qa']['patch_sha256'] = digest
    valid_manifest['qa']['tests'] = [result]
    with pytest.raises(ValueError, match='Passing'):
        validate_manifest(valid_manifest)
