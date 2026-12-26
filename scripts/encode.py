"""Linked axes and verified colour/shape encodings, Fieldplot 2."""
from pathlib import Path
from collections import defaultdict, Counter
import json, argparse, math, sqlite3, shutil, sys, warnings, string
import matplotlib as mpl
mpl.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager, ft2font, dates
from matplotlib.lines import Line2D
from PIL import Image
import numpy as np
from fieldplot import read, dump, need, prepare, getraw, describe, sha, table, database
from svgcheck import verify

palette=["#006397","#BB4700","#007562"]
markers=["o","^","s"]
lines=["-","--","-."]
def limits(vals,scale,given):
    need(scale in ("linear","log"),"Choose linear or log")
    lo,hi=min(vals),max(vals)
    if scale=="log": need(lo>0,"Nonpositive observations: do not log or silently remove")
    if given:
        a,b=given
        need(a<b and a<=lo and hi<=b and (a>0 or scale=="linear"),"Axis clips data or violates log domain")
        return [a,b]
    if scale=="log":
        margin=10**(max(math.log10(hi)-math.log10(lo),.5)*.08)
        return [lo/margin,hi*margin]
    margin=(hi-lo if hi>lo else max(abs(hi),1))*.09
    return [lo-margin,hi+margin]

def label(name,unit,scale):
    return name+(f" ({unit})" if unit else "")+("  [log10]" if scale=="log" else "")

def setup(text,c):
    needed={ord(ch) for ch in text if ord(ch)>126}
    family="DejaVu Sans"
    if needed or c.get("font"):
        for f in sorted(font_manager.fontManager.ttflist,key=lambda face:face.name):
            if c.get("font") and c["font"]!=f.name: continue
            try:
                if needed<=set(ft2font.FT2Font(f.fname).get_charmap()):
                    family=f.name
                    break
            except RuntimeError: pass
        else: raise ValueError("Missing glyphs: specify covering font or verified label translations")
    warnings.filterwarnings("error",message="Glyph .* missing.*")
    mpl.rcParams.update({"font.family":family,"font.size":9,"axes.unicode_minus":False,
        "pdf.fonttype":42,"svg.fonttype":"path","svg.hashsalt":"fieldplot-2",
        "text.parse_math":False,"axes.spines.right":False,"axes.spines.top":False,
        "text.color":"#182E42","axes.labelcolor":"#182E42","axes.edgecolor":"#627B8B",
        "xtick.color":"#284257","ytick.color":"#284257"})
    return family

def run(src,c,d):
    need(c.get("source_note") and c.get("case_id") and c.get("x"),"Need case_id, x and source_note")
    need(c.get("x_unit") or c.get("time_format"),"Provide x_unit or date format")
    need(c.get("goal") in ("association","trend"),"Set goal to association or trend")
    need(not c.get("time_format") or c["goal"]=="trend","Dates require trend")
    need(not any(k in c for k in ("wide","y","yscale","ylim","y_unit","dual_axis","size","angle")),
         "Use measures with individual scales; no dual axis, area or angle encoding")
    need(isinstance(c.get("deduplicate",False),bool),"deduplicate must be boolean")
    cfg=c["measures"]
    fields=[v["field"] for v in cfg]
    need(1<=len(fields)<=4 and len(set(fields))==len(fields),"Use 1–4 distinct measures per comparison")
    need(all(v.get("unit") for v in cfg),"Declare each unit, including dimensionless")
    snap=d/("snapshot"+src.suffix)
    if c.get("sql") or src.suffix.lower() in (".sqlite",".db",".db3",".sqlite3"):
        con=database(src)
        target=sqlite3.connect(snap)
        try: con.backup(target)
        finally: con.close();target.close()
    else: shutil.copyfile(src,snap)
    for script in ("fieldplot.py","encode.py","svgcheck.py"):
        shutil.copyfile(Path(__file__).with_name(script),d/script)
    dump(d/"plan.json",c)
    rows=getraw(snap,c)
    dump(d/"raw.json",rows)
    kind="line" if c["goal"]=="trend" else "scatter"
    data,gaps,stats={}, {}, {}
    issues,valid,notes=[],[],[]
    for m in cfg:
        y=m["field"]
        subset,log,gaps[y]=prepare(rows,{**c,"y":y},kind)
        issues.extend(dict(measure=y,**l) for l in log)
        data[y]=defaultdict(list)
        for r in subset: data[y][r["series"]].append(r)
        valid.extend(subset)
        stats[y]=describe(data[y],kind,np)
    table(d/"changes.csv",issues,["measure","record","source_id","field","issue","action"])
    need(all(data.values()),"Empty measure; inspect changes.csv")
    table(d/"clean.csv",valid)
    dump(d/"stats.json",stats)
    series=sorted(set(r["series"] for r in valid))
    order=c.get("order",series)
    need(set(order)==set(series) and len(order)==len(series),"Order must name all observed groups exactly once")
    names=[c.get("labels",{}).get(g,g) for g in order]
    need(len(set(names))==len(names) and all(s.strip() for s in names),"Group labels must be unique and nonempty")
    overlap=0
    for y,a in data.items():
        pairs=defaultdict(set)
        for g,rs in a.items():
            for r in rs: pairs[r["x"],r["y"]].add(g)
        overlap+=sum(len(v)>1 for v in pairs.values())
        tied=sum(len(b) for b in a.values())-sum(len(v) for v in pairs.values())
        if tied: notes.append(f"{y}: {tied} within-group coincident points. Inspect multiplicities.")
    facets=len(order)>3 or overlap>0 or c.get("facet",False)
    pages=[order[j:j+3] for j in range(0,len(order),3)]
    mapping={}
    for j,g in enumerate(order):
        k=j if len(order)<=3 else 0
        mapping[g]=dict(label=names[j],color=palette[k],marker=markers[k],line=lines[k] if kind=="line" else None)
    xscale=c.get("xscale","linear")
    need(not c.get("time_format") or xscale=="linear","Dates require a linear axis")
    xlim=limits([r["x"] for r in valid],xscale,c.get("xlim"))
    xl=label(c.get("x_label",c["x"]),c.get("x_unit"),xscale)
    yl={m["field"]:label(m.get("label",m["field"]),m["unit"],m.get("scale","linear")) for m in cfg}
    need(len(set(yl.values()))==len(cfg),"Distinct measures need distinct axis labels")
    ylims={m["field"]:limits([r["y"] for a in data[m["field"]].values() for r in a],
            m.get("scale","linear"),m.get("limits")) for m in cfg}
    title=c.get("title","")
    font=setup(title+xl+"".join(names+list(yl.values())),c)
    dpi=int(c.get("dpi",360))
    cols=min(len(order),3) if facets else 1
    width=float(c.get("width_mm",182 if cols>1 else 132))
    height=float(c.get("height_mm",62*len(cfg)+28))
    need(70<=width<=400 and 60<=height<=500 and dpi>=300 and width*height*(dpi/25.4)**2<45e6,
         "Check dimensions, minimum 300 dpi, pixel budget 45 MP")
    need(len(pages)<=12,"Split into named blocks of <=36 groups with fixed global limits")
    channels=[]
    coords=[]
    for page,chunk in enumerate(pages,1):
        stem=f"panel-{page:02d}"
        fig,grid=plt.subplots(len(cfg),cols,squeeze=False,figsize=(width/25.4,height/25.4),
                              layout="constrained",sharex=True,sharey="row")
        if title: fig.suptitle(title+(f"  ({page}/{len(pages)})" if len(pages)>1 else ""),
                              fontsize=12,weight="bold")
        for i,m in enumerate(cfg):
            y=m["field"]
            ys=m.get("scale","linear")
            for j,ax in enumerate(grid[i]):
                if j>=len(chunk): ax.remove();continue
                groups=[chunk[j]] if facets else chunk
                panel=f"p{page}r{i+1}c{j+1}"
                letter=string.ascii_uppercase[i*cols+j]
                ax.patch.set_gid("frame-"+panel)
                ax.set_xscale(xscale);ax.set_yscale(ys)
                ax.set_xlim(*xlim);ax.set_ylim(*ylims[y])
                for dim,mode in ((ax.xaxis,xscale),(ax.yaxis,ys)):
                    if mode=="log":
                        dim.set_major_locator(mpl.ticker.LogLocator(base=10,subs=(1,2,5),numticks=15))
                        dim.set_major_formatter(mpl.ticker.FuncFormatter(lambda v,pos:f"{v:.5g}"))
                        dim.set_minor_formatter(mpl.ticker.NullFormatter())
                    elif not (dim is ax.xaxis and c.get("time_format")):
                        dim.set_major_locator(mpl.ticker.MaxNLocator(nbins=4))
                ax.set_axisbelow(True)
                ax.grid(axis="y",color="#D9E2EA",lw=.6)
                if j==0: ax.set_ylabel(yl[y],labelpad=6)
                if i==len(cfg)-1: ax.set_xlabel(xl,labelpad=5)
                if c.get("time_format"):
                    loc=dates.AutoDateLocator(minticks=3,maxticks=4)
                    ax.xaxis.set_major_locator(loc)
                    ax.xaxis.set_major_formatter(dates.ConciseDateFormatter(loc))
                if facets:
                    g=groups[0]
                    ax.set_title(f"{letter}   {mapping[g]['label']}   (n={len(data[y].get(g,[]))})",
                                 loc="left",fontsize=9.5,pad=8)
                handles=[]
                for g in groups:
                    rows_g=data[y].get(g,[])
                    enc=mapping[g]
                    if not rows_g:
                        notes.append(f"{y}: {g} n=0")
                        if facets: ax.text(.5,.5,"No valid pairs",ha="center",transform=ax.transAxes)
                    if not facets:
                        handles.append(Line2D([],[],marker=enc["marker"],color=enc["color"],
                           ls=enc["line"] or "None",ms=5,label=f"{enc['label']} (n={len(rows_g)})"))
                    if not rows_g: continue
                    if kind=="line":
                        rows_g=sorted(rows_g,key=lambda r:r["x"])
                        need(len(set(r["x"] for r in rows_g))==len(rows_g),
                             f"Repeated x in {g}. Use separate trajectories or scatter.")
                        if len(rows_g)==1: notes.append(f"{y}: {g} single observation; no trend")
                        xx,yy=[],[]
                        for r in rows_g:
                            if xx and any(xx[-1]<t<r["x"] for t in gaps[y][g]):
                                xx.append(np.nan);yy.append(np.nan)
                            xx.append(r["x"]);yy.append(r["y"])
                        ax.plot(xx,yy,color=enc["color"],ls=enc["line"],lw=1.25)
                    key=f"marks-{panel}-s{order.index(g)+1}"
                    xs=[r["x"] for r in rows_g];vs=[r["y"] for r in rows_g]
                    pts,=ax.plot(xs,vs,marker=enc["marker"],ls="None",color=enc["color"],ms=4.5,
                              markeredgewidth=.35,markeredgecolor="white",alpha=.85,gid=key)
                    channels.append(dict(svg=stem+".svg",panel=panel,layer=key,field=y,group=g,n=len(rows_g),
                                         xlim=xlim,ylim=ylims[y],xscale=xscale,yscale=ys,**enc))
                    for r in rows_g: coords.append(dict(layer=key,**r))
                if handles:
                    ax.set_title(letter,loc="left",fontsize=10,pad=9)
                    ax.legend(handles=handles,ncol=len(handles),frameon=False,fontsize=8,
                              loc="lower right",bbox_to_anchor=(1,1.01),borderaxespad=0)
        fig.canvas.draw()
        renderer=fig.canvas.get_renderer()
        for ax in fig.axes:
            for ticks in [ax.get_xticklabels(),ax.get_yticklabels()]:
                boxes=[v.get_window_extent(renderer) for v in ticks if v.get_visible() and v.get_text()]
                if any(a.overlaps(b) for a,b in zip(boxes,boxes[1:])):
                    notes.append(stem+" adjacent tick labels overlap; resize or shorten")
        fig.savefig(d/(stem+".svg"),metadata={"Date":None})
        fig.savefig(d/(stem+".pdf"),metadata={"CreationDate":None})
        fig.savefig(d/(stem+".png"),dpi=dpi)
        with Image.open(d/(stem+".png")) as pic:
            need(abs(pic.info["dpi"][0]-dpi)<.1,"PNG resolution mismatch")
            pic.thumbnail((1100,1100))
            pic.convert("L").save(d/(stem+"-gray.png"))
        plt.close(fig)
    table(d/"points.csv",coords)
    if issues: notes.append("See measure-level exclusions and flags in changes.csv")
    cap=(f"{title or c['goal']}. X: {xl}. Measures: {', '.join(yl.values())}. "
         +("Separate labelled group panels with common limits within each measure. " if facets
           else "Groups distinguished by labels, marker shapes and colour. ")
         +("Lines join ordered observations, breaking at known missing responses. " if kind=="line"
           else "No lines between unordered observations. ")
         +"Fixed marker size; n counts valid pairs, not independent subjects. "
         +"Shared horizontal scale, separate vertical scales across measures. No inference. "
         +f"Source: {c['source_note']}.")
    (d/"caption.txt").write_text(cap+"\n",encoding="utf8")
    report=dict(case_id=c["case_id"],status="review" if notes else "rendered",
                source=c["source_note"],input_sha256=sha(src),input_rows=len(rows),valid_pairs=len(valid),
                cross_group_collisions=overlap,facet=facets,pages=len(pages),styles=mapping,channels=channels,
                x_label=xl,y_labels=yl,notes=notes,width_mm=width,height_mm=height,dpi=dpi,font=font,
                versions=[sys.version.split()[0],np.__version__,mpl.__version__],
                rerun=f"python encode.py {snap.name} plan.json replay")
    dump(d/"encoding.json",report)
    result=verify(d)
    dump(d/"svg-audit.json",result)
    dump(d/"hashes.json",{p.name:sha(p) for p in sorted(d.iterdir()) if p.is_file()})
    print(json.dumps(result))

if __name__=="__main__":
    p=argparse.ArgumentParser()
    for key in ["source","plan","output"]: p.add_argument(key,type=Path)
    a=p.parse_args()
    a.output.mkdir(parents=True,exist_ok=True)
    need(not any(a.output.iterdir()),"Use an empty output directory")
    try: run(a.source,read(a.plan),a.output)
    except Exception as e:
        dump(a.output/"failure.json",dict(status="failed",error=type(e).__name__,reason=str(e)))
        raise
