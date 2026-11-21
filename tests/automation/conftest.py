"""Controlled fixtures: no OpenAI or live GitHub services are called by these tests."""
from pathlib import Path
import subprocess
import sys
import pytest


@pytest.fixture
def broken_project(tmp_path):
    project = tmp_path / 'fixture-project'
    project.mkdir()
    (project / 'calculator.py').write_text('def add(a, b):\n    return a - b\n')
    (project / 'check.py').write_text(
        'from calculator import add\n'
        'assert add(2, 3) == 5, "add(2, 3) must equal 5"\n'
    )
    (project / 'tests').mkdir()
    (project / 'tests/test_calculator.py').write_text(
        'from calculator import add\n'
        'def test_add():\n    assert add(2, 3) == 5\n'
    )
    return project


@pytest.fixture
def reproduced_bug(broken_project):
    command = [sys.executable, '-m', 'pytest', 'tests/test_calculator.py', '-q']
    result = subprocess.run(command, cwd=broken_project, capture_output=True, text=True)
    assert result.returncode != 0
    return {
        'title': 'Addition subtracts the second argument',
        'affected_files': ['calculator.py'],
        'description': 'The addition function subtracts instead of adding.',
        'expected': 'add(2, 3) returns 5.',
        'actual': 'add(2, 3) returns -1.',
        'reproduction': ['Run the isolated fixture check.py.'],
        'evidence': [{'command': command, 'returncode': result.returncode,
                      'output': result.stdout + result.stderr}],
        'severity': 'Medium',
        'confidence': 1.0,
        'classification': 'CONFIRMED',
        'sensitive': False,
        'suggested_fix': 'Replace subtraction with addition.',
        'acceptance_criteria': ['The existing addition assertion passes.'],
    }


@pytest.fixture
def verified_bug(reproduced_bug):
    import hashlib
    evidence = reproduced_bug['evidence'][0]
    reproduced_bug['verification'] = {
        'reproduced': True,
        'command': evidence['command'],
        'returncode': evidence['returncode'],
        'evidence_sha256': hashlib.sha256(evidence['output'].encode()).hexdigest(),
    }
    return reproduced_bug


@pytest.fixture
def valid_manifest():
    from automation.validation import patch_digest
    changes = [{'path': 'calculator.py', 'content': 'def add(a, b):\n    return a + b\n'}]
    digest = patch_digest(changes)
    return {'branch': 'ai/fix/17-addition', 'base': 'main', 'base_sha': 'a' * 40,
            'title': 'Fix addition arithmetic', 'body': 'Fixes #17. Adds regression coverage.',
            'changes': changes, 'patch_sha256': digest,
            'qa': {'reviewer': 'qa-reviewer', 'approved': True, 'patch_sha256': digest,
                   'tests': [{'command': ['python', '-m', 'pytest'], 'returncode': 0}]}}
