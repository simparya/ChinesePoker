import copy
from datetime import datetime, timedelta, timezone

import pytest

from automation import research_ledger as ledger


SUNDAY = datetime(2026, 11, 29, 15, tzinfo=timezone.utc)
CHAMPION = 'a' * 40
REPO = 'simparya/ChinesePoker'


def catalog():
    return [{
        'id': topic, 'objective': topic, 'hypothesis': 'Paired search comparisons explain pruning risk.',
        'evidence': 'Existing optimizer exposes shortlist and independent scenario samples.',
        'scores': dict.fromkeys(ledger.WEIGHTS, score),
        'tasks': [{
            'id': f'day-{day}', 'title': f'Validate stage {day}', 'description': 'Compare fixed-seed cases.',
            'depends_on': [f'day-{day - 1}'] if day > 1 else [],
            'affected_files': ['evaluation/experiments.py'], 'acceptance_criteria': ['Run paired fixtures.'],
        } for day in range(1, 6)],
    } for topic, score in [('pruning', 5), ('calibration', 4), ('adaptive', 3)]]


class GitHub:
    repository = REPO

    def __init__(self, dry_run=False):
        self.issues = []
        self.dry_run = dry_run
        self.posts = 0

    def list_issues(self, state):
        assert state == 'all'
        return copy.deepcopy(self.issues)

    def request(self, method, path, payload):
        assert (method, path) == ('POST', f'/repos/{REPO}/issues')
        self.posts += 1
        if self.dry_run:
            return {'dry_run': True}
        issue = {**payload, 'number': len(self.issues) + 1,
                 'state': 'open', 'user': {'login': ledger.BOT}}
        self.issues.append(issue)
        return issue


def test_plan_validation_and_indianapolis_week_boundary():
    assert ledger.research_week(SUNDAY) == '2026-49'
    assert ledger.research_week(datetime(2026, 11, 29, 4, 59, tzinfo=timezone.utc)) == '2026-48'
    assert ledger.research_week(datetime(2026, 11, 29, 5, 0, tzinfo=timezone.utc)) == '2026-49'
    plan = ledger.select_plan(catalog(), CHAMPION, SUNDAY, used_objectives={'pruning'})
    assert plan['id'] == 'calibration'
    assert plan['champion_commit'] == CHAMPION
    proposals = catalog()
    proposals[0]['tasks'][0]['depends_on'] = ['day-5']
    with pytest.raises(ValueError, match='earlier'):
        ledger.select_plan(proposals, CHAMPION, SUNDAY)


def test_seven_day_cycle_uses_merged_pr_and_durable_issues_for_recovery():
    api = GitHub()
    plan = ledger.select_plan(catalog(), CHAMPION, SUNDAY)
    assert ledger.publish_research_issues(api, plan) == (1, None)
    context = {'github_observed': True, 'repository': REPO, 'pulls': []}
    assert ledger.next_task(plan, context, now=SUNDAY) is None
    for day in range(1, 6):
        now = SUNDAY + timedelta(days=day)
        recovered = ledger.recover_plan(api.list_issues(state='all'))
        assert recovered == plan
        task = ledger.next_task(recovered, context, now=now)
        assert task['research_task'] == f'day-{day}'
        assert ledger.publish_research_issues(api, plan, task) == (1, day + 1)
        assert ledger.publish_research_issues(api, plan, task) == (1, day + 1)
        exhausted = {'tasks': {task['task_id']: {'attempts': 3}}}
        assert ledger.next_task(plan, context, exhausted, now=now) is None
        repo = {'full_name': REPO}
        pull = {'head': {'ref': task['branch'], 'repo': repo},
                'base': {'ref': plan['challenger_branch'], 'repo': repo},
                'state': 'open', 'number': day}
        context['pulls'].append(pull)
        assert ledger.next_task(plan, context, now=now + timedelta(days=1)) is None
        pull.update(state='closed')
        assert ledger.next_task(plan, context, now=now + timedelta(days=1)) is None
        pull.update(merged_at=now.isoformat(), merge_commit_sha='b' * 40)
    assert api.posts == 6
    assert ledger.next_task(plan, context, now=SUNDAY + timedelta(days=6)) is None
    assert {entry['status'] for entry in ledger.research_status(plan, context).values()} == {'merged'}
    with pytest.raises(ValueError, match='complete GitHub'):
        ledger.next_task(plan, dict(context, github_observed=False), now=SUNDAY)


def test_forged_plan_marker_and_dry_run_do_not_create_state():
    plan = ledger.select_plan(catalog(), CHAMPION, SUNDAY)
    api = GitHub()
    ledger.publish_research_issues(api, plan)
    api.issues[0]['user']['login'] = 'contributor'
    assert ledger.recover_plan(api.list_issues(state='all')) is None
    dry = GitHub(dry_run=True)
    assert ledger.publish_research_issues(dry, plan) == (None, None)
    assert dry.issues == []
    assert ledger.publish_research_issues(api, plan, max_issues=0) == (None, None)


def test_wrong_base_rejected_and_fork_pull_does_not_satisfy_dependency():
    plan = ledger.select_plan(catalog(), CHAMPION, SUNDAY)
    repo = {'full_name': REPO}
    pull = {'head': {'ref': ledger.task_branch(plan, 'day-1'), 'repo': {'full_name': 'fork/project'}},
            'base': {'ref': 'main', 'repo': repo}, 'state': 'closed', 'number': 7,
            'merged_at': SUNDAY.isoformat(), 'merge_commit_sha': 'b' * 40}
    context = {'github_observed': True, 'repository': REPO, 'pulls': [pull]}
    now = SUNDAY + timedelta(days=2)
    assert ledger.next_task(plan, context, now=now)['research_task'] == 'day-1'
    pull['head']['repo'] = repo
    with pytest.raises(ValueError, match='unexpected integration branch'):
        ledger.next_task(plan, context, now=now)
