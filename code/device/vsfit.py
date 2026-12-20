"""Virtual-source-type compact model fitted to TCAD I-V (10 curves/device) and AC capacitances."""
from tcadlib import *
import numpy as np, re
from scipy.optimize import least_squares
PT=0.025865
Q=json.load(open(R/"results/final_curves.json"))
def data(dev): return [(q["job"][1],q["job"][2],np.array(q["x"]),np.array(q["i"])) for q in Q if q["job"][0]==dev and q["job"][3]==27 and q["job"][4]==1.1]
NAMES=["vt0","dibl","n","nd","ci","vx0","mu","beta","theta","lam"]
def idm(p,vg,vd):
    vt0,dl,n0,nd,ci,vx,mu,be,th,lam=p; n=n0+nd*vd; np_=n*PT
    vt=vt0-dl*vd; ff=1/(1+np.exp((vg-(vt-1.75*PT))/(3.5*PT)))
    q=ci*np_*np.logaddexp(0,(vg-(vt-3.5*PT*ff))/np_)     # uC/cm2
    ov=q/ci; v=vx/(1+th*ov)                                # 1e7 cm/s
    vds=v*1e7*45e-7/mu*(1-ff)+PT*ff
    r=vd/vds; fs=r/(1+r**be)**(1/be)
    return q*1e-6*v*1e7*1e-4*fs*(1+lam*vd), q, fs              # A/um
def fit(dev):
    D=data(dev)
    def res(p):
        o=[]
        for m,f,x,i in D:
            y=idm(p,x,f)[0] if m=="idvg" else idm(p,f,x)[0]; k=x>(0 if m=="idvg" else .02)
            o.append((y[k]-i[k])/i.max()*3); 
            if m=="idvg": o.append(.25*np.log10(np.maximum(y,1e-30)/np.maximum(i,1e-30)))
        return np.concatenate(o)
    p0=[.42 if dev=="nmos" else .46,.1,1.45,.05,1.8,.7 if dev=="nmos" else .4,200 if dev=="nmos" else 70,1.8,.1,.02]
    lo=[.1,0,1,0,.8,.1,10,.8,0,0];hi=[.9,.3,2.2,.5,3.5,3,1500,4,3,.5]
    b=min((least_squares(res,np.clip(np.array(p0)*np.r_[1,1,1,1,s,1/s,t,1,1,1],np.array(lo)+1e-6,np.array(hi)-1e-6),bounds=(lo,hi),x_scale=p0,max_nfev=3000) for s in(.8,1,1.3) for t in(.6,1,2)),key=lambda z:z.cost); p=b.x; E=[]
    for m,f,x,i in D:
        y=idm(p,x,f)[0] if m=="idvg" else idm(p,f,x)[0]; E.append((m,f,float(np.sqrt(np.mean((y-i)**2))/i.max()),float(np.sqrt(np.mean(np.log10(np.maximum(y,1e-13)/np.maximum(i,1e-13))**2))) if m=="idvg" else None))
    return p,E
def caps(dev):
    s=1 if dev=="nmos" else -1; out=[]
    for vd in("0","0.55","1.1"):
        t=(R/f"runs/final/{dev}_ac/ac{vd}_ac_des.plt").read_text(); names=re.findall(r'"([^"]+)"',t[t.index("datasets"):t.index("functions")]); v=np.array(t[t.index("Data {")+6:t.rindex("}")].split(),float).reshape(-1,len(names)); g=lambda n:v[:,names.index(n)]
        for k in range(len(v)): out.append((float(vd),abs(g("v(g)")[k]),g("c(g,g)")[k],-g("c(g,d)")[k] if g("c(g,d)")[k]<0 else g("c(g,d)")[k],abs(g("c(g,s)")[k]),abs(g("c(d,b)")[k]),abs(g("c(g,b)")[k])))
    return np.array(out)
if __name__=="__main__":
    out={}
    for d in("nmos","pmos"):
        p,E=fit(d); c=caps(d); out[d]=dict(params=dict(zip(NAMES,map(float,p))),errors=E)
        print(d,{k:round(float(v),4) for k,v in zip(NAMES,p)}); [print("  ",e[0],e[1],"NRMSE %.3f"%e[2],"" if e[3] is None else "log %.3f dec"%e[3]) for e in E]
        # cap model: cgso,cgdo const + intrinsic dQ/dVg with leff scale
        A=c[:,0]; G=c[:,1]; h=1e-3
        qg=lambda vg,vd:idm(p,vg,vd)[1]*1e-6*45e-7*1e-4*(1-idm(p,vg,vd)[2]/3)   # C/um
        ci=(qg(G+h,A)-qg(G-h,A))/2/h
        M=np.c_[ci,np.full(len(c),1e-16)]; a,*_=np.linalg.lstsq(M*1e16,c[:,2]*1e16,rcond=None); off=c[(G<.06)]
        out[d].update(cap_scale=float(a[0]),cgg0=float(a[1])*1e-16,cgg_rms_rel=float(np.sqrt(np.mean((M@a-c[:,2])**2))/c[:,2].max()),cgdo=float(off[:,3].mean()),cgso=float(off[:,4].mean()),cdb=[float(q) for q in off[:,5]],cgb_off=[float(q) for q in off[:,6]],cgg_range=[float(c[:,2].min()),float(c[:,2].max())])
        print("  caps",{k:v for k,v in out[d].items() if k not in("params","errors")})
    (R/"results/vsfit.json").write_text(json.dumps(out,indent=1))
