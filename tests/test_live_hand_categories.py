"""Check the browser's visible-card classifier against the authoritative engine."""
import itertools
import json
from pathlib import Path
import random
import shutil
# Resolved Node with fixed controller-owned script and JSON stdin; no shell.
import subprocess  # nosec B404

import pytest
from game.cards import parse
from game.hand_ranking import Rules, category, rank


CLASSIFY = r'''
const fs = require('node:fs'), vm = require('node:vm');
const page = fs.readFileSync('public_web/index.html', 'utf8');
const context = vm.createContext({document: {getElementById: () => ({})}});
vm.runInContext(page.match(/<script>([\s\S]*?)<\/script>/)[1], context);
const classify = vm.runInContext('rowCategory', context);
const cases = JSON.parse(fs.readFileSync(0, 'utf8'));
process.stdout.write(JSON.stringify(cases.map(c => classify(c.cards.map(id => ({id})), c.rules))));
'''


def test_live_categories_match_engine_across_two_decks_and_rule_variants():
    node = shutil.which('node')
    if node is None:
        pytest.skip('Node.js is required for public UI regression tests')
    examples = [
        'Ac-A Kd-A 9h-A', 'Ac-A Ad-A 9h-A', 'Ac-A Ad-A Ah-A',
        '2c-A 4d-A 7h-A 9s-A Ac-A', 'Ac-A Ad-A 7h-A 9s-A Tc-A',
        'Ac-A Ad-A 7h-A 7s-A Tc-A', 'Ac-A Ad-A Ah-A 7s-A Tc-A',
        '2c-A 3d-A 4h-A 5s-A 6c-A', 'Ac-A 2d-A 3h-A 4s-A 5c-A',
        '2c-A 4c-A 7c-A 9c-A Ac-A', 'Ac-A Ad-A Ah-A 7s-A 7c-A',
        'Ac-A Ad-A Ah-A As-A 7c-A', 'Tc-A Jc-A Qc-A Kc-A Ac-A',
        'Ac-A 2c-A 3c-A 4c-A 5c-A', 'Ac-A Ad-A Ah-A As-A Ac-B',
        'Ac-A Ac-B 7h-A 9s-A Tc-A', '2c-A 2c-B 4c-A 6c-A 8c-A',
        # A three-card straight/flush is still high card in the front.
        '2c-A 3c-A 4c-A',
    ]
    rows = [[parse(face) for face in example.split()] for example in examples]
    # Reproducible non-security poker samples.
    rng = random.Random(20418)  # nosec B311
    rows += [rng.sample(range(104), size) for size in (3, 5) for _ in range(250)]
    cases, expected = [], []
    for five, duplicates in itertools.product(('highest', 'forbidden'), ('allow', 'forbid_within_row')):
        rules = Rules(five_of_a_kind=five, duplicate_faces=duplicates)
        for row in rows:
            cases.append({'cards': row, 'rules': rules.metadata()})
            expected.append(category(rank(row, rules)))
    assert set(expected) == {'high card', 'pair', 'two pair', 'trips', 'straight', 'flush',
                             'full house', 'quads', 'straight flush', 'five of a kind', 'forbidden'}
    result = subprocess.run(  # nosec B603
        [node, '-e', CLASSIFY], input=json.dumps(cases), capture_output=True, text=True,
        cwd=Path(__file__).resolve().parents[1], timeout=30, check=False,
    )
    assert result.returncode == 0, result.stderr
    actual = json.loads(result.stdout)
    assert len(actual) == len(expected)
    for case, shown, correct in zip(cases, actual, expected):
        assert shown == correct, case
