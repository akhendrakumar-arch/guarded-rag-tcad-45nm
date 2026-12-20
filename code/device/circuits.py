"""Inverter and NAND2, all 9 load/edge cases: GPDK045 vs LEVEL-1 vs fitted virtual-source (VS) model, at the final R1 sizes."""
import importlib.util,json,re,sys,types
from tcadlib import *
import numpy as np
from concurrent.futures import ThreadPoolExecutor as T
F=json.load(open(R/"results/vsfit.json")); O=R/"runs/circuits"; O.mkdir(parents=True,exist_ok=True)
m={d:json.loads((R/"runs"/n/"result.json").read_text())["metrics"] for d,n in(("nmos","F_n_2.85e+18_x0.25"),("pmos","F_p_1.2e+18_x0.25"))}
WP=round(m["nmos"]["ion"]/m["pmos"]["ion"],4); l1=""
for d in m: l1+=f"model l1_{d} mos1 type={d[0]} vto={m[d]['vth_log']:.6g} kp={2*m[d]['ion']*.045/(1.1-abs(m[d]['vth_log']))**2:.6g} lambda=0\n"
(O/"vs.va").write_text('''`include "constants.vams"
`include "disciplines.vams"
module vsmos(d,g,s,b);
 inout d,g,s,b; electrical d,g,s,b;
 parameter real w=1; parameter real pol=1; // w in um
 parameter real vt0=0.5, dibl=0.1, n0=1.4, nd=0.1, ci=1.6, vx=0.7, mu=200, be=1.8, th=0, lam=0;
 parameter real kq=1, cgso=2e-16, cgdo=2e-16, cgbo=3e-17, cj=3e-16;
 real vds,vgs,vd,dir,pt,n,nt,vt,ff,q,v,vdsat,r,fs,id,qc;
 analog begin
  pt=$vt(300.15);
  vds=pol*V(d,s); dir=(vds>=0)?1:-1; vd=sqrt(vds*vds+1e-12)-1e-6; vgs=(vds>=0)?pol*V(g,s):pol*V(g,d);
  n=n0+nd*vd; nt=n*pt; vt=vt0-dibl*vd;
  ff=1/(1+limexp((vgs-(vt-1.75*pt))/(3.5*pt)));
  q=ci*nt*ln(1+limexp((vgs-(vt-3.5*pt*ff))/nt));
  v=vx/(1+th*q/ci); vdsat=v*45/mu*(1-ff)+pt*ff; r=vd/vdsat; fs=r/pow(1+pow(r,be),1/be);
  id=w*q*1e-3*v*fs*(1+lam*vd);
  I(d,s)<+pol*dir*id+1e-15*V(d,s);
  qc=w*kq*q*4.5e-16*(1-fs/3);
  I(g,s)<+ddt(pol*qc*0.5+w*cgso*V(g,s)); I(g,d)<+ddt(pol*qc*0.5+w*cgdo*V(g,d));
  I(g,b)<+ddt(w*cgbo*V(g,b)); I(d,b)<+ddt(w*cj*V(d,b)); I(s,b)<+ddt(w*cj*V(s,b));
 end
endmodule
''')
def vs(d):
    f=F[d]; p=f["params"]; return f"pol={1 if d=='nmos' else -1} vt0={p['vt0']} dibl={p['dibl']} n0={p['n']} nd={p['nd']} ci={p['ci']} vx={p['vx0']} mu={p['mu']} be={p['beta']} th={p['theta']} lam={p['lam']} kq={f['cap_scale']} cgso={f['cgso']} cgdo={f['cgdo']} cgbo={np.mean(f['cgb_off'])} cj={np.mean(f['cdb'])}"
INC={"gpdk":'include "/home/install/FOUNDRY/analog/45nm/models/spectre/gpdk045.scs" section=tt',"level1":l1,"vs":f'ahdl_include "{O}/vs.va"',"vs_nocap":f'ahdl_include "{O}/vs.va"'}
src=(P/"ai/circuit_compare.py").read_text(); ns=types.ModuleType("cc"); exec(src[:src.index("res = {}")].replace("Path(__file__).resolve().parent.parent",f'Path("{P}")'),ns.__dict__); ns.OUT=O; ns.WP=WP
def dev(model,name,d,g,s,b,w,pol):
    D="nmos" if pol=="n" else "pmos"
    if model=="gpdk": return f"{name} ({d} {g} {s} {b}) {'g45n1svt' if pol=='n' else 'g45p1svt'} w={w}u l=45n"
    if model=="level1": return f"{name} ({d} {g} {s} {b}) l1_{D} w={w}u l=0.045u"
    q=vs(D)
    if model=="vs_nocap": q=re.sub(r"(kq|cgso|cgdo|cgbo|cj)=\S+",r"\1=0",q)
    return f"{name} ({d} {g} {s} {b}) vsmos w={w} {q}"
ns.dev=dev
def delays(t,a,o):
    # 50%-50% delays; the output crossing is searched from the start of each input edge (it may precede the input midpoint for slow edges)
    c=ns.cross; ir=c(t,a,.55,True); fa=c(t,a,.55,False,ir); return dict(tpHL_ps=(c(t,o,.55,False,199e-12)-ir)*1e12,tpLH_ps=(c(t,o,.55,True,fa-120e-12)-fa)*1e12)
ns.delays=delays
class Gi(dict): pass
onet=ns.netlist
def netlist(model,*a,**k): ns.GP=ns.L1=INC[model]; return onet(model,*a,**k)
res={"WP":WP}; J=[]
for circ in("inv","nand2"):
    for model in INC:
        if circ=="inv": J.append((circ,model,"vtc",0,0,0))
        J+=[(circ,model,"leak",0,0,v) for v in(0.,1.1)]+[(circ,model,"tran",c,t,0) for c in(1e-15,2e-15,5e-15) for t in(10e-12,30e-12,100e-12)]
def leak(p):
    q=re.findall(r'"Vdd:p"\s+(?:"[^"]*"\s+)?([-+0-9.eE]+)',p.read_text()); return abs(float(q[-1]))
def go(a):
    (circ,model,mode,c,t,v),txt=a; raw=ns.run(f"{circ}_{model}_{mode}_{c:.0e}_{t:.0e}_{v}",txt); key=f"{circ}/{model}"
    try:
        if mode=="vtc":
            d=ns.psf(raw/"dc_sweep.dc"); x,y=d["VIN"],d["out"]; g=y-x; k=np.where(np.sign(g[:-1])!=np.sign(g[1:]))[0][0]; return key,"vtc",dict(vm=float(x[k]+(x[k+1]-x[k])*g[k]/(g[k]-g[k+1])),gain=float(np.abs(np.gradient(y,x)).max()),x=x.tolist(),y=y.tolist())
        if mode=="leak": return key,f"leak{v}",leak(raw/"dcop.dc")
        d=ns.psf(raw/"tran.tran.tran"); return key,f"{c*1e15:g}/{t*1e12:g}",ns.delays(d["time"],d["a"],d["out"])
    except Exception as e: return key,mode,repr(e)
with T(6) as x:
    for k,n,v in x.map(go,[(j,netlist(j[1],j[0],j[2],j[3],j[4],j[5])) for j in J]): res.setdefault(k,{})[n]=v
(R/"results/circuits.json").write_text(json.dumps(res)); print("WP",WP); print(l1)
for c in("inv","nand2"):
    for mo in INC:
        r=res[f"{c}/{mo}"]; print(c,mo,{k:(round(v["vm"],4),round(v["gain"],1)) if k=="vtc" and isinstance(v,dict) else v for k,v in r.items() if k in("vtc","leak0.0","leak1.1","tran")})
    for k in [f"{a}/{b}" for a in(1,2,5) for b in(10,30,100)]:
        print(c,k,*(f"{mo}: {res[f'{c}/{mo}'][k]['tpHL_ps']:.2f}/{res[f'{c}/{mo}'][k]['tpLH_ps']:.2f}" if k in res[f"{c}/{mo}"] else mo+" -" for mo in INC))
