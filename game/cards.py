"""Card encoding for the two-deck game.

A physical card is an int in [0, 104):
    card_id = copy * 52 + rank * 4 + suit
    rank: 0 = deuce ... 12 = ace,  suit: 0 clubs, 1 diamonds, 2 hearts, 3 spades
    copy: 0 or 1 (which of the two decks the card came from)

The two copies of the same rank+suit are distinct physical cards but are
indistinguishable for hand strength.
"""
from __future__ import annotations

from typing import Iterable

RANK_CHARS = "23456789TJQKA"
SUIT_CHARS = "cdhs"
SUIT_SYMBOLS = "♣♦♥♠"
RANK_NAMES = ["Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten",
              "Jack", "Queen", "King", "Ace"]
COPY_MARKS = ("¹", "²")
NUM_RANKS = 13
NUM_SUITS = 4
CARDS_PER_DECK = 52


def make_card(rank: int, suit: int, copy: int = 0) -> int:
    return copy * CARDS_PER_DECK + rank * NUM_SUITS + suit


def rank_of(card: int) -> int:
    return (card % CARDS_PER_DECK) // NUM_SUITS


def suit_of(card: int) -> int:
    return card % NUM_SUITS


def copy_of(card: int) -> int:
    return card // CARDS_PER_DECK


def identity_of(card: int) -> int:
    """Rank-suit identity (0..51) shared by both physical copies."""
    return card % CARDS_PER_DECK


def card_str(card: int, show_copy: bool = True, symbols: bool = True) -> str:
    s = RANK_CHARS[rank_of(card)] + (SUIT_SYMBOLS if symbols else SUIT_CHARS)[suit_of(card)]
    if show_copy:
        s += COPY_MARKS[copy_of(card)] if symbols else f"#{copy_of(card) + 1}"
    return s


def cards_str(cards: Iterable[int], **kw) -> str:
    return " ".join(card_str(int(c), **kw) for c in cards)


def parse_card(text: str) -> int:
    """Parse 'As', 'Td#2', 'A♠²'. Copy defaults to the first deck."""
    t = text.strip()
    copy = 0
    if "#" in t:
        t, c = t.split("#")
        copy = int(c) - 1
    elif t and t[-1] in COPY_MARKS:
        copy = COPY_MARKS.index(t[-1])
        t = t[:-1]
    r = RANK_CHARS.index(t[0].upper())
    s_ch = t[1]
    s = SUIT_SYMBOLS.index(s_ch) if s_ch in SUIT_SYMBOLS else SUIT_CHARS.index(s_ch.lower())
    if copy not in (0, 1):
        raise ValueError(f"bad copy marker in {text!r}")
    return make_card(r, s, copy)


def parse_cards(text: str) -> list[int]:
    return [parse_card(t) for t in text.split()]
