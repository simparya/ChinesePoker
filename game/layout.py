"""Canonical layout order is FRONT, MIDDLE, BACK throughout the new engine."""
from dataclasses import dataclass
from functools import lru_cache
from itertools import combinations
import numpy as np
from .cards import validate_cards
from .hand_ranking import rank, Rules


@lru_cache(maxsize=1)
def partitions():
    masks, indices = [], []
    all_indices = set(range(13))
    for front in combinations(range(13), 3):
        rest = sorted(all_indices - set(front))
        for middle in combinations(rest, 5):
            back = sorted(set(rest) - set(middle))
            rows = (front, middle, back)
            indices.append(tuple(front) + tuple(middle) + tuple(back))
            masks.append([sum(1 << i for i in row) for row in rows])
    result = np.array(masks, dtype=np.int16), np.array(indices, dtype=np.int8)
    for a in result:
        a.flags.writeable = False
    return result


@dataclass
class Layouts:
    hand: tuple
    ids: np.ndarray
    strengths: np.ndarray
    rules: Rules

    def layout(self, index):
        positions = partitions()[1][int(self.ids[index])]
        cards = [self.hand[i] for i in positions]
        return (tuple(cards[:3]), tuple(cards[3:8]), tuple(cards[8:]))

    def take(self, indices):
        return Layouts(self.hand, self.ids[indices], self.strengths[indices], self.rules)


def enumerate_layouts(hand, rules=Rules()):
    hand = tuple(sorted(validate_cards(hand, 13)))
    table = np.full(8192, -1, dtype=np.int64)
    for n in (3, 5):
        for subset in combinations(range(13), n):
            table[sum(1 << i for i in subset)] = rank([hand[i] for i in subset], rules)
    strengths = table[partitions()[0]]
    f, m, b = strengths.T
    legal = ((f >= 0) & (m >= 0) & (b >= 0) &
             ((b >= m) & (m >= f) if rules.equal_rows_legal else (b > m) & (m > f)))
    ids = np.flatnonzero(legal)
    if not len(ids):
        raise ValueError('No legal layout under configured rules')
    return Layouts(hand, ids, strengths[ids], rules)


def valid(hand, rows, rules=Rules()):
    try:
        validate_cards(hand, 13)
        if len(rows) != 3 or tuple(map(len, rows)) != (3, 5, 5):
            return False
        flat = validate_cards([c for row in rows for c in row], 13)
        if set(flat) != set(hand):
            return False
        f, m, b = (rank(row, rules) for row in rows)
        return min(f, m, b) >= 0 and (b >= m >= f if rules.equal_rows_legal else b > m > f)
    except (ValueError, TypeError):
        return False
