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


def test_page_parser_ignores_comments_and_reads_real_attributes():
    from public_page import parse_page

    fixture = parse_page("""
        <!-- <script>ignored()</script> -->
        <button data-id="other" title="hidden > disabled" id='deal'></button>
        <button hidden id='undo' disabled></button>
        <SCRIPT type="text/javascript">if (a < b) play();</SCRIPT>
    """)
    assert fixture['script'] == 'if (a < b) play();'
    assert fixture['controls'] == {
        'deal': {'hidden': False, 'disabled': False},
        'undo': {'hidden': True, 'disabled': True},
    }


@pytest.mark.parametrize('markup', [
    '', '<script>unfinished()', '<script src="other.js"></script>',
    '<script>first()</script><script>second()</script>',
])
def test_page_parser_requires_one_complete_inline_script(markup):
    from public_page import parse_page

    with pytest.raises(ValueError):
        parse_page(markup)
