"""Render a case-specific JSON template and check it against source values and required keys."""
import sys,json,math,re
from pathlib import Path
from verify import require,verify

def unique(pairs):
    d={}
    for k,v in pairs:
        require(k not in d,'Duplicate JSON key: '+k)
        d[k]=v
    return d

def load(f):
    return json.loads(Path(f).read_text(encoding='utf-8-sig'),object_pairs_hook=unique,
                      parse_constant=lambda s: (_ for _ in ()).throw(ValueError('Non-finite value '+s)))

def get(obj,ptr):
    if ptr=='': return obj
    require(ptr.startswith('/'),'Expected JSON pointer: '+ptr)
    for token in ptr[1:].split('/'):
        k=token.replace('~1','/').replace('~0','~')
        if isinstance(obj,list):
            require(k.isdigit(),'Invalid array index')
            obj=obj[int(k)]
        else: obj=obj[k]
    return obj

def project(t,ctx):
    if isinstance(t,list): return [project(x,ctx) for x in t]
    if not isinstance(t,dict): return t
    if set(t)=={'$from'}: return get(ctx,t['$from'])
    return {k:project(v,ctx) for k,v in t.items()}

def validate(obj,schema,where=''):
    if not isinstance(schema,dict): return
    types={'object':dict,'array':list,'string':str,'number':(int,float),'integer':int,'null':type(None),'boolean':bool}
    kind=schema.get('type')
    if isinstance(kind,list) and kind and all(k in types for k in kind):
        require(any(isinstance(obj,types[k]) and not (k in ('integer','number') and isinstance(obj,bool))
                    for k in kind),where+': type outside union')
    if isinstance(kind,str) and kind in types:
        require(isinstance(obj,types[kind]) and not (kind in ['integer','number'] and isinstance(obj,bool)),where+': expected '+kind)
    if isinstance(schema.get('enum'),list): require(obj in schema['enum'],where+': enum mismatch')
    if 'const' in schema: compare(obj,schema['const'],where)
    if isinstance(obj,(int,float)) and not isinstance(obj,bool):
        if 'minimum' in schema: require(obj>=schema['minimum'],where+': below minimum')
        if 'maximum' in schema: require(obj<=schema['maximum'],where+': above maximum')
        if 'exclusiveMinimum' in schema: require(obj>schema['exclusiveMinimum'],where+': too low')
        if 'exclusiveMaximum' in schema: require(obj<schema['exclusiveMaximum'],where+': too high')
    if isinstance(obj,str):
        require(schema.get('minLength',0)<=len(obj)<=schema.get('maxLength',math.inf),where+': string length')
        if 'pattern' in schema: require(re.search(schema['pattern'],obj) is not None,where+': pattern mismatch')
    props=schema.get('properties',{})
    if isinstance(obj,dict):
        req=schema.get('required',schema.get('required_fields',[]))
        if isinstance(req,list):
            for k in req:
                if isinstance(k,str): require(k in obj,where+'/'+k+' missing')
        if isinstance(props,dict):
            for k,v in props.items():
                if k in obj: validate(obj[k],v,where+'/'+k)
            if schema.get('additionalProperties') is False: require(set(obj)<=set(props),where+': extra keys')
    if isinstance(obj,list):
        require(len(obj)>=schema.get('minItems',0),where+': too few items')
        require(len(obj)<=schema.get('maxItems',math.inf),where+': too many items')
        if schema.get('uniqueItems') is True:
            require(len(set(json.dumps(v,sort_keys=True) for v in obj))==len(obj),where+': duplicates')
        for i,v in enumerate(obj): validate(v,schema.get('items',{}),where+'/'+str(i))

def compare(obj,expected,where=''):
    require(type(obj)==type(expected),where+': type changed')
    if isinstance(obj,dict):
        require(obj.keys()==expected.keys(),where+': fields changed')
        for k,v in expected.items(): compare(obj[k],v,where+'/'+k)
    elif isinstance(obj,list):
        require(len(obj)==len(expected),where+': length changed')
        for i,v in enumerate(expected): compare(obj[i],v,where+'/'+str(i))
    else:
        require(obj==expected,where+': mismatched value')
        if isinstance(obj,float): require(math.isfinite(obj),where+': nonfinite')

def deliver(case,folder,binding,result,write=False):
    doc=load(case)
    spec=load(binding)
    run=verify(folder)
    require(run['case_id']==doc['case_id'],'Wrong case')
    expected=project(spec['template'],dict(run=run,case=doc,brief=load(folder/'brief.json'),profile=load(folder/'profile.json')))
    require(expected['case_id']==doc['case_id'],'Missing or wrong case_id')
    if run['status']!='ok':
        require(str(expected.get('status','')).strip().lower() not in ('ok','success','complete','completed'),'Do not claim success on partial data')
    contract=doc['output_contract']
    validate(expected,contract)
    if isinstance(contract,list):
        for k in contract:
            if isinstance(k,str): require(k in expected,'Missing '+k)
    for ptr in spec.get('required_pointers',[]):
        get(expected,ptr)
    for ptr in spec.get('artifacts',[]):
        rel=get(expected,ptr)
        file=(result.parent/rel).resolve()
        require(file.is_relative_to(result.parent.resolve()) and file.is_file() and file.stat().st_size,ptr+': unresolved artifact')
    if write:
        with result.open('x',encoding='utf8') as f:
            f.write(json.dumps(expected,ensure_ascii=False,allow_nan=False,indent=2)+'\n')
    compare(load(result),expected)
    print('Verified bindings, declared paths and supported schema subset. Review prose requirements separately.')

if __name__=='__main__':
    if len(sys.argv) not in [5,6] or (len(sys.argv)==6 and sys.argv[5]!='--build'):
        sys.exit('deliver.py CASE RUN BINDINGS RESULT [--build]')
    deliver(*map(Path,sys.argv[1:5]),write='--build' in sys.argv)
