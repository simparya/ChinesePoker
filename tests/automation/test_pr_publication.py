"""Privileged Git-data operations are simulated; no generated code executes here."""
import hashlib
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
    def __init__(self, target='main', prefix='ai/fix/'):
        self.target, self.prefix = target, prefix
        self.requests = []
        self.entries = []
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
        if method == 'GET' and path == '/git/ref/heads/' + self.target:
            return 200, {}, {'object': {'sha': 'a' * 40}}
        if method == 'GET' and path == '/git/commits/' + 'a' * 40:
            return 200, {}, {'tree': {'sha': 'b' * 40}}
        if method == 'GET' and path == '/git/trees/' + 'b' * 40:
            return 200, {}, {'truncated': False,
                'tree': [{'path': 'calculator.py', 'mode': '120000'}] if self.symlink else []}
        if method == 'GET' and path.startswith('/git/ref/heads/' + self.prefix):
            return (200, {}, {'object': {'sha': self.branch}}) if self.branch else (404, {}, {})
        if method == 'GET' and path == '/git/commits/' + 'e' * 40:
            return 200, {}, {'tree': {'sha': 'd' * 40}, 'parents': [{'sha': 'a' * 40}]}
        if method == 'GET' and path == '/git/trees/' + 'd' * 40:
            return 200, {}, {'tree': self.entries}
        if method == 'POST' and path == '/git/blobs':
            import base64
            blob = base64.b64decode(payload['content'])
            identity = f'blob {len(blob)}\0'.encode() + blob
            return 201, {}, {'sha': hashlib.sha1(identity, usedforsecurity=False).hexdigest()}
        if method == 'POST' and path == '/git/trees':
            self.entries = payload['tree']
            return 201, {}, {'sha': 'd' * 40}
        if method == 'POST' and path == '/git/commits':
            return 201, {}, {'sha': 'e' * 40}
        if method == 'POST' and path == '/git/refs':
            assert payload['ref'].startswith('refs/heads/' + self.prefix)
            self.branch = payload['sha']
            return 201, {}, {'object': {'sha': self.branch}}
        if method == 'POST' and path == '/pulls':
            assert payload['draft'] is True
            assert payload['base'] == self.target
            if self.fail_first_pr:
                self.fail_first_pr = False
                return 503, {}, {}
            result = {'number': 24, 'html_url': 'https://example.invalid/fixture-pr/24',
                      'head': {'ref': payload['head'], 'repo': {'full_name': 'owner/project'}},
                      'base': {'ref': self.target, 'repo': {'full_name': 'owner/project'}}}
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



def test_research_commit_and_draft_pr_use_only_the_weekly_integration_ref(tmp_path, valid_manifest):
    target = 'research/2026-49-pruning'
    branch = 'research/2026-49/day-1'
    server = GitDataFixture(target=target, prefix='research/2026-49/')
    client = GitHubClient('owner/project', token='synthetic', dry_run=False, transport=server)
    path = tmp_path / 'research-state.json'
    proposal = dict(valid_manifest, branch=branch, base=target,
                    changes=[{'path': 'agents/research_candidate.py', 'content': 'EXPERIMENTAL = True\n'}])
    proposal['patch_sha256'] = proposal['qa']['patch_sha256'] = patch_digest(proposal['changes'])
    with pytest.raises(GitHubError):
        PRManager(client, StateManager(path), default_branch=target).publish(proposal)
    path.unlink()
    server.pulls.append({'number': 23, 'head': {'ref': branch, 'repo': {'full_name': 'fork/project'}},
                         'base': {'ref': target, 'repo': {'full_name': 'owner/project'}}})
    manager = PRManager(client, StateManager(path), default_branch=target)
    wrong = {**proposal, 'changes': [{'path': 'agents/research_candidate.py', 'content': 'pass\n'}]}
    digest = patch_digest(wrong['changes'])
    wrong.update(patch_sha256=digest, qa={**proposal['qa'], 'patch_sha256': digest})
    with pytest.raises(ValueError, match='exact approved patch'):
        manager.publish(wrong)
    assert manager.publish(proposal)['status'] == 'published'
    assert manager.publish(proposal)['status'] == 'duplicate'
    writes = [(path, payload) for method, path, payload in server.requests if method == 'POST']
    assert [payload['ref'] for endpoint, payload in writes if endpoint == '/git/refs'] == ['refs/heads/' + branch]
    assert sum(endpoint == '/git/commits' for endpoint, _ in writes) == 1
