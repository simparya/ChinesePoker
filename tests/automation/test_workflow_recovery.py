import json
import pytest
from automation.state_manager import StateManager


def test_interrupted_task_is_recovered_while_completed_work_is_not_repeated(tmp_path):
    path = tmp_path / 'state.json'
    first = StateManager(path)
    assert first.begin('analysis')
    first.complete('analysis', {'findings': 0})
    assert first.begin('repair')
    # Simulate process termination without a completion callback.
    recovered = StateManager(path)
    assert recovered.begin('analysis') is False
    assert recovered.begin('repair') is True
    assert recovered.state['tasks']['repair']['attempts'] == 2
    recovered.complete('repair', {'draft': 'fixture-only'})
    next_run = StateManager(path)
    assert next_run.unfinished() == {}
    assert next_run.begin('repair') is False
    assert json.loads(path.read_text())['tasks']['analysis']['result'] == {'findings': 0}
    assert list(tmp_path.glob('.state-*')) == []


def test_retry_budget_includes_interrupted_attempts(tmp_path):
    path = tmp_path / 'state.json'
    assert StateManager(path).begin('repair', max_retries=1)
    assert StateManager(path).begin('repair', max_retries=1)
    exhausted = StateManager(path)
    assert not exhausted.begin('repair', max_retries=1)
    assert exhausted.state['tasks']['repair']['attempts'] == 2


def test_corrupt_state_does_not_silently_discard_deduplication_history(tmp_path):
    path = tmp_path / 'state.json'
    path.write_text('{"version": 999}')
    with pytest.raises(ValueError, match='corrupt'):
        StateManager(path)
    assert path.read_text() == '{"version": 999}'
