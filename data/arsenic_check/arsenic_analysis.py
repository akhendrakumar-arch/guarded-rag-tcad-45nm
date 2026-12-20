#!/usr/bin/env python3
"""Arsenic under the NMOS gate. Standard library only.
  python3 arsenic_analysis.py            analyse ./data and write arsenic_runs.csv
  python3 arsenic_analysis.py --collect SOURCE   first copy result.json and cut_*.txt from SOURCE (read only there)"""
import csv,json,math,re,shutil,sys
from pathlib import Path
H=Path(__file__).resolve().parent; DATA=H/"data"
CAL=dict(vth=.15,ion=.30,ioff=2.0); STRICT=dict(vth=.05,ion=.15,ioff=.5)   # strict: scripts/closed_loop.py line 11
def cut(p):
    "silicon points only: (depth in um, value in cm^-3)"
    o=[]
    for l in open(p):
        m=re.match(r"\{\s*(\S+)\s+(\S+)\s+Silicon\s",l)
        if m: o.append((float(m[1]),float(m[2])))
    return o
def dose(c): return sum((a[1]+b[1])/2*(b[0]-a[0])*1e-4 for a,b in zip(c,c[1:]))      # trapezoid; 1 um = 1e-4 cm
def ntype(c):
    "n-type intervals (NetActive > 0) below the silicon surface in nm, linear interpolation of the sign change"
    s=c[0][0]; o=[]; st=0. if c[0][1]>0 else None
    for a,b in zip(c,c[1:]):
        if (a[1]>0)!=(b[1]>0):
            x=(a[0]+(b[0]-a[0])*a[1]/(a[1]-b[1])-s)*1e3
            if b[1]>0: st=x
            else: o.append((st,x)); st=None
    if st is not None: o.append((st,(c[-1][0]-s)*1e3))
    return o
def isnmos(d):
    f=d/"sprocess.cmd"
    if not f.exists(): return None
    t=f.read_text(errors="ignore"); m=re.search(r"^init .*field=(\w+)",t,re.M); return m and m[1]=="Boron"
def collect(S):
    miss=[]
    for d in sorted({f.parent for f in S.rglob("sprocess.cmd")}|{f.parent for f in S.rglob("result.json")}):
        if not ("runs" in d.relative_to(S).parts or d.relative_to(S).parts[0]=="aborted_llm_run1"): continue
        n=str(d.relative_to(S)); r=json.loads((d/"result.json").read_text()) if (d/"result.json").exists() else None
        if (r.get("device")!="nmos") if r and r.get("device") else not isnmos(d): continue
        c=sorted(d.glob("cut_*.txt")); why=[]
        if r is None: why.append("no result.json (simulation failed or stopped)")
        if not (d/"cut_Arsenic_y0.0.txt").exists(): why.append("no arsenic cut file")
        if why: miss.append((n,"; ".join(why))); continue
        o=DATA/n; o.mkdir(parents=True)
        for f in [d/"result.json",*c]: shutil.copy2(f,o/f.name)
    with open(H/"missing_or_failed_runs.csv","w",newline="") as f: w=csv.writer(f); w.writerow(["run","reason"]); w.writerows(miss)
    print("missing or failed:",len(miss))
def main():
    R=[]
    for f in sorted(DATA.rglob("result.json")):
        r=json.loads(f.read_text()); k=r.get("knobs",{}); m=r.get("metrics",{}); e=r.get("errors",{}); d=f.parent; c=cut(d/"cut_Arsenic_y0.0.txt")
        ok=lambda L:all(q in e and e[q]<=v for q,v in L.items())
        n=ntype(cut(d/"cut_NetActive_y0.0.txt")) if (d/"cut_NetActive_y0.0.txt").exists() else []
        R.append(dict(run=d.relative_to(DATA).as_posix(),doping_cm3=k.get("dop"),gate_nm=k.get("poly"),oxidation_min=k.get("tox"),ldd_keV=k.get("ldd_e"),ldd_dose_cm2=k.get("ldd_dose"),sd_keV=k.get("sd_e"),sd_dose_cm2=k.get("sd_dose"),anneal=k.get("anneal"),spacer_nm=k.get("spacer"),mesh_sx=k.get("sx"),mesh_sy=k.get("sy"),halo_dose_cm2=k.get("halo_dose"),
          arsenic_dose_cm2="%.4e"%dose(c),arsenic_pct_of_ldd_dose=round(100*dose(c)/k["ldd_dose"],3) if k.get("ldd_dose") else "",ntype_nm_below_surface="; ".join("%.2f-%.2f"%x for x in n),
          Vth_V=m.get("vth"),Ion_A_um=m.get("ion"),Ioff_A_um=m.get("ioff"),err_Vth=e.get("vth"),err_Ion=e.get("ion"),err_Ioff_decades=e.get("ioff"),calibration_pass=ok(CAL),strict_pass=ok(STRICT),
          knobs_key=json.dumps(k,sort_keys=True),device_options=json.dumps(r.get("sdopt"),sort_keys=True) if r.get("sdopt") else ""))
    with open(H/"arsenic_runs.csv","w",newline="") as f: w=csv.DictWriter(f,R[0]); w.writeheader(); w.writerows(R)
    return R
if __name__=="__main__":
    if "--collect" in sys.argv: collect(Path(sys.argv[sys.argv.index("--collect")+1]))
    R=main(); print("NMOS runs analysed:",len(R))
    def show(t,Q):
        lo=[r for r in Q if float(r["arsenic_dose_cm2"])<1e12]; hi=[r for r in Q if float(r["arsenic_dose_cm2"])>=1e12]
        print(f"{t}: {len(Q)} runs | below 1e12: {len(lo)}, calibration pass {sum(r['calibration_pass'] for r in lo)}, strict {sum(r['strict_pass'] for r in lo)} | from 1e12: {len(hi)}, {sum(r['calibration_pass'] for r in hi)}, {sum(r['strict_pass'] for r in hi)}")
    V=[r for r in R if r["Vth_V"] is not None]; M=[r for r in V if r["run"].startswith("runs/")]
    show("A. runs/, Vth extracted (method of the paper)",M); show("B. runs/, all",[r for r in R if r["run"].startswith("runs/")]); show("C. everything incl. aborted_llm_run1",R)
    U={}; [U.setdefault((r["knobs_key"],r["device_options"]),r) for r in M]; show("D. as A, identical repeats counted once",list(U.values()))
    U={}; [U.setdefault(r["knobs_key"],r) for r in sorted(M,key=lambda r:r["device_options"]!="")]; show("E. as A, each process recipe once",list(U.values()))
