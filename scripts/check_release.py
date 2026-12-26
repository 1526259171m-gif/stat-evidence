"""Synthetic acceptance checks for the plan, failures, estimation and final contract."""
import json, subprocess, sys, tempfile, csv, math
from pathlib import Path
import numpy as np
from scipy import stats
from source import dump,read,digest
from verify import verify
from deliver import project,deliver
from contract import normalize,scaffold,check_document
from run import run

def suite(d):
    here=Path(__file__).resolve().parent
    ex=here.parent/'examples'
    plan=read(ex/'plan.json')
    src=ex/'synthetic.csv'
    case=read(ex/'case.json')
    counts=[]
    def check(name,v):
        if not v: raise AssertionError(name)
        counts.append(name)
    def rejects(name,fn):
        try: fn()
        except (ValueError,TypeError,KeyError):counts.append(name)
        else:raise AssertionError(name)
    def script(name,*args,rc=0):
        ret=subprocess.run([sys.executable,'-B',str(here/name),*map(str,args)],capture_output=True,encoding='utf8',cwd=d)
        if ret.returncode!=rc:raise RuntimeError(ret.stderr+ret.stdout)
    def execute(name,p,src=src,rc=0):
        dump(d/'p.json',p)
        actual=run(src,d/'p.json',d/name)
        if actual!=rc:raise RuntimeError((name,actual))
        return verify(d/name)
    script('prepare.py',ex/'case.json',src,d/'prep')
    check('inventory includes all rows',read(d/'prep/inventory.json')['source']['n']==18)
    check('no guessed unit',read(d/'prep/plan.draft.json')['fields']['baseline']['unit']=='?')
    check('review mixed types',read(d/'prep/plan.draft.json')['fields']['reading']['type']=='review')
    draft=read(d/'prep/bindings.draft.json')
    rejects('unresolved binding rejected',lambda:project(draft['template'],dict(case=case)))
    extra=dict(case,output_contract={'fields':[dict(name='review',type='string',required=True)]})
    rejects('list of named fields',lambda:check_document(extra,dict(case_id=case['case_id']),d))
    nested=dict(case,output_contract={'fields':{'summary':dict(type='object',fields=['date','median'])}})
    rejects('nested missing field',lambda:check_document(nested,dict(case_id=case['case_id'],summary=dict(date='2020')),d))
    rejects('missing attachment',lambda:check_document(extra,dict(case_id=case['case_id'],review='no-file.csv'),d,['/review']))
    rejects('nonfinite result',lambda:check_document(extra,dict(case_id=case['case_id'],review='ok',test=float('inf')),d))
    plan.update(plot=False,analyses=plan['analyses'][:1])
    dump(d/'plan.json',plan)
    script('case.py',ex/'case.json',src,d/'plan.json',d/'pending',rc=2)
    check('no binding means partial',read(d/'pending/review.json')['status']=='partial' and not (d/'pending/result.json').exists())
    check('nested map draft',read(d/'pending/binding.draft.json')['template']['primary']['n']['$need']=='/primary/n')
    dest=d/'pending/result.json'
    deliver(ex/'case.json',d/'pending/run',ex/'bindings.json',dest,True)
    check('recover after binding',read(dest)['primary']['n']==10 and read(d/'pending/review.json')['status']=='ok')
    edited=read(dest)
    edited['primary']['p']=.99
    dump(dest,edited)
    rejects('edited p rejected',lambda:deliver(ex/'case.json',d/'pending/run',ex/'bindings.json',dest))
    unresolved=dict(plan['fields'],baseline={'type':'number','unit':'?'})
    p=dict(plan,fields=unresolved,analyses=plan['analyses']+[dict(id='pending',method='describe',y='baseline',why='missing unit')])
    unknown=execute('unknown',p,rc=2)
    check('isolate unconfirmed units',unknown['analyses'][0]['tests'][0]['estimate']==3 and unknown['analyses'][1]['status']=='partial')
    check('unknown is not missing',unknown['audit']['field_counts']['baseline']=={'unit_unresolved':18})
    bounded=dict(plan['fields'],reading=dict(plan['fields']['reading'],max=24,bounds_ref='Synthetic range for test only'))
    bounds=execute('bounded',dict(plan,fields=bounded))['analyses'][0]['missing_bounds']
    check('worst case sign not guaranteed',np.allclose(bounds['difference'],[-1.5,6.5],rtol=0,atol=1e-12) and bounds['allows_zero'])
    with src.open(encoding='utf8') as f:data=list(csv.DictReader(f))
    alt=d/'auto_id.csv'
    with alt.open('w',newline='',encoding='utf8') as f:
        writer=csv.DictWriter(f,fieldnames=['row_id']+list(data[0]))
        writer.writeheader()
        writer.writerows(dict(row_id=i,**r) for i,r in enumerate(data,1))
    p=dict(plan,key=['row_id'],fields=dict(plan['fields'],row_id=dict(type='id')),duplicates='keep',observation_fields=list(data[0]))
    rr=execute('surrogate',p,alt)
    check('surrogate masks exact equality',rr['audit']['exact_extra_rows']==0 and rr['audit']['observation_sets']==[[5,6]])
    a=rr['analyses'][0]
    alternative=next(v for v in a['scenarios'] if v['rule']=='observation')
    check('repeat candidate kept',a['n_used']==11 and alternative['removed']==[6])
    check('identity sensitivity',alternative['comparisons'][0]['alternative']['estimate']==3)
    rng=np.random.default_rng(4242)
    x=rng.normal(size=120)
    batch=np.repeat(np.arange(40),3)
    y=.3*x+rng.normal(size=40)[batch]+.16*rng.normal(size=120)
    group=np.where(batch<20,'A','B')
    y[1]+=14
    sample=d/'example.csv'
    with sample.open('w',newline='',encoding='utf8') as f:
        w=csv.writer(f)
        w.writerow(['x','y','batch','arm'])
        w.writerows(zip(x,y,batch,group))
    p=dict(plan,key=[],duplicates='keep',fields=dict(x=dict(type='number',unit='cm'),y=dict(type='number',unit='g'),
        batch=dict(type='id'),arm=dict(type='category')),
        analyses=[dict(id='fit',method='ols',y='y',predictors=['x'],cluster=['batch'],why='Synthetic batch effects'),
                  dict(id='compare',method='welch',y='y',group='arm',order=['A','B'],trim_check=True,why='Check tail dependence')])
    fit,contrast=execute('model',p,sample)['analyses']
    c=fit['cluster']
    ref=stats.linregress(x,y)
    residual=y-ref.intercept-ref.slope*x
    squares=np.bincount(batch,weights=(x-x.mean())*residual)**2
    cluster_se=math.sqrt(40*119/(39*118)*sum(squares))/sum((x-x.mean())**2)
    check('CR1 reference',math.isclose(cluster_se,c['slopes'][0]['se'],rel_tol=1e-8))
    check('independent groups df',c['groups']==40 and c['df']==39)
    check('point estimate unchanged',math.isclose(c['slopes'][0]['estimate'],ref.slope))
    t=contrast['trimmed_20pct'][0]
    check('trim target',t['retained']==[36,36] and math.isclose(t['estimate'],stats.trim_mean(y[:60],.2)-stats.trim_mean(y[60:],.2)))
    check('trim interval',np.allclose(t['ci'],stats.ttest_ind(y[:60],y[60:],equal_var=False,trim=.2).confidence_interval()))
    p['analyses'][0]['cluster']=['x']
    p['analyses'][1]['where']={'batch':['0','1','20','21']}
    a,b=execute('sparse',p,sample,2)['analyses']
    check('no invented clusters',a['cluster']['status']=='unavailable')
    check('small groups keep primary only',b['tests'][0]['p'] is not None and b['trimmed_20pct'][0]['p'] is None)
    doc=read(d/'model/answers.json')
    doc['claims'][0]['estimate']+=1
    dump(d/'model/answers.json',doc)
    manifest=read(d/'model/manifest.json')
    manifest['sha256']['answers.json']=digest(d/'model/answers.json')
    dump(d/'model/manifest.json',manifest)
    rejects('changed estimate despite updated checksum',lambda:verify(d/'model'))
    print(len(counts),'release checks passed',counts)
if __name__=='__main__':
    with tempfile.TemporaryDirectory(dir=Path.cwd()) as d:suite(Path(d))
