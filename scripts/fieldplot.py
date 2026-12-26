"""Fieldplot 1.0 | Inspect, select, render, and audit a single scientific view."""
from pathlib import Path
import argparse, csv, json, math, sys, shutil, sqlite3, hashlib, datetime, os
from collections import Counter, defaultdict

def read(p):
    return json.loads(Path(p).read_text(encoding="utf-8-sig"))

def dump(p, obj):
    Path(p).write_text(json.dumps(obj, ensure_ascii=False, indent=2,
                                  allow_nan=False, default=str)+"\n", encoding="utf-8")

def table(p, records, fields=None):
    with p.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields or list(records[0]))
        w.writeheader()
        w.writerows(records)

def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def need(condition, message):
    if not condition:
        raise ValueError(message)

def database(p):
    conn = sqlite3.connect(p.resolve().as_uri()+"?mode=ro", uri=True)
    conn.execute("PRAGMA query_only=ON")
    conn.execute("PRAGMA trusted_schema=OFF")
    return conn

def getraw(p, plan, inspect=False):
    if p.suffix.lower() in (".db", ".sqlite", ".sqlite3", ".db3") or plan.get("sql"):
        db = database(p)
        try:
            schema = dict(db.execute("SELECT name,sql FROM sqlite_master WHERE type IN ('table','view')"))
            if inspect and not plan.get("sql"):
                return {"schema":schema}
            sql = plan.get("sql","")
            need(sql.lstrip().lower().startswith(("select","with")), "Supply a read-only SELECT with explicit ORDER BY")
            cur = db.execute(sql)
            header = [c[0] for c in cur.description]
            body = cur.fetchall()
        finally:
            db.close()
    elif p.suffix.lower()==".json":
        rows = read(p)
        for k in plan.get("keys",[]):
            rows = rows[k]
        need(isinstance(rows,list) and rows and all(isinstance(row,dict) for row in rows),
             "Set keys to the JSON path of an array of records")
        header = list(dict.fromkeys(k for row in rows for k in row))
        body = [[r.get(k) for k in header] for r in rows]
    else:
        with p.open(encoding=plan.get("encoding","utf-8-sig"), newline="") as f:
            rows = csv.reader(f, delimiter=plan.get("sep","\t" if p.suffix.lower()==".tsv" else ","), strict=True)
            header = next(rows,[])
            body = list(rows)
    need(header and all(k.strip() for k in header) and len(header)==len(set(header)),
         "Missing/duplicate headers; check delimiter or SQL aliases")
    need(body, "No data rows or empty query")
    for i,row in enumerate(body,1):
        need(len(row)==len(header), f"Bad field count in record {i}")
    records = [dict(zip(header,row)) for row in body]
    if inspect:
        report = {"records":len(body),"sha256":sha(p),"columns":{}}
        for h in header:
            vals = [str(r[h]) for r in records if r[h] is not None and str(r[h]).strip()]
            def numeric(s):
                try: return math.isfinite(float(s))
                except ValueError: return False
            report["columns"][h] = dict(nonblank=len(vals),distinct=len(set(vals)),
                                       numeric=sum(map(numeric,vals)), examples=list(dict.fromkeys(vals))[:3])
        return report
    return records

def choose(c):
    goal = c.get("goal","auto")
    need(not c.get("time_format") or goal in ("auto","trend"),"time_format requires a trend")
    need(isinstance(c.get("missing",[]),list),"Provide missing codes as a JSON list")
    need(isinstance(c.get("deduplicate",False),bool),"deduplicate must be boolean")
    if goal=="auto":
        goal = ("trend" if c.get("time_format") else "association" if c.get("x")
                else "compare" if c.get("group") or c.get("wide") else "distribution")
    rules = {
        "distribution":("ecdf","Empirical CDF shows every observation and quantile without bins",
                        "Histogram depends on bin edges; a smoothed density can conceal ties"),
        "association":("scatter","Two continuous coordinates preserve pairing and reveal clusters",
                       "A fitted line alone hides dispersion; connecting unordered rows suggests a sequence"),
        "compare":("strip","Raw points with median and IQR preserve spread, ties and small samples",
                   "Mean bars conceal unequal group size and within-group variation"),
        "trend":("line","Ordered positions preserve elapsed time; gaps at missing measurements",
                 "Unordered bars conceal interval lengths; avoid joining unrelated units"),
        "composition":("share","Zero-based horizontal bars encode fraction of a defined nonnegative total",
                       "Angles and areas make similar shares hard to compare")}
    need(goal in rules,"Unknown goal")
    kind, why, avoid = rules[goal]
    return dict(goal=goal, chart=kind, why=why, avoid=avoid)


def prepare(rows, c, kind):
    xs, group, wide = c.get("x"), c.get("group"), c.get("wide")
    ys = wide or [c.get("y")]
    need(not wide or (isinstance(wide,list) and not group and "y" not in c and len(set(wide))==len(wide)),
         "Wide needs distinct same-unit fields instead of group/y")
    need(bool(xs)==(kind in ("scatter","line")), "Set x only for association or trend")
    need(kind not in ("share","strip") or group or wide,"Specify a category or wide array")
    fields = ys + [v for v in (xs,group,c.get("id")) if v]
    need(all(f in rows[0] for f in fields), f"Expected {fields}, found {list(rows[0])}")
    need(len(set(fields))==len(fields), "Conflicting field roles")
    missing = {str(v).strip() for v in c.get("missing",["","NA","N/A","null","NaN"])}
    out, log, gaps = [],[],defaultdict(list)
    seen, ids = {}, set()
    def convert(v):
        if v is None or str(v).strip() in missing:
            raise ValueError("missing")
        try:
            z = float(v)
            if math.isfinite(z): return z
        except (TypeError,ValueError): pass
        raise ValueError("not finite numeric")
    for i,r in enumerate(rows,1):
        key = json.dumps(r,ensure_ascii=False,default=str)
        duplicate = seen.get(key)
        seen.setdefault(key,i)
        sid = r[c["id"]] if c.get("id") else i
        def issue(field,reason,action):
            log.append(dict(record=i,source_id=sid,field=field,issue=reason,action=action))
        if duplicate:
            issue("*",f"exact duplicate of record {duplicate}","exclude" if c.get("deduplicate") else "retain")
            if c.get("deduplicate"): continue
        if c.get("id") and (sid in ids or sid is None or str(sid).strip() in missing):
            issue(c["id"],"missing or repeated id","retain; inspect key")
        ids.add(sid)
        for y in ys:
            g = y if wide else r[group] if group else "All"
            if g is None or str(g).strip() in missing:
                issue(group or y,"missing category","exclude"); continue
            g = str(g)
            x = None
            if xs:
                try:
                    if c.get("time_format"):
                        dt = datetime.datetime.strptime(str(r[xs]),c["time_format"])
                        if dt.tzinfo: dt = dt.astimezone(datetime.timezone.utc).replace(tzinfo=None)
                        x = (dt-datetime.datetime(1970,1,1)).total_seconds()/86400
                    else: x = convert(r[xs])
                except ValueError as e:
                    issue(xs,str(e),"exclude"); continue
            try: val = convert(r[y])
            except ValueError as e:
                issue(y,str(e),"exclude")
                if kind=="line": gaps[g].append(x)
                continue
            for f,z in [(xs,x),(y,val)]:
                if f and f in c.get("bounds",{}):
                    lo,hi = c["bounds"][f]
                    if (lo is not None and z<lo) or (hi is not None and z>hi):
                        issue(f,"outside dictionary bounds","retain; review")
            out.append(dict(record=i,source_id=sid,field=y,series=g,x=x,y=val))
    return out,log,gaps

def describe(data, kind, np):
    def summary(a):
        v = np.array([r["y"] for r in a])
        n = len(v)
        q1,med,q3 = np.percentile(v,[25,50,75])
        s = dict(n=n,min=float(v.min()),q1=float(q1),median=float(med),q3=float(q3),
                 max=float(v.max()),mean=float(v.mean()),sd=float(v.std(ddof=1)) if n>1 else None)
        if kind=="scatter":
            x = np.array([r["x"] for r in a])
            s["pearson_r"] = float(np.corrcoef(x,v)[0,1]) if n>=3 and np.ptp(x)>0 and np.ptp(v)>0 else None
        if kind=="share": s["sum"] = float(v.sum())
        return s
    return {g:summary(a) for g,a in data.items()}

def check_artists(artists,marks,np):
    count = 0
    for artist,points in artists:
        coords = (artist.get_offsets() if hasattr(artist,"get_offsets") else
                  [[artist.get_width(),artist.get_y()+artist.get_height()/2]] if hasattr(artist,"get_width")
                  else artist.get_xydata())
        np.testing.assert_allclose(coords,points,atol=1e-10,rtol=1e-10)
        count += len(points)
    need(count==len(marks),"Mark count mismatch")
    return count


def render(c, decision, data, stats, gaps, dest, np, mpl, plt, notes):
    import matplotlib.dates as dates
    from matplotlib import font_manager, ft2font
    import warnings
    kind = decision["chart"]
    series = list(data)
    names = [c.get("labels",{}).get(g,g) for g in series]
    need(len(set(names))==len(names),"Different series need distinct labels")
    need(len(names)<= (16 if kind=="share" else 6), "Too many series: facet into named panels using same scales and account for all groups")
    unit = c.get("y_unit","")
    xlabel = c.get("x_label", c.get("x",""))
    ylabel = c.get("y_label", c.get("y","Value"))
    def axis(s,u): return s+(f" ({u})" if u else "")
    xlab, ylab = axis(xlabel,c.get("x_unit","")), axis(ylabel,unit)
    if kind=="strip": xlab=c.get("group_label",c.get("group","Series"))
    if kind=="ecdf": xlab,ylab=ylab,"Cumulative fraction"
    if kind=="share": xlab,ylab="Share of total (%)",c.get("group_label",c.get("group","Series"))
    title = c.get("title","")
    chars = {ord(ch) for ch in "".join(names+[title,xlab,ylab]) if ord(ch)>126}
    family = "DejaVu Sans"
    if chars or c.get("font"):
        for face in sorted(font_manager.fontManager.ttflist, key=lambda f:f.name):
            if c.get("font") and face.name!=c["font"]: continue
            try:
                if chars <= set(ft2font.FT2Font(face.fname).get_charmap()):
                    family = face.name
                    break
            except RuntimeError: pass
        else: raise ValueError("No font covers labels. Set verified translated labels with a mapping or install a covering font.")
    warnings.filterwarnings("error",message="Glyph .* missing.*")
    mpl.rcParams.update({"font.family":family,"font.size":9,"axes.labelsize":10,
        "axes.unicode_minus":False, "pdf.fonttype":42,"svg.fonttype":"path",
        "svg.hashsalt":"fieldplot","text.parse_math":False,"axes.spines.right":False,
        "axes.spines.top":False,"axes.edgecolor":"#536477","text.color":"#142A40",
        "axes.labelcolor":"#142A40","xtick.color":"#30465B","ytick.color":"#30465B"})
    width = float(c.get("width_mm",160))
    height = float(c.get("height_mm",max(96,10*len(names)+32) if kind=="share" else 108))
    dpi = int(c.get("dpi",360))
    need(60<=width<=400 and 50<=height<=500 and dpi>=300 and width*height*(dpi/25.4)**2 < 45e6,
         "Check dimensions, minimum 300 dpi, pixel budget 45 MP")
    fig,ax = plt.subplots(figsize=(width/25.4,height/25.4),layout="constrained")
    ax.grid(axis="x" if kind=="share" else "y", color="#DCE3EB",linewidth=.55)
    ax.set_axisbelow(True)
    ax.set_xlabel(xlab, labelpad=6)
    ax.set_ylabel(ylab,labelpad=6)
    if title: ax.set_title(title,loc="left",fontsize=11,pad=10)
    palette = ["#00629B","#B74400","#007658","#844983","#614D2C","#444E64"]
    symbols = ["o","^","s","D","P","X"]
    lines = ["-","--",":","-.",(0,(6,2,1,2)),(0,(3,1,1,1))]
    marks,artists = [],[]
    def mark(t,x,y,rows):
        marks.append(dict(series=g,element=t,x=x,y=y,records="|".join(str(r["record"]) for r in rows),
                          field=rows[0]["field"]))
        return [x,y]
    if kind=="scatter":
        pairs = [(r["x"],r["y"]) for a in data.values() for r in a]
        coincident = len(pairs)-len(set(pairs))
        if coincident: notes.append(f"{coincident} repeated coordinate pairs; show multiplicity or facets if needed")
    if kind=="share":
        total = sum(s["sum"] for s in stats.values())
        need(total>0 and all(r["y"]>=0 for rows in data.values() for r in rows),
             "Composition requires a positive whole and nonnegative parts")
    for j,(g,rows) in enumerate(data.items()):
        n = len(rows)
        info = stats[g]
        label = names[j]+f" (n={n})"
        col = palette[j%6]
        if kind=="share":
            pct = info["sum"]/total*100
            info["percent"] = pct
            rect = ax.barh(j,pct,color=palette[0],height=.58)[0]
            artists.append((rect,[mark("share",pct,j,rows)]))
            ax.text(pct+1,j,f"{pct:.1f}%",va="center",fontsize=8)
        elif kind=="strip":
            rng = np.random.default_rng(734+j)
            xy = [mark("observation",j+dx,r["y"],[r]) for dx,r in zip(rng.uniform(-.18,.18,n),rows)]
            art = ax.scatter(*zip(*xy),s=16,alpha=.60,color=col,marker=symbols[j],linewidths=0)
            artists.append((art,xy))
            if n>1:
                line, = ax.plot([j,j],[info["q1"],info["q3"]],lw=3,color="#122238",solid_capstyle="butt")
                artists.append((line,[mark(k,j,info[k],rows) for k in ["q1","q3"]]))
            mid = info["median"]
            line, = ax.plot([j-.16,j+.16],[mid,mid],color="#122238",lw=1.6)
            artists.append((line,[mark("median",v,mid,rows) for v in (j-.16,j+.16)]))
        elif kind=="scatter":
            xy = [mark("pair",r["x"],r["y"],[r]) for r in rows]
            art = ax.scatter(*zip(*xy),s=16,alpha=.68,color=col,marker=symbols[j],label=label,linewidths=0)
            artists.append((art,xy))
        elif kind=="ecdf":
            ordered = sorted(rows,key=lambda r:r["y"])
            xy = [mark("start",ordered[0]["y"],0,[ordered[0]])]
            xy.extend(mark("rank",r["y"],i/n,[r]) for i,r in enumerate(ordered,1))
            line, = ax.step(*zip(*xy),where="post",color=col,label=label,ls=lines[j],lw=1.6)
            artists.append((line,xy))
        else:
            ordered = sorted(rows,key=lambda r:r["x"])
            need(len(set(r["x"] for r in ordered))==n,
                 "Repeated time per series: split trajectories, aggregate with n, or use scatter")
            if n<2: notes.append(f"{g}: no estimable trend")
            segments = [[]]
            for r in ordered:
                if segments[-1] and any(segments[-1][-1][0]<v<r["x"] for v in gaps[g]):
                    segments.append([])
                segments[-1].append(mark("time",r["x"],r["y"],[r]))
            for idx,xy in enumerate(segments):
                line, = ax.plot(*zip(*xy),color=col,marker=symbols[j],ms=4,ls=lines[j],
                               lw=1.35,label=None if idx else label)
                artists.append((line,xy))
    if kind=="share":
        ax.set_yticks(range(len(names)),names)
        ax.invert_yaxis()
        ax.set_xlim(0,116)
        ax.set_xticks(range(0,101,20))
    elif kind=="strip":
        ax.set_xticks(range(len(names)),[f"{s}\nn={len(data[g])}" for g,s in zip(series,names)])
        ax.set_xlim(-.5,len(names)-.5)
    else:
        if len(names)>1 or series!=["All"]:
            ax.legend(loc="lower left",bbox_to_anchor=(0,1.03),ncol=min(len(names),2),
                      borderaxespad=0,frameon=False,fontsize=8)
            if title: ax.set_title(title,loc="left",pad=12+16*math.ceil(len(names)/2))
        if c.get("time_format"):
            loc = dates.AutoDateLocator(minticks=3,maxticks=6)
            ax.xaxis.set_major_locator(loc)
            ax.xaxis.set_major_formatter(dates.ConciseDateFormatter(loc))
        if kind=="ecdf": ax.set_ylim(-.02,1.03)
    for axis_name in ("x","y"):
        limits = c.get(axis_name+"lim")
        scale = c.get(axis_name+"scale","linear")
        need(scale in ("linear","log"),"Use linear or log")
        if scale!="linear" or limits:
            need((axis_name=="y" and kind in ("strip","scatter","line")) or
                 (axis_name=="x" and kind in ("scatter","line","ecdf") and not c.get("time_format")),
                 "Scale or limits incompatible with role")
            vals = [r[axis_name] for r in marks]
            if scale=="log":
                need(min(vals)>0 and (not limits or limits[0]>0),"Nonpositive values on requested log axis")
                getattr(ax,"set_"+axis_name+"scale")("log")
                axis_obj=getattr(ax,axis_name+"axis")
                axis_obj.set_major_formatter(mpl.ticker.FuncFormatter(lambda v,pos:f"{v:.5g}"))
                axis_obj.set_minor_formatter(mpl.ticker.NullFormatter())
            if limits:
                need(limits[0]<limits[1] and limits[0]<=min(vals)<=max(vals)<=limits[1],"Limits clip observations")
                getattr(ax,"set_"+axis_name+"lim")(*limits)
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    for ticks in (ax.get_xticklabels(),ax.get_yticklabels()):
        boxes = [t.get_window_extent(renderer) for t in ticks if t.get_visible() and t.get_text()]
        if any(a.overlaps(b) for a,b in zip(boxes,boxes[1:])):
            notes.append("Adjacent tick labels overlap: shorten labels or enlarge panel")
    tight = fig.get_tightbbox(renderer)
    if tight.x0<0 or tight.y0<0 or tight.x1>width/25.4+.01 or tight.y1>height/25.4+.01:
        notes.append("Decoration outside canvas; enlarge panel")
    if kind=="scatter":
        pts = ax.transData.transform(pairs)
        cells = np.floor(pts/(fig.dpi*4/72)).astype(int)
        occupied = len(set(map(tuple,cells)))
        if occupied < .75*len(pts):
            notes.append(f"Overplot risk: {occupied} occupied 4pt cells for {len(pts)} pairs; inspect facets or counts")
    count = check_artists(artists,marks,np)
    table(dest/"marks.csv",marks)
    fig.savefig(dest/"figure.png",dpi=dpi)
    fig.savefig(dest/"figure.svg",metadata={"Date":None})
    fig.savefig(dest/"figure.pdf",metadata={"CreationDate":None})
    from PIL import Image
    with Image.open(dest/"figure.png") as pic:
        pixels = list(pic.size)
        need(all(abs(px-mm*dpi/25.4)<1.1 for px,mm in zip(pixels,[width,height])),"Unexpected PNG size")
        need(abs(pic.info["dpi"][0]-dpi)<.1,"Bad PNG metadata")
        pic.thumbnail((900,900))
        pic.convert("L").save(dest/"proof-gray.png")
    plt.close(fig)
    return dict(verified_coordinates=count, xlabel=xlab,ylabel=ylab,font=family,
                width_mm=width,height_mm=height,dpi=dpi,pixels=pixels,
                xlim=list(ax.get_xlim()),ylim=list(ax.get_ylim()),xscale=ax.get_xscale(),
                yscale=ax.get_yscale(),series=dict(zip(series,names)))

def run(src,c,d):
    import numpy as np
    import matplotlib as mpl
    mpl.use("Agg")
    import matplotlib.pyplot as plt
    versions = dict(python=sys.version.split()[0],numpy=np.__version__,matplotlib=mpl.__version__,
                    sqlite=sqlite3.sqlite_version,fieldplot="1.0")
    decision = choose(c)
    kind = decision["chart"]
    dump(d/"selection.json",decision)
    snap = d/("input_snapshot"+src.suffix)
    if src.suffix.lower() in (".db",".sqlite3",".sqlite",".db3") or c.get("sql"):
        db = database(src)
        target = sqlite3.connect(snap)
        try: db.backup(target)
        finally: db.close(); target.close()
    else: shutil.copyfile(src,snap)
    shutil.copyfile(__file__,d/"fieldplot.py")
    dump(d/"plan.json",c)
    source = dict(file=src.name,sha256=sha(src),snapshot=snap.name,locator=c.get("source_note"),
                  sql=c.get("sql"),record_index="one-based data row / ordered query result")
    dump(d/"source.json",source)
    rows = getraw(snap,c)
    dump(d/"raw.json",rows)
    clean,issues,gaps = prepare(rows,c,kind)
    table(d/"changes.csv",issues,["record","source_id","field","issue","action"])
    need(clean,"No usable observations; inspect changes.csv")
    table(d/"clean.csv",clean)
    data = defaultdict(list)
    for r in clean: data[r["series"]].append(r)
    if c.get("order"):
        order = c["order"]
        need(set(order)==set(data) and len(order)==len(data),"Order must cover each observed group exactly once")
        data = {g:data[g] for g in order}
    stats = describe(data,kind,np)
    notes = []
    if issues: notes.append("Review changes.csv; exclusions apply only to this view")
    if not c.get("y_unit"): notes.append("Confirm measurement unit or state dimensionless")
    if c.get("x") and not c.get("time_format") and not c.get("x_unit"):
        notes.append("Confirm horizontal unit or state dimensionless")
    if not c.get("source_note"): notes.append("Supply dictionary and provenance locator")
    for g,a in data.items():
        s = stats[g]
        if len(a)<2: notes.append(f"{g}: singleton; sample SD undefined")
        if kind=="scatter" and s["pearson_r"] is None: notes.append(f"{g}: constant or <3 pairs; r withheld")
        if len(a)>=4:
            span = s["q3"]-s["q1"]
            s["review_records_1.5IQR"] = [r["record"] for r in a if
                r["y"]<s["q1"]-1.5*span or r["y"]>s["q3"]+1.5*span]
            if s["review_records_1.5IQR"]: notes.append(f"{g}: IQR flags retained, see stats.json")
    dump(d/"stats.json",stats)
    if kind=="share":
        need(not any(i["action"]=="exclude" for i in issues),
             "Incomplete denominator; resolve exclusions and define the whole before plotting")
    proof = render(c,decision,data,stats,gaps,d,np,mpl,plt,notes)
    dump(d/"stats.json",stats)
    dump(d/"audit.json",proof)
    legend = ", ".join(f"{proof['series'][g]} n={s['n']}" for g,s in stats.items())
    method = {"strip":"Each point is one value; horizontal jitter has no metric meaning. Horizontal dash: median. Vertical stroke: Q1 to Q3 (linear interpolation, n>1).",
        "ecdf":"Step height = fraction at or below x, per series, including ties.",
        "scatter":"One point per valid pair. Coincident records may overlap. Pearson r, where available, is descriptive within series; no causal inference.",
        "line":"Markers are observed values. Lines connect successive ordered observations within each series without smoothing.",
        "share":f"Bar length = 100 × category sum / sum across all plotted categories. Quantity: {c.get('y_label',c.get('y','Value'))} ({c.get('y_unit','unit unspecified')})."}[kind]
    cap = (f"{c.get('title') or decision['goal'].capitalize()}. {proof['ylabel']} vs {proof['xlabel']}. "
           f"{legend}. {method} Scales: x {proof['xscale']}, y {proof['yscale']}. "
           f"No inferential intervals or tests. {len(rows)} input records; {len(clean)} plotted values; "
           f"{sum(i['action']=='exclude' for i in issues)} exclusion events. "
           f"Source: {source['locator'] or src.name}.")
    (d/"caption.txt").write_text(cap+"\n",encoding="utf-8")
    fragment = dict(case_id=c.get("case_id"),status="review" if notes else "rendered",
        rows=len(rows),observations=len(clean),decision=decision,source=source,summary=stats,
        issues=dict(Counter(i["issue"] for i in issues)),uncertainty=notes,caption=cap,
        audit=proof,versions=versions,replay=f"python fieldplot.py {snap.name} plan.json replay")
    dump(d/"view.json",fragment)
    dump(d/"hashes.json",{p.name:sha(p) for p in sorted(d.iterdir()) if p.is_file()})
    print(json.dumps(dict(chart=kind,n=len(clean),review=notes,output=str(d)),ensure_ascii=False))

if __name__=="__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("source",type=Path)
    ap.add_argument("plan",type=Path,nargs="?")
    ap.add_argument("directory",type=Path,nargs="?")
    ap.add_argument("--inspect",action="store_true")
    args = ap.parse_args()
    if args.inspect:
        print(json.dumps(getraw(args.source,read(args.plan) if args.plan else {},True),
                         ensure_ascii=False,indent=2,default=str))
    else:
        if not args.directory or not args.plan: ap.error("source plan directory required")
        d = args.directory
        d.mkdir(exist_ok=True,parents=True)
        need(not any(d.iterdir()),"Choose a new or empty view directory to avoid stale results")
        try: run(args.source,read(args.plan),d)
        except Exception as exc:
            dump(d/"failure.json",dict(status="failed",error=type(exc).__name__,reason=str(exc)))
            raise
