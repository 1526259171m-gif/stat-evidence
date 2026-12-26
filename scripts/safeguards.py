"""Sensitivity to repeated experimental units, tail observations and missing outcomes."""
from collections import Counter
import numpy as np
from scipy import stats
from infer import tci,adjust

def cluster_fit(rows,j,data,terms,alpha):
    labels=[tuple(row[k] for k in j['cluster']) for row in rows]
    groups=Counter(labels)
    G=len(groups)
    n=len(rows)
    X=np.column_stack([np.ones(n),data[:,:-1]])
    k=X.shape[1]
    info=dict(fields=j['cluster'],groups=G,rows=n,largest=max(groups.values()),
              repeated_groups=sum(v>1 for v in groups.values()),df=G-1,
              assumption='Independent clusters, arbitrary correlation within each. Same complete cases and OLS coefficients.')
    if G<=k or G==n:
        return dict(info,status='unavailable',reason='Need repeated units and more independent groups than coefficients to report CR1.')
    residual=data[:,-1]-X@np.array([t['estimate'] for t in terms])
    contributions=np.linalg.pinv(X).T*residual[:,None]
    cluster_sum=np.zeros((G,k))
    order={key:i for i,key in enumerate(groups)}
    np.add.at(cluster_sum,[order[z] for z in labels],contributions)
    multiplier=G/(G-1)*(n-1)/(n-k)
    ses=np.sqrt((cluster_sum**2).sum(0)*multiplier)
    if not np.all(np.isfinite(ses)) or min(ses)<=0:
        return dict(info,status='unavailable',reason='Degenerate cluster covariance. Retain design and review the grouping.')
    comparisons=[]
    for t,se in zip(terms[1:],ses[1:]):
        v=t['estimate']
        comparisons.append(dict(parameter=t['parameter'],estimate=v,hc3_se=t['se'],se=se,ratio=se/t['se'],
            statistic=v/se,p=2*stats.t.sf(abs(v/se),G-1),ci=tci(v,se,G-1,alpha)))
    adjust(comparisons,'holm')
    return dict(info,status='ok',correction_factor=multiplier,slopes=comparisons,
                family='Sensitivity only. Holm for slopes within this model. Pointwise CR1 t intervals.')

def missing_bounds(a,j,index,p):
    if j['method'] not in ('auto','welch','student') or len(a['order'])!=2 or not a['tests'] or a['tests'][0]['measure']!='mean difference':
        return None
    spec=p['fields'][j['y']]
    if not ('min' in spec and 'max' in spec and spec.get('bounds_ref')): return None
    lo,hi=spec['min'],spec['max']
    if not np.isfinite([lo,hi]).all() or lo>=hi: raise ValueError('Check bounds and their units')
    if not sum(g['missing'][a['y']] for g in a['flow'][:2]): return None
    intervals=[]
    for g,ids in zip(a['flow'],a['records']):
        m=g['missing'][a['y']]
        n=g['eligible']
        if n!=m+len(ids) or not n: return None
        total=sum(index[i][a['y']] for i in ids)
        intervals.append([(total+m*b)/n for b in (lo,hi)])
    low,high=intervals[0][0]-intervals[1][1],intervals[0][1]-intervals[1][0]
    return dict(bounds=[lo,hi],source=spec['bounds_ref'],group_means=intervals,difference=[low,high],
                complete_estimate=a['tests'][0]['estimate'],allows_zero=low<=0<=high,
                missing_group=a['missing'][j['group']],scope='Known groups after key review, all unavailable outcomes in declared bounds. Identification range only, not a confidence interval.')

def trimmed(t,a,index,alpha):
    if t.get('test') not in ('student','welch'): return None
    arrays=[np.array([index[i][a['y']] for i in a['records'][a['order'].index(label)]]) for label in t['comparison']]
    if min(map(len,arrays))<10: return None
    means=[]; variances=[]; sizes=[]
    for v in arrays:
        v=np.sort(v)
        cut=len(v)//5
        h=len(v)-2*cut
        means.append(v[cut:-cut].mean())
        sizes.append(h)
        winsor=np.clip(v,v[cut],v[-cut-1])
        variances.append(((winsor-winsor.mean())**2).sum()/(h*(h-1)))
    if min(variances)<=0: return None
    estimate=means[0]-means[1]
    se=np.sqrt(sum(variances))
    df=sum(variances)**2/sum(v*v/(h-1) for v,h in zip(variances,sizes))
    return dict(comparison=t['comparison'],estimate=estimate,retained=sizes,df=df,statistic=estimate/se,
                ci=tci(estimate,se,df,alpha),p=2*stats.t.sf(abs(estimate/se),df),primary=t['estimate'],
                opposite=bool(estimate*t['estimate']<0))

def assess(r,p,rows):
    index={row['_record']:row for row in rows}
    for j,a in zip(p['analyses'],r['analyses']):
        if 'error' in a: continue
        sensitivity=missing_bounds(a,j,index,p)
        if sensitivity: a['missing_bounds']=sensitivity
        if j.get('trim_check'):
            tests=a.get('pairwise') or a['tests']
            alternatives=[trimmed(t,a,index,r['alpha']) or dict(p=None,comparison=t.get('comparison'),reason='Requires an independent mean contrast, n≥10 per group and positive Winsorized variances') for t in tests]
            adjust(alternatives,'holm')
            a['trimmed_20pct']=alternatives
            if any(t['p'] is None for t in alternatives):
                a['alerts'].append('Some planned trimmed estimates unavailable. See trimmed_20pct.')
                a['status']='partial'

def crosscheck(r,p,index):
    for j,a in zip(p['analyses'],r['analyses']):
        if 'error' in a: continue
        for t in a.get('trimmed_20pct',[]):
            if t['p'] is None: continue
            vals=[[index[i][j['y']] for i in a['records'][a['order'].index(g)]] for g in t['comparison']]
            ref=stats.ttest_ind(*vals,trim=.2,equal_var=False)
            np.testing.assert_allclose([t['statistic'],t['df'],t['p'],*t['ci']],
                [ref.statistic,ref.df,ref.pvalue,*ref.confidence_interval(confidence_level=1-r['alpha'])],rtol=1e-8,atol=1e-12)
        if a.get('missing_bounds'):
            z=a['missing_bounds']
            for pair,target in zip([z['bounds'],z['bounds'][::-1]],z['difference']):
                means=[]
                for d,ids,limit in zip(a['flow'],a['records'],pair):
                    observed=[index[i][a['y']] for i in ids]
                    means.append(np.mean(observed+[limit]*len(d['incomplete'])))
                np.testing.assert_allclose(target,means[0]-means[1],atol=1e-10)
        c=a.get('cluster')
        if not c or c['status']!='ok': continue
        rows=[index[i] for i in a['records'][0]]
        X=np.array([[1]+[v[k] for k in j['predictors']] for v in rows])
        y=np.array([v[j['y']] for v in rows])
        Q,R=np.linalg.qr(X,mode='reduced')
        residual=y-Q@(Q.T@y)
        keys=[tuple(v[k] for k in c['fields']) for v in rows]
        scores={}
        for label,row,e in zip(keys,Q,residual):
            scores[label]=scores.get(label,0)+row*e
        n,k=X.shape
        G=len(scores)
        grouped=np.stack(list(scores.values()))
        inv=np.linalg.inv(R)
        vcov=inv@grouped.T@grouped@inv.T*G*(n-1)/((G-1)*(n-k))
        np.testing.assert_allclose([t['se'] for t in c['slopes']],np.sqrt(np.diag(vcov))[1:],rtol=1e-7,atol=1e-10)
