"""Atomic task ledger. Workflows persist this file in versioned artifacts."""
from contextlib import contextmanager
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import tempfile


def now():
    return datetime.now(timezone.utc).isoformat()


class StateManager:
    def __init__(self, path):
        self.path = Path(path)
        self.state = self.load()

    def load(self):
        if not self.path.exists():
            return {'version': 1, 'tasks': {}, 'findings': {}, 'publications': {}, 'history': []}
        value = json.loads(self.path.read_text())
        if value.get('version') != 1 or any(not isinstance(value.get(k), dict) for k in ('tasks', 'findings', 'publications')):
            raise ValueError('Unsupported or corrupt task state; refusing to discard history')
        return value

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        descriptor, name = tempfile.mkstemp(prefix='.state-', dir=self.path.parent)
        try:
            with os.fdopen(descriptor, 'w') as stream:
                json.dump(self.state, stream, indent=2, sort_keys=True)
                stream.write('\n')
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(name, self.path)
        finally:
            if os.path.exists(name):
                os.unlink(name)

    def begin(self, task_id, max_retries=2):
        task = self.state['tasks'].get(task_id, {})
        if task.get('status') == 'completed':
            return False
        # An interrupted 'running' attempt counts toward the bounded retry budget.
        attempts = task.get('attempts', 0)
        if attempts >= max_retries + 1:
            return False
        self.state['tasks'][task_id] = {**task, 'status': 'running', 'attempts': attempts + 1, 'started_at': now()}
        self.save()
        return True

    def complete(self, task_id, result=None):
        self.state['tasks'].setdefault(task_id, {}).update(status='completed', result=result, completed_at=now())
        self.save()

    def fail(self, task_id, error):
        self.state['tasks'].setdefault(task_id, {}).update(status='failed', error=str(error)[:1000], finished_at=now())
        self.save()

    def unfinished(self):
        return {key: value for key, value in self.state['tasks'].items() if value.get('status') != 'completed'}
