import json
from automation.security_scan import summarize


def test_scanner_results_expose_only_counts_not_private_details():
    result = summarize('dependencies', 1, json.dumps({'dependencies': [
        {'name': 'package', 'vulns': [{'id': 'private-id', 'description': 'private-detail'}]}]}))
    assert result == {'status': 'completed', 'findings': 1, 'returncode': 1}
    assert 'private' not in json.dumps(result)
    assert summarize('static', 0, '{"results": []}')['findings'] == 0


def test_missing_or_failed_scanner_is_blocked_not_clean():
    for code, raw in ((1, 'No module named pip_audit'), (2, '{"results": []}'), (1, '{"results": []}')):
        assert summarize('static', code, raw)['status'] == 'blocked'
