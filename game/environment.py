from dataclasses import dataclass
import numpy as np
from .deck import deal
from .hand_ranking import Rules
from .scoring import score_table


@dataclass
class Environment:
    rules: Rules = Rules()

    def start(self, seed):
        return deal(np.random.default_rng(seed))

    def score(self, hands, layouts):
        return score_table(hands, layouts, self.rules)
