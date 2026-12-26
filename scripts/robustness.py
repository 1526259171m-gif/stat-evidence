"""Run declared, non-selective challenges to the fixed primary analysis."""
import hashlib, json, warnings
from collections import defaultdict
from copy import deepcopy
import numpy as np
from analysis import analyse, adjust, tci
from source import table

def stream(seed,name):
    return np.random.default_rng([seed,int.from_bytes(hashlib.sha256(name.encode()).digest()[:4],'big')])

def exclusions(a,exact,scenario):
    groups=a['records']
    if scenario in ('exact','observation'):
        remove=exact.intersection(i for group in groups for i in group)
    elif scenario=='cook':
        remove=set(a.get('model',{}).get('influential_records',[]))
    else:
        remove=set(i for part in ('summary','predictors') for d in a.get(part,{}).values() for i in d['flag_records'])
        for pair in a.get('difference',{}).get('flag_records',[]): remove.update(pair)
    if 'pair_ids' in a:
        for pair in zip(*groups):
            if remove.intersection(pair): remove.update(pair)
    return remove

def derived(t,alpha):
    if t.get('error'): return
    if t['measure'] in ('mean difference','slope') and t['family_size']>1:
        t['bonferroni_ci']=tci(t['estimate'],t['se'],t['df'],alpha/t['family_size'])

def changes(t,u,alpha):
    label=t.get('comparison',t.get('parameter',t['measure']))
    if u.get('error'): return dict(label=label,error=u['error'])
    assert t.get('comparison')==u.get('comparison') and t.get('parameter')==u.get('parameter')
    def values(v):
        return {k:v[k] for k in ('estimate','ci','p','p_adjusted','family_size')}
    q0,q1=t['p_adjusted'],u['p_adjusted']
    ci=t.get('ci')
    outside=None if ci is None else bool(u['estimate']<ci[0] or u['estimate']>ci[1])
    return dict(label=label,measure=t['measure'],base=values(t),alternative=values(u),outside_primary_ci=outside,
                delta=u['estimate']-t['estimate'],direction_flip=bool(t['estimate']*u['estimate']<0),
                decision_flip=bool((q0<=alpha)!=(q1<=alpha)))

def evaluate(rows,raw,p,r):
    seen=set()
    exact=set()
    for rec in rows:
        i=rec['_record']
        key=tuple(raw[i-1].values())
        if key in seen: exact.add(i)
        seen.add(key)
    alpha=r['alpha']
    jobs=list(zip(p['analyses'],r['analyses']))
    for _,a in jobs:
        for t in a['tests']+a.get('pairwise',[]): derived(t,alpha)
        a['scenarios']=[]
    if p.get('sensitivity',True) is False:
        r['sensitivity']='disabled by plan'
        return
    r['sensitivity']='Full raw duplicates, IQR flags, Cook distance and (if specified) observation fields separately. Primary sample and hypothesis families fixed.'
    repeated={i for group in r['audit'].get('observation_sets',[]) for i in group[1:]}
    for scenario in ('exact','iqr','cook','observation'):
        if scenario=='observation' and not repeated: continue
        families=defaultdict(list)
        fitted=[]
        for j,a in jobs:
            family=families[a['family']]
            if 'error' in a:
                if j['method'] not in ('describe','frequency'):
                    family.extend({'p':None} for _ in range(max(1,len(j.get('predictors',[])))))
                continue
            remove=exclusions(a,repeated if scenario=='observation' else exact,scenario)
            if not remove or j['method']=='frequency':
                b=dict(tests=deepcopy(a['tests']))
                family.extend(b['tests'])
                if b['tests']: fitted.append((a,b,None))
                continue
            info=dict(rule=scenario,removed=sorted(remove),n_full=a['n_used'],n_remaining=a['n_used']-len(remove))
            a['scenarios'].append(info)
            b={}
            try:
                options=dict(j,order=a['order'])
                with warnings.catch_warnings(record=True) as observed:
                    warnings.simplefilter('always',RuntimeWarning)
                    analyse([x for x in rows if x['_record'] not in remove],p,options,alpha,stream(r['seed'],j['id']),b)
                    info['warnings']=sorted(set(str(w.message) for w in observed if issubclass(w.category,RuntimeWarning)))
                if b['n_used']!=info['n_remaining'] or len(b['tests'])!=len(a['tests']):
                    raise ValueError('Population or hypothesis count changed unexpectedly')
                json.dumps(b,allow_nan=False,default=lambda x:x.tolist())
                info['alerts']=b['alerts']
                info['range_changes']={}
                for key,vals in a.get('predictors',{}).items():
                    alt=b['predictors'][key]
                    if [vals['min'],vals['max']]!=[alt['min'],alt['max']]:
                        info['range_changes'][key]=dict(primary=[vals['min'],vals['max']],alternative=[alt['min'],alt['max']])
                if 'partition' in a and 'partition' in b:
                    info['strata']={k:b['partition'][k] for k in ('within','within_minus_pooled','reversal')}
                family.extend(b['tests'])
                fitted.append((a,b,info))
            except Exception as e:
                info['error']=type(e).__name__+': '+str(e)
                family.extend({'p':None} for _ in a['tests'])
                a['alerts'].append('Sensitivity unavailable for '+scenario+'. Inspect scenarios before inference.')
        for tests in families.values():
            if tests: adjust(tests,p.get('adjust','holm'))
        for a,b,info in fitted:
            if info is None:
                if all(t['p_adjusted']==u['p_adjusted'] for t,u in zip(a['tests'],b['tests'])): continue
                info=dict(rule=scenario,removed=[],n_full=a['n_used'],n_remaining=a['n_used'],family_only=True)
                a['scenarios'].append(info)
            info['comparisons']=[changes(t,u,alpha) for part in ('tests','pairwise')
                   for t,u in zip(a.get(part,[]),b.get(part,[])) if not t.get('error')]
            if not a['tests']:
                info['means']=[dict(label=g,full=d.get('mean'),alternative=b['summary'][g].get('mean'))
                               for g,d in a['summary'].items()]
            if any(item.get('decision_flip') or item.get('direction_flip') for item in info['comparisons']):
                a['alerts'].append('Conclusion sensitive to '+info['rule']+'. Retain the planned estimate and report both fits.')
            if any(item.get('outside_primary_ci') for item in info['comparisons']):
                a['alerts'].append('Effect size needs review under '+info['rule']+'. Check changes in covariate ranges and sample composition.')

def export(out,r):
    flow=[]
    effects=[]
    def cell(v):
        return json.dumps(v,ensure_ascii=False,allow_nan=False,default=lambda x:x.tolist())
    for a in r['analyses']:
        for d in a.get('flow',[]):
            flow.append(dict(analysis=a['id'],level=cell(d['level']),eligible=d['eligible'],
                missing_y=d['missing'][a['y']],missing_y_fraction=d['missing_y_fraction'],
                incomplete=len(d['incomplete']),unmatched=len(d['unmatched']),used=d['used']))
        for part in ('tests','pairwise'):
            for i,t in enumerate(a.get(part,[])):
                if t.get('error'): continue
                param=t.get('parameter')
                unit=a['unit'] if t['measure'] in ('mean difference','paired median difference','slope') else '1'
                if param: unit+=' / '+a['predictor_units'][param]
                labels=t.get('comparison',a['order'])
                counts={str(l):len(grp) for l,grp in zip(a['order'],a['records']) if l in labels}
                effects.append(dict(analysis=a['id'],path=f"{part}/{i}",target=cell(param or labels),
                    group_sizes=cell(counts),test=t['test'],measure=t['measure'],estimate=t['estimate'],unit=unit,
                    ci=cell(t['ci']),ci_method=t.get('ci_method'),confidence=1-r['alpha'],
                    statistic=t['statistic'],df=cell(t['df']),p=t['p'],p_adjusted=t['p_adjusted'],
                    adjustment=t['correction'],family_size=t['family_size'],bonferroni_ci=cell(t.get('bonferroni_ci'))))
    table(out/'flow.csv',flow,'analysis level eligible missing_y missing_y_fraction incomplete unmatched used'.split())
    table(out/'effects.csv',effects,('analysis path target group_sizes test measure estimate unit ci ci_method confidence '
          'statistic df p p_adjusted adjustment family_size bonferroni_ci').split())
