"""Offline replay of one reservation and its same-run research artifacts."""
import argparse
from datetime import datetime
from pathlib import Path
import re

from .orchestrator import REFUSALS, read, dump
from .state_manager import StateManager


def matches(record, evidence):
    return (type(evidence.get('attempts')) is int and evidence['attempts'] == record['attempts']
            and evidence.get('started_at') == record['started_at'])


def terminal_time(record, value):
    if not isinstance(value, str) or not re.fullmatch(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{6})?\+00:00', value):
        raise ValueError('Invalid terminal timestamp')
    if datetime.fromisoformat(value) < datetime.fromisoformat(record['started_at']):
        raise ValueError('Terminal evidence predates reservation')
    return value


def apply_outcome(state, folder, results):
    task_id = state.get('research_attempt')
    if not task_id:
        if (folder / 'qa-rejection.json').exists() or (results / 'pr-state.json').exists():
            raise ValueError('No active reservation for downstream evidence')
        return
    record = state['tasks'][task_id]
    spec = record['specification']
    if spec['task_id'] != task_id or not spec.get('research'):
        raise ValueError('Invalid research reservation')
    if record['status'] != 'running':
        return
    issue = read(results / 'issue-state.json', {})
    if matches(record, issue.get('tasks', {}).get(task_id, {})):
        number = issue.get('findings', {}).get(task_id, {}).get('issue_number')
        if type(number) is int and number > 0:
            state['findings'].setdefault(task_id, {'issue_number': number})

    # Only the publication job supplies this directory. Never copy its ledger.
    snapshot = read(results / 'pr-state.json', {})
    published = snapshot.get('tasks', {}).get(task_id, {})
    if (results / 'pr-state.json').exists() and not matches(record, published):
        raise ValueError('Publication attempt does not match reservation')
    qa = read(folder / 'qa-tests.json', {})
    if any(test.get('returncode') == 1 and test.get('status') != 'inconclusive'
           for test in qa.get('tests', [])):
        refusal = read(folder / 'qa-rejection.json', {})
        if qa.get('passed') is not False or refusal.get('reason') != 'review':
            raise ValueError('Missing terminal QA evidence for failed pytest')
    receipt = read(results / 'pr-results.json')
    deferred = receipt == {'status': 'deferred-budget', 'branch': spec['branch']}
    if deferred or published.get('status') == 'completed':
        if (folder / 'qa-rejection.json').exists():
            raise ValueError('Conflicting publication and refusal evidence')
        if published.get('specification') != spec or qa.get('passed') is not True:
            raise ValueError('Publication does not match reservation')
        manifest = read(folder / 'pr-manifest.json', {})
        digest = manifest.get('patch_sha256', '')
        if (manifest.get('branch') != spec['branch'] or not re.fullmatch('[a-f0-9]{64}', digest)
                or qa.get('patch_sha256') != digest):
            raise ValueError('Missing matching QA patch digest')
        if deferred:
            # The publisher checks the budget before writing a commit, branch or PR.
            if published != record or snapshot.get('publications') != state['publications']:
                raise ValueError('Conflicting budget deferral checkpoint')
            return
        result = published['result']
        if (result != receipt or result.get('status') not in ('published', 'duplicate')
                or type(result.get('number')) is not int or result['number'] <= 0):
            raise ValueError('Publication does not match reservation')
        if result['status'] == 'published':
            key = spec['branch'] + ':' + digest
            prior = state['publications'].get(key, {})
            if (snapshot['publications'].get(key) != result
                    or (prior.get('status') == 'published' and prior != result)):
                raise ValueError('Missing or conflicting publication checkpoint')
            state['publications'][key] = result
        record.update(status='completed', result=result,
                      completed_at=terminal_time(record, published['completed_at']))
        return
    if (results / 'pr-results.json').exists() or (results / 'pr-state.json').exists():
        raise ValueError('Incomplete publication checkpoint')
    rejection = read(folder / 'qa-rejection.json')
    if rejection is None and qa.get('mypy', {}).get('status') in ('failed', 'unavailable'):
        raise ValueError('Missing terminal QA evidence')
    if rejection is not None:
        if rejection.get('task_id') != task_id or not matches(record, rejection):
            raise ValueError('QA evidence does not match reservation')
        reason = rejection.get('reason', 'review')
        if reason not in REFUSALS:
            raise ValueError('Unknown refusal reason')
        if reason != 'review':
            expected = 'failed' if reason == 'type-error' else 'unavailable'
            if qa.get('passed') is not False or qa.get('mypy', {}).get('status') != expected:
                raise ValueError('Missing mypy refusal evidence')
        record.update(status='failed', error=REFUSALS[reason],
                      finished_at=terminal_time(record, rejection['finished_at']))


def reconcile(reservation, folder, results):
    if not reservation.is_file() or reservation.resolve() == (folder / 'state.json').resolve():
        raise ValueError('An independent controller reservation is required')
    ledger = StateManager(reservation)
    apply_outcome(ledger.state, folder, results)
    for name in ('issue-results.json', 'pr-results.json'):
        dump(folder / name, read(results / name, [] if name.startswith('issue') else {}))
    ledger.path = folder / 'state.json'
    ledger.save()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--reservation', type=Path, required=True)
    parser.add_argument('--run-dir', type=Path, required=True)
    parser.add_argument('--results', type=Path, required=True)
    args = parser.parse_args()
    reconcile(args.reservation, args.run_dir, args.results)
    from .research_identity import digest_json
    print('Recovered ledger SHA-256', digest_json(read(args.run_dir / 'state.json')))
