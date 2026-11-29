"""Publish exact QA-approved text changes through Git data APIs, never a shell."""
import base64
import hashlib
from .github_client import GitHubError
from .validation import validate_manifest


class PRManager:
    def __init__(self, client, state=None, max_prs=2, default_branch='main'):
        self.client, self.state = client, state
        self.max_prs, self.default_branch = max_prs, default_branch
        self.created = 0

    def publish(self, manifest):
        validate_manifest(manifest, self.default_branch)
        branch = manifest['branch']
        key = branch + ':' + manifest['patch_sha256']
        prefix = f'/repos/{self.client.repository}'
        research = branch.startswith('research/')
        if research:
            from .research import integration_pr
            previous = integration_pr(self.client, branch, self.default_branch)
        else:
            previous = next((pr for pr in self.client.list_pulls(state='all')
                             if pr.get('head', {}).get('ref') == branch), None)
        if previous:
            return {'status': 'duplicate', 'number': previous['number'], 'url': previous.get('html_url')}
        if self.created >= self.max_prs:
            return {'status': 'deferred-budget', 'branch': branch}
        if self.client.dry_run:
            return {'status': 'planned', 'branch': branch, 'draft': True, 'title': manifest['title'], 'patch_sha256': manifest['patch_sha256']}
        default = self.client.request('GET', prefix + '/git/ref/heads/' + self.default_branch)
        if default['object']['sha'] != manifest['base_sha']:
            raise ValueError('Default branch advanced; regenerate and revalidate the patch')
        base = self.client.request('GET', prefix + '/git/commits/' + manifest['base_sha'])
        tree_sha = base['tree']['sha']
        tree = self.client.request('GET', prefix + '/git/trees/' + tree_sha + '?recursive=1')
        if tree.get('truncated'):
            raise ValueError('Cannot verify complete base tree')
        dangerous = [entry['path'] for entry in tree['tree'] if entry.get('mode') in ('120000', '160000')]
        for change in manifest['changes']:
            if any(change['path'] == path or change['path'].startswith(path + '/') for path in dangerous):
                raise ValueError('Symlink/submodule target forbidden')
        publications = self.state.state['publications'] if self.state else {}
        checkpoint = publications.get(key, {})
        try:
            existing_ref = self.client.request('GET', prefix + '/git/ref/heads/' + branch)
        except GitHubError as error:
            if error.status != 404:
                raise
            existing_ref = None
        if existing_ref:
            commit_sha = existing_ref['object']['sha']
            if research:
                self.verify_research_commit(prefix, commit_sha, tree, manifest)
            elif checkpoint.get('commit') != commit_sha:
                raise ValueError('Existing repair branch was not created by this validated task')
        else:
            entries = []
            for change in manifest['changes']:
                blob = self.client.request('POST', prefix + '/git/blobs', {'content': base64.b64encode(change['content'].encode()).decode(), 'encoding': 'base64'})
                entries.append({'path': change['path'], 'mode': '100644', 'type': 'blob', 'sha': blob['sha']})
            new_tree = self.client.request('POST', prefix + '/git/trees', {'base_tree': tree_sha, 'tree': entries})
            commit = self.client.request('POST', prefix + '/git/commits', {'message': manifest['title'] + '\n\nAI patch: ' + manifest['patch_sha256'], 'tree': new_tree['sha'], 'parents': [manifest['base_sha']]})
            commit_sha = commit['sha']
            publications[key] = {'commit': commit_sha, 'status': 'commit-created'}
            if self.state:
                self.state.save()
            self.client.request('POST', prefix + '/git/refs', {'ref': 'refs/heads/' + branch, 'sha': commit_sha})
            publications[key]['status'] = 'branch-created'
            if self.state:
                self.state.save()
        pr = self.client.request('POST', prefix + '/pulls', {'title': manifest['title'], 'body': manifest['body'], 'head': branch, 'base': self.default_branch, 'draft': True})
        self.created += 1
        publications[key] = {'commit': commit_sha, 'status': 'published', 'number': pr['number'], 'url': pr.get('html_url')}
        if self.state:
            self.state.save()
        return publications[key]

    def verify_research_commit(self, prefix, sha, base_tree, manifest):
        # The previous runner may have created the ref before it persisted its checkpoint.
        commit = self.client.request('GET', prefix + '/git/commits/' + sha)
        if [parent['sha'] for parent in commit['parents']] != [manifest['base_sha']]:
            raise ValueError('Existing research ref has an unexpected parent')
        tree = self.client.request('GET', prefix + '/git/trees/' + commit['tree']['sha'] + '?recursive=1')
        expected = {entry['path']: (entry['mode'], entry['sha']) for entry in base_tree['tree']
                    if entry['type'] != 'tree'}
        for change in manifest['changes']:
            blob = change['content'].encode()
            identity = f'blob {len(blob)}\0'.encode() + blob
            expected[change['path']] = ('100644', hashlib.sha1(identity, usedforsecurity=False).hexdigest())
        actual = {entry['path']: (entry['mode'], entry['sha']) for entry in tree['tree']
                  if entry['type'] != 'tree'}
        if tree.get('truncated') or actual != expected:
            raise ValueError('Existing research ref does not match the exact approved patch')
