"""Hosted startup regressions: artifact directories and irreversible privilege drop."""
import io
import json
from pathlib import Path
import zipfile
import yaml
from automation.orchestrator import agent_prompt

ROOT = Path(__file__).resolve().parents[2]


def test_restored_artifact_recreates_codex_output_directory(tmp_path):
    archive_bytes = io.BytesIO()
    with zipfile.ZipFile(archive_bytes, 'w') as archive:
        archive.writestr('context.json', json.dumps({'mode': 'daily'}))
        archive.writestr('schema.json', '{}')
    run = tmp_path / '.ai-run'
    with zipfile.ZipFile(io.BytesIO(archive_bytes.getvalue())) as archive:
        archive.extractall(run)
    assert not (run / 'outputs').exists()
    agent_prompt(run, 'bug-hunter')
    # Codex opens --output-last-message before reasoning; its parent must exist.
    with (run / 'outputs' / 'bug-hunter.json').open('w') as stream:
        stream.write('{}')
    assert (run / 'prompts' / 'bug-hunter.md').is_file()


def test_drop_sudo_codex_tasks_have_separate_fresh_jobs():
    pipeline = yaml.safe_load((ROOT / '.github/workflows/ai-engineering.yml').read_text())
    for name, job in pipeline['jobs'].items():
        actions = [step for step in job.get('steps', [])
                   if str(step.get('uses', '')).startswith('openai/codex-action@')]
        assert len(actions) <= 1, f'{name} would try to drop sudo more than once'
    review = pipeline['jobs']['issue-review']
    assert review['permissions'] == {'contents': 'read'}
    assert 'issue-review' in pipeline['jobs']['publish-issues']['needs']
    assert 'issue-review' in pipeline['jobs']['implement']['needs']
