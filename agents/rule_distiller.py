"""Interpretable hand-to-concrete-allocation recipes; no hidden opponent inputs."""
from collections import Counter
import json
from pathlib import Path
import numpy as np
from .tradeoff_evaluator import RECIPES, DESCRIPTIONS, recipe_index

FEATURE_NAMES = ('pairs', 'trips', 'quads_or_more', 'max_rank_count', 'max_suit_count',
                 'duplicate_faces', 'high_cards', 'distinct_ranks', 'straight_window')


def features(hand):
    ranks = Counter(c%52//4+2 for c in hand)
    suits = Counter(c%4 for c in hand)
    faces = Counter(c%52 for c in hand)
    unique = set(ranks)
    if 14 in unique:
        unique.add(1)
    return [sum(n==2 for n in ranks.values()), sum(n==3 for n in ranks.values()),
            sum(n>=4 for n in ranks.values()), max(ranks.values()), max(suits.values()),
            sum(n-1 for n in faces.values()), sum(n for r,n in ranks.items() if r>=11),
            len(ranks), max(sum(r in unique for r in range(start,start+5)) for start in range(1,11))]


def serialize_tree(tree):
    t = tree.tree_
    return {'kind': 'tree', 'feature': t.feature.tolist(), 'threshold': t.threshold.tolist(),
            'left': t.children_left.tolist(), 'right': t.children_right.tolist(),
            'prediction': [str(tree.classes_[int(np.argmax(v))]) for v in t.value[:,0,:]]}


def predict_recipe(model, hand):
    x = features(hand)
    if model['kind']=='threshold':
        return 'front' if x[1]>=1 and x[4]>=5 else 'middle' if x[0]>=3 else 'balanced'
    if model['kind']=='list':
        for rule in model['rules']:
            if x[rule['feature']] <= rule['threshold']:
                return rule['recipe']
        return model['default']
    node = 0
    while model['left'][node] != -1:
        node = model['left'][node] if x[model['feature'][node]] <= model['threshold'][node] else model['right'][node]
    return model['prediction'][node]


def train_models(x, y, weights, seed=0):
    # Saved JSON policy inference must not load sklearn's native DLLs.
    # Import training dependencies only when the user explicitly retrains.
    try:
        from sklearn.tree import DecisionTreeClassifier
    except (ImportError, OSError) as exc:
        raise RuntimeError(
            'Rule training requires a working scikit-learn installation. '
            'Playing with saved models does not. Use an approved Python environment '
            '(Python 3.12 was tested) or ask your administrator if Application Control blocks a DLL.'
        ) from exc
    models = {}
    for name, leaves, depth in (('simple',6,3), ('balanced',12,5), ('advanced',20,7)):
        tree = DecisionTreeClassifier(max_leaf_nodes=leaves,max_depth=depth,min_samples_leaf=2,random_state=seed)
        tree.fit(x,y,sample_weight=weights)
        models[name] = serialize_tree(tree)
    # Greedy decision list: thresholds maximizing weighted purity subject to support.
    remaining = np.arange(len(y)); rules = []
    for _ in range(7):
        if len(remaining)<6:
            break
        best = None
        for j in range(x.shape[1]):
            for threshold in np.unique(x[remaining,j])[:-1]:
                mask = x[remaining,j]<=threshold
                if mask.sum()<3 or (~mask).sum()<3:
                    continue
                labels = y[remaining][mask]; w = weights[remaining][mask]
                totals = {r: float(w[labels==r].sum()) for r in np.unique(labels)}
                recipe = max(sorted(totals),key=totals.get)
                quality = totals[recipe]/w.sum() + .01*mask.mean()
                item = (quality,j,float(threshold),recipe,mask)
                if best is None or quality>best[0]:
                    best=item
        if best is None:
            break
        _,j,threshold,recipe,mask=best
        rules.append({'feature':j,'threshold':threshold,'recipe':recipe})
        remaining=remaining[~mask]
    pool=remaining if len(remaining) else np.arange(len(y))
    totals={r:float(weights[pool][y[pool]==r].sum()) for r in np.unique(y[pool])}
    models['decision_list']={'kind':'list','rules':rules,'default':max(sorted(totals),key=totals.get)}
    models['threshold']={'kind':'threshold'}
    return models


def choose(layouts, model):
    return layouts.layout(recipe_index(layouts,predict_recipe(model,layouts.hand)))


def export_rules(name, model, metadata, path):
    lines=[f'# {name.title()} dealer rules', '', 'Experimental, not proven optimal. Training assumptions:',
           '```json',json.dumps(metadata,indent=2),'```','',
           'Rows below are FRONT (3), MIDDLE (5), BACK (5). Use physical copy IDs to distinguish duplicates.',
           'Only consider non-fouling partitions. Hand strength means category, then standard kickers; suits do not break ties.',
           'Encode a rank as category + kicker1/15 + kicker2/225 + ... (high card category 0 through five-of-a-kind 9, if enabled).',
           'For every exact tie, sort the 13 physical IDs, then select the lexicographically smallest front-index tuple, then middle-index tuple.',
           'These rules specify exact cards via deterministic layout selection, but scanning all legal partitions can be too slow for unaided humans. Manual simplification is NOT validated.', '']
    leaves=[]
    def walk(node,conditions):
        if model['left'][node]==-1:
            leaves.append((' AND '.join(conditions) or 'Always',model['prediction'][node]));return
        feature=FEATURE_NAMES[model['feature'][node]];threshold=model['threshold'][node]
        walk(model['left'][node],conditions+[f'{feature} <= {threshold:g}'])
        walk(model['right'][node],conditions+[f'{feature} > {threshold:g}'])
    if model['kind']=='tree':
        walk(0,[])
    elif model['kind']=='list':
        leaves=[(f'First matching condition: {FEATURE_NAMES[r["feature"]]} <= {r["threshold"]:g}',r['recipe']) for r in model['rules']]
        leaves.append(('Otherwise',model['default']))
    else:
        leaves=[('trips >= 1 AND max_suit_count >= 5','front'),('Otherwise pairs >= 3','middle'),('Otherwise','balanced')]
    for i,(condition,recipe) in enumerate(leaves,1):
        lines.append(f'{i}. **{condition}**: {DESCRIPTIONS[recipe]} Use the specified tie-break above to choose the actual physical cards.')
    lines+=['','Feature definitions: pairs/trips count ranks occurring exactly 2/3 times; quads_or_more counts ranks occurring >=4 times. max_rank_count/max_suit_count are maximum counts. duplicate_faces counts extra copies of identical rank-suit faces. high_cards counts J/Q/K/A cards. distinct_ranks counts distinct ranks. straight_window is the largest number of distinct ranks present in any five-rank straight window (including wheel).']
    Path(path).write_text('\n'.join(lines)+'\n',encoding='utf-8')
    return len(leaves)
