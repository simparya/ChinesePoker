import json
from pathlib import Path
import pandas as pd
from .metrics import interval


def summarize_experiments(output='outputs'):
    root=Path(output)/'results';lines=['# Budget, pruning and adaptation diagnostics','']
    opt=root/'optimization_benchmark.csv'
    if opt.exists():
        frame=pd.read_csv(opt);records=[]
        for (budget,method),subset in frame.groupby(['budget','method']):
            ci=interval(subset.heldout_rows_won,(0,9))
            records.append({'budget':int(budget),'method':method,'mean_rows_won':ci['mean'],
                            'ci_low':ci['low'],'ci_high':ci['high'],'independent_hands':ci['n'],
                            'mean_same_sample_pruning_regret':float(subset.same_scenario_pruning_regret.mean()),
                            'mean_decision_seconds_excluding_simulation':float(subset.optimizer_seconds.mean()),
                            'mean_search_seconds':float(subset.search_seconds.mean())})
        summary=pd.DataFrame(records);summary.to_csv(root/'optimization_summary.csv',index=False)
        lines+=['## Optimization','',summary.to_string(index=False),'',
                'Confidence intervals cluster by dealer hand. Each budget uses a prefix of identical scenario draws; held-out scenarios are shared across budgets and methods. Timings exclude scenario generation because it is shared in this comparison. Pruning overhead may exceed the vectorized full-search cost at this scale. Four benchmark hands provide weak evidence about monotonic budget gains.']
    adaptation=root/'adaptation.csv'
    if adaptation.exists():
        frame=pd.read_csv(adaptation);records=[]
        for regime,subset in frame.groupby('regime'):
            wide=subset.pivot(index='round',columns='policy',values='rows_won')
            # Online rounds are not iid: no ordinary t interval is claimed for adaptation.
            gap=wide.adaptive-wide.fixed
            records.append({'regime':regime,'rounds':len(wide),'fixed_mean':float(wide.fixed.mean()),
                            'adaptive_mean':float(wide.adaptive.mean()),'mean_paired_gain':float(gap.mean())})
        summary=pd.DataFrame(records);summary.to_csv(root/'adaptation_summary.csv',index=False)
        lines+=['## Profiling','',summary.to_string(index=False),'',
                'This is a descriptive single-sequence diagnostic. Consecutive adaptive decisions share history, so rounds are not iid and no iid confidence interval is reported. Multiple independent sequence replications or block-bootstrap inference are needed for a reliable adaptation claim. No improvement is assumed.']
    (root/'diagnostics.md').write_text('\n\n'.join(lines)+'\n',encoding='utf-8')
