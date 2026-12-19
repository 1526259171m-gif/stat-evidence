"""Small, explicit estimators. A result is a test plus the matching estimand and diagnostics."""
import itertools, math
import numpy as np
from scipy import stats as st

def check(ok,msg):
    if not ok: raise ValueError(msg)

def tci(est,se,df,alpha):
    half=st.t.isf(alpha/2,df)*se
    return [est-half,est+half]

def boot(arrays,fn,rng,alpha,paired=False,B=2000):
    # Resample complete units. Shared indices preserve pairs and associations.
    draws=[]
    for _ in range(B):
        if paired:
            idx=rng.integers(len(arrays[0]),size=len(arrays[0]))
            sample=[x[idx] for x in arrays]
        else: sample=[rng.choice(a,len(a)) for a in arrays]
        v=fn(*sample)
        if np.isfinite(v): draws.append(v)
    return dict(ci=np.quantile(draws,[alpha/2,1-alpha/2]) if len(draws)>=.95*B else None,
                ci_method='percentile bootstrap',replicates=B,valid=len(draws))

def describe(x,alpha):
    n=len(x)
    if not n: return {'n':0}
    m=x.mean()
    lo,q1,med,q3,hi=np.quantile(x,[0,.25,.5,.75,1])
    iqr=q3-q1
    sd=x.std(ddof=1) if n>1 else None
    d=dict(n=n,mean=m,median=med,sd=sd,var=sd**2 if sd is not None else None,
           min=lo,max=hi,q1=q1,q3=q3,iqr=iqr,mad=np.median(abs(x-med)),
           se=sd/math.sqrt(n) if n>1 else None,fences=[q1-1.5*iqr,q3+1.5*iqr],
           skew=st.skew(x,bias=False) if n>=3 and lo<hi else None,
           excess_kurtosis=st.kurtosis(x,bias=False) if n>=4 and lo<hi else None)
    d['mean_t_ci']=tci(m,d['se'],n-1,alpha) if n>1 and sd>0 else None
    d['shapiro']=None
    if 3<=n<=5000 and lo<hi:
        w,p=st.shapiro(x)
        d['shapiro']=dict(W=w,p=p)
    return d

def flag(x,d):
    if len(x)<4: return np.zeros(len(x),dtype=bool)
    l,u=d['fences']
    return (x<l)|(x>u)

def effect(a,b,paired=False):
    m=a.mean()-b.mean()
    if paired:
        df=len(a)-1
        return m,(a-b).std(ddof=1)/math.sqrt(len(a)),df
    x,y=[v.var(ddof=1)/len(v) for v in (a,b)]
    df=(x+y)**2/(x*x/(len(a)-1)+y*y/(len(b)-1))
    return m,math.sqrt(x+y),df

def contrast(a,b,kind,alpha,rng):
    paired=kind in ('paired','wilcoxon')
    check(min(len(a),len(b))>=2,'Need at least two observations per group')
    check(not paired or len(a)==len(b),'Pair lengths differ')
    if kind=='mannwhitney':
        def cliff(x,y):
            yy=np.sort(y)
            return (np.searchsorted(yy,x).sum()+np.searchsorted(yy,x,'right').sum())/(len(x)*len(y))-1
        u,p=st.mannwhitneyu(a,b,alternative='two-sided',method='auto')
        return dict(test=kind,statistic=u,p=p,df=None,measure='Cliff delta',estimate=cliff(a,b),
                    **boot([a,b],cliff,rng,alpha),null='equal distributions')
    if kind=='wilcoxon':
        diff=a-b
        check(np.any(diff),'No nonzero paired differences')
        w,p=st.wilcoxon(diff,zero_method='wilcox',alternative='two-sided',method='auto')
        ranks=st.rankdata(abs(diff[diff!=0]))
        return dict(test=kind,statistic=w,p=p,df=None,measure='paired median difference',
                    estimate=np.median(diff),rank_biserial=ranks@np.sign(diff[diff!=0])/ranks.sum(),
                    **boot([diff],np.median,rng,alpha),null='symmetric differences about zero')
    check(kind in ('welch','student','paired'),'Invalid mean contrast')
    check((a-b).std()>0 if paired else min(a.std(),b.std())>0,'Zero variance, report descriptive evidence only')
    m,se,df=effect(a,b,paired)
    if paired:
        extra={'cohen_dz':m/(a-b).std(ddof=1)}
    else:
        f=len(a)+len(b)-2
        pooled=math.sqrt(((len(a)-1)*a.var(ddof=1)+(len(b)-1)*b.var(ddof=1))/f)
        d=m/pooled
        extra=dict(cohen_d=d,hedges_g_approx=d*(1-3/(4*f-1)),pooled_sd=pooled)
        if kind=='student':
            se=pooled*math.sqrt(1/len(a)+1/len(b))
            df=f
    def standardized(x,y):
        den=(x-y).std(ddof=1) if paired else math.sqrt(((len(x)-1)*x.var(ddof=1)+(len(y)-1)*y.var(ddof=1))/f)
        return (x.mean()-y.mean())/den if den else np.nan
    extra['standardized']=dict(measure='Cohen dz' if paired else 'Cohen d (pooled SD)',
        estimate=extra['cohen_dz' if paired else 'cohen_d'],**boot([a,b],standardized,rng,alpha,paired))
    t=m/se
    return dict(test=kind,statistic=t,p=2*st.t.sf(abs(t),df),df=df,estimate=m,se=se,
                measure='mean difference',ci=tci(m,se,df,alpha),ci_method='two-sided t',**extra)

def eta(*groups):
    z=np.concatenate(groups)
    total=((z-z.mean())**2).sum()
    return sum(len(a)*(a.mean()-z.mean())**2 for a in groups)/total if total else np.nan

def omnibus(xs,kind,alpha,rng):
    n=np.array(list(map(len,xs)))
    k=len(xs)
    check(k>=3 and min(n)>=2,'Need at least three nonempty groups, n>=2 each')
    check(all(np.ptp(x)>0 for x in xs),'Constant group, omnibus test withheld')
    if kind=='kruskal':
        H,p=st.kruskal(*xs)
        extra={}
        if min(n)<10:
            ranks=st.rankdata(np.concatenate(xs))
            starts=np.r_[0,n.cumsum()[:-1]]
            def criterion(v):
                return (np.add.reduceat(v,starts)**2/n).sum()
            observed=criterion(ranks)
            B=9999
            hits=sum(criterion(rng.permutation(ranks))>=observed-1e-10 for _ in range(B))
            extra=dict(permutation_p=(hits+1)/(B+1),permutations=B)
        return dict(test='kruskal',statistic=H,p=p,df=k-1,measure='rank epsilon squared (H/(N-1))',**extra,
                    estimate=H/(sum(n)-1),**boot(xs,rank_eta,rng,alpha),
                    caution='Chi-square approximation may be poor with small groups')
    if kind=='anova':
        f,p=st.f_oneway(*xs)
        df=[k-1,sum(n)-k]
    else:
        check(kind=='welch_anova','Unknown omnibus method')
        w=n/np.array([v.var(ddof=1) for v in xs])
        m=np.array([v.mean() for v in xs])
        h=np.sum((1-w/w.sum())**2/(n-1))
        f=(w@(m-np.average(m,weights=w))**2)/(k-1)/(1+2*(k-2)*h/(k*k-1))
        df=[k-1,(k*k-1)/(3*h)]
        p=st.f.sf(f,*df)
    return dict(test=kind,statistic=f,p=p,df=df,measure='sample eta squared (unweighted observations)',
                estimate=eta(*xs),**boot(xs,eta,rng,alpha))

def rank_eta(*xs):
    ranks=st.rankdata(np.concatenate(xs))
    return eta(*np.split(ranks,np.cumsum(list(map(len,xs)))[:-1]))

def association(x,y,kind,alpha,rng):
    check(len(x)>=4 and min(np.ptp(x),np.ptp(y))>0,'Correlation needs n>=4 and varying inputs')
    if kind=='pearson':
        r,p=st.pearsonr(x,y)
        interval=np.tanh(np.arctanh(r)+np.array([-1,1])*st.norm.isf(alpha/2)/math.sqrt(len(x)-3)) if abs(r)<1 else [r,r]
        ci=dict(ci=interval,ci_method='Fisher z')
    else:
        def rho(a,b):
            if min(np.ptp(a),np.ptp(b))==0: return np.nan
            return np.corrcoef(st.rankdata(a),st.rankdata(b))[0,1]
        r,p=st.spearmanr(x,y)
        ci=boot([x,y],rho,rng,alpha,True)
        if len(x)<30:
            a,b=st.rankdata(x),st.rankdata(y)
            a-=a.mean(); b-=b.mean()
            B=9999
            count=sum(abs(a@rng.permutation(b))>=abs(a@b)-1e-12 for _ in range(B))
            ci.update(asymptotic_p=p,permutations=B)
            p=(count+1)/(B+1)
    return dict(test=kind,statistic=r,df=len(x)-2 if kind=='pearson' else None,p=p,
                measure=kind+' correlation',estimate=r,**ci)

def contingency(x,y,rng=None,alpha=.05):
    lx,ix=np.unique(x,return_inverse=True)
    ly,iy=np.unique(y,return_inverse=True)
    check(min(len(lx),len(ly))>=2,'Empty category margin')
    a=np.zeros((len(lx),len(ly)),int)
    np.add.at(a,(ix,iy),1)
    chi,p,df,e=st.chi2_contingency(a,correction=False)
    info=dict(counts=a,expected=e,rows=lx.tolist(),columns=ly.tolist(),chi2=chi,
              row_prop=a/a.sum(1)[:,None],column_prop=a/a.sum(0),
              cramers_v=math.sqrt(chi/a.sum()/(min(a.shape)-1)))
    def cramers(i,j):
        cells=np.bincount(i*a.shape[1]+j,minlength=a.size).reshape(a.shape)
        expected=np.outer(cells.sum(1),cells.sum(0))/len(i)
        if not expected.min(): return np.nan
        return math.sqrt((((cells-expected)**2)/expected).sum()/len(i)/(min(a.shape)-1))
    info.update(boot([ix,iy],cramers,rng if rng is not None else np.random.default_rng(0),alpha,True))
    if a.shape==(2,2):
        odds,prob=st.fisher_exact(a)
        return dict(test='fisher',statistic=odds if np.isfinite(odds) else None,p=prob,df=None,
                    measure='Cramer V',estimate=info['cramers_v'],**info)
    check(e.min()>=1 and (e<5).mean()<=.2,'Sparse table, use conditional simulation')
    return dict(test='chi2',statistic=chi,p=p,df=df,measure='Cramer V',estimate=info['cramers_v'],**info)

def adjust(results,method):
    # Use all planned hypotheses for m, including unavailable contrasts.
    v=np.array([r['p'] if r.get('p') is not None else 1. for r in results])
    order=np.argsort(v)
    m=len(v)
    if method=='holm': a=np.maximum.accumulate(v[order]*np.arange(m,0,-1))
    elif method=='bh': a=np.minimum.accumulate((v[order]*m/np.arange(1,m+1))[::-1])[::-1]
    elif method=='bonferroni': a=v[order]*m
    elif method=='none' or not m: a=v[order]
    else: raise ValueError('Unknown adjustment')
    for i,value in zip(order,a):
        if results[i].get('p') is not None:
            results[i].update(p_adjusted=min(1.,value),correction=method,family_size=m)
