"""Spread of the GPDK045 reference itself over its corner sections: physical yardstick for the acceptance limits."""
from tcadlib import *
import subprocess, types
from concurrent.futures import ThreadPoolExecutor as T
src=(P/"ai/circuit_compare.py").read_text(); ns=types.ModuleType("cc"); exec(src[:src.index("res = {}")].replace("Path(__file__).resolve().parent.parent",f'Path("{P}")'),ns.__dict__); ns.OUT=R/"runs/corners"; ns.OUT.mkdir(parents=True,exist_ok=True)
def go(a):
    c,d,vd=a; s=1 if d=="nmos" else -1; m="g45n1svt" if s>0 else "g45p1svt"
    t=f'simulator lang=spectre\nglobal 0\ninclude "/home/install/FOUNDRY/analog/45nm/models/spectre/gpdk045.scs" section={c}\nparameters VG=0\nVg (g 0) vsource dc=VG\nVd (d 0) vsource dc={s*vd}\nM (d g 0 0) {m} w=1u l=45n\nsw dc param=VG start=0 stop={s*1.1} step={s*.005}\nsave Vd:p\ntempOption options temp=27\n'
    try:
        raw=ns.run(f"{c}_{d}_{vd}",t); x=ns.psf(raw/"sw.dc"); k=[q for q in x if q!="VG"][0]; return a,[(abs(float(u)),abs(float(v))) for u,v in zip(x["VG"],x[k])]
    except Exception as e: return a,repr(e)
C=("tt","ff","ss","fs","sf")
with T(4) as x: D=dict(x.map(go,[(c,d,v) for c in C for d in("nmos","pmos") for v in(.05,1.1)]))
o={}
for d in("nmos","pmos"):
    for c in C:
        s,l=D[c,d,1.1],D[c,d,.05]
        if isinstance(s,str): print(c,d,s[:200]); continue
        o[f"{d}/{c}"]=dict(vth=logcross(s,CRIT),ion=s[-1][1],ioff=s[0][1],dibl=(logcross(l,CRIT)-logcross(s,CRIT))*1e3/1.05,ss=cmp.subthreshold_slope(s,CRIT))
    b=o.get(f"{d}/tt")
    for c in C:
        q=o.get(f"{d}/{c}")
        if q: print(d,c,{k:float("%.5g"%v) for k,v in q.items()},"dVth %.1f%% dIon %.1f%% dIoff %.2f dec"%(100*(q["vth"]/b["vth"]-1),100*(q["ion"]/b["ion"]-1),math.log10(q["ioff"]/b["ioff"])))
(R/"results/corners.json").write_text(json.dumps(o,indent=1))
