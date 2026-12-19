"""python run.py inspect DATA [PLAN] | run DATA PLAN NEW_DIR | compare DATA PLAN DATA PLAN"""
import sys, shutil, re, platform, json, warnings, importlib.metadata
from pathlib import Path
from collections import Counter,defaultdict
from source import *

def comparison(a,b):
    def multiset(rows):
        def norm(v):
            if v is None: return None
            return str(v)
        return Counter(tuple((k,norm(r[k])) for k in sorted(r)) for r in rows)
    s,t=map(multiset,[a,b])
    return dict(left=len(a),right=len(b),only_left=sum((s-t).values()),only_right=sum((t-s).values()),
                same_multiset=s==t,rule='Column names and string values, null distinct, retain multiplicities')

def run(src,plan,out):
    out.mkdir(parents=True,exist_ok=False)
    p=read(plan)
    try:
        case=p['case_id']
        alpha=p.get('alpha',.05)
        seed=p.get('seed',202612)
        assert_plan=(0<alpha<1 and bool(p['analyses']) and bool(case))
        if not assert_plan: raise ValueError('Invalid alpha, case_id or analyses')
        jobs=p['analyses']
        ids=[j['id'] for j in jobs]
        if len(set(ids))!=len(ids) or not all(re.fullmatch('[a-zA-Z0-9_-]{1,64}',s) for s in ids):
            raise ValueError('Need unique path-safe analysis IDs')
        dump(out/'plan.json',p)
        meta,raw=records(src,p.get('source',{}))
        dump(out/'source.json',meta)
        dump(out/'snapshot.json',raw)
        rows,audit=clean(raw,p,out)
        r=dict(case_id=case,status='partial',source=meta,alpha=alpha,seed=seed,audit=audit,analyses=[])
        dump(out/'analysis.json',r)
        from analysis import analyse,adjust,np
        from robustness import evaluate,export,stream
        from render import plot,explain,report
        families=defaultdict(list)
        for j in jobs:
            a=dict(id=j['id'],status='ok',alerts=[],tests=[])
            r['analyses'].append(a)
            family=j.get('family','primary')
            a['family']=family
            try:
                with warnings.catch_warnings(record=True) as w:
                    warnings.simplefilter('always',RuntimeWarning)
                    view=analyse(rows,p,j,alpha,stream(seed,j['id']),a)
                    a['alerts']+=sorted(set(str(z.message) for z in w if issubclass(z.category,RuntimeWarning)))
                if j['method'] not in ('describe','frequency') and not a['tests']: raise ValueError('Missing inference')
                json.dumps(a,allow_nan=False,default=lambda x:x.tolist())
                if view and j.get('plot',p.get('plot',True)):
                    name=j['id']+'.png'
                    try:
                        plot(out/name,view,j,a)
                        a['figure']=name
                    except Exception as e:
                        a['alerts'].append('Figure failed: '+str(e)); a['status']='partial'
                if any(t.get('error') for t in a.get('pairwise',[])): a['status']='partial'
                families[family].extend(a['tests'])
            except Exception as e:
                a.update(status='partial',error=type(e).__name__+': '+str(e),tests=[])
                a.pop('pairwise',None)
                # Reserve the planned primary tests when a method cannot run.
                if j['method'] not in ('describe','frequency'):
                    families[family].extend([dict(p=None)]*max(1,len(j.get('predictors',[]))))
                def safe(v):
                    if isinstance(v,dict): return {k:safe(x) for k,x in v.items()}
                    if isinstance(v,list): return [safe(x) for x in v]
                    if isinstance(v,np.ndarray): return safe(v.tolist())
                    if isinstance(v,float) and not math.isfinite(v): return None
                    return v
                r['analyses'][-1]=safe(a)
        for fam,tests in families.items(): adjust(tests,p.get('adjust','holm'))
        evaluate(rows,raw,p,r)
        export(out,r)
        for j,a in zip(jobs,r['analyses']):
            for t in a['tests']+a.get('pairwise',[]):
                t['interpretation']=explain(t,a,j,alpha)
        r['status']='ok' if all(a['status']=='ok' for a in r['analyses']) else 'partial'
        dump(out/'analysis.json',r)
        (out/'report.md').write_text(report(r,p),encoding='utf8')
        code=out/'code'
        code.mkdir()
        for f in ('run.py','analysis.py','source.py','infer.py','render.py','verify.py','robustness.py'):
            shutil.copyfile(Path(__file__).with_name(f),code/f)
        packages={}
        for k in ('numpy','scipy','matplotlib','openpyxl','xlrd'):
            try: packages[k]=importlib.metadata.version(k)
            except importlib.metadata.PackageNotFoundError: pass
        (out/'requirements.txt').write_text(''.join(f'{k}=={v}\n' for k,v in packages.items()),encoding='utf8')
        (out/'replay.md').write_text('Run from this folder. Use the original input matching source.json.\n\n'
            '    python -B code/run.py run ORIGINAL_PATH plan.json ../replay\n'
            '    python -B code/verify.py . ../replay\n\n'
            'snapshot.json contains the original selected records in query order. Compare the input hash before reusing the plan.\n',encoding='utf8')
        hashes={f.relative_to(out).as_posix():digest(f) for f in sorted(out.rglob('*')) if f.is_file()}
        dump(out/'manifest.json',dict(version='2.0',python=platform.python_version(),packages=packages,
             seed=seed,sha256=hashes,input_sha256=meta['sha256'],status=r['status']))
        print(json.dumps(dict(case_id=case,status=r['status'],retained=len(rows),
              issues=[(a['id'],a.get('error',a['alerts'])) for a in r['analyses'] if a['status']!='ok']),ensure_ascii=False))
        return 0 if r['status']=='ok' else 2
    except Exception as e:
        dump(out/'failure.json',dict(case_id=p.get('case_id'),status='failed',error=type(e).__name__+': '+str(e)))
        raise

if __name__=='__main__':
    cmd,*args=sys.argv[1:]
    if cmd=='inspect':
        opt=read(args[1]).get('source',{}) if len(args)>1 else {}
        print(json.dumps(records(args[0],opt,True)[0],ensure_ascii=False,indent=2))
    elif cmd=='compare':
        left,right=[records(args[i],read(args[i+1]).get('source',{}))[1] for i in [0,2]]
        check=comparison(left,right)
        print(json.dumps(check))
        sys.exit(0 if check['same_multiset'] else 2)
    elif cmd=='run': sys.exit(run(*map(Path,args)))
    else: sys.exit(__doc__)
