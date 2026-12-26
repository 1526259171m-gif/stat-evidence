"""Read records without type inference. Row numbers identify records, not physical lines."""
import csv, hashlib, json, math, sqlite3, statistics, unicodedata
from collections import Counter, defaultdict
from datetime import datetime, date
from pathlib import Path

def digest(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()

def dump(path, obj):
    Path(path).write_text(json.dumps(obj, allow_nan=False, ensure_ascii=False, indent=2,
                                     default=lambda v: v.tolist())+'\n', encoding='utf8')

def read(p):
    return json.loads(Path(p).read_text(encoding='utf-8-sig'))

def table(p, rows, keys=None):
    with Path(p).open('w', encoding='utf-8-sig', newline='') as f:
        w=csv.DictWriter(f, fieldnames=keys or list(rows[0]))
        w.writeheader()
        w.writerows(rows)

def identifier(s):
    return '"'+s.replace('"','""')+'"'

def schema(db):
    return {k:[dict(zip(['cid','name','type','notnull','default','pk'],r))
               for r in db.execute('PRAGMA table_info('+identifier(k)+')')]
            for k, in db.execute("SELECT name FROM sqlite_master WHERE type IN ('table','view') AND name NOT LIKE 'sqlite_%' ORDER BY name")}

def records(path, opt, inspect=False):
    path=Path(path).resolve(strict=True)
    ext=path.suffix.lower()
    meta=dict(source=path.name,sha256=digest(path),size_bytes=path.stat().st_size)
    with path.open('rb') as f:
        dbfile=f.read(16)==b'SQLite format 3\0'
    if dbfile or ext in ('.sqlite','.sqlite3','.db'):
        if not dbfile: raise ValueError('Invalid or empty database')
        if Path(str(path)+'-wal').exists(): raise ValueError('Create a consistent SQLite backup including WAL before analysis')
        con=sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)
        try:
            con.execute('PRAGMA query_only=ON')
            con.execute('PRAGMA trusted_schema=OFF')
            meta['tables']=schema(con)
            meta['database']={}
            for name,kind in con.execute("SELECT name,type FROM sqlite_master WHERE type IN ('table','view') AND name NOT LIKE 'sqlite_%' ORDER BY name"):
                obj=identifier(name)
                info=dict(kind=kind,foreign_keys=[dict(zip(['id','seq','table','from','to','on_update','on_delete','match'],r))
                                                  for r in con.execute('PRAGMA foreign_key_list('+obj+')')])
                if kind=='table':
                    try: info['n']=con.execute('SELECT count(*) FROM '+obj).fetchone()[0]
                    except sqlite3.Error as exc: info['count_error']=str(exc)
                meta['database'][name]=info
            meta['sqlite_version']=sqlite3.sqlite_version
            if inspect and not (opt.get('table') or opt.get('query')): return meta,[]
            sql=opt.get('query')
            if not sql:
                k=opt.get('table')
                if k not in meta['tables']: raise ValueError('Choose an existing SQLite table or explicit SELECT')
                pk=sorted((a['pk'],a['name']) for a in meta['tables'][k] if a['pk'])
                sql='SELECT * FROM '+identifier(k)
                if pk: sql+=' ORDER BY '+','.join(identifier(col) for _,col in pk)
            if sql.lstrip().split()[0].lower() not in ('select','with'): raise ValueError('Read-only SELECT required')
            meta.update(sql=sql,parameters=opt.get('params',[]))
            cur=con.execute(sql,meta['parameters'])
            cols=[c[0] for c in cur.description]
            data=cur.fetchall()
            meta['observed_types']={c:dict(Counter(type(row[i]).__name__ for row in data)) for i,c in enumerate(cols)}
            meta['query_nulls']={c:sum(row[i] is None for row in data) for i,c in enumerate(cols)}
        finally: con.close()
    elif ext=='.xls':
        import xlrd
        wb=xlrd.open_workbook(path)
        meta['sheets']=wb.sheet_names()
        if inspect and not opt.get('sheet'): return meta,[]
        sh=wb.sheet_by_name(opt['sheet'])
        meta.update(sheet=sh.name,note='Check Excel dates and cached formula values against the dictionary')
        cols=sh.row_values(0)
        data=[sh.row_values(i) for i in range(1,sh.nrows)]
    elif ext=='.xlsx':
        import openpyxl
        wb=openpyxl.load_workbook(path,read_only=True,data_only=True)
        meta['sheets']=wb.sheetnames
        try:
            if inspect and not opt.get('sheet'): return meta,[]
            it=wb[opt['sheet']].values
            cols=list(next(it))
            data=list(it)
            meta['sheet']=opt['sheet']
            meta['note']='Cached cell values only. Check formulas, blanks and merged headers in the original.'
        finally: wb.close()
    elif ext in ('.json','.jsonl'):
        obj=read(path) if ext=='.json' else [json.loads(s) for s in path.read_text(encoding='utf-8-sig').splitlines() if s.strip()]
        if 'array' in opt: obj=obj[opt['array']]
        if not isinstance(obj,list) or not obj or not all(isinstance(d,dict) for d in obj): raise ValueError('Need a nonempty array of records')
        cols=list(obj[0])
        if any(set(r)!=set(cols) for r in obj): raise ValueError('Ragged JSON records')
        data=[[r[k] for k in cols] for r in obj]
    else:
        meta.update(encoding=opt.get('encoding','utf-8-sig'),delimiter=opt.get('delimiter','\t' if ext=='.tsv' else ','))
        with path.open(encoding=meta['encoding'],newline='') as f:
            it=csv.reader(f,delimiter=meta['delimiter'],strict=True)
            if 'headers' in opt: cols=opt['headers']
            else: cols=next(it,[])
            meta['header_mode']='explicit' if 'headers' in opt else 'first_record'
            if 'headers' not in opt:
                def numeric(s):
                    try: return math.isfinite(float(s))
                    except ValueError: return False
                if cols and sum(numeric(s) for s in cols)>=len(cols)/2:
                    meta['header_warning']='First row looks numeric. Confirm column labels or use source.headers to avoid losing observation 1.'
            lines=list(it)
            meta['blank_records_skipped']=[i for i,r in enumerate(lines,1) if not r]
            data=[r for r in lines if r]
    meta['original_columns']=list(cols)
    cols=[opt.get('rename',{}).get(c,c) for c in cols]
    if not cols or any(not isinstance(c,str) or not c.strip() for c in cols) or len(cols)!=len(set(cols)):
        raise ValueError('Empty, duplicate or invalid headers. Explicitly name all source fields.')
    rows=[]
    for i,r in enumerate(data,1):
        if len(r)!=len(cols): raise ValueError(f'Record {i}: expected {len(cols)} values, got {len(r)}')
        if any(isinstance(v,(list,dict,bytes)) for v in r): raise ValueError('Select scalar fields only')
        rows.append(dict(zip(cols,[v.isoformat() if isinstance(v,(date,datetime)) else v for v in r])))
    meta.update(n=len(rows),columns=cols)
    if inspect:
        meta['fields']={}
        for k in cols:
            a=[r[k] for r in rows]
            counts=Counter(repr(v) for v in a)
            numbers=[]
            for v in a:
                try:
                    if math.isfinite(float(v)): numbers.append(float(v))
                except (ValueError,TypeError): pass
            meta['fields'][k]=dict(types=dict(Counter(type(v).__name__ for v in a)),unique=len(counts),
                     blank=sum(v is None or not str(v).strip() for v in a),numeric=len(numbers),
                     range=[min(numbers),max(numbers)] if numbers else None,top=counts.most_common(5))
        meta['exact_extra_rows']=len(rows)-len(set(tuple(r.values()) for r in rows))
    return meta,rows

def unknown_unit(spec):
    return spec.get('type')=='number' and str(spec.get('unit') or '').strip().lower() in (
        '', '?','unknown','待定','未知','未说明','unspecified','n/a','tbd','none','null')

def observation_review(rows,p):
    fields=p.get('observation_fields')
    if fields is None: return {}
    if not isinstance(fields,list) or not fields or len(set(fields))!=len(fields) or not set(fields)<=p['fields'].keys():
        raise ValueError('Use a nonempty list of distinct measured observation_fields')
    groups=defaultdict(list)
    skipped=[]
    for r in rows:
        identity=tuple(r[k] for k in fields)
        if None in identity: skipped.append(r['_record'])
        else: groups[identity].append(r['_record'])
    duplicates=[ids for ids in groups.values() if len(ids)>1]
    return dict(observation_fields=fields,observation_sets=duplicates,observation_incomplete=skipped,
        observation_extra_rows=sum(len(v)-1 for v in duplicates))

def parse(raw,spec):
    if raw is None: return None,'null'
    s=str(raw).strip()
    if not s or s in [str(x) for x in spec.get('na',[])]: return None,'missing'
    s=spec.get('map',{}).get(s,s)
    if spec['type']=='number':
        try: v=float(unicodedata.normalize('NFKC',str(s)).replace('−','-'))
        except ValueError: return None,'invalid_number'
        if not math.isfinite(v): return None,'nonfinite'
        if str(spec.get('unit','')).strip() in ('','?','unknown','待定'): raise ValueError('Resolve measurement unit before analysis')
        v=v*spec.get('scale',1)+spec.get('offset',0)
        if not math.isfinite(v): return None,'overflow'
        if v<spec.get('min',-math.inf) or v>spec.get('max',math.inf): return None,'outside_domain'
    elif spec['type']=='date':
        try: v=datetime.strptime(str(s),spec['format']).isoformat()
        except ValueError: return None,'invalid_date'
    elif spec['type'] in ('category','id'): v=str(s)
    else: raise ValueError('Invalid field type')
    if 'levels' in spec and v not in spec['levels']: return None,'unmapped_level'
    return v,'ok'

def clean(rows,p,out):
    fields=p['fields']
    if not rows or not fields: raise ValueError('No rows or fields')
    if not set(fields)<=rows[0].keys() or set(fields)&{'_record','_action'}: raise ValueError('Unknown or reserved field')
    if not p.get('source_ref') or not p.get('independent_unit'): raise ValueError('Specify source_ref and independent_unit')
    unresolved=[k for k,s in fields.items() if unknown_unit(s)]
    for k,s in fields.items():
        if s['type']=='number' and s.get('scale',1)==0: raise ValueError('Zero scale: '+k)
    key=p['key']
    if set(unresolved)&set(key): raise ValueError('Resolve units of key fields first')
    if not set(key)<=fields.keys(): raise ValueError('Unknown key')
    policy=p['duplicates']
    if policy not in ('keep','collapse_key','collapse_exact','error'): raise ValueError('Unknown duplicates policy')
    if not key and policy=='collapse_key': raise ValueError('collapse_key requires a verified key')
    cells=[]; result=[]; buckets=defaultdict(list); tally={k:Counter() for k in fields}
    for i,raw in enumerate(rows,1):
        d={'_record':i,'_action':'keep'}
        for k,spec in fields.items():
            if k in unresolved:
                v=None
                code='missing' if raw[k] is None or not str(raw[k]).strip() or str(raw[k]).strip() in [str(c) for c in spec.get('na',[])] else 'unit_unresolved'
            else:
                v,code=parse(raw[k],spec)
            d[k]=v; tally[k][code]+=1
            cells.append(dict(record=i,field=k,raw_json=json.dumps(raw[k],ensure_ascii=False),
                              converted=v,status=code,unit=spec.get('unit','')))
        result.append(d)
        if key and any(d[k] is None for k in key): d['_action']='missing_key'
        else:
            identity=tuple(d[k] for k in key) if key else tuple(raw.values())
            buckets[identity].append(d)
    dup=[]
    for cluster in buckets.values():
        if len(cluster)<2: continue
        exact=len({tuple(rows[r['_record']-1].values()) for r in cluster})==1
        if policy=='error': raise ValueError('Duplicate records. Resolve key or acknowledge replicates.')
        if policy=='collapse_key':
            if exact:
                for r in cluster[1:]: r['_action']='duplicate'
            else:
                for r in cluster: r['_action']='conflict'
        if policy=='collapse_exact':
            seen=set()
            for r in cluster:
                raw=tuple(rows[r['_record']-1].values())
                if raw in seen: r['_action']='duplicate'
                seen.add(raw)
        dup.append(dict(records=[r['_record'] for r in cluster],exact=exact,actions=[r['_action'] for r in cluster]))
    keep=[r for r in result if r['_action']=='keep']
    table(out/'cells.csv',cells)
    table(out/'rows.csv',result)
    table(out/'clean.csv',keep,list(result[0]))
    audit=dict(n_input=len(rows),n_retained=len(keep),actions=dict(Counter(r['_action'] for r in result)),
               duplicates=dup,field_counts={k:dict(v) for k,v in tally.items()},unresolved_units=unresolved,
               **observation_review(keep,p))
    dump(out/'audit.json',audit)
    if not keep: raise ValueError('No eligible rows after key review')
    return keep,audit
