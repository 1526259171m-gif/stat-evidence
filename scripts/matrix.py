"""Render an accessible vector correlation matrix directly from verified pair records."""
import math
import textwrap
import xml.etree.ElementTree as ET

from fieldplot import need


def tone(r):
    if r is None:
        return "#edf0f0"
    endpoint = (135,65,24) if r < 0 else (25,88,115)
    return "#"+"".join(f"{round(250+(end-250)*abs(r)):02x}" for end in endpoint)


def render(records, fields, spec, dest):
    scope = spec.get("scope","overall")
    group = str(spec.get("group",""))
    need(scope in ("overall","group"),"matrix.scope must be overall or group")
    selected = [r for r in records if (r["scope"],r["group"])==(scope,group)]
    need(selected,"No matching cohort for the matrix")
    order = spec.get("fields",fields)
    need(2<=len(order)<=16 and len(set(order))==len(order) and set(order)<=set(fields),
         "Choose 2–16 distinct numeric fields per plate; full pairs.csv is retained")
    labels = [spec.get("labels",{}).get(k,k) for k in order]
    cells = {(r["x"],r["y"]):r for r in selected}
    count = len(order)
    side, left, top = 46, 45, 80
    right = left+count*side
    legend_y=top+count*side+40
    width=max(right+30,440)
    key_lines=[]
    for i, label in enumerate(labels,1):
        key_lines.extend(textwrap.wrap(f"{i:02}   {label}",max(24,(width-48)//8)) or [""])
    title_lines=textwrap.wrap(spec.get("title","Pairwise correlation"),max(16,(width-45)//12))
    top+=24*(len(title_lines)-1)
    legend_y+=24*(len(title_lines)-1)
    height=legend_y+95+17*len(key_lines)
    mm=spec.get("width_mm",max(110,round(width*.27)))
    need(isinstance(mm,(int,float)) and math.isfinite(mm) and mm>0,"Positive width_mm required")
    svg=ET.Element("svg",xmlns="http://www.w3.org/2000/svg",viewBox=f"0 0 {width} {height}",
                   width=f"{mm}mm",height=f"{height*mm/width:.2f}mm",role="img")
    ET.SubElement(svg,"title").text=" • ".join(title_lines)
    ET.SubElement(svg,"desc").text="Signed Pearson correlation. Each cell gives r and its pairwise sample size. Source records are in pairs.csv."
    def rect(x,y,w,h,color,**attrs):
        return ET.SubElement(svg,"rect",x=str(x),y=str(y),width=str(w),height=str(h),fill=color,**attrs)
    def textnode(x,y,value,size=12,align="start",fill="#182d39",bold=False):
        el=ET.SubElement(svg,"text",x=str(x),y=str(y),fill=fill,**{"font-family":"sans-serif",
                         "font-size":str(size),"text-anchor":align,"font-weight":"bold" if bold else "normal"})
        el.text=str(value)
    rect(0,0,width,height,"#ffffff")
    for j,line in enumerate(title_lines):
        textnode(18,27+24*j,line,19,bold=True)
    textnode(18,top-33,"Pearson r   /   "+("All records" if scope=="overall" else "Group: "+group),13)
    for i, x in enumerate(order):
        textnode(left+side*(i+.5),top-8,f"{i+1:02}",11,"middle")
        textnode(left-8,top+side*(i+.5)+4,f"{i+1:02}",11,"end")
        for j, y in enumerate(order[:i+1]):
            cell=cells.get((x,y)) or cells[(y,x)]
            r=cell["pearson_r"]
            x0,y0=left+j*side,top+i*side
            tile=rect(x0+1,y0+1,side-2,side-2,tone(r),**{"data-x":x,"data-y":y,
                      "data-n":str(cell["n"]),"data-r":"" if r is None else str(r)})
            ET.SubElement(tile,"title").text=f"{x} × {y}; n={cell['n']}; "+(cell["undefined_reason"] if r is None else f"r={r:.8g}")
            ink="#fff" if r is not None and abs(r)>.67 else "#172733"
            textnode(x0+side/2,y0+side/2-1,"NA" if r is None else f"{r:.2f}",12,"middle",ink)
            textnode(x0+side/2,y0+side/2+13,f"n={cell['n']}",10,"middle",ink)
    textnode(18,legend_y-12,"Signed scale",12,bold=True)
    for j,r in enumerate((-1,-.5,0,.5,1)):
        x0=18+j*45
        rect(x0,legend_y,44,9,tone(r))
        textnode(x0+22,legend_y+26,f"{r:g}",11,"middle")
    textnode(18,legend_y+50,"NA = constant field or fewer than three valid pairs",12)
    for j,line in enumerate(key_lines):
        textnode(18,legend_y+78+j*17,line,12)
    ET.ElementTree(svg).write(dest/"matrix.svg",encoding="utf-8",xml_declaration=True)
    caption=(f"{' '.join(title_lines)}. {scope}"+(f" {group}" if group else "")+
             ". Lower triangle shows pairwise-complete Pearson r (dimensionless); sign and magnitude are printed. "
             "Each pair uses rows with both measurements, without imputation. See pairs.csv for full precision, "
             "effective n and one-based source records. NA means a constant field or fewer than three pairs. "
             "Associations are descriptive.")
    (dest/"matrix-caption.txt").write_text(caption+"\n",encoding="utf-8")
    return dict(figure="matrix.svg",caption="matrix-caption.txt",scope=scope,group=group,order=order,
                min_r=-1,max_r=1,width_mm=mm,cell_text_pt=12*mm/width*72/25.4)
