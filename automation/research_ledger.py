"""Select one dealer research plan and reconcile durable GitHub checkpoints."""
from datetime import date, datetime, timedelta, timezone
import json
import re
from zoneinfo import ZoneInfo

from .validation import SECRET_PATTERN, safe_path, text

LOCAL = ZoneInfo('America/Indiana/Indianapolis')
WEIGHTS = {'impact': .35, 'evidence': .25, 'feasibility': .15,
           'reliability': .15, 'efficiency': .10}
PROPOSAL = {'id', 'objective', 'hypothesis', 'evidence', 'scores', 'tasks'}
TASK = {'id', 'title', 'description', 'depends_on', 'affected_files', 'acceptance_criteria'}
REVISIONS = {'research_week', 'champion_commit', 'challenger_branch'}
PARENT_MARKER = '<!-- dealer-research-plan:'
BOT = 'github-actions[bot]'
SHA = re.compile(r'[0-9a-f]{40}')
SLUG = re.compile(r'[a-z0-9][a-z0-9-]{0,29}')


def local_date(now=None):
    return (now or datetime.now(timezone.utc)).astimezone(LOCAL).date()


def research_week(now=None):
    # Sunday's planning starts the ISO week of the following Monday.
    iso = (local_date(now) + timedelta(days=1)).isocalendar()
    return f'{iso.year:04}-{iso.week:02}'


def task_day(plan, now=None):
    week = plan['research_week']
    if not re.fullmatch(r'[0-9]{4}-[0-9]{2}', week):
        raise ValueError('Invalid research week')
    sunday = date.fromisocalendar(int(week[:4]), int(week[5:]), 1) - timedelta(days=1)
    return (local_date(now) - sunday).days


def proposal_score(value):
    if not isinstance(value, dict) or set(value) != PROPOSAL:
        raise ValueError('Invalid research proposal fields')
    if not isinstance(value['id'], str) or not SLUG.fullmatch(value['id']):
        raise ValueError('Invalid research objective ID')
    for key, size in (('objective', 160), ('hypothesis', 1000), ('evidence', 1000)):
        text(value[key], key, size)
    scores = value['scores']
    if not isinstance(scores, dict) or set(scores) != set(WEIGHTS) or any(
        type(number) not in (int, float) or not 1 <= number <= 5 for number in scores.values()
    ):
        raise ValueError('Research scores must cover all five criteria on a one-to-five scale')
    tasks = value['tasks']
    if not isinstance(tasks, list) or not 5 <= len(tasks) <= 7:
        raise ValueError('Research requires five to seven deliverables')
    previous = set()
    for number, task in enumerate(tasks, 1):
        if not isinstance(task, dict) or set(task) != TASK or task['id'] != f'day-{number}':
            raise ValueError('Research deliverables must have consecutive day IDs')
        text(task['title'], 'task title', 120)
        text(task['description'], 'task description', 1200)
        dependencies = task['depends_on']
        if not isinstance(dependencies, list) or any(
            not isinstance(other, str) or other not in previous for other in dependencies
        ):
            raise ValueError('Research dependencies must refer to earlier deliverables')
        for field, bound in (('affected_files', 200), ('acceptance_criteria', 300)):
            items = task[field]
            if not isinstance(items, list) or not 1 <= len(items) <= 12:
                raise ValueError('Research deliverables need bounded file and acceptance lists')
            for item in items:
                text(item, field, bound)
                if field == 'affected_files':
                    safe_path(item)
        previous.add(task['id'])
    encoded = json.dumps(value)
    if len(encoded) > 45000 or SECRET_PATTERN.search(encoded) or '<!--' in encoded or '-->' in encoded:
        raise ValueError('Research plan cannot contain sensitive text or embedded markers')
    return sum(scores[key] * weight for key, weight in WEIGHTS.items())


def validate_plan(plan):
    if not isinstance(plan, dict) or set(plan) != PROPOSAL | REVISIONS:
        raise ValueError('Invalid research plan fields')
    proposal_score({key: plan[key] for key in PROPOSAL})
    task_day(plan)
    if not isinstance(plan['champion_commit'], str) or not SHA.fullmatch(plan['champion_commit']):
        raise ValueError('Research requires a full champion commit SHA')
    if plan['challenger_branch'] != f"research/{plan['research_week']}-{plan['id']}":
        raise ValueError('Unexpected research integration branch')
    return plan


def select_plan(catalog, champion, now=None, used_objectives=()):
    """Choose among committed proposals, excluding objectives already recorded."""
    if not isinstance(catalog, list) or not 3 <= len(catalog) <= 50:
        raise ValueError('Research planning requires at least three bounded proposals')
    ranked = sorted(((proposal_score(item), item) for item in catalog),
                    key=lambda pair: (-pair[0], pair[1]['id']))
    if len({item['id'] for _, item in ranked}) != len(ranked):
        raise ValueError('Duplicate research objective IDs')
    week = research_week(now)
    for _, item in ranked:
        if item['id'] not in used_objectives and item['scores']['feasibility'] >= 3:
            return validate_plan({**item, 'research_week': week, 'champion_commit': champion,
                                  'challenger_branch': f"research/{week}-{item['id']}"})
    return None


def observed_plans(issues):
    """Read official plan markers. Contributor issue bodies never become plans."""
    plans = []
    for issue in issues:
        line = (issue.get('body') or '').partition('\n')[0]
        if not line.startswith(PARENT_MARKER) or (issue.get('user') or {}).get('login') != BOT:
            continue
        if not line.endswith(' -->') or len(line) > 46000:
            raise ValueError('Invalid durable research issue marker')
        plans.append((validate_plan(json.loads(line[len(PARENT_MARKER):-4])), issue))
    return plans


def recover_plan(issues):
    active = [plan for plan, issue in observed_plans(issues) if issue.get('state') == 'open']
    if len(active) > 1:
        raise ValueError('Research has multiple open authoritative plans')
    return active[0] if active else None


def task_branch(plan, day):
    return f"research/{plan['research_week']}/{day}"


def task_key(plan, day):
    return f"research-{plan['research_week']}-{plan['id']}-{day}"


def research_status(plan, context):
    if context.get('github_observed') is not True:
        raise ValueError('Research requires complete GitHub reconciliation')
    repo, integration = context['repository'], plan['challenger_branch']
    status = {}
    for task in plan['tasks']:
        day = task['id']
        matching = []
        for pull in context['pulls']:
            head, base = pull.get('head') or {}, pull.get('base') or {}
            if head.get('ref') == task_branch(plan, day) and (head.get('repo') or {}).get('full_name') == repo:
                matching.append(pull)
                if base.get('ref') != integration or (base.get('repo') or {}).get('full_name') != repo:
                    raise ValueError('Research task PR targets an unexpected integration branch')
        if len(matching) > 1:
            raise ValueError('Ambiguous research PR identity')
        if not matching:
            status[day] = {'status': 'pending'}
            continue
        pull = matching[0]
        merged = pull.get('merge_commit_sha')
        entry = {'pr_number': pull['number'], 'status': 'blocked'}
        if pull.get('state') == 'open':
            entry['status'] = 'review'
        elif pull.get('state') == 'closed' and pull.get('merged_at') and SHA.fullmatch(merged or ''):
            entry.update(status='merged', merge_commit=merged)
        status[day] = entry
    return status


def next_task(plan, context, state=None, max_retries=2, now=None):
    """Return one serial, due deliverable. Stop on human review or exhausted retries."""
    states = research_status(plan, context)
    attempts = (state or {}).get('tasks', {})
    due = task_day(plan, now)
    for number, task in enumerate(plan['tasks'], 1):
        day = task['id']
        stage = states[day]['status']
        if stage == 'merged':
            continue
        key = task_key(plan, day)
        if (stage != 'pending' or due < number
                or attempts.get(key, {}).get('attempts', 0) >= max_retries + 1
                or any(states[dependency]['status'] != 'merged' for dependency in task['depends_on'])):
            return None
        return {k: task[k] for k in ('title', 'description', 'acceptance_criteria', 'affected_files')} | {
            'role': 'feature-developer', 'branch': task_branch(plan, day), 'task_id': key,
            'research': plan, 'research_task': day, 'research_base': plan['challenger_branch'],
        }
    return None


def publish_research_issues(api, plan, task=None, max_issues=3):
    """Publish bounded issue records in the trusted publisher, reconciling on every retry."""
    validate_plan(plan)
    member = None
    if task is not None:
        member = next((item for item in plan['tasks'] if item['id'] == task.get('research_task')), None)
        if member is None or task.get('task_id') != task_key(plan, member['id']):
            raise ValueError('Unknown research deliverable')
    issues = api.list_issues(state='all')
    parents = [(known, issue) for known, issue in observed_plans(issues)
               if issue.get('state') == 'open' or known['research_week'] == plan['research_week']]
    if len(parents) > 1 or (parents and (parents[0][0] != plan or parents[0][1].get('state') != 'open')):
        raise ValueError('A different or closed authoritative research plan already exists')
    path = f'/repos/{api.repository}/issues'
    parent = parents[0][1]['number'] if parents else None
    if parent is None and max_issues > 0:
        response = api.request('POST', path, {
            'title': f"[Dealer research {plan['research_week']}] {plan['objective']}",
            'body': (PARENT_MARKER + json.dumps(plan, sort_keys=True, separators=(',', ':')) + ' -->\n\n'
                     + plan['hypothesis'] + '\n\nEvidence: ' + plan['evidence'] + '\n\nChampion: '
                     + plan['champion_commit'] + '\n\n'
                     + '\n'.join(f"- {item['id']}: {item['title']}" for item in plan['tasks'])),
        })
        parent = response.get('number')
        max_issues -= 1
    if member is None or parent is None:
        return parent, None
    marker = f"<!-- dealer-research-task:{plan['research_week']}:{plan['id']}:{member['id']} -->"
    matches = [issue for issue in issues if (issue.get('body') or '').startswith(marker + '\n')
               and (issue.get('user') or {}).get('login') == BOT]
    if len(matches) > 1 or (matches and matches[0].get('state') != 'open'):
        raise ValueError('Research task has ambiguous or closed issue')
    if matches:
        return parent, matches[0]['number']
    if max_issues <= 0:
        return parent, None
    response = api.request('POST', path, {
        'title': f"[Dealer research {plan['research_week']} {member['id']}] {member['title']}",
        'body': (marker + f'\n\nParent: #{parent}\n\n' + member['description'] + '\n\n'
                 + '\n'.join('- ' + item for item in member['acceptance_criteria'])),
    })
    return parent, response.get('number')
