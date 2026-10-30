"""Budget/pruning and stationary/shifted profiling experiments."""
import time
import json
from pathlib import Path
import numpy as np
import pandas as pd
from game.deck import deal
from game.layout import enumerate_layouts
from game.hand_ranking import rank
from agents.opponent_simulator import scenarios, arrange, DEFAULT_MIXTURE
from agents.monte_carlo_optimizer import optimize, table_scores, utilities
from agents.tradeoff_evaluator import shortlist
from agents.opponent_profiler import OpponentProfiler


def optimization_benchmark(rules, deals=6, budgets=(4,16,64), seed=9101, output='outputs'):
    rng=np.random.default_rng(seed);records=[]
    for i in range(deals):
        hand=deal(rng)[0];started=time.perf_counter();layouts=enumerate_layouts(hand,rules)
        search_seconds=time.perf_counter()-started
        sample=scenarios(hand,rules,DEFAULT_MIXTURE,rng,max(budgets))
        heldout=scenarios(hand,rules,DEFAULT_MIXTURE,rng,max(budgets))
        for budget in budgets:
            full=optimize(layouts,DEFAULT_MIXTURE,rng,sampled=sample[:budget])
            pruned=optimize(layouts,DEFAULT_MIXTURE,rng,sampled=sample[:budget],prune=True,shortlist_size=64)
            for name,decision in [('full',full),('pruned',pruned)]:
                strengths=np.array([rank(row,rules) for row in decision.layout])
                independent=table_scores(strengths,heldout)
                records.append({'deal_id':i,'budget':budget,'method':name,
                                'training_q':decision.expected_wins,'heldout_rows_won':float(independent.mean()),
                                'heldout_se':float(independent.std(ddof=1)/np.sqrt(len(independent))),
                                'same_scenario_pruning_regret':full.expected_wins-decision.expected_wins,
                                'search_seconds':search_seconds,'optimizer_seconds':decision.seconds,
                                'candidate_count':decision.candidate_count,'seed':seed,'rules':json.dumps(rules.metadata(),sort_keys=True)})
    result=pd.DataFrame(records);result.to_csv(Path(output)/'results/optimization_benchmark.csv',index=False)
    return result


def adaptation_benchmark(rules, rounds=20, budget=8, seed=9201, output='outputs'):
    if rounds<4:
        raise ValueError('Need at least four adaptation rounds')
    records=[]
    for regime in ('stationary','shift'):
        rng=np.random.default_rng(seed)
        profiler=OpponentProfiler(DEFAULT_MIXTURE,smoothing=5.,forgetting=.9)
        profiler.calibrate(rules,seed+1,hands=12)
        for i in range(rounds):
            hands=deal(rng);layouts=enumerate_layouts(hands[0],rules)
            actual='greedy' if regime=='stationary' or i<rounds//2 else 'middle'
            opponents=[arrange(h,actual,rules,rng) for h in hands[1:]]
            strengths=np.array([[rank(row,rules) for row in rows] for rows in opponents])
            # Both decisions precede observing this table's summaries.
            before=profiler.mixture()
            decision_seed=int(rng.integers(0,2**32))
            for policy,mixture in [('fixed',DEFAULT_MIXTURE),('adaptive',before)]:
                decision=optimize(layouts,mixture,np.random.default_rng(decision_seed),budget)
                wins=int((np.array([rank(row,rules) for row in decision.layout])>=strengths).sum())
                records.append({'regime':regime,'round':i,'actual_policy':actual,'policy':policy,
                                'rows_won':wins,'mixture_before':str(mixture),
                                'decision_seconds':decision.seconds,'seed':seed,'rules':json.dumps(rules.metadata(),sort_keys=True)})
            # Only revealed row-strength summaries; never feed hidden hands.
            for summary in strengths:
                profiler.observe(summary,rules)
    result=pd.DataFrame(records);result.to_csv(Path(output)/'results/adaptation.csv',index=False)
    return result
