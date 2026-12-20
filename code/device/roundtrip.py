"""Sweep the LEVEL-1 and VS cards of the final devices in Spectre, compare with TCAD, draw the overlay figure."""
import sys; from tcadlib import *; import numpy as np, types, re
src=open("circuits.py").read(); pre=src[:src.index("class Gi(dict)")]; exec(pre)
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
plt.rcParams.update({"font.family":"serif","font.serif":["STIXGeneral"],"mathtext.fontset":"stix","font.size":8,"legend.frameon":False,"legend.fontsize":6.5,"pdf.fonttype":42})
Q=json.load(open(R/"results/final_curves.json")); fg,ax=plt.subplots(1,2,figsize=(6,2.3)); out={}
for a,d in zip(ax,("nmos","pmos")):
    sg=1 if d=="nmos" else -1; x,i=[(np.array(q["x"]),np.array(q["i"])) for q in Q if q["job"]==[d,"idvg",1.1,27,1.1]][0]; a.semilogy(x[::3],i[::3],"o",ms=2.5,color="#444",label="TCAD")
    for mo,l,c,st in(("gpdk","GPDK045","k","--"),("level1","LEVEL-1","#c8501e","-"),("vs","Virtual-source fit","#0b559f","-")):
        raw=ns.run(f"rt_{d}_{mo}",f"simulator lang=spectre\nglobal 0\n{INC[mo]}\nparameters VG=0\nVg (g 0) vsource dc=VG\nVd (d 0) vsource dc={sg*1.1}\n{dev(mo,'M','d','g','0','0',1.0,d[0])}\nsw dc param=VG start=0 stop={sg*1.1} step={sg*.005}\nsave Vd:p\ntempOption options temp=27\n")
        p=ns.psf(raw/"sw.dc"); k=[z for z in p if z!="VG"][0]; y=np.abs(p[k]); a.semilogy(np.abs(p["VG"]),np.maximum(y,1e-14),st,lw=1,color=c,label=l); out[f"{d}/{mo}"]=float(y[-1])
    out[f"{d}/tcad_metric"]=m[d]["ion"]; a.set(xlabel="$|V_{GS}|$ (V)",ylabel="$|I_D|$ (A/µm)",title=d.upper(),ylim=(1e-13,3e-3)); a.legend()
fg.tight_layout(pad=.4); fg.savefig(R/"paper/figures/fig_interface_overlay.pdf"); print(out)
