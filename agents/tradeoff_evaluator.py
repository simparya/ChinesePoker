"""Deterministic numerical recipes and diversity-aware candidate selection."""
import numpy as np
from game.hand_ranking import BASE

RECIPES = ('balanced', 'greedy', 'front', 'middle', 'back', 'concentrated', 'protect_front', 'protect_middle')
DESCRIPTIONS = {
 'balanced': 'Maximize front/4 + middle/9 + back/9 hand-strength units.',
 'greedy': 'Choose the strongest legal back, then strongest middle, then strongest front.',
 'front': 'Choose the strongest legal front, then strongest middle, then strongest back.',
 'middle': 'Choose the strongest legal middle, then strongest front, then strongest back.',
 'back': 'Choose the strongest legal back, then strongest front, then strongest middle.',
 'concentrated': 'Maximize the strongest normalized row; break ties by their normalized sum.',
 'protect_front': 'Maximize 2*front/4 + middle/9 + back/9 hand-strength units.',
 'protect_middle': 'Maximize front/4 + 2*middle/9 + back/9 hand-strength units.'}


def normalized(layouts):
    return layouts.strengths / BASE / np.array([4, 9, 9])


def recipe_index(layouts, name):
    s = layouts.strengths
    # lexsort last key is primary; earliest physical partition resolves exact ties.
    if name in ('greedy', 'front', 'middle', 'back'):
        order = {'greedy': (2, 1, 0), 'front': (0, 1, 2), 'middle': (1, 0, 2), 'back': (2, 0, 1)}[name]
        return int(np.lexsort((-layouts.ids, s[:, order[2]], s[:, order[1]], s[:, order[0]]))[-1])
    x = normalized(layouts)
    weights = {'balanced': (1, 1, 1), 'protect_front': (2, 1, 1), 'protect_middle': (1, 2, 1)}
    if name == 'concentrated':
        return int(np.lexsort((-layouts.ids, x.sum(axis=1), x.max(axis=1)))[-1])
    if name not in weights:
        raise ValueError(f'Unknown recipe {name}')
    return int(np.argmax(x @ np.array(weights[name])))


def shortlist(layouts, limit=96):
    if limit < len(RECIPES):
        raise ValueError('Shortlist must accommodate all eight recipes')
    chosen = {recipe_index(layouts, r) for r in RECIPES}
    x = normalized(layouts)
    # Retain strongest alternatives in each allocation direction.
    for weights in ((1,1,1), (4,1,1), (1,4,1), (1,1,4), (3,3,1), (1,3,3), (3,1,3)):
        values = x @ np.array(weights)
        k = min(8, len(values))
        chosen.update(np.argsort(-values, kind='stable')[:k].tolist())
    # Farthest-point fill covers qualitatively different strength distributions.
    chosen = sorted(chosen)
    if len(chosen) > limit:
        anchors = sorted({recipe_index(layouts, r) for r in RECIPES})
        chosen = anchors + [i for i in chosen if i not in anchors][:limit-len(anchors)]
    distances = np.full(len(x), np.inf)
    for index in chosen:
        distances = np.minimum(distances, ((x-x[index])**2).sum(axis=1))
    while len(chosen) < min(limit, len(x)):
        index = int(np.argmax(distances))
        if distances[index] <= 0:
            break
        chosen.append(index)
        distances = np.minimum(distances, ((x-x[index])**2).sum(axis=1))
    return np.array(sorted(chosen), dtype=int)
