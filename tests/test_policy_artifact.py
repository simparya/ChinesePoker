import json
from pathlib import Path

import pytest

from agents.policy_artifact import MAX_BYTES, load_policy
from game.hand_ranking import Rules

ROOT = Path(__file__).resolve().parents[1]


def artifact(name):
    return json.loads((ROOT / 'outputs' / 'models' / f'{name}.json').read_text(encoding='utf-8'))


@pytest.mark.parametrize('name', ['simple', 'balanced', 'advanced', 'decision_list', 'threshold'])
def test_shipped_policy_loads_unchanged(name):
    assert load_policy(ROOT, name, Rules()) == artifact(name)['model']


@pytest.mark.parametrize('name, change', [
    ('balanced', lambda m: m['left'].__setitem__(0, 0)),
    ('balanced', lambda m: m['right'].__setitem__(0, 100)),
    ('balanced', lambda m: m['right'].__setitem__(0, m['left'][0])),
    ('balanced', lambda m: m['feature'].__setitem__(0, -1)),
    ('balanced', lambda m: m['threshold'].__setitem__(0, float('nan'))),
    ('balanced', lambda m: m['prediction'].pop()),
    ('balanced', lambda m: m['prediction'].__setitem__(0, 'unknown')),
    ('balanced', lambda m: m.update(kind='threshold')),
    ('decision_list', lambda m: m['rules'][0].update(feature=True)),
    ('decision_list', lambda m: m['rules'][0].update(threshold=float('inf'))),
    ('decision_list', lambda m: m.update(default='unknown')),
    ('decision_list', lambda m: m.update(rules=m['rules'] * 8)),
    ('threshold', lambda m: m.update(kind='tree')),
])
def test_invalid_policy_is_rejected_before_inference(tmp_path, name, change):
    data = artifact(name)
    change(data['model'])
    directory = tmp_path / 'outputs' / 'models'
    directory.mkdir(parents=True)
    (directory / f'{name}.json').write_text(json.dumps(data), encoding='utf-8')
    with pytest.raises(ValueError, match='Saved dealer policy'):
        load_policy(tmp_path, name, Rules())


def test_policy_metadata_requires_exact_rules_and_feature_order(tmp_path):
    directory = tmp_path / 'outputs' / 'models'
    directory.mkdir(parents=True)
    path = directory / 'balanced.json'
    data = artifact('balanced')
    for field in (1, False):
        data['training']['rules']['equal_rows_legal'] = field
        path.write_text(json.dumps(data), encoding='utf-8')
        with pytest.raises(ValueError):
            load_policy(tmp_path, 'balanced', Rules())
    data['training']['rules']['equal_rows_legal'] = True
    data['features'].reverse()
    path.write_text(json.dumps(data), encoding='utf-8')
    with pytest.raises(ValueError):
        load_policy(tmp_path, 'balanced', Rules())


def test_policy_rejects_unknown_names_missing_oversize_and_malformed_files(tmp_path):
    directory = tmp_path / 'outputs' / 'models'
    directory.mkdir(parents=True)
    path = directory / 'balanced.json'
    for name in ('balanced', '../balanced'):
        with pytest.raises(ValueError, match='Saved dealer policy'):
            load_policy(tmp_path, name, Rules())
    raw = json.dumps(artifact('balanced'))
    for text in (raw.ljust(MAX_BYTES + 1), 'invalid', '{"model": {},' + raw[1:]):
        path.write_text(text, encoding='utf-8')
        with pytest.raises(ValueError, match='Saved dealer policy'):
            load_policy(tmp_path, 'balanced', Rules())
