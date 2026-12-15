"""Physical IDs 0..103; each face occurs exactly twice, copies A and B."""
from numbers import Integral

RANKS = '23456789TJQKA'
SUITS = 'cdhs'
DECK = tuple(range(104))


def validate_cards(cards, size=None):
    try:
        cards = tuple(cards)
    except TypeError as exc:
        raise ValueError('Expected physical cards') from exc
    if any((not isinstance(c, Integral) or isinstance(c, bool)) or not 0 <= c < 104 for c in cards):
        raise ValueError('Physical card IDs must be integers 0..103')
    if (size is not None and len(cards) != size) or len(set(cards)) != len(cards):
        raise ValueError('Wrong card count or repeated physical card')
    return tuple(int(c) for c in cards)


def label(card):
    validate_cards([card])
    return f'{RANKS[(card % 52)//4]}{SUITS[card % 4]}-{chr(65 + card//52)}'


def parse(text):
    rank, suit, _, copy = text
    card = RANKS.index(rank) * 4 + SUITS.index(suit) + ('AB'.index(copy) * 52)
    if label(card) != text:
        raise ValueError('Expected face-copy, e.g. Ah-A')
    return card
