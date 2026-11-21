"""Bounded GitHub REST transport. This module never executes generated commands."""
import json
import re
import time
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request
from .safe_http import open_api


class GitHubError(RuntimeError):
    def __init__(self, status, message='GitHub request failed'):
        self.status = status
        super().__init__(f'{message} (HTTP {status})')


def _transport(method, url, headers, body, timeout):
    request = Request(url, data=body, headers=headers, method=method)
    try:
        with open_api(request, timeout=timeout) as response:
            return response.status, dict(response.headers), response.read()
    except HTTPError as error:
        return error.code, dict(error.headers), error.read()


class GitHubClient:
    def __init__(self, repository, token=None, dry_run=True, transport=None, retries=2, sleep=time.sleep):
        if not re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+', repository):
            raise ValueError('Invalid repository')
        self.repository = repository
        self.token = token
        self.dry_run = dry_run
        self.transport = transport or _transport
        self.retries = max(0, min(int(retries), 5))
        self.sleep = sleep
        self.write_log = []

    def request(self, method, path, payload=None):
        method = method.upper()
        if method not in ('GET', 'POST', 'PATCH', 'PUT', 'DELETE'):
            raise ValueError('Unsupported HTTP method')
        if not path.startswith('/') or path.startswith('//') or '..' in path or '\\' in path:
            raise ValueError('Relative GitHub API path required')
        prefix = '/repos/' + self.repository
        if not (path == prefix or path.startswith(prefix + '/')):
            raise ValueError('Request outside configured repository')
        if method != 'GET':
            self.write_log.append({'method': method, 'path': path, 'payload': payload})
            if self.dry_run:
                return {'dry_run': True, 'method': method, 'path': path, 'payload': payload}
            if not self.token:
                raise RuntimeError('Publishing requires an explicit GitHub credential')
        headers = {'Accept': 'application/vnd.github+json', 'X-GitHub-Api-Version': '2022-11-28', 'User-Agent': 'ChinesePoker-agent-system'}
        if self.token:
            headers['Authorization'] = 'Bearer ' + self.token
        body = json.dumps(payload).encode() if payload is not None else None
        if body is not None:
            headers['Content-Type'] = 'application/json'
        for attempt in range(self.retries + 1):
            status, response_headers, data = self.transport(method, 'https://api.github.com' + path, headers, body, 30)
            if 200 <= status < 300:
                if isinstance(data, (dict, list)):
                    return data
                return json.loads(data) if data else None
            normalized = {key.lower(): str(value) for key, value in response_headers.items()}
            limited = status == 429 or (status == 403 and normalized.get('x-ratelimit-remaining') == '0')
            transient = status in (502, 503, 504)
            # Never replay a possibly committed mutating operation after a 5xx.
            if attempt == self.retries or not (limited or (transient and method == 'GET')):
                raise GitHubError(status)
            retry = normalized.get('retry-after', str(2 ** attempt))
            try:
                delay = max(0, float(retry))
            except ValueError:
                delay = 2 ** attempt
            if delay > 60:
                raise GitHubError(status, 'Rate limit exceeds this run budget; retry next run')
            self.sleep(delay)
        raise RuntimeError('Unreachable retry state')

    def list_all(self, resource, **query):
        if resource not in ('issues', 'pulls', 'actions/runs'):
            raise ValueError('Unsupported paginated resource')
        result = []
        for page in range(1, 101):
            params = urlencode({**query, 'per_page': 100, 'page': page})
            batch = self.request('GET', f'/repos/{self.repository}/{resource}?{params}')
            if isinstance(batch, dict) and resource == 'actions/runs':
                batch = batch['workflow_runs']
            if not isinstance(batch, list):
                raise ValueError('Unexpected GitHub pagination response')
            result.extend(batch)
            if len(batch) < 100:
                return result
        raise RuntimeError('Pagination limit reached; cannot establish complete deduplication')

    def list_issues(self, state='all'):
        return [item for item in self.list_all('issues', state=state) if 'pull_request' not in item]

    def list_pulls(self, state='all'):
        return self.list_all('pulls', state=state)
