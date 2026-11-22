"""Exercise the shipped public game's JavaScript through Node's standard library."""
from pathlib import Path
import shutil
# Fixed Node test invocation, without a shell or untrusted command arguments.
import subprocess  # nosec B404

import pytest


def test_public_arrangement_history():
    node = shutil.which('node')
    if node is None:
        pytest.skip('Node.js is required for public UI regression tests')
    root = Path(__file__).resolve().parents[1]
    result = subprocess.run(  # nosec B603
        # node:test runs registered tests on load; avoid a second child process.
        [node, str(root / 'tests/web/arrangement_history.test.cjs')],
        cwd=root, capture_output=True, text=True, timeout=30, check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
