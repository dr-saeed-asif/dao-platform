"""Figure 2 (roadmap), regenerated for paper v2 (D17).

Taken from the v5 generator (scripts/fig_new.py, roadmap section) with one change: the RQ3
"Cache and latency experiments prepared, not yet run" cell now reports the executed runs, so
the TikZ white-box overlay that covered it in main.tex is no longer needed.
  * cache correctness: 28/28 scenarios matched, 0 stale answers, 0 valid entries lost
    (research_evaluation/assist_validation_20261113T070441Z/cache_correctness_summary_v1.json)
  * HTTP latency pilot: 32 requests; warm cache hits median 0.066 s, cache misses median 27.1 s
    (.../http_latency_summary.json)

    python fig_roadmap.py   # writes fig_roadmap.pdf/.png/.svg next to this script
"""
from pathlib import Path
from figkit import *
from matplotlib.patches import Polygon
GREEN=("#e6f4ea","#1e7e34"); AMBER=("#fff4e0","#b86e00"); GREY=("#eeeeee","#777777")
OUT=Path(__file__).resolve().parent
# =============== ROADMAP ===============
W,H=94,50
fig,ax=canvas(9.4,5.0,W,H)
heads=[("Problem","copies of governance data\ndrift from the chain"),("Gap","no assistant tied to verified\nevidence and authority limits"),("Framework","contract, verifier and a read-\nonly role-based workflow"),("Evaluation","tamper, fault, recovery tests;\n7 variants x 2 models"),("Findings","integrity checks hold;\nanswer quality unproven")]
for i,(a_,b_) in enumerate(heads):
    x=1+i*18.5
    ax.add_patch(Polygon([(x,40.5),(x+16.4,40.5),(x+18.2,45),(x+16.4,49.5),(x,49.5),(x+1.8,45)],fc=["#e8f0fe","#fdecea","#fff4e0","#e6f4ea","#f3e8fd"][i],ec=["#2a5bd7","#c0392b","#b86e00","#1e7e34","#7b3fb5"][i],lw=1.3,zorder=2))
    txt(ax,x+9.0,47.0,a_,8.2,True); txt(ax,x+9.0,43.0,b_,6.0,color="#333")
lanes=[("RQ1","Traceability and\nevidence integrity",28.0,[("Recovery of 39 proposals\nfrom chain events:\n39/39 verified",GREEN),("Document tampering:\n12/12 invalid rejected,\n3/3 valid kept",GREEN),("RPC faults: 15/16 as\nexpected; stale\nprovider missed",GREEN),("Limit: one RPC provider,\nsynthetic fixtures",GREY)]),
       ("RQ2","Assistance without\ngovernance authority",15.5,[("No signing key; 22\nread-only tools, per-\nworker allowlists",GREEN),("Citations structurally\nvalid: 133/133 (0.6B),\n125/133 (4B)",AMBER),("Claim check parses\nnumbers only; no\nentailment test",AMBER),("Limit: citation validity\nis not support",GREY)]),
       ("RQ3","Effectiveness, reliability\nand trade-offs",3.0,[("7 variants x 2 models,\n1,862 runs; automated\nreference match",AMBER),("Guardrails: 41/60 attacks\nblocked, 0/60 benign\nrefused (AI-written set)",AMBER),("Cache: 28/28 correct,\n0 stale answers; hit\n0.07 s vs 27 s (n=32)",AMBER),("Limit: no human\nadjudication",GREY)])]
for q,t,y,chips in lanes:
    box(ax,1,y,16.5,11.0,"plain",fill="#f6f8fb",edge="#335c79",lw=1.4); txt(ax,9.25,y+8.0,q,9.5,True,"#094f6d"); txt(ax,9.25,y+3.6,t,6.0,color="#333")
    for j,(s_,(f,e)) in enumerate(chips):
        x=19.2+j*18.7; ax.add_patch(FancyBboxPatch((x,y),17.6,11.0,boxstyle="round,pad=0,rounding_size=0.9",fc=f,ec=e,lw=1.2,ls="-" if e!="#777777" else (0,(3,2)),zorder=2)); txt(ax,x+8.8,y+5.5,s_,6.2,color="#222")
    arrow(ax,17.6,y+5.5,19.1,y+5.5,lw=1.0)
lx=1
for lab,(f,e) in [("tested on controlled cases or the deployment",GREEN),("exploratory or structural; not human-validated",AMBER),("limit, or work not yet run",GREY)]:
    ax.add_patch(FancyBboxPatch((lx,0.2),2.2,1.7,boxstyle="round,pad=0,rounding_size=0.3",fc=f,ec=e,lw=1.0)); txt(ax,lx+3,1.05,lab,6.0,ha="left"); lx+=len(lab)*0.47+7
for ext in ("pdf", "svg"):
    fig.savefig(OUT / f"fig_roadmap.{ext}")
fig.savefig(OUT / "fig_roadmap.png", dpi=200)
