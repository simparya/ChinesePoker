"""Incomplete provider responses remain visible blockers, never successful work."""
import json
import pytest
from automation import orchestrator
from automation.validation import validate_agent_output


def envelope(role, status='ok'):
    return {'agent': role, 'status': status, 'summary': 'Controlled fixture result.',
            'findings': [], 'features': [], 'task': None}


@pytest.mark.parametrize('raw', ['', '   \n', '{"agent":', '```json\n{}\n```', '{"unexpected":"private detail"}'])
def test_invalid_agent_output_becomes_safe_blocked_record(tmp_path, raw):
    output = tmp_path / 'outputs' / 'bug-hunter.json'
    output.parent.mkdir()
    output.write_text(raw)
    orchestrator.sanitize(tmp_path)
    result = json.loads(output.read_text())
    validate_agent_output(result, 'bug-hunter')
    assert result['status'] == 'blocked'
    assert result['findings'] == [] and result['features'] == [] and result['task'] is None
    assert 'private detail' not in output.read_text()


def test_failed_provider_output_blocks_planning_and_issue_publication(tmp_path, monkeypatch):
    for role in ('repository-intelligence', 'security-auditor'):
        orchestrator.dump(tmp_path / 'outputs' / (role + '.json'), envelope(role))
    (tmp_path / 'outputs/bug-hunter.json').write_text('')
    orchestrator.sanitize(tmp_path)
    analysis = orchestrator.aggregate(tmp_path, 'daily')
    assert analysis['complete'] is False
    assert analysis['agents']['bug-hunter'] == 'blocked'
    assert orchestrator.plan(tmp_path, 'daily') is None
    monkeypatch.setattr(orchestrator, 'client', lambda **kw: pytest.fail('Incomplete inspection attempted publication'))
    with pytest.raises(RuntimeError, match='incomplete'):
        orchestrator.publish_issues(tmp_path)
    assert orchestrator.report(tmp_path, 'daily')['completed'] is False


def test_blocked_coding_output_cannot_produce_patch(tmp_path, monkeypatch):
    orchestrator.dump(tmp_path / 'task.json', {'role': 'debugging-agent'})
    orchestrator.dump(tmp_path / 'outputs/debugging-agent.json', envelope('debugging-agent', 'blocked'))
    monkeypatch.setattr(orchestrator, 'git', lambda *args: pytest.fail('Blocked coder reached patch capture'))
    with pytest.raises(RuntimeError, match='did not complete'):
        orchestrator.changes(tmp_path)


def test_blocked_documentation_is_not_reported_as_completed(tmp_path):
    orchestrator.dump(tmp_path / 'analysis.json', {'complete': True, 'agents': {}, 'findings': [], 'features': []})
    orchestrator.dump(tmp_path / 'context.json', {'base_sha': 'a' * 40, 'errors': []})
    orchestrator.dump(tmp_path / 'outputs/documentation-agent.json', envelope('documentation-agent', 'blocked'))
    result = orchestrator.report(tmp_path, 'daily')
    assert result['completed'] is False
    assert result['agents']['documentation-agent'] == 'blocked'
    assert 'last_success_sha' not in orchestrator.read(tmp_path / 'state.json')


def test_workflow_does_not_call_more_agents_after_inspection_failure():
    from pathlib import Path
    import yaml
    pipeline = yaml.safe_load((Path(__file__).resolve().parents[2] / '.github/workflows/ai-engineering.yml').read_text())
    planner = next(step for step in pipeline['jobs']['plan']['steps']
                   if str(step.get('uses', '')).startswith('openai/codex-action@'))
    assert planner['if'] == "steps.aggregate.outputs.complete == 'true'"
    assert pipeline['jobs']['issue-review']['if'] == "needs.plan.outputs.inspection_complete == 'true'"
    reporter = next(step for step in pipeline['jobs']['report']['steps']
                    if str(step.get('uses', '')).startswith('openai/codex-action@'))
    assert "needs.inspect.result == 'success'" in reporter['if']
