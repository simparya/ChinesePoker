from collections import Counter
from dataclasses import dataclass, asdict
from functools import lru_cache
from itertools import combinations_with_replacement
from pathlib import Path
import yaml
from .cards import validate_cards

BASE = 15**5
CATEGORIES = ('high card', 'pair', 'two pair', 'trips', 'straight', 'flush',
              'full house', 'quads', 'straight flush', 'five of a kind')


@dataclass(frozen=True)
class Rules:
    five_of_a_kind: str = 'forbidden'
    duplicate_faces: str = 'allow'
    equal_rows_legal: bool = True

    def __post_init__(self):
        if self.five_of_a_kind not in ('forbidden', 'highest'):
            raise ValueError('Unknown five-of-a-kind convention')
        if self.duplicate_faces not in ('allow', 'forbid_within_row'):
            raise ValueError('Unknown duplicate convention')
        if type(self.equal_rows_legal) is not bool:
            raise ValueError('equal_rows_legal must be boolean')

    def matches(self, metadata):
        return (isinstance(metadata, dict) and type(metadata.get('equal_rows_legal')) is bool
                and metadata == self.metadata())

    def metadata(self):
        return asdict(self)


class _RulesLoader(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        fields = super().construct_mapping(node, deep=deep)
        if len(fields) != len(node.value):
            raise ValueError('Duplicate game rule')
        return fields


def load_rules(path='config/rules.yaml'):
    try:
        loader = _RulesLoader(Path(path).read_text(encoding='utf-8'))
        try:
            data = loader.get_single_data()
        finally:
            loader.dispose()
    except (OSError, ValueError, yaml.YAMLError, RecursionError) as exc:
        raise ValueError('Cannot read game rules.') from exc
    if not isinstance(data, dict) or data.keys() != Rules().metadata().keys():
        raise ValueError('Expected all three game rule settings.')
    return Rules(**data)


def rank(cards, rules=Rules()):
    cards = validate_cards(cards)
    if len(cards) not in (3, 5):
        raise ValueError('Only three- and five-card rows')
    return _rank(tuple(sorted(c % 52 for c in cards)), rules)


@lru_cache(maxsize=200000)
def _rank(faces, rules):
    if rules.duplicate_faces == 'forbid_within_row' and len(set(faces)) != len(faces):
        return -1
    values = sorted((c//4 + 2 for c in faces), reverse=True)
    groups = sorted(((n, v) for v, n in Counter(values).items()), reverse=True)
    counts, ordered = [n for n, _ in groups], [v for _, v in groups]
    flush = len(faces) == 5 and len({c % 4 for c in faces}) == 1
    straight = 0
    if len(faces) == 5 and len(groups) == 5:
        straight = 5 if values == [14, 5, 4, 3, 2] else values[0] if values[0]-values[-1] == 4 else 0
    if counts[0] == 5:
        if rules.five_of_a_kind == 'forbidden':
            return -1
        category, kickers = 9, ordered
    elif straight and flush:
        category, kickers = 8, [straight]
    elif counts[0] == 4:
        category, kickers = 7, ordered
    elif counts == [3, 2]:
        category, kickers = 6, ordered
    elif flush:
        category, kickers = 5, values
    elif straight:
        category, kickers = 4, [straight]
    elif counts[0] == 3:
        category, kickers = 3, ordered
    elif counts[:2] == [2, 2]:
        category, kickers = 2, ordered
    elif counts[0] == 2:
        category, kickers = 1, ordered
    else:
        category, kickers = 0, values
    return category * BASE + sum(v * 15**(4-i) for i, v in enumerate(kickers))


@lru_cache(maxsize=16)
def attainable_ranks(size, rules):
    """Enumerate rank multisets once per row size and rules, not physical deals."""
    if size not in (3, 5):
        raise ValueError('Only three- and five-card rows')
    codes = set()
    for values in combinations_with_replacement(range(13), size):
        # Vary suits for a non-flush. The fifth card uses the second deck.
        mixed = [4 * value + i % 4 + 52 * (i // 4) for i, value in enumerate(values)]
        codes.add(rank(mixed, rules))
        # A single suit has at most two copies of any value. Adjacent
        # duplicates in sorted order can use alternating deck copies.
        if size == 5 and all(a != b for a, b in zip(values, values[2:])):
            suited = [4 * value + 52 * (i % 2) for i, value in enumerate(values)]
            codes.add(rank(suited, rules))
    codes.discard(-1)
    return frozenset(codes)


def category(value):
    return 'forbidden' if value < 0 else CATEGORIES[value//BASE]
