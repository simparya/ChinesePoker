"""Cost-aware control plane: deterministic checks, deduplicated AI, three-call ceiling."""
import argparse
from datetime import datetime, timedelta, timezone
from dataclasses import replace
from zoneinfo import ZoneInfo
import hashlib
import json
import os
from pathlib import Path
import re
# Reviewed controller-owned argv execution; no shell or publisher credentials.
import subprocess  # nosec B404
from . import orchestrator as core
from .config import Config, boolean
from .process_paths import git_executable
from .codex_runner import isolated_environment
from .daily_pipeline import reproduce_findings
from .state_manager import StateManager
from .validation import SECRET_PATTERN, validate_agent_output
from .weekly_pipeline import rank_features


def clean(value, limit=400):
    text = str(value)
    for name in ('OPENAI_API_KEY', 'GH_TOKEN', 'GITHUB_TOKEN', 'GH_TOKEN_READ', 'GH_TOKEN_WRITE'):
        secret = os.environ.get(name)
        if secret and len(secret) > 7:
            text = text.replace(secret, '[REDACTED]')
    return SECRET_PATTERN.sub('[REDACTED]', text)[:limit]


def compact_context(context, max_chars=10000):
    """Keep valid JSON and explicit omissions; never truncate serialized JSON."""
    if max_chars < 2000:
        raise ValueError('Context budget must be at least 2000 characters')
    result = {key: context[key] for key in ('mode', 'base_sha', 'base', 'repository', 'dry_run', 'stage', 'github_observed') if key in context}
    result['errors'] = [clean(item, 200) for item in context.get('errors', [])[:5]]
    result['recent_commits'] = clean(context.get('recent_commits', ''), 1200)
    result['tracked_file_count'] = len(context.get('tracked_files', []))
    result['changed_files'] = [clean(p, 150) for p in context.get('changes_since_success', [])[:30]] if isinstance(context.get('changes_since_success', []), list) else []
    for resource in ('issues', 'pulls'):
        records = context.get(resource, [])
        # Closed records remain available to deterministic publishers, not every model prompt.
        opened = [item for item in records if item.get('state') == 'open']
        result[resource] = [{'number': item.get('number'), 'title': clean(item.get('title', ''), 180),
                             'labels': [clean(label.get('name', ''), 40) for label in item.get('labels', [])[:5]]}
                            for item in opened[:12]]
        result[resource + '_omitted'] = len(records) - len(result[resource])
    runs = context.get('failed_runs', {}).get('workflow_runs', [])
    result['failed_runs'] = [{'id': item.get('id'), 'name': clean(item.get('name', ''), 100),
                              'conclusion': item.get('conclusion'), 'head_sha': item.get('head_sha')}
                             for item in runs[:5]]
    pending = context.get('unfinished_tasks', {})
    result['unfinished_tasks'] = [{'id': key, 'status': task.get('status'), 'attempts': task.get('attempts', 0),
                                    'title': clean(task.get('specification', {}).get('title', ''), 160)}
                                   for key, task in list(pending.items())[:8]]
    if context.get('budget_checks'):
        result['budget_checks'] = context['budget_checks']
    while len(json.dumps(result)) > max_chars:
        for key in ('issues', 'pulls', 'failed_runs', 'changed_files', 'unfinished_tasks'):
            if result.get(key):
                result[key].pop()
                result['context_items_omitted'] = result.get('context_items_omitted', 0) + 1
                break
        else:
            result.pop('budget_checks', None)
            result['errors'] = result['errors'][:1]
            result['recent_commits'] = result['recent_commits'][:200]
            if len(json.dumps(result)) > max_chars:
                raise ValueError('Essential context exceeds prompt budget')
    return result


def source_digest(root):
    # Resolved Git executable with controller-defined read-only arguments.
    files = subprocess.check_output([git_executable(), 'ls-files', '-z'], cwd=root).decode().split('\0')  # nosec B603
    digest = hashlib.sha256()
    for name in sorted(name for name in files if name and (name.endswith(('.py', '.yaml')) or Path(name).name.startswith('requirements'))):
        path = root / name
        if path.is_file() and not path.is_symlink():
            digest.update(name.encode()); digest.update(path.read_bytes())
    return digest.hexdigest()


def run_checks(run_dir, mode='daily', *, research=False):
    """No API key or GitHub credential is passed to test/scanner commands."""
    import signal
    from .security_scan import scan
    from .qa_gate import run_gate
    from defusedxml import ElementTree as ET
    from defusedxml.common import DefusedXmlException
    run_dir.mkdir(parents=True, exist_ok=True)
    # Finish independent checks before executing any experimental Python tests.
    if research:
        if os.environ.get('AI_RESEARCH_OFFLINE') == '1':
            scanners = scan(core.ROOT, dependency_report=Path('/prepared/dependencies.json'))
        else:
            scanners = scan(core.ROOT)
        if not core.clean_qa_scanners(scanners):
            raise SystemExit(25)
        quality = run_gate(core.ROOT, mode)
        if not quality['passed']:
            raise SystemExit(24)
    junit = run_dir.resolve() / 'preflight-tests.xml'
    junit.unlink(missing_ok=True)
    command = [os.sys.executable, '-m', 'pytest', '-q', '--tb=short', '--junitxml=' + str(junit)]
    env = isolated_environment(); env.pop('OPENAI_API_KEY', None)
    # Fixed pytest module argv using sys.executable; no API credentials and bounded process group.
    process = subprocess.Popen(command, cwd=core.ROOT, env=env, stdout=subprocess.PIPE,  # nosec B603
                               stderr=subprocess.PIPE, text=True, start_new_session=True)
    try:
        process.communicate(timeout=600)
        code = process.returncode
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGKILL); process.communicate(); code = 124
    failed, total, skipped = [], 0, 0
    try:
        tree = ET.parse(junit)
        for case in tree.iter('testcase'):
            total += 1
            skipped += case.find('skipped') is not None
            if case.find('failure') is not None or case.find('error') is not None:
                failed.append(clean(case.get('classname', '') + '::' + case.get('name', ''), 250))
    except (OSError, ET.ParseError, DefusedXmlException):
        pass
    # Raw pytest messages may contain sensitive values; keep only counts/test IDs.
    junit.unlink(missing_ok=True)
    if not research:
        scanners = scan(core.ROOT)
        quality = run_gate(core.ROOT, mode)
    result = {'tests': {'returncode': code, 'count': total, 'failed_ids': sorted(failed),
                        'passed': code == 0 and total > 0 and not failed and skipped == 0, 'skipped': skipped,
                        'actionable_failure': code == 1 and bool(failed)},
              'scanners': scanners, 'quality_gate': quality,
              'source_digest': source_digest(core.ROOT)}
    core.dump(run_dir / 'checks.json', result)
    return result


def research_checks(run_dir):
    from .research import healthy
    head = core.git('rev-parse', 'HEAD')
    checks = run_checks(run_dir, 'daily', research=True)
    if not healthy(checks):
        raise SystemExit(23)
    # No paths, logs, files or state cross the runner boundary.
    core.outputs(summary=f"{head}:{checks['tests']['count']}")


def accept_research_checks(run_dir):
    summary = os.environ.get('RESEARCH_SUMMARY', '')
    match = re.fullmatch(r'([0-9a-f]{40}):([0-9a-f]{40}):([1-9][0-9]{0,8})', summary)
    if (not match or match[1] != core.read(run_dir / 'context.json')['base_sha']
            or match[2] != core.git('rev-parse', 'HEAD')):
        raise ValueError('Missing or mismatched research preflight result')
    # Called only after a successful preflight job, which requires all three gates.
    core.dump(run_dir / 'checks.json', {
        'base_sha': match[1], 'baseline_sha': match[2],
        'tests': {'passed': True, 'count': int(match[3]), 'revision': match[2]},
        'quality_gate': {'passed': True},
        'scanners': {name: {'status': 'completed', 'findings': 0} for name in ('dependencies', 'static')},
    })


def choose_run(checks, state, config, mode, *, key_available, manual=False, allow_paid_ai=False,
               force=False, now=None, cooldown_hours=168, daily_features=False):
    """Pure eligibility decision. Reserve before an AI attempt to stop retry storms."""
    now = now or datetime.now(timezone.utc)
    tests = checks['tests']
    daily_feature = mode == 'daily' and daily_features and tests.get('passed', False)
    feature_work = mode == 'weekly' or daily_feature
    decision = {'run_ai': False, 'allow_implementation': False, 'mode': mode, 'role': 'feature-researcher' if feature_work else 'bug-hunter', 'work_kind': 'feature' if feature_work else 'maintenance',
                'max_calls': min(config.max_agent_calls, 3), 'reason': '', 'fingerprint': None}
    if not config.enabled:
        decision['reason'] = 'AI automation disabled; deterministic checks only'
    elif config.max_agent_calls == 0:
        decision['reason'] = 'AI call budget is zero; deterministic checks only'
    elif manual and not allow_paid_ai:
        decision['reason'] = 'Manual run has not opted in to paid AI'
    elif mode == 'weekly' and daily_features:
        decision['reason'] = 'Daily features enabled; redundant weekly feature calls skipped'
    elif daily_feature and (config.stage != 'features' or config.max_agent_calls < 3):
        decision['reason'] = 'Daily features require features stage and a three-call budget for coding plus independent QA'
    elif not key_available:
        decision['reason'] = 'OpenAI key unavailable; no AI call attempted'
    else:
        scanners = checks.get('scanners', {})
        scanner_ready = bool(scanners) and all(item.get('status') == 'completed' and item.get('findings') == 0 for item in scanners.values())
        if not scanner_ready:
            decision['reason'] = 'Security scanner unavailable or findings require private review; no paid AI'
        elif checks.get('quality_gate', {}).get('passed') is False:
            decision['reason'] = 'Deterministic quality check failed or unavailable; no paid AI'
        elif mode == 'daily' and not daily_feature and not tests.get('actionable_failure'):
            decision['reason'] = 'No actionable test failure; no paid AI'
        elif mode == 'weekly' and (config.stage != 'features' or not tests.get('passed')):
            decision['reason'] = 'Weekly feature AI requires features stage and passing baseline tests'
        else:
            budget = state.setdefault('budget', {'failures': {}, 'weeks': {}})
            if daily_feature:
                fingerprint = now.astimezone(ZoneInfo('America/Indiana/Indianapolis')).date().isoformat()
                if fingerprint in budget.setdefault('days', {}) and not force:
                    decision['reason'] = 'Daily feature AI already attempted on this Indianapolis date'
                    return decision
                budget['days'][fingerprint] = {'attempted_at': now.isoformat(), 'status': 'reserved'}
                budget['days'] = dict(list(budget['days'].items())[-31:])
            elif mode == 'daily':
                fingerprint = hashlib.sha256(json.dumps({'tests': tests['failed_ids'], 'source': checks['source_digest']}, sort_keys=True).encode()).hexdigest()
                record = budget.setdefault('failures', {}).get(fingerprint)
                if record and not force and now - datetime.fromisoformat(record['attempted_at']) < timedelta(hours=cooldown_hours):
                    decision['reason'] = 'Unchanged failure already investigated or attempted; cooldown active'
                    return decision
                budget['failures'][fingerprint] = {'attempted_at': now.isoformat(), 'status': 'reserved'}
                # Bound retained fingerprints; recent records are authoritative during cooldown.
                budget['failures'] = dict(list(budget['failures'].items())[-100:])
            else:
                year, week, _ = now.astimezone(ZoneInfo('America/Indiana/Indianapolis')).isocalendar(); fingerprint = f'{year}-W{week:02}'
                if fingerprint in budget.setdefault('weeks', {}) and not force:
                    decision['reason'] = 'Weekly feature AI already attempted this week'
                    return decision
                budget['weeks'][fingerprint] = {'attempted_at': now.isoformat(), 'status': 'reserved'}
                budget['weeks'] = dict(list(budget['weeks'].items())[-12:])
            decision.update(run_ai=True, fingerprint=fingerprint, reason='Eligible bounded AI task',
                            allow_implementation=config.max_agent_calls >= 3 and config.stage in ('repairs', 'features'))
    return decision


def mode_config(config, mode, env=None):
    env = os.environ if env is None else env
    limit = int(env.get('AI_DAILY_MAX_AGENT_CALLS' if mode == 'daily' else 'AI_WEEKLY_MAX_AGENT_CALLS', '1' if mode == 'daily' else '3'))
    if limit < 0:
        raise ValueError('Mode call limits must be nonnegative')
    return replace(config, max_agent_calls=min(config.max_agent_calls, limit, 3))


def decide(run_dir, mode):
    config = mode_config(Config.from_env(), mode); state = StateManager(run_dir / 'state.json')
    from . import research
    context = core.read(run_dir / 'context.json', {})
    if (run_dir / 'restore-warning.json').exists():
        decision = {'run_ai': False, 'allow_implementation': False, 'max_calls': 0, 'mode': mode,
                    'role': 'feature-researcher' if research.enabled() else 'bug-hunter',
                    'work_kind': 'research' if research.enabled() else 'maintenance',
                    'reason': 'Restore blocked. Reconcile the ledger before resuming paid work.'}
    elif research.enabled():
        decision = research.decision(
            context, core.read(run_dir / 'checks.json'), state, config, mode,
            key_available=boolean(os.environ.get('AI_KEY_AVAILABLE'), False),
            manual=os.environ.get('GITHUB_EVENT_NAME') == 'workflow_dispatch',
            allow_paid=boolean(os.environ.get('AI_MANUAL_ALLOW_PAID'), False),
        )
    else:
        state.state.pop('research_attempt', None)
        decision = choose_run(core.read(run_dir / 'checks.json'), state.state, config, mode,
                              key_available=boolean(os.environ.get('AI_KEY_AVAILABLE'), False),
                              manual=os.environ.get('GITHUB_EVENT_NAME') == 'workflow_dispatch',
                              allow_paid_ai=boolean(os.environ.get('AI_MANUAL_ALLOW_PAID'), False),
                              force=boolean(os.environ.get('AI_FORCE_RETRY'), False),
                              daily_features=boolean(os.environ.get('AI_DAILY_FEATURES'), False))
    state.save(); core.dump(run_dir / 'budget.json', decision)
    context = core.read(run_dir / 'context.json')
    checks = core.read(run_dir / 'checks.json')
    context['budget_checks'] = {'tests': checks['tests'], 'scanners': checks['scanners']}
    core.dump(run_dir / 'context.json', context)
    core.agent_prompt(run_dir, decision['role'])
    prompt = run_dir / 'prompts' / (decision['role'] + '.md')
    with prompt.open('a') as stream:
        stream.write('\nBUDGET MODE: Perform repository triage and this role in one read-only pass. '
                     'Use checks.json and compact context. Inspect only relevant files. Do not run broad exploration or repeat full tests. '
                     'Propose actionable evidence or three useful scoped features; no implementation in this call. Keep summary under 1500 characters.\n')
        if decision['work_kind'] == 'feature' and mode == 'daily':
            stream.write('DAILY FEATURE: select a small useful application improvement, at most 3 files and 150 added/deleted lines including tests. Require application code and a meaningful regression test. Avoid existing Issues/PRs and cosmetic activity solely to create a commit. If nothing suitable exists, return blocked.\n')
    core.outputs(run_ai=decision['run_ai'], role=decision['role'], allow_implementation=decision['allow_implementation'], work_kind=decision['work_kind'])
    return decision


def aggregate(run_dir, mode):
    decision = core.read(run_dir / 'budget.json'); role = decision['role']
    if decision.get('work_kind') == 'research':
        task = decision.get('research_task') if decision.get('allow_implementation') else None
        result = {'agents': {}, 'findings': [], 'features': [], 'complete': bool(task), 'errors': []}
        core.dump(run_dir / 'analysis.json', result)
        core.dump(run_dir / 'task.json', task)
        if task:
            core.agent_prompt(run_dir, task['role'])
        core.outputs(has_task=bool(task), coding_role=task['role'] if task else '')
        return result

    output = core.read(run_dir / 'outputs' / (role + '.json'))
    validate_agent_output(output, role)
    findings = reproduce_findings([f for f in output['findings'] if not f['sensitive']], core.ROOT)
    feature_work = decision.get('work_kind', 'feature' if mode == 'weekly' else 'maintenance') == 'feature'
    features = rank_features(output['features']) if feature_work and len(output['features']) >= 3 else []
    complete = output['status'] == 'ok' and (not feature_work or len(features) >= 3)
    result = {'agents': {role: output['status']}, 'findings': findings, 'features': features,
              'errors': [] if complete else ['Budget analysis blocked or incomplete'], 'complete': complete}
    core.dump(run_dir / 'analysis.json', result)
    if decision['allow_implementation'] and complete:
        task = core.plan(run_dir, mode, resume=False, allow_features=feature_work)
        if task and mode == 'daily' and task['role'] == 'feature-developer':
            task['small_feature_limits'] = {'max_files': 3, 'max_changed_lines': 150}
            core.dump(run_dir / 'task.json', task)
            state = StateManager(run_dir / 'state.json')
            state.state['tasks'][task['task_id']]['specification'] = task
            state.save()
            core.agent_prompt(run_dir, task['role'])
    else:
        task = None; core.dump(run_dir / 'task.json', None)
    core.outputs(has_task=bool(task), coding_role=task['role'] if task else '')
    return result


def enforce_small_feature(run_dir, changes):
    """Daily feature patches must be small, include application behavior and tests."""
    import difflib
    task = core.read(run_dir / 'task.json', {})
    limits = task.get('small_feature_limits')
    if not limits:
        return
    if len(changes) > limits['max_files']:
        raise ValueError('Daily feature exceeds its file budget')
    app_prefixes = ('game/', 'agents/', 'evaluation/', 'training/', 'public_web/', 'chinese_poker/')
    if not any((c['path'].startswith(app_prefixes) or c['path'] == 'app.py')
               and Path(c['path']).suffix in ('.py', '.html', '.js', '.css') for c in changes):
        raise ValueError('Daily feature must change application code, not just create activity')
    if not any(c['path'].startswith('tests/') and Path(c['path']).name.startswith('test_')
               and c['path'].endswith('.py') for c in changes):
        raise ValueError('Daily feature requires a regression test')
    base = core.read(run_dir / 'context.json')['base_sha']
    count = 0
    for change in changes:
        try:
            original = core.git('show', base + ':' + change['path'])
        except subprocess.CalledProcessError:
            original = ''
        count += sum((old_end - old_start) + (new_end - new_start)
                     for tag, old_start, old_end, new_start, new_end in
                     difflib.SequenceMatcher(None, original.splitlines(), change['content'].splitlines(), autojunk=False).get_opcodes()
                     if tag != 'equal')
    if count > limits['max_changed_lines']:
        raise ValueError('Daily feature exceeds its changed-line budget')


def report(run_dir, mode):
    context = core.read(run_dir / 'context.json', {})
    checks = core.read(run_dir / 'checks.json', {})
    budget = core.read(run_dir / 'budget.json', {'run_ai': False, 'reason': 'Checks did not complete'})
    scanners = checks.get('scanners', {})
    checks_ok = (checks.get('tests', {}).get('passed', False) and bool(scanners)
                 and checks.get('quality_gate', {}).get('passed', True)
                 and all(v.get('status') == 'completed' and v.get('findings') == 0 for v in scanners.values()))
    if not (run_dir / 'analysis.json').exists():
        core.dump(run_dir / 'analysis.json', {'agents': {}, 'findings': [], 'features': [], 'errors': [],
                    'complete': checks_ok and not budget['run_ai'] and not (run_dir / 'restore-warning.json').exists()})
    result = core.report(run_dir, mode)
    result['budget'] = budget
    result['deterministic_checks'] = checks
    result['checks_passed'] = checks_ok
    result['ai_call_ceiling'] = budget['max_calls'] if budget['run_ai'] else 0
    result['cost_usd'] = None
    result['cost_note'] = 'No API calls when skipped. Eligible runs use at most three calls; dollar cost is not a hard cap. GitHub Actions minutes may be billable separately.'
    core.dump(run_dir / 'report.json', result)
    text = '# Budget maintenance report\n\n' + json.dumps(result, indent=2) + '\n'
    (run_dir / (mode + '_report.md')).write_text(text)
    if os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'], 'a') as stream: stream.write(text)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['checks', 'research-checks', 'accept-research-checks', 'decide', 'aggregate', 'report'])
    parser.add_argument('--run-dir', type=Path, default=Path('.ai-run'))
    parser.add_argument('--mode', choices=['daily', 'weekly'], default='daily')
    args = parser.parse_args()
    if args.command == 'checks': run_checks(args.run_dir, args.mode)
    elif args.command == 'research-checks': research_checks(args.run_dir)
    elif args.command == 'accept-research-checks': accept_research_checks(args.run_dir)
    elif args.command == 'decide': decide(args.run_dir, args.mode)
    elif args.command == 'aggregate': aggregate(args.run_dir, args.mode)
    elif args.command == 'report':
        result = report(args.run_dir, args.mode)
        if not result['checks_passed'] and not result.get('qa', {}).get('passed'):
            raise SystemExit(1)


if __name__ == '__main__': main()
