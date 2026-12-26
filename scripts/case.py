"""Minimal case runner. All file, unit, hypothesis and output mappings come from the case."""
from pathlib import Path
import argparse,sys,shutil,json
from deliver import load,deliver,require
from verify import verify
from run import run
from source import dump,records
from contract import normalize,scaffold

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('case',type=Path)
    parser.add_argument('data',type=Path,nargs='?')
    parser.add_argument('plan',type=Path,nargs='?')
    parser.add_argument('out',type=Path,nargs='?')
    parser.add_argument('--mirror',type=Path)
    parser.add_argument('--bindings',type=Path)
    opts=parser.parse_args()
    doc=load(opts.case)
    case=doc['case_id']
    schema=normalize(doc['output_contract'])
    fields=list(dict.fromkeys([*schema.get('required',[]),*schema.get('properties',{})]))
    if not opts.out:
        print(json.dumps(dict(case_id=case,contract_hints=fields,output_contract=doc['output_contract'],
                             case_keys=list(doc)),ensure_ascii=False,indent=2))
        if opts.data:
            cfg=load(opts.plan) if opts.plan else {}
            for path,key in [(opts.data,'source'),(opts.mirror,'mirror_source')]:
                if path: print(json.dumps(records(path,cfg.get(key,{}),True)[0],ensure_ascii=False,indent=2))
        return 0
    out=opts.out
    out.mkdir(exist_ok=True,parents=True)
    root=out/'run'
    require(not root.exists() and not (out/'result.json').exists(),'Use a fresh output location or call deliver.py for an existing run')
    p=load(opts.plan)
    require(p['case_id']==case,'Case id mismatch')
    try:
        rc=run(opts.data,opts.plan,root,opts.mirror)
        r=verify(root)
    except Exception as exc:
        dump(out/'review.json',dict(case_id=case,status='failed',error=str(exc),stage='run or verify',
             recovery='Inspect run/failure.json, source, units, dependencies, and any saved partial artifacts.'))
        raise
    review=dict(case_id=case,status=r['status'],contract_hints=fields,
                scope='Selected numerical and file checks passed. Review scientific assumptions and literal task requirements.',
                bindings='not supplied',review='run/brief.json',issues=[dict(id=a['id'],error=a.get('error'),alerts=a.get('alerts'))
                      for a in r['analyses'] if a['status']!='ok'])
    dump(out/'review.json',review)
    if not opts.bindings and 'delivery' in p:
        opts.bindings=out/'bindings.json'
        require(not opts.bindings.exists(),'Existing bindings.json')
        dump(opts.bindings,p['delivery'])
    if opts.bindings:
        try:
            if opts.bindings.resolve()!=(out/'bindings.json').resolve():
                require(not (out/'bindings.json').exists(),'Existing bindings.json')
            review['checks']=deliver(opts.case,root,opts.bindings,out/'result.json',True)
            if opts.bindings.resolve()!=(out/'bindings.json').resolve():
                require(not (out/'bindings.json').exists(),'Existing bindings.json')
                shutil.copyfile(opts.bindings,out/'bindings.json')
            review['bindings']='checked against source values and supported schema'
        except Exception as exc:
            review['status']='partial'
            review['bindings']='failed'
            review['error']=str(exc)
            dump(out/'review.json',review)
            raise
        dump(out/'review.json',review)
    else:
        rc=2
        review.update(status='partial',analysis_status=r['status'],bindings='required before release',
                      next_step='Complete binding.draft.json using run/answers.json, run deliver.py, then verify result.json.')
        dump(out/'review.json',review)
        dump(out/'binding.draft.json',scaffold(doc['output_contract'],case))
        print('Evidence saved. Complete the original contract in result.json. Use deliver.py or a custom adapter.')
    print(json.dumps(review,ensure_ascii=False))
    return rc

if __name__=='__main__': sys.exit(main())
