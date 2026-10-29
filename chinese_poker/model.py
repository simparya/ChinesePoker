"""Categorical naive Bayes learns card placement from random legal labels."""
from collections import Counter
import math
import json
from .game import RANKS, random_legal


def features(card, hand):
    # Rank, suit and multiplicities are observations, not strategic rules.
    return (RANKS.index(card[0]), 'cdhs'.index(card[1]),
            sum(c[0] == card[0] for c in hand), sum(c[1] == card[1] for c in hand))


class PlacementModel:
    def __init__(self):
        self.classes = Counter()
        self.counts = [Counter() for _ in range(4)]
        self.sizes = (13, 4, 4, 13)

    @classmethod
    def load(cls, path):
        with open(path) as stream:
            payload = json.load(stream)
        model = cls()
        model.classes = Counter({int(k): v for k, v in payload['classes'].items()})
        model.sizes = tuple(payload['sizes'])
        model.counts = [Counter({(label, value): count for label, value, count in column})
                        for column in payload['counts']]
        return model

    def fit(self, examples):
        for hand, rows in examples:
            for label, row in enumerate(rows):
                for card in row:
                    self.classes[label] += 1
                    for column, value in enumerate(features(card, hand)):
                        self.counts[column][label, value] += 1
        if not self.classes:
            raise ValueError('Empty training data')
        return self

    def likelihood(self, hand, rows):
        total = sum(self.classes.values())
        result = 0.0
        for label, row in enumerate(rows):
            for card in row:
                result += math.log(self.classes[label] / total)
                for column, value in enumerate(features(card, hand)):
                    result += math.log((self.counts[column][label, value] + 1) /
                                       (self.classes[label] + self.sizes[column]))
        return result

    def predict(self, hand, rng, candidates=64):
        if candidates < 1:
            raise ValueError('candidates must be positive')
        return max((random_legal(hand, rng) for _ in range(candidates)),
                   key=lambda rows: self.likelihood(hand, rows))
