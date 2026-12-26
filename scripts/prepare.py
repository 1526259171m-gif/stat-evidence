"""Inspect a case, take a first inventory and prepare editable plans. Never infer scientific units."""
import argparse,json
from pathlib import Path
from deliver import load
from source import records,dump
from contract import scaffold

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('case',type=Path)
    parser.add_argument('data',type=Path)
    parser.add_argument('work',type=Path)
    parser.add_argument('--mirror',type=Path)
    parser.add_argument('--source',type=Path,help='JSON with source and/or mirror_source settings, including table, sheet, query, headers, rename')
    parser.add_argument('--headers',nargs='+',help='All real column names in headerless text, in order')
    args=parser.parse_args()
    case=load(args.case)
    settings=load(args.source) if args.source else {}
    opts=settings.get('source',{})
    if args.headers:
        if 'headers' in opts: parser.error('Supply headers once')
        opts['headers']=args.headers
    w=args.work
    w.mkdir(exist_ok=True,parents=True)
    dest=[w/name for name in ['inventory.json','plan.draft.json','bindings.draft.json']]
    if any(f.exists() for f in dest):parser.error('Use a new work directory to keep prior drafts')
    inventory={'case_id':case['case_id'],'output_contract':case['output_contract'],'case_fields':list(case.keys())}
    data,raw=records(args.data,opts,True)
    inventory['source']=data
    if args.mirror: inventory['mirror']=records(args.mirror,settings.get('mirror_source',{}),True)[0]
    dump(dest[0],inventory)
    dump(dest[2],scaffold(case['output_contract'],case['case_id']))
    if not raw or data.get('header_warning'):
        print(json.dumps(dict(status='review source',reason=data.get('header_warning','Choose a table, query or sheet with --source'),inventory=str(dest[0]))))
        return 2
    fields={}
    for k,s in data['fields'].items():
        numeric=s['numeric']>0 and s['numeric']==data['n']-s['blank']
        fields[k]=dict(type='number',unit='?') if numeric else dict(type='review')
    plan=dict(case_id=case['case_id'],source=opts,source_ref='',independent_unit='',key=[],duplicates='keep',fields=fields,
        alpha=.05,seed=202612,adjust='holm',analyses=[])
    if args.mirror: plan['mirror_source']=settings.get('mirror_source',{})
    dump(dest[1],plan)
    print(json.dumps(dict(status='draft only',files=[str(f) for f in dest],n=data['n'],columns=data['columns'],
        tables=list(inventory.get('mirror',{}).get('tables',{})),next='Read actual data dictionary. Confirm field types, missing codes, units, group labels, independence, jobs, hypotheses, query, and output map.'),ensure_ascii=False))
    return 0
if __name__=='__main__':raise SystemExit(main())
