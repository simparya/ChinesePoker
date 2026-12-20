"""Canonical layout order is FRONT, MIDDLE, BACK throughout the new engine."""
from dataclasses import dataclass
from functools import lru_cache
from itertools import combinations
import numpy as np
from .cards import validate_cards
from .hand_ranking import rank, category, Rules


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
        hand = validate_cards(hand, 13)
        rows = tuple(tuple(row) for row in rows)
        if len(rows) != 3 or tuple(map(len, rows)) != (3, 5, 5):
            return False
        flat = validate_cards([c for row in rows for c in row], 13)
        if set(flat) != set(hand):
            return False
        rows = (flat[:3], flat[3:8], flat[8:])
        f, m, b = (rank(row, rules) for row in rows)
        return min(f, m, b) >= 0 and (b >= m >= f if rules.equal_rows_legal else b > m > f)
    except (ValueError, TypeError):
        return False


def layout_feedback(hand, rows, rules=Rules()):
    """Return foul explanations and the row indexes involved in ordering violations."""
    names = ('Front', 'Middle', 'Back')
    try:
        hand = validate_cards(hand, 13)
    except (ValueError, TypeError):
        return ['The dealt hand must contain 13 distinct physical cards.'], []
    try:
        rows = tuple(tuple(row) for row in rows)
        if len(rows) != 3:
            return ['Use exactly three rows: Front, Middle and Back.'], []
        sizes = tuple(map(len, rows))
    except (TypeError, ValueError):
        return ['Use three lists of cards: Front, Middle and Back.'], []
    errors = [f'{name} needs {expected} cards; it currently has {actual}.'
              for name, expected, actual in zip(names, (3, 5, 5), sizes) if expected != actual]
    if errors:
        return errors, []
    try:
        flat = validate_cards([card for row in rows for card in row], 13)
    except (ValueError, TypeError):
        return ['Use 13 distinct physical cards. Each card may appear only once; Copy A and Copy B are different cards.'], []
    if set(flat) != set(hand):
        return ['Use every card from your dealt hand exactly once; do not add cards from outside your hand.'], []
    rows = (flat[:3], flat[3:8], flat[8:])
    strengths = [rank(row, rules) for row in rows]
    for name, row, strength in zip(names, rows, strengths):
        if strength >= 0:
            continue
        if rules.duplicate_faces == 'forbid_within_row' and len({card % 52 for card in row}) != len(row):
            errors.append(f'{name} contains identical faces from both decks; the current rules forbid them in one row.')
        if rules.five_of_a_kind == 'forbidden' and len({(card % 52) // 4 for card in row}) == 1 and len(row) == 5:
            errors.append(f'{name} contains five of a kind, which the current rules forbid.')
    if errors:
        return errors, []
    order_rows = set()
    for weaker, stronger in ((0, 1), (1, 2)):
        if strengths[stronger] < strengths[weaker]:
            order_rows.update((weaker, stronger))
            requirement = 'at least as strong as' if rules.equal_rows_legal else 'strictly stronger than'
            errors.append(f'{names[stronger]} ({category(strengths[stronger])}) is weaker than '
                          f'{names[weaker]} ({category(strengths[weaker])}). '
                          f'Make {names[stronger]} {requirement} {names[weaker]}.')
        elif strengths[stronger] == strengths[weaker] and not rules.equal_rows_legal:
            order_rows.update((weaker, stronger))
            errors.append(f'{names[stronger]} and {names[weaker]} have equal strength; '
                          f'the current rules require {names[stronger]} to be strictly stronger.')
    return errors, sorted(order_rows)


def layout_errors(hand, rows, rules=Rules()):
    """Explain fouls using only the supplied hand and the authoritative row ranks."""
    return layout_feedback(hand, rows, rules)[0]
