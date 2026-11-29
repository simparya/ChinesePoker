"""Validate untrusted agent data before passing it across trust boundaries."""
import hashlib
import json
from pathlib import PurePosixPath
import re

ROLES = {'orchestrator', 'repository-intelligence', 'bug-hunter', 'security-auditor',
         'github-issue-manager', 'debugging-agent', 'feature-researcher',
         'feature-developer', 'qa-reviewer', 'documentation-agent'}
CLASSIFICATIONS = {'CONFIRMED', 'SUSPECTED', 'NOT_REPRODUCIBLE', 'DUPLICATE', 'FALSE_POSITIVE'}
SECRET_PATTERN = re.compile(r'(?i)(?:-----BEGIN [A-Z ]*PRIVATE KEY-----|(?:gh[pousr]_|github_pat_|sk-(?:proj-)?)[A-Za-z0-9_-]{12,}|(?:api[_-]?key|password|secret|token)\s*[:=]\s*["\']?[^\s"\']{8,})')


def text(value, name, limit=20000):
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValueError(f'{name} must be nonempty bounded text')
    return value


def safe_path(path):
    if not isinstance(path, str) or not path or len(path) > 250 or '\\' in path or '\x00' in path:
        raise ValueError('Invalid repository path')
    p = PurePosixPath(path)
    if p.is_absolute() or '..' in p.parts or '.' in p.parts or str(p) != path:
        raise ValueError('Path must be canonical and stay in repository')
    return path


def validate_finding(finding, require_verified=False):
    if not isinstance(finding, dict):
        raise ValueError('Finding must be an object')
    required = {'title', 'affected_files', 'description', 'expected', 'actual', 'reproduction', 'evidence', 'severity', 'confidence', 'classification', 'sensitive', 'suggested_fix', 'acceptance_criteria'}
    if not required <= finding.keys():
        raise ValueError('Missing finding fields: ' + ', '.join(sorted(required - finding.keys())))
    for key in ('title', 'description', 'expected', 'actual', 'suggested_fix'):
        text(finding[key], key)
    for key in ('affected_files', 'reproduction', 'acceptance_criteria'):
        if not isinstance(finding[key], list) or not finding[key] or len(finding[key]) > 100:
            raise ValueError(f'{key} must be a nonempty bounded list')
        for item in finding[key]:
            text(item, key)
    for path in finding['affected_files']:
        safe_path(path)
    if finding['classification'] not in CLASSIFICATIONS or finding['severity'] not in ('Critical', 'High', 'Medium', 'Low'):
        raise ValueError('Invalid finding classification/severity')
    if type(finding['confidence']) not in (int, float) or not 0 <= finding['confidence'] <= 1:
        raise ValueError('Confidence must be between zero and one')
    if type(finding['sensitive']) is not bool:
        raise ValueError('Sensitive must be boolean')
    evidence = finding['evidence']
    if not isinstance(evidence, list) or len(evidence) > 30:
        raise ValueError('Evidence must be a bounded list')
    for item in evidence:
        if not isinstance(item, dict) or not {'command', 'returncode', 'output'} <= item.keys():
            raise ValueError('Evidence must contain command, returncode, output')
        command = item['command']
        if not (isinstance(command, str) and command.strip()) and not (isinstance(command, list) and command and all(isinstance(arg, str) for arg in command)):
            raise ValueError('Evidence command invalid')
        if type(item['returncode']) is not int or not isinstance(item['output'], str):
            raise ValueError('Invalid execution evidence')
    failing = [item for item in evidence if item['returncode'] != 0 and item['output'].strip()]
    if finding['classification'] == 'CONFIRMED' and not failing:
        raise ValueError('Confirmed findings require failing reproduction evidence')
    if require_verified:
        proof = finding.get('verification', {})
        if proof.get('reproduced') is not True or not any(
            proof.get('command') == item['command'] and proof.get('returncode') == item['returncode']
            and proof.get('evidence_sha256') == hashlib.sha256(item['output'].encode()).hexdigest()
            for item in failing):
            raise ValueError('Publisher requires independently replayed reproduction evidence')
    return finding


def fingerprint(finding):
    validate_finding(finding)
    # Ignore volatile logs, line numbers and discovery dates.
    identity = {'title': ' '.join(finding['title'].casefold().split()),
                'files': sorted(set(finding['affected_files'])),
                'expected': ' '.join(finding['expected'].casefold().split())}
    return hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()


def validate_agent_output(value, expected_agent=None):
    if not isinstance(value, dict) or set(value) != {'agent', 'status', 'summary', 'findings', 'features', 'task'}:
        raise ValueError('Agent output must use the exact envelope')
    if value['agent'] not in ROLES or (expected_agent is not None and value['agent'] != expected_agent):
        raise ValueError('Unexpected agent identity')
    if value['status'] not in ('ok', 'blocked', 'failed'):
        raise ValueError('Invalid agent status')
    text(value['summary'], 'summary')
    if not isinstance(value['findings'], list) or len(value['findings']) > 50:
        raise ValueError('Invalid findings list')
    for finding in value['findings']:
        if 'verification' in finding:
            raise ValueError('AI outputs cannot assert trusted execution verification')
        validate_finding(finding)
    if not isinstance(value['features'], list) or len(value['features']) > 10 or any(not isinstance(item, dict) for item in value['features']):
        raise ValueError('Invalid features list')
    if value['task'] is not None and not isinstance(value['task'], dict):
        raise ValueError('Task must be an object or null')
    return value


def patch_digest(changes):
    return hashlib.sha256(json.dumps(changes, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def validate_manifest(manifest, default_branch='main'):
    if not isinstance(manifest, dict):
        raise ValueError('Manifest must be an object')
    branch = manifest.get('branch', '')
    from .research import EXPERIMENT, ready_base
    research_branch = ready_base(branch, default_branch)
    if not research_branch and not re.fullmatch(r'ai/(?:fix/\d+-|feature/)[a-z0-9][a-z0-9-]{0,79}', branch):
        raise ValueError('Dedicated ai/fix/<issue>-slug or ai/feature/slug branch required')
    if branch == default_branch or manifest.get('base') != default_branch:
        raise ValueError('Unexpected base or default-branch mutation')
    if not re.fullmatch('[0-9a-f]{40}', manifest.get('base_sha', '')):
        raise ValueError('Pinned base SHA required')
    text(manifest.get('title'), 'PR title', 240)
    text(manifest.get('body'), 'PR body')
    changes = manifest.get('changes')
    if not isinstance(changes, list) or not changes or len(changes) > 30:
        raise ValueError('Expected 1–30 scoped file changes')
    names = set()
    total = 0
    for change in changes:
        if not isinstance(change, dict) or set(change) != {'path', 'content'}:
            raise ValueError('Only text file additions/updates permitted, no modes or deletion')
        path = safe_path(change['path'])
        if research_branch and not EXPERIMENT.fullmatch(path):
            raise ValueError('Research changes must remain experimental')

        if path in names:
            raise ValueError('Duplicate changed path')
        names.add(path)
        parts = PurePosixPath(path).parts
        forbidden = ('.github', '.git', 'automation', '.codex', '.agents', 'infrastructure', 'terraform', 'migrations')
        if (path.startswith('tests/automation/') or (path.startswith('agents/') and path.endswith('.md'))) or parts[0] in forbidden or any(re.search(r'(?i)(?:^|[_.-])(auth|authentication|authorization|credentials?|secrets?|passwords?|tokens?|migrations?)(?:[_.-]|$)', part) for part in parts):
            raise ValueError('Protected infrastructure/authentication path requires human approval')
        protected_names = {'AGENTS.md', '.codex', '.agents', 'sitecustomize.py', 'usercustomize.py', 'conftest.py'}
        protected_root = {'Dockerfile', 'docker-compose.yml', 'pyproject.toml', 'vercel.json',
                          'public_web/server.py', 'chinese_poker/web.py', 'pytest.ini', '.python-version',
                          'setup.cfg', 'setup.py', 'tox.ini', '.coveragerc'}
        if (any(part in protected_names or part.startswith('requirements') for part in parts)
                or path in protected_root or path.endswith('.pth')):
            raise ValueError('Protected execution/dependency configuration path')
        content = change['content']
        if not isinstance(content, str) or '\x00' in content or SECRET_PATTERN.search(content):
            raise ValueError('Binary, sensitive, or deleted content forbidden')
        total += len(content.encode())
    if total > 200000:
        raise ValueError('Patch exceeds publication budget')
    digest = patch_digest(changes)
    if manifest.get('patch_sha256') != digest:
        raise ValueError('Patch checksum mismatch')
    qa = manifest.get('qa', {})
    tests = qa.get('tests', [])
    if qa.get('reviewer') != 'qa-reviewer' or qa.get('approved') is not True or qa.get('patch_sha256') != digest:
        raise ValueError('Independent QA approval tied to exact patch required')
    if not isinstance(tests, list) or not tests or any(not isinstance(item, dict) or type(item.get('returncode')) is not int or item['returncode'] != 0 or not item.get('command') for item in tests):
        raise ValueError('Passing independently executed QA tests required')
    return manifest
