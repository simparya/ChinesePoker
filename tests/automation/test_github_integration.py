"""HTTP contract tests use injected transports, never a live GitHub token."""
import json
from urllib.parse import parse_qs, urlsplit
import pytest
from automation.github_client import GitHubClient, GitHubError
from automation.config import Config


def test_dry_run_cannot_send_mutating_http_request():
    calls = []
    client = GitHubClient('owner/project', token='synthetic-write-token',
                          transport=lambda *args: calls.append(args))
    for method in ('POST', 'PATCH', 'PUT', 'DELETE'):
        result = client.request(method, '/repos/owner/project/issues', {'title': 'fixture'})
        assert result['dry_run'] is True
    assert calls == []


def test_repository_scoping_blocks_cross_repository_or_absolute_requests():
    client = GitHubClient('owner/project')
    for path in ('https://example.com', '//example.com', '/repos/other/project/issues',
                 '/repos/owner/project/../secrets', '/repos/owner/projectx/issues'):
        with pytest.raises(ValueError):
            client.request('GET', path)


def test_pagination_checks_closed_issues_and_omits_pull_requests():
    pages = []
    def transport(method, url, headers, body, timeout):
        query = parse_qs(urlsplit(url).query)
        assert query['state'] == ['all']
        page = int(query['page'][0]); pages.append(page)
        if page == 1:
            return 200, {}, [{'number': i, 'state': 'closed'} for i in range(100)]
        return 200, {}, [{'number': 100, 'state': 'closed'}, {'number': 101, 'pull_request': {}}]
    client = GitHubClient('owner/project', transport=transport)
    issues = client.list_issues()
    assert pages == [1, 2]
    assert len(issues) == 101 and issues[-1]['state'] == 'closed'


def test_transient_get_retries_but_mutation_is_not_replayed():
    calls, delays = [], []
    def transport(method, url, headers, body, timeout):
        calls.append(method)
        return (503, {}, b'not-json') if len(calls) == 1 else (200, {}, {'ok': True})
    client = GitHubClient('owner/project', transport=transport, sleep=delays.append)
    assert client.request('GET', '/repos/owner/project') == {'ok': True}
    assert calls == ['GET', 'GET'] and delays == [1]
    calls.clear()
    client = GitHubClient('owner/project', token='synthetic', dry_run=False,
                          transport=transport, sleep=delays.append)
    with pytest.raises(GitHubError):
        client.request('POST', '/repos/owner/project/issues', {'title': 'fixture'})
    assert calls == ['POST']


def test_rate_limit_beyond_budget_defers_without_long_sleep():
    delays = []
    client = GitHubClient('owner/project',
        transport=lambda *args: (429, {'Retry-After': '3600'}, b''), sleep=delays.append)
    with pytest.raises(GitHubError, match='next run'):
        client.request('GET', '/repos/owner/project')
    assert delays == []


def test_live_publication_requires_explicit_credential():
    client = GitHubClient('owner/project', dry_run=False,
                          transport=lambda *args: pytest.fail('No credential must mean no request'))
    with pytest.raises(RuntimeError, match='credential'):
        client.request('POST', '/repos/owner/project/issues', {'title': 'fixture'})


def test_configuration_defaults_to_disabled_readonly_dry_run():
    config = Config.from_env({})
    assert not config.enabled and config.dry_run and config.stage == 'readonly'
    with pytest.raises(ValueError):
        Config.from_env({'AI_AUTOMATION_DRY_RUN': 'yes'})
    with pytest.raises(ValueError):
        Config.from_env({'AI_MAX_ISSUES': '-1'})
