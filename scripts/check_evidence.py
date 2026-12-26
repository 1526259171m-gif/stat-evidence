"""Independent synthetic controls for attribution, SQL discrepancies and partial delivery."""
import sqlite3, tempfile, csv, json, math, statistics, sys
from pathlib import Path
from contextlib import closing
from source import dump,read,records
from ledger import reconcile
from run import run
from verify import verify
from deliver import deliver

def check_suite(d):
    result=[]
    def check(label,ok):
        if not ok: raise AssertionError(label)
        result.append(label)
    def close(v,u): return math.isclose(v,u,rel_tol=1e-8,abs_tol=1e-10)
    demo=Path(__file__).resolve().parents[1]/'examples'
    src=demo/'synthetic.csv'
    raw=records(src,{})[1]
    plan=read(demo/'plan.json')
    sample=[float(r['reading']) for r in raw if r['arm']=='A' and r['reading']!='NA']
    check('raw row comparator',len(sample)==6 and close(statistics.mean(sample),62/6))
    db=d/'mirror.sqlite'
    with closing(sqlite3.connect(db)) as con:
        con.execute('CREATE TABLE obs (id TEXT, arm TEXT, reading REAL, baseline REAL, day TEXT)')
        con.executemany('INSERT INTO obs VALUES(?,?,?,?,?)',[[r['id'],r['arm'],None if r['reading']=='NA' else r['reading'],r['baseline'],r['day']] for r in raw])
        con.commit()
    plan.update(mirror_source={'query':'SELECT * FROM obs ORDER BY rowid DESC'},profile_by=['arm'],plot=False)
    plan['analyses']=plan['analyses'][:1]
    pp=d/'plan.json'
    def compute(name,p,code,mirror=db,path=src):
        dump(pp,p)
        check(name+' exit',run(path,pp,d/name,mirror)==code)
        return verify(d/name)
    base=compute('base',plan,0)
    check('valid units and corrected mean',base['analyses'][0]['summary']['A']['mean']==10 and base['analyses'][0]['n_used']==10)
    recon=base['reconciliation']
    check('reversed order, REAL and NULL',recon['comparison']['same'] and recon['comparison']['matched']==18)
    check('raw SQLite aggregates',recon['mirror_sql'][2]['non_null']==17 and recon['mirror_sql'][2]['raw_min_mean_max'][0]==-1)
    profile=read(d/'base/profile.json')
    check('missing vs invalid',profile['raw_fields'][2]['missing']==profile['raw_fields'][2]['invalid']==1)
    check('stratum denominator',next(x for x in profile['descriptives'] if x['field']=='reading' and x['level']=='B')['denominator']==6)
    template=read(demo/'bindings.json')
    template['template'].update(evidence='base/analysis.json')
    template['template']['primary']['p']={'$from':'/brief/checks/primary/tests/0/p'}
    dump(d/'bind.json',template)
    deliver(demo/'case.json',d/'base',d/'bind.json',d/'result.json',True)
    check('named binding',read(d/'result.json')['primary']['p']==base['analyses'][0]['tests'][0]['p'])
    with closing(sqlite3.connect(db)) as con:
        con.execute("UPDATE obs SET reading=CASE WHEN id='a1' THEN 9 ELSE 8 END WHERE id IN ('a1','a2')")
        con.commit()
    diff=compute('swapped',plan,2)
    m=diff['reconciliation']['comparison']
    check('unchanged margins',all(v==[0,0] for v in m['marginal_excess'].values()))
    check('detect incorrect linkage',m['left_only']==[1,2] and m['right_only']==[17,18] and len(m['changed_unique_keys'])==2)
    check('primary preserved',diff['analyses']==base['analyses'])
    broken=compute('broken',dict(plan,mirror_source={'query':'SELECT missing FROM obs'}),2)
    check('query failure isolated',broken['reconciliation']['status']=='failed' and broken['analyses']==base['analyses'])
    check('duplicate counts',reconcile(raw,raw[:-1],plan['fields'],plan['key'])['left_only']==[18])
    path=d/'reversal.csv'
    with path.open('w',newline='',encoding='utf8') as f:
        w=csv.writer(f)
        w.writerow(['stratum','x','y','z'])
        for label,h in [('low',0),('high',12)]:
            for i,x in enumerate([1,2,3,4,5,6]):
                w.writerow([label,x+h,[3,2,4,7,5,8][i]-h,[3,1,4,2,6,8][i]])
        w.writerow(['',10,10,10])
    plan=dict(case_id='constructed',source_ref='synthetic controls',independent_unit='row',key=[],duplicates='keep',
        fields=dict(stratum=dict(type='category'),**{k:dict(type='number',unit='mm') for k in 'xyz'}),
        analyses=[dict(id='decomposition',method='pearson',x='x',y='y',strata='stratum',why='fixed strata'),
                  dict(id='linear',method='ols',predictors=['x','z'],y='y',why='check full rank')])
    a,b=compute('conditioned',plan,0,None,path)['analyses']
    z=a['partition']
    check('same complete rows',a['n_used']==12 and a['excluded']==[13] and b['n_used']==13)
    check('pooled vs conditional',z['reversal'] and z['all_opposite'] and z['pooled']['r']<0)
    ref=statistics.correlation([1,2,3,4,5,6],[3,2,4,7,5,8])
    check('within correlation',close(ref,z['within']['r']) and z['within']['df']==9)
    gap=z['within_minus_pooled']
    check('paired bootstrap gap',close(gap['estimate'],ref-z['pooled']['r']) and gap['valid']>=1900 and gap['ci'][0]>0)
    check('cross product',close(z['within']['xy']+z['between_xy'],z['pooled']['xy']))
    check('influence export',len((d/'conditioned/diagnostics.csv').read_text().splitlines())==14)
    check('leverage trace',close(sum(b['model']['leverage']),3))
    check('regression SS',close(b['model']['classical_F']['ss_error']/b['model']['classical_F']['ss_total'],1-b['model']['r2']))
    check('rendered figure',all((d/'conditioned'/v['figure']).read_bytes()[:4]==b'\x89PNG' for v in (a,b)))
    print(len(result),'evidence checks passed',result)

if __name__=='__main__':
    with tempfile.TemporaryDirectory(dir=Path.cwd()) as folder: check_suite(Path(folder))
