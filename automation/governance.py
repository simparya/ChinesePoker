"""Offline PR governance: inspect inert Git objects, never execute candidate content."""
import argparse
from dataclasses import dataclass
import html
import json
import os
from pathlib import Path, PurePosixPath
import posixpath
import re
import shutil
import string
# Fixed, resolved Git argv; no shell, hooks, network or publisher credentials.
import subprocess  # nosec B404
from urllib.parse import unquote, urlsplit
import yaml

CHECKS = ('changes', 'check-hash', 'commit-lint', 'doc-check',
          'codebase-growth-guardrails', 'require-maintainer-edits')
POLICY = '.github/governance.json'
CONTROL = {'automation/governance.py', POLICY, '.github/workflows/governance.yml'}
SHA = re.compile(r'[0-9a-f]{40}')
TITLE = re.compile(r'(?:feat|fix|docs|test|ci|chore|refactor|perf|build|revert)(?:\([a-z0-9][a-z0-9_. /-]*\))?!?: [^\s].*')
# ATX headings end at the line break, including inside quote or list markers.
ATX_HEADING = re.compile(
    r'^(?: {0,3}(?:>[\t ]?|(?:[-+*]|[0-9]{1,9}[.)])[\t ]+))* {0,3}#{1,6}(?=[\t ]|$)'
)
ORDERED_ITEM = re.compile(r'^( {0,3})([0-9]{1,9})([.)])[\t ]+')
PARAGRAPH_END = re.compile(r'^ {0,3}(?:=+|(?:-[\t ]*)+|(?:\*[\t ]*){3,}|(?:_[\t ]*){3,})[\t ]*$')
# An inline destination must be followed by a complete close, optionally after a title.
LINK_TAIL = re.compile(r"""(?:\s*\)|\s+(?:"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|\((?:\\.|[^()\\])*\))\s*\))""")
LIMITS = {'max_changed_files', 'max_changed_lines', 'max_source_additions', 'max_file_bytes'}
SOURCE = {'.py', '.js', '.cjs', '.mjs', '.html', '.css', '.yaml', '.yml'}


class UniqueLoader(yaml.SafeLoader):
    pass


def unique_mapping(loader, node, deep=False):
    result = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if key in result:
            raise ValueError('Duplicate YAML keys are not allowed')
        result[key] = loader.construct_object(value_node, deep=deep)
    return result


UniqueLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, unique_mapping)


@dataclass(frozen=True)
class Change:
    path: str
    added: int
    deleted: int
    binary: bool = False


class Repository:
    def __init__(self, root, base, head):
        if not SHA.fullmatch(base) or not SHA.fullmatch(head):
            raise ValueError('Full immutable base and head SHAs are required')
        self.root = Path(root).resolve()
        self.executable = shutil.which('git')
        if not self.executable:
            raise ValueError('Git is required')
        self.base, self.head = base, head
        for sha in (base, head):
            self.git('cat-file', '-e', sha + '^{commit}')
        self.diff_base = self.git('merge-base', base, head).decode().strip()
        self.trees = {}

    def git(self, *args):
        env = {key: value for key, value in os.environ.items()
               if key not in ('OPENAI_API_KEY', 'GH_TOKEN', 'GH_TOKEN_READ', 'GH_TOKEN_WRITE', 'GITHUB_TOKEN')
               and not key.startswith(('GIT_', 'SSH_'))}
        env.update(GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull, GIT_TERMINAL_PROMPT='0')
        return subprocess.check_output(  # nosec B603
            [self.executable, '-c', 'core.hooksPath=/dev/null', *args], cwd=self.root,
            env=env, stderr=subprocess.PIPE, timeout=30,
        )

    def tree(self, sha):
        if sha not in self.trees:
            result = {}
            for record in self.git('ls-tree', '-r', '-l', '-z', sha).split(b'\0'):
                if not record:
                    continue
                metadata, path = record.split(b'\t', 1)
                mode, kind, oid, size = metadata.decode().split()
                result[path.decode()] = (mode, kind, oid, int(size) if size != '-' else 0)
            self.trees[sha] = result
        return self.trees[sha]

    def read(self, path, sha=None):
        sha = sha or self.head
        entry = self.tree(sha).get(path)
        if not entry or entry[0] != '100644' and entry[0] != '100755' or entry[1] != 'blob':
            raise ValueError('Expected a regular repository file: ' + path)
        if entry[3] > 1_000_000:
            raise ValueError('Governance input exceeds the one-megabyte parser bound: ' + path)
        return self.git('cat-file', 'blob', entry[2]).decode('utf-8')

    def changes(self):
        changes = []
        for record in self.git('diff', '--no-ext-diff', '--no-textconv', '--numstat', '-z', '--no-renames', self.diff_base, self.head, '--').split(b'\0'):
            if record:
                added, deleted, path = record.split(b'\t', 2)
                changes.append(Change(path.decode(), int(added) if added != b'-' else 0,
                                      int(deleted) if deleted != b'-' else 0, added == b'-'))
        return changes


def _policy_at(repo, revision):
    value = json.loads(repo.read(POLICY, revision))
    if (not isinstance(value, dict) or set(value) != LIMITS | {'version'}
            or type(value['version']) is not int or value['version'] != 1):
        raise ValueError('Unsupported governance policy schema')
    if any(type(value[key]) is not int or not 1 <= value[key] <= 10_000_000 for key in LIMITS):
        raise ValueError('Governance limits must be bounded positive integers')
    return value


def load_policy(repo):
    # Validate the candidate independently: adopted policy cannot be deleted or broken.
    candidate = _policy_at(repo, repo.head)
    # The existing base still governs this PR; candidate edits cannot change its budget.
    return _policy_at(repo, repo.base) if POLICY in repo.tree(repo.base) else candidate


def lint_title(event):
    if 'pull_request' not in event:
        return []
    title = event['pull_request'].get('title', '')
    if not isinstance(title, str) or not TITLE.fullmatch(title) or '\n' in title or '\r' in title or len(title) > 120:
        return ['Use a PR title such as "feat(ui): explain invalid arrangements" (maximum 120 characters).']
    return []


def maintainer_edits(event):
    if 'pull_request' not in event:
        return []
    pr = event['pull_request']
    head = (pr.get('head', {}).get('repo') or {}).get('full_name')
    base = (pr.get('base', {}).get('repo') or {}).get('full_name')
    if not head or not base:
        return ['PR repository identity is unavailable; restore the fork or refresh the PR metadata.']
    if head != base and pr.get('maintainer_can_modify') is not True:
        return ['Enable "Allow edits by maintainers" on this fork pull request, then push a new commit to refresh the governance event.']
    return []


def workflow_errors(repo):
    errors = []
    tree = repo.tree(repo.head)
    action_definitions = {path for path in tree if path.startswith('.github/actions/')
                          and PurePosixPath(path).name in ('action.yml', 'action.yaml')}
    pending = [path for path in tree if path in action_definitions
               or path.startswith('.github/workflows/') and path.endswith(('.yml', '.yaml'))]
    visited = set()
    while pending:
        path = pending.pop()
        if path in visited:
            continue
        visited.add(path)
        is_action = path in action_definitions
        # UniqueLoader inherits SafeLoader; object constructors are never enabled.
        loader = UniqueLoader(repo.read(path))
        try:
            workflow = loader.get_single_data()
        finally:
            loader.dispose()
        if is_action:
            if not isinstance(workflow, dict) or not isinstance(workflow.get('runs'), dict):
                raise ValueError('Action must contain a runs mapping: ' + path)
            workflow = {'on': 'workflow_call', 'jobs': {'composite': {'steps': workflow['runs'].get('steps', [])}}}
        if not isinstance(workflow, dict) or not isinstance(workflow.get('jobs'), dict):
            raise ValueError('Workflow must contain a jobs mapping: ' + path)
        events = workflow.get('on', workflow.get(True))
        if not isinstance(events, (str, list, dict)) or not events:
            errors.append(path + ': workflow events must be declared.')
        if isinstance(events, str):
            events = [events]
        if isinstance(events, (dict, list)) and 'pull_request_target' in events:
            errors.append(path + ': privileged pull_request_target events need a separately reviewed policy.')
        for job in workflow['jobs'].values():
            if not isinstance(job, dict):
                raise ValueError('Invalid workflow job')
            for item in [job, *job.get('steps', [])]:
                if not isinstance(item, dict):
                    raise ValueError('Invalid workflow step')
                if 'uses' in item:
                    action = item['uses']
                    if isinstance(action, str) and action.startswith('./'):
                        local = action[2:]
                        if '..' in PurePosixPath(local).parts or not local.startswith('.github/'):
                            errors.append(path + ': local actions must stay inside .github/.')
                        elif local.endswith(('.yml', '.yaml')):
                            repo.read(local)
                            if PurePosixPath(local).name in ('action.yml', 'action.yaml'):
                                action_definitions.add(local)
                                pending.append(local)
                        else:
                            definitions = [local + '/' + name for name in ('action.yml', 'action.yaml') if local + '/' + name in repo.tree(repo.head)]
                            if not definitions:
                                errors.append(path + ': local action definition is missing.')
                            for definition in definitions:
                                repo.read(definition)
                                action_definitions.add(definition)
                                pending.append(definition)
                    elif not isinstance(action, str) or not (re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_./-]+@[0-9a-f]{40}', action)
                                                             or re.fullmatch(r'docker://[^\s@]+@sha256:[0-9a-f]{64}', action)):
                        errors.append(path + ': pin every external action/reusable workflow to a full commit SHA or container digest.')
                if re.search(r'\$\{\{[^}]*github\.event\.(?:pull_request\.(?:title|body)|issue\.body|comment\.body)', str(item.get('run', ''))):
                    errors.append(path + ': pass untrusted PR/comment text through environment variables, never inline shell expressions.')
    return errors


def growth_errors(changes, tree, policy):
    errors = []
    counts = {'max_changed_files': len(changes),
              'max_changed_lines': sum(c.added + c.deleted for c in changes),
              'max_source_additions': sum(c.added for c in changes if PurePosixPath(c.path).suffix in SOURCE)}
    for key, count in counts.items():
        if count > policy[key]:
            errors.append(f'{key}: {count} exceeds {policy[key]}. Split the PR into smaller deliverables.')
    for change in changes:
        if change.path in tree and tree[change.path][3] > policy['max_file_bytes']:
            errors.append(change.path + ': file exceeds the reviewed byte limit, including binary content.')
    return errors, counts


def ordered_item(line, in_paragraph, active_list):
    """Return the indent, delimiter and content column of a valid ordered item."""
    marker = ORDERED_ITEM.match(line)
    if marker:
        indent, number, delimiter = marker.groups()
        key = (indent, delimiter)
        sibling = active_list is not None and key == active_list[:2]
        if not in_paragraph or int(number) == 1 or sibling:
            marker_end = marker.end(3)
            content_column = len(marker[0].expandtabs(4))
            if content_column - marker_end > 4:
                content_column = marker_end + 1
            return (*key, content_column)
    return None


def is_atx_heading(line, in_paragraph, active_list):
    return bool(ATX_HEADING.match(line)) and (
        not ORDERED_ITEM.match(line) or ordered_item(line, in_paragraph, active_list) is not None
    )


def markdown_targets(text):
    """Local inline links and reference definitions; external URLs are never fetched."""
    fenced = False
    in_paragraph, active_list = False, None
    lines = text.splitlines()
    for line_index, line in enumerate(lines):
        if line.lstrip().startswith(('```', '~~~')):
            fenced = not fenced
            in_paragraph, active_list = False, None
            continue
        if fenced:
            continue
        if not line.strip():
            in_paragraph = False
            if active_list is not None and line_index and lines[line_index - 1].strip():
                # Inspect each blank run once. A loose list may resume after it.
                following = next((lines[i] for i in range(line_index + 1, len(lines))
                                  if lines[i].strip()), '')
                expanded = following.expandtabs(4)
                indent = len(expanded) - len(expanded.lstrip(' '))
                item = ordered_item(following, False, None)
                if indent < active_list[2] and (item is None or item[:2] != active_list[:2]):
                    active_list = None
            continue
        heading = is_atx_heading(line, in_paragraph, active_list)
        item = ordered_item(line, in_paragraph, active_list)
        in_paragraph = not heading and not PARAGRAPH_END.fullmatch(line)
        if item is not None or not in_paragraph:
            active_list = item
        next_line = lines[line_index + 1] if line_index + 1 < len(lines) else ''
        continuation = ''
        if in_paragraph and next_line and not is_atx_heading(next_line, in_paragraph, active_list):
            continuation = '\n' + next_line
        line = re.sub(r'`[^`]*`', '', line)
        for match in re.finditer(r'!?\[[^\]]*\]\(\s*', line):
            destination = line[match.end():]
            if destination.startswith('<'):
                end = destination.find('>')
                if end >= 0 and LINK_TAIL.match(destination[end + 1:] + continuation):
                    yield destination[1:end]
                continue
            target, depth, escaped = [], 0, False
            end = len(destination)
            for index, char in enumerate(destination):
                if escaped:
                    if char not in string.punctuation:
                        target.append('\\')
                    target.append(char)
                    escaped = False
                    continue
                if char == '\\':
                    escaped = True
                    continue
                if char == ')':
                    if depth == 0:
                        end = index
                        break
                    depth -= 1
                elif char == '(':
                    depth += 1
                elif char.isspace():
                    end = index
                    break
                target.append(char)
            if target and depth == 0 and not escaped and LINK_TAIL.match(destination[end:] + continuation):
                yield ''.join(target)
        reference = re.match(r'^\s{0,3}\[[^\]]+\]:\s*(<[^>]+>|\S+)', line)
        if reference:
            yield reference[1].strip('<>')


def documentation_errors(repo, changes):
    tree = repo.tree(repo.head)
    changed = {c.path for c in changes}
    docs = {path for path in changed if path.endswith('.md') and path in tree}
    deleted = {path for path in changed if path not in tree}
    deleted_directories = {str(parent) for path in deleted for parent in PurePosixPath(path).parents
                           if str(parent) != '.'}
    deleted_directories = {directory for directory in deleted_directories
                           if not any(path.startswith(directory + '/') for path in tree)}
    if CONTROL & changed and not docs:
        return ['Governance policy/controller changes must include a Markdown explanation and activation instructions.']
    errors = []
    for path in tree:
        if not path.endswith('.md') or path not in docs and not deleted:
            continue
        for target in markdown_targets(repo.read(path)):
            url = urlsplit(target)
            if url.scheme in ('http', 'https', 'mailto') or not url.path:
                continue
            if url.scheme or url.netloc or '\\' in url.path:
                if path in docs:
                    errors.append(path + ': unsupported or unsafe local link ' + target)
                continue
            decoded = unquote(url.path)
            resolved = posixpath.normpath(decoded.lstrip('/') if decoded.startswith('/') else posixpath.join(posixpath.dirname(path), decoded))
            if path not in docs and resolved not in deleted and resolved not in deleted_directories:
                continue
            if resolved == '..' or resolved.startswith('../'):
                errors.append(path + ': link escapes the repository: ' + target)
            elif resolved not in tree and not any(p.startswith(resolved.rstrip('/') + '/') for p in tree):
                errors.append(path + ': missing local link target: ' + target)
            elif resolved in tree and tree[resolved][0] not in ('100644', '100755'):
                errors.append(path + ': links must target regular repository files: ' + target)
    return errors


def evaluate(check, repo, event):
    if check not in CHECKS:
        raise ValueError('Unknown governance check')
    details = {}
    if check == 'commit-lint':
        errors = lint_title(event)
    elif check == 'require-maintainer-edits':
        errors = maintainer_edits(event)
    elif check == 'check-hash':
        errors = workflow_errors(repo)
    else:
        changes = repo.changes()
        if check == 'changes':
            details = {'files': len(changes), 'source_files': sum(PurePosixPath(c.path).suffix in SOURCE for c in changes),
                       'documentation_files': sum(c.path.endswith('.md') for c in changes),
                       'binary_files': sum(c.binary for c in changes)}
            errors = [] if changes else ['No file changes were found between the merge base and candidate.']
        elif check == 'codebase-growth-guardrails':
            errors, details = growth_errors(changes, repo.tree(repo.head), load_policy(repo))
        else:
            errors = documentation_errors(repo, changes)
    return {'check': check, 'passed': not errors, 'details': details, 'errors': errors}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('check', choices=CHECKS)
    parser.add_argument('--repo', type=Path, default=Path('.'))
    parser.add_argument('--base', required=True)
    parser.add_argument('--head', required=True)
    parser.add_argument('--event', type=Path)
    args = parser.parse_args()
    try:
        event = json.loads(args.event.read_text()) if args.event else {}
        if not isinstance(event, dict):
            raise ValueError('Event metadata must be an object')
        if os.environ.get('GITHUB_EVENT_NAME') == 'pull_request' and not isinstance(event.get('pull_request'), dict):
            raise ValueError('Pull request event metadata is missing')
        result = evaluate(args.check, Repository(args.repo, args.base, args.head), event)
    except (ValueError, TypeError, KeyError, OSError, yaml.YAMLError, subprocess.SubprocessError) as exc:
        # Avoid echoing raw external exception messages or workflow-command strings.
        result = {'check': args.check, 'passed': False, 'details': {}, 'errors': ['Cannot establish governance result: ' + type(exc).__name__]}
    print(json.dumps(result, sort_keys=True))
    if os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'], 'a') as stream:
            stream.write('<h3>' + args.check + '</h3><pre>' + html.escape(json.dumps(result, indent=2)) + '</pre>\n')
    raise SystemExit(0 if result['passed'] else 1)


if __name__ == '__main__':
    main()
