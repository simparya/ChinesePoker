import numpy as np
from .cards import DECK, validate_cards


def remaining(known):
    known = set(validate_cards(known))
    return np.array([c for c in DECK if c not in known], dtype=np.int16)


def deal(rng, dealer=None):
    if dealer is None:
        cards = rng.permutation(104)[:52].tolist()
        hands = [tuple(cards[i:i+13]) for i in range(0, 52, 13)]
    else:
        dealer = validate_cards(dealer, 13)
        cards = rng.permutation(remaining(dealer))[:39].tolist()
        hands = [dealer] + [tuple(cards[i:i+13]) for i in range(0, 39, 13)]
    validate_cards([c for h in hands for c in h], 52)
    return hands
