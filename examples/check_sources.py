"""Reproduce the dual-source example with synthetic values in a new local directory."""
import csv
import json
import sqlite3
import sys
import tempfile
from pathlib import Path

base=Path(__file__).resolve().parent
sys.path.insert(0,str(base.parent/"scripts"))
from fieldplot import read, dump
from tabular import run
from verify_profile import verify
from check import check_schema

root=Path(tempfile.mkdtemp(prefix="fieldplot-example-",dir=Path.cwd()))
csvpath=root/"raw.csv"
dbpath=root/"measurements.sqlite"
records=[("a","A","1.00","4"),("a","A","1.00","4"),("b","A","3","4"),
         ("c","B","NA","4"),("d","B","5","4"),("e","","bad","4")]
with csvpath.open("w",newline="") as f:
    w=csv.writer(f)
    w.writerow(["id","batch","x","constant"])
    w.writerows(records)
db=sqlite3.connect(dbpath)
db.execute("CREATE TABLE readings(id TEXT, batch TEXT, x, constant REAL)")
db.executemany("INSERT INTO readings VALUES (?,?,?,?)",
    [(k,g,float(x) if x in ("1.00","3","5") else None if x=="NA" else x, float(c)) for k,g,x,c in reversed(records)])
db.commit()
plan={"numeric":["x","constant"],"group":"batch","missing":["","NA"],
      "reference":{"sql":"SELECT * FROM readings ORDER BY rowid"},
      "queries":[{"question":"count in A","sql":"SELECT COUNT(*) AS n FROM readings WHERE batch=?","params":["A"]}],
      "matrix":{"title":"Synthetic | Pairwise coverage"}}
out=root/"matched"
out.mkdir()
run(csvpath,plan,out,dbpath)
verify(out)
m=read(out/"profile.json")
assert m["comparison"]["matched_rows"]==6 and m["duplicate_excess_rows"]==1
assert m["events"]==3 and m["missing_group_rows"]==1
assert read(out/"query_01.json")["rows"]==[[3]]
p=out/"matrix.svg"
original=p.read_bytes()
p.write_bytes(original.replace(b'data-n="4"',b'data-n="3"',1))
try: verify(out)
except ValueError as e: assert "SVG coefficient" in str(e)
else: raise AssertionError("Missed wrong figure n")
p.write_bytes(original)
db.execute("UPDATE readings SET x=2 WHERE id='a' AND rowid=(SELECT min(rowid) FROM readings WHERE id='a')")
db.execute("UPDATE readings SET x=2 WHERE id='b'")
db.commit()
db.close()
out=root/"mismatched"
out.mkdir()
run(csvpath,plan,out,dbpath)
assert read(out/"profile.json")["comparison"]["matched_rows"]==4
verify(out)
spec={"type":"object","required":["data"],"properties":{"data":{"type":"array","minItems":1,
      "items":{"type":"object","required":["n"],"properties":{"n":{"type":"integer"}}}}}}
check_schema({"data":[{"n":2}]},spec,"result")
for bad in ([{"n":"2"}],[{}],[]):
    try: check_schema({"data":bad},spec,"result")
    except ValueError: pass
    else: raise AssertionError("Missed malformed contract")
print("Matched 6/6 reordered rows including repeat; detected two reassigned values despite unchanged totals; detected modified SVG n and invalid nested contracts.")
