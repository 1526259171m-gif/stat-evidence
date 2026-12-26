"""Normalize field inventories, prepare an editable map and audit actual deliverables."""
import json,math
from pathlib import Path
from source import dump,digest

def pointer(key):
    return str(key).replace('~','~0').replace('/','~1')

def names(items):
    if isinstance(items,str): return [items]
    if isinstance(items,dict): return list(items)
    return [x if isinstance(x,str) else x.get('name',x.get('field',x.get('key')))
            for x in items if isinstance(x,(str,dict))] if isinstance(items,list) else []

def normalize(raw,root=True):
    if isinstance(raw,list): raw={'fields':raw}
    if isinstance(raw,str) and raw.lower() in ('string','number','array','integer','object','boolean','null'):
        return {'type':raw.lower()}
    if not isinstance(raw,dict): return {}
    schema=dict(raw)
    props={}
    req=[]
    for key in ('required','required_fields'):
        value=raw.get(key)
        if isinstance(value,(dict,list)):
            req+=names(value)
            if isinstance(value,dict): props.update(value)
            elif isinstance(value,list):
                for x in value:
                    if isinstance(x,dict) and names([x])[0]: props[names([x])[0]]=x
    fields=raw.get('fields')
    if isinstance(fields,list):
        for field in fields:
            if not isinstance(field,(str,dict)): continue
            name=names([field])[0]
            if not name: continue
            spec=field if isinstance(field,dict) else {}
            props[name]=spec
            if spec.get('required') is not False: req.append(name)
    elif isinstance(fields,dict):
        props.update(fields)
        req.extend(k for k,v in fields.items() if not isinstance(v,dict) or v.get('required') is not False)
    if isinstance(raw.get('properties'),dict): props.update(raw['properties'])
    if root and not set(raw)&{'fields','required','required_fields','properties','type','items','oneOf','anyOf','allOf','$ref','$schema'}:
        props.update(raw)
        req+=list(raw)
    if root or props or req or raw.get('type')=='object':
        schema['required']=list(dict.fromkeys(k for k in req if isinstance(k,str)))
        schema['properties']={k:normalize(v,False) for k,v in props.items()}
    if isinstance(schema.get('items'),dict): schema['items']=normalize(schema['items'],False)
    return schema

def check_schema(value,raw):
    from deliver import validate
    schema=normalize(raw)
    validate(value,schema)
    if isinstance(raw,dict) and any(k in raw for k in ('$schema','properties','oneOf','anyOf','allOf','$ref')):
        try:
            import jsonschema
        except ImportError:
            return 'Built-in subset only. Review unsupported keywords before delivery.'
        def refs(t):
            if isinstance(t,list): return any(refs(v) for v in t)
            if not isinstance(t,dict): return False
            return any((k in ('$ref','$dynamicRef') and not str(v).startswith('#')) or refs(v) for k,v in t.items())
        if refs(raw): return 'Built-in subset only. External schema references are not fetched.'
        jsonschema.validate(value,raw)
        return 'Built-in field checks and jsonschema'
    return 'Field inventory and built-in subset. Review prose manually.'

def scaffold(raw,case_id):
    schema=normalize(raw)
    paths=[]
    def shape(s,path):
        if path=='/case_id':return {'$from':'/case/case_id'}
        if 'const' in s:return s['const']
        props=s.get('properties',{})
        slots=list(dict.fromkeys([*s.get('required',[]),*props]))
        if slots:
            d={}
            for k in slots:
                sub=path+'/'+pointer(k)
                if k in s.get('required',[]):paths.append(sub)
                d[k]=shape(props.get(k,{}),sub)
            return d
        return {'$need':path,'expected':s.get('type','review case')}
    result=shape(schema,'')
    if not isinstance(result,dict) or '$need' in result: result={}
    result['case_id']={'$from':'/case/case_id'}
    return dict(template=result,required_pointers=paths,artifacts=[])

def check_document(doc,obj,root,paths=()):
    if obj.get('case_id')!=doc['case_id']:raise ValueError('Missing or incorrect case_id')
    def visit(o,path=''):
        if isinstance(o,dict):
            if '$need' in o or '$from' in o:raise ValueError('Unresolved field '+path)
            for k,v in o.items(): visit(v,path+'/'+pointer(k))
        elif isinstance(o,list):
            for i,v in enumerate(o):visit(v,path+'/'+str(i))
        elif isinstance(o,float) and not math.isfinite(o): raise ValueError('Non-finite number '+path)
    visit(obj)
    scope=check_schema(obj,doc['output_contract'])
    from deliver import get
    files={}
    for ptr in paths:
        rel=get(obj,ptr)
        if not isinstance(rel,str) or not rel.strip() or Path(rel).is_absolute():raise ValueError('Use relative artifact path at '+ptr)
        file=(root/rel).resolve()
        if not (file.is_relative_to(root.resolve()) and file.is_file() and file.stat().st_size):raise ValueError('Unresolved artifact '+ptr)
        files[rel]=digest(file)
    return dict(schema_check=scope,checked_artifacts=files)

if __name__=='__main__':
    import argparse
    from deliver import load
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('case',type=Path)
    cli.add_argument('result',type=Path,nargs='?')
    cli.add_argument('--artifact',action='append',default=[])
    args=cli.parse_args()
    doc=load(args.case)
    if args.result: print(json.dumps(check_document(doc,load(args.result),args.result.parent,args.artifact),ensure_ascii=False))
    else: print(json.dumps(scaffold(doc['output_contract'],doc['case_id']),ensure_ascii=False,indent=2))
