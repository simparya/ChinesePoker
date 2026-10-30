import numpy as np
from scipy.stats import t


def interval(values, bounds=None):
    values=np.asarray(values,dtype=float)
    n=len(values);mean=float(values.mean()) if n else None
    if n<2:
        return {'mean':mean,'low':None,'high':None,'n':n}
    margin=float(t.ppf(.975,n-1)*values.std(ddof=1)/np.sqrt(n))
    low,high=mean-margin,mean+margin
    if bounds:
        low=max(bounds[0],low);high=min(bounds[1],high)
    return {'mean':mean,'low':low,'high':high,'n':n}


def paired_interval(frame,policy,reference='mc'):
    subset=frame[frame.policy.isin([policy,reference])]
    wide=subset.pivot(index=['deal_id','population'],columns='policy',values='rows_won')
    differences=(wide[reference]-wide[policy]).groupby('deal_id').mean()
    return interval(differences)
