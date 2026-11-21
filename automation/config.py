"""Conservative configuration for unattended automation."""
from dataclasses import dataclass
import os
import re


def boolean(value, default=False):
    if value is None:
        return default
    if str(value).lower() not in ('true', 'false'):
        raise ValueError('Boolean configuration must be true or false')
    return str(value).lower() == 'true'


@dataclass(frozen=True)
class Config:
    repository: str = 'simparya/ChinesePoker'
    default_branch: str = 'main'
    dry_run: bool = True
    enabled: bool = False
    stage: str = 'readonly'
    max_issues: int = 3
    max_repairs: int = 2
    max_prs: int = 2
    max_retries: int = 2
    max_agent_seconds: int = 600
    max_run_seconds: int = 3600
    max_agent_calls: int = 12
    max_output_tokens: int = 16000
    model: str = ''

    def __post_init__(self):
        if not re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+', self.repository):
            raise ValueError('Invalid owner/repository')
        if self.stage not in ('readonly', 'issues', 'repairs', 'features'):
            raise ValueError('Invalid rollout stage')
        for name in ('max_issues', 'max_repairs', 'max_prs', 'max_retries', 'max_agent_seconds', 'max_run_seconds', 'max_agent_calls', 'max_output_tokens'):
            if type(getattr(self, name)) is not int or getattr(self, name) < 0:
                raise ValueError(f'{name} must be nonnegative')

    @classmethod
    def from_env(cls, env=None):
        env = os.environ if env is None else env
        values = {'repository': env.get('GITHUB_REPOSITORY', 'simparya/ChinesePoker'),
                  'default_branch': env.get('AI_DEFAULT_BRANCH', 'main'),
                  'dry_run': boolean(env.get('AI_AUTOMATION_DRY_RUN'), True),
                  'enabled': boolean(env.get('AI_AUTOMATION_ENABLED'), False),
                  'stage': env.get('AI_AUTOMATION_STAGE', 'readonly'),
                  'model': env.get('AI_AUTOMATION_MODEL', '')}
        for field in ('max_issues', 'max_repairs', 'max_prs', 'max_retries', 'max_agent_seconds', 'max_run_seconds', 'max_agent_calls', 'max_output_tokens'):
            key = 'AI_' + field.upper()
            if key in env:
                values[field] = int(env[key])
        return cls(**values)
