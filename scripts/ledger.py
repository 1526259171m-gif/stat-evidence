"""Cross-source audit. Match whole observations, never compare independent marginal sets."""
import json
import sqlite3
import math
from collections import Counter, defaultdict
from pathlib import Path
from source import records,parse,dump,table,identifier,unknown_unit

def reconcile(left,right,fields,key):
    def normalize(v,s):
        if unknown_unit(s): return ('unit_unresolved',json.dumps(v,ensure_ascii=False))
        converted,code=parse(v,s)
        if code=='ok': return ('valid',converted)
        if code in ('null','missing'): return ('missing',None)
        if code=='outside_domain':
            raw_spec={k:value for k,value in s.items() if k not in ('min','max','levels')}
            return (code,parse(v,raw_spec)[0])
        return (code,json.dumps(v,ensure_ascii=False))
    names=list(fields)
    def index(rows):
        bag=defaultdict(list)
        for i,row in enumerate(rows,1):
            value=tuple(normalize(row[n],fields[n]) for n in names)
            bag[value].append(i)
        return bag
    a,b=index(left),index(right)
    def excess(s,t):
        return [i for item,ids in s.items() for i in ids[len(t.get(item,[])):]]
    L,R=excess(a,b),excess(b,a)
    out=dict(columns=names,left_n=len(left),right_n=len(right),left_only=L,right_only=R,
             matched=len(left)-len(L),same=not L and not R,
             rule='Parse declared fields on both sides. NULL and missing codes coalesce. For domain violations compare the parsed number and reason. For other invalid values compare reason and original JSON. Count exact typed rows with multiplicities.')
    assert len(left)-len(L)==len(right)-len(R)
    out['marginal_excess']={}
    for i,k in enumerate(names):
        def marginal(x):
            c=Counter()
            for item,ids in x.items(): c[item[i]]+=len(ids)
            return c
        u,v=marginal(a),marginal(b)
        out['marginal_excess'][k]=[sum((u-v).values()),sum((v-u).values())]
    if key:
        idx=[names.index(k) for k in key]
        def keyed(bag):
            out=defaultdict(list)
            for item,ids in bag.items():
                z=tuple(item[i] for i in idx)
                if all(x[0]=='valid' for x in z):
                    out[z].extend((i,item) for i in ids)
            return out
        la,lb=keyed(a),keyed(b)
        changes=[]
        for z,aa in la.items():
            bb=lb.get(z,[])
            if len(aa)==len(bb)==1 and aa[0][1]!=bb[0][1]:
                changes.append(dict(left=aa[0][0],right=bb[0][0],
                      fields=[k for k,v,w in zip(names,aa[0][1],bb[0][1]) if v!=w]))
        out.update(key=key,changed_unique_keys=changes,ambiguous_key_counts=[sum(len(v)>1 for v in x.values()) for x in (la,lb)],
                   unmatched_valid_keys=[len(la.keys()-lb.keys()),len(lb.keys()-la.keys())])
    return out

def sql_review(path,meta,rows,fields):
    """Cross-check raw selected values, without SQLite's silent coercion of non-numeric text."""
    if 'sql' not in meta: return None
    subquery=meta['sql'].strip().removesuffix(';')
    trials=[]
    con=sqlite3.connect(Path(path).resolve().as_uri()+'?mode=ro',uri=True)
    try:
        con.execute('PRAGMA query_only=ON')
        con.execute('PRAGMA trusted_schema=OFF')
        for old,new in zip(meta['original_columns'],meta['columns']):
            if new not in fields: continue
            col=identifier(old)
            expr='count(*), count('+col+'), count(distinct '+col+')'
            values=[r[new] for r in rows if r[new] is not None]
            continuous=fields[new]['type']=='number' and values and all(type(x) in (float,int) and math.isfinite(x) for x in values)
            if continuous: expr+=f', min({col}), avg({col}), max({col})'
            sql=f'SELECT {expr} FROM (\n{subquery}\n) AS selected'
            data=con.execute(sql,meta['parameters']).fetchone()
            ok=data[0]==len(rows) and data[1]==len(values)
            if continuous:
                ok=ok and all(math.isclose(a,b,rel_tol=1e-9,abs_tol=1e-10) for a,b in zip(data[3:],(min(values),math.fsum(values)/len(values),max(values))))
            trials.append(dict(field=new,sql=sql,raw_n=data[0],non_null=data[1],distinct_sql=data[2],
                raw_min_mean_max=data[3:] or None,checked_counts_and_available_moments=ok))
    finally: con.close()
    return trials

def mirror_review(folder,src,leftmeta,left,p,mirror):
    out=dict(status='single_source',note='No second source declared. Do not infer cross-source agreement.')
    try:
        out['primary_sql']=sql_review(src,leftmeta,left,p['fields'])
        if mirror:
            path,options=mirror
            meta,right=records(path,options)
            dump(folder/'mirror_source.json',meta)
            dump(folder/'mirror_snapshot.json',right)
            out.update(secondary=meta['source'],secondary_sha256=meta['sha256'],
                       mirror_sql=sql_review(path,meta,right,p['fields']))
            out['comparison']=reconcile(left,right,p['fields'],p['key'])
            out['excluded_columns']=[[k for k in m['columns'] if k not in p['fields']] for m in (leftmeta,meta)]
            out.update(status='matched' if out['comparison']['same'] else 'mismatch',
                       note='Only fields declared in plan. See mirror_source.json and mirror_snapshot.json. Unmatched row numbers are representatives if duplicated.')
            if any(unknown_unit(s) for s in p['fields'].values()):
                out.update(status='unresolved',note='Unconfirmed units. Raw matching alone is insufficient for harmonization.')
        if any(not z['checked_counts_and_available_moments'] for k in ('primary_sql','mirror_sql') for z in out.get(k) or []):
            out.update(status='mismatch',note='Raw SQL aggregates disagree with selected values. Review query determinism.')
    except Exception as exc:
        out.update(status='failed',error=type(exc).__name__+' '+str(exc),
                   note='Primary data retained. Check path, database, SELECT, field mapping, levels and units.')
    dump(folder/'reconciliation.json',out)
    return out
