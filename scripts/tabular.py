"""Profile an actual table, reconcile a second source, and retain pairwise evidence."""
import argparse
import csv
import json
import math
import shutil
import statistics as st
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path

from fieldplot import database, dump, getraw, need, read, sha, table


def normalized(value, numeric, missing):
    if value is None or str(value).strip() in missing:
        return ("missing", "")
    if not numeric:
        return ("text", str(value))
    try:
        number = Decimal(str(value).strip())
        if number.is_finite() and math.isfinite(float(number)):
            return ("number", number)
    except (InvalidOperation, OverflowError, ValueError):
        pass
    return ("invalid", str(value))


def snapshot(source, dest):
    if source.suffix.lower() in (".db", ".db3", ".sqlite", ".sqlite3"):
        import sqlite3
        original = database(source)
        target = sqlite3.connect(dest)
        try:
            original.backup(target)
        finally:
            original.close()
            target.close()
    else:
        shutil.copyfile(source, dest)


def compare_sources(rows, other, fields, numeric, missing, dest):
    def index(records):
        groups = defaultdict(list)
        for i, row in enumerate(records, 1):
            key = tuple(normalized(row[k], k in numeric, missing) for k in fields)
            groups[key].append(i)
        return groups
    left, right = index(rows), index(other)
    diffs = []
    for key in dict.fromkeys([*left, *right]):
        a, b = left.get(key, []), right.get(key, [])
        if len(a) != len(b):
            diffs.append(dict(values=[str(v) if t == "number" else v for t,v in key],
                              types=[t for t,v in key], primary_records=a, reference_records=b,
                              primary_count=len(a), reference_count=len(b)))
    dump(dest / "source_differences.json", {"columns": fields, "differences": diffs})
    return {"fields": fields, "primary_rows": len(rows), "reference_rows": len(other),
            "matched_rows": sum(min(len(v), len(right.get(k, []))) for k,v in left.items()),
            "equivalent_on_selected_fields": not diffs, "discrepant_row_patterns": len(diffs)}


def stats(values):
    if not values:
        return dict.fromkeys(("min", "q1", "median", "q3", "max", "mean", "sd"))
    q = st.quantiles(values, n=4, method="inclusive") if len(values) > 1 else values * 3
    return dict(min=min(values), q1=q[0], median=q[1], q3=q[2], max=max(values),
                mean=st.fmean(values), sd=st.stdev(values) if len(values)>1 else None)


def pairs(rows, fields, group, dest):
    cohorts = {("overall", ""): list(enumerate(rows, 1))}
    if group:
        for i, row in enumerate(rows, 1):
            if row[group] is not None:
                cohorts.setdefault(("group", str(row[group])), []).append((i, row))
    summaries, correlations = [], []
    for (scope, label), cohort in cohorts.items():
        for i, x in enumerate(fields):
            values = [r[x] for _,r in cohort if r[x] is not None]
            summaries.append(dict(scope=scope, group=label, field=x, total=len(cohort),
                                  n=len(values), missing_or_invalid=len(cohort)-len(values), **stats(values)))
            for y in fields[:i+1]:
                matched = [(k,r[x],r[y]) for k,r in cohort if r[x] is not None and r[y] is not None]
                xs, ys = [v[1] for v in matched], [v[2] for v in matched]
                n = len(matched)
                reason = "fewer than 3 pairs" if n<3 else "constant field" if min(xs)==max(xs) or min(ys)==max(ys) else ""
                corr = None if reason else st.correlation(xs, ys)
                correlations.append(dict(scope=scope, group=label, x=x, y=y, n=n,
                                         pearson_r=corr, undefined_reason=reason,
                                         source_records="|".join(str(v[0]) for v in matched)))
    table(dest/"summary.csv", summaries)
    table(dest/"pairs.csv", correlations)
    return summaries, correlations


def run_queries(dbpath, specifications, dest):
    conn = database(dbpath)
    index = []
    try:
        for i, spec in enumerate(specifications, 1):
            sql = spec["sql"].strip()
            need(sql.lower().startswith(("select","with")), "Use read-only SELECT or WITH")
            args = spec.get("params", [])
            cur = conn.execute(sql, args)
            names = [v[0] for v in cur.description]
            need(len(names)==len(set(names)), "Use unique query aliases")
            name = f"query_{i:02d}.csv"
            with (dest/name).open("w",encoding="utf-8",newline="") as out:
                writer = csv.writer(out)
                writer.writerow(names)
                records=cur.fetchall()
                writer.writerows(records)
            dump(dest/f"query_{i:02d}.json",dict(question=spec.get("question"), sql=sql,
                 params=args, columns=names, rows=records))
            index.append(dict(question=spec.get("question"), table=name, n=len(records)))
    finally:
        conn.close()
    return index


def run(source, plan, dest, reference):
    import sqlite3
    import sys
    datafile = dest/("primary"+source.suffix)
    snapshot(source, datafile)
    rows = getraw(datafile, plan)
    fields = list(rows[0])
    numeric = plan["numeric"]
    group = plan.get("group")
    need(isinstance(numeric,list) and numeric and len(numeric)==len(set(numeric)) and
         set(numeric)<=set(fields), "numeric must list distinct actual measurement fields")
    need(group is None or (group in fields and group not in numeric), "Group is a categorical field")
    missing = set(plan.get("missing",["","NA","N/A","null","NaN"]))
    need(isinstance(plan.get("missing",[]),list) and all(isinstance(v,str) for v in missing), "Declare string missing codes")
    clean, events = [], []
    for i, row in enumerate(rows, 1):
        output = {}
        for k, value in row.items():
            kind, val = normalized(value,k in numeric,missing)
            if kind in ("missing","invalid"):
                events.append(dict(record=i, field=k, raw=value, reason=kind, action="set cell to null; retain row"))
                output[k]=None
            else:
                output[k]=float(val) if kind=="number" else val
        clean.append(output)
    table(dest/"clean.csv", clean)
    table(dest/"changes.csv", events, ["record","field","raw","reason","action"])
    duplicates=Counter(tuple(normalized(r[k],k in numeric,missing) for k in fields) for r in rows)
    summary, correlations=pairs(clean, numeric, group, dest)
    comparison = None
    sql_db = datafile if plan.get("sql") else None
    ref_copy = None
    if reference:
        ref_copy = dest/("reference"+reference.suffix)
        snapshot(reference, ref_copy)
        spec=plan.get("reference", {})
        other=getraw(ref_copy,spec)
        selected=spec.get("compare_fields", fields)
        need(selected and len(set(selected))==len(selected) and set(selected)<=set(fields)&set(other[0]), "Check reference column aliases and compare_fields")
        comparison=compare_sources(rows,other,selected,numeric,missing,dest)
        if spec.get("sql"):
            sql_db=ref_copy
    need(not plan.get("queries") or sql_db, "Supply SQLite input with extraction SQL for queries")
    queries=run_queries(sql_db,plan["queries"],dest) if plan.get("queries") else []
    dump(dest/"plan.json",plan)
    for name in ("tabular.py","fieldplot.py","matrix.py","verify_profile.py"):
        shutil.copyfile(Path(__file__).with_name(name),dest/name)
    info=dict(case_id=plan.get("case_id"),source=plan.get("source_note"),
              rows=len(rows), fields=fields, numeric=numeric, units=plan.get("units",{}),
              versions=dict(python=sys.version.split()[0],sqlite=sqlite3.sqlite_version),
              snapshot=datafile.name, snapshot_sha256=sha(datafile), original_sha256=sha(source),
              reference_snapshot=ref_copy.name if ref_copy else None,
              reference_sha256=sha(ref_copy) if ref_copy else None,
              events=len(events), duplicate_excess_rows=sum(v-1 for v in duplicates.values()),
              duplicate_policy="Retain rows; duplicates use normalized full-row values",
              missing_group_rows=sum(r[group] is None for r in clean) if group else 0,
              comparison=comparison, queries=queries, group=group,
              input_order="1-based record in primary snapshot or ordered primary SELECT",
              replay=f'python tabular.py "{datafile.name}" plan.json replay'+(f' --reference "{ref_copy.name}"' if ref_copy else ""))
    if plan.get("matrix"):
        from matrix import render
        info["matrix"] = render(correlations, numeric, plan["matrix"], dest)
    dump(dest/"profile.json",info)
    print(json.dumps({k:info[k] for k in ("rows","events","duplicate_excess_rows","comparison")},ensure_ascii=False))


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source",type=Path)
    cli.add_argument("plan",type=Path)
    cli.add_argument("out",type=Path)
    cli.add_argument("--reference",type=Path)
    args=cli.parse_args()
    args.out.mkdir(parents=True,exist_ok=True)
    need(not any(args.out.iterdir()),"Choose an empty output directory")
    try:
        run(args.source,read(args.plan),args.out,args.reference)
    except Exception as exc:
        dump(args.out/"failure.json",dict(status="failed",error=type(exc).__name__,reason=str(exc)))
        raise
