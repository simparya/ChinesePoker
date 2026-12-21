"""Physical IDs 0..103; each face occurs exactly twice, copies A and B."""
from collections.abc import Iterable
from numbers import Integral
from operator import index
from typing import SupportsIndex

RANKS = '23456789TJQKA'
SUITS = 'cdhs'
DECK = tuple(range(104))


def validate_cards(cards: Iterable[SupportsIndex], size: int | None = None) -> tuple[int, ...]:
    try:
        raw = tuple(cards)
    except TypeError as exc:
        raise ValueError('Expected physical cards') from exc
    invalid_id = 'Physical card IDs must be integers 0..103'
    if any(not isinstance(c, Integral) or isinstance(c, bool) for c in raw):
        raise ValueError(invalid_id)
    try:
        ids = tuple(index(c) for c in raw)
    except TypeError as exc:
        raise ValueError(invalid_id) from exc
    if any(not 0 <= c < 104 for c in ids):
        raise ValueError(invalid_id)
    if (size is not None and len(ids) != size) or len(set(ids)) != len(ids):
        raise ValueError('Wrong card count or repeated physical card')
    return ids


def hand_identity(cards: Iterable[SupportsIndex]) -> tuple[int, ...]:
    """A dealer hand is independent of order but retains both physical copies."""
    return tuple(sorted(validate_cards(cards, size=13)))


def label(card: SupportsIndex) -> str:
    card = validate_cards([card])[0]
    return f'{RANKS[(card % 52)//4]}{SUITS[card % 4]}-{chr(65 + card//52)}'


def parse(text: str) -> int:
    rank, suit, _, copy = iter(text)
    card = RANKS.index(rank) * 4 + SUITS.index(suit) + ('AB'.index(copy) * 52)
    if label(card) != text:
        raise ValueError('Expected face-copy, e.g. Ah-A')
    return card
