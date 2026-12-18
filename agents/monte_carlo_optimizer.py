from dataclasses import dataclass, field
import time
import numpy as np
from scipy.stats import t
from game.hand_ranking import BASE, attainable_ranks
from .opponent_simulator import MAX_TABLES, bounded_count, scenarios, validate_workload
from .reward import RewardMismatch, verify_estimate
from .tradeoff_evaluator import RECIPES, shortlist


DEFAULT_BUDGET = object()  # Supplied scenarios determine the count if omitted.


def validate_sample(sample, rules):
    if isinstance(sample, (list, tuple)):
        def triple(row):
            return isinstance(row, (tuple, list)) and len(row) == 3

        if (len(sample) > MAX_TABLES or any(not triple(table) or any(
                not triple(row) or any(type(v) is not int for v in row) for row in table)
                for table in sample)):
            raise ValueError('Invalid scenario ranks')
    elif not isinstance(sample, np.ndarray) or np.ma.isMaskedArray(sample):
        raise ValueError('Invalid scenario ranks')
    a = np.asarray(sample)
    if a.ndim != 3 or a.shape[1:] != (3, 3) or not 1 <= len(a) <= MAX_TABLES:
        raise ValueError('Scenarios must have shape (tables, 3 opponents, 3 rows)')
    return validate_ranks(a, rules)


def validate_ranks(a, rules):
    """Check encoded front, middle and back ranks along the last axis."""
    allow_five = rules.five_of_a_kind == 'highest' and rules.duplicate_faces == 'allow'
    limit = 10 if allow_five else 9
    if a.dtype.kind not in 'iu' or np.any(a < 0) or np.any(a >= limit * BASE):
        raise ValueError('Scenario rank outside configured range')
    a = a.astype(np.int64, copy=False)
    front = a[..., 0] // BASE
    if np.any((front == 2) | (front > 3)):
        raise ValueError('Invalid front category')
    ordered = np.less_equal if rules.equal_rows_legal else np.less
    if not np.all(ordered(a[..., :-1], a[..., 1:])):
        raise ValueError('Invalid scenario row order')
    if (not attainable_ranks(3, rules).issuperset(a[..., :1].flat)
            or not attainable_ranks(5, rules).issuperset(a[..., 1:].flat)):
        raise ValueError('Unattainable packed scenario rank')
    return a


def validate_search(rules, mixture, budget, *, prune=False, shortlist_size=96, sampled=None,
                    max_budget=None, opponent_mc_budget=4):
    if type(prune) is not bool:
        raise ValueError('Expected a boolean pruning flag')
    bounded_count(shortlist_size, 'Shortlist size', len(RECIPES))
    if sampled is not None:
        sampled = validate_sample(sampled, rules)
    if budget is DEFAULT_BUDGET:
        budget = 16 if sampled is None else len(sampled)
    budget = bounded_count(budget, 'Scenario budget')
    if sampled is not None and len(sampled) != budget:
        raise ValueError('Sample count differs from budget')
    limit = budget if max_budget is None else bounded_count(max_budget, 'Adaptive budget', budget)
    validate_workload(mixture, limit, opponent_mc_budget)
    return budget, sampled


def utilities(layouts, opponent_strengths):
    """Sorted empirical CDFs; >= includes dealer-favored ties."""
    a = validate_sample(opponent_strengths, layouts.rules)
    probabilities = np.column_stack([
        np.searchsorted(np.sort(a[:,:,j].ravel()), layouts.strengths[:,j], side='right') / (len(a)*3)
        for j in range(3)])
    return probabilities.sum(axis=1)*3, probabilities


def table_scores(strengths, scenarios):
    return (np.asarray(strengths) >= scenarios).sum(axis=(1,2))


def _checked_utilities(candidates, sample):
    result = utilities(candidates, sample.copy())
    if type(result) is not tuple or len(result) != 2:
        raise RewardMismatch('Missing candidate utilities')
    totals, rates = result
    n = len(candidates.ids)
    for values, shape, maximum in ((totals, (n,), 9), (rates, (n, 3), 1)):
        if (type(values) is not np.ndarray or values.shape != shape or values.dtype.kind != 'f'
                or not np.isfinite(values).all() or values.min() < 0 or values.max() > maximum):
            raise RewardMismatch('Invalid candidate utilities')
    return totals, rates


def _checked_table_scores(strengths, sample):
    scores = table_scores(strengths, sample.copy())
    if (type(scores) is not np.ndarray or scores.shape != (len(sample),)
            or scores.dtype.kind != 'i' or scores.min() < 0 or scores.max() > 9):
        raise RewardMismatch('Invalid simulated table scores')
    return scores


@dataclass
class Decision:
    layout: tuple
    expected_wins: float
    per_row: list
    ci95: tuple
    standard_error: float
    runners: list
    seconds: float
    scenarios: int
    candidate_count: int
    partition_id: int
    table_wins: tuple = field(repr=False)


def optimize(layouts, mixture, rng, budget=DEFAULT_BUDGET, *, prune=False, shortlist_size=96,
             sampled=None, max_budget=None, opponent_mc_budget=4, _record_sample=None):
    started = time.perf_counter()
    budget, sampled = validate_search(layouts.rules, mixture, budget, prune=prune, shortlist_size=shortlist_size,
                                      sampled=sampled, max_budget=max_budget, opponent_mc_budget=opponent_mc_budget)
    hand, rules = layouts.hand, layouts.rules
    indices = shortlist(layouts, shortlist_size) if prune else np.arange(len(layouts.ids))
    candidates = layouts.take(indices)
    sample = scenarios(layouts.hand, layouts.rules, mixture, rng, budget, opponent_mc_budget) if sampled is None else sampled
    sample = sample.copy()
    while True:
        q, probabilities = _checked_utilities(candidates, sample)
        ordering = np.argsort(-q, kind='stable')
        best = int(ordering[0])
        if sampled is not None or max_budget is None or len(sample) >= max_budget or len(ordering) < 2:
            break
        difference = (_checked_table_scores(candidates.strengths[best], sample)
                      - _checked_table_scores(candidates.strengths[ordering[1]], sample))
        se = difference.std(ddof=1)/np.sqrt(len(sample)) if len(sample)>1 else np.inf
        if difference.mean() > 1.96*se:
            break
        extra = min(len(sample), int(max_budget)-len(sample))
        sample = np.concatenate([sample, scenarios(layouts.hand, layouts.rules, mixture, rng, extra, opponent_mc_budget)])
    if _record_sample is not None:
        _record_sample(sample.copy())
    values = _checked_table_scores(candidates.strengths[best], sample)
    se = float(values.std(ddof=1)/np.sqrt(len(values))) if len(values)>1 else None
    margin = float(t.ppf(.975, len(values)-1)*se) if se is not None else 9.0
    runners = [{'partition_id': int(candidates.ids[i]), 'expected_wins': float(q[i]),
                'layout': candidates.layout(int(i))} for i in ordering[1:6]]
    decision = Decision(candidates.layout(best), float(q[best]), probabilities[best].tolist(),
                    (max(0., float(q[best])-margin), min(9., float(q[best])+margin)), se,
                    runners, time.perf_counter()-started, len(sample), len(indices), int(candidates.ids[best]),
                    tuple(values.tolist()))
    return verify_estimate(hand, rules, decision, sample)
