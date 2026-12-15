"""Validate the repository's saved recipe policies before live inference."""
import json
import math
from pathlib import Path

from .rule_distiller import FEATURE_NAMES
from .tradeoff_evaluator import RECIPES

# train_models exports at most 20 leaves (39 nodes) or seven list rules.
TREE_NAMES = ('simple', 'balanced', 'advanced')
MAX_BYTES = 64 * 1024


def _require(condition):
    if not condition:
        raise ValueError('Invalid policy field')


def _unique_fields(pairs):
    fields = dict(pairs)
    _require(len(fields) == len(pairs))
    return fields


def _finite_float(value):
    number = float(value)
    _require(math.isfinite(number))
    return number


def _split(feature, threshold):
    _require(type(feature) is int and 0 <= feature < len(FEATURE_NAMES))
    _require(type(threshold) in (int, float) and math.isfinite(threshold))


def _tree(model):
    keys = ('left', 'right', 'feature', 'threshold', 'prediction')
    _require(set(model) == {'kind', *keys} and model['kind'] == 'tree')
    size = len(model['left'])
    _require(1 <= size <= 39)
    _require(all(isinstance(model[k], list) and len(model[k]) == size for k in keys))
    pending, seen = [0], set()
    while pending:
        node = pending.pop()
        _require(0 <= node < size and node not in seen)
        seen.add(node)
        left, right, feature, threshold, recipe = (model[k][node] for k in keys)
        _require(type(left) is int and type(right) is int and recipe in RECIPES)
        if left == -1:
            _require(right == -1 and type(feature) is int and feature == threshold == -2)
        else:
            _split(feature, threshold)
            pending.extend((left, right))
    _require(len(seen) == size)


def load_policy(root, name, rules):
    output = Path(root).resolve() / 'outputs'
    if output.is_symlink():
        raise ValueError('Saved dealer policy unavailable or incompatible.')
    return load_saved_policy(output, name, rules)


def load_saved_policy(output, name, rules):
    """Read a named model under a trusted application or CLI output directory."""
    try:
        _require(name in (*TREE_NAMES, 'decision_list', 'threshold'))
        root = Path(output).resolve()
        path = root / 'models' / f'{name}.json'
        _require(path.resolve() == path and path.is_file())
        with path.open('rb') as source:
            raw = source.read(MAX_BYTES + 1)
        _require(len(raw) <= MAX_BYTES)
        data = json.loads(raw.decode('utf-8'), object_pairs_hook=_unique_fields,
                          parse_float=_finite_float, parse_constant=_finite_float)
        metadata = data['training']['rules']
        _require(rules.matches(metadata))
        _require(data['features'] == list(FEATURE_NAMES))
        model = data['model']
        if name in TREE_NAMES:
            _tree(model)
        elif name == 'decision_list':
            _require(model['kind'] == 'list' and model['default'] in RECIPES)
            _require(isinstance(model['rules'], list) and len(model['rules']) <= 7)
            for rule in model['rules']:
                _split(rule['feature'], rule['threshold'])
                _require(rule['recipe'] in RECIPES)
        else:
            _require(model == {'kind': 'threshold'})
        return model
    except (OSError, ValueError, TypeError, KeyError, OverflowError, RuntimeError):
        raise ValueError('Saved dealer policy unavailable or incompatible. Check rules and retrain.') from None
