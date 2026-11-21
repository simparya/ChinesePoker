"""Explicit feature selection; scores describe desirability, including low risk/cost."""
WEIGHTS = {'user_value': .30, 'feasibility': .20, 'reliability': .20, 'maintenance': .15, 'risk': .15}


def score_feature(feature):
    scores = feature['scores']
    if set(scores) != set(WEIGHTS) or any(type(value) not in (int, float) or not 1 <= value <= 5 for value in scores.values()):
        raise ValueError('Feature desirability scores must cover all criteria in 1..5')
    if not feature.get('acceptance_criteria'):
        raise ValueError('Feature must have acceptance criteria')
    return sum(scores[name] * weight for name, weight in WEIGHTS.items())


def rank_features(features):
    if len(features) < 3:
        raise ValueError('Weekly research must propose at least three features')
    return sorted((dict(feature, weighted_score=score_feature(feature)) for feature in features),
                  key=lambda feature: (-feature['weighted_score'], feature['name']))
