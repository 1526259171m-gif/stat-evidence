"""Check integrity, sample accounting and selected estimates independently."""
import sys,csv,math,statistics,json,tempfile
from pathlib import Path
from source import read,digest,clean

def require(test,info):
    if not test: raise ValueError(info)

def same(a,b):
    require(math.isclose(a,b,rel_tol=1e-9,abs_tol=1e-10),f'{a} != {b}')

def verify(root):
    man=read(root/'manifest.json')
    for f,h in man['sha256'].items():
        path=(root/f).resolve()
        require(path.is_relative_to(root.resolve()) and digest(path)==h,'Digest mismatch: '+f)
    r=read(root/'analysis.json')
    p=read(root/'plan.json')
    raw=read(root/'snapshot.json')
    require(man['input_sha256']==r['source']['sha256'] and r['case_id']==p['case_id'],'Source or case mismatch')
    with tempfile.TemporaryDirectory(dir=root.resolve().parent) as folder:
        rows,audit=clean(raw,p,Path(folder))
        for f in ('rows.csv','clean.csv','cells.csv'):
            require(digest(Path(folder)/f)==digest(root/f),'Snapshot mismatch: '+f)
    require(audit==r['audit']==read(root/'audit.json'),'Audit mismatch')
    require(audit['n_input']==sum(audit['actions'].values())==len(raw),'Row balance')
    index={d['_record']:d for d in rows}
    require([a['id'] for a in r['analyses']]==[j['id'] for j in p['analyses']],'Wrong analysis plan')
    report=(root/'report.md').read_text(encoding='utf8')
    for a,j in zip(r['analyses'],p['analyses']):
        if 'error' in a:
            require(a['status']=='partial' and r['status']=='partial','Concealed failure')
            continue
        recs=a['records']
        used=[i for grp in recs for i in grp]
        require(len(set(used))==len(used)==a['n_used'] and len(used)+len(a['excluded'])==a['n_eligible'],'Sample balance')
        require(not set(used).intersection(a['excluded']),'Excluded row included')
        if 'pair' in j:
            require([[index[i][j['pair']] for i in grp] for grp in recs]==[a['pair_ids']]*2,'Pair alignment')
        m={}
        for label,grp in zip(a['order'],recs):
            if j.get('group'): require(all(index[i][j['group']]==label for i in grp),'Group mismatch')
            if j['method']=='categorical': continue
            vals=[index[i][j['y']] for i in grp]
            d=a['summary'][str(label)]
            require(d['n']==len(vals),'Count mismatch')
            if vals:
                m[label]=statistics.mean(vals)
                same(m[label],d['mean']); same(statistics.median(vals),d['median'])
            if len(vals)>1: same(statistics.stdev(vals),d['sd'])
        for t in a['tests']+a.get('pairwise',[]):
            require(t['interpretation'] in report,'Text mismatch')
            if t.get('error'): continue
            require(0<=t['p']<=t['p_adjusted']+1e-15 and t['p_adjusted']<=1,'Invalid p')
            if t['measure']=='mean difference':
                first,second=t['comparison']
                same(m[first]-m[second],t['estimate'])
                same(t['estimate']/t['se'],t['statistic'])
                lo,hi=t['ci']
                same((lo+hi)/2,t['estimate'])
                if abs(t['p']-r['alpha'])>1e-8:
                    require((lo>0 or hi<0)==(t['p']<r['alpha']),'Test and pointwise CI disagree')
    return r

if __name__=='__main__':
    runs=[verify(Path(s)) for s in sys.argv[1:]]
    require(len(runs) in (1,2),'Expected RUN [REPLAY]')
    if len(runs)==2: require(runs[0]==runs[1],'Replay differs')
    print('Integrity and numeric checks passed, runs:',len(runs),'analysis status:',runs[0]['status'])
