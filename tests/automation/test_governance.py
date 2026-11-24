"""Real Git fixtures and offline governance failure/recovery regression cases."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import pytest
import yaml
from automation import governance as gov

ROOT = Path(__file__).resolve().parents[2]
PIN = 'a' * 40
POLICY = {'version': 1, 'max_changed_files': 40, 'max_changed_lines': 3000,
          'max_source_additions': 1500, 'max_file_bytes': 1000000}


def git(root, *args):
    return subprocess.check_output([shutil.which('git'), '-c', 'commit.gpgsign=false', *args], cwd=root, text=True).strip()


@pytest.fixture
def project(tmp_path):
    root = tmp_path/'repo'; root.mkdir()
    git(root, 'init', '-q'); git(root, 'config', 'user.name', 'Policy Test'); git(root, 'config', 'user.email', 'policy@example.test')
    def commit(files):
        for name, content in files.items():
            path = root/name
            if content is None:
                path.unlink()
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(content if isinstance(content, bytes) else content.encode())
        git(root, 'add', '-A'); git(root, 'commit', '-qm', 'test: fixture')
        return git(root, 'rev-parse', 'HEAD')
    base = commit({gov.POLICY: json.dumps(POLICY), 'app.py': 'value = 1\n',
                   'README.md': '[Guide](docs/guide.md)\n', 'docs/guide.md': '# Guide\n',
                   '.github/workflows/ci.yml': f'on: [pull_request]\njobs:\n  test:\n    steps:\n      - uses: actions/checkout@{PIN}\n'})
    return root, base, commit


def repository(project, files):
    root, base, commit = project
    return gov.Repository(root, base, commit(files))


def event(title='feat(ui): add useful feedback', fork=False, editable=True):
    return {'pull_request': {'title': title, 'maintainer_can_modify': editable,
        'head': {'repo': {'full_name': 'contributor/fork' if fork else 'simparya/ChinesePoker'}},
        'base': {'repo': {'full_name': 'simparya/ChinesePoker'}}}}


@pytest.mark.parametrize('title', ['feat(ui): add feedback', 'fix: preserve ties', 'docs: explain checks',
                                  'ci: pin actions', 'refactor(game)!: update interface'])
def test_conventional_pr_titles_pass_without_linting_historical_commits(title):
    assert not gov.lint_title(event(title))


@pytest.mark.parametrize('title', ['Update tests', '', 'feat: ', 'feat: first\n::error::injection', 'feat: '+('x'*120), None])
def test_invalid_or_multiline_pr_titles_fail_safely(title):
    assert gov.lint_title(event(title))


def test_metadata_checks_are_not_applicable_on_merge_queue_or_manual_runs():
    assert gov.lint_title({}) == gov.maintainer_edits({}) == []


@pytest.mark.parametrize('fork,editable,passes', [(False, False, True), (True, True, True), (True, False, False), (True, 'true', False)])
def test_forks_require_real_maintainer_edit_permission(fork, editable, passes):
    assert (not gov.maintainer_edits(event(fork=fork, editable=editable))) == passes


def test_deleted_fork_metadata_fails_closed():
    value = event(fork=True); value['pull_request']['head']['repo'] = None
    assert gov.maintainer_edits(value)


def test_change_classification_and_immutable_refs(project):
    repo = repository(project, {'game/rule.py': 'value=2\n', 'docs/new.md': '# New\n', 'data.bin': b'\x00\xff'})
    result = gov.evaluate('changes', repo, {})
    assert result['passed']
    assert result['details'] == {'files': 3, 'source_files': 1, 'documentation_files': 1, 'binary_files': 1}
    with pytest.raises(ValueError): gov.Repository(repo.root, 'main;echo injected', repo.head)
    assert not gov.evaluate('changes', gov.Repository(repo.root, repo.head, repo.head), {})['passed']


def test_merge_base_diff_excludes_unrelated_base_branch_updates(project):
    root, base, commit = project
    head = commit({'feature.py': 'feature=1\n'})
    git(root, 'reset', '--hard', base)
    current_base = commit({'base-only.py': 'base=1\n'})
    repo = gov.Repository(root, current_base, head)
    assert [change.path for change in repo.changes()] == ['feature.py']


def test_tabs_newlines_and_shell_text_in_paths_remain_inert(project):
    filename = 'odd\tname\n$(touch injected).py'
    repo = repository(project, {filename: 'pass\n'})
    assert repo.changes()[0].path == filename
    assert gov.evaluate('changes', repo, {})['passed']
    assert not (repo.root/'injected').exists()


@pytest.mark.parametrize('action', ['actions/checkout@v4', 'org/repo@main', '${{ github.event.pull_request.title }}', 'docker://image:latest'])
def test_mutable_or_dynamic_action_references_fail(project, action):
    repo = repository(project, {'.github/workflows/ci.yml': 'on: [pull_request]\njobs:\n  test:\n    steps:\n      - uses: '+action+'\n'})
    assert gov.workflow_errors(repo)


def test_immutable_action_pins_and_container_digests_pass(project):
    repo = repository(project, {'.github/workflows/ci.yml': 'on: [pull_request]\njobs:\n  test:\n    steps:\n      - uses: actions/checkout@'+PIN+'\n      - uses: docker://image@sha256:'+('b'*64)+'\n'})
    assert gov.workflow_errors(repo) == []


def test_local_composite_actions_cannot_hide_mutable_nested_uses(project):
    repo = repository(project, {'.github/workflows/ci.yml': 'on: [pull_request]\njobs:\n  test:\n    steps:\n      - uses: ./.github/actions/local\n',
                               '.github/actions/local/action.yml': 'runs:\n  using: composite\n  steps:\n    - uses: org/action@main\n'})
    assert any('pin every external' in error for error in gov.workflow_errors(repo))


def test_missing_local_actions_duplicate_yaml_keys_and_privileged_events_fail(project):
    root, base, commit = project
    missing = 'on: [pull_request]\njobs:\n  test:\n    steps:\n      - uses: ./.github/actions/missing\n'
    assert gov.workflow_errors(gov.Repository(root, base, commit({'.github/workflows/ci.yml': missing})))
    duplicate = 'on: [pull_request]\njobs: {}\njobs: {}\n'
    with pytest.raises(ValueError): gov.workflow_errors(gov.Repository(root, base, commit({'.github/workflows/ci.yml': duplicate})))
    target = 'on: [pull_request_target]\njobs:\n  check:\n    steps: []\n'
    assert gov.workflow_errors(gov.Repository(root, base, commit({'.github/workflows/ci.yml': target})))


def test_pr_title_shell_interpolation_is_rejected_but_env_transport_is_allowed(project):
    root, base, commit = project
    dangerous = 'on: [pull_request]\njobs:\n  check:\n    steps:\n      - run: echo "${{ github.event.pull_request.title }}"\n'
    assert any('untrusted' in error for error in gov.workflow_errors(gov.Repository(root, base, commit({'.github/workflows/ci.yml': dangerous}))))
    safe = 'on: [pull_request]\njobs:\n  check:\n    steps:\n      - env:\n          TITLE: ${{ github.event.pull_request.title }}\n        run: printf "%s" "$TITLE"\n'
    assert not gov.workflow_errors(gov.Repository(root, base, commit({'.github/workflows/ci.yml': safe})))


def test_growth_thresholds_count_deletions_and_source_additions_separately():
    limits = dict(POLICY, max_changed_files=1, max_changed_lines=5, max_source_additions=3)
    at_limit = [gov.Change('app.py', 3, 2)]
    assert gov.growth_errors(at_limit, {}, limits)[0] == []
    over = [gov.Change('app.py', 4, 2), gov.Change('old.py', 0, 100)]
    errors, _ = gov.growth_errors(over, {}, limits)
    assert len(errors) == 3


def test_binary_files_are_subject_to_byte_limits(project):
    repo = repository(project, {'model.bin': b'\x00' * 64})
    errors, _ = gov.growth_errors(repo.changes(), repo.tree(repo.head), dict(POLICY, max_file_bytes=32))
    assert errors and 'byte limit' in errors[0]


def test_pr_cannot_raise_its_own_growth_budget(project):
    root, base, commit = project
    tightened = dict(POLICY, max_source_additions=2)
    base = commit({gov.POLICY: json.dumps(tightened)})
    head = commit({gov.POLICY: json.dumps(dict(tightened, max_source_additions=9999)), 'big.py': 'line\n'*4})
    repo = gov.Repository(root, base, head)
    assert gov.load_policy(repo)['max_source_additions'] == 2
    assert not gov.evaluate('codebase-growth-guardrails', repo, {})['passed']


@pytest.mark.parametrize('value', [{'version': 99}, dict(POLICY, max_changed_files=-1), dict(POLICY, extra=True)])
def test_invalid_base_policy_is_not_silently_replaced(project, value):
    root, _, commit = project
    base = commit({gov.POLICY: json.dumps(value)}); head = commit({'app.py': 'value=3\n'})
    with pytest.raises(ValueError): gov.load_policy(gov.Repository(root, base, head))


def test_documentation_links_and_reference_definitions_pass_offline(project):
    repo = repository(project, {'docs/new.md': '[Guide](guide.md#heading)\n[ref]: ../app.py\n![image](../app.py)\n[external](https://example.invalid/no-network)\n```md\n[example](not-a-real-target)\n```\n'})
    assert gov.documentation_errors(repo, repo.changes()) == []


@pytest.mark.parametrize('link', ['missing.md', '../../outside.md', '%2e%2e/%2e%2e/outside.md', 'javascript:alert(1)'])
def test_broken_or_escaping_documentation_links_fail(project, link):
    repo = repository(project, {'docs/new.md': '[link]('+link+')\n'})
    assert gov.documentation_errors(repo, repo.changes())


def test_deleting_a_target_checks_references_in_unchanged_markdown(project):
    repo = repository(project, {'docs/guide.md': None})
    assert any('README.md' in error for error in gov.documentation_errors(repo, repo.changes()))


def test_governance_changes_require_docs_but_normal_repairs_do_not(project):
    root, base, commit = project
    repo = gov.Repository(root, base, commit({gov.POLICY: json.dumps(dict(POLICY, max_changed_files=39))}))
    assert gov.documentation_errors(repo, repo.changes())
    repo = gov.Repository(root, base, commit({'docs/policy.md': '# Limits explained\n'}))
    assert not gov.documentation_errors(repo, repo.changes())


def test_cli_exit_codes_and_summary_are_safe_and_recoverable(project, tmp_path):
    repo = repository(project, {'app.py': 'value=3\n'})
    payload = tmp_path/'event.json'; summary = tmp_path/'summary.md'
    payload.write_text(json.dumps(event('bad\n::error::payload')))
    command = [sys.executable, str(ROOT/'automation/governance.py'), 'commit-lint', '--repo', str(repo.root),
               '--base', repo.base, '--head', repo.head, '--event', str(payload)]
    env = dict(os.environ, GITHUB_STEP_SUMMARY=str(summary), GITHUB_EVENT_NAME='pull_request')
    failed = subprocess.run(command, env=env, capture_output=True, text=True)
    assert failed.returncode == 1 and not json.loads(failed.stdout)['passed']
    assert '::error::payload' not in failed.stdout
    payload.write_text(json.dumps(event()))
    passed = subprocess.run(command, env=env, capture_output=True, text=True)
    assert passed.returncode == 0 and json.loads(passed.stdout)['passed']
    payload.write_text('{}')
    assert subprocess.run(command, env=env, capture_output=True).returncode == 1
    assert '<pre>' in summary.read_text()


def test_governance_workflow_always_reports_all_checks_with_no_write_token():
    workflow = yaml.safe_load((ROOT/'.github/workflows/governance.yml').read_text())
    events = workflow.get('on', workflow.get(True))
    assert set(events) == {'pull_request', 'merge_group', 'workflow_dispatch'}
    assert 'paths' not in events['pull_request'] and 'paths-ignore' not in events['pull_request']
    assert workflow['permissions'] == {'contents': 'read'}
    policy = workflow['jobs']['policy']
    assert set(policy['strategy']['matrix']['check']) == set(gov.CHECKS)
    assert policy['strategy']['fail-fast'] is False
    scripts = '\n'.join(step.get('run', '') for step in policy['steps'])
    assert '$BASE_SHA:automation/governance.py' in scripts and 'policy_sha="$BASE_SHA"' in scripts
    assert 'pull_request_target' not in events
    for job in workflow['jobs'].values():
        assert all(value != 'write' for value in job.get('permissions', {}).values())
        for step in job.get('steps', []):
            assert 'secrets.' not in str(step)
            if step.get('uses', '').startswith('actions/checkout@'):
                assert step['with']['persist-credentials'] is False
    aggregate = workflow['jobs']['checks']
    assert aggregate['if'] == 'always()'
    assert set(aggregate['needs']) == {'policy', 'workflow-tests'}
    assert 'test "$POLICY_RESULT" = success' in aggregate['steps'][0]['run']
    assert 'test "$TEST_RESULT" = success' in aggregate['steps'][0]['run']


@pytest.mark.parametrize('policy,tests,passes', [
    ('success', 'success', True), ('failure', 'success', False),
    ('skipped', 'success', False), ('cancelled', 'success', False),
    ('success', 'failure', False), ('success', 'skipped', False),
    ('success', 'cancelled', False),
])
def test_actual_aggregate_script_rejects_failed_skipped_or_cancelled_jobs(policy, tests, passes):
    workflow = yaml.safe_load((ROOT/'.github/workflows/governance.yml').read_text())
    script = workflow['jobs']['checks']['steps'][0]['run']
    result = subprocess.run([shutil.which('bash'), '-e', '-c', script],
                            env={'POLICY_RESULT': policy, 'TEST_RESULT': tests}, capture_output=True)
    assert (result.returncode == 0) == passes


def test_yaml_object_constructors_are_rejected(project):
    repo = repository(project, {'.github/workflows/ci.yml': 'on: [pull_request]\njobs: !!python/tuple [unsafe, object]\n'})
    with pytest.raises(yaml.YAMLError):
        gov.workflow_errors(repo)


@pytest.mark.parametrize('remaining', [False, True])
def test_unchanged_directory_links_only_fail_when_the_whole_directory_disappears(project, remaining):
    root, _, commit = project
    files = {'README.md': '[Guide directory](docs/)\n'}
    if remaining:
        files['docs/other.md'] = '# Still here\n'
    base = commit(files)
    head = commit({'docs/guide.md': None})
    repo = gov.Repository(root, base, head)
    errors = gov.documentation_errors(repo, repo.changes())
    if remaining:
        assert errors == []
    else:
        assert errors == ['README.md: missing local link target: docs/']


@pytest.mark.parametrize('destination', ['guide(v1).md', 'guide(v1)(draft).md',
                                       '<guide(v1).md>', r'guide\(v1\).md'])
def test_documentation_destinations_preserve_balanced_parentheses(project, destination):
    repo = repository(project, {'docs/new.md': f'[Versioned guide]({destination})\n',
                               'docs/guide(v1).md': '# Versioned guide\n',
                               'docs/guide(v1)(draft).md': '# Draft guide\n'})
    assert gov.documentation_errors(repo, repo.changes()) == []


@pytest.mark.parametrize('candidate', [None, '{invalid JSON', '{}',
                                      json.dumps(dict(POLICY, max_changed_files=-1)),
                                      json.dumps(dict(POLICY, version=True))])
def test_adopted_policy_cannot_be_deleted_or_broken_by_candidate(project, candidate):
    repo = repository(project, {gov.POLICY: candidate})
    with pytest.raises(ValueError):
        gov.load_policy(repo)
    # The base is valid independently of the rejected candidate.
    assert json.loads(repo.read(gov.POLICY, repo.base)) == POLICY


def test_valid_candidate_policy_is_checked_but_base_limits_still_govern(project):
    repo = repository(project, {gov.POLICY: json.dumps(dict(POLICY, max_source_additions=1)),
                               'new.py': 'one\ntwo\nthree\n'})
    assert gov.load_policy(repo) == POLICY
    assert gov.evaluate('codebase-growth-guardrails', repo, {})['passed']


@pytest.mark.parametrize('filename', ['action.yml', 'action.yaml'])
@pytest.mark.parametrize('nested_pin', ['main', PIN])
def test_referenced_local_actions_outside_actions_directory_are_scanned(project, filename, nested_pin):
    repo = repository(project, {
        '.github/workflows/ci.yml': 'on: [pull_request]\njobs:\n  test:\n    steps:\n      - uses: ./.github/actions/entry\n',
        '.github/actions/entry/action.yml': 'runs:\n  using: composite\n  steps:\n    - uses: ./.github/shared/review\n',
        '.github/shared/review/'+filename: 'runs:\n  using: composite\n  steps:\n    - uses: org/action@'+nested_pin+'\n',
    })
    errors = gov.workflow_errors(repo)
    if nested_pin == PIN:
        assert errors == []
    else:
        assert any('.github/shared/review/'+filename in error and 'pin every external' in error for error in errors)


def test_local_action_directory_restriction_is_preserved(project):
    repo = repository(project, {
        '.github/workflows/ci.yml': 'on: [pull_request]\njobs:\n  test:\n    steps:\n      - uses: ./external\n',
        'external/action.yml': 'runs:\n  using: composite\n  steps: []\n',
    })
    assert any('must stay inside .github/' in error for error in gov.workflow_errors(repo))


@pytest.mark.parametrize('text', [
    '[example](missing.md',
    '[example](missing(v1).md',
    '[example](<missing.md>',
    '[example](missing.md "Title"',
    '[example](missing.md "Unclosed title)',
    '[example](missing.md junk)',
    '[example](missing.md\n  "Title"',
    '[example](<missing.md>\n\n)',
])
def test_incomplete_or_invalid_inline_links_are_text_not_missing_targets(project, text):
    repo = repository(project, {'docs/new.md': text+'\n'})
    assert list(gov.markdown_targets(text)) == []
    assert gov.documentation_errors(repo, repo.changes()) == []


@pytest.mark.parametrize('destination,title', [
    ('guide(v1).md', ''),
    ('guide(v1).md', ' "Title with (parentheses)"'),
    ('<guide(v1).md>', " 'Title'"),
    ('guide(v1).md', ' (Title)'),
    ('guide(v1).md', r' "Escaped \"title\""'),
])
def test_complete_links_keep_balanced_destinations_and_optional_titles(project, destination, title):
    text = f'[Guide]({destination}{title})'
    repo = repository(project, {'docs/new.md': text+'\n', 'docs/guide(v1).md': '# Guide\n'})
    assert list(gov.markdown_targets(text)) == ['guide(v1).md']
    assert gov.documentation_errors(repo, repo.changes()) == []


@pytest.mark.parametrize('angled', [False, True])
@pytest.mark.parametrize('exists', [False, True])
@pytest.mark.parametrize('tail', [')', '  "Guide title")'])
def test_inline_links_accept_one_line_ending_before_the_closing_tail(project, angled, exists, tail):
    target = 'guide(v1).md'
    destination = f'<{target}>' if angled else target
    text = f'[Guide]({destination}\n{tail}'
    files = {'docs/new.md': text + '\n'}
    if exists:
        files['docs/' + target] = '# Guide\n'
    repo = repository(project, files)
    assert list(gov.markdown_targets(text)) == [target]
    expected = [] if exists else ['docs/new.md: missing local link target: ' + target]
    assert gov.documentation_errors(repo, repo.changes()) == expected


@pytest.mark.parametrize('destination', ['missing.md', '<missing.md>'])
@pytest.mark.parametrize('heading', ['# ', '   ###### ', '> # ', '- # '])
def test_atx_heading_links_cannot_close_in_the_next_block(project, destination, heading):
    text = f'{heading}[Guide]({destination}\n)'
    repo = repository(project, {'docs/new.md': text + '\n'})
    assert list(gov.markdown_targets(text)) == []
    assert gov.documentation_errors(repo, repo.changes()) == []


@pytest.mark.parametrize('destination', ['missing.md', '<missing.md>'])
def test_complete_atx_heading_links_are_still_checked(project, destination):
    text = f'# [Guide]({destination})'
    repo = repository(project, {'docs/new.md': text + '\n'})
    assert gov.documentation_errors(repo, repo.changes()) == [
        'docs/new.md: missing local link target: missing.md',
    ]


@pytest.mark.parametrize('destination', ['missing.md', '<missing.md>'])
@pytest.mark.parametrize('marker', ['2.', '2)', '0.'])
def test_noninterrupting_ordered_marker_keeps_link_in_paragraph(project, destination, marker):
    text = f'An existing paragraph\n{marker} # [Guide]({destination}\n)'
    repo = repository(project, {'docs/new.md': text + '\n'})
    assert gov.documentation_errors(repo, repo.changes()) == [
        'docs/new.md: missing local link target: missing.md',
    ]


@pytest.mark.parametrize('destination', ['missing.md', '<missing.md>'])
@pytest.mark.parametrize('prefix,marker', [
    ('', '2.'), ('An existing paragraph\n\n', '2.'), ('An existing paragraph\n', '1.'),
    ('An existing paragraph\n', '01.'), ('1. First list item\n', '2.'),
])
def test_ordered_list_headings_cannot_complete_links_on_the_next_line(project, destination, prefix, marker):
    text = f'{prefix}{marker} # [Guide]({destination}\n)'
    repo = repository(project, {'docs/new.md': text + '\n'})
    assert gov.documentation_errors(repo, repo.changes()) == []


@pytest.mark.parametrize('length,passes', [(120, True), (121, False)])
def test_pr_title_length_limit_is_inclusive(length, passes):
    prefix = 'feat(ui)!: '
    title = prefix + 'x' * (length - len(prefix))
    assert (gov.lint_title(event(title)) == []) is passes


def test_first_adoption_enforces_candidate_policy(project):
    root, _, commit = project
    base = commit({gov.POLICY: None})
    policy = dict(POLICY, max_source_additions=1)
    head = commit({gov.POLICY: json.dumps(policy), 'new.py': 'a = 1\nb = 2\n'})
    repo = gov.Repository(root, base, head)

    assert gov.load_policy(repo) == policy
    result = gov.evaluate('codebase-growth-guardrails', repo, {})
    assert not result['passed']
    assert result['details']['max_source_additions'] == 2
    assert len(result['errors']) == 1
    assert result['errors'][0].startswith('max_source_additions:')


def test_growth_counts_docs_and_deleted_lines_without_charging_source_additions():
    changes = [gov.Change('docs/guide.md', 4, 0), gov.Change('old.py', 0, 2),
               gov.Change('model.bin', 0, 0, binary=True)]
    limits = dict(POLICY, max_changed_files=3, max_changed_lines=6,
                  max_source_additions=1, max_file_bytes=8)
    tree = {'model.bin': ('100644', 'blob', 'unused', 8)}

    errors, counts = gov.growth_errors(changes, tree, limits)
    assert errors == []
    assert counts == {'max_changed_files': 3, 'max_changed_lines': 6,
                      'max_source_additions': 0}

    tree['model.bin'] = ('100644', 'blob', 'unused', 9)
    errors, _ = gov.growth_errors(changes, tree, limits)
    assert len(errors) == 1
    assert errors[0].startswith('model.bin:')


def test_repository_reads_committed_files_even_with_a_dirty_checkout(project):
    repo = repository(project, {'app.py': 'value = 2\n'})
    (repo.root / 'app.py').write_text('uncommitted content\n')
    (repo.root / 'untracked.md').write_text('# Untracked\n')

    assert repo.read('app.py') == 'value = 2\n'
    assert repo.read('app.py', repo.base) == 'value = 1\n'
    assert repo.changes() == [gov.Change('app.py', 1, 1)]


@pytest.mark.parametrize('reference,passes', [(PIN, True), (PIN[:-1], False)])
def test_external_reusable_workflow_requires_a_full_sha(project, reference, passes):
    repo = repository(project, {
        '.github/workflows/reuse.yaml': (
            'on: [pull_request]\njobs:\n  test:\n'
            f'    uses: org/repo/.github/workflows/shared.yml@{reference}\n'
        ),
    })

    result = gov.evaluate('check-hash', repo, {})
    assert result['passed'] is passes
    if not passes:
        assert len(result['errors']) == 1
        assert result['errors'][0].startswith('.github/workflows/reuse.yaml:')


def test_workflows_converted_from_tags_pass_the_pin_check(project):
    names = ('ai-budget.yml', 'ai-engineering.yml', 'ai-pr-validation.yml', 'tests.yml')
    repo = repository(project, {
        f'.github/workflows/{name}': (ROOT / '.github/workflows' / name).read_text()
        for name in names
    })
    assert gov.workflow_errors(repo) == []


def test_docs_resolve_root_paths_and_ignore_unrelated_preexisting_broken_links(project):
    root, _, commit = project
    base = commit({'README.md': '[Old link](unrelated-missing.md)\n'})
    head = commit({
        'app.py': None,
        'docs/new.md': '[Root link](/docs/Space%20Guide.md?view=1#intro)\n',
        'docs/Space Guide.md': '# Guide\n',
    })
    repo = gov.Repository(root, base, head)

    assert gov.documentation_errors(repo, repo.changes()) == []


@pytest.mark.parametrize('scenario,expected_controller', [
    ('established', 'base'),
    ('first-adoption', 'candidate'),
    ('manual', 'base'),
])
def test_workflow_runs_the_controller_from_the_expected_revision(
    project, tmp_path, scenario, expected_controller,
):
    root, base, commit = project
    controller = 'automation/governance.py'

    def script(label):
        return f'import json, sys\nprint(json.dumps([{label!r}, *sys.argv[1:]]))\n'

    if scenario != 'first-adoption':
        base = commit({controller: script('base')})
    head = commit({controller: script('candidate')})
    (root / controller).write_text(script('working tree'))
    workflow = yaml.safe_load((ROOT / '.github/workflows/governance.yml').read_text())
    policy_step = next(step for step in workflow['jobs']['policy']['steps']
                       if 'POLICY_CHECK' in step.get('env', {}))
    event_file = tmp_path / 'event.json'
    event_file.write_text('{}')
    env = dict(os.environ, HEAD_SHA=head, BASE_SHA='' if scenario == 'manual' else base,
               POLICY_CHECK='changes', GITHUB_WORKSPACE=str(root),
               GITHUB_EVENT_PATH=str(event_file), RUNNER_TEMP=str(tmp_path))

    result = subprocess.run(
        ['bash', '-c', policy_step['run']], cwd=root, env=env,
        capture_output=True, text=True, timeout=10,
    )

    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == [
        expected_controller, 'changes', '--repo', str(root), '--base', base,
        '--head', head, '--event', str(event_file),
    ]


@pytest.mark.parametrize('marker,indent,sibling', [('1.', '   ', '2.'), ('100)', '     ', '101)')])
def test_ordered_list_survives_blank_lines_before_indented_item_content(marker, indent, sibling):
    text = f'{marker} First item\n\n\n{indent}Continuation\n{sibling} # [Guide](missing.md\n)'
    assert list(gov.markdown_targets(text)) == []


def test_blank_line_ends_ordered_list_before_unindented_paragraph():
    text = '1. First item\n\nNew paragraph\n2. # [Guide](m\n)'
    assert list(gov.markdown_targets(text)) == ['m']


def test_ordered_list_accepts_a_sibling_marker_after_blank_line():
    text = '1. First item\n\n2. # [Guide](missing.md\n)'
    assert list(gov.markdown_targets(text)) == []


def test_indented_code_ends_before_an_unindented_paragraph(project):
    text = '1. First item\n\n       sample code\nOutside paragraph\n2. # [Guide](missing.md\n)'
    repo = repository(project, {'docs/new.md': text + '\n'})
    assert gov.documentation_errors(repo, repo.changes()) == [
        'docs/new.md: missing local link target: missing.md',
    ]


def test_indented_code_preserves_the_list_for_following_item_content():
    text = '1. First item\n\n       sample code\n   Item paragraph\n2. # [Guide](missing.md\n)'
    assert list(gov.markdown_targets(text)) == []
