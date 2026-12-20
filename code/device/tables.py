from tcadlib import *
import numpy as np, importlib.util, vsfit
FC=json.load(open(P/"reports/full_curve/results.json")); Q=json.load(open(R/"results/final_curves.json")); o={}
def ref(dev,mode,f):
    a=nut(P/f"reports/full_curve/ref/{dev}/{mode}_{f}.raw"); return np.array([q[0] for q in a]),np.array([q[1] for q in a])   # full-resolution raw file, not the thinned JSON copy
def nut(p):
    t=p.read_text(errors="replace"); t=t[t.find("Values:"):]; N=re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?"); L=[N.findall(l) for l in t.splitlines()[1:]]; return sorted((abs(float(n[-2])),abs(float(n[-1]))) for n in L if len(n)>=3)
for dev in("nmos","pmos"):
    T={(q["job"][1],q["job"][2]):(np.array(q["x"]),np.array(q["i"])) for q in Q if q["job"][0]==dev and q["job"][3:]==[27,1.1]}; d={}
    for (m,f),(x,i) in sorted(T.items()):
        rx,ri=ref(dev,m,f); y=np.interp(x,rx,ri); e=[np.sqrt(np.mean((i-y)**2))/ri.max()]
        if m=="idvg": ly=np.interp(x,rx,np.log10(np.maximum(ri,1e-12))); e.append(np.sqrt(np.mean((np.log10(np.maximum(i,1e-12))-ly)**2)))
        d[f"{m}_{f}"]=[round(float(z),3) for z in e]
    g=T["idvg",1.1]; rg=ref(dev,"idvg",1.1); dd=T["idvd",1.1]; rd=ref(dev,"idvd",1.1)
    def ss(g,dd):
        gm=np.gradient(*g[::-1]).max(); a=dd[0]>1.04; gds=np.polyfit(dd[0][a],dd[1][a],1)[0]; b=dd[0]<.051; gon=(np.interp(.05,*dd)-np.interp(0,*dd))/.05; return [float(gm*1e3),float(gds*1e6),float(gon*1e3)]
    d["gm_mS,gds_uS,gon_mS tcad"]=ss(g,dd); d["ref"]=ss(rg,rd)
    r11=nut(P/f"reports/pvt_sweep/ref/{dev}/T+27_V1.1/sat.raw"); r05=nut(P/f"reports/pvt_sweep/ref/{dev}/T+27_V1.1/linear.raw")
    d["ref27"]=dict(vth_log=logcross(r11,CRIT),vth_lin_interp=cmp.crossing(r11,CRIT),dibl_log=(logcross(r05,CRIT)-logcross(r11,CRIT))*1e3/1.05,ss=cmp.subthreshold_slope(r11,CRIT),ion=r11[-1][1],ioff=r11[0][1])
    gl=lambda L:list(zip(*[map(float,z) for z in L]))
    d["tcad27"]=dict(vth_log=logcross(gl(g),CRIT),dibl_log=(logcross(gl(T["idvg",.05]),CRIT)-logcross(gl(g),CRIT))*1e3/1.05,ss=cmp.subthreshold_slope(gl(g),CRIT),ion=float(g[1][-1]),ioff=float(g[1][0]))
    pv={}
    for t in(-40,27,125):
        for v in(.9,1.0,1.1):
            q=[z for z in Q if z["job"][0]==dev and z["job"][1]=="idvg" and z["job"][2]==v and z["job"][3]==t and z["job"][4]==v][0]; c=list(zip(q["x"],q["i"])); r=nut(P/f"reports/pvt_sweep/ref/{dev}/T{t:+d}_V{v}/sat.raw")
            a,b=logcross(c,CRIT),logcross(r,CRIT); pv[f"{t}/{v}"]=dict(vt=a,vr=b,e_vth=100*abs(a/b-1),e_ion=100*abs(c[-1][1]/r[-1][1]-1),e_ioff=abs(math.log10(c[0][1]/r[0][1])))
    d["pvt"]=pv; d["pvt_ranges"]={t:{k:[round(min(pv[f"{t}/{v}"][k] for v in(.9,1.0,1.1)),2),round(max(pv[f"{t}/{v}"][k] for v in(.9,1.0,1.1)),2)] for k in("e_vth","e_ion","e_ioff")} for t in(-40,27,125)}
    d["slope_mV_K"]=[(pv["125/1.1"][k]-pv["-40/1.1"][k])/165*1e3 for k in("vt","vr")]
    o[dev]=d
(R/"results/tables.json").write_text(json.dumps(o,indent=1))
for k,d in o.items():
    print("##",k); [print("  ",a,b) for a,b in d.items() if a!="pvt"]; print("  Vt/Vr@1.1",{t:(round(d["pvt"][f"{t}/1.1"]["vt"],3),round(d["pvt"][f"{t}/1.1"]["vr"],3)) for t in(-40,27,125)})
# mesh-limit (observed order) estimate from x=0.5,0.25,0.125
for d in("F_n_2.85e+18","F_p_1.2e+18"):
    v=[abs(json.loads((R/f"runs/{d}_x{x}/result.json").read_text())["metrics"]["vth_log"]) for x in(1,.5,.25,.125)]; r=(v[2]-v[1])/(v[3]-v[2]); print(d,[round(a,4) for a in v],"ratio",round(r,2),"limit",round(v[3]+(v[3]-v[2])/(r-1),4) if r>1 else None)
