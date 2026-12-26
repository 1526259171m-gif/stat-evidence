"""Read-only cross-checks. Run on each view, then on the actual case/result pair."""
from pathlib import Path
from collections import Counter, defaultdict
import json, math, csv, hashlib, statistics, sys, argparse

def read(p):
    return json.loads(p.read_text(encoding="utf-8-sig"),parse_constant=lambda s:fail(s))

def fail(x):
    raise ValueError(str(x))

def check(ok,msg):
    if not ok: fail(msg)

def same(a,b):
    check(math.isclose(float(a),float(b),rel_tol=1e-9,abs_tol=1e-10),f"Mismatch: {a} vs {b}")

def records(p):
    with p.open(encoding="utf-8",newline="") as f: return list(csv.DictReader(f))

def audit(d):
    hashes=read(d/"hashes.json")
    raw=read(d/"raw.json")
    s=read(d/"stats.json")
    view=read(d/"view.json")
    c=read(d/"plan.json")
    clean=records(d/"clean.csv")
    marks=records(d/"marks.csv")
    kind=view["decision"]["chart"]
    check(len(raw)==view["rows"] and len(clean)==view["observations"],"n changed")
    check(view["summary"]==s,"Summary stale")
    check(view["caption"]==(d/"caption.txt").read_text(encoding="utf-8").strip(),"Caption stale")
    series=defaultdict(list)
    for r in clean:
        i=int(r["record"])
        check(1<=i<=len(raw),"Invalid record number")
        row=raw[i-1]
        same(row[r["field"]],r["y"])
        check(r["field"] in (c.get("wide") or [c.get("y")]),"Wrong source column")
        group=r["field"] if c.get("wide") else str(row[c["group"]]) if c.get("group") else "All"
        check(group==r["series"],"Group mapping mismatch")
        if c.get("x") and not c.get("time_format"): same(row[c["x"]],r["x"])
        series[group].append(r)
    check(set(s)==set(series),"Series mismatch")
    point_ids=Counter()
    def ref(r): return (r["series"],r["field"],r["record"])
    expected=Counter(map(ref,clean))
    sums={g:math.fsum(float(r["y"]) for r in a) for g,a in series.items()}
    for g,a in series.items():
        y=[float(r["y"]) for r in a]
        t=s[g]
        check(t["n"]==len(y),"Incorrect group n")
        same(min(y),t["min"]); same(max(y),t["max"])
        same(statistics.fmean(y),t["mean"]); same(statistics.median(y),t["median"])
        if len(y)>1:
            q=statistics.quantiles(y,method="inclusive")
            same(q[0],t["q1"]); same(q[2],t["q3"]); same(statistics.stdev(y),t["sd"])
        if kind=="share": same(100*sums[g]/sum(sums.values()),t["percent"])
    byref={ref(r):r for r in clean}
    rank=Counter()
    for m in marks:
        g=m["series"]
        e=m["element"]
        if e in ("pair","observation","time","rank"):
            k=(g,m["field"],m["records"])
            r=byref[k]
            point_ids[k]+=1
            if e=="rank":
                rank[g]+=1
                same(m["x"],r["y"]); same(m["y"],rank[g]/s[g]["n"])
            else:
                same(m["y"],r["y"])
                if e in ("pair","time"): same(m["x"],r["x"])
        elif e=="start":
            same(m["x"],s[g]["min"]);same(m["y"],0)
        else:
            check(Counter(m["records"].split("|"))==Counter(r["record"] for r in series[g]),"Aggregate provenance")
            if e=="share": same(m["x"],s[g]["percent"])
            else: same(m["y"],s[g][e])
    if kind!="share": check(point_ids==expected,"Dropped or repeated observations")
    else: check(Counter(m["series"] for m in marks)==Counter(s.keys()),"Missing shares")
    check(len(marks)==view["audit"]["verified_coordinates"],"Coordinate count")
    for name,h in hashes.items():
        check(Path(name).name==name and hashlib.sha256((d/name).read_bytes()).hexdigest()==h,"File changed: "+name)
    print(f"OK {d}: {len(clean)} values, {len(marks)} coordinates, {len(hashes)} hashes. Review: {view['uncertainty']}")

def check_schema(value, schema, path):
    if not isinstance(schema, dict):
        return
    types = {"object": dict, "array": list, "string": str, "number": (int,float),
             "integer": int, "boolean": bool, "null": type(None)}
    expected = schema.get("type")
    if isinstance(expected, (str,list)):
        choices = [expected] if isinstance(expected,str) else expected
        if choices and all(isinstance(t,str) and t in types for t in choices):
            check(any(isinstance(value,types[t]) and not (t in ("number","integer") and isinstance(value,bool))
                      for t in choices), f"{path}: expected {choices}")
    if isinstance(schema.get("enum"),list):
        check(value in schema["enum"], f"{path}: outside enum")
    if isinstance(value,dict):
        required = schema.get("required",[])
        if isinstance(required,list):
            for key in required:
                if isinstance(key,str):
                    check(key in value, f"{path}: missing {key}")
        properties = schema.get("properties",{})
        if isinstance(properties,dict):
            for key in properties.keys() & value.keys():
                check_schema(value[key],properties[key],f"{path}.{key}")
            if schema.get("additionalProperties") is False:
                check(set(value)<=set(properties),f"{path}: unexpected fields {set(value)-set(properties)}")
    if isinstance(value,list):
        for key,ok in (("minItems",lambda n: len(value)>=n),("maxItems",lambda n: len(value)<=n)):
            if isinstance(schema.get(key),int):
                check(ok(schema[key]),f"{path}: {key} {schema[key]}")
        for i,entry in enumerate(value):
            check_schema(entry,schema.get("items"),f"{path}[{i}]")


def contract(case,result):
    src=read(case)
    out=read(result)
    check("case_id" in src and src["case_id"]==out.get("case_id"),"case_id mismatch")
    spec=src.get("output_contract")
    print("Original output_contract:",json.dumps(spec,ensure_ascii=False))
    check_schema(out,spec,"result")
    keys=None
    if isinstance(spec,list): keys=spec
    if isinstance(spec,dict):
        for k in ("required","required_fields","fields","required_keys"):
            if isinstance(spec.get(k),(list,dict)):
                keys=list(spec[k])
                break
        if keys is None and "properties" not in spec and all(k.isidentifier() for k in spec):
            print("Inspect direct keys manually:", list(spec))
    if keys and all(isinstance(k,str) and k.isidentifier() for k in keys):
        check(not set(keys)-set(out),"Missing fields: "+str(set(keys)-set(out)))
        print("Top-level keys present. Check values and nested contracts manually.")
    else: print("No unambiguous key list. Manually map ALL output fields.")
    print("Submitted keys:",list(out))

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("views",nargs="*",type=Path)
    p.add_argument("--contract",nargs=2,type=Path,metavar=("CASE","RESULT"))
    args=p.parse_args()
    if not args.views and not args.contract: p.error("Provide view directories and/or --contract CASE RESULT")
    for d in args.views: audit(d)
    if args.contract: contract(*args.contract)
