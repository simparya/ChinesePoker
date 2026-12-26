"""Opt-in dealer research orchestration using the scheduled engineering pipeline."""

import argparse
from datetime import datetime, timedelta
import json
import os
from pathlib import Path
import re
from zoneinfo import ZoneInfo

from .config import Config, boolean
from .github_client import GitHubError

ZONE = ZoneInfo('America/Indiana/Indianapolis')
SHA = re.compile(r'[a-f0-9]{40}')
INTEGRATION = re.compile(r'research/([0-9]{4}-[0-9]{2})-[a-z0-9][a-z0-9-]{0,29}')
DAY_BRANCH = re.compile(r'research/([0-9]{4}-[0-9]{2})/day-[1-7]')
EXPERIMENT = re.compile(r'(?:agents/research_candidate\.py|evaluation/research_experiments\.py|'
                         r'tests/test_research_candidate[a-z0-9_]*\.py|docs/research/[a-z0-9_-]+\.md)')


def enabled():
    return boolean(os.environ.get('AI_RESEARCH_MODE'), False)


def healthy(checks):
    scanners = checks.get('scanners', {})
    return (checks.get('tests', {}).get('passed') is True
            and checks.get('quality_gate', {}).get('passed') is True
            and set(scanners) == {'dependencies', 'static'}
            and all(s.get('status') == 'completed' and s.get('findings') == 0 for s in scanners.values()))


def ready_base(branch, target):
    day, integration = DAY_BRANCH.fullmatch(branch), INTEGRATION.fullmatch(target)
    return bool(day and integration and day[1] == integration[1])


def decision(context, checks, state, config, mode, *, key_available, manual, allow_paid, now=None):
    from .research_ledger import next_task, recover_plan
    state.state.pop("research_attempt", None)
    now = datetime.now(ZONE) if now is None else now.astimezone(ZONE)
    result = {'run_ai': False, 'allow_implementation': False, 'mode': mode,
              'role': 'feature-researcher', 'max_calls': 0, 'work_kind': 'research', 'fingerprint': None}

    def blocked(reason):
        return dict(result, reason=reason)

    if mode != 'daily' or now.weekday() >= 5:
        return blocked('Research planning and Saturday evaluation use deterministic jobs')
    if not config.enabled or config.stage != 'features' or config.max_agent_calls < 2 or not key_available:
        return blocked('Research requires enabled features stage, key, and at least two calls per run')
    if manual and not allow_paid:
        return blocked('Manual run needs explicit paid consent')
    if not healthy(checks) or not context.get('github_observed'):
        return blocked('Baseline checks or GitHub reconciliation blocked research')
    plan = recover_plan(context.get('issues', []))
    if not plan or context.get('base') != plan['challenger_branch']:
        return blocked('No pinned active research integration branch')
    task = next_task(plan, context, state.state, config.max_retries, now)
    if not task:
        return blocked('No eligible research task; inspect open PRs and dependencies')
    if context.get('research_publication_pending'):
        return blocked('Retry the interrupted publication using its original approved artifact')
    limits = [int(os.environ.get(name, '0')) for name in (
        'AI_RESEARCH_WEEKLY_CALLS', 'AI_RESEARCH_MAX_DAILY_CENTS',
        'AI_RESEARCH_MAX_WEEKLY_CENTS', 'AI_RESEARCH_CALL_CENTS',
    )]
    weekly_calls, daily_cents, weekly_cents, call_cents = limits
    if min(limits) <= 0:
        return blocked('Set positive weekly call and estimated spending limits explicitly')
    day = now.date()
    sunday = day - timedelta(days=(day.weekday() + 1) % 7)
    reservations = state.state.setdefault('research_reservations', {})
    week = [value for date, value in reservations.items() if sunday.isoformat() <= date <= day.isoformat()]
    if (day.isoformat() in reservations or sum(r['calls'] for r in week) + 2 > weekly_calls
            or 2 * call_cents > daily_cents or sum(r['cents'] for r in week) + 2 * call_cents > weekly_cents):
        return blocked('Research call or estimated spending budget exhausted')
    if not state.begin(task['task_id'], config.max_retries):
        return blocked('Research task retry limit reached')
    reservations[day.isoformat()] = {'calls': 2, 'cents': 2 * call_cents}
    state.state['research_reservations'] = dict(sorted(reservations.items())[-28:])
    state.state['tasks'][task['task_id']]['specification'] = task
    state.state['research_attempt'] = task['task_id']
    state.save()
    return dict(result, run_ai=True, allow_implementation=True, max_calls=2,
                research_task=task, fingerprint=task['task_id'], reason='Reserved coding and independent QA')


def ref_sha(api, branch):
    try:
        sha = api.request('GET', '/repos/' + api.repository + '/git/ref/heads/' + branch)['object']['sha']
    except GitHubError as error:
        if error.status == 404:
            return None
        raise
    if not SHA.fullmatch(sha):
        raise ValueError('Unexpected research ref')
    return sha


def remote_plan(api):
    from .research_ledger import recover_plan
    return recover_plan(api.list_issues(state='all'))


def assert_experimental_diff(api, base, head):
    def tree(sha):
        response = api.request('GET', f'/repos/{api.repository}/git/trees/{sha}?recursive=1')
        if response.get('truncated'):
            raise ValueError('Research tree could not be audited')
        return {item['path']: (item['mode'], item['sha']) for item in response['tree']
                if item['type'] != 'tree'}
    original, candidate = tree(base), tree(head)
    changed = {name for name in original.keys() | candidate.keys() if original.get(name) != candidate.get(name)}
    if any(not EXPERIMENT.fullmatch(name) or candidate.get(name, ('', ''))[0] != '100644' for name in changed):
        raise ValueError('Research branch contains a non-experimental change')


def bind_remote_target(api, task, context, changes=()):
    plan = remote_plan(api)
    if (not plan or plan != task.get('research') or context['base'] != plan['challenger_branch']
            or not ready_base(task['branch'], context['base'])
            or ref_sha(api, context['base']) != context['base_sha']):
        raise ValueError('Research task target changed since the approved checkout')
    from .research_ledger import next_task
    observed = {'repository': api.repository, 'github_observed': True, 'pulls': api.list_pulls(state='all')}
    eligible = next_task(plan, observed)
    identity = ('task_id', 'branch', 'research_task', 'affected_files')
    if not eligible or any(eligible[key] != task.get(key) for key in identity):
        raise ValueError('Research task is no longer next in the active plan')
    if any(change['path'] not in eligible['affected_files'] for change in changes):
        raise ValueError('Research patch exceeds the active task scope')
    verify_integration_head(plan, snapshot(api, plan), context['base_sha'])
    assert_experimental_diff(api, plan['champion_commit'], context['base_sha'])
    return plan


def integration_pr(api, branch, default):
    matches = [pr for pr in api.list_pulls(state='all')
               if pr['head']['ref'] == branch and pr['base']['ref'] == default
               and (pr['head'].get('repo') or {}).get('full_name') == api.repository
               and (pr['base'].get('repo') or {}).get('full_name') == api.repository]
    if len(matches) > 1:
        raise ValueError('Ambiguous research integration PR')
    return matches[0] if matches else None


def snapshot(api, plan):
    from .research_ledger import research_status
    pulls = api.list_pulls(state='all')
    return research_status(plan, {'github_observed': True, 'repository': api.repository, 'pulls': pulls})


def ready(status):
    return bool(status) and all(entry['status'] == 'merged' for entry in status.values())


def verify_integration_head(plan, status, sha):
    merged = [status[task['id']]['merge_commit'] for task in plan['tasks']
              if status[task['id']]['status'] == 'merged']
    if sha != (merged[-1] if merged else plan['champion_commit']):
        raise ValueError('Research head does not match the last authoritative merge')


def resolve(core):
    api = core.client()
    plan = remote_plan(api)
    if not plan:
        return
    branch = plan['challenger_branch']
    if not INTEGRATION.fullmatch(branch):
        raise ValueError('Invalid integration branch')
    sha = ref_sha(api, branch)
    if not sha:
        return
    assert_experimental_diff(api, plan['champion_commit'], sha)
    status = snapshot(api, plan)
    verify_integration_head(plan, status, sha)
    core.outputs(research_base_sha=sha, research_base=branch, champion_sha=plan['champion_commit'],
                 research_week=plan['research_week'], research_evaluate=datetime.now(ZONE).weekday() == 5 and ready(status))


def plan_week(core, args, config):
    from .research_ledger import observed_plans, publish_research_issues, recover_plan, select_plan

    checks = core.read(args.checks_dir / 'checks.json', {})
    if not healthy(checks):
        raise ValueError('Weekly planning requires healthy preflight evidence')
    api = core.client(write=config.enabled and config.stage == 'features')
    issues = api.list_issues(state='all')
    plan = recover_plan(issues)
    if plan:
        pr = integration_pr(api, plan['challenger_branch'], config.default_branch)
        if pr and pr.get('merged_at') and not api.dry_run:
            records = [(stored, item) for stored, item in observed_plans(issues) if stored == plan and item.get('state') == 'open']
            if len(records) != 1:
                raise ValueError('Cannot identify active research issue')
            api.request('PATCH', f"/repos/{api.repository}/issues/{int(records[0][1]['number'])}", {'state': 'closed'})
            plan = None
    if not plan:
        main = ref_sha(api, config.default_branch)
        if not main or main != core.git('rev-parse', 'HEAD'):
            raise ValueError('Main moved after research preflight; retry planning')
        records = observed_plans(issues)
        used = {stored['id'] for stored, _ in records}
        plan = select_plan(core.read(core.ROOT / 'config/dealer_research.json'), main, used_objectives=used)
        if plan and any(stored['research_week'] == plan['research_week'] for stored, _ in records):
            report(core, args, {'status': 'week-already-planned'})
            return
    if not plan:
        report(core, args, {'status': 'backlog-exhausted'})
        return
    parent, _ = publish_research_issues(api, plan, max_issues=config.max_issues)
    branch = plan['challenger_branch']
    if parent and not api.dry_run and not ref_sha(api, branch):
        if any(task['status'] != 'pending' for task in snapshot(api, plan).values()):
            raise ValueError('Restore the missing integration branch before continuing')
        api.request('POST', '/repos/' + api.repository + '/git/refs',
                    {'ref': 'refs/heads/' + branch, 'sha': plan['champion_commit']})
    report(core, args, {'status': 'planned' if api.dry_run else 'active',
                        'parent_issue': parent, 'plan': plan})


def report(core, args, data):
    core.dump(args.run_dir / 'research-report.json', data)
    print(json.dumps(data, sort_keys=True))
    if os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'], 'a', encoding='utf-8') as output:
            # Escape untrusted issue text before rendering in a workflow summary.
            import html
            output.write('<pre>' + html.escape(json.dumps(data, indent=2)) + '</pre>\n')


def benchmark(core, args):
    from evaluation.research import benchmark as run_benchmark
    if not healthy(core.read(args.checks_dir / 'checks.json', {})):
        raise ValueError('Saturday evaluation requires passing preflight')
    champion, challenger = os.environ['RESEARCH_CHAMPION_SHA'], os.environ['RESEARCH_HEAD_SHA']
    data = run_benchmark(champion, challenger, challenger_method='experimental',
                         deals=int(os.environ.get('AI_RESEARCH_SMOKE_DEALS', '3')),
                         budget=int(os.environ.get('AI_RESEARCH_SMOKE_BUDGET', '4')),
                         max_seconds=int(os.environ.get('AI_RESEARCH_SMOKE_SECONDS', '180')))
    core.dump(args.run_dir / 'benchmark.json', data)
    report(core, args, {'status': 'smoke-complete', 'promotion_status': 'not_evaluated',
                        'champion': champion, 'challenger': challenger,
                        'seed': data['seed'], 'scenario_manifest': data['manifest_sha256'],
                        'paired': data['paired'], 'by_population': data['by_population']})


def integrate(core, args, config):
    if not config.enabled or config.dry_run or config.stage != 'features' or config.max_prs < 1:
        return
    api = core.client(write=True)
    plan = remote_plan(api)
    status = snapshot(api, plan) if plan else {}
    if not ready(status):
        raise ValueError('Research tasks are not all integrated')
    branch = plan['challenger_branch']
    if not INTEGRATION.fullmatch(branch):
        raise ValueError('Invalid integration branch')
    sha = ref_sha(api, branch)
    verify_integration_head(plan, status, sha)
    data = core.read(args.run_dir / 'benchmark.json', {})
    if (not sha or data.get('champion_sha') != plan['champion_commit'] or data.get('challenger_sha') != sha
            or data.get('purpose') != 'smoke' or data.get('methods', {}).get('challenger') != 'experimental'
            or set(data.get('policies', {})) != {'champion', 'challenger'}
            or any(row.get('illegal_arrangements') != 0 for row in data['policies'].values())):
        raise ValueError('Missing or stale Saturday benchmark evidence')
    from .research_identity import verify_artifact
    if data.get('version') != 2 or data.get('referee_sha') != core.git('rev-parse', 'HEAD'):
        raise ValueError('Unexpected smoke report version or referee')
    verify_artifact(data)
    assert_experimental_diff(api, plan['champion_commit'], sha)
    if integration_pr(api, branch, config.default_branch):
        return
    from .research_identity import REGISTRATION_FIELDS
    fields = {*REGISTRATION_FIELDS, 'purpose', 'max_seconds', 'experiment_id', 'rules_sha256',
              'report_sha256', 'manifest_sha256', 'policies', 'paired', 'by_population',
              'elapsed_seconds', 'command_template', 'limitations'}
    if data.keys() != fields:
        raise ValueError('Unexpected smoke report fields')
    evidence = json.dumps(data, indent=2, sort_keys=True).replace('`', r'\u0060')
    daily_prs = ', '.join(f"#{entry['pr_number']}" for entry in status.values())
    api.request('POST', '/repos/' + api.repository + '/pulls', {
        'title': f"test(strategy): integrate {plan['id']} experiments",
        'head': branch, 'base': config.default_branch, 'draft': True,
        'body': f"Research hypothesis: {plan['hypothesis']}\n\n"
                f"Champion: `{plan['champion_commit']}`\nChallenger: `{sha}`\n\n"
                f"Daily research PRs: {daily_prs}\n\n"
                'Paired smoke report:\n\n```json\n' + evidence + '\n```\n\n'
                'This draft integrates experimental code. Promotion requires a separately registered held-out evaluation.',
    })


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=('resolve', 'plan', 'benchmark', 'integration'))
    parser.add_argument('--mode', choices=('daily', 'weekly'), required=True)
    parser.add_argument('--run-dir', type=Path, default=Path('.ai-research'))
    parser.add_argument('--checks-dir', type=Path, default=Path('.ai-run'))
    args = parser.parse_args()
    if not enabled():
        return
    from . import orchestrator as core
    config = Config.from_env()
    if args.command == 'resolve' and args.mode == 'daily':
        resolve(core)
    elif args.command == 'plan' and args.mode == 'weekly':
        plan_week(core, args, config)
    elif args.command == 'benchmark' and args.mode == 'daily':
        benchmark(core, args)
    elif args.command == 'integration' and args.mode == 'daily':
        integrate(core, args, config)


if __name__ == '__main__':
    main()
