from copy import deepcopy
import json
from automation.github_client import GitHubClient
from automation.issue_manager import IssueManager
from automation.state_manager import StateManager
from automation.validation import fingerprint


def test_confirmed_defect_generates_complete_issue_and_second_run_is_idempotent(tmp_path, verified_bug):
    reads = []
    def transport(method, url, headers, body, timeout):
        assert method == 'GET', 'Dry-run publishers must never send a write'
        reads.append(url)
        return 200, {}, []
    state = StateManager(tmp_path / 'state.json')
    client = GitHubClient('owner/project', transport=transport)
    manager = IssueManager(client, state)
    first = manager.publish([verified_bug])[0]
    assert first['status'] == 'planned'
    payload = first['payload']
    assert payload['title'].startswith('[Bug] ')
    for heading in ('Description', 'Affected Components', 'Reproduction', 'Expected Behavior',
                    'Actual Behavior', 'Evidence', 'Severity', 'Suggested Fix', 'Acceptance Criteria'):
        assert '## ' + heading in payload['body']
    assert fingerprint(verified_bug) in payload['body']
    assert 'AssertionError' not in payload['body']  # Raw output stays in restricted evidence.
    rerun = IssueManager(client, StateManager(state.path)).publish([verified_bug])[0]
    assert rerun['status'] == 'already-planned'
    assert len(client.write_log) == 1


def test_closed_fingerprint_issue_prevents_republication(verified_bug):
    existing = [{'number': 17, 'state': 'closed', 'title': 'Earlier bug',
                 'body': '<!-- ai-finding:' + fingerprint(verified_bug) + ' -->'}]
    client = GitHubClient('owner/project', transport=lambda *args: (200, {}, existing))
    result = IssueManager(client).publish([verified_bug])[0]
    assert result['status'] == 'duplicate' and result['number'] == 17
    assert client.write_log == []


def test_equivalent_manually_filed_issue_deduplicates_without_marker(verified_bug):
    existing = [{'number': 22, 'state': 'open', 'title': '[Bug] ' + verified_bug['title'], 'body': ''}]
    client = GitHubClient('owner/project', transport=lambda *args: (200, {}, existing))
    assert IssueManager(client).publish([verified_bug])[0]['number'] == 22
    assert client.write_log == []


def test_security_findings_and_secret_looking_logs_never_enter_public_payloads(verified_bug):
    cases = []
    explicit = deepcopy(verified_bug); explicit['sensitive'] = True; cases.append(explicit)
    security = deepcopy(verified_bug); security['source_agent'] = 'security-auditor'; cases.append(security)
    leaked = deepcopy(verified_bug); leaked['description'] = 'api_key = synthetic-secret-value'; cases.append(leaked)
    client = GitHubClient('owner/project', transport=lambda *args: (200, {}, []))
    results = IssueManager(client).publish(cases)
    assert all(item['status'] == 'private-review-required' for item in results)
    assert all('payload' not in item for item in results)
    assert 'synthetic-secret-value' not in json.dumps(results)
    assert client.write_log == []


def test_unconfirmed_finding_does_not_create_issue(reproduced_bug):
    reproduced_bug['classification'] = 'SUSPECTED'
    client = GitHubClient('owner/project', transport=lambda *args: (200, {}, []))
    assert IssueManager(client).publish([reproduced_bug])[0]['status'] == 'not-confirmed'
    assert client.write_log == []


def test_selected_feature_issue_is_deduplicated_across_runs(tmp_path):
    feature = {'name': 'Improve poker rule examples', 'problem': 'Users need runnable examples.',
               'approach': 'Add examples covering five of a kind.',
               'acceptance_criteria': ['Examples run successfully.'],
               'scores': {'user_value': 4, 'feasibility': 5, 'reliability': 3, 'maintenance': 4, 'risk': 5}}
    client = GitHubClient('owner/project', transport=lambda *args: (200, {}, []))
    path = tmp_path / 'state.json'
    result = IssueManager(client, StateManager(path)).publish_feature(feature)
    assert result['status'] == 'planned'
    assert '## Technical Design' in result['payload']['body']
    assert '## Acceptance Criteria' in result['payload']['body']
    rerun = IssueManager(client, StateManager(path)).publish_feature(feature)
    assert rerun['status'] == 'already-planned'
    assert len(client.write_log) == 1


def test_bug_and_feature_publication_share_the_run_issue_budget(tmp_path, verified_bug):
    client = GitHubClient('owner/project', transport=lambda *args: (200, {}, []))
    manager = IssueManager(client, StateManager(tmp_path / 'state.json'), max_issues=1)
    assert manager.publish([verified_bug])[0]['status'] == 'planned'
    feature = {'name': 'Small improvement', 'problem': 'Fixture need', 'approach': 'Fixture solution',
               'acceptance_criteria': ['Fixture works.'],
               'scores': {'user_value': 3, 'feasibility': 3, 'reliability': 3, 'maintenance': 3, 'risk': 3}}
    assert manager.publish_feature(feature)['status'] == 'deferred-budget'
    assert len(client.write_log) == 1
