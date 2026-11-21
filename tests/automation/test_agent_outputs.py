from copy import deepcopy
import pytest
from automation.validation import (validate_agent_output, validate_finding,
                                   validate_manifest, fingerprint, patch_digest)


def envelope(finding):
    return {'agent': 'bug-hunter', 'status': 'ok', 'summary': 'Fixture bug reproduced.',
            'findings': [finding], 'features': [], 'task': None}


def test_harmless_defect_has_real_reproducible_evidence(reproduced_bug):
    assert validate_finding(reproduced_bug)['classification'] == 'CONFIRMED'
    assert 'AssertionError' in reproduced_bug['evidence'][0]['output']
    assert validate_agent_output(envelope(reproduced_bug), 'bug-hunter')['status'] == 'ok'


def test_successful_or_empty_reproduction_cannot_be_confirmed(reproduced_bug):
    for evidence in ([], [{'command': ['python', 'check.py'], 'returncode': 0, 'output': 'passed'}]):
        invalid = deepcopy(reproduced_bug); invalid['evidence'] = evidence
        with pytest.raises(ValueError, match='reproduction'):
            validate_finding(invalid)


def test_claimed_verification_is_not_accepted_from_ai(verified_bug):
    with pytest.raises(ValueError, match='verification'):
        validate_agent_output(envelope(verified_bug))
    assert validate_finding(verified_bug, require_verified=True)
    modified = deepcopy(verified_bug)
    modified['evidence'][0]['output'] += ' modified after replay'
    with pytest.raises(ValueError, match='independently'):
        validate_finding(modified, require_verified=True)


def test_role_impersonation_and_extra_envelope_fields_are_rejected(reproduced_bug):
    value = envelope(reproduced_bug)
    with pytest.raises(ValueError, match='identity'):
        validate_agent_output(value, 'qa-reviewer')
    value['publish_now'] = True
    with pytest.raises(ValueError, match='exact envelope'):
        validate_agent_output(value)


def test_fingerprint_is_stable_across_log_changes_and_title_whitespace(reproduced_bug):
    changed = deepcopy(reproduced_bug)
    changed['title'] = '  ADDITION   SUBTRACTS THE SECOND ARGUMENT  '
    changed['evidence'][0]['output'] = 'A new execution log with another timestamp'
    assert fingerprint(changed) == fingerprint(reproduced_bug)
    changed['affected_files'] = ['other.py']
    assert fingerprint(changed) != fingerprint(reproduced_bug)


def test_controlled_repair_manifest_requires_passing_independent_qa(valid_manifest):
    assert validate_manifest(valid_manifest)
    valid_manifest['qa']['tests'][0]['returncode'] = 1
    with pytest.raises(ValueError, match='Passing'):
        validate_manifest(valid_manifest)


def test_failed_reviewer_or_changed_patch_is_rejected(valid_manifest):
    invalid = deepcopy(valid_manifest); invalid['qa']['approved'] = False
    with pytest.raises(ValueError, match='Independent QA'):
        validate_manifest(invalid)
    invalid = deepcopy(valid_manifest); invalid['changes'][0]['content'] += '# unreviewed\n'
    with pytest.raises(ValueError, match='checksum'):
        validate_manifest(invalid)


@pytest.mark.parametrize('path', ['../escape.py', '/tmp/escape.py', '.github/workflows/pwn.yml',
    'automation/config.py', 'src/auth.py', 'src/secrets.py', 'migrations/change.sql',
    'Dockerfile', 'requirements.txt', 'foo/../../escape.py',
    'tests/automation/test_bypass.py', 'agents/qa-reviewer.md', 'nested/AGENTS.md',
    'sitecustomize.py', 'pkg/sitecustomize.py', 'usercustomize.py', 'pytest.ini',
    'tests/conftest.py', 'setup.cfg', 'setup.py', 'tox.ini', '.coveragerc',
    'nested/requirements.txt'])
def test_publisher_blocks_protected_paths_even_with_forged_passed_review(valid_manifest, path):
    valid_manifest['changes'][0]['path'] = path
    digest = patch_digest(valid_manifest['changes'])
    valid_manifest['patch_sha256'] = valid_manifest['qa']['patch_sha256'] = digest
    with pytest.raises(ValueError):
        validate_manifest(valid_manifest)


@pytest.mark.parametrize('content', ['\x00binary', 'api_key = "not-a-real-secret-fixture"'])
def test_binary_or_sensitive_patch_content_is_not_publishable(valid_manifest, content):
    valid_manifest['changes'][0]['content'] = content
    digest = patch_digest(valid_manifest['changes'])
    valid_manifest['patch_sha256'] = valid_manifest['qa']['patch_sha256'] = digest
    with pytest.raises(ValueError, match='sensitive'):
        validate_manifest(valid_manifest)


def test_default_branch_or_unpinned_base_cannot_receive_automated_patch(valid_manifest):
    for changes in ({'branch': 'main'}, {'base': 'develop'}, {'base_sha': 'main'}):
        invalid = {**valid_manifest, **changes}
        with pytest.raises(ValueError):
            validate_manifest(invalid)
