"""Small drawing kit (original work) for the robot-agent figures: rounded boxes, robots, glyphs, arrows."""
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, Circle, Rectangle, Polygon, FancyArrowPatch, Ellipse
plt.rcParams.update({"font.family":"DejaVu Sans","svg.fonttype":"none","pdf.fonttype":42})
PAL={"chain":("#e8f0fe","#2a5bd7"),"api":("#e6f4ea","#1e7e34"),"ai":("#fff4e0","#b86e00"),
     "store":("#f3e8fd","#7b3fb5"),"user":("#f1f3f4","#5f6368"),"ext":("#fdecea","#c0392b"),"plain":("#ffffff","#444444")}
INK="#222222"
def canvas(w,h,units_w,units_h):
    fig=plt.figure(figsize=(w,h)); ax=fig.add_axes([0,0,1,1]); ax.set_xlim(0,units_w); ax.set_ylim(0,units_h); ax.axis("off"); return fig,ax
def box(ax,x,y,w,h,kind="plain",rx=1.0,lw=1.3,dash=False,alpha=1.0,fill=None,edge=None,z=1):
    f,e=PAL[kind]; f=fill or f; e=edge or e
    p=FancyBboxPatch((x,y),w,h,boxstyle=f"round,pad=0,rounding_size={rx}",fc=f,ec=e,lw=lw,ls=(0,(4,2.5)) if dash else "-",alpha=alpha,zorder=z); ax.add_patch(p); return p
def txt(ax,x,y,s,size=8,bold=False,color=INK,ha="center",va="center",italic=False,z=6):
    return ax.text(x,y,s,fontsize=size,fontweight="bold" if bold else "normal",color=color,ha=ha,va=va,fontstyle="italic" if italic else "normal",zorder=z,linespacing=1.15)
def arrow(ax,x1,y1,x2,y2,color="#333",lw=1.2,dash=False,both=False,style="-|>",rad=0.0,z=5):
    a=FancyArrowPatch((x1,y1),(x2,y2),arrowstyle=("<|-|>" if both else style),mutation_scale=9,color=color,lw=lw,ls=(0,(4,2.5)) if dash else "-",connectionstyle=f"arc3,rad={rad}",zorder=z,shrinkA=0,shrinkB=0); ax.add_patch(a)
def badge(ax,x,y,n,size=7.5,fc="#b86e00"):
    ax.add_patch(Circle((x,y),1.35,fc=fc,ec="white",lw=1.0,zorder=8)); txt(ax,x,y-0.05,str(n),size=size,bold=True,color="white",z=9)
# ---- glyphs (centered at x,y, scale s) ----
def g_doc(ax,x,y,s,c):
    ax.add_patch(Rectangle((x-0.45*s,y-0.55*s),0.9*s,1.1*s,fc="white",ec=c,lw=0.9,zorder=7))
    for i in (-0.25,0.0,0.25): ax.plot([x-0.28*s,x+0.28*s],[y+i*s,y+i*s],color=c,lw=0.7,zorder=8)
def g_hash(ax,x,y,s,c):
    ax.add_patch(Rectangle((x-0.45*s,y-0.55*s),0.9*s,1.1*s,fc="white",ec=c,lw=0.9,zorder=7)); txt(ax,x,y,"#",size=7.5*s/2.2,bold=True,color=c,z=8)
def g_search(ax,x,y,s,c):
    ax.add_patch(Circle((x-0.1*s,y+0.1*s),0.33*s,fc="white",ec=c,lw=1.0,zorder=7)); ax.plot([x+0.13*s,x+0.5*s],[y-0.13*s,y-0.5*s],color=c,lw=1.6,zorder=8)
def g_ballot(ax,x,y,s,c):
    ax.add_patch(Rectangle((x-0.5*s,y-0.4*s),1.0*s,0.8*s,fc="white",ec=c,lw=0.9,zorder=7)); ax.plot([x-0.25*s,x-0.05*s,x+0.3*s],[y,y-0.2*s,y+0.25*s],color=c,lw=1.3,zorder=8)
def g_cube(ax,x,y,s,c):
    pts=[(x,y+0.55*s),(x+0.5*s,y+0.27*s),(x+0.5*s,y-0.3*s),(x,y-0.55*s),(x-0.5*s,y-0.3*s),(x-0.5*s,y+0.27*s)]
    ax.add_patch(Polygon(pts,fc="white",ec=c,lw=0.9,zorder=7)); ax.plot([x-0.5*s,x,x+0.5*s],[y+0.27*s,y,y+0.27*s],color=c,lw=0.7,zorder=8); ax.plot([x,x],[y,y-0.55*s],color=c,lw=0.7,zorder=8)
def g_bars(ax,x,y,s,c):
    for i,h in enumerate((0.35,0.65,0.95)): ax.add_patch(Rectangle((x-0.45*s+i*0.33*s,y-0.5*s),0.24*s,h*s,fc="white",ec=c,lw=0.8,zorder=7))
def g_shield(ax,x,y,s,c):
    pts=[(x-0.45*s,y+0.5*s),(x+0.45*s,y+0.5*s),(x+0.45*s,y-0.05*s),(x,y-0.6*s),(x-0.45*s,y-0.05*s)]
    ax.add_patch(Polygon(pts,fc="white",ec=c,lw=0.9,zorder=7)); ax.plot([x-0.22*s,x-0.03*s,x+0.25*s],[y,y-0.2*s,y+0.25*s],color=c,lw=1.2,zorder=8)
def g_gear(ax,x,y,s,c):
    ax.add_patch(Circle((x,y),0.38*s,fc="white",ec=c,lw=1.6,zorder=7)); ax.add_patch(Circle((x,y),0.13*s,fc=c,ec=c,zorder=8))
GL={"doc":g_doc,"hash":g_hash,"search":g_search,"ballot":g_ballot,"cube":g_cube,"bars":g_bars,"shield":g_shield,"gear":g_gear}
def robot(ax,cx,cy,s=5.0,kind="ai",glyph=None,crown=False,ink=None):
    """Robot icon of overall width ~s; head + antenna + body, with an optional role glyph on the chest."""
    f,e=PAL[kind]; e=ink or e
    hw,hh=0.78*s,0.52*s; by=cy-0.5*s
    ax.add_patch(FancyBboxPatch((cx-0.42*s,by),0.84*s,0.5*s,boxstyle=f"round,pad=0,rounding_size={0.1*s}",fc="white",ec=e,lw=1.1,zorder=6))      # body
    ax.add_patch(FancyBboxPatch((cx-hw/2,cy+0.0*s),hw,hh,boxstyle=f"round,pad=0,rounding_size={0.16*s}",fc=f,ec=e,lw=1.2,zorder=7))           # head
    for dx in (-0.2,0.2): ax.add_patch(Circle((cx+dx*s,cy+0.28*s),0.075*s,fc=e,ec=e,zorder=8))                                              # eyes
    ax.plot([cx-0.12*s,cx+0.12*s],[cy+0.12*s,cy+0.12*s],color=e,lw=0.9,zorder=8)                                                           # mouth
    ax.plot([cx,cx],[cy+hh,cy+hh+0.17*s],color=e,lw=1.0,zorder=6); ax.add_patch(Circle((cx,cy+hh+0.2*s),0.06*s,fc="#e0a030",ec=e,lw=0.8,zorder=8))  # antenna
    for sx in (-1,1): ax.add_patch(Rectangle((cx+sx*0.5*s-0.04*s,by+0.1*s),0.08*s,0.3*s,fc=f,ec=e,lw=0.8,zorder=5))                          # arms
    if glyph: GL[glyph](ax,cx,by+0.25*s,0.34*s,e)
    if crown:
        yy=cy+hh+0.38*s; ax.add_patch(Polygon([(cx-0.22*s,yy-0.12*s),(cx-0.22*s,yy+0.1*s),(cx-0.08*s,yy-0.02*s),(cx,yy+0.14*s),(cx+0.08*s,yy-0.02*s),(cx+0.22*s,yy+0.1*s),(cx+0.22*s,yy-0.12*s)],fc="#e0a030",ec=e,lw=0.7,zorder=9))
def person(ax,cx,cy,s=3.0,kind="user"):
    f,e=PAL[kind]; ax.add_patch(Circle((cx,cy+0.3*s),0.28*s,fc="white",ec=e,lw=1.0,zorder=7)); ax.add_patch(Ellipse((cx,cy-0.35*s),0.9*s,0.7*s,fc="white",ec=e,lw=1.0,zorder=6))
def save(fig,name,dpi=200):
    fig.savefig(f"../figures/{name}.pdf"); fig.savefig(f"../figures/{name}.svg"); fig.savefig(f"../figures/{name}.png",dpi=dpi); plt.close(fig)

# ================= v5 additions: node boxes, connectors, sequence helper =================
FS_T,FS_L,FS_S=7.0,6.4,6.0     # title / label / small text sizes (pt) at print size (figure placed at natural width)
def node(ax,x,y,w,h,title,sub="",kind="plain",ts=FS_T,ss=FS_S,dash=False,lw=1.2,fill=None,edge=None,subcolor="#333",bold_sub=False):
    box(ax,x,y,w,h,kind,rx=0.8,lw=lw,dash=dash,fill=fill,edge=edge)
    lines=sub.split("\n") if sub else []
    if title and not lines: txt(ax,x+w/2,y+h/2,title,ts,True); return
    th=ts*0.145; sh=ss*0.145*1.12; tot=th+len(lines)*sh+(0.35 if lines else 0)
    top=y+h/2+tot/2
    txt(ax,x+w/2,top-th/2,title,ts,True)
    for i,l in enumerate(lines): txt(ax,x+w/2,top-th-0.35-sh*(i+0.5),l,ss,bold_sub,color=subcolor)
def zone(ax,x,y,w,h,label,kind="plain",ls=FS_L,pos="tl"):
    f,e=PAL[kind]; box(ax,x,y,w,h,kind,rx=1.1,lw=1.1,dash=True,alpha=0.30)
    if pos=="tl": txt(ax,x+1.0,y+h-1.4,label,ls,True,e,ha="left")
    else: txt(ax,x+w-1.0,y+h-1.4,label,ls,True,e,ha="right")
def pline(ax,pts,color="#333",lw=1.2,dash=False,arrow_end=True,arrow_start=False):
    xs=[p[0] for p in pts]; ys=[p[1] for p in pts]
    ax.plot(xs,ys,color=color,lw=lw,ls=(0,(4,2.5)) if dash else "-",zorder=5,solid_capstyle="butt")
    if arrow_end: arrow(ax,pts[-2][0],pts[-2][1],pts[-1][0],pts[-1][1],color=color,lw=lw)
    if arrow_start: arrow(ax,pts[1][0],pts[1][1],pts[0][0],pts[0][1],color=color,lw=lw)
def lab(ax,x,y,s,size=FS_S,color="#333",ha="center",bg=True):
    ax.text(x,y,s,fontsize=size,color=color,ha=ha,va="center",zorder=9,linespacing=1.1,bbox=dict(fc="white",ec="none",pad=0.6) if bg else None)
def diamond(ax,cx,cy,w,h,text,size=FS_S,kind="plain"):
    f,e=PAL[kind]; ax.add_patch(Polygon([(cx,cy+h/2),(cx+w/2,cy),(cx,cy-h/2),(cx-w/2,cy)],fc=f,ec=e,lw=1.2,zorder=2)); txt(ax,cx,cy,text,size,True)
def sequence(ax,actors,msgs,x0,x1,ytop,step=2.9,kinds=None):
    """UML-style sequence diagram. actors: list of (label,kind). msgs: (from,to,text,'c'|'r') or ('note',i,j,text)."""
    n=len(actors); xs=[x0+(x1-x0)*i/(n-1) for i in range(n)]
    ybot=ytop-step*(len(msgs)+0.8)-1.5
    for (l,k),x in zip(actors,xs):
        f,e=PAL[k]; w=min(9.6,(x1-x0)/(n-1)-0.6)
        box(ax,x-w/2,ytop,w,3.6,k,rx=0.5,lw=1.1); txt(ax,x,ytop+1.8,l,FS_S,True)
        ax.plot([x,x],[ytop,ybot],color="#999",lw=0.8,ls=(0,(3,3)),zorder=1)
    y=ytop-2.4
    for m in msgs:
        if m[0]=="note":
            _,i,j,t=m; box(ax,xs[i]-1.2,y-1.3,xs[j]-xs[i]+2.4,2.6,"plain",fill="#fffbea",edge="#b8a000",rx=0.3,lw=0.9); txt(ax,(xs[i]+xs[j])/2,y,t,FS_S); y-=step; continue
        a,b,t,k=m
        if a==b:
            ax.plot([xs[a],xs[a]+2.6,xs[a]+2.6],[y,y,y-1.5],color="#333",lw=1.1,zorder=5); arrow(ax,xs[a]+2.6,y-1.5,xs[a]+0.1,y-1.5,lw=1.1)
            txt(ax,xs[a]+3.4,y-0.7,t,FS_S,ha="left",z=7); y-=step; continue
        arrow(ax,xs[a],y,xs[b],y,lw=1.1,dash=(k=="r"),style="->" if k=="r" else "-|>")
        lab(ax,(xs[a]+xs[b])/2,y+0.95,t,FS_S,bg=False); y-=step
    return ybot
