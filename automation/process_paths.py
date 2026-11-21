"""Resolve controller-owned tools before invoking argument-vector subprocesses."""
from pathlib import Path
import shutil


def git_executable():
    executable = shutil.which('git')
    if executable is None:
        raise RuntimeError('Git is required for repository inspection')
    return str(Path(executable).resolve())
