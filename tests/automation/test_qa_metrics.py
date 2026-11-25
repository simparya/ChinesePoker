import pytest

from automation.qa_metrics import summarize


def test_metrics_count_unique_confirmed_defects_and_unknown_checks():
    result = summarize([{
        'task': 'pr-example', 'external_review_complete': True, 'correction_cycles': 2, 'regression_coverage_percent': None,
        'test_outcomes': ['passed', 'failed', 'skipped', 'unavailable'],
        'confirmed_defects': [
            {'id': 'a', 'phase': 'before_approval', 'source': 'internal', 'severity': 'P1', 'recurring': False},
            {'id': 'b', 'phase': 'after_approval', 'source': 'coderabbit', 'severity': 'P2', 'recurring': True},
        ],
    }])
    assert result['escaped_defect_rate'] == result['repeated_defect_rate'] == result['test_pass_rate'] == 0.5
    assert result['coderabbit_after_approval'] == 1
    assert result['severity'] == {'P0': 0, 'P1': 1, 'P2': 1, 'P3': 0}
    assert result['mean_reported_regression_coverage_percent'] is None
    assert result['test_outcomes'] == {'passed': 1, 'failed': 1, 'unavailable': 1, 'skipped': 1}


def test_no_data_leaves_pass_and_defect_rates_unknown():
    metrics = summarize([])
    assert metrics['escaped_defect_rate'] is None
    assert metrics['test_pass_rate'] is None


def test_duplicate_task_records_are_rejected():
    record = {'task': 'duplicate', 'correction_cycles': 0, 'test_outcomes': [], 'confirmed_defects': []}
    with pytest.raises(ValueError, match='unique'):
        summarize([record, record])



@pytest.mark.parametrize('field,value', [('test_outcomes', {}), ('confirmed_defects', '')])
def test_malformed_empty_collections_are_not_counted_as_review_records(field, value):
    record = {'task': 'malformed', 'correction_cycles': 0, 'test_outcomes': [], 'confirmed_defects': []}
    record[field] = value
    with pytest.raises(ValueError, match='must be lists'):
        summarize([record])


def test_missing_external_review_keeps_escaped_rate_unknown():
    record = {'task': 'unreviewed', 'correction_cycles': 0, 'test_outcomes': ['passed'],
              'confirmed_defects': [
                  {'id': 'a', 'phase': 'before_approval', 'source': 'internal',
                   'severity': 'P2', 'recurring': False},
              ]}
    metrics = summarize([record])
    assert metrics['confirmed_before_approval'] == 1
    assert metrics['escaped_defect_rate'] is None
    assert metrics['tasks_with_incomplete_external_review'] == 1
