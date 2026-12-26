"""Independently reconstruct every reported correlation and read the exported SVG cells."""
import argparse
import csv
import math
import xml.etree.ElementTree as ET
from pathlib import Path
from collections import Counter
from fieldplot import read, getraw, need, sha


def items(path):
    with path.open(encoding="utf-8",newline="") as handle:
        return list(csv.DictReader(handle))


def verify(directory):
    meta = read(directory/"profile.json")
    plan = read(directory/"plan.json")
    source = directory/meta["snapshot"]
    need(sha(source)==meta["snapshot_sha256"],"Snapshot hash changed")
    raw = getraw(source,plan)
    clean = items(directory/"clean.csv")
    need(len(raw)==len(clean)==meta["rows"],"Row count changed")
    missing = set(plan.get("missing",["","NA","N/A","null","NaN"]))
    def value(obj):
        if obj is None or str(obj).strip() in missing:
            return None
        try:
            v = float(obj)
            return v if math.isfinite(v) else None
        except (TypeError,ValueError,OverflowError):
            return None
    for i,(original,actual) in enumerate(zip(raw,clean),1):
        for field in meta["numeric"]:
            expected=value(original[field])
            need((expected is None and actual[field]=="") or
                 (expected is not None and actual[field]!="" and float(actual[field])==expected),
                 f"clean.csv record {i}, field {field}")
    group=meta["group"]
    cohorts={("overall",""): list(range(1,len(raw)+1))}
    if group:
        for i,row in enumerate(raw,1):
            label=row[group]
            if label is not None and str(label).strip() not in missing:
                cohorts.setdefault(("group",str(label)),[]).append(i)
    reported={}
    fields=meta["numeric"]
    for cell in items(directory/"pairs.csv"):
        scope=(cell["scope"],cell["group"])
        x,y=cell["x"],cell["y"]
        key=(*scope,x,y)
        ids=[i for i in cohorts[scope] if value(raw[i-1][x]) is not None and value(raw[i-1][y]) is not None]
        need(cell["source_records"]=="|".join(map(str,ids)) and len(ids)==int(cell["n"]),f"Pair membership {key}")
        a=[value(raw[i-1][x]) for i in ids]
        b=[value(raw[i-1][y]) for i in ids]
        if len(ids)<3 or max(a)==min(a) or max(b)==min(b):
            need(cell["pearson_r"]=="" and cell["undefined_reason"],f"Undefined correlation {key}")
        else:
            u,v=math.fsum(a)/len(a),math.fsum(b)/len(b)
            da,db=[k-u for k in a],[k-v for k in b]
            expected=math.fsum(p*q for p,q in zip(da,db))/(math.hypot(*da)*math.hypot(*db))
            need(math.isclose(expected,float(cell["pearson_r"]),abs_tol=1e-10),f"Correlation {key}")
        need(key not in reported, f"Repeated pair {key}")
        reported[key]=cell
    expect={(*scope,x,y) for scope in cohorts for i,x in enumerate(fields) for y in fields[:i+1]}
    need(set(reported)==expect,"Missing or extra pair")
    count=0
    if "matrix" in meta:
        m=meta["matrix"]
        from matrix import tone
        svg=ET.parse(directory/m["figure"])
        cells=svg.findall(".//{*}rect[@data-x]")
        labels={(float(t.get("x")),float(t.get("y"))):t.text for t in svg.findall(".//{*}text")}
        actual=Counter()
        for node in cells:
            x,y=node.get("data-x"),node.get("data-y")
            actual[(x,y)]+=1
            prefix=(m["scope"],m["group"])
            c=reported.get((*prefix,x,y)) or reported[(*prefix,y,x)]
            need(node.get("data-r")==c["pearson_r"] and node.get("data-n")==c["n"],"SVG coefficient differs")
            r=float(c["pearson_r"]) if c["pearson_r"] else None
            cx=float(node.get("x"))+float(node.get("width"))/2
            cy=float(node.get("y"))+float(node.get("height"))/2
            need(node.get("fill")==tone(r),f"SVG fill differs at {x}, {y}")
            need(labels.get((cx,cy-1))==("NA" if r is None else f"{r:.2f}"),f"SVG label differs at {x}, {y}")
            need(labels.get((cx,cy+13))==f"n={c['n']}",f"SVG pair count differs at {x}, {y}")
        need(actual==Counter((x,y) for i,x in enumerate(m["order"]) for y in m["order"][:i+1]),"SVG cell coverage")
        count=len(cells)
    print(f"OK: {len(raw)} source records, {len(reported)} cohort/field pairs, {count} SVG cells")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory",type=Path)
    verify(parser.parse_args().directory)
