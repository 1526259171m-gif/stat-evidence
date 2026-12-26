from collections import Counter
from infer import *
from context import partition,linear_checks
from source import unknown_unit

def regression(data,names,alpha):
    y=data[:,-1]
    X=np.column_stack([np.ones(len(data)),data[:,:-1]])
    n,k=X.shape
    check(n>k+1 and np.ptp(y)>0,'Too few residual df or no response variation')
    b,_,rank,_=np.linalg.lstsq(X,y,rcond=None)
    check(rank==k,'Collinear design')
    res=y-X@b
    df=n-k
    sse=res@res
    check(sse>np.finfo(float).eps*((y-y.mean())@(y-y.mean())),'Perfect fit')
    inv=np.linalg.pinv(X)
    leverage=(X*inv.T).sum(axis=1)
    check(leverage.max()<1-1.e-9,'Unit leverage prevents HC3')
    robust=np.sqrt(((inv*(res/(1-leverage)))**2).sum(axis=1))
    classical=np.sqrt((inv**2).sum(axis=1)*sse/df)
    terms=[]
    for label,v,se,se0 in zip(['intercept']+names,b,robust,classical):
        check(se>0,'Degenerate robust standard error')
        terms.append(dict(test='OLS HC3',measure='slope' if label!='intercept' else 'intercept',
                   parameter=label,estimate=v,se=se,statistic=v/se,p=2*st.t.sf(abs(v/se),df),df=df,
                   ci=tci(v,se,df,alpha),ci_method='HC3 t approximation',classical_se=se0,
                   classical_ci=tci(v,se0,df,alpha),classical_p=2*st.t.sf(abs(v/se0),df)))
    r2=1-sse/((y-y.mean())@(y-y.mean()))
    return terms,dict(r2=r2,adjusted_r2=1-(1-r2)*(n-1)/df,rmse=np.sqrt(sse/n),n=n,
           condition_number=np.linalg.cond(X),max_leverage=leverage.max(),
           residuals=describe(res,alpha),fitted=X@b,residual=res,
           cooks_D=res**2/(k*sse/df)*leverage/(1-leverage)**2,
           **linear_checks(X,y,res,leverage,names))

def analyse(rows,p,j,alpha,rng,out):
    kind=j['method']; y=j['y']; g=j.get('group')
    fields=p['fields']
    paired=kind in ('paired','wilcoxon')
    pair=j.get('pair')
    pred=j.get('predictors',[])
    xy=kind in ('pearson','spearman','categorical')
    check(xy==('x' in j),'Specify x only for correlation or categorical association')
    need=[y]+([g] if g else [])+([pair] if pair else [])+([j['x']] if xy else [])+pred
    if 'strata' in j:
        check(kind=='pearson' and fields[j['strata']]['type'] in ('category','number'),
              'Use strata with Pearson and verified discrete levels')
        need.append(j['strata'])
    if 'cluster' in j:
        check(kind=='ols' and isinstance(j['cluster'],list) and j['cluster'] and len(set(j['cluster']))==len(j['cluster']),
              'cluster requires OLS and distinct cluster fields')
        need.extend(name for name in j['cluster'] if name not in need)
    unresolved=[k for k in need+list(j.get('where',{})) if unknown_unit(fields[k])]
    check(not unresolved,'Resolve units from dictionary before using '+', '.join(unresolved))
    check(len(need)==len(set(need)),'Repeated variable roles')
    check(paired==bool(pair),'Match a paired method to an explicit pair key')
    check(not (g and (xy or pred)),'Use an explicit stratum for a conditional model')
    check(bool(pred)==(kind=='ols'),'OLS needs a predictor list')
    check(bool(g) or kind in ('describe','frequency') or xy or pred,'Group required')
    if kind=='frequency':
        check(fields[y]['type']=='category','Use a validated category as y for frequency')
    elif kind!='categorical':
        for nm in [y]+pred+([j['x']] if xy else []):
            check(fields[nm]['type']=='number','Confirm numeric field and unit for '+nm)
    else:
        check(all(fields[nm]['type']=='category' for nm in need),'Use validated categories')
    check(all(isinstance(v,list) for v in j.get('where',{}).values()),'where values must be arrays')
    check('margin' not in j or j['margin']>=0,'Use a nonnegative relevance threshold')
    subset=[r for r in rows if all(r[k] in levels for k,levels in j.get('where',{}).items())]
    order=j.get('order',list(dict.fromkeys(r[g] for r in subset if r[g] is not None))) if g else ['all']
    check(isinstance(order,list) and order and len(order)==len(set(order)),'Specify unique levels in the intended order')
    subset=[r for r in subset if not g or r[g] is None or r[g] in order]
    check(subset,'No eligible records in stratum')
    out.update(method=kind,y=y,unit=str(fields[y].get('unit','category')),group=g,order=order,
               n_eligible=len(subset),missing={k:sum(r[k] is None for r in subset) for k in need},
               rationale=j['why'],alerts=[],tests=[],summary={},alpha=alpha,
               predictor_units={k:str(fields[k].get('unit','')) for k in pred+([j['x']] if xy else [])})
    alerts=out['alerts']
    if paired:
        check(len(order)==2,'Need exactly two conditions')
        assigned=[(r[pair],r[g]) for r in subset if r[pair] is not None and r[g] is not None]
        repeats=[k for k,v in Counter(assigned).items() if v>1]
        if repeats:
            keys=set(repeats)
            out['conflict_records']=[r['_record'] for r in subset if (r[pair],r[g]) in keys]
            raise ValueError('Repeated subject within condition before outcome filtering. Resolve conflict_records.')
    usable=[r for r in subset if all(r[k] is not None for k in need)]
    groups=[[r for r in usable if not g or r[g]==level] for level in order]
    if paired:
        keys=[{r[pair]:r for r in group} for group in groups]
        matched=[v for v in keys[0] if v in keys[1]]
        out['pair_ids']=matched
        groups=[[d[v] for v in matched] for d in keys]
    retained=[r for grp in groups for r in grp]
    ids={r['_record'] for r in retained}
    out.update(n_used=len(retained),records=[[r['_record'] for r in grp] for grp in groups],
               excluded=[r['_record'] for r in subset if r['_record'] not in ids])
    subset_ids={r['_record'] for r in subset}
    out['filtered_out']=[r['_record'] for r in rows if r['_record'] not in subset_ids]
    out['flow']=[]
    for level in order+([None] if g and out['missing'][g] else []):
        block=[r for r in subset if not g or r[g]==level]
        incomplete=[r['_record'] for r in block if any(r[k] is None for k in need)]
        unmatched=[r['_record'] for r in block if r['_record'] not in ids and all(r[k] is not None for k in need)]
        n=len(block)
        counts={k:sum(r[k] is None for r in block) for k in need}
        out['flow'].append(dict(level=level,eligible=n,missing=counts,
            incomplete=incomplete,unmatched=unmatched,used=n-len(incomplete)-len(unmatched),
            missing_y_fraction=counts[y]/n if n else None))
    frac=1-len(retained)/len(subset)
    if frac>0: alerts.append(f'{frac:.1%} observations incomplete or unmatched. Assess selection bias.')
    if frac>=p.get('loss_warning',.3): alerts.append('High loss. Explain missingness by stratum before interpreting.')
    check(retained,'No complete units')
    if kind in ('categorical','frequency'):
        out['frequencies']=[]
        for label,group in zip(order,groups):
            counts=Counter(r[y] for r in group)
            levels=fields[y].get('levels',list(counts))
            out['frequencies'].extend(dict(group=label,level=v,count=counts[v],denominator=len(group),
                proportion=counts[v]/len(group) if group else None) for v in levels)
        if kind=='frequency': return None
        x_values=[r[j['x']] for r in retained]
        y_values=[r[y] for r in retained]
        out['cross_counts']=[dict(x=x,y=y,n=n) for (x,y),n in Counter(zip(x_values,y_values)).items()]
        result=contingency(x_values,y_values,rng,alpha)
        out['tests']=[result]
        if result['ci'] is None: alerts.append('Cramer V interval withheld. Check sparse margins and valid draws.')
        return ('counts',result['row_prop'],(result['rows'],result['columns']))
    xs=[np.array([r[y] for r in group],float) for group in groups]
    def summarize(name,x,records):
        d=describe(x,alpha)
        bad=flag(x,d)
        d['flag_records']=[rec for rec,b in zip(records,bad) if b]
        if any(bad):
            d['mean_without_flags']=x[~bad].mean() if not all(bad) else None
            alerts.append(str(name)+': IQR flags kept. Compare flagged and unflagged estimates.')
        if len(x)<3 or np.ptp(x)==0: alerts.append(str(name)+': small or constant sample')
        elif len(x)<10: alerts.append(str(name)+': small sample. Normality tests have limited power and intervals may be unstable.')
        if d.get('shapiro') and d['shapiro']['p']<alpha: alerts.append(str(name)+': normality concern. Review Q-Q plot and robust sensitivity.')
        return d
    for label,x,rr in zip(order,xs,out['records']):
        out['summary'][str(label)]=summarize(label,x,rr)
    if xy or pred:
        cols=pred or [j['x']]
        data=np.array([[r[k] for k in cols+[y]] for r in retained],float)
        out['predictors']={nm:summarize(nm,x,out['records'][0]) for nm,x in zip(cols,data.T)}
        if pred:
            terms,model=regression(data,cols,alpha)
            model['influential_records']=[i for i,d in zip(out['records'][0],model['cooks_D']) if d>4/len(data)]
            model['cook_threshold']=4/len(data)
            model['high_leverage_records']=[i for i,h in zip(out['records'][0],model['leverage']) if h>model['leverage_screen']]
            if model['koenker_bp'] and model['koenker_bp']['p']<alpha: alerts.append('Residual variance may vary. HC3 changes uncertainty, not the mean model.')
            if any(v is None or v>5 for v in model['vif'].values()): alerts.append('Inspect correlated predictors and coefficient stability. VIF > 5 is a screen only.')
            if model['residuals']['shapiro'] and model['residuals']['shapiro']['p']<alpha: alerts.append('Review residual Q-Q plot. Normal-error assumption questionable.')
            out.update(tests=terms[1:],intercept=terms[0],model=model)
            if 'cluster' in j:
                from safeguards import cluster_fit
                out['cluster']=cluster_fit(retained,j,data,terms,alpha)
                if out['cluster']['status']!='ok':
                    out['status']='partial'
                    alerts.append(out['cluster']['reason'])
                elif out['cluster']['groups']<30:
                    alerts.append('Few independent clusters. CR1 intervals may undercover. Treat as exploratory.')
            if model['condition_number']>1000: alerts.append('Check scaling and collinearity')
            return ('ols',model['fitted'],model['residual'])
        out['tests']=[association(data[:,0],data[:,1],kind,alpha,rng)]
        if 'strata' in j:
            try:
                out['partition']=partition(retained,j,alpha,rng)
                if out['partition']['within']['r'] is None: raise ValueError('No usable within-stratum variation')
                if out['partition']['reversal']: alerts.append(out['partition']['interpretation'])
            except ValueError as exc:
                alerts.append(str(exc))
                out['status']='partial'
        return ('xy',data[:,0],data[:,1])
    if paired:
        check(len(xs[0])>=1,'No complete pairs')
        out['difference']=summarize('paired differences',xs[0]-xs[1],list(zip(*out['records'])))
    elif len(xs)>1 and min(map(len,xs))>=2 and any(np.ptp(a)>0 for a in xs):
        w,q=st.levene(*xs,center='median')
        if np.isfinite(w): out['levene_median']=dict(statistic=w,p=q,df=[len(xs)-1,len(retained)-len(xs)])
        if q<alpha: alerts.append('Heterogeneous variance. Prefer Welch for mean contrasts.')
    if kind=='describe':
        if not all(map(len,xs)):
            alerts.append('No usable observations for one or more requested levels. Empty groups have no estimate.')
            out['status']='partial'
        return ('groups',xs,order)
    if kind in ('kruskal','auto') and len(xs)>2 and min(map(len,xs))<5 and (kind=='kruskal' or j.get('target')=='distribution'):
        alerts.append('Sparse rank groups. Confirm with permutation inference before drawing conclusions.')
    if kind=='auto':
        check(j.get('target') in ('mean','distribution'),'Specify target mean or distribution')
        kind=(('welch' if len(xs)==2 else 'welch_anova') if j['target']=='mean'
              else ('mannwhitney' if len(xs)==2 else 'kruskal'))
        out['selected']=kind
    if kind in ('welch_anova','anova','kruskal'):
        out['tests']=[omnibus(xs,kind,alpha,rng)]
        if j.get('posthoc',False):
            check(len(xs)<=15,'Preselect contrasts for many levels')
            post=[]
            for i,k in itertools.combinations(range(len(xs)),2):
                try:
                    row=contrast(xs[i],xs[k],'mannwhitney' if kind=='kruskal' else 'welch',alpha,rng)
                except ValueError as e:
                    row={'p':None,'error':str(e)}
                    alerts.append('One planned comparison was unavailable')
                post.append(dict(row,comparison=[order[i],order[k]]))
            adjust(post,j.get('post_adjust','holm'))
            out['pairwise']=post
    else:
        check(len(xs)==2,'Do not pool or silently discard levels for a two-group test')
        row=contrast(*xs,kind,alpha,rng)
        out['tests']=[dict(row,comparison=order)]
        bad=[flag(x,out['summary'][str(label)]) for x,label in zip(xs,order)]
        if paired:
            both=bad[0]|bad[1]|flag(xs[0]-xs[1],out['difference'])
            bad=[both,both]
        if any(map(np.any,bad)):
            shrunk=[x[~b] for x,b in zip(xs,bad)]
            out['sensitivity_only']={'remaining':list(map(len,shrunk)),
                    'mean_difference_without_flags':shrunk[0].mean()-shrunk[1].mean() if min(map(len,shrunk)) else None,
                    'full_mean_difference':xs[0].mean()-xs[1].mean()}
    return ('paired' if paired else 'groups',xs,order)
