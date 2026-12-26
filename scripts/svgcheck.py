"""Read back Matplotlib SVG markers against source cells and scale declarations."""
import csv,json,math,re,hashlib,sys,datetime
from pathlib import Path
from xml.etree import ElementTree as ET
from collections import Counter,defaultdict

def check(ok,msg):
    if not ok: raise ValueError(msg)

def fraction(z,bounds,scale):
    a,b=bounds
    if scale=="log": z,a,b=map(math.log10,[z,a,b])
    check(a<=z<=b and a<b,"Invalid axis domain")
    return (z-a)/(b-a)

def verify(d):
    def csvrows(name):
        with (d/name).open(encoding="utf8",newline="") as f: return list(csv.DictReader(f))
    def read(name): return json.loads((d/name).read_text(encoding="utf8"))
    raw,plan,rep=read("raw.json"),read("plan.json"),read("encoding.json")
    points=csvrows("points.csv")
    clean=csvrows("clean.csv")
    def key(a): return a["record"],a["field"],a["series"],a["x"],a["y"]
    check(Counter(map(key,points))==Counter(map(key,clean)),"Coverage differs from clean observations")
    layers=defaultdict(list)
    for p in points: layers[p["layer"]].append(p)
    trees={}
    identities={}
    scales={}
    verified=0
    maxerr=0
    for layer in rep["channels"]:
        name=layer["svg"]
        if name not in trees:
            root=ET.parse(d/name)
            trees[name]={n.get("id"):n for n in root.iter() if n.get("id")}
        index=trees[name]
        frame=index["frame-"+layer["panel"]].find("{*}path")
        coords=[float(x) for x in re.findall(r"[-+]?(?:\d*\.)?\d+(?:[eE][-+]?\d+)?",frame.attrib["d"])]
        left,right=min(coords[::2]),max(coords[::2])
        top,bottom=min(coords[1::2]),max(coords[1::2])
        for channel,metric in (("x",""),("y",layer["field"])):
            limits=layer[channel+"lim"],layer[channel+"scale"]
            check(scales.setdefault((channel,metric),limits)==limits,"Inconsistent facet domains")
        path_id=layer["layer"]
        uses=list(index[path_id].iter("{http://www.w3.org/2000/svg}use"))
        check(len(uses)==len(layers[path_id])==layer["n"],path_id+" missing markers")
        for mark,p in zip(uses,layers[path_id]):
            original=raw[int(p["record"])-1]
            group=str(original[plan["group"]]) if plan.get("group") else "All"
            check(p["series"]==group==layer["group"] and p["field"]==layer["field"],"Layer mismatch")
            xv=original[plan["x"]]
            if plan.get("time_format"):
                dt=datetime.datetime.strptime(str(xv),plan["time_format"])
                if dt.tzinfo: dt=dt.astimezone(datetime.timezone.utc).replace(tzinfo=None)
                xv=(dt-datetime.datetime(1970,1,1)).total_seconds()/86400
            x,y=float(xv),float(original[p["field"]])
            check(x==float(p["x"]) and y==float(p["y"]),"Source mismatch")
            px=left+(right-left)*fraction(x,layer["xlim"],layer["xscale"])
            py=bottom-(bottom-top)*fraction(y,layer["ylim"],layer["yscale"])
            err=max(abs(float(mark.get("x"))-px),abs(float(mark.get("y"))-py))
            check(err<=.002,f"{path_id} record {p['record']} position off by {err}pt")
            maxerr=max(maxerr,err)
            style=mark.get("style","").lower()
            check("fill: "+layer["color"].lower() in style,path_id+" wrong colour")
            href=mark.get("{http://www.w3.org/1999/xlink}href")
            shape=index[href[1:]].get("d")
            check(shape and identities.setdefault(group,shape)==shape,"Marker drift")
            verified+=1
    if not rep["facet"]:
        check(len(set(identities.values()))==len(identities),"Ambiguous markers in monochrome")
    check(verified==rep["valid_pairs"]==len(points),"Count mismatch")
    if (d/"hashes.json").exists():
        for k,v in read("hashes.json").items():
            check(Path(k).name==k and hashlib.sha256((d/k).read_bytes()).hexdigest()==v,"File changed: "+k)
    return dict(svg_points=verified,files=len(trees),max_position_error_pt=maxerr,
                group_marker_shapes=len(set(identities.values())),colour_verified=True,
                shared_domains_checked=True,faceted=rep["facet"])

if __name__=="__main__": print(json.dumps(verify(Path(sys.argv[1]))))
