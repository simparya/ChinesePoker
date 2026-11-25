"""Summarize reviewed QA records from a local JSON Lines ledger."""
import argparse
from collections import Counter
import json
from pathlib import Path


def summarize(records):
    tasks = set()
    counts = Counter()
    severity = Counter()
    coverage = []
    for record in records:
        task = record['task']
        if not isinstance(task, str) or not task.strip() or task in tasks:
            raise ValueError('Each record needs a unique task identifier')
        tasks.add(task)
        cycles = record['correction_cycles']
        if type(cycles) is not int or cycles < 0:
            raise ValueError('Correction cycles must be a nonnegative integer')
        counts['correction_cycles'] += cycles
        external_review_complete = record.get('external_review_complete', False)
        if type(external_review_complete) is not bool:
            raise ValueError('External review completion must be a boolean')
        counts['external_review_incomplete'] += not external_review_complete
        if not isinstance(record['test_outcomes'], list) or not isinstance(record['confirmed_defects'], list):
            raise ValueError('Test outcomes and confirmed defects must be lists')
        for outcome in record['test_outcomes']:
            if outcome not in ('passed', 'failed', 'unavailable', 'skipped'):
                raise ValueError('Invalid test outcome')
            counts['test_' + outcome] += 1
        percent = record.get('regression_coverage_percent')
        if percent is not None:
            if type(percent) not in (int, float) or not 0 <= percent <= 100:
                raise ValueError('Coverage must be a percentage or null')
            coverage.append(percent)
        defect_ids = set()
        for defect in record['confirmed_defects']:
            identifier = defect['id']
            phase, level = defect['phase'], defect['severity']
            if (not isinstance(identifier, str) or not identifier.strip() or identifier in defect_ids
                    or phase not in ('before_approval', 'after_approval')
                    or level not in ('P0', 'P1', 'P2', 'P3')
                    or type(defect['recurring']) is not bool
                    or defect['source'] not in ('internal', 'coderabbit', 'other')):
                raise ValueError('Invalid or duplicate confirmed defect')
            defect_ids.add(identifier)
            severity[level] += 1
            counts[phase] += 1
            counts['recurring'] += defect['recurring']
            counts['coderabbit_after_approval'] += phase == 'after_approval' and defect['source'] == 'coderabbit'
    defects = counts['before_approval'] + counts['after_approval']
    executed = counts['test_passed'] + counts['test_failed']
    return {
        'tasks': len(tasks),
        'confirmed_before_approval': counts['before_approval'],
        'confirmed_after_approval': counts['after_approval'],
        'coderabbit_after_approval': counts['coderabbit_after_approval'],
        'severity': {level: severity[level] for level in ('P0', 'P1', 'P2', 'P3')},
        'escaped_defect_rate': counts['after_approval'] / defects
        if defects and not counts['external_review_incomplete'] else None,
        'tasks_with_incomplete_external_review': counts['external_review_incomplete'],
        'repeated_defect_rate': counts['recurring'] / defects if defects else None,
        'test_pass_rate': counts['test_passed'] / executed if executed else None,
        'test_outcomes': {key: counts['test_' + key] for key in ('passed', 'failed', 'unavailable', 'skipped')},
        'mean_correction_cycles': counts['correction_cycles'] / len(tasks) if tasks else None,
        'mean_reported_regression_coverage_percent': sum(coverage) / len(coverage) if coverage else None,
        'coverage_records': len(coverage),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('ledger', type=Path)
    args = parser.parse_args()
    try:
        with args.ledger.open(encoding='utf-8') as stream:
            result = summarize(json.loads(line) for line in stream if line.strip())
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(1, 'Invalid QA ledger (' + type(error).__name__ + ')\n')
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
