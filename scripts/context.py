"""Partition covariance, assess linear fits, and retain the design behind each estimate."""
import numpy as np
from scipy import stats
from infer import check

def fisher(r,n,controls,alpha):
    if r is None or n-controls<=3 or abs(r)>=1: return None
    width=stats.norm.isf(alpha/2)/np.sqrt(n-controls-3)
    return np.tanh(np.arctanh(r)+np.array([-width,width])).tolist()

def components(x,y,alpha):
    dx=x-x.mean()
    dy=y-y.mean()
    xx,xy,yy=dx@dx,dx@dy,dy@dy
    corr=float(np.clip(xy/np.sqrt(xx*yy),-1,1)) if xx>0 and yy>0 and np.ptp(x)>0 and np.ptp(y)>0 else None
    return dict(n=len(x),mx=x.mean(),my=y.mean(),xx=xx,xy=xy,yy=yy,
                r=corr,ci=fisher(corr,len(x),0,alpha),
                slope=xy/xx if xx and np.ptp(x)>0 else None)

def partition(rows,j,alpha,rng):
    """Same complete rows throughout. Within = residual correlation after group dummies."""
    key=j['strata']
    x=np.array([s[j['x']] for s in rows],float)
    y=np.array([s[j['y']] for s in rows],float)
    z=[s[key] for s in rows]
    levels=list(dict.fromkeys(z))
    check(2<=len(levels)<=30,'Specify a pre-existing stratum with 2 to 30 observed levels')
    groups=[]
    subsets=[]
    for label in levels:
        idx=np.array([v==label for v in z])
        subsets.append((x[idx],y[idx]))
        groups.append(dict(level=label,records=[s['_record'] for s,k in zip(rows,idx) if k],
                           **components(x[idx],y[idx],alpha)))
    full=components(x,y,alpha)
    within={k:sum(g[k] for g in groups) for k in ('xx','xy','yy')}
    between=sum(t['n']*(t['mx']-full['mx'])*(t['my']-full['my']) for t in groups)
    check(np.isclose(full['xy'],within['xy']+between,rtol=1e-9,atol=1e-10+1e-12*np.sqrt(full['xx']*full['yy'])),
          'Covariance partition does not balance')
    den=np.sqrt(within['xx']*within['yy'])
    r=float(np.clip(within['xy']/den,-1,1)) if den and all(any(np.ptp(s[i])>0 for s in subsets) for i in [0,1]) else None
    df=len(x)-len(levels)-1
    within.update(r=r,df=df,ci=fisher(r,len(x),len(levels)-1,alpha) if min(g['n'] for g in groups)>=2 else None)
    opposite=r is not None and full['r'] is not None and r*full['r']<0
    unanimous=all(g['r'] is not None and full['r'] is not None and g['r']*full['r']<0 for g in groups)
    def fmt(v): return '无法估计' if v is None else f'{v:.4g}'
    text=(f"{j['x']} 与 {j['y']} 在相同的 {len(x)} 条完整记录中，合并 Pearson r 为 {fmt(full['r'])}。"
          f"按 {key} 分层并扣除各层均值后，残差相关为 {fmt(r)}。")
    if opposite: text+='两者方向相反，合并方向不能代表层内方向。'
    if unanimous: text+='各层的样本相关方向均与合并结果相反。'
    if r is None or min(g['n'] for g in groups)<4: text+='层内变异或部分组的样本量有限，勿作稳定推断。'
    text+='组间均值差会影响合并关联。分层是描述性复核，不能证明混杂机制或因果关系。'
    delta=None
    if r is not None and full['r'] is not None and min(g['n'] for g in groups)>=4:
        delta=gap_ci(subsets,r-full['r'],alpha,rng)
    return dict(field=key,pooled=full,groups=groups,within=within,between_xy=between,
                within_minus_pooled=delta,
                reversal=opposite,all_opposite=unanimous,interpretation=text,
                interval='Pointwise Fisher z under independent observations and common residual correlation. No extra significance tests.')

def gap_ci(subsets,observed,alpha,rng,B=2000):
    """Estimate a difference on shared rows. Resample pairs within fixed strata."""
    draws=[]
    for start in range(0,B,64):
        raw=[]; residual=[]
        for x,y in subsets:
            idx=rng.integers(len(x),size=(min(64,B-start),len(x)))
            m=np.stack([x[idx],y[idx]],axis=1)
            raw.append(m)
            residual.append(m-m.mean(axis=2,keepdims=True))
        def cor(block):
            u=np.concatenate(block,axis=2)
            u-=u.mean(axis=2,keepdims=True)
            sd=np.linalg.norm(u,axis=2)
            with np.errstate(divide='ignore',invalid='ignore'):
                return (u[:,0,:]*u[:,1,:]).sum(1)/sd.prod(1)
        diff=cor(residual)-cor(raw)
        draws.extend(diff[np.isfinite(diff)])
    return dict(estimate=observed,ci=np.quantile(draws,[alpha/2,1-alpha/2]).tolist() if len(draws)>=.95*B else None,
        replicates=B,valid=len(draws),ci_method='Stratified pairs percentile bootstrap, fixed group sizes')

def linear_checks(X,y,res,leverage,names):
    n,k=X.shape
    df=n-k
    sse=res@res
    sst=(y-y.mean())@(y-y.mean())
    mse=sse/df
    explained=max(0.,sst-sse)
    f=explained/(k-1)/mse
    centered=X[:,1:]-X[:,1:].mean(axis=0)
    scaled=centered/np.linalg.norm(centered,axis=0)
    vif={}
    for i,name in enumerate(names):
        z=scaled[:,i]
        others=np.delete(scaled,i,axis=1)
        err=z-others@np.linalg.lstsq(others,z,rcond=None)[0] if others.size else z
        vif[name]=1/(err@err) if err@err>0 else None
    sq=res**2
    d=sq-sq.mean()
    bp=None
    if d@d>0:
        projected=scaled@np.linalg.lstsq(scaled,d,rcond=None)[0]
        lm=n*np.clip(projected@projected/(d@d),0.,1.)
        bp=dict(LM=lm,df=k-1,p=stats.chi2.sf(lm,k-1))
    return dict(classical_F=dict(statistic=f,df=[k-1,df],p=stats.f.sf(f,k-1,df),
                      ss_regression=explained,ss_error=sse,ss_total=sst),
                vif=vif,standardized_condition=np.linalg.cond(scaled),
                koenker_bp=bp,residual_se=np.sqrt(mse),mae=abs(res).mean(),
                leverage=leverage,studentized_internal=res/np.sqrt(mse*(1-leverage)),
                leverage_screen=2*k/n)
