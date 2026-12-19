import numpy as np
from .hand_ranking import rank, Rules
from .layout import valid
from .objective import normalized_score_inputs, verify_score


def score_table(hands, layouts, rules=Rules()):
    if len(hands) != 4 or len(layouts) != 4:
        raise ValueError('Dealer and three opponents required')
    hands, layouts = normalized_score_inputs(hands, layouts, 4)
    if not all(valid(h, a, rules) for h, a in zip(hands, layouts)):
        raise ValueError('Fouled layout: no objective score assigned')
    strengths = np.array([[rank(row, rules) for row in a] for a in layouts])
    wins = strengths[0] >= strengths[1:]
    score = {'dealer_wins': int(wins.sum()), 'per_row_wins': wins.sum(axis=0).tolist(),
             'comparisons': wins.tolist(), 'ties': (strengths[0] == strengths[1:]).tolist(),
             'strengths': strengths.tolist()}
    return verify_score(hands, layouts, rules, score)
