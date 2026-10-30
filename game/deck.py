"""Two-deck (104 physical cards) dealing and physical-validity checks."""
from __future__ import annotations

import numpy as np

from .cards import CARDS_PER_DECK

HAND_SIZE = 13
NUM_PLAYERS = 4


def full_deck(num_decks: int = 2) -> np.ndarray:
    return np.arange(CARDS_PER_DECK * num_decks, dtype=np.int16)


def deal(rng: np.random.Generator, num_players: int = NUM_PLAYERS, hand_size: int = HAND_SIZE,
         num_decks: int = 2) -> np.ndarray:
    """Deal `num_players` hands without replacement. Row 0 is the dealer. Hands are sorted."""
    deck = rng.permutation(full_deck(num_decks))
    hands = deck[: num_players * hand_size].reshape(num_players, hand_size)
    return np.sort(hands, axis=1)


def deal_from_remaining(rng: np.random.Generator, exclude: np.ndarray, num_hands: int,
                        hand_size: int = HAND_SIZE, num_decks: int = 2) -> np.ndarray:
    """Deal hands from the physical cards not in `exclude` (e.g. the dealer's hand)."""
    mask = np.ones(CARDS_PER_DECK * num_decks, dtype=bool)
    mask[np.asarray(exclude, dtype=np.int64)] = False
    remaining = np.flatnonzero(mask).astype(np.int16)
    picked = rng.permutation(remaining)[: num_hands * hand_size]
    return np.sort(picked.reshape(num_hands, hand_size), axis=1)


def validate_physical(hands: np.ndarray, num_decks: int = 2) -> None:
    """Raise ValueError unless the hands could have come from `num_decks` real decks."""
    flat = np.asarray(hands).ravel()
    if flat.size and (flat.min() < 0 or flat.max() >= CARDS_PER_DECK * num_decks):
        raise ValueError("card id out of range")
    if len(np.unique(flat)) != flat.size:
        raise ValueError("a physical card was dealt twice")
    ident_counts = np.bincount(flat % CARDS_PER_DECK, minlength=CARDS_PER_DECK)
    if ident_counts.max(initial=0) > num_decks:
        raise ValueError("more copies of a rank-suit than exist in the decks")


def identity_counts(hands: np.ndarray) -> np.ndarray:
    """(..., 13) card ids -> (..., 52) counts of each rank-suit identity."""
    h = np.asarray(hands)
    flat = h.reshape(-1, h.shape[-1]) % CARDS_PER_DECK
    out = np.zeros((flat.shape[0], CARDS_PER_DECK), dtype=np.uint8)
    np.add.at(out, (np.repeat(np.arange(flat.shape[0]), flat.shape[1]), flat.ravel()), 1)
    return out.reshape(h.shape[:-1] + (CARDS_PER_DECK,))
