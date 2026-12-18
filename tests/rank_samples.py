"""Legal row strengths for tests that need predictable sweeps and shutouts."""
import numpy as np

from game.hand_ranking import rank

# Four-high front, seven-high middle and eight-high back.
WEAK = (rank([0, 5, 10]), rank([1, 6, 11, 12, 21]), rank([2, 7, 8, 13, 26]))
# Three aces, king-high straight flush and royal flush.
STRONG = (rank([48, 49, 50]), rank([28, 32, 36, 40, 44]), rank([35, 39, 43, 47, 51]))


def weak_sample(count=2):
    return np.tile(WEAK, (count, 3, 1))
