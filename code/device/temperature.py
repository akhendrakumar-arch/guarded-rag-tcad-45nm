"""Which model setting drives dVth/dT? Same process structures (0.5x mesh), sdevice physics varied one group at a time."""
from tcadlib import *
from concurrent.futures import ThreadPoolExecutor as T
import numpy as np, shutil
OPT={"base":{},
 "incomplete_ion":dict(sil="IncompleteIonization"),
 "fermi":dict(phys="Fermi EffectiveIntrinsicDensity(OldSlotboom)"),
 "no_bgn":dict(phys="EffectiveIntrinsicDensity(NoBandGapNarrowing)"),
 "bgn_delalamo":dict(phys="EffectiveIntrinsicDensity(delAlamo)"),
 "no_highfield":dict(mob="PhuMob Enormal"),
 "metal_gate":dict(gate="METAL"),
 "quantum_dg":dict(sil="eQuantumPotential hQuantumPotential",QP=1)}
def one(a):
    dev,o,Tc=a; src=R/"runs"/f"check_{dev}_0.5"; wd=R/"runs/temp"/f"{dev}_{o}_{Tc}"; f=wd/"r.json"
    if f.exists(): return json.loads(f.read_text())
    wd.mkdir(parents=True,exist_ok=True); shutil.copy(src/"dev_fps.tdr",wd); k=dict(OPT[o]); qp=k.pop("QP",0)
    if k.get("gate")=="METAL": k["gate"]="Material=\"PolySi(N)\"" if dev=="nmos" else "Material=\"PolySi(P)\""
    rec=dict(device=dev,opt=o,T_C=Tc)
    for tag,vd in(("lin",.05),("sat",1.1)):
        t=sdeck(dev,tag,vd,step=.0125,T=Tc+273.15,**k)
        if qp: t=t.replace("{ Poisson Electron Hole }","{ Poisson eQuantumPotential hQuantumPotential Electron Hole }")
        (wd/f"{tag}.cmd").write_text(t)
        if sh(f"sdevice {tag}.cmd",wd): rec["error"]=tag; return rec
    lin,sat=curve(wd/"R_lin.plt"),curve(wd/"R_sat.plt"); rec["metrics"]=metrics(dev,lin,sat)[0]
    for n,c,vd in(("lin",lin,.05),("sat",sat,1.1)):
        x,y=np.array(c).T; gm=np.gradient(y,x); i=gm.argmax(); rec["vth_gm_"+n]=float(x[i]-y[i]/gm[i]-(vd/2 if n=="lin" else 0))
    f.write_text(json.dumps(rec)); return rec
J=[(d,o,t) for d in("nmos","pmos") for o in OPT for t in(-40,27,125)]
with T(8) as x: Rr=list(x.map(one,J))
(R/"results/temperature.json").write_text(json.dumps(Rr,indent=1))
for d in("nmos","pmos"):
    for o in OPT:
        r={q["T_C"]:q for q in Rr if q["device"]==d and q["opt"]==o}
        if any("error" in q for q in r.values()): print(d,o,"error"); continue
        g=lambda k:(abs(r[125]["metrics"].get(k,9))-abs(r[-40]["metrics"].get(k,9)))/165*1000; h=lambda k:(r[125][k]-r[-40][k])/165*1000
        m=r[27]["metrics"]; print(f"{d} {o:15s} dVth/dT cc_sat {g('vth_log'):.2f} gm_lin {h('vth_gm_lin'):.2f} gm_sat {h('vth_gm_sat'):.2f} | 27C Vth {m.get('vth_log')} Ion {m['ion']:.3g} Ioff {m['ioff']:.3g} SS {m.get('ss')} DIBL {m.get('dibl_log')}")
