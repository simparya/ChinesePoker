import json
from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from .metrics import interval, paired_interval


def reports(frame,metadata,counts,output='outputs'):
    root=Path(output);records=[]
    for population in ['all']+sorted(frame.population.unique().tolist()):
        subset=frame if population=='all' else frame[frame.population==population]
        for policy in subset.policy.unique():
            data=subset[subset.policy==policy]
            # Cluster by dealt round across opponent population configurations.
            grouped=data.groupby('deal_id').mean(numeric_only=True)
            ci=interval(grouped.rows_won,(0,9))
            gap=paired_interval(subset,policy) if policy!='mc' else {'mean':0,'low':0,'high':0,'n':len(grouped)}
            records.append({'population':population,'policy':policy,'mean_rows_won':ci['mean'],
                            'ci95_low':ci['low'],'ci95_high':ci['high'],'independent_deals':ci['n'],
                            'front_rate':float(grouped.front_wins.mean()/3),
                            'middle_rate':float(grouped.middle_wins.mean()/3),'back_rate':float(grouped.back_wins.mean()/3),
                            'probability_at_least_five':float(grouped.at_least_five.mean()),
                            'illegal_rate':float(grouped.illegal.mean()),
                            'mean_decision_seconds':float(data.decision_seconds.mean()),
                            'mean_total_decision_seconds':float(data.total_decision_seconds.mean()) if 'total_decision_seconds' in data else None,
                            'mean_mc_se':float(data.optimizer_se.mean()),
                            'paired_gap_vs_mc':gap['mean'],'gap_ci95_low':gap['low'],'gap_ci95_high':gap['high']})
    for record in records:
        subset=frame[frame.policy==record['policy']]
        if record['population']!='all':subset=subset[subset.population==record['population']]
        grouped=subset.groupby('deal_id').mean(numeric_only=True)
        for field,source,scale in (('front_rate','front_wins',3),('middle_rate','middle_wins',3),('back_rate','back_wins',3),('probability_at_least_five','at_least_five',1),('illegal_rate','illegal',1)):
            ci=interval(grouped[source]/scale,(0,1))
            record[field+'_ci95_low']=ci['low'];record[field+'_ci95_high']=ci['high']
    summary=pd.DataFrame(records);summary.to_csv(root/'results/summary.csv',index=False)
    from agents.rule_distiller import features
    def hand_type(text):
        x=features(json.loads(text))
        return 'rank multiplicity >=4' if x[3]>=4 else 'contains trips' if x[1] else 'three or more pairs' if x[0]>=3 else 'other rank pattern'
    labelled=frame.copy();labelled['rank_pattern']=labelled.hand.map(hand_type)
    groups=[]
    for dimension in ('hand_category','rank_pattern'):
        worst=labelled.groupby(['policy',dimension]).agg(samples=('deal_id','nunique'),
                  mean_rows_won=('rows_won','mean'),mean_seconds=('decision_seconds','mean')).reset_index()
        worst=worst.rename(columns={dimension:'category'});worst['dimension']=dimension;groups.append(worst)
    pd.concat(groups).sort_values(['policy','mean_rows_won']).to_csv(root/'results/hand_categories.csv',index=False)
    overall=summary[summary.population=='all'].copy()
    reference=float(overall[overall.policy=='mc'].mean_rows_won.iloc[0])
    overall['relative_to_mc']=overall.mean_rows_won/reference if reference else np.nan
    overall.to_csv(root/'results/policy_comparison.csv',index=False)
    fig,ax=plt.subplots(figsize=(10,5))
    ax.errorbar(overall.policy,overall.mean_rows_won,
                yerr=[overall.mean_rows_won-overall.ci95_low,overall.ci95_high-overall.mean_rows_won],fmt='o',capsize=4)
    ax.set(ylabel='Dealer rows won out of nine (95% CI)',ylim=(0,9),title='Held-out, paired dealer comparison')
    ax.tick_params(axis='x',rotation=35);fig.tight_layout();fig.savefig(root/'results/performance.png');plt.close(fig)
    lines=['# Two-deck Chinese Poker MVP validation','',
           '## Scope and assumptions','','```json',json.dumps(metadata,indent=2),'```','',
           'This report contains measured results, not a claim of optimality. The Monte Carlo dealer searches every legal physical partition on a finite scenario sample. It is not a proven optimal policy against unknown opponents.',
           'All policy comparisons use identical held-out dealer and opponent hands/layouts within each population. Training hands are excluded explicitly. Optimization scenarios are freshly sampled and do not include evaluation outcomes.',
           'Intervals use dealt rounds as the independent sampling unit. Results across populations in the same round are averaged before computing the overall interval. Student-t intervals can be unreliable with small samples; this run is an MVP pilot, not competition certification.', '',
           '## Held-out policy comparison','','```text\n'+overall[['policy','mean_rows_won','ci95_low','ci95_high','relative_to_mc','paired_gap_vs_mc','mean_decision_seconds','illegal_rate']].round(4).to_string(index=False)+'\n```','',
           'The fixed balanced heuristic is a strong baseline in this pilot; the learned trees have not demonstrated an improvement over it. The reference MC dealer is supplied the generating policy mixture for each test population, while distilled models remain frozen.',
           'Relative performance is the ratio of measured mean scores, not an independent guarantee. Paired gaps are realized MC-minus-policy differences on held-out tables and can be negative. MC SE measures within-decision scenario variability, not uncertainty after selecting the best of many candidates.',
           'Decision times above exclude shared exhaustive enumeration. Recipe policies still enumerate legal layouts to select exact cards, so they are faster than MC but are not yet a validated quick manual procedure.', '',
           '## Rules and complexity','',str(counts),'',
           'The simple/balanced/advanced decision trees are complexity caps of 6/12/20 leaves. Actual leaves depend on training data; more rules do not inherently improve held-out performance. Each leaf specifies a deterministic physical-card selection recipe. Rules return legal layouts by selecting only from the exhaustive legal set. Configurations with no legal layout raise an explicit error.',
           'The threshold baseline and greedy decision list are evaluated alongside the three trees. These lightweight allocation recipes may leave a material gap to MC. Do not describe them as optimal or nearly optimal unless the confidence intervals and practical effect sizes support that conclusion.', '',
           '## Additional experiments','',
           '`optimization_benchmark.csv` compares full/pruned search on identical scenarios and then independent scenario samples. Same-scenario pruning regret is measured exactly relative to that sample, not the true unknown expectation.',
           '`adaptation.csv` compares smoothed partial-observation profiling with a fixed policy mixture in stationary and shifted environments. Calibration uses independent simulated hands; real full hands are never assumed observable. The histogram model uses conditional independence across row categories and is intentionally approximate.',
           '`hand_categories.csv` reports duplicate-heavy (>=2 repeated face copies), duplicate, and no-duplicate subgroups. Rank-multiplicity subgroups are included as well. Sparse subgroups require more data.', '',
           '## Limitations and follow-up','',
           '- Five-of-a-kind, duplicate-face and equal-row conventions remain unconfirmed. Results apply only to the recorded settings.',
           '- Opponent MC uses a smaller configurable budget and a pruned candidate set. Population transfer does not prove robustness to arbitrary human strategies.',
           '- Human games are local qualitative logs and are excluded from formal evaluation.',
           '- Statistical SE and intervals do not account for population misspecification or rule tuning after inspecting the test set.',
           '- Manual rule execution still involves searching legal combinations; the ultimate rapid human ruleset objective is not yet established.',
           '- Run the larger commands in README before judging competition readiness.']
    (root/'results/report.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    return summary
