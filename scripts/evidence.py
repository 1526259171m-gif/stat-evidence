"""Create the review tables from the actual retained records. No imputation."""
from collections import Counter,defaultdict
import json
import numpy as np
from source import dump,table
from infer import describe,flag

def profile(rows,p,out,audit):
    groups=p.get('profile_by',[])
    if isinstance(groups,str): groups=[groups]
    blocks=[(None,None,rows)]
    for g in groups:
        strata=defaultdict(list)
        for row in rows: strata[row[g]].append(row)
        if len(strata)>60: raise ValueError('profile_by exceeds 60 levels, choose a lower-cardinality grouping')
        blocks.extend((g,label,rr) for label,rr in strata.items())
    overview=[]; unusual=[]; counts=[]
    for g,level,rr in blocks:
        for k,spec in p['fields'].items():
            if k==g: continue
            use=[r for r in rr if r[k] is not None]
            vals=[r[k] for r in use]
            typ=spec['type']
            base=dict(group_by=g,level=level,field=k,unit=spec.get('unit'),type=typ,denominator=len(rr),
                      n=len(use),unavailable=len(rr)-len(use),unavailable_fraction=1-len(use)/len(rr),distinct=len(set(vals)))
            if typ=='number' and vals:
                x=np.asarray(vals,float)
                d=describe(x,p.get('alpha',.05))
                bad=flag(x,d)
                ids=[r['_record'] for r,v in zip(use,bad) if v]
                for r,v in zip(use,bad):
                    if v: unusual.append(dict(group_by=g,level=level,field=k,record=r['_record'],value=r[k],
                             low=d['fences'][0],high=d['fences'][1],unit=spec['unit'],action='retain'))
                base.update(d,flag_count=len(ids),flag_records=ids)
            if typ=='date' and vals: base.update(min=min(vals),max=max(vals))
            if typ=='category':
                freq=Counter(vals)
                for category in spec.get('levels',list(freq)):
                    counts.append(dict(group_by=g,level=level,field=k,category=category,count=freq[category],
                                       denominator=len(use),proportion=freq[category]/len(use) if use else None))
            overview.append(base)
    numeric='mean sd var se median q1 q3 iqr mad min max skew excess_kurtosis mean_t_ci fences flag_count flag_records shapiro'.split()
    fields='group_by level field type unit denominator n unavailable unavailable_fraction distinct'.split()+numeric
    def flatten(row):
        return {k:json.dumps(v,ensure_ascii=False,default=lambda x:x.tolist()) if isinstance(v,(list,dict,tuple)) else v for k,v in row.items()}
    table(out/'descriptives.csv',[flatten(r) for r in overview],fields)
    table(out/'outliers.csv',unusual,'group_by level field record value low high unit action'.split())
    table(out/'frequencies.csv',counts,'group_by level field category count denominator proportion'.split())
    data_quality=[]
    for k,spec in p['fields'].items():
        tally=audit['field_counts'][k]
        n=audit['n_input']
        miss=sum(tally.get(x,0) for x in ('missing','null'))
        pending=tally.get('unit_unresolved',0)
        invalid=n-miss-tally.get('ok',0)-pending
        data_quality.append(dict(field=k,raw_n=n,missing=miss,missing_rate=miss/n,invalid=invalid,invalid_rate=invalid/n,
                       valid=tally.get('ok',0),unit_unresolved=pending,status_counts=json.dumps(tally),rule=json.dumps(spec,ensure_ascii=False)))
    table(out/'quality.csv',data_quality)
    return dict(raw_fields=data_quality,descriptives=overview,frequencies=counts)

def make_brief(r,p,out,stats,mirror):
    checks={}
    diagnostics=[]
    for i,a in enumerate(r['analyses']):
        keys=('id','status','error','y','unit','n_eligible','n_used','order','family','method','selected',
              'rationale','missing','levene_median','figure','alerts','tests','pairwise','conflict_records')
        q={k:a[k] for k in keys if k in a}
        q.update(pointer=f'analysis.json#/analyses/{i}',used_by_level=list(map(len,a.get('records',[]))))
        if 'pair_ids' in a: q['n_pairs']=len(a['pair_ids'])
        q['sensitivity']=[dict(rule=s['rule'],n=s['n_remaining'],error=s.get('error'),changes=[
            dict(label=c['label'],estimate=c.get('alternative',{}).get('estimate'),delta=c.get('delta'),
                 direction_flip=c.get('direction_flip'),decision_flip=c.get('decision_flip'),outside_primary_ci=c.get('outside_primary_ci'))
            for c in s.get('comparisons',[])]) for s in a.get('scenarios',[])]
        if 'partition' in a:
            z=a['partition']
            q['strata']={k:v for k,v in z.items() if k!='groups'}
            q['strata']['groups']=[{k:v for k,v in g.items() if k!='records'} for g in z['groups']]
        if 'model' in a:
            m=a['model']
            q['model']={k:m[k] for k in ('n','r2','adjusted_r2','rmse','mae','classical_F','vif','koenker_bp','residual_se')}
            q['model'].update(intercept=a['intercept'],shapiro=m['residuals']['shapiro'],
                              influential=len(m['influential_records']),high_leverage=len(m['high_leverage_records']))
            for t,idx in enumerate(a['records'][0]):
                diagnostics.append(dict(analysis=a['id'],record=idx,**{k:m[k][t] for k in ('fitted','residual','leverage','cooks_D','studentized_internal')},
                     cook_flag=idx in m['influential_records'],leverage_flag=idx in m['high_leverage_records']))
        checks[a['id']]=q
    if diagnostics: table(out/'diagnostics.csv',diagnostics)
    audit=r['audit']
    comp=mirror.get('comparison',{})
    brief=dict(case_id=r['case_id'],status=r['status'],source_ref=p['source_ref'],sha256=r['source']['sha256'],
        independent_unit=p['independent_unit'],seed=r['seed'],alpha=r['alpha'],input_rows=audit['n_input'],retained=audit['n_retained'],
        actions=audit['actions'],duplicate_sets=len(audit['duplicates']),
        exact_extra_rows=audit['exact_extra_rows'],policy=p['duplicates'],database=mirror['status'],
        matched=comp.get('matched'),checks=checks,
        evidence=['quality.csv','outliers.csv','descriptives.csv','frequencies.csv','effects.csv','flow.csv',
                  'reconciliation.json','analysis.json','snapshot.json','report.md','manifest.json'])
    dump(out/'profile.json',stats)
    dump(out/'brief.json',brief)
