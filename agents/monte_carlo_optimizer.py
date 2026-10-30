from dataclasses import dataclass
import time
import numpy as np
from scipy.stats import t
from .opponent_simulator import scenarios
from .tradeoff_evaluator import shortlist


def utilities(layouts, opponent_strengths):
    """Sorted empirical CDFs; >= includes dealer-favored ties."""
    a = np.asarray(opponent_strengths)
    if a.ndim != 3 or a.shape[1:] != (3, 3) or not len(a):
        raise ValueError('Scenarios must have shape (tables, 3 opponents, 3 rows)')
    probabilities = np.column_stack([
        np.searchsorted(np.sort(a[:,:,j].ravel()), layouts.strengths[:,j], side='right') / (len(a)*3)
        for j in range(3)])
    return probabilities.sum(axis=1)*3, probabilities


def table_scores(strengths, scenarios):
    return (np.asarray(strengths) >= scenarios).sum(axis=(1,2))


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


def optimize(layouts, mixture, rng, budget=16, *, prune=False, shortlist_size=96,
             sampled=None, max_budget=None, opponent_mc_budget=4):
    started = time.perf_counter()
    indices = shortlist(layouts, shortlist_size) if prune else np.arange(len(layouts.ids))
    candidates = layouts.take(indices)
    sample = scenarios(layouts.hand, layouts.rules, mixture, rng, budget, opponent_mc_budget) if sampled is None else np.asarray(sampled)
    while True:
        q, probabilities = utilities(candidates, sample)
        ordering = np.argsort(-q, kind='stable')
        best = int(ordering[0])
        if sampled is not None or max_budget is None or len(sample) >= max_budget or len(ordering) < 2:
            break
        difference = table_scores(candidates.strengths[best], sample) - table_scores(candidates.strengths[ordering[1]], sample)
        se = difference.std(ddof=1)/np.sqrt(len(sample)) if len(sample)>1 else np.inf
        if difference.mean() > 1.96*se:
            break
        extra = min(len(sample), max_budget-len(sample))
        sample = np.concatenate([sample, scenarios(layouts.hand, layouts.rules, mixture, rng, extra, opponent_mc_budget)])
    values = table_scores(candidates.strengths[best], sample)
    se = float(values.std(ddof=1)/np.sqrt(len(values))) if len(values)>1 else None
    margin = float(t.ppf(.975, len(values)-1)*se) if se is not None else 9.0
    runners = [{'partition_id': int(candidates.ids[i]), 'expected_wins': float(q[i]),
                'layout': candidates.layout(int(i))} for i in ordering[1:6]]
    return Decision(candidates.layout(best), float(q[best]), probabilities[best].tolist(),
                    (max(0., float(q[best])-margin), min(9., float(q[best])+margin)), se,
                    runners, time.perf_counter()-started, len(sample), len(indices), int(candidates.ids[best]))
